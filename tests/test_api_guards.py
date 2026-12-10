"""Стражы API-слоя по находкам ревью: гейты «человек у сервера»,
SSRF по хосту ссылки, атомарный старт воркеров и кривые int от клиента.

Всё проверяется через фасад Api без сети: подпроцессы wormhole и площадки
подменяются заглушками, планы/воркеры - mock, а HTTP-контекст - тем же
serve_context.http_call, что и у настоящего диспетчера.
"""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from app import data_api
from app import google_auth
from app import migrate as migrate_mod
from app import repack as repack_mod
from app import sources
from app import wormhole as wormhole_mod
from app.http import context as serve_context
from tests.test_add_flow import fixture_snapshot
from tests.test_google_account import netscape_fixture
from tests.test_gui import GuiCase, wait_until
from tests.test_migrate import MigrateCase
from tests.test_repack import RepackCase


def wait_for(predicate, timeout=2.0):
    """Ждать условие с малым интервалом; True - дождались."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class WormholeGuards(GuiCase):
    """path/dest wormhole - только человек у сервера; busy - атомарно."""

    def setUp(self):
        super().setUp()
        self.api = self.make_api()

    def test_send_path_is_refused_for_remote_http(self):
        with serve_context.http_call(peer="192.0.2.5", scopes=("mesh",)):
            res = self.api.wormhole_send({"path": "x.mp4"})
        self.assertIn("только человек у сервера", res.get("error", ""))
        self.assertFalse(self.api._wormhole_busy,
                         "отказ не должен занимать wormhole")

    def test_send_path_allowed_for_local_operator(self):
        legal_file = self.dir / "legal.json"
        with mock.patch("app.legal.legal_path", lambda: legal_file):
            self.api.legal_accept({"first_send": True})
            with mock.patch.object(wormhole_mod, "installed",
                                   return_value=False):
                with serve_context.http_call(peer="127.0.0.1",
                                             scopes=("server_config",)):
                    res = self.api.wormhole_send({"path": "x.mp4"})
        self.assertNotIn("только человек у сервера", res.get("error", ""))
        self.assertIn("не установлен", res.get("error", ""))

    def test_receive_dest_is_refused_for_remote_http(self):
        with mock.patch.object(wormhole_mod, "installed", return_value=True):
            with serve_context.http_call(peer="192.0.2.5", scopes=("mesh",)):
                res = self.api.wormhole_receive({"code": "7-a-b-c",
                                                 "dest": "C:/куда-то"})
        self.assertIn("только человек у сервера", res.get("error", ""))
        self.assertFalse(self.api._wormhole_busy)

    def test_receive_without_dest_still_reaches_the_busy_check(self):
        """Без dest удалённый клиент не отказывается по пути: приём идёт
        в папку по умолчанию (здесь - честный отказ «не установлен»)."""
        with mock.patch.object(wormhole_mod, "installed", return_value=False):
            with serve_context.http_call(peer="192.0.2.5", scopes=("mesh",)):
                res = self.api.wormhole_receive({"code": "7-a-b-c"})
        self.assertIn("не установлен", res.get("error", ""))

    def test_wormhole_run_reserves_busy_atomically(self):
        """Два одновременных вызова: работа стартует один раз."""
        started: list = []
        release = threading.Event()

        def work():
            started.append(1)
            release.wait(5)

        results: list = []

        def call():
            results.append(self.api._wormhole_run("test", work))

        with mock.patch.object(wormhole_mod, "installed", return_value=True):
            first = threading.Thread(target=call)
            first.start()
            self.assertTrue(wait_until(lambda: started and True, timeout=2,
                                       message="wormhole не стартовал"))
            second = threading.Thread(target=call)
            second.start()
            second.join(timeout=2)
            self.assertFalse(second.is_alive(), "второй вызов завис")
        self.assertEqual(len(started), 1, "запустилось две передачи")
        self.assertEqual(len([r for r in results if r.get("started")]), 1)
        self.assertEqual(len([r for r in results if r.get("error")]), 1)
        release.set()
        first.join(timeout=5)
        self.assertTrue(wait_for(lambda: not self.api._wormhole_busy))


class AccountGuards(GuiCase):
    """Импорт кук по path - только человек у сервера; text - обычный путь."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {
            "LOCALAPPDATA": tempfile.mkdtemp(prefix="ga_")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.api = self.make_api()

    def test_import_path_is_refused_for_remote_http(self):
        fixture = self.dir / "cookies.txt"
        fixture.write_text(netscape_fixture(), encoding="utf-8")
        with serve_context.http_call(peer="192.0.2.5", scopes=("accounts",)):
            res = self.api.account_import({"path": str(fixture)})
        self.assertIn("только человек у сервера", res.get("error", ""))
        self.assertEqual(google_auth.load_registry(), [],
                         "файл чужого клиента прочитан и стал аккаунтом")

    def test_import_text_works_from_remote_http(self):
        with serve_context.http_call(peer="192.0.2.5", scopes=("accounts",)):
            res = self.api.account_import({"text": netscape_fixture()})
        self.assertTrue(res.get("ok"), res)


