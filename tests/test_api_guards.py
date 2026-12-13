"""Стражы API-слоя по находкам ревью: гейты «человек у сервера»,
SSRF по хосту ссылки, атомарный старт воркеров и кривые int от клиента.

Всё проверяется через фасад Api без сети: подпроцессы wormhole и площадки
подменяются заглушками, планы/воркеры - mock, а HTTP-контекст - тем же
serve_context.http_call, что и у настоящего диспетчера.
"""

import json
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
from app import repo
from app import sources
from app import wormhole as wormhole_mod
from app.http import context as serve_context
from app.mesh import client as mesh_client
from app.mesh import fetch as mesh_fetch_mod
from app.mesh import identity as mesh_identity
from app.mesh import manifest as mesh_manifest
from app.mesh import pacing as mesh_pacing
from app.mesh import server as mesh_server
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


class GroupCollectionGuards(GuiCase):
    """L1.5: группа в папку - id разрешает сервер, пропавшие строки не считаются."""

    def setUp(self):
        super().setUp()
        self.api = self.make_api()

    def _track(self, name, artist, album):
        vid, _ = repo.upsert_video(self.api.db.conn, {
            "platform": "youtube", "remote_id": f"vid-{name}",
            "key": f"youtube:vid-{name}", "title": name})
        repo.record_file(
            self.api.db.conn, vid, f"D:/lib/{name}.mp3", "video",
            size=10, mtime=1.0,
            format_json=json.dumps({"media": "audio", "artist": artist,
                                    "album": album}))
        return vid

    def _links(self, cid):
        return self.api.db.conn.execute(
            "SELECT COUNT(*) n FROM collection_items WHERE collection_id=?",
            (cid,)).fetchone()["n"]

    def _add_group(self, cid):
        return self.api.collection_edit({
            "id": cid,
            "add_group": {"level": "album", "artist": "Меломан",
                          "album": "Ромашка"},
            "list": {"scope": {"type": "pool"}, "exclude_adult": True},
        })

    def test_group_add_resolves_the_whole_group(self):
        ids = [self._track(f"Т{i}", "Меломан", "Ромашка") for i in range(3)]
        self._track("Чужой", "Другой", "Ромашка")
        cid = repo.collection_create(self.api.db.conn, "Папка")
        res = self._add_group(cid)
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["added"], 3)
        self.assertEqual(res["group_total"], 3,
                         "ответ не назвал состав группы")
        # Повтор идемпотентен: связи не удваиваются.
        again = self._add_group(cid)
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["group_total"], 3)
        self.assertEqual(self._links(cid), len(ids),
                         "N строк группы != N связей collection_items")

    def test_group_without_list_context_is_named(self):
        cid = repo.collection_create(self.api.db.conn, "Папка")
        res = self.api.collection_edit(
            {"id": cid, "add_group": {"level": "artist", "artist": "X"}})
        self.assertIn("error", res)
        self.assertEqual(self._links(cid), 0,
                         "группа без контекста списка всё равно что-то связала")

    def test_missing_rows_are_not_counted(self):
        vid = self._track("Есть", "Меломан", "Ромашка")
        cid = repo.collection_create(self.api.db.conn, "Папка")
        res = self.api.collection_edit({"id": cid, "add": [vid, 999999]})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["added"], 1,
                         "пропавшая строка посчитана связью (или уронила вставку)")
        self.assertEqual(self._links(cid), 1)


