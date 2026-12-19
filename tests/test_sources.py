"""Kemono-адаптер sources: HTTP JSON, конверты, пагинация, ошибки, медиа.

Сеть подменяется на `sources._kemono_open`: формы ответов - из документации
площадок (проверены 2026-12-10), наружу ни одного запроса.
"""

import json
import re
import struct
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app import sources

HOST = "https://kemono.cr"
PAW = "https://pawchive.pw"


def _post(post_id="101", **over):
    post = {
        "id": post_id,
        "user": "artist",
        "service": "patreon",
        "title": f"Пост {post_id}",
        "content": "<p>Описание</p>",
        "published": "2024-02-03T04:05:06",
        "file": {"name": "clip.mp4", "path": "/ab/cd/clip.mp4"},
        "attachments": [{"name": "extra.zip", "path": "/ab/cd/extra.zip"}],
        "tags": ["tag1", "tag2"],
    }
    post.update(over)
    return post


PROFILE = {"name": "Artist Name", "public_id": "artist", "post_count": 7,
           "service": "patreon"}


class _Reply:
    def __init__(self, payload: bytes):
        self.payload = payload

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeKemono:
    """Подмена сети: точный URL -> JSON/bytes/исключение."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self.routes:
            raise AssertionError(f"неожиданный запрос {url}")
        reply = self.routes[url]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            return _Reply(reply)
        return _Reply(json.dumps(reply, ensure_ascii=False).encode("utf-8"))


class KemonoCase(unittest.TestCase):
    def setUp(self):
        # Вежливая пауза 1 rps в тестах не нужна: проверяем логику, не время.
        self._interval = sources.KEMONO_INTERVAL
        sources.KEMONO_INTERVAL = 0
        self.addCleanup(setattr, sources, "KEMONO_INTERVAL", self._interval)

    def serve(self, routes) -> FakeKemono:
        fake = FakeKemono(routes)
        patcher = mock.patch.object(sources, "_kemono_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake


class TestHeaders(KemonoCase):
    def test_kemono_and_coomer_need_accept_text_css(self):
        fake = self.serve({f"{HOST}/api/v1/patreon/user/artist/profile":
                           PROFILE})
        sources.kemono_profile("kemono", "patreon", "artist")
        _, headers = fake.calls[0]
        # Без этого заголовка kemono/coomer отвечают 403.
        self.assertEqual(headers["Accept"], "text/css")
        self.assertTrue(headers["User-Agent"].startswith("Omnistash/"),
                        "медиахост требует идентифицируемый User-Agent")

    def test_media_headers_are_identifiable(self):
        headers = sources.kemono_media_headers()
        self.assertTrue(headers["User-Agent"].startswith("Omnistash/"))
        self.assertNotIn("Accept", headers)

    def test_pawchive_does_not_need_text_css(self):
        fake = self.serve({f"{PAW}/api/v1/fanbox/user/author/profile":
                           PROFILE})
        sources.kemono_profile("pawchive", "fanbox", "author")
        _, headers = fake.calls[0]
        self.assertNotEqual(headers.get("Accept"), "text/css")
        self.assertIn("Omnistash/", headers["User-Agent"])


class TestChannelPagination(KemonoCase):
    URL = f"{HOST}/api/v1/patreon/user/artist"

    def test_kemono_envelope_pages_by_50(self):
        first = [_post(str(i)) for i in range(50)]
        second = [_post(str(i)) for i in range(50, 60)]
        fake = self.serve({
            self.URL: {"count": 60, "true_count": 60, "posts": first},
            self.URL + "?o=50": {"count": 60, "true_count": 60,
                                 "posts": second},
        })
        progress = []
        posts = sources.kemono_channel_posts(
            "kemono", "patreon", "artist",
            on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(len(posts), 60)
        self.assertEqual([url for url, _ in fake.calls],
                         [self.URL, self.URL + "?o=50"])
        self.assertEqual(progress, [(50, 60), (60, 60)])

    def test_true_count_wins_over_capped_count(self):
        # count урезан 50 000, true_count - полный: прогресс не должен
        # врать про «пятьдесят тысяч» у большого канала.
        first = [_post(str(i)) for i in range(50)]
        self.serve({
            self.URL: {"count": 50000, "true_count": 123456, "posts": first},
            self.URL + "?o=50": {"count": 50000, "true_count": 123456,
                                 "posts": []},
        })
        progress = []
        sources.kemono_channel_posts(
            "kemono", "patreon", "artist",
            on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(progress[0], (50, 123456))

    def test_short_page_ends_the_list(self):
        fake = self.serve({
            self.URL: {"count": 2, "true_count": 2,
                       "posts": [_post("1"), _post("2")]},
        })
        posts = sources.kemono_channel_posts("kemono", "patreon", "artist")
        self.assertEqual([p["id"] for p in posts], ["1", "2"])
        self.assertEqual(len(fake.calls), 1, "короткая страница - конец списка")

    def test_pawchive_bare_array(self):
        url = f"{PAW}/api/v1/fanbox/user/author"
        first = [_post(str(i), service="fanbox") for i in range(50)]
        second = [_post(str(i), service="fanbox") for i in range(50, 53)]
        fake = self.serve({url: first, url + "?o=50": second})
        progress = []
        posts = sources.kemono_channel_posts(
            "pawchive", "fanbox", "author",
            on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(len(posts), 53)
        # У голого массива итог не заявлен: total честно 0 до конца.
        self.assertEqual(progress, [(50, 0), (53, 0)])
        _, headers = fake.calls[0]
        self.assertNotEqual(headers.get("Accept"), "text/css")

    def test_stop_between_pages_aborts(self):
        stop = threading.Event()
        first = [_post(str(i)) for i in range(50)]
        self.serve({
            self.URL: {"count": 100, "true_count": 100, "posts": first},
        })

        def progress(got, total):
            if got == 50:
                stop.set()          # «Отмена» пришла после первой страницы

        with self.assertRaises(sources.Aborted):
            sources.kemono_channel_posts("kemono", "patreon", "artist",
                                         on_progress=progress, stop=stop)


class TestPostAndProfile(KemonoCase):
    POST_URL = f"{HOST}/api/v1/patreon/user/artist/post/101"

    def test_envelope_merges_attachments_and_previews(self):
        extra = {"name": "pic.jpg", "path": "/ef/gh/pic.jpg"}
        self.serve({self.POST_URL: {
            "post": _post(),
            "attachments": [extra],
            "previews": [{"name": "thumb.jpg", "path": "/ij/kl/thumb.jpg"}],
            "videos": [],
            "props": {"title": "x"},
        }})
        post = sources.kemono_post("kemono", "patreon", "artist", "101")
        self.assertEqual(post["id"], "101")
        self.assertEqual(post["attachments"], [extra])
        self.assertEqual(post["previews"][0]["path"], "/ij/kl/thumb.jpg")

    def test_bare_object_pawchive(self):
        url = f"{PAW}/api/v1/fanbox/user/author/post/7"
        post = _post("7", service="fanbox", user="author",
                     file={"name": "x.jpg", "path": "/m/n/x.jpg",
                           "server": "https://n1.pawchive.pw"})
        self.serve({url: post})
        self.assertEqual(
            sources.kemono_post("pawchive", "fanbox", "author", "7"), post)

    def test_profile_fields(self):
        self.serve({f"{HOST}/api/v1/patreon/user/artist/profile": PROFILE})
        profile = sources.kemono_profile("kemono", "patreon", "artist")
        self.assertEqual(profile["name"], "Artist Name")
        self.assertEqual(profile["public_id"], "artist")
        self.assertEqual(profile["post_count"], 7)


class TestErrors(KemonoCase):
    URL = f"{HOST}/api/v1/patreon/user/artist/profile"

    def test_404_is_unavailable(self):
        self.serve({self.URL: urllib.error.HTTPError(
            self.URL, 404, "Not Found", {}, None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.kemono_profile("kemono", "patreon", "artist")
        self.assertEqual(ctx.exception.kind, "unavailable")
        self.assertIn("404", str(ctx.exception))

    def test_403_is_blocked(self):
        self.serve({self.URL: urllib.error.HTTPError(
            self.URL, 403, "Forbidden", {}, None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.kemono_profile("kemono", "patreon", "artist")
        self.assertEqual(ctx.exception.kind, "blocked")

    def test_network_error_is_blocked(self):
        self.serve({self.URL: urllib.error.URLError("Connection refused")})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.kemono_profile("kemono", "patreon", "artist")
        self.assertEqual(ctx.exception.kind, "blocked")
        self.assertIn("Connection refused", str(ctx.exception))

    def test_non_json_is_empty(self):
        self.serve({self.URL: b"<html>cloudflare</html>"})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.kemono_profile("kemono", "patreon", "artist")
        self.assertEqual(ctx.exception.kind, "empty")


class TestMedia(KemonoCase):
    def test_media_and_thumbnail_urls(self):
        self.assertEqual(sources.kemono_media_url("kemono", "/a/b.mp4"),
                         "https://kemono.cr/data/a/b.mp4")
        self.assertEqual(
            sources.kemono_media_url("coomer", "a/b.mp4", thumb=True),
            "https://coomer.st/thumbnail/data/a/b.mp4")
        self.assertEqual(
            sources.kemono_media_url("pawchive", "/c/d.jpg",
                                     server="https://n1.pawchive.pw"),
            "https://n1.pawchive.pw/c/d.jpg")
        self.assertEqual(
            sources.kemono_media_url("pawchive", "/c/d.jpg",
                                     server="n2.pawchive.pw"),
            "https://n2.pawchive.pw/c/d.jpg")
        self.assertIsNone(sources.kemono_media_url("kemono", None))

    def test_files_types_and_primary(self):
        post = _post(attachments=[{"name": "pic.jpg", "path": "/x/pic.jpg"},
                                  {"name": "notes.txt", "path": "/x/notes.txt"}])
        files = sources.kemono_files(post, "kemono")
        self.assertEqual([item["kind"] for item in files],
                         ["video", "image", "text"])
        self.assertEqual(sources._kemono_primary(files)["kind"], "video")
        self.assertEqual(files[0]["url"], "https://kemono.cr/data/ab/cd/clip.mp4")

    def test_text_only_post_is_named_honestly(self):
        post = _post(file={"name": "story.txt", "path": "/x/story.txt"},
                     attachments=[])
        info = sources._kemono_info(post, "kemono")
        self.assertEqual(info["ext"], "txt")
        self.assertNotIn("media_kind", info)
        self.assertIn("текстовый", info["format_note"])

    def test_audio_post_marks_media_kind(self):
        post = _post(file={"name": "track.mp3", "path": "/x/track.mp3"},
                     attachments=[])
        info = sources._kemono_info(post, "kemono")
        self.assertEqual(info["media_kind"], "audio")

    def test_info_metadata(self):
        info = sources._kemono_info(_post(), "kemono", PROFILE)
        self.assertEqual(info["id"], "patreon:artist:101")
        self.assertEqual(info["channel_id"], "patreon:artist")
        self.assertEqual(info["channel"], "Artist Name")
        self.assertEqual(info["title"], "Пост 101")
        self.assertEqual(info["description"], "<p>Описание</p>")
        self.assertEqual(info["upload_date"], "2024-02-03")
        self.assertEqual(info["tags"], ["tag1", "tag2"])
        self.assertEqual(info["webpage_url"],
                         "https://kemono.cr/patreon/user/artist/post/101")
        self.assertEqual(info["thumbnail"],
                         "https://kemono.cr/thumbnail/data/ab/cd/clip.mp4")

    def test_thumb_prefers_preview_server(self):
        post = _post(previews=[{"path": "/p/t.jpg",
                                "server": "https://n3.kemono.cr"}])
        self.assertEqual(sources._kemono_thumb(post, "kemono"),
                         "https://n3.kemono.cr/p/t.jpg")


class TestSnapshots(KemonoCase):
    CHANNEL_URL = "https://kemono.cr/patreon/user/artist"
    POST_URL = "https://kemono.cr/patreon/user/artist/post/101"

    def test_channel_snapshot(self):
        self.serve({
            f"{HOST}/api/v1/patreon/user/artist/profile": PROFILE,
            f"{HOST}/api/v1/patreon/user/artist":
                {"count": 2, "true_count": 2,
                 "posts": [_post("101"), _post("102")]},
        })
        progress = []
        snapshot = sources.fetch_snapshot(
            self.CHANNEL_URL,
            on_progress=lambda got, total: progress.append((got, total)))
        playlist = snapshot["playlist"]
        self.assertEqual(playlist["platform"], "kemono")
        self.assertEqual(playlist["remote_id"], "patreon:artist")
        self.assertEqual(playlist["kind"], "uploads")
        self.assertEqual(playlist["title"], "Artist Name")
        self.assertEqual(playlist["item_count"], 7)
        self.assertEqual(snapshot["total"], 7)
        self.assertEqual([entry["remote_id"] for entry in snapshot["entries"]],
                         ["patreon:artist:101", "patreon:artist:102"])
        self.assertEqual(snapshot["entries"][0]["channel"]["remote_id"],
                         "patreon:artist")
        self.assertEqual(progress, [(2, 2)])

    def test_video_snapshot_uses_single_post(self):
        self.serve({
            f"{HOST}/api/v1/patreon/user/artist/post/101": {
                "post": _post(),
                "attachments": [],
                "previews": [{"path": "/ij/kl/thumb.jpg"}],
                "videos": [],
                "props": {},
            },
            f"{HOST}/api/v1/patreon/user/artist/profile": PROFILE,
        })
        snapshot = sources.fetch_snapshot(self.POST_URL)
        self.assertEqual(snapshot["total"], 1)
        self.assertEqual(snapshot["playlist"]["kind"], "video")
        entry = snapshot["entries"][0]
        self.assertEqual(entry["remote_id"], "patreon:artist:101")
        self.assertEqual(entry["title"], "Пост 101")
        self.assertEqual(entry["uploaded_at"], "2024-02-03")
        self.assertEqual(entry["webpage_url"],
                         "https://kemono.cr/patreon/user/artist/post/101")

    def test_tag_listing(self):
        url = f"{HOST}/api/v1/posts?tag=test"
        self.serve({url: {"count": 2, "true_count": 2,
                          "posts": [_post("1"), _post("2")]}})
        snapshot = sources.fetch_kemono_listing("kemono", tag="test")
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual(snapshot["playlist"]["remote_id"], "tag:test")
        self.assertEqual(len(snapshot["entries"]), 2)
        self.assertEqual(snapshot["entries"][0]["remote_id"],
                         "patreon:artist:1")

    def test_tag_snapshot_routes_to_listing_not_ytdlp(self):
        # Ссылка на тег - обычный источник: снапшот собирается листингом
        # Kemono (прогресс и отмена - его же), yt-dlp не вызывается.
        url = f"{HOST}/api/v1/posts?tag=test"
        self.serve({url: {"count": 2, "true_count": 2,
                          "posts": [_post("1"), _post("2")]}})
        progress = []
        with mock.patch.object(
                sources, "_extract",
                side_effect=AssertionError("yt-dlp не должен вызываться")):
            snapshot = sources.fetch_snapshot(
                "https://kemono.cr/posts?tag=test",
                on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual(snapshot["playlist"]["remote_id"], "tag:test")
        self.assertEqual(len(snapshot["entries"]), 2)
        self.assertEqual(progress[-1], (2, 2))

    def test_tag_snapshot_honours_cancel(self):
        # Отмена add-flow доходит до листинга: запроса к площадке нет.
        stop = threading.Event()
        stop.set()
        self.serve({})
        with self.assertRaises(sources.Aborted):
            sources.fetch_snapshot("https://kemono.cr/posts?tag=test",
                                   stop=stop)

    def test_search_listing(self):
        url = f"{HOST}/api/v1/posts?q=hello"
        self.serve({url: {"count": 1, "true_count": 1,
                          "posts": [_post("5")]}})
        snapshot = sources.fetch_kemono_listing("kemono", query="hello")
        self.assertEqual(snapshot["playlist"]["kind"], "search")
        self.assertEqual(snapshot["playlist"]["remote_id"], "q:hello")

    def test_fetch_video_returns_composite_id(self):
        self.serve({
            f"{HOST}/api/v1/patreon/user/artist/post/101": _post(),
            f"{HOST}/api/v1/patreon/user/artist/profile": PROFILE,
        })
        info = sources.fetch_video(self.POST_URL)
        self.assertEqual(info["id"], "patreon:artist:101")
        self.assertEqual(info["channel_id"], "patreon:artist")

    def test_classify_needs_no_network(self):
        self.assertEqual(sources.classify(self.CHANNEL_URL)["kind"], "channel")
        self.assertEqual(sources.classify(self.POST_URL)["kind"], "video")


# ---------------------------------------------------------------------- #
#  Hitomi.la: gg.js, galleryinfo, nozomi, Referer, снапшоты и ошибки
# ---------------------------------------------------------------------- #

DATA = "https://ltn.gold-usergeneratedcontent.net"

# Форма живого gg.js: b - каталог CDN, s - hex-перестановка хвоста hash,
# m - switch по числу из s (возвращает 0/1; поддомен = 1 + m).
GG_JS = """'use strict';
gg = { m: function(g) {
var o = 0;
switch (g) {
case 2668:
case 1072:
case 3:
o = 1; break;
}
return o;
},
s: function(h) { var m = /(..)(.)$/.exec(h); return parseInt(m[2]+m[1], 16).toString(10); },
b: '1796936401/'
};
"""

GALLERY = {
    "id": 123456,
    "title": "Romaji Title",
    "japanese_title": "日本語タイトル",
    "type": "manga",
    "language": "english",
    "galleryurl": "/manga/romaji-title-english-123456.html",
    "date": "2024-02-03 04:05:06-05",
    "artists": [{"artist": "Some Artist",
                 "url": "/artist/some-artist-all.html"}],
    "groups": [],
    "parodys": [],
    "characters": [],
    "tags": [{"tag": "big breasts", "url": "/tag/x.html",
              "male": False, "female": True},
             {"tag": "sole male", "url": "/tag/y.html",
              "male": True, "female": False}],
    "files": [
        {"name": "001.jpg", "hash": "abc123", "width": 800, "height": 1200,
         "hasavif": False},
        {"name": "002.jpg", "hash": "0123456ca", "width": 800, "height": 1200,
         "hasavif": True},
    ],
}


def _gallery_js(gallery=None, prefix=True) -> bytes:
    gallery = GALLERY if gallery is None else gallery
    text = json.dumps(gallery, ensure_ascii=False)
    return (("var galleryinfo = " if prefix else "") + text + ";").encode(
        "utf-8")


def _gallery_url(gallery_id) -> str:
    return f"{DATA}/galleries/{gallery_id}.js"


class TestHitomiFormats(unittest.TestCase):
    """Чистые разборы: gg.js, galleryinfo, nozomi, заголовки."""

    def test_gg_fixture(self):
        gg = sources.parse_gg(GG_JS)
        self.assertEqual(gg.b, "1796936401/")
        # (..)(.)$ от "abc123" -> group2 '3' + group1 '12' = hex 312 = 786
        self.assertEqual(gg.s("abc123"), "786")
        self.assertEqual(gg.s("0123456ca"), "2668")
        self.assertEqual(gg.m("2668"), 1)
        self.assertEqual(gg.m(786), 0)

    def test_gg_media_urls(self):
        gg = sources.parse_gg(GG_JS)
        self.assertEqual(
            gg.media_url("abc123"),
            "https://w1.gold-usergeneratedcontent.net/"
            "1796936401/786/abc123.webp")
        # avif - a-поддомен; m=1 даёт номер 2
        self.assertEqual(
            gg.media_url("0123456ca", hasavif=True),
            "https://a2.gold-usergeneratedcontent.net/"
            "1796936401/2668/0123456ca.avif")
        self.assertEqual(
            gg.thumbnail_url("abc123"),
            "https://tn.gold-usergeneratedcontent.net/"
            "webpbigtn/3/12/abc123.webp")

    def test_gg_unknown_shape_is_honest(self):
        with self.assertRaises(ValueError):
            sources.parse_gg("var x = 1;")

    def test_galleryinfo_with_and_without_prefix(self):
        expected = GALLERY
        self.assertEqual(
            sources.parse_galleryinfo(_gallery_js().decode("utf-8")), expected)
        bare = json.dumps(GALLERY, ensure_ascii=False)
        self.assertEqual(sources.parse_galleryinfo(bare), expected)

    def test_galleryinfo_broken(self):
        for text in ("var galleryinfo = {oops;", "[]", ""):
            with self.assertRaises(ValueError, msg=text):
                sources.parse_galleryinfo(text)

    def test_nozomi_int32(self):
        data = struct.pack(">III", 1, 2, 4000000) + b"\x00"   # хвост - мусор
        self.assertEqual(sources.parse_nozomi(data),
                         ["1", "2", "4000000"])
        self.assertEqual(sources.parse_nozomi(b""), [])

    def test_nozomi_paths(self):
        self.assertEqual(
            sources.hitomi_nozomi_path("tag", "female:big breasts", "english"),
            "/tag/female:big%20breasts-english.nozomi")
        self.assertEqual(sources.hitomi_nozomi_path(None, "index", "all"),
                         "/index-all.nozomi")

    def test_referer_constant_and_headers(self):
        # CDN отдаёт 404 без Referer'а - константа одна на весь адаптер.
        self.assertEqual(sources.HITOMI_REFERER, "https://hitomi.la/")
        self.assertEqual(sources.hitomi_headers()["Referer"],
                         "https://hitomi.la/")
        self.assertNotIn("Range", sources.hitomi_headers())
        self.assertEqual(sources.hitomi_headers("bytes=0-3")["Range"],
                         "bytes=0-3")


class FakeHitomi:
    """Подмена сети: точный URL -> bytes/JSON/исключение."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self.routes:
            raise AssertionError(f"неожиданный запрос {url}")
        reply = self.routes[url]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            return _Reply(reply)
        return _Reply(json.dumps(reply, ensure_ascii=False).encode("utf-8"))


