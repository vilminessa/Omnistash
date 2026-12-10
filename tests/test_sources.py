"""Kemono-адаптер sources: HTTP JSON, конверты, пагинация, ошибки, медиа.

Сеть подменяется на `sources._kemono_open`: формы ответов - из документации
площадок (проверены 2026-12-10), наружу ни одного запроса.
"""

import json
import threading
import unittest
import urllib.error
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


if __name__ == "__main__":
    unittest.main()
