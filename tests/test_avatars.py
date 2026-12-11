"""Аватары каналов: URL из метаданных, has_avatar в дереве, data-URI фасада.

Аватар - картинка автора канала: URL приходит из info-dict, файл кладётся
в профиль по запросу окна, `channels.avatar_path` его запоминает. Сети в
наборе нет: скачивание подменяется фикстурой.
"""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import avatars, metadata, repo
from app.db import Database
from app.gui import Api

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PNG_2 = b"\x89PNG\r\n\x1a\n" + b"\x11" * 16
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

    def test_avatar_change_keeps_old_file_and_adds_version(self):
        """Новый URL аватара - новая версия; старый файл не тронут."""
        channel_id = self.add_channel("https://example.invalid/a.png")
        with mock.patch.object(avatars, "fetch", side_effect=[PNG, PNG_2]):
            first = self.api.get_channel_avatar({"channel_id": channel_id})
            self.api.db.conn.execute(
                "UPDATE channels SET raw_json=? WHERE id=?",
                (avatars.raw_with_avatar("https://example.invalid/b.png"),
                 channel_id))
            changed = self.api.get_channel_avatar({"channel_id": channel_id})
        self.assertTrue(first.get("ok"), first)
        self.assertTrue(changed.get("ok"), changed)
        self.assertNotEqual(first["data"], changed["data"])
        rows = repo.avatar_history(self.api.db.conn, "channel", channel_id)
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual([row["is_current"] for row in rows], [True, False])
        self.assertIn(rows[0]["sha256"][:8], rows[0]["path"])
        old_file = self.dir / "avatars" / rows[1]["path"]
        new_file = self.dir / "avatars" / rows[0]["path"]
        self.assertNotEqual(old_file, new_file, "старый файл перезаписан")
        self.assertEqual(old_file.read_bytes(), PNG, "старая картинка потеряна")
        self.assertEqual(new_file.read_bytes(), PNG_2)

    def test_same_image_from_new_url_does_not_add_version(self):
        """Дубль по sha256 не растёт, но URL версии освежается."""
        channel_id = self.add_channel("https://example.invalid/a.png")
        with mock.patch.object(avatars, "fetch", side_effect=[PNG, PNG]):
            self.api.get_channel_avatar({"channel_id": channel_id})
            self.api.db.conn.execute(
                "UPDATE channels SET raw_json=? WHERE id=?",
                (avatars.raw_with_avatar("https://example.invalid/b.png"),
                 channel_id))
            self.api.get_channel_avatar({"channel_id": channel_id})
        rows = repo.avatar_history(self.api.db.conn, "channel", channel_id)
        self.assertEqual(len(rows), 1, "одинаковая картинка - не новая версия")
        self.assertEqual(rows[0]["source_url"], "https://example.invalid/b.png")
        self.assertEqual(len(list((self.dir / "avatars").iterdir())), 1)


class TestGetAvatarHistory(ProfileCase):
    """Фасад get_avatar_history: data-URI, лимит, битые файлы, пустота."""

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

    def add_version(self, kind: str, subject_id: int, body: bytes) -> str:
        digest = avatars.sha256_bytes(body)
        path = self.dir / f"{kind}_{subject_id}_{digest[:8]}.png"
        path.write_bytes(body)
        repo.record_avatar(self.api.db.conn, kind, subject_id, str(path),
                           sha256=digest)
        return str(path)

    def test_empty_history_is_named(self):
        result = self.api.get_avatar_history({"kind": "channel", "id": 999})
        self.assertFalse(result.get("ok"), result)
        self.assertEqual(result.get("reason"), "история пуста")

    def test_returns_data_uri_newest_first(self):
        self.add_version("video", 7, PNG)
        self.add_version("video", 7, PNG_2)
        result = self.api.get_avatar_history({"kind": "video", "id": 7})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(len(result["items"]), 2)
        self.assertTrue(result["items"][0]["data"].startswith(
            "data:image/png;base64,"))
        self.assertGreaterEqual(result["items"][0]["captured_at"],
                                result["items"][1]["captured_at"])

    def test_limit_is_twenty_newest(self):
        for index in range(25):
            self.add_version("video", 7, PNG + bytes([index]))
        result = self.api.get_avatar_history({"kind": "video", "id": 7})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(len(result["items"]), 20)
        # Самая свежая версия - последняя записанная, а не первая.
        newest = self.api.db.conn.execute(
            """SELECT sha256 FROM avatar_history WHERE subject_id=7
                ORDER BY id DESC LIMIT 1""").fetchone()["sha256"]
        self.assertEqual(result["items"][0]["data"],
                         _data_uri_for(newest))

    def test_broken_file_is_skipped(self):
        self.add_version("video", 7, PNG)
        repo.record_avatar(self.api.db.conn, "video", 7,
                           str(self.dir / "нет-такого.png"),
                           sha256="b" * 64)
        result = self.api.get_avatar_history({"kind": "video", "id": 7})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(len(result["items"]), 1)

    def test_unknown_kind_and_id_are_rejected(self):
        self.assertFalse(self.api.get_avatar_history(
            {"kind": "person", "id": 1}).get("ok"))
        self.assertFalse(self.api.get_avatar_history(
            {"kind": "video", "id": 0}).get("ok"))


def _data_uri_for(sha256: str) -> str:
    """data-URI версии по её sha256 (те же тела, что пишет limit-тест)."""
    for index in range(25):
        body = PNG + bytes([index])
        if avatars.sha256_bytes(body) == sha256:
            return ("data:image/png;base64," +
                    base64.b64encode(body).decode("ascii"))
    raise AssertionError(f"нет картинки с хешем {sha256}")


if __name__ == "__main__":
    unittest.main()
