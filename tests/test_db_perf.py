"""Оптимизации БД по замерам: индекс remote_id, узкий FTS-триггер, кэш обложек."""

import tempfile
import unittest
from pathlib import Path

from app import gui
from app.db import Database


class TestIndexAndTrigger(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = Database(Path(self._tmp.name) / "library.db")
        self.addCleanup(self.db.close)
        self.conn = self.db.conn

    def test_remote_id_index_exists_and_is_used(self):
        names = {row[0] for row in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='videos'")}
        self.assertIn("videos_remote_idx", names)
        plan = " ".join(
            str(row[-1]) for row in self.conn.execute(
                "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM videos "
                "WHERE remote_id='x'"))
        self.assertIn("videos_remote_idx", plan,
                      f"индекс есть, но план его не берёт: {plan}")

    def test_fts_trigger_only_on_indexed_columns(self):
        row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' "
            "AND name='videos_fts_au'").fetchone()
        self.assertIsNotNone(row, "FTS-триггер обновления пропал")
        self.assertIn("UPDATE OF title, description, user_tags", str(row[0]),
                      "триггер снова переписывает FTS на любой UPDATE videos")


class TestThumbCache(unittest.TestCase):
    def test_lru_by_bytes(self):
        cache = gui._ThumbCache(limit_bytes=10)
        cache.put(("a", 1, 1), "12345")
        cache.put(("b", 1, 1), "12345")
        self.assertEqual(cache.get(("a", 1, 1)), "12345")
        cache.put(("c", 1, 1), "12345")
        self.assertIsNone(cache.get(("b", 1, 1)),
                          "старшая запись не вытеснена по байтам")
        self.assertIsNotNone(cache.get(("a", 1, 1)))


if __name__ == "__main__":
    unittest.main()
