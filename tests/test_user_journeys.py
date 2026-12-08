"""Сквозные сценарии пользователя через фасад (реестр docs/TEST-SCENARIOS.md).

Один тест = один путь, которым идёт человек: первый запуск -> хранилище ->
источник -> скан -> рестарт -> очередь -> синк. Сеть подменяется фикстурой,
качалка - заглушкой: проверяется связность путей и то, что состояние переживает
рестарт, а не сам YouTube. Каждый тест называет свой S-ID: поиск по номеру
находит и документ, и проверку.

Тот же принцип для групп B, E и G: слушатель поднимается на loopback и клиент
приходит по коду привязки (B), вкладка 18+ и её гейты проходятся подряд (E),
юр-гейты AUP/first_send проверяются на настоящем состоянии согласий (G).
"""

import http.client
import json
import ssl
import time
from unittest import mock

from app import i18n, repo
from app.gui import Api
from app.http import audit as serve_audit
from app.http import tokens as serve_tokens
from app.http import tls as serve_tls
from app.mesh import channel as channel_mod
from app.mesh import identity
from app.mesh import relay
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


# ---------------------------------------------------------------------- #
#  B: владелец сервера и клиенты (S-B3/S-B4/S-B5)
# ---------------------------------------------------------------------- #


class TestServerClientJourney(GuiCase):
    """S-B3/S-B4/S-B5: владелец поднимает loopback-слушатель, клиент приходит по коду.

    Стенд - как в tests/test_serve_exposure.py: настоящий Api на профиле теста
    и настоящий HTTPS-слушатель на 127.0.0.1. Сеть только loopback, клиент -
    http.client без проверки цепочки: сертификат эфемерный, доверие даёт код
    привязки (docs/SERVER-CLIENT.md §5), а не CA.
    """

    def setUp(self):
        super().setUp()
        # Профиль HTTP (ключи, журнал аудита, TLS-идентичность) - в папку
        # теста: иначе слушатель писал бы в настоящий профиль человека.
        for module in (identity, channel_mod, serve_tls):
            patcher = mock.patch.object(module, "profile_dir", lambda: self.dir)
            patcher.start()
            self.addCleanup(patcher.stop)
        identity.reset_cache()
        self.addCleanup(identity.reset_cache)
        channel_mod.reset_cache()
        self.addCleanup(channel_mod.reset_cache)
        for module, name, path in (
                (serve_tokens, "serve_tokens_path", self.dir / "serve_tokens.bin"),
                (serve_audit, "serve_audit_path", self.dir / "serve_audit.log")):
            patcher = mock.patch.object(module, name, lambda path=path: path)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.port = 0

    def listener(self, api):
        """Поднять слушатель на системном порту (не 1001: демо и тесты не мешают)."""
        api._serve_server._port = 0
        self.port = api._serve_server.start()
        self.addCleanup(api._serve_server.stop)
        return api._serve_server

    def request(self, method, path, body=None, token=None):
        """Запрос к слушателю: TLS без проверки цепочки, тело - JSON."""
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=10,
                                          context=self.ctx)
        try:
            headers = {}
            if token is not None:
                headers["Authorization"] = "Bearer " + token
            if body is None:
                conn.request(method, path, headers=headers)
            else:
                headers["Content-Type"] = "application/json"
                conn.request(method, path, headers=headers,
                             body=json.dumps(body, ensure_ascii=False).encode("utf-8"))
            response = conn.getresponse()
            text = response.read().decode("utf-8")
            try:
                payload = json.loads(text) if text else None
            except json.JSONDecodeError:
                payload = None
            return response.status, payload, text
        finally:
            conn.close()

    def pair_client(self, api, request=None):
        """Человек у сервера показывает код, клиент вводит его - ключ выдан."""
        shown = api.serve_pair_begin(request or {})
        self.assertTrue(shown.get("ok"), shown)
        status, issued, text = self.request("POST", "/pair",
                                           body=[{"code": shown["code"]}])
        self.assertEqual(status, 200, issued or text[:80])
        self.assertTrue(issued.get("token"), issued)
        return shown, issued

    # S-B3, S-B5 ---------------------------------------------------------
    def test_journey_pair_by_code_then_revoked_key_closes_access(self):
        """S-B3, S-B5: код привязки выдаёт клиенту ключ read+watch; отзыв закрывает доступ сразу."""
        api = self.make_api()
        self.listener(api)
        shown, issued = self.pair_client(api, {"format": "digits"})
        self.assertRegex(shown["code"], r"^\d{6}$")
        self.assertEqual(issued["scopes"], ["read", "watch"],
                         "клиент по умолчанию получил не пресет viewer")
        token = issued["token"]

        # Код одноразовый: второй клиент тем же кодом не привязывается.
        status, again, _ = self.request("POST", "/pair",
                                       body=[{"code": shown["code"]}])
        self.assertEqual(status, 401, again)
        self.assertIn(i18n.t("http.pair_used", "ru"), again.get("error", ""))

        # Владелец видит ключ меткой (не значением) и отзывает его из окна.
        state = api.serve_state()
        self.assertTrue(state["running"])
        self.assertEqual(state["mode"], "loopback")
        self.assertEqual(state["count"], 1)
        self.assertNotIn(token, json.dumps(state, ensure_ascii=False))
        key_id = state["tokens"][0]["id"]
        revoked = api.serve_token_revoke({"id": key_id})
        self.assertTrue(revoked.get("ok"), revoked)
        self.assertEqual(api.serve_state()["count"], 0)

        # Доступ закрыт сразу: слушатель перечитывает реестр на каждом входе.
        status, refused, _ = self.request("GET", "/whoami", token=token)
        self.assertEqual(status, 401)
        self.assertEqual(refused.get("code"), "pairing")
        self.assertIn(i18n.t("http.pairing", "ru"), refused.get("error", ""))

        # Повторный отзыв называет «ключа нет», а не притворяется успехом.
        second = api.serve_token_revoke({"id": key_id})
        self.assertIn(i18n.t("http.tokens_absent", "ru"), second.get("error", ""))

    # S-B4 ---------------------------------------------------------------
    def test_journey_viewer_key_reads_and_plays_but_cannot_change(self):
        """S-B4: клиент read+watch смотрит и играет, а недоступная цель отказана подписью."""
        api = self.make_api()
        self.listener(api)
        _shown, issued = self.pair_client(api)
        token = issued["token"]

        # Права читаются ДО запроса: клиент подписывает недоступные цели сам.
        status, whoami, _ = self.request("GET", "/whoami", token=token)
        self.assertEqual(status, 200, whoami)
        self.assertEqual(whoami["scopes"], ["read", "watch"])

        # Разрешено: чтение состояния и страница плеера.
        status, polled, _ = self.request("POST", "/api/poll", body=[0],
                                        token=token)
        self.assertEqual(status, 200, polled)
        self.assertEqual(polled["log_cursor"], len(polled["logs"]),
                         "опрос отдал не тот срез журнала")
        status, _payload, page = self.request("GET", "/watch/5")
        self.assertEqual(status, 200, page[:80])

        # Недоступная цель: отказ называет право, а не «доступ запрещён».
        status, denied, _ = self.request("POST", "/api/enqueue",
                                        body=[{"ids": [1]}], token=token)
        self.assertEqual(status, 403)
        self.assertEqual(denied.get("code"), "scope")
        self.assertEqual(denied.get("scope"), "queue")
        self.assertIn("queue", denied.get("error", ""))

        # watch проверяется на байтовом маршруте: без ключа - 401, с ключом
        # гейт пройден (файла нет - честный 404, а не 403).
        status, _, _ = self.request("GET", "/media/5")
        self.assertEqual(status, 401)
        status, missing, _ = self.request("GET", "/media/5", token=token)
        self.assertEqual(status, 404)
        self.assertEqual(missing.get("code"), "missing")