class HitomiCase(unittest.TestCase):
    def setUp(self):
        # gg.js кэшируется на процесс: тесты начинают с чистого кэша.
        self._gg = sources._hitomi_gg
        sources._hitomi_gg = None
        self.addCleanup(setattr, sources, "_hitomi_gg", self._gg)
        # Вежливая пауза 1 rps в тестах не нужна: проверяем логику, не время.
        self._interval = sources.HITOMI_INTERVAL
        sources.HITOMI_INTERVAL = 0
        self.addCleanup(setattr, sources, "HITOMI_INTERVAL", self._interval)

    def serve(self, routes) -> FakeHitomi:
        fake = FakeHitomi(routes)
        patcher = mock.patch.object(sources, "_hitomi_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake


class TestHitomiSnapshots(HitomiCase):
    URL = "https://hitomi.la/manga/romaji-title-english-123456.html"

    def test_gallery_snapshot(self):
        self.serve({_gallery_url(123456): _gallery_js(),
                    f"{DATA}/gg.js": GG_JS.encode("utf-8")})
        progress = []
        snapshot = sources.fetch_snapshot(
            self.URL,
            on_progress=lambda got, total: progress.append((got, total)))
        playlist = snapshot["playlist"]
        self.assertEqual(playlist["platform"], "hitomi")
        self.assertEqual(playlist["remote_id"], "123456")
        self.assertEqual(playlist["kind"], "video")
        self.assertEqual(playlist["item_count"], 2)   # число страниц
        self.assertEqual(progress, [(1, 1)])
        entry = snapshot["entries"][0]
        self.assertEqual(entry["remote_id"], "123456")
        # японское название - оригинал, приоритет у него
        self.assertEqual(entry["title"], "日本語タイトル")
        self.assertEqual(entry["uploaded_at"], "2024-02-03")
        self.assertEqual(entry["category"], "manga")
        self.assertEqual(entry["platform_tags"], ["big breasts", "sole male"])
        self.assertEqual(entry["channel"]["remote_id"], "artist:Some Artist")
        self.assertEqual(entry["webpage_url"],
                         "https://hitomi.la/galleries/123456.html")
        self.assertEqual(entry["media_kind"], "image")
        self.assertEqual(
            entry["thumb"],
            "https://tn.gold-usergeneratedcontent.net/"
            "webpbigtn/3/12/abc123.webp")
        raw = json.loads(entry["raw"])
        self.assertEqual(raw["language"], "english")
        self.assertEqual(raw["category"], "manga")
        self.assertEqual(raw["files"][0]["url"],
                         "https://w1.gold-usergeneratedcontent.net/"
                         "1796936401/786/abc123.webp")

    def test_anime_gallery_uses_streaming_video(self):
        anime = dict(GALLERY, type="anime", videofilename="episode 1.mp4")
        self.serve({_gallery_url(123456): _gallery_js(anime),
                    f"{DATA}/gg.js": GG_JS.encode("utf-8")})
        entry = sources.fetch_snapshot(self.URL)["entries"][0]
        self.assertIsNone(entry["media_kind"])     # аниме - видеодорожка
        self.assertEqual(
            json.loads(entry["raw"])["url"],
            "https://streaming.gold-usergeneratedcontent.net/"
            "videos/episode%201.mp4")

    def test_artist_channel_from_nozomi(self):
        ids = struct.pack(">II", 111, 222)
        self.serve({
            f"{DATA}/artist/Some%20Artist-all.nozomi": ids,
            _gallery_url(111): _gallery_js(dict(GALLERY, id=111)),
            # Удалённая со времён каталога галерея не валит весь канал.
            _gallery_url(222): urllib.error.HTTPError(
                _gallery_url(222), 404, "Not Found", {}, None),
            f"{DATA}/gg.js": GG_JS.encode("utf-8"),
        })
        progress = []
        snapshot = sources.fetch_snapshot(
            "https://hitomi.la/artist/Some%20Artist-all.html",
            on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(snapshot["playlist"]["kind"], "uploads")
        self.assertEqual(snapshot["playlist"]["remote_id"],
                         "artist:Some Artist:all")
        self.assertEqual(snapshot["playlist"]["channel"]["remote_id"],
                         "artist:Some Artist")
        self.assertEqual([e["remote_id"] for e in snapshot["entries"]],
                         ["111"])
        self.assertEqual(progress, [(1, 2), (2, 2)])

    def test_tag_listing(self):
        self.serve({
            f"{DATA}/tag/big%20breasts-all.nozomi": struct.pack(">I", 333),
            _gallery_url(333): _gallery_js(dict(GALLERY, id=333)),
            f"{DATA}/gg.js": GG_JS.encode("utf-8"),
        })
        snapshot = sources.fetch_hitomi_listing(
            "https://hitomi.la/tag/big%20breasts-all.html")
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual(snapshot["playlist"]["title"], "big breasts")
        self.assertEqual(snapshot["playlist"]["remote_id"],
                         "tag:big breasts:all")
        self.assertEqual([e["remote_id"] for e in snapshot["entries"]],
                         ["333"])

    def test_tag_snapshot_routes_to_listing(self):
        self.serve({
            f"{DATA}/tag/big%20breasts-all.nozomi": struct.pack(">I", 333),
            _gallery_url(333): _gallery_js(dict(GALLERY, id=333)),
            f"{DATA}/gg.js": GG_JS.encode("utf-8"),
        })
        with mock.patch.object(
                sources, "_extract",
                side_effect=AssertionError("yt-dlp не должен вызываться")):
            snapshot = sources.fetch_snapshot(
                "https://hitomi.la/tag/big%20breasts-all.html")
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual([e["remote_id"] for e in snapshot["entries"]],
                         ["333"])

    def test_nozomi_range_header(self):
        fake = self.serve({
            f"{DATA}/tag/x-english.nozomi": struct.pack(">II", 7, 8)})
        ids = sources.fetch_hitomi_nozomi("tag", "x", "english",
                                          start=1, count=2)
        self.assertEqual(ids, ["7", "8"])
        _, headers = fake.calls[0]
        self.assertEqual(headers["Range"], "bytes=4-11")

    def test_gg_is_cached_per_process(self):
        fake = self.serve({f"{DATA}/gg.js": GG_JS.encode("utf-8")})
        sources.fetch_hitomi_gg()
        sources.fetch_hitomi_gg()
        self.assertEqual(len(fake.calls), 1)

    def test_requests_carry_referer(self):
        fake = self.serve({_gallery_url(123456): _gallery_js()})
        sources.fetch_hitomi_galleryinfo(123456)
        _, headers = fake.calls[0]
        self.assertEqual(headers["Referer"], "https://hitomi.la/")

    def test_catalog_nozomi_is_read_with_range(self):
        # Снапшот каталога читает nozomi кусками, а не одним ответом.
        fake = self.serve({
            f"{DATA}/artist/Range%20Artist-all.nozomi":
                struct.pack(">II", 111, 222),
            _gallery_url(111): _gallery_js(dict(GALLERY, id=111)),
            _gallery_url(222): _gallery_js(dict(GALLERY, id=222)),
            f"{DATA}/gg.js": GG_JS.encode("utf-8"),
        })
        sources.fetch_snapshot(
            "https://hitomi.la/artist/Range%20Artist-all.html")
        nozomi = [(url, headers) for url, headers in fake.calls
                  if url.endswith(".nozomi")]
        self.assertEqual(len(nozomi), 1)
        self.assertEqual(nozomi[0][1]["Range"],
                         f"bytes=0-{sources.HITOMI_NOZOMI_CHUNK * 4 - 1}")

    def test_pause_is_one_rps(self):
        sources.HITOMI_INTERVAL = 1.0
        sources._hitomi_last_request = time.monotonic()
        with mock.patch.object(sources.time, "sleep") as sleep:
            sources._hitomi_pause()
        sleep.assert_called_once()


class RangeNozomi:
    """Nozomi с Range как у сервера: 416, когда начало за концом файла."""

    def __init__(self, data: bytes):
        self.data = data
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        match = re.match(r"bytes=(\d+)-(\d*)", headers.get("Range") or "")
        start = int(match.group(1)) if match else 0
        end = (int(match.group(2)) + 1 if match and match.group(2)
               else len(self.data))
        if start >= len(self.data):
            raise urllib.error.HTTPError(url, 416, "Range Not Satisfiable",
                                        {}, None)
        return _Reply(self.data[start:end])


class IgnoreRangeNozomi:
    """Сервер игнорирует Range: всегда отдаёт весь файл."""

    def __init__(self, data: bytes, limit: int = 10):
        self.data = data
        self.limit = limit
        self.calls = 0

    def __call__(self, url, headers, timeout):
        self.calls += 1
        if self.calls > self.limit:
            raise AssertionError("fetch_hitomi_nozomi_all зациклился")
        return _Reply(self.data)


class TestHitomiNozomiPaging(HitomiCase):
    """Куски nozomi: конец списка и сервер, игнорирующий Range."""

    def serve_fake(self, fake):
        patcher = mock.patch.object(sources, "_hitomi_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def test_range_past_end_is_empty(self):
        """416 за концом - пустой ответ: это конец списка, а не блокировка."""
        fake = self.serve_fake(RangeNozomi(struct.pack(">II", 7, 8)))
        self.assertEqual(
            sources.fetch_hitomi_nozomi("tag", "x", start=2, count=2), [])
        self.assertEqual(fake.calls[0][1]["Range"], "bytes=8-15")

    def test_range_past_end_on_exact_multiple_ends_the_list(self):
        """Длина ровно кратна чанку: следующий Range за концом - конец."""
        data = struct.pack(">IIII", 1, 2, 3, 4)   # ровно два куска по 2
        fake = self.serve_fake(RangeNozomi(data))
        with mock.patch.object(sources, "HITOMI_NOZOMI_CHUNK", 2):
            ids = sources.fetch_hitomi_nozomi_all("tag", "x")
        self.assertEqual(ids, ["1", "2", "3", "4"])
        self.assertEqual(fake.calls[-1][1]["Range"], "bytes=16-23",
                         "запрос за концом всё ещё с Range")

    def test_ignored_range_on_chunk_multiple_terminates(self):
        """Сервер отдаёт тот же кусок: цикл кончается по повтору первого id."""
        data = struct.pack(">II", 7, 8)           # ровно один кусок при CHUNK=2
        fake = self.serve_fake(IgnoreRangeNozomi(data))
        with mock.patch.object(sources, "HITOMI_NOZOMI_CHUNK", 2):
            ids = sources.fetch_hitomi_nozomi_all("tag", "x")
        self.assertEqual(ids, ["7", "8"], "повторный кусок не задвоился")
        self.assertEqual(fake.calls, 2, "повтор куска - конец, не вечный цикл")

    def test_ignored_range_oversized_chunk_terminates(self):
        """Range проигнорирован и список длиннее куска - один ответ и конец."""
        data = struct.pack(">III", 1, 2, 3)       # больше куска при CHUNK=2
        fake = self.serve_fake(IgnoreRangeNozomi(data))
        with mock.patch.object(sources, "HITOMI_NOZOMI_CHUNK", 2):
            ids = sources.fetch_hitomi_nozomi_all("tag", "x")
        self.assertEqual(ids, ["1", "2", "3"])
        self.assertEqual(fake.calls, 1)


class TestHitomiErrors(HitomiCase):
    def test_404_is_unavailable(self):
        url = _gallery_url(9)
        self.serve({url: urllib.error.HTTPError(url, 404, "Not Found", {},
                                               None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_hitomi_galleryinfo(9)
        self.assertEqual(ctx.exception.kind, "unavailable")
        self.assertIn("404", str(ctx.exception))

    def test_403_is_blocked(self):
        url = _gallery_url(9)
        self.serve({url: urllib.error.HTTPError(url, 403, "Forbidden", {},
                                               None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_hitomi_galleryinfo(9)
        self.assertEqual(ctx.exception.kind, "blocked")

    def test_network_error_is_blocked(self):
        url = _gallery_url(9)
        self.serve({url: urllib.error.URLError("Connection refused")})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_hitomi_galleryinfo(9)
        self.assertEqual(ctx.exception.kind, "blocked")
        self.assertIn("Connection refused", str(ctx.exception))

    def test_non_json_galleryinfo_is_empty(self):
        self.serve({_gallery_url(9): b"<html>cloudflare</html>"})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_hitomi_galleryinfo(9)
        self.assertEqual(ctx.exception.kind, "empty")

    def test_classify_needs_no_network(self):
        info = sources.classify("https://hitomi.la/reader/5.html#page-1")
        self.assertEqual(info["platform"], "hitomi")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "5")


# ---------------------------------------------------------------------- #
#  HentaiChan: разбор HTML/RSC по ключам данных, медиа, ошибки, пагинация
# ---------------------------------------------------------------------- #

FRONT = "https://hentaichan.cc"
CDN = "https://cdn.hentaichan.cc"

VIDEO_UUID = "01d1664b-4d93-48db-a555-c8262a2a38ee"
MEDIA_UUID = "a98dfff5-b632-4c02-b220-700b556d6dd2"
POSTER_UUID = "8598b019-0268-46c1-ba82-637b91e9d897"
PREVIEW_UUID = "bae9e5a1-b9e0-434b-8d9f-3b7e19e28cdb"
USER_UUID = "85b8f69c-df54-4b9f-a398-10ce3f6e4ae8"
IMAGE_UUID = "0005a63f-c13a-47af-9a47-3ca624c35177"
IMAGE_FILE = "6471e103-b4c8-40e3-ae29-afbb8f063be7"
IMAGE_USER = "d80bbc57-6611-4c8e-8177-5708520482ae"


def _hchan_html(*rows: str, ld: dict | None = None) -> str:
    """HTML Next.js: payload в self.__next_f.push + опциональный JSON-LD."""
    chunk = json.dumps([1, "\n".join(rows)], ensure_ascii=False)
    head = "<html><head><title>Страница</title>"
    if ld is not None:
        head += ('<script type="application/ld+json">'
                 + json.dumps(ld, ensure_ascii=False) + "</script>")
    return (head + "</head><body><script>self.__next_f.push("
            + chunk + ")</script></body></html>")


VIDEO_LD = {
    "@context": "https://schema.org", "@type": "VideoObject",
    "name": "Название видео", "description": "Описание видео",
    "uploadDate": "2026-10-19T12:00:58.048Z", "duration": "PT5S",
    "thumbnailUrl": f"{CDN}/thumb.jpg",
    "contentUrl": f"{CDN}/{MEDIA_UUID}.mp4",
}


def video_page() -> str:
    rows = [
        '1:["$","div",null,{"className":"x"}]',
        ('2:{"id":"%s","prompt":"tag1, tag2","videos":[{"id":"%s",'
         '"fileId":"%s","url":"%s/%s.mp4","posterUrl":"%s/%s.jpg",'
         '"previewUrl":"%s/%s.mp4","width":768,"height":1344,'
         '"duration":null}],"likes":14,"dislikes":4,"userReaction":null,'
         '"originalPrompt":"исходный промпт"}')
        % (VIDEO_UUID, VIDEO_UUID, MEDIA_UUID, CDN, MEDIA_UUID,
           CDN, POSTER_UUID, CDN, PREVIEW_UUID),
        ('3:{"id":"%s","kind":"user","name":"Автор","subtitle":"художник",'
         '"publicVideoId":"%s"}') % (USER_UUID, VIDEO_UUID),
        # Шум интерфейса: title элемента не должен стать названием записи.
        '4:["$","span",null,{"role":"img","title":"Том 3"}]',
    ]
    return _hchan_html(*rows, ld=VIDEO_LD)


def image_text() -> str:
    """Голый RSC (text/x-component): тот же разбор, что и HTML."""
    return "\n".join([
        ('1:{"id":"%s","prompt":"tag list","images":[{"id":15089,'
         '"fileId":"%s","url":"%s/%s.avif","width":1536,"height":2304,'
         '"srcSet":"%s/renditions/%s/v1/gen-sm.avif 320w, '
         '%s/renditions/%s/v1/gen-md.avif 640w",'
         '"backdropUrl":"%s/renditions/%s/v1/gen-sm.avif",'
         '"jpegUrl":"%s/renditions/%s/v1/gen-jpg.jpg"}],"likes":3,'
         '"dislikes":7,"userReaction":null,"originalPrompt":"промпт картинки"}')
        % (IMAGE_UUID, IMAGE_FILE, CDN, IMAGE_FILE, CDN, IMAGE_FILE,
           CDN, IMAGE_FILE, CDN, IMAGE_FILE, CDN, IMAGE_FILE),
        '2:{"title":"Теги","tags":[{"name":"long hair","slug":"long-hair"},'
        '{"name":"bed","slug":"bed"}]}',
        ('3:{"id":"%s","kind":"user","name":"Автор картинки",'
         '"publicImageId":"%s"}') % (IMAGE_USER, IMAGE_UUID),
    ])


MANGA_LD = {"@context": "https://schema.org", "@type": "Book",
            "name": "Манга 10", "description": "Описание серии",
            "url": f"{FRONT}/manga/-10"}


def manga_page() -> str:
    rows = [
        '1:{"mangaId":4814,"pages":21,"slug":"-10","viewer":"$@74"}',
        ('2:{"mangaId":4814,"tags":[{"id":125,"name":"Без цензуры",'
         '"slug":"bez-tsenzury","tip":"","is_sensitive":false},'
         '{"id":99,"name":"Сэтакон","slug":"setakon",'
         '"tip":"осторожно","is_sensitive":true}],"viewer":"$@74"}'),
        ('3:{"access":{"state":"free"},"readHref":"/read/-10",'
         '"chapter":{"translationId":4327,"mangaTitle":"10",'
         '"chapterLabel":"1","cover":"%s/cover.jpg"}}') % CDN,
        '4:{"translator":{"id":"499","name":"Kogane no Doragon"}}',
    ]
    return _hchan_html(*rows, ld=MANGA_LD)


def _card(slug: str, **over) -> dict:
    card = {
        "src": f"{CDN}/{slug}.jpg",
        "srcSet": (f"{CDN}/renditions/{slug}/v1/cover-xs.avif 160w, "
                   f"{CDN}/renditions/{slug}/v1/cover-md.avif 480w"),
        "name": f"Серия {slug}",
        "href": slug, "likes": 5, "views": 10,
        "comments": "$undefined", "earlyAccess": None, "isExclusive": False,
    }
    card.update(over)
    return card


def cards_text(*cards) -> str:
    return "1:" + json.dumps(list(cards), ensure_ascii=False)


class FakeHentaichan:
    """Подмена сети: точный URL -> текст/bytes/исключение."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self.routes:
            raise AssertionError(f"неожиданный запрос {url}")
        reply = self.routes[url]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            return _Reply(reply)
        return _Reply(str(reply).encode("utf-8"))


class HentaiChanCase(unittest.TestCase):
    def setUp(self):
        self._interval = sources.HENTAICHAN_INTERVAL
        sources.HENTAICHAN_INTERVAL = 0
        self.addCleanup(setattr, sources, "HENTAICHAN_INTERVAL",
                        self._interval)

    def serve(self, routes) -> FakeHentaichan:
        fake = FakeHentaichan(routes)
        patcher = mock.patch.object(sources, "_hentaichan_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def no_network(self):
        def refuse(*args, **kwargs):
            raise AssertionError("сеть при этом запросе запрещена")
        patcher = mock.patch.object(sources, "_hentaichan_open", new=refuse)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestHentaiChanFormats(unittest.TestCase):
    """Чистые разборы: HTML/RSC по ключам данных, медиа-URL, srcSet."""

    def test_video_html(self):
        data = sources.parse_hentaichan_video(video_page())
        self.assertEqual(data["public_video_id"], VIDEO_UUID)
        self.assertEqual(data["title"], "Название видео")
        self.assertEqual(data["description"], "Описание видео")
        self.assertEqual(data["upload_date"], "2026-10-19T12:00:58.048Z")
        # duration из videos[] пуст - берём ISO-длительность JSON-LD.
        self.assertEqual(data["duration"], 5)
        self.assertEqual(data["width"], 768)
        self.assertEqual(data["height"], 1344)
        self.assertEqual(data["likes"], 14)
        self.assertEqual(data["dislikes"], 4)
        self.assertEqual(data["content_url"], f"{CDN}/{MEDIA_UUID}.mp4")
        self.assertEqual(data["thumbnail_url"], f"{CDN}/thumb.jpg")
        self.assertEqual(data["recipient"]["name"], "Автор")

    def test_video_rsc_no_html(self):
        # Тот же payload без обёртки HTML: RSC-ответ разбирается так же.
        text = "\n".join([
            ('2:{"id":"%s","videos":[{"url":"%s/%s.mp4"}],"likes":1}')
            % (VIDEO_UUID, CDN, MEDIA_UUID),
        ])
        data = sources.parse_hentaichan_video(text)
        self.assertEqual(data["public_video_id"], VIDEO_UUID)
        self.assertEqual(data["content_url"], f"{CDN}/{MEDIA_UUID}.mp4")

    def test_image_rsc(self):
        data = sources.parse_hentaichan_image(image_text())
        self.assertEqual(data["public_image_id"], IMAGE_UUID)
        self.assertEqual(data["file_id"], IMAGE_FILE)
        self.assertEqual(data["width"], 1536)
        self.assertEqual(data["height"], 2304)
        self.assertEqual(data["likes"], 3)
        self.assertEqual(data["dislikes"], 7)
        self.assertEqual(data["tags"], ["long hair", "bed"])
        self.assertEqual(data["jpeg_url"],
                         f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-jpg.jpg")
        self.assertIn(f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-md.avif",
                      data["renditions"])
        self.assertEqual(data["srcset"][0],
                         f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-sm.avif")

    def test_manga_html(self):
        data = sources.parse_hentaichan_manga(manga_page())
        self.assertEqual(data["manga_id"], 4814)
        self.assertEqual(data["slug"], "-10")
        self.assertEqual(data["pages"], 21)
        self.assertEqual([tag["name"] for tag in data["tags"]],
                         ["Без цензуры", "Сэтакон"])
        self.assertTrue(data["tags"][1]["is_sensitive"])
        self.assertEqual(data["chapter"]["translationId"], 4327)
        self.assertEqual(data["read_href"], "/read/-10")
        self.assertEqual(data["translator"],
                         {"id": "499", "name": "Kogane no Doragon"})
        self.assertEqual(data["title"], "Манга 10")
        self.assertEqual(data["description"], "Описание серии")
        self.assertEqual(data["cover"], f"{CDN}/cover.jpg")

    def test_cards(self):
        cards = sources.parse_hentaichan_cards(
            cards_text(_card("a"), _card("b", isExclusive=True)))
        self.assertEqual([card["slug"] for card in cards], ["a", "b"])
        self.assertEqual(cards[0]["cover"],
                         f"{CDN}/renditions/a/v1/cover-md.avif")
        self.assertIsNone(cards[0]["comments"])    # "$undefined" -> None
        self.assertTrue(cards[1]["exclusive"])

    def test_media_urls(self):
        self.assertEqual(sources.hentaichan_media_url(f"{CDN}/x.mp4"),
                         f"{CDN}/x.mp4")
        self.assertEqual(sources.hentaichan_media_url("/x/y.mp4"),
                         f"{CDN}/x/y.mp4")
        self.assertEqual(sources.hentaichan_media_url("//cdn/x.jpg"),
                         "https://cdn/x.jpg")
        self.assertIsNone(sources.hentaichan_media_url(None))
        self.assertEqual(
            sources.hentaichan_cover_url(IMAGE_FILE, "lg"),
            f"{CDN}/renditions/{IMAGE_FILE}/v1/cover-lg.avif")
        self.assertIsNone(sources.hentaichan_cover_url(IMAGE_FILE, "xxl"))
        self.assertEqual(
            sources.hentaichan_gen_url(IMAGE_FILE, "sm"),
            f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-sm.avif")
        self.assertEqual(
            sources.hentaichan_gen_url(IMAGE_FILE, fmt="jpg"),
            f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-jpg.jpg")
        self.assertEqual(
            sources._hentaichan_srcset("a 1w, b 2w, a 3w"), ["a", "b"])

    def test_headers(self):
        headers = sources.hentaichan_headers()
        self.assertTrue(headers["User-Agent"].startswith("Omnistash/"))
        self.assertIn("text/html", headers["Accept"])
        self.assertNotIn("RSC", headers)
        rsc = sources.hentaichan_headers(rsc=True)
        self.assertEqual(rsc["RSC"], "1")
        self.assertEqual(rsc["Accept"], "text/x-component")


class TestHentaiChanFetch(HentaiChanCase):
    VIDEO_URL = f"{FRONT}/videos/{VIDEO_UUID}"
    IMAGE_URL = f"{FRONT}/images/{IMAGE_UUID}"

    def test_fetch_video(self):
        fake = self.serve({self.VIDEO_URL: video_page()})
        info = sources.fetch_video(self.VIDEO_URL)
        self.assertEqual(info["id"], f"video:{VIDEO_UUID}")
        self.assertEqual(info["url"], f"{CDN}/{MEDIA_UUID}.mp4")
        self.assertEqual(info["ext"], "mp4")
        self.assertEqual(info["title"], "Название видео")
        self.assertEqual(info["thumbnail"], f"{CDN}/thumb.jpg")
        self.assertEqual(info["webpage_url"], self.VIDEO_URL)
        self.assertNotIn("media_kind", info)     # это видео, не картинка
        _, headers = fake.calls[0]
        self.assertTrue(headers["User-Agent"].startswith("Omnistash/"))

    def test_fetch_image_marks_media_kind(self):
        self.serve({self.IMAGE_URL: image_text()})
        info = sources.fetch_video(self.IMAGE_URL)
        self.assertEqual(info["id"], f"image:{IMAGE_UUID}")
        self.assertEqual(info["media_kind"], "image")
        self.assertEqual(info["url"],
                         f"{CDN}/renditions/{IMAGE_FILE}/v1/gen-jpg.jpg")
        self.assertEqual(info["ext"], "jpg")
        self.assertEqual(info["tags"], ["long hair", "bed"])
        self.assertGreaterEqual(info["file_count"], 3)

    def test_video_snapshot(self):
        self.serve({self.VIDEO_URL: video_page()})
        snapshot = sources.fetch_snapshot(self.VIDEO_URL)
        self.assertEqual(snapshot["playlist"]["platform"], "hentaichan")
        self.assertEqual(snapshot["playlist"]["kind"], "video")
        self.assertEqual(snapshot["entries"][0]["remote_id"],
                         f"video:{VIDEO_UUID}")

    def test_read_page_is_never_requested(self):
        self.no_network()
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_video(f"{FRONT}/read/-10")
        self.assertEqual(ctx.exception.kind, "unsupported")
        self.assertIn("robots", str(ctx.exception).lower())

    def test_cookies_file_is_sent_only_for_own_host(self):
        path = _write_cookies(
            self, [".hentaichan.cc", "TRUE", "/", "TRUE", "0",
                   "session", "yes"],
            [".example.org", "TRUE", "/", "FALSE", "0", "other", "no"])
        fake = self.serve({self.VIDEO_URL: video_page()})
        sources.fetch_video(self.VIDEO_URL, settings={"cookies_file": path})
        _, headers = fake.calls[0]
        self.assertEqual(headers["Cookie"], "session=yes")

    def test_account_cookiefile_reaches_the_adapter(self):
        path = _write_cookies(
            self, [".hentaichan.cc", "TRUE", "/", "TRUE", "0",
                   "account", "yes"])
        fake = self.serve({self.VIDEO_URL: video_page()})
        with mock.patch.object(sources.google_auth, "temporary_cookiefile",
                               return_value=path), \
                mock.patch.object(sources.google_auth, "release_temp"):
            sources.fetch_snapshot(self.VIDEO_URL, account_id="acc")
        _, headers = fake.calls[0]
        self.assertEqual(headers["Cookie"], "account=yes")


class TestHentaiChanErrors(HentaiChanCase):
    URL = f"{FRONT}/videos/{VIDEO_UUID}"

    def test_404_is_unavailable(self):
        self.serve({self.URL: urllib.error.HTTPError(
            self.URL, 404, "Not Found", {}, None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_video(self.URL)
        self.assertEqual(ctx.exception.kind, "unavailable")
        self.assertIn("404", str(ctx.exception))

    def test_403_and_429_are_blocked(self):
        for code in (403, 429):
            self.serve({self.URL: urllib.error.HTTPError(
                self.URL, code, "Blocked", {}, None)})
            with self.assertRaises(sources.FetchError) as ctx:
                sources.fetch_video(self.URL)
            self.assertEqual(ctx.exception.kind, "blocked", code)

    def test_network_error_is_blocked(self):
        self.serve({self.URL: urllib.error.URLError("Connection refused")})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_video(self.URL)
        self.assertEqual(ctx.exception.kind, "blocked")
        self.assertIn("Connection refused", str(ctx.exception))

    def test_broken_parse_is_empty(self):
        self.serve({self.URL: b"<html>cloudflare</html>"})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_video(self.URL)
        self.assertEqual(ctx.exception.kind, "empty")


class TestHentaiChanSnapshots(HentaiChanCase):
    MANGA_URL = f"{FRONT}/manga/-10"
    AUTHOR_URL = f"{FRONT}/catalog/authors/x"

    def test_manga_playlist(self):
        self.serve({self.MANGA_URL: manga_page()})
        snapshot = sources.fetch_snapshot(self.MANGA_URL)
        playlist = snapshot["playlist"]
        self.assertEqual(playlist["platform"], "hentaichan")
        self.assertEqual(playlist["remote_id"], "-10")
        self.assertEqual(playlist["title"], "Манга 10")
        self.assertEqual(playlist["item_count"], 21)
        self.assertEqual(playlist["channel"]["remote_id"], "translator:499")
        entry = snapshot["entries"][0]
        self.assertEqual(entry["remote_id"], "chapter:4814:4327")
        self.assertEqual(entry["webpage_url"], f"{FRONT}/read/-10")
        self.assertEqual(entry["media_kind"], "image")

    def test_manga_url_drops_robots_disallowed_params(self):
        # ?sort= запрещён robots.txt - запрос идёт на канонический адрес.
        fake = self.serve({self.MANGA_URL: manga_page()})
        sources.fetch_snapshot(self.MANGA_URL + "?sort=date")
        self.assertEqual(fake.calls[0][0], self.MANGA_URL)

    def test_channel_catalog_paginates(self):
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            fake = self.serve({
                self.AUTHOR_URL + "?page=1":
                    cards_text(_card("a")),
                # Полная страница (1 из 1) - идём дальше, вторая пустая.
                self.AUTHOR_URL + "?page=2":
                    cards_text(),
            })
            snapshot = sources.fetch_snapshot(self.AUTHOR_URL)
        self.assertEqual([url for url, _ in fake.calls],
                         [self.AUTHOR_URL + "?page=1",
                          self.AUTHOR_URL + "?page=2"])
        playlist = snapshot["playlist"]
        self.assertEqual(playlist["kind"], "uploads")
        self.assertEqual(playlist["remote_id"], "author:x")
        self.assertEqual(playlist["channel"]["remote_id"], "author:x")
        self.assertEqual([entry["remote_id"] for entry in snapshot["entries"]],
                         ["a"])

    def test_catalog_query_and_pagination(self):
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 2):
            fake = self.serve({
                f"{FRONT}/catalog?q=test&page=1":
                    cards_text(_card("a"), _card("b")),
                f"{FRONT}/catalog?q=test&page=2":
                    cards_text(_card("c")),
            })
            result = sources.fetch_hentaichan_catalog("test", page=1,
                                                      pages=2)
        self.assertEqual([url for url, _ in fake.calls],
                         [f"{FRONT}/catalog?q=test&page=1",
                          f"{FRONT}/catalog?q=test&page=2"])
        self.assertEqual([card["slug"] for card in result["items"]],
                         ["a", "b", "c"])
        self.assertEqual(result["pages"], [1, 2])
        self.assertFalse(result["has_next"])

    def test_catalog_page_reports_next(self):
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 2):
            self.serve({f"{FRONT}/catalog?q=&page=1":
                        cards_text(_card("a"), _card("b"))})
            data = sources.hentaichan_catalog()
        self.assertTrue(data["has_next"])
        self.assertEqual([card["slug"] for card in data["items"]],
                         ["a", "b"])

    def test_tag_listing(self):
        url = f"{FRONT}/catalog/tags/ahegao"
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            self.serve({url + "?page=1": cards_text(_card("a")),
                        url + "?page=2": cards_text()})
            snapshot = sources.fetch_hentaichan_listing(url)
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual(snapshot["playlist"]["remote_id"], "tag:ahegao")
        self.assertEqual(snapshot["entries"][0]["remote_id"], "a")

    def test_tag_snapshot_routes_to_listing(self):
        url = f"{FRONT}/catalog/tags/ahegao"
        with mock.patch.object(sources, "HENTAICHAN_PAGE", 1):
            self.serve({url + "?page=1": cards_text(_card("a")),
                        url + "?page=2": cards_text()})
            with mock.patch.object(
                    sources, "_extract",
                    side_effect=AssertionError("yt-dlp не должен вызываться")):
                snapshot = sources.fetch_snapshot(url)
        self.assertEqual(snapshot["playlist"]["kind"], "tag")
        self.assertEqual(snapshot["playlist"]["remote_id"], "tag:ahegao")

    def test_page_url_keeps_query_but_drops_robots_disallowed(self):
        self.assertEqual(
            sources.hentaichan_page_url(
                f"{FRONT}/catalog?q=x&lang=ru&sort=date&order=asc&page=9", 3),
            f"{FRONT}/catalog?q=x&lang=ru&page=3")
        self.assertEqual(sources.hentaichan_page_url(f"{FRONT}/tag/x", 1),
                         f"{FRONT}/tag/x?page=1")
        self.assertEqual(sources.hentaichan_catalog_url("a b", 2),
                         f"{FRONT}/catalog?q=a%20b&page=2")


# ---------------------------------------------------------------------- #
#  Общие пределы HTTP-адаптеров, куки и kemono videos
# ---------------------------------------------------------------------- #


def _write_cookies(case, *rows) -> Path:
    """Netscape-файл кук для тестов; удаляется после теста."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                        encoding="utf-8")
    handle.write("# Netscape HTTP Cookie File\n")
    for row in rows:
        handle.write("\t".join(row) + "\n")
    handle.close()
    path = Path(handle.name)
    case.addCleanup(path.unlink, missing_ok=True)
    return path


class TestHttpLimits(unittest.TestCase):
    def test_timeout_is_one_constant(self):
        # Отдельной настройки таймаута в схеме нет - читать несуществующий
        # ключ socket_timeout нельзя, адаптеры берут общую константу.
        self.assertEqual(sources.HTTP_TIMEOUT, 25.0)
        self.assertEqual(sources._http_timeout(), 25.0)

    def test_kemono_videos_become_files(self):
        # videos - отдельный массив конверта поста, не только attachments.
        files = sources.kemono_files(
            {"videos": [{"name": "clip.mp4", "path": "/ab/clip.mp4"}]},
            "kemono")
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["kind"], "video")
        self.assertEqual(files[0]["ext"], "mp4")
        self.assertEqual(files[0]["url"],
                         "https://kemono.cr/data/ab/clip.mp4")

    def test_cookie_header_filters_domain(self):
        path = _write_cookies(
            self, [".pixiv.net", "TRUE", "/", "TRUE", "0", "PHPSESSID", "x"],
            [".example.org", "TRUE", "/", "FALSE", "0", "OTHER", "y"])
        self.assertEqual(sources._cookie_header(path, "www.pixiv.net"),
                         "PHPSESSID=x")
        self.assertIsNone(sources._cookie_header(path, "example.com"))
        self.assertIsNone(sources._cookie_header(None, "pixiv.net"))


# ---------------------------------------------------------------------- #
#  Pixiv: разбор AJAX-ответов, id-схемы, отказы, снапшоты
# ---------------------------------------------------------------------- #

PIX = "https://www.pixiv.net"
PIX_API = PIX + "/ajax"

ILLUSTR_100 = {
    "error": False, "message": "",
    "body": {
        "id": "100", "illustType": 0, "title": "Работа 100",
        "description": "Описание", "userId": "42", "userName": "Автор",
        "uploadDate": "2024-02-03T04:05:06+09:00", "pageCount": 2,
        "urls": {"thumb": "https://i.pximg.net/thumb.jpg",
                  "original": "https://i.pximg.net/img/100_p0.png"},
        "tags": {"tags": [{"tag": "tag1"}, {"tag": "tag2"}]},
    },
}
ILLUSTR_101 = {
    "error": False, "message": "",
    "body": dict(ILLUSTR_100["body"], id="101", title="Работа 101",
                illustType=1),
}
PAGES_100 = {
    "error": False, "message": "",
    "body": [
        {"urls": {"original": "https://i.pximg.net/img/100_p0.png"},
         "width": 800, "height": 1200},
        {"urls": {"original": "https://i.pximg.net/img/100_p1.jpg"},
         "width": 800, "height": 1200},
    ],
}
PROFILE_42 = {"error": False, "message": "",
              "body": {"userId": "42", "name": "Автор"}}
USER_ALL_42 = {"error": False, "message": "",
               "body": {"illusts": {"100": None, "101": None},
                        "manga": {"200": None},
                        "novels": {"300": None}}}


class FakePixiv:
    """Подмена сети: точный URL -> JSON/bytes/исключение."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self.routes:
            raise AssertionError(f"неожиданный запрос {url}")
        reply = self.routes[url]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            return _Reply(reply)
        return _Reply(json.dumps(reply, ensure_ascii=False).encode("utf-8"))


class PixivCase(unittest.TestCase):
    def setUp(self):
        self._interval = sources.PIXIV_INTERVAL
        sources.PIXIV_INTERVAL = 0
        self.addCleanup(setattr, sources, "PIXIV_INTERVAL", self._interval)

    def serve(self, routes) -> FakePixiv:
        fake = FakePixiv(routes)
        patcher = mock.patch.object(sources, "_pixiv_open", new=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake


class TestPixivFormats(unittest.TestCase):
    """Чистые разборы: info-dict, страницы, профиль, список работ."""

    def test_illust(self):
        data = sources.parse_pixiv_illust(ILLUSTR_100)
        self.assertEqual(data["id"], "100")
        self.assertEqual(data["kind"], "illust")
        self.assertEqual(data["title"], "Работа 100")
        self.assertEqual(data["user_id"], "42")
        self.assertEqual(data["page_count"], 2)
        self.assertEqual(data["tags"], ["tag1", "tag2"])
        self.assertEqual(data["thumbnail"], "https://i.pximg.net/thumb.jpg")
        # Голое тело без конверта разбирается так же.
        self.assertEqual(sources.parse_pixiv_illust(ILLUSTR_100["body"])["id"],
                         "100")
        # Без illustType тип не выдумывается - работа не собирается.
        self.assertIsNone(sources.parse_pixiv_illust(
            {"error": False, "body": {"id": "1"}})["kind"])
        self.assertEqual(sources.parse_pixiv_illust({"body": []}), {})

    def test_pages(self):
        pages = sources.parse_pixiv_pages(PAGES_100)
        self.assertEqual([page["url"] for page in pages],
                         ["https://i.pximg.net/img/100_p0.png",
                          "https://i.pximg.net/img/100_p1.jpg"])
        self.assertEqual(pages[1]["width"], 800)
        self.assertEqual(sources.parse_pixiv_pages({"body": None}), [])

    def test_profile_and_user_all(self):
        self.assertEqual(sources.parse_pixiv_profile(PROFILE_42),
                         {"user_id": "42", "name": "Автор",
                          "comment": None})
        self.assertEqual(sources.parse_pixiv_user_all(USER_ALL_42),
                         [("illust", "100"), ("illust", "101"),
                          ("manga", "200")])
        self.assertEqual(sources.parse_pixiv_user_all({"body": {}}), [])


class TestPixivFetch(PixivCase):
    ARTWORK = f"{PIX}/artworks/100"
    ROUTES = {f"{PIX_API}/illust/100": ILLUSTR_100,
              f"{PIX_API}/illust/100/pages": PAGES_100}

    def test_artwork_snapshot(self):
        fake = self.serve(self.ROUTES)
        snapshot = sources.fetch_snapshot(self.ARTWORK)
        playlist = snapshot["playlist"]
        self.assertEqual(playlist["platform"], "pixiv")
        self.assertEqual(playlist["kind"], "video")
        entry = snapshot["entries"][0]
        self.assertEqual(entry["remote_id"], "illust:100")
        self.assertEqual(entry["webpage_url"], self.ARTWORK)
        self.assertEqual(entry["channel"]["remote_id"], "user:42")
        self.assertEqual(entry["media_kind"], "image")
        self.assertEqual(len(json.loads(entry["raw"])["files"]), 2)
        self.assertEqual(snapshot["total"], 1)
        _, headers = fake.calls[0]
        self.assertEqual(headers["Referer"], "https://www.pixiv.net/")
        self.assertTrue(headers["User-Agent"].startswith("Mozilla/5.0"))
        self.assertNotIn("Cookie", headers)

    def test_manga_type_is_in_remote_id(self):
        self.serve({f"{PIX_API}/illust/101": ILLUSTR_101,
                    f"{PIX_API}/illust/101/pages": PAGES_100})
        snapshot = sources.fetch_snapshot(f"{PIX}/artworks/101")
        self.assertEqual(snapshot["entries"][0]["remote_id"], "manga:101")

    def test_cookie_file_adds_phpsessid(self):
        path = _write_cookies(
            self, [".pixiv.net", "TRUE", "/", "TRUE", "0", "PHPSESSID", "s"],
            [".example.org", "TRUE", "/", "FALSE", "0", "OTHER", "o"])
        fake = self.serve(self.ROUTES)
        sources.fetch_snapshot(self.ARTWORK, settings={"cookies_file": path})
        _, headers = fake.calls[0]
        self.assertEqual(headers["Cookie"], "PHPSESSID=s")

    def test_403_is_bot_with_cookie_hint(self):
        url = f"{PIX_API}/illust/100"
        self.serve({url: urllib.error.HTTPError(url, 403, "Forbidden", {}, None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_snapshot(self.ARTWORK)
        self.assertEqual(ctx.exception.kind, "bot")
        self.assertIn("PHPSESSID", str(ctx.exception))

    def test_404_is_unavailable(self):
        url = f"{PIX_API}/illust/100"
        self.serve({url: urllib.error.HTTPError(url, 404, "Not Found", {}, None)})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_snapshot(self.ARTWORK)
        self.assertEqual(ctx.exception.kind, "unavailable")

    def test_non_json_is_empty(self):
        self.serve({f"{PIX_API}/illust/100": b"<html>cloudflare</html>"})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_snapshot(self.ARTWORK)
        self.assertEqual(ctx.exception.kind, "empty")

    def test_error_envelope_is_unavailable(self):
        self.serve({f"{PIX_API}/illust/100":
                    {"error": True, "message": "見つかりません", "body": None}})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_snapshot(self.ARTWORK)
        self.assertEqual(ctx.exception.kind, "unavailable")

    def test_user_snapshot(self):
        self.serve({
            f"{PIX_API}/user/42": PROFILE_42,
            f"{PIX_API}/user/42/profile/all": USER_ALL_42,
            f"{PIX_API}/illust/100": ILLUSTR_100,
            f"{PIX_API}/illust/100/pages": PAGES_100,
            f"{PIX_API}/illust/101": ILLUSTR_101,
            f"{PIX_API}/illust/101/pages": PAGES_100,
            # Удалённую работу каталог всё ещё помнит - не валим автора.
            f"{PIX_API}/illust/200": urllib.error.HTTPError(
                f"{PIX_API}/illust/200", 404, "Not Found", {}, None),
        })
        progress = []
        snapshot = sources.fetch_snapshot(
            f"{PIX}/users/42",
            on_progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(snapshot["playlist"]["kind"], "uploads")
        self.assertEqual(snapshot["playlist"]["remote_id"], "user:42")
        self.assertEqual(snapshot["playlist"]["channel"]["remote_id"],
                         "user:42")
        self.assertEqual([entry["remote_id"] for entry in snapshot["entries"]],
                         ["illust:100", "manga:101"])
        self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])

    def test_user_snapshot_empty(self):
        self.serve({f"{PIX_API}/user/42": PROFILE_42,
                    f"{PIX_API}/user/42/profile/all":
                        {"error": False, "body": {}}})
        with self.assertRaises(sources.FetchError) as ctx:
            sources.fetch_snapshot(f"{PIX}/users/42")
        self.assertEqual(ctx.exception.kind, "empty")


class TestTagWithoutListing(unittest.TestCase):
    """Тег площадки без листинга отклоняется честно, а не уходит в yt-dlp."""

    def test_pornhub_tag_is_named_unsupported(self):
        with mock.patch.object(
                sources, "_extract",
                side_effect=AssertionError("yt-dlp не должен вызываться")):
            with self.assertRaises(sources.FetchError) as ctx:
                sources.fetch_snapshot(
                    "https://www.pornhub.com/video/tag/anal")
        self.assertEqual(ctx.exception.kind, "unsupported")
        self.assertIn("каталог", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