class LinkHostGuards(GuiCase):
    """Чужой хост не считается YouTube и не уходит в yt-dlp/Data API."""

    def setUp(self):
        super().setUp()
        self.api = self.make_api()

    def test_add_start_refuses_foreign_host_before_network(self):
        with mock.patch("app.gui.sources.fetch_snapshot") as fetch:
            res = self.api.add_start(
                {"url": "https://evil.example/watch?v=dQw4w9WgXcQ"})
        self.assertEqual(res.get("kind"), "unsupported", res)
        self.assertIn("не поддерживается", res.get("error", ""))
        fetch.assert_not_called()
        self.assertEqual(self.api.poll(0)["add_flow"]["phase"], "idle")

    def test_add_start_keeps_audio_hosts_outside_the_registry(self):
        with mock.patch("app.gui.sources.fetch_snapshot",
                        side_effect=sources.FetchError("тест", kind="network")):
            res = self.api.add_start(
                {"url": "https://soundcloud.com/author/my-track"})
            self.assertTrue(res.get("ok"), res)
            flow = self.wait_phase(self.api, "error")
        self.assertIn("тест", flow.get("error", ""))

    def test_data_api_meta_refuses_foreign_host(self):
        with mock.patch.object(data_api, "meta") as meta:
            res = self.api.data_api_meta(
                {"url": "https://evil.example/watch?v=dQw4w9WgXcQ"})
        self.assertEqual(res.get("kind"), "unsupported", res)
        meta.assert_not_called()

    def test_data_api_meta_passes_only_the_recognized_video_id(self):
        answer = {"ok": True, "source": "scrape", "video": {},
                  "api_error": None, "api_kind": None}
        with mock.patch.object(data_api, "meta", return_value=answer) as meta:
            res = self.api.data_api_meta(
                {"url": "https://youtu.be/dQw4w9WgXcQ?t=42"})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(meta.call_args[0][0],
                         "https://www.youtube.com/watch?v=dQw4w9WgXcQ")


class MigrateStartRace(MigrateCase):
    """Старт переноса: проверка и флаг - один захват, план считается раз."""

    def test_concurrent_start_plans_once(self):
        made = self.make_library()
        request = {"video_ids": [made["vid"]],
                   "target_storage_id": self.storage_b["id"]}
        entered, release = threading.Event(), threading.Event()
        calls: list = []
        real_plan = migrate_mod.plan_move

        def slow_plan(*args, **kwargs):
            calls.append(1)
            entered.set()
            release.wait(5)
            return real_plan(*args, **kwargs)

        results: list = []
        with mock.patch("app.api.transfer.migrate_mod.plan_move",
                        side_effect=slow_plan):
            first = threading.Thread(
                target=lambda: results.append(self.api.migrate_start(request)))
            first.start()
            self.assertTrue(entered.wait(2), "план не начался")
            second = threading.Thread(
                target=lambda: results.append(self.api.migrate_start(request)))
            second.start()
            second.join(timeout=1)
            self.assertFalse(second.is_alive(), "второй старт ждал чужой план")
            release.set()
            first.join(5)
            second.join(5)
        self.assertEqual(len(calls), 1, "план посчитан дважды")
        self.assertEqual(len([r for r in results if r.get("ok")]), 1)
        self.assertEqual(len([r for r in results
                              if "уже идёт" in str(r.get("error", ""))]), 1)
        self.api._migrate_thread.join(30)

    def test_failed_start_releases_the_reservation(self):
        made = self.make_library()
        self.conn.execute("UPDATE files SET storage_id=? WHERE video_id=?",
                          (self.storage_b["id"], made["vid"]))
        res = self.api.migrate_start({
            "video_ids": [made["vid"]],
            "target_storage_id": self.storage_b["id"]})
        self.assertIn("Нечего переносить", res.get("error", ""))
        self.assertFalse(self.api._migrate.get("running"),
                         "отказ оставил резерв «идёт» навсегда")


