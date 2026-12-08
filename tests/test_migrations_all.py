"""Миграции от КАЖДОЙ исторической версии до последней (S-H5).

tests/test_migration.py проверяет отдельные шаги (v3, v4, v13, идемпотентность).
Здесь - весь путь: база на версии N (0..последняя) с данными доводится до
последней и обязана сохранить строку, остаться целой и не сломать FTS.
Повторная миграция на каждой версии ничего не меняет (идемпотентность).

Версия 0 - пустая база: весь путь миграций от нуля.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db as db_mod

LATEST = len(db_mod.MIGRATIONS)


def make_base(steps: int) -> tuple[Path, tempfile.TemporaryDirectory]:
    """База после первых `steps` миграций, с одной строкой видео (если можно)."""
    folder = tempfile.TemporaryDirectory(prefix="omnistash-mig-")
    path = Path(folder.name) / "library.db"
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:steps]:
            step(conn)
        conn.execute(f"PRAGMA user_version = {steps}")
        if steps >= 1:
            # Минимальный набор NOT NULL-колонок v1: строка должна выжить
            # все последующие перестройки таблицы.
            conn.execute(
                "INSERT INTO videos (key, platform, remote_id, title, "
                "raw_json, first_seen_at, updated_at) VALUES "
                "('youtube:vid000000001', 'youtube', 'vid000000001', "
                "'Тестовое видео', '{}', '2026-01-01T00:00:00', "
                "'2026-01-01T00:00:00')")
        conn.commit()
    finally:
        conn.close()
    return path, folder


class TestEveryVersionMigrates(unittest.TestCase):
    def test_every_version_reaches_latest_with_data(self):
        """S-H5: версии 0..последняя -> последняя, данные и FTS целы."""
        for steps in range(0, LATEST + 1):
            with self.subTest(steps=steps):
                path, folder = make_base(steps)
                try:
                    with mock.patch("app.db.db_path",
                                    return_value=path):
                        database = db_mod.Database()
                        try:
                            conn = database.conn
                            version = int(conn.execute(
                                "PRAGMA user_version").fetchone()[0])
                            self.assertEqual(version, LATEST)
                            self.assertEqual(conn.execute(
                                "PRAGMA integrity_check").fetchone()[0], "ok")
                            if steps >= 1:
                                row = conn.execute(
                                    "SELECT title FROM videos WHERE "
                                    "remote_id='vid000000001'").fetchone()
                                self.assertIsNotNone(
                                    row, "строка видео потеряна по пути миграций")
                                self.assertEqual(row["title"],
                                                 "Тестовое видео")
                                hits = conn.execute(
                                    "SELECT COUNT(*) n FROM videos_fts "
                                    "WHERE videos_fts MATCH 'Тестовое'"
                                ).fetchone()["n"]
                                self.assertGreaterEqual(
                                    hits, 1, "FTS не видит строку после миграций")
                            # Повторный прогон на готовой базе ничего не меняет.
                            database.migrate()
                            self.assertEqual(int(conn.execute(
                                "PRAGMA user_version").fetchone()[0]), LATEST)
                            self.assertEqual(conn.execute(
                                "PRAGMA integrity_check").fetchone()[0], "ok")
                        finally:
                            database.close()
                finally:
                    folder.cleanup()


if __name__ == "__main__":
    unittest.main()