class MeshFetchLimits(GuiCase):
    """Находка ревью: лимиты переноса из настроек доходят до client.fetch.

    Путь проверяется целиком - API-метод -> app.mesh.fetch -> client.fetch;
    подменяются только сетевые части (сбор манифестов и сам перенос), а
    лимиты остаются настоящими: из настроек в аргументы загрузки.
    """

    def setUp(self):
        super().setUp()
        self.api = self.make_api()
        patcher = mock.patch.object(mesh_identity, "profile_dir",
                                   lambda: self.dir / "profile")
        patcher.start()
        self.addCleanup(patcher.stop)
        mesh_identity.reset_cache()
        self.addCleanup(mesh_identity.reset_cache)
        self.addr = "127.0.0.1:9"
        self.digest = "sha256:" + "ab" * 32
        self.manifest = mesh_manifest.build(
            "vid000000001", self.digest, 10,
            synced_at="2026-10-11T09:00:00")

    def _drive(self, start, *, max_mb, rate_mbit):
        """Настроить лимиты, выполнить start() и вернуть kwargs client.fetch."""
        self.api._current_settings = lambda: {
            "mesh_enabled": True,
            "mesh_max_mb": max_mb,
            "mesh_rate_mbit": rate_mbit,
            "dest_dir": str(self.dir / "dest"),
            "mesh_peers": "",
        }
        calls: list = []

        def fake_fetch(remote_id, addr, part_path, **kwargs):
            calls.append({"remote_id": remote_id, "addr": addr, **kwargs})
            raise RuntimeError("тест: перенос остановлен")

        with mock.patch.object(mesh_client, "collect_manifests",
                               return_value=[(self.addr, self.manifest)]), \
                mock.patch.object(mesh_client, "fetch",
                                  side_effect=fake_fetch), \
                mock.patch.object(mesh_fetch_mod, "network_sources",
                                  return_value=([self.addr], {})):
            answer = start()
            thread = self.api._mesh_thread
            # Ждём воркер, пока подмены живы: иначе поток доработает
            # уже с настоящей сетью и настоящим client.fetch.
            thread.join(10)
        self.assertFalse(thread.is_alive(), "воркер завис")
        self.assertEqual(len(calls), 1, answer)
        return calls[0]

    def test_network_fetch_receives_settings_limits(self):
        call = self._drive(
            lambda: self.api.mesh_request_video(
                {"url": "https://youtu.be/dQw4w9WgXcQ"}),
            max_mb=3, rate_mbit=8)
        self.assertEqual(call["max_bytes"], 3 * 1024 * 1024)
        self.assertEqual(call["rate_bps"], 8 * 1_000_000 // 8)

    def test_friend_fetch_receives_settings_limits(self):
        call = self._drive(
            lambda: self.api.catalog_restore_friend(
                {"remote_id": "vid000000001",
                 "origin": self.manifest["pubkey"],
                 "addr": self.addr, "title": "Клип"}),
            max_mb=3, rate_mbit=8)
        self.assertEqual(call["max_bytes"], 3 * 1024 * 1024)
        self.assertEqual(call["rate_bps"], 8 * 1_000_000 // 8)
        # «Стоп» доходит до самой загрузки: restore_friend принимал stop,
        # но раньше не передавал его в client.fetch.
        self.assertIs(call["stop"], self.api._mesh_stop)

    def test_zero_limits_mean_unlimited(self):
        call = self._drive(
            lambda: self.api.mesh_request_video(
                {"url": "https://youtu.be/dQw4w9WgXcQ"}),
            max_mb=0, rate_mbit=0)
        self.assertEqual(call["max_bytes"], 0)
        self.assertEqual(call["rate_bps"], 0)


class MeshApplySettingsSnapshot(GuiCase):
    """_mesh_apply: лимиты переноса - из одного снимка настроек.

    settings_save параллельно очищает и заново заполняет общий кэш
    (settings.reload_if_changed меняет тот же dict). Без снимка второй
    лимит читался бы уже из пустого/нового кэша и мог стать 0 (= без
    лимита) - сервер получил бы другие значения, чем в настройках.
    """

    def test_server_gets_the_snapshot_not_the_refilled_cache(self):
        api = self.make_api()
        port = 38600
        live = {"mesh_enabled": False, "mesh_port": port,
                "mesh_max_mb": 5, "mesh_rate_mbit": 16,
                "mesh_upnp": False}
        api._current_settings = lambda: live
        api._mesh_port = port
        api._server_limits = (1, 1)   # другие - сервер пересоздаётся
        captured: dict = {}

        class FakeServer:
            running = False

            def __init__(self, db, port, **kwargs):
                captured.update(kwargs)

            def start(self):
                return port

            def stop(self):
                pass

        real_mb = mesh_pacing.mb_to_bytes

        def refill_cache(value):
            # То же, что делает settings_save в соседнем потоке: clear + load.
            live.clear()
            live.update({"mesh_enabled": False, "mesh_port": port,
                         "mesh_max_mb": 7, "mesh_rate_mbit": 24,
                         "mesh_upnp": False})
            return real_mb(value)

        with mock.patch.object(mesh_server, "PeerServer", FakeServer), \
                mock.patch.object(mesh_pacing, "mb_to_bytes",
                                  side_effect=refill_cache):
            api._mesh_apply()
        self.assertEqual(captured["max_bytes"], 5 * 1024 * 1024)
        self.assertEqual(captured["rate_bps"], 16 * 1_000_000 // 8)
        self.assertEqual(api._server_limits, (5 * 1024 * 1024,
                                             16 * 1_000_000 // 8))


class MeshRequestReservation(GuiCase):
    """Два одновременных запроса к участникам: резерв «идёт» - один."""

    def test_concurrent_friend_fetch_reserves_once(self):
        api = self.make_api()
        api._current_settings = lambda: {
            "mesh_enabled": True, "dest_dir": str(self.dir / "dest")}
        real_stop = api._mesh_stop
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

        api._mesh_stop = Hook()
        self.addCleanup(setattr, api, "_mesh_stop", real_stop)
        calls: list = []

        def fake_restore(*args, **kwargs):
            calls.append(1)
            worker_release.wait(5)
            return False

        request = {"remote_id": "vid000000001", "origin": "ab" * 32,
                   "addr": "127.0.0.1:9", "title": "Клип"}
        results: list = []
        first = threading.Thread(
            target=lambda: results.append(api.catalog_restore_friend(request)))
        second = threading.Thread(
            target=lambda: results.append(api.catalog_restore_friend(request)))
        # Подмена живёт до конца: воркер зовёт restore_friend из потока.
        with mock.patch.object(mesh_fetch_mod, "restore_friend",
                               side_effect=fake_restore):
            try:
                first.start()
                self.assertTrue(entered.wait(2), "резерв не начался")
                second.start()
                # Старый код: второй тоже доходит до clear. Новый: ждёт
                # замок и видит уже занятый резерв.
                wait_for(lambda: len(clears) >= 2, timeout=1.0)
                release.set()
                second.join(5)
                self.assertFalse(second.is_alive(), "второй запрос завис")
            finally:
                release.set()
                worker_release.set()
                first.join(10)
                second.join(10)
                if api._mesh_thread is not None:
                    api._mesh_thread.join(10)
        self.assertTrue(wait_for(lambda: not api._mesh.get("running")))
        self.assertEqual(len(clears), 1, "второй запрос прошёл к clear()")
        self.assertEqual(len(calls), 1, "запустилось два переноса")
        self.assertEqual(len([r for r in results if r.get("ok")]), 1)
        self.assertEqual(len([r for r in results if r.get("error")]), 1)


if __name__ == "__main__":
    unittest.main()
