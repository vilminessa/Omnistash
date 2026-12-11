"""Pixiv-адаптер и честные фолбэки площадок (Б7).

Ссылка на работу не несёт её типа (illust/manga/ugoira), поэтому из
ссылки собирается только локатор "artwork:<id>", а составной remote_id
появляется после ответа API. Чужой площадке не подставляется
YouTube-адрес и YouTube-правила классификации.
"""

import unittest

from app import metadata, platforms


class TestPixivRegistry(unittest.TestCase):
    def test_host_maps_to_pixiv(self):
        for host in ("pixiv.net", "www.pixiv.net", "en.pixiv.net"):
            self.assertEqual(platforms.by_host(host)["id"], "pixiv", host)


class TestPixivHelpers(unittest.TestCase):
    def test_artwork_locator(self):
        self.assertEqual(metadata.pixiv_artwork_id("123"), "artwork:123")
        self.assertIsNone(metadata.pixiv_artwork_id("abc"))
        self.assertIsNone(metadata.pixiv_artwork_id(""))
        self.assertEqual(metadata.split_pixiv_artwork_id("artwork:123"), "123")
        self.assertIsNone(metadata.split_pixiv_artwork_id("illust:123"))

    def test_work_id_is_typed(self):
        self.assertEqual(metadata.pixiv_work_id("manga", "42"), "manga:42")
        self.assertIsNone(metadata.pixiv_work_id("video", "42"))
        self.assertIsNone(metadata.pixiv_work_id("illust", "x"))
        self.assertEqual(metadata.split_pixiv_work_id("ugoira:7"),
                         ("ugoira", "7"))
        self.assertIsNone(metadata.split_pixiv_work_id("artwork:7"))

    def test_channel_is_the_author(self):
        self.assertEqual(metadata.pixiv_channel_id("9"), "user:9")
        self.assertIsNone(metadata.pixiv_channel_id("x"))
        self.assertEqual(metadata.split_pixiv_channel_id("user:9"), "9")
        self.assertEqual(metadata.pixiv_channel_url("9"),
                         "https://www.pixiv.net/users/9")
        self.assertIsNone(metadata.pixiv_channel_url("x"))


class TestPixivClassify(unittest.TestCase):
    def test_artwork_is_video(self):
        for url in ("https://www.pixiv.net/artworks/123",
                    "https://www.pixiv.net/en/artworks/123"):
            info = metadata.classify_url(url)
            self.assertEqual(info["platform"], "pixiv", url)
            self.assertEqual(info["kind"], "video", url)
            self.assertEqual(info["video_id"], "artwork:123", url)

    def test_user_is_channel(self):
        info = metadata.classify_url("https://www.pixiv.net/users/456")
        self.assertEqual(info["kind"], "channel")
        self.assertEqual(info["channel_id"], "user:456")
        self.assertEqual(info["handle"], "456")

    def test_unchecked_forms_are_unknown(self):
        for url in ("https://www.pixiv.net/ranking.php",
                    "https://www.pixiv.net/artworks/abc"):
            info = metadata.classify_url(url)
            self.assertEqual(info["platform"], "pixiv", url)
            self.assertEqual(info["kind"], "unknown", url)


class TestHonestFallbacks(unittest.TestCase):
    def test_foreign_host_is_not_youtube(self):
        info = metadata.classify_url("https://x.com/someone/status/1")
        self.assertIsNone(info["platform"],
                          "чужой хост получил youtube-правила")

    def test_plain_text_keeps_youtube_default(self):
        info = metadata.classify_url("dQw4w9WgXcQ")
        self.assertEqual(info["platform"], "youtube")

    def test_video_url_does_not_invent_youtube(self):
        self.assertEqual(metadata.video_url("pixiv", "illust:5"),
                         "https://www.pixiv.net/artworks/5")
        self.assertIsNone(metadata.video_url("pixiv", "artwork:5"))
        self.assertIsNone(metadata.video_url("x", "123"),
                          "площадке без шаблона выдуман адрес")
        self.assertEqual(metadata.video_url("youtube", "abc"),
                         "https://www.youtube.com/watch?v=abc")

    def test_flat_entry_does_not_invent_youtube_url(self):
        row = metadata.flat_entry({"id": "1", "title": "t"}, 0,
                                  platform="x")
        self.assertIsNone(row["webpage_url"],
                          "площадке без шаблона подставлен youtube-адрес")


if __name__ == "__main__":
    unittest.main()
