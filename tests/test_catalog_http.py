"""L3.1: страницы каталога для HTTP-адаптеров (Kemono, Hitomi, HentaiChan).

Каталог площадки подключает листинги app/sources.py: здесь проверяются
режимы (тег / поиск / листинг), пагинация окна, кэш, честные kind отказов
и то, что карточка собирается общим _normalize. Сеть подменяется точками
адаптеров (как в tests/test_sources.py): наружу ни одного запроса.
"""

import re
import struct
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app import catalog
from app import legal as legal_mod
from app import repo
from app import sources
from app.catalog import CatalogError, PAGE_SIZE
from app.gui import Api
from tests.test_sources import (DATA, GALLERY, GG_JS, FakeHentaichan,
                                FakeHitomi, FakeKemono, _Reply, _card,
                                _gallery_js, _post, cards_text)

HOST = "https://kemono.cr"
FRONT = "https://hentaichan.cc"


class ListingCase(unittest.TestCase):
    """Общая обвязка: временный профиль, нулевые паузы адаптеров."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch("app.catalog.profile_dir", lambda: self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Вежливые паузы 1 rps в тестах не нужны: проверяем логику, не время.
        for name in ("KEMONO_INTERVAL", "HITOMI_INTERVAL",
                     "HENTAICHAN_INTERVAL"):
            old = getattr(sources, name)
            setattr(sources, name, 0)
            self.addCleanup(setattr, sources, name, old)
        # gg.js кэшируется на процесс: тест начинает с чистого кэша.
        self._gg = sources._hitomi_gg
        sources._hitomi_gg = None
        self.addCleanup(setattr, sources, "_hitomi_gg", self._gg)

    def _serve(self, target, fake):
        patcher = mock.patch.object(sources, target, new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def serve_kemono(self, routes) -> FakeKemono:
        return self._serve("_kemono_open", FakeKemono(routes))

    def serve_hitomi(self, routes) -> FakeHitomi:
        return self._serve("_hitomi_open", FakeHitomi(routes))

    def serve_hentaichan(self, routes) -> FakeHentaichan:
        return self._serve("_hentaichan_open", FakeHentaichan(routes))

    def no_network(self, target, platform: str):
        def refuse(*args, **kwargs):
            raise AssertionError(f"сеть площадки {platform} запрещена")
        self._serve(target, refuse)


def posts_reply(*ids) -> dict:
    return {"count": len(ids), "true_count": len(ids),
            "posts": [_post(pid) for pid in ids]}


class TestKemonoCatalog(ListingCase):
    """Kemono/Coomer/Pawchive: тег, поиск, листинг, окно, кэш, отказы."""

    def test_tag_mode(self):
        fake = self.serve_kemono({f"{HOST}/api/v1/posts?tag=test":
                                  posts_reply("1", "2")})
        res = catalog.fetch("kemono", mode="tag", query="test", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["patreon:artist:1", "patreon:artist:2"])
        card = res["items"][0]
        self.assertEqual(card["platform"], "kemono")
        self.assertEqual(card["title"], "Пост 1")
        self.assertEqual(card["thumb"],
                         "https://kemono.cr/thumbnail/data/ab/cd/clip.mp4")
        self.assertEqual(card["url"],
                         "https://kemono.cr/patreon/user/artist/post/1")
        self.assertEqual(card["author"], "artist")
        self.assertEqual(card["tags"], ["tag1", "tag2"])
        self.assertEqual(card["uploaded_at"], "2024-02-03")
        self.assertFalse(card["added"])
        self.assertEqual(fake.calls[0][0], f"{HOST}/api/v1/posts?tag=test")

    def test_search_mode(self):
        fake = self.serve_kemono({f"{HOST}/api/v1/posts?q=hello":
                                  posts_reply("5")})
        res = catalog.fetch("kemono", mode="search", query="hello",
                            force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["patreon:artist:5"])
        self.assertEqual(fake.calls[0][0], f"{HOST}/api/v1/posts?q=hello")

    def test_listing_mode(self):
        """Без тега и запроса - общий листинг свежих постов площадки."""
        fake = self.serve_kemono({f"{HOST}/api/v1/posts": posts_reply("7")})
        res = catalog.fetch("kemono", mode="trending", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["patreon:artist:7"])
        self.assertEqual(fake.calls[0][0], f"{HOST}/api/v1/posts")

    def test_pagination_is_offset_window(self):
        many = posts_reply(*[str(i) for i in range(50)])
        tail = posts_reply("30", "31")
        fake = self.serve_kemono({f"{HOST}/api/v1/posts?tag=test": many,
                                  f"{HOST}/api/v1/posts?tag=test&o=30": tail})
        first = catalog.fetch("kemono", mode="tag", query="test", force=True)
        self.assertEqual(len(first["items"]), PAGE_SIZE)
        self.assertTrue(first["has_more"], "полное окно - есть продолжение")
        second = catalog.fetch("kemono", mode="tag", query="test", page=2,
                               force=True)
        self.assertEqual(len(second["items"]), 2)
        self.assertFalse(second["has_more"])
        self.assertEqual(fake.calls[1][0], f"{HOST}/api/v1/posts?tag=test&o=30")

    def test_platforms_share_the_fetcher(self):
        for platform in ("kemono", "coomer", "pawchive", "hitomi",
                         "hentaichan"):
            self.assertTrue(catalog.catalog_supported(platform), platform)
            self.assertFalse(catalog.channels_supported(platform), platform)

    def test_channel_mode_refused_without_network(self):
        self.no_network("_kemono_open", "kemono")
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("kemono", mode="channel", query="x", force=True)
        self.assertEqual(ctx.exception.kind, "unsupported")

    def test_blocked_kind(self):
        url = f"{HOST}/api/v1/posts?tag=test"
        self.serve_kemono({url: urllib.error.HTTPError(url, 403,
                                                      "Forbidden", {}, None)})
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("kemono", mode="tag", query="test", force=True)
        self.assertEqual(ctx.exception.kind, "blocked")

    def test_empty_first_page(self):
        self.serve_kemono({f"{HOST}/api/v1/posts": {"posts": []}})
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("kemono", force=True)
        self.assertEqual(ctx.exception.kind, "empty")

    def test_empty_next_page_is_end(self):
        self.serve_kemono({f"{HOST}/api/v1/posts?tag=test&o=30":
                           {"posts": []}})
        res = catalog.fetch("kemono", mode="tag", query="test", page=2,
                            force=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["items"], [])
        self.assertTrue(res["end"])
        self.assertFalse(res["has_more"])

    def test_cache_within_ttl(self):
        fake = self.serve_kemono({f"{HOST}/api/v1/posts?tag=test":
                                  posts_reply("1")})
        catalog.fetch("kemono", mode="tag", query="test")
        second = catalog.fetch("kemono", mode="tag", query="test")
        self.assertEqual(second["source"], "cache")
        self.assertEqual(len(fake.calls), 1, "кэш не должен трогать сеть")


class HitomiFeed:
    """Подмена сети Hitomi: nozomi с учётом Range, галереи - по id."""

    def __init__(self, ids):
        self.ids = list(ids)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url.endswith(".nozomi"):
            data = struct.pack(">" + "I" * len(self.ids), *self.ids)
            rng = headers.get("Range")
            if rng:
                match = re.match(r"bytes=(\d+)-(\d+)", rng)
                start, end = int(match.group(1)), int(match.group(2)) + 1
                data = data[start:end]
            return _Reply(data)
        if url.endswith("/gg.js"):
            return _Reply(GG_JS.encode("utf-8"))
        match = re.search(r"/galleries/(\d+)\.js$", url)
        if match:
            gallery = dict(GALLERY, id=int(match.group(1)))
            return _Reply(_gallery_js(gallery))
        raise AssertionError(f"неожиданный запрос {url}")


class TestHitomiCatalog(ListingCase):
    """Hitomi: тег/ссылка каталога, окно nozomi, карточки, отказы."""

    def test_tag_mode_cards(self):
        fake = self._serve("_hitomi_open", HitomiFeed([333]))
        res = catalog.fetch("hitomi", mode="tag", query="big breasts",
                            force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["333"])
        card = res["items"][0]
        self.assertEqual(card["platform"], "hitomi")
        self.assertEqual(card["title"], "日本語タイトル")
        self.assertEqual(card["url"],
                         "https://hitomi.la/galleries/333.html")
        self.assertEqual(card["author"], "Some Artist")
        self.assertEqual(card["tags"], ["big breasts", "sole male"])
        self.assertEqual(card["uploaded_at"], "2024-02-03")
        self.assertEqual(fake.calls[0][0],
                         f"{DATA}/tag/big%20breasts-all.nozomi")
        self.assertEqual(fake.calls[0][1]["Range"],
                         f"bytes=0-{(PAGE_SIZE + 1) * 4 - 1}",
                         "nozomi читается ровно окном страницы + 1")

    def test_catalog_url_is_taken_as_is(self):
        fake = self._serve("_hitomi_open", HitomiFeed([111]))
        catalog.fetch("hitomi", mode="tag",
                      query="https://hitomi.la/artist/Some%20Artist-all.html",
                      force=True)
        self.assertEqual(fake.calls[0][0],
                         f"{DATA}/artist/Some%20Artist-all.nozomi")

    def test_channel_mode_uses_artist_catalog(self):
        """Чипс канала из библиотеки (artist:<имя>) ведёт на каталог артиста."""
        fake = self._serve("_hitomi_open", HitomiFeed([111]))
        catalog.fetch("hitomi", mode="channel",
                      query="artist:Some Artist", force=True)
        self.assertEqual(fake.calls[0][0],
                         f"{DATA}/artist/Some%20Artist-all.nozomi")

    def test_pagination_slices_nozomi(self):
        ids = list(range(1000, 1000 + PAGE_SIZE + 5))
        self._serve("_hitomi_open", HitomiFeed(ids))
        first = catalog.fetch("hitomi", mode="tag", query="x", force=True)
        self.assertEqual(len(first["items"]), PAGE_SIZE)
        self.assertTrue(first["has_more"])
        second = catalog.fetch("hitomi", mode="tag", query="x", page=2,
                               force=True)
        rest = [str(value) for value in ids[PAGE_SIZE:]]
        self.assertEqual([item["video_id"] for item in second["items"]], rest)
        self.assertFalse(second["has_more"])

    def test_listing_without_query_is_unsupported(self):
        self.no_network("_hitomi_open", "hitomi")
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hitomi", force=True)
        self.assertEqual(ctx.exception.kind, "unsupported")

    def test_blocked_kind(self):
        url = f"{DATA}/tag/x-all.nozomi"
        self.serve_hitomi({url: urllib.error.HTTPError(url, 403,
                                                      "Forbidden", {}, None)})
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hitomi", mode="tag", query="x", force=True)
        self.assertEqual(ctx.exception.kind, "blocked")

    def test_empty_first_page(self):
        self._serve("_hitomi_open", HitomiFeed([]))
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hitomi", mode="tag", query="x", force=True)
        self.assertEqual(ctx.exception.kind, "empty")

    def test_empty_next_page_is_end(self):
        self._serve("_hitomi_open", HitomiFeed([333]))
        res = catalog.fetch("hitomi", mode="tag", query="x", page=2,
                            force=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["items"], [])
        self.assertTrue(res["end"])

    def test_unavailable_gallery_skipped(self):
        """Удалённая галерея в списке - дырка, а не отказ всего каталога."""
        def feed(url, headers, timeout):
            if url.endswith(".nozomi"):
                return _Reply(struct.pack(">II", 111, 222))
            if url.endswith("/gg.js"):
                return _Reply(GG_JS.encode("utf-8"))
            if url.endswith("/galleries/111.js"):
                return _Reply(_gallery_js(dict(GALLERY, id=111)))
            if url.endswith("/galleries/222.js"):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            raise AssertionError(url)
        self._serve("_hitomi_open", feed)
        res = catalog.fetch("hitomi", mode="tag", query="x", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["111"])


class TestHentaiChanCatalog(ListingCase):
    """HentaiChan: поиск/листинг каталога, пагинация, отказы."""

    def test_search_mode_cards(self):
        fake = self.serve_hentaichan(
            {f"{FRONT}/catalog?q=test&page=1":
             cards_text(_card("a"), _card("b"))})
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 2):
            res = catalog.fetch("hentaichan", mode="search", query="test",
                                force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["a", "b"])
        self.assertTrue(res["has_more"], "полная страница - есть следующая")
        card = res["items"][0]
        self.assertEqual(card["platform"], "hentaichan")
        self.assertEqual(card["title"], "Серия a")
        self.assertEqual(card["url"], f"{FRONT}/manga/a")
        self.assertEqual(card["thumb"],
                         "https://cdn.hentaichan.cc/renditions/a/v1/cover-md.avif")
        self.assertEqual(card["views"], 10)
        self.assertEqual(fake.calls[0][0], f"{FRONT}/catalog?q=test&page=1")

    def test_listing_mode(self):
        fake = self.serve_hentaichan(
            {f"{FRONT}/catalog?q=&page=1": cards_text(_card("a"))})
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            res = catalog.fetch("hentaichan", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]], ["a"])
        self.assertEqual(fake.calls[0][0], f"{FRONT}/catalog?q=&page=1")

    def test_pagination_stops_on_empty_page(self):
        self.serve_hentaichan({
            f"{FRONT}/catalog?q=&page=1": cards_text(_card("a")),
            f"{FRONT}/catalog?q=&page=2": cards_text(_card("b")),
            f"{FRONT}/catalog?q=&page=3": cards_text(),
        })
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            res = catalog.fetch_all("hentaichan", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]],
                         ["a", "b"])
        self.assertTrue(res["end"])
        self.assertEqual(res["pages"], 3)

    def test_duplicate_page_stops_the_list(self):
        """Полностью дублированная страница - конец, а не бесконечный лист."""
        self.serve_hentaichan({
            f"{FRONT}/catalog?q=&page=1": cards_text(_card("a")),
            f"{FRONT}/catalog?q=&page=2": cards_text(_card("a")),
        })
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            res = catalog.fetch_all("hentaichan", force=True)
        self.assertEqual([item["video_id"] for item in res["items"]], ["a"])
        self.assertTrue(res["end"])
        self.assertEqual(res["pages"], 2)

    def test_blocked_kind(self):
        url = f"{FRONT}/catalog?q=&page=1"
        self.serve_hentaichan({url: urllib.error.HTTPError(
            url, 403, "Forbidden", {}, None)})
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hentaichan", force=True)
        self.assertEqual(ctx.exception.kind, "blocked")

    def test_empty_first_page(self):
        self.serve_hentaichan({f"{FRONT}/catalog?q=&page=1": cards_text()})
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hentaichan", force=True)
        self.assertEqual(ctx.exception.kind, "empty")

    def test_channel_mode_refused_without_network(self):
        self.no_network("_hentaichan_open", "hentaichan")
        with self.assertRaises(CatalogError) as ctx:
            catalog.fetch("hentaichan", mode="channel", query="author:x",
                          force=True)
        self.assertEqual(ctx.exception.kind, "unsupported")


class TestRequestDetails(ListingCase):
    """Адрес запроса и продолжение листа: экранирование query, start_page."""

    def test_next_page_continues_from_start_page(self):
        """«Загрузить ещё» после start_page=9 продолжает с 10, а не с 2."""
        for page, has_more in ((9, True), (10, False)):
            catalog._cache_set("kemono", "tag", "test", page, {
                "ok": True, "has_more": has_more,
                "items": [{"video_id": f"p{page}", "title": f"стр. {page}"}]})
        peeked = catalog.peek_all("kemono", mode="tag", query="test",
                                  start_page=9)
        self.assertEqual(peeked["pages"], 2)
        self.assertEqual(peeked["next_page"], 11)
        fetched = catalog.fetch_all("kemono", mode="tag", query="test",
                                    start_page=9)
        self.assertEqual(fetched["pages"], 2)
        self.assertEqual(fetched["next_page"], 11)
        self.assertEqual([item["video_id"] for item in fetched["items"]],
                         ["p9", "p10"])

    def test_youtube_search_query_is_url_escaped(self):
        """& и пробел в запросе не режут URL и не превращают его в пусто."""
        urls = []

        def fake_extract(candidates, opts, start, end, settings, log=None):
            urls.extend(candidates)
            return [], False

        with mock.patch.object(catalog, "_extract_candidates", fake_extract):
            catalog._fetch_youtube("search", "rock & roll", 1, None)
        self.assertEqual(
            urls, ["https://www.youtube.com/results"
                   "?search_query=rock%20%26%20roll"])

    def test_pornhub_query_is_url_escaped(self):
        urls = []

        def record(url, settings):
            urls.append(url)
            return ""

        with mock.patch.object(catalog, "_http_get", record):
            catalog._fetch_pornhub("tag", "rock & roll", 2, None)
            catalog._fetch_pornhub("search", "rock & roll", 2, None)
        self.assertEqual(urls[0], "https://www.pornhub.com/video/tag/"
                                  "rock%20%26%20roll?page=2")
        self.assertEqual(urls[1], "https://www.pornhub.com/video/search"
                                  "?search=rock%20%26%20roll&page=2")


class ApiCatalogHttpCase(unittest.TestCase):
    """Api: взрослый гейт, поддержка каталога, пометка и статус прогона."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for target, value in (
                ("app.settings.settings_path", self.dir / "settings.json"),
                ("app.db.db_path", self.dir / "library.db"),
                ("app.gui.log_path", self.dir / "omnistash.log"),
                ("app.legal.legal_path", self.dir / "legal.json"),
                ("app.catalog.profile_dir", self.dir)):
            patcher = mock.patch(target, lambda v=value: v)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("KEMONO_INTERVAL", "HITOMI_INTERVAL",
                     "HENTAICHAN_INTERVAL"):
            old = getattr(sources, name)
            setattr(sources, name, 0)
            self.addCleanup(setattr, sources, name, old)
        self.api = Api()
        self.addCleanup(self.api._close)

    def load(self, request, timeout=10.0) -> dict:
        res = self.api.site_catalog(request)
        if res.get("done") or not res.get("running"):
            return res
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self.api.site_catalog_status()
            if not status.get("running"):
                return status
            time.sleep(0.02)
        raise AssertionError("загрузка каталога не завершилась")

    def test_platforms_report_catalog_support(self):
        by = {item["id"]: item
              for item in self.api.platforms_list()["platforms"]}
        for platform in ("kemono", "coomer", "pawchive", "hitomi",
                         "hentaichan"):
            self.assertTrue(by[platform]["catalog"], platform)
            self.assertFalse(by[platform]["channels"], platform)

    def test_adult_gate_before_network(self):
        """Взрослая площадка без 18+ не трогает сеть (тот же гейт, что у add)."""
        fake = FakeHentaichan(
            {f"{FRONT}/catalog?q=&page=1": cards_text(_card("a"))})

        def gated(url, headers, timeout):
            if not legal_mod.state().get("adult_ok"):
                raise AssertionError("без 18+ запрос к площадке не идёт")
            return fake(url, headers, timeout)

        patcher = mock.patch.object(sources, "_hentaichan_open", new=gated)
        patcher.start()
        self.addCleanup(patcher.stop)
        denied = self.api.site_catalog({"platform": "hentaichan"})
        self.assertTrue(denied.get("need_adult"), denied)
        self.assertEqual(fake.calls, [], "до гейта сети не было")
        legal_mod.accept(adult=True, aup=True)
        res = self.load({"platform": "hentaichan", "force": True})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual([item["video_id"] for item in res["items"]], ["a"])
        self.assertTrue(fake.calls, "после подтверждения запрос идёт")

    def test_added_mark_and_status(self):
        repo.upsert_video(self.api.db.conn,
                          {"platform": "kemono",
                           "remote_id": "patreon:artist:1",
                           "title": "Уже в библиотеке"}, full=False)
        fake = FakeKemono({f"{HOST}/api/v1/posts?tag=test":
                           posts_reply("1", "2")})
        patcher = mock.patch.object(sources, "_kemono_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        legal_mod.accept(adult=True, aup=True)
        res = self.load({"platform": "kemono", "mode": "tag",
                         "query": "test", "force": True})
        self.assertTrue(res.get("ok"), res)
        self.assertFalse(res.get("running"))
        self.assertEqual(res.get("mode"), "tag")
        self.assertEqual(res.get("query"), "test")
        self.assertEqual(res["progress"]["cards"], 2)
        self.assertTrue(res["items"][0]["added"],
                        "карточка уже сохранённого поста помечена")
        self.assertFalse(res["items"][1]["added"])

    def test_series_card_marks_saved_playlist(self):
        """Карточка серии HentaiChan: сохранённый плейлист = «уже в библиотеке»."""
        repo.ensure_playlist(self.api.db.conn,
                             {"platform": "hentaichan", "remote_id": "a",
                              "title": "Серия a"})
        fake = FakeHentaichan(
            {f"{FRONT}/catalog?q=&page=1": cards_text(_card("a"),
                                                      _card("b"))})
        patcher = mock.patch.object(sources, "_hentaichan_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        legal_mod.accept(adult=True, aup=True)
        res = self.load({"platform": "hentaichan", "force": True})
        self.assertTrue(res.get("ok"), res)
        self.assertTrue(res["items"][0]["added"],
                        "серия из playlists помечена")
        self.assertFalse(res["items"][1]["added"])

    def test_second_load_comes_from_cache(self):
        fake = FakeKemono({f"{HOST}/api/v1/posts": posts_reply("1")})
        patcher = mock.patch.object(sources, "_kemono_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        legal_mod.accept(adult=True, aup=True)
        first = self.load({"platform": "kemono"})
        self.assertEqual(first["source"], "site")
        second = self.api.site_catalog({"platform": "kemono"})
        self.assertTrue(second.get("done"), "кэш - без воркера")
        self.assertEqual(second["source"], "cache")
        self.assertEqual(len(fake.calls), 1)


if __name__ == "__main__":
    unittest.main()
