"""Сквозные сценарии пользователя через фасад (реестр docs/TEST-SCENARIOS.md).

Один тест = один путь, которым идёт человек: первый запуск -> хранилище ->
источник -> скан -> рестарт -> очередь -> синк. Сеть подменяется фикстурой,
качалка - заглушкой: проверяется связность путей и то, что состояние переживает
рестарт, а не сам YouTube. Каждый тест называет свой S-ID: поиск по номеру
находит и документ, и проверку.
"""

import time
from unittest import mock

from app import repo
from app.gui import Api
from tests.test_add_flow import PLAYLIST_URL, fixture_snapshot
from tests.test_gui import GuiCase


class _FakeWorker:
    """Заглушка качалки: считает запуски, но ничего не качает."""

    def __init__(self, *args, **kwargs):
        self.started = 0
        self.state = {"running": False, "done": 0, "failed": 0,
                      "attempted": 0, "current": None, "error": None}

    def start(self):
        self.started += 1
        return {"ok": True}

    def stop(self):
        self.state["running"] = False
        return {"ok": True}

    def wait(self, timeout=None):
        return True

    def retry_failed(self):
        return {"ok": True, "retried": 0}


class TestUserJourneys(GuiCase):
    def api(self) -> Api:
        return self.make_api()

    def patch_fetch(self, snapshot):
        """Площадка отвечает фикстурой: форма та же, что у sources.fetch_snapshot."""

        def fake_fetch(url, *args, **kwargs):
            on_progress = kwargs.get("on_progress")
            if on_progress:
                total = snapshot["total"]
                on_progress(0, total)
                on_progress(total, total)
            return snapshot

        patcher = mock.patch("app.gui.sources.fetch_snapshot",
                             side_effect=fake_fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_source(self, api: Api, snapshot, mode="partial") -> None:
        self.patch_fetch(snapshot)
        self.assertTrue(api.add_start({"url": PLAYLIST_URL,
                                       "mode": mode})["ok"])
        self.wait_phase(api, "confirm")
        self.assertTrue(api.add_confirm()["ok"])
        self.wait_phase(api, "done")
        api.add_close()

    # S-A1 --------------------------------------------------------------
    def test_first_run_without_storage_names_the_question(self):
        """S-A1: пустой профиль честно просит хранилище, а не молчит."""
        api = self.api()
        self.assertEqual(api.storages_list()["storages"], [])
        self.assertEqual(api.start_scan()["error"],
                         "Сначала добавьте папку-хранилище в настройках")
        # Первый запуск не выдумывает хранилище: его выбирает человек.
        self.assertEqual(api.storages_list()["default_storage_id"], "")

    # S-A13 -------------------------------------------------------------
    def test_journey_add_scan_and_restart_keep_library(self):
        """S-A13: источник -> файл в хранилище -> скан -> рестарт без потерь."""
        api = self.api()
        root = self.dir / "library"
        root.mkdir()
        storage = self.add_storage(api, root)

        self.add_source(api, fixture_snapshot(count=3))
        self.assertEqual(api.poll(0)["stats"]["total"], 3)

        # Файл одного из видео лежит в хранилище: скан узнаёт его по ID
        # в имени и привязывает к уже существующей строке, а не плодит дубль.
        (root / "vid000000002 - Видео 2.mp4").write_bytes(b"payload")
        started = api.start_scan()
        self.assertTrue(started.get("ok"), started)
        api._scan_thread.join(timeout=60)
        snap = api.poll(0)
        self.assertFalse(snap["scan"]["running"])
        self.assertEqual(snap["stats"]["total"], 3)
        self.assertEqual(snap["stats"]["downloaded"], 1)

        # Рестарт: новый Api на том же профиле видит ту же библиотеку.
        api._close()
        api2 = self.api()
        snap2 = api2.poll(0)
        self.assertEqual(snap2["stats"]["total"], 3)
        self.assertEqual(snap2["stats"]["downloaded"], 1)
        rows = api2.storages_list()["storages"]
        self.assertEqual([row["id"] for row in rows], [storage["id"]])

    # S-A4 --------------------------------------------------------------
    def test_journey_enqueue_after_restart_starts_worker(self):
        """S-A4: очередь переживает рестарт, а постановка будит качалку."""
        api = self.api()
        root = self.dir / "library"
        root.mkdir()
        storage = self.add_storage(api, root)
        self.add_source(api, fixture_snapshot(count=3))

        vid = api.db.conn.execute(
            "SELECT id FROM videos ORDER BY id LIMIT 1").fetchone()["id"]
        api._close()

        fake = _FakeWorker()
        with mock.patch("app.gui.DownloadWorker",
                        side_effect=lambda *a, **k: fake):
            api2 = self.api()
            result = api2.enqueue({"ids": [vid],
                                   "storage_id": storage["id"]})
            self.assertEqual(result["queued"], 1)
            self.assertGreaterEqual(fake.started, 1,
                                    "постановка в очередь не разбудила качалку")
            self.assertEqual(api2.poll(0)["stats"]["queued"], 1)

    # S-A2 --------------------------------------------------------------
    def test_journey_sync_after_restart_adds_new_entries(self):
        """S-A2: синк после рестарта догоняет новое и не дублирует старое."""
        api = self.api()
        root = self.dir / "library"
        root.mkdir()
        self.add_storage(api, root)
        self.add_source(api, fixture_snapshot(count=2))
        api._close()

        api2 = self.api()
        self.patch_fetch(fixture_snapshot(count=3))
        started = api2.sync_start()
        self.assertTrue(started.get("ok"), started)
        state = self.wait_sync(api2)
        self.assertEqual(state["new_total"], 1, state)
        self.assertEqual(api2.poll(0)["stats"]["total"], 3)


if __name__ == "__main__":
    import unittest
    unittest.main()
