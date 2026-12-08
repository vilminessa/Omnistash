"""Конкурентная запись в базу (S-A16): несколько потоков не получают
«database is locked».

Database держит соединение на поток (threading.local), а пишущие транзакции
открывает BEGIN IMMEDIATE. Тест держит именно тот сценарий, который ловил
регрессию 08.12.2026: транзакция сначала ЧИТАЕТ, потом пишет. С отложенным
BEGIN второй поток успевал закоммитить своё, и первая запись получала
SQLITE_BUSY мгновенно, мимо busy_timeout.
"""

import threading
import time
import unittest

from app import repo
from tests.test_gui import GuiCase


class TestConcurrentWriters(GuiCase):
    def _write_video(self, conn, tag: str) -> None:
        repo.upsert_video(conn, {
            "platform": "youtube", "remote_id": f"vid{tag}",
            "key": f"youtube:vid{tag}", "title": f"Видео {tag}",
            "webpage_url": f"https://youtu.be/vid{tag}",
            "raw_json": "{}", "origin": "test",
        })

    def test_reader_then_writer_waits_instead_of_busy(self):
        """S-A16: транзакция с чтением до записи не падает мимо busy_timeout."""
        api = self.make_api()
        outcomes: list[tuple[str, str]] = []
        lock = threading.Lock()

        def writer(tag: str, delay: float, hold: float) -> None:
            time.sleep(delay)
            try:
                with api.db.transaction() as conn:
                    # Чтение ДО записи - ровно форма commit_plan.
                    conn.execute("SELECT COUNT(*) FROM videos").fetchone()
                    time.sleep(hold)
                    self._write_video(conn, tag)
                with lock:
                    outcomes.append((tag, "ok"))
            except Exception as exc:  # noqa: BLE001 - отказ должен быть назван
                with lock:
                    outcomes.append((tag, str(exc)))

        first = threading.Thread(target=writer, args=("a", 0.0, 0.3))
        second = threading.Thread(target=writer, args=("b", 0.05, 0.0))
        first.start()
        second.start()
        first.join(timeout=30)
        second.join(timeout=30)
        self.assertFalse(first.is_alive() or second.is_alive(),
                         "пишущая транзакция зависла")
        self.assertEqual(sorted(outcomes), [("a", "ok"), ("b", "ok")],
                         "второй писатель получил отказ вместо ожидания")

    def test_parallel_writers_do_not_lose_rows(self):
        """S-A16: N потоков по M строк - все строки на месте, без locked."""
        api = self.make_api()
        errors: list[str] = []
        lock = threading.Lock()

        def worker(index: int) -> None:
            try:
                for step in range(15):
                    with api.db.transaction() as conn:
                        self._write_video(conn, f"{index}x{step}")
            except Exception as exc:  # noqa: BLE001
                with lock:
                    errors.append(f"{index}: {exc}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertEqual(errors, [], "параллельная запись получила отказ")
        total = api.db.conn.execute(
            "SELECT COUNT(*) AS n FROM videos").fetchone()["n"]
        self.assertEqual(total, 6 * 15, "часть параллельных записей потерялась")


if __name__ == "__main__":
    unittest.main()