class RepackStartRace(RepackCase):
    def test_concurrent_start_plans_once(self):
        self.make_video()
        entered, release = threading.Event(), threading.Event()
        calls: list = []
        real_plan = repack_mod.plan_repack

        def slow_plan(*args, **kwargs):
            calls.append(1)
            entered.set()
            release.wait(5)
            return real_plan(*args, **kwargs)

        results: list = []
        with mock.patch("app.api.transfer.repack_mod.plan_repack",
                        side_effect=slow_plan):
            first = threading.Thread(
                target=lambda: results.append(self.api.repack_start({})))
            first.start()
            self.assertTrue(entered.wait(2), "план не начался")
            second = threading.Thread(
                target=lambda: results.append(self.api.repack_start({})))
            second.start()
            second.join(timeout=1)
            self.assertFalse(second.is_alive(), "второй старт ждал чужой план")
            release.set()
            first.join(5)
            second.join(5)
        self.assertEqual(len(calls), 1, "план посчитан дважды")
        self.assertEqual(len([r for r in results if r.get("ok")]), 1)
        self.assertEqual(len([r for r in results
                              if "уже идёт" in str(r.get("error", ""))]), 1)
        self.api._repack_thread.join(30)


class VerifyStartRace(GuiCase):
    def test_concurrent_start_sets_the_flag_once(self):
        api = self.make_api()
        real_stop = api._verify_stop
        entered, release = threading.Event(), threading.Event()
        worker_release = threading.Event()
        clears: list = []

        class Hook:
            """Замена Event: clear() задерживается - окно гонки видно."""

            def clear(self):
                clears.append(1)
                entered.set()
                release.wait(5)
                real_stop.clear()

            def is_set(self):
                return real_stop.is_set()

            def set(self):
                real_stop.set()

        api._verify_stop = Hook()
        self.addCleanup(setattr, api, "_verify_stop", real_stop)

        def fake_verify(*args, **kwargs):
            worker_release.wait(5)
            return {"checked": 0, "total": 0, "broken_total": 0,
                    "filled": 0, "missing_total": 0, "broken": [],
                    "missing": []}

        results: list = []
        with mock.patch("app.api.verify.verify_mod.verify",
                        side_effect=fake_verify):
            first = threading.Thread(
                target=lambda: results.append(api.verify_start({})))
            first.start()
            self.assertTrue(entered.wait(2), "clear не вызван")
            second = threading.Thread(
                target=lambda: results.append(api.verify_start({})))
            second.start()
            # В старом коде второй вызов тоже доходит до clear (два захвата);
            # в новом - ждёт замок, и второго clear не будет.
            wait_for(lambda: len(clears) >= 2, timeout=0.5)
            release.set()
            first.join(5)
            second.join(5)
            worker_release.set()
            self.assertTrue(wait_for(lambda: not api._verify.get("running")))
        self.assertEqual(len([r for r in results if r.get("ok")]), 1)
        self.assertEqual(len([r for r in results if r.get("error")]), 1)


class AddConfirmRace(GuiCase):
    def test_double_confirm_starts_one_commit(self):
        api = self.make_api()
        api._add.update(phase="confirm", mode="partial",
                        storage_id=None, account_id=None)
        api._add_commit_worker = lambda: None
        real_start = api._start_commit
        entered = threading.Event()

        def slow_start(*args, **kwargs):
            entered.set()
            time.sleep(0.2)
            return real_start(*args, **kwargs)

        api._start_commit = slow_start
        results: list = []
        first = threading.Thread(
            target=lambda: results.append(api.add_confirm()))
        first.start()
        self.assertTrue(entered.wait(2), "старт записи не начался")
        second = threading.Thread(
            target=lambda: results.append(api.add_confirm()))
        second.start()
        first.join(5)
        second.join(5)
        self.assertEqual(len([r for r in results if r.get("ok")]), 1,
                         "два подтверждения запустили две записи")
        self.assertEqual(len([r for r in results if r.get("error")]), 1)


class BadIntGuards(GuiCase):
    """Кривой int от клиента - названный отказ, не 500."""

    def setUp(self):
        super().setUp()
        self.api = self.make_api()

    def test_catalog_more_bad_page_is_named(self):
        res = self.api.site_catalog_more({"platform": "youtube",
                                         "page": "не-число"})
        self.assertIn("error", res)

    def test_collection_methods_name_bad_ids(self):
        self.assertIn("error", self.api.collection_rename(
            {"id": "не-число", "name": "x"}))
        self.assertIn("error", self.api.collection_delete({"id": {}}))
        self.assertIn("error", self.api.collection_edit({"id": "abc"}))
        self.assertIn("error", self.api.collection_edit(
            {"id": 1, "add": ["x"]}))
        # Корректные целые (в т.ч. строкой, как из JSON клиента) работают.
        created = self.api.collection_create({"name": "Тест"})
        renamed = self.api.collection_rename(
            {"id": str(created["id"]), "name": "Новое"})
        self.assertTrue(renamed.get("ok"), renamed)


if __name__ == "__main__":
    unittest.main()
