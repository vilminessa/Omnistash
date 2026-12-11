"""Аватары каналов: URL из метаданных, has_avatar в дереве, data-URI фасада.

Аватар - картинка автора канала: URL приходит из info-dict, файл кладётся
в профиль по запросу окна, `channels.avatar_path` его запоминает. Сети в
наборе нет: скачивание подменяется фикстурой.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import avatars, metadata, repo
from app.db import Database
from app.gui import Api

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
UC = "UCaaaaaaaaaaaaaaaaaaaaaa"


class ProfileCase(unittest.TestCase):
    """Профиль (кэш аватаров, настройки, БД) - во временной папке."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch("app.paths.profile_dir", return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestAvatarUrl(unittest.TestCase):
    def test_entry_channel_carries_the_best_thumbnail(self):
        entry = {"id": "v1", "title": "Видео", "channel_id": UC,
                 "channel": "Автор",
                 "thumbnails": [
                     {"url": "https://i.ytimg.com/small.jpg", "width": 88},
                     {"url": "https://i.ytimg.com/big.jpg", "width": 900}]}
        data = metadata.flat_entry(entry, 1, platform="youtube")
        self.assertEqual(data["channel"]["avatar_url"],
                         "https://i.ytimg.com/big.jpg")

    def test_entry_channel_without_thumbnail_has_no_avatar(self):
        data = metadata.flat_entry(
            {"id": "v1", "title": "Видео", "channel_id": UC}, 1,
            platform="youtube")
        self.assertNotIn("avatar_url", data["channel"])

    def test_raw_roundtrip(self):
        raw = avatars.raw_with_avatar("https://example.invalid/a.png")
        self.assertEqual(avatars.url_from_raw(raw),
                         "https://example.invalid/a.png")
        self.assertIsNone(avatars.url_from_raw(None))
        self.assertIsNone(avatars.url_from_raw("не json"))
        self.assertIsNone(avatars.url_from_raw('{"avatar_url": "ftp://x"}'))

    def test_extension_by_signature(self):
        self.assertEqual(avatars.extension(PNG), ".png")
        self.assertEqual(avatars.extension(b"\xff\xd8\xff\xe0"), ".jpg")
        self.assertEqual(avatars.extension(b"\x00\x01"), ".img")


class TestTreeHasAvatar(ProfileCase):
    def setUp(self):
        super().setUp()
        self.db = Database(self.dir / "library.db")
        self.addCleanup(self.db.close)
        self.conn = self.db.conn

    def add_video(self, channel: dict) -> None:
        data = metadata.flat_entry(
            {"id": "v1", "title": "Видео", "channel_id": channel["remote_id"],
             "channel": channel.get("title"),
             "thumbnails": ([{"url": channel["avatar_url"], "width": 900}]
                            if channel.get("avatar_url") else [])},
            1, platform="youtube")
        repo.upsert_video(self.conn, data)

    def channel_row(self) -> dict:
        rows = repo.tree(self.conn)["channels"]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def test_has_avatar_when_url_is_known(self):
        self.add_video({"remote_id": UC, "title": "Автор",
                        "avatar_url": "https://example.invalid/a.jpg"})
        row = self.channel_row()
        self.assertIs(row["has_avatar"], True,
                      "URL аватара известен, а дерево говорит «нет»")
        self.assertNotIn("raw_json", row, "raw_json не должен уезжать в окно")

    def test_has_avatar_when_file_is_cached(self):
        self.add_video({"remote_id": UC, "title": "Автор"})
        self.conn.execute("UPDATE channels SET avatar_path='channel_1.png'")
        self.assertIs(self.channel_row()["has_avatar"], True)

    def test_no_avatar_is_false(self):
        self.add_video({"remote_id": UC, "title": "Автор"})
        self.assertIs(self.channel_row()["has_avatar"], False)


class TestGetChannelAvatar(ProfileCase):
    def setUp(self):
        super().setUp()
        for target, value in (("app.settings.settings_path",
                               self.dir / "settings.json"),
                              ("app.db.db_path", self.dir / "library.db"),
                              ("app.gui.log_path", self.dir / "omnistash.log")):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.api = Api()
        self.addCleanup(self.api._close)

    def add_channel(self, avatar_url=None) -> int:
        return repo.upsert_channel(self.api.db.conn, {
            "platform": "youtube", "remote_id": UC, "title": "Автор",
            "avatar_url": avatar_url})

    def test_downloads_once_and_returns_data_uri(self):
        channel_id = self.add_channel("https://example.invalid/a.png")
        with mock.patch.object(avatars, "fetch", return_value=PNG) as fetch:
            first = self.api.get_channel_avatar({"channel_id": channel_id})
            second = self.api.get_channel_avatar({"channel_id": channel_id})
        self.assertTrue(first.get("ok"), first)
        self.assertTrue(first["data"].startswith("data:image/png;base64,"),
                        first["data"][:40])
        self.assertEqual(first["data"], second["data"])
        fetch.assert_called_once()

    def test_network_failure_is_named(self):
        channel_id = self.add_channel("https://example.invalid/a.png")
        with mock.patch.object(avatars, "fetch", return_value=None):
            result = self.api.get_channel_avatar({"channel_id": channel_id})
        self.assertFalse(result.get("ok"), result)
        self.assertTrue(result.get("reason"), "отказ не назван")

    def test_unknown_channel_is_named(self):
        result = self.api.get_channel_avatar({"channel_id": 999})
        self.assertFalse(result.get("ok"))
        self.assertIn("не найден", result.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
