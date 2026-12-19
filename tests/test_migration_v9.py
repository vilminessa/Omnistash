"""v9 не теряет состав плейлистов: DROP TABLE при FK=ON каскадил playlist_items."""

import sqlite3
import unittest

from app import db as db_mod

PLAYLISTS_V8 = """
CREATE TABLE channels (id INTEGER PRIMARY KEY);
CREATE TABLE playlists (
    id             INTEGER PRIMARY KEY,
    platform       TEXT NOT NULL,
    remote_id      TEXT NOT NULL,
    title          TEXT,
    description    TEXT,
    channel_id     INTEGER,
    kind           TEXT NOT NULL DEFAULT 'remote',
    url            TEXT,
    item_count     INTEGER,
    sync_mode      TEXT NOT NULL DEFAULT 'partial',
    raw_json       TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    last_synced_at TEXT,
    storage_id     TEXT,
    account_id     TEXT,
    UNIQUE (platform, remote_id)
);
CREATE TABLE playlist_items (
    id          INTEGER PRIMARY KEY,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    video_id    INTEGER NOT NULL,
    position    INTEGER,
    removed_at  TEXT
);
"""


class TestMigrateV9(unittest.TestCase):
    def setUp(self):
        # Как у приложения: autocommit, иначе PRAGMA foreign_keys - no-op
        # внутри неявной транзакции.
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.executescript(PLAYLISTS_V8)
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute(
            "INSERT INTO playlists (platform, remote_id, created_at, updated_at) "
            "VALUES ('youtube', 'PL1', 'now', 'now')")
        self.conn.execute(
            "INSERT INTO playlist_items (playlist_id, video_id, position) "
            "VALUES (1, 10, 1)")
        # PRAGMA foreign_keys - no-op внутри транзакции; у приложения соединение
        # в autocommit, поэтому в тесте закрываем транзакцию вставок явно.
        self.conn.commit()

    def test_items_survive_and_fk_mode_restored(self):
        db_mod._migrate_v9(self.conn)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM playlist_items").fetchone()[0], 1,
            "состав плейлиста потерян каскадом DROP TABLE")
        self.assertEqual(
            self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1,
            "режим FK не возвращён после миграции")

    def test_repeat_is_idempotent(self):
        db_mod._migrate_v9(self.conn)
        # Обрыв после CREATE больше не блокирует старт приложения.
        db_mod._migrate_v9(self.conn)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0], 1)

    def test_crash_after_drop_playlists_finishes_on_retry(self):
        # Обрыв ровно между DROP playlists и RENAME: копия playlists_v9_new
        # готова, старой таблицы уже нет. Повтор обязан доделать подмену, а
        # не снести копию и упасть на INSERT из несуществующей playlists.
        class CrashAfterDrop:
            def __init__(self, conn):
                self._conn = conn

            def execute(self, sql, *args):
                result = self._conn.execute(sql, *args)
                if sql.strip() == "DROP TABLE playlists":
                    raise RuntimeError("обрыв питания")
                return result

        with self.assertRaises(RuntimeError):
            db_mod._migrate_v9(CrashAfterDrop(self.conn))
        self.assertFalse(db_mod._table_exists(self.conn, "playlists"))
        self.assertTrue(db_mod._table_exists(self.conn, "playlists_v9_new"))

        db_mod._migrate_v9(self.conn)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0], 1,
            "плейлист потерян: копия уничтожена повтором миграции")
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM playlist_items").fetchone()[0], 1,
            "состав плейлиста потерян")
        self.assertIsNotNone(self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' "
            "AND name='playlists_channel_idx'").fetchone(),
            "индекс каналов не пересоздан после RENAME")


if __name__ == "__main__":
    unittest.main()