# ---------------------------------------------------------------------- #
#  E: взрослый контент (S-E1/S-E2/S-E3)
# ---------------------------------------------------------------------- #


class _LegalCase(GuiCase):
    """Факты согласий в профиле теста: без патча гейты читали бы настоящие."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch("app.legal.legal_path",
                             return_value=self.dir / "legal.json")
        patcher.start()
        self.addCleanup(patcher.stop)


class TestAdultJourney(_LegalCase):
    """S-E1/S-E2/S-E3: вкладка 18+, датированное подтверждение и смешанные группы.

    По образцу tests/test_adult_gate.py: проверяется доступ к вкладке и то, что
    гейты 18+ (добавление, каталог, массовые операции) не ослаблены флагом.
    """

    PH_URL = "https://www.pornhub.com/view_video.php?viewkey=ph698a3d3b0e335"

    def add_row(self, platform: str, remote_id: str) -> int:
        vid, _created = repo.upsert_video(self.api.db.conn, {
            "platform": platform, "remote_id": remote_id,
            "key": f"{platform}:{remote_id}", "title": f"Строка {remote_id}",
            "raw_json": "{}", "origin": "yt-dlp"})
        self.assertTrue(vid, f"строка {platform}:{remote_id} не создана")
        return int(vid)

    def tags_of(self, vid: int) -> set:
        row = self.api.db.conn.execute(
            "SELECT user_tags FROM videos WHERE id=?", (vid,)).fetchone()
        return {tag.strip() for tag in (row["user_tags"] or "").split(",")
                if tag.strip()}

    # S-E1 ---------------------------------------------------------------
    def test_adult_tab_hidden_and_every_entry_keeps_the_gate(self):
        """S-E1: без подтверждения вкладка скрыта, а добавление/каталог/массовые операции держат 18+."""
        self.api = self.make_api()
        tab = self.api.adult_tab()
        self.assertIs(tab["confirmed"], False)
        self.assertIs(tab["shown"], False)
        self.assertIs(tab["visible"], False)

        # Флаг показа не заменяет подтверждение.
        self.api.save_setting({"key": "show_adult_tab", "value": True})
        self.assertIs(self.api.adult_tab()["shown"], True)
        self.assertIs(self.api.adult_tab()["visible"], False,
                      "флаг настройки сам по себе открыл вкладку 18+")

        # Добавление по ссылке взрослой площадки.
        refused = self.api.add_start({"url": self.PH_URL})
        self.assertIs(refused.get("adult_confirm"), True, refused)
        self.assertIn("18", refused.get("error", ""))

        # Каталог площадки: без подтверждения и запроса нет.
        catalog = self.api._cat_args({"platform": "pornhub"})
        self.assertIs(catalog.get("need_adult"), True, catalog)

        # Массовая операция по строке взрослой площадки.
        row = self.add_row("pornhub", "ph-journey-1")
        gate = self.api.bulk_tags({"ids": [row], "add": ["метка"]})
        self.assertIs(gate.get("adult_confirm"), True, gate)
        self.assertEqual(self.tags_of(row), set(), "отказ успел записать тег")

    # S-E2 ---------------------------------------------------------------
    def test_adult_confirmation_is_dated_and_survives_restart(self):
        """S-E2: подтверждение фиксируется датой, вкладка появляется, «скрыть» возвращает."""
        api = self.make_api()
        accepted = api.legal_accept({"adult": True})
        stamp = accepted["adult_ok"]
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$",
                         "подтверждение 18+ не датировано")
        shown = api.adult_tab_show({})
        self.assertTrue(shown.get("ok"), shown)
        self.assertIs(shown["visible"], True)

        # Дата и флаг переживают рестарт процесса.
        api._close()
        api2 = self.make_api()
        self.assertEqual(api2.legal_state()["adult_ok"], stamp)
        tab = api2.adult_tab()
        self.assertIs(tab["confirmed"], True)
        self.assertIs(tab["visible"], True)

        # «Скрыть» убирает вкладку, но не снимает согласие.
        hidden = api2.adult_tab_hide({})
        self.assertIs(hidden["visible"], False)
        self.assertIs(hidden["confirmed"], True)
        self.assertEqual(api2.legal_state()["adult_ok"], stamp,
                         "скрытие вкладки откатило дату подтверждения")

    # S-E3 ---------------------------------------------------------------
    def test_mixed_group_needs_confirmation_and_refusal_changes_nothing(self):
        """S-E3: смешанная группа (взрослая + обычная) требует 18+, отказ не пишет теги."""
        self.api = self.make_api()
        adult = self.add_row("pornhub", "ph-journey-2")
        plain = self.add_row("youtube", "yt-journey-2")
        refused = self.api.bulk_tags({"ids": [adult, plain], "add": ["метка"]})
        self.assertIs(refused.get("adult_confirm"), True, refused)
        self.assertIn("18", refused.get("error", ""))
        self.assertEqual(self.tags_of(adult), set())
        self.assertEqual(self.tags_of(plain), set())

        # Группа без взрослых строк гейта не требует.
        plain_only = self.api.bulk_tags({"ids": [plain], "add": ["обычная"]})
        self.assertTrue(plain_only.get("ok"), plain_only)
        self.assertEqual(self.tags_of(plain), {"обычная"})

        # После подтверждения проходит и смешанная группа.
        self.api.legal_accept({"adult": True})
        done = self.api.bulk_tags({"ids": [adult, plain], "add": ["метка"]})
        self.assertTrue(done.get("ok"), done)
        self.assertEqual(self.tags_of(adult), {"метка"})
        self.assertEqual(self.tags_of(plain), {"обычная", "метка"})


# ---------------------------------------------------------------------- #
#  G: юридические гейты (S-G1/S-G2)
# ---------------------------------------------------------------------- #


class TestLegalJourney(_LegalCase):
    """S-G1/S-G2: согласие решает, работает ли функция, и предупреждение одноразово.

    По образцу tests/test_legal_gates.py: проверяется настоящее состояние
    согласий в профиле теста, а не подставленный словарь.
    """

    # S-G1 ---------------------------------------------------------------
    def test_mesh_relay_needs_aup_before_it_enables(self):
        """S-G1: включение mesh-ретрансляции без AUP отклоняется, после принятия проходит."""
        api = self.make_api()
        self.assertEqual(api.legal_state()["aup_accepted_at"], "")
        saved = api.save_setting({"key": "relay_enabled", "value": True})
        self.assertIs(saved["settings"]["relay_enabled"], True)
        allowed, reason = relay.enabled(api._current_settings())
        self.assertFalse(allowed, "ретрансляция включилась без принятых правил")
        self.assertIn("AUP", reason)
        self.assertEqual(api.legal_state()["aup_accepted_at"], "",
                         "включение настройки само записало согласие - авто-accept")

        accepted = api.legal_accept({"aup": True})
        self.assertRegex(accepted["aup_accepted_at"],
                         r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
        allowed, reason = relay.enabled(api._current_settings())
        self.assertTrue(allowed, reason)

        # Рестарт: дата AUP и включённая ретрансляция переживают перезапуск.
        api._close()
        api2 = self.make_api()
        self.assertEqual(api2.legal_state()["aup_accepted_at"],
                         accepted["aup_accepted_at"])
        self.assertTrue(relay.enabled(api2._current_settings())[0])

    # S-G2 ---------------------------------------------------------------
    def test_first_send_warning_is_one_time_and_survives_restart(self):
        """S-G2: первая передача файла предупреждает один раз, флаг переживает рестарт."""
        api = self.make_api()
        with mock.patch("app.gui.wormhole_mod.installed", return_value=False):
            gated = api.wormhole_send({"path": "x.mp4"})
        self.assertIn("need_confirm", gated)
        self.assertIn("ДРУГОМУ ЛИЦУ", gated["need_confirm"])
        self.assertFalse(api.legal_state()["first_send_accepted"],
                         "отказ-гейт сам записал согласие - авто-accept")

        accepted = api.legal_accept({"first_send": True})
        self.assertTrue(accepted["first_send_accepted"])
        with mock.patch("app.gui.wormhole_mod.installed", return_value=False):
            after = api.wormhole_send({"path": "x.mp4"})
        self.assertNotIn("need_confirm", after,
                         "после принятия гейт не снят - предупреждение повторяется")
        self.assertIn("не установлен", after.get("error", ""))

        # Одноразово: пустое принятие не сбрасывает флаг, рестарт его хранит.
        self.assertTrue(api.legal_accept({})["first_send_accepted"])
        api._close()
        api2 = self.make_api()
        self.assertTrue(api2.legal_state()["first_send_accepted"])


if __name__ == "__main__":
    import unittest
    unittest.main()
