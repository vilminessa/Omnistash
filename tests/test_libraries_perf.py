"""Бюджеты медиатек на синтетической базе 100k строк (L1.4).

Проверяется, что poll больше не платит за COUNT каждой медиатеки: дерево
отдаёт узлы навигации, счётчик читает libraries_list, а повторный счётчик на
неизменной базе берётся из кэша library_count.

Фикстура - 100k строк videos и три медиатеки (площадка, тип дорожки, тег).
Каналы намеренно не заводим: агрегат каналов в tree - отдельная известная
стоимость (docs/OPTIMIZATIONS.md, приоритет 1), и бюджеты здесь про медиатеки.
FTS-триггер на время заливки снят: меряем чтение, а не запись индекса, и
100k строк с ним заливались бы ~20 с на каждый прогон модуля.
"""

import tempfile
import time
import unittest
from pathlib import Path

from app import repo
from app.db import Database

ROWS = 100_000
TREE_BUDGET_MS = 50.0
PAGE_BUDGET_MS = 30.0
COUNT_BUDGET_MS = 30.0

PLATFORMS = ("youtube", "pornhub", "vk", "soundcloud")
KINDS = ("video", "audio", "image")
STATUSES = ("known", "downloaded", "queued")


def _fill(conn, rows):
    """100k строк videos одной транзакцией (FTS на время заливки снят)."""
    conn.execute("DROP TRIGGER IF EXISTS videos_fts_ai")
    data = [(f"k{i}", PLATFORMS[i % 4], f"r{i}", f"Title {i}",
             f"desc {i}", "2025-01-%02dT00:00:00" % (i % 28 + 1),
             60 + i % 3600, STATUSES[i % 3], KINDS[i % 3],
             "tag, rock" if i % 7 == 0 else "jazz")
            for i in range(rows)]
    conn.execute("BEGIN")
    conn.executemany(
        """INSERT INTO videos (key, platform, remote_id, title, description,
               uploaded_at, duration_s, status, media_kind, user_tags,
               origin, first_seen_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,'yt-dlp','2025-02-01','2025-02-01')""",
        data)
    conn.execute("COMMIT")


def _best(fn, repeat=3):
    """Минимум из repeat прогонов, мс: первый прогрев страничного кэша не в счёт."""
    best = None
    for _ in range(repeat):
        started = time.perf_counter()
        fn()
        elapsed = (time.perf_counter() - started) * 1000
        best = elapsed if best is None else min(best, elapsed)
    return best


class LibrariesPerfCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.db = Database(Path(cls._tmp.name) / "perf.db")
        conn = cls.db.conn
        _fill(conn, ROWS)
        cls.platform_lib = repo.library_create(conn, "YT", "mixed", {
            "version": 1, "rules": [
                {"field": "platform", "op": "in", "values": ["youtube"]}]})
        cls.media_lib = repo.library_create(conn, "Аудио", "music", {
            "version": 1, "rules": [
                {"field": "media_type", "op": "in", "values": ["audio"]}]})
        cls.tag_lib = repo.library_create(conn, "Рок", "music", {
            "version": 1, "rules": [
                {"field": "user_tag", "op": "contains", "values": ["rock"]}]})

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def test_tree_has_no_library_counts(self):
        conn = self.db.conn
        pool = repo.stats(conn)
        elapsed = _best(lambda: repo.tree(conn, pool=pool))
        self.assertLess(elapsed, TREE_BUDGET_MS,
                        f"дерево на 100k: {elapsed:.1f} мс")
        nodes = repo.tree(conn, pool=pool)["libraries"]
        self.assertEqual(len(nodes), 3)
        for node in nodes:
            self.assertEqual(set(node), {"id", "name", "preset"},
                             "COUNT медиатеки вернулся в poll-дерево")

    def test_first_page(self):
        conn = self.db.conn
        elapsed = _best(lambda: repo.list_videos(conn, limit=200))
        self.assertLess(elapsed, PAGE_BUDGET_MS,
                        f"первая страница на 100k: {elapsed:.1f} мс")

    def test_library_counter_cached(self):
        conn = self.db.conn
        # первый COUNT - честный скан (холодный кэш), бюджет - про повторный
        repo.library_count(conn, self.platform_lib)
        elapsed = _best(lambda: repo.library_count(conn, self.platform_lib))
        self.assertLess(elapsed, COUNT_BUDGET_MS,
                        f"счётчик медиатеки из кэша: {elapsed:.1f} мс")

    def test_counter_is_exact_on_100k(self):
        conn = self.db.conn
        expected = {
            self.platform_lib:
                conn.execute("SELECT COUNT(*) FROM videos WHERE platform='youtube'")
                .fetchone()[0],
            self.media_lib:
                conn.execute("SELECT COUNT(*) FROM videos WHERE media_kind='audio'")
                .fetchone()[0],
        }
        for lid, count in expected.items():
            self.assertEqual(repo.library_count(conn, lid), count)


if __name__ == "__main__":
    unittest.main()
