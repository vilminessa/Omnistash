"""S-B9: сервер перезапущен во время сессии (docs/TEST-SCENARIOS.md).

Сценарий: клиент уже привязан кодом и работает; слушатель снят. Клиент обязан
получить НАЗВАННЫЙ отказ соединения (OSError/ConnectionError) с таймаутом, а не
зависание, и процесс сервера не должен упасть. Когда слушатель поднят снова на
том же профиле, тот же ключ снова работает, аудит дописывается, а `serve_state`
называет поднятым новый слушатель, а не повторяет старое состояние.

Стенд - как у `test_serve_exposure.py` (`TestServeExposureInGui`): настоящий
`Api` на временном профиле, loopback-HTTPS-слушатель на системном порту и
привязка клиента коротким кодом (`POST /pair`). Сеть только 127.0.0.1, профиль
(ключи, журнал аудита, TLS-материал) - во временной папке теста.
"""

import http.client
import json
import ssl
import time
import unittest
from unittest import mock

from app.http import audit as serve_audit
from app.http import tokens as serve_tokens
from app.http import tls as serve_tls
from app.mesh import channel as channel_mod
from app.mesh import identity
from tests.test_gui import GuiCase


class TestServeSession(GuiCase):
    """Клиент переживает разрыв сессии: отказ назван, ключ не потерян."""

    def setUp(self):
        super().setUp()
        # Профиль HTTP (ключи, журнал аудита, TLS-идентичность) переносим в
        # папку теста: иначе serve_* писали бы в настоящий профиль человека.
        for module in (identity, channel_mod, serve_tls):
            patcher = mock.patch.object(module, "profile_dir", lambda: self.dir)
            patcher.start()
            self.addCleanup(patcher.stop)
        identity.reset_cache()
        self.addCleanup(identity.reset_cache)
        channel_mod.reset_cache()
        self.addCleanup(channel_mod.reset_cache)
        self.tokens_path = self.dir / "serve_tokens.bin"
        self.audit_path = self.dir / "serve_audit.log"
        for module, name, path in (
                (serve_tokens, "serve_tokens_path", self.tokens_path),
                (serve_audit, "serve_audit_path", self.audit_path)):
            patcher = mock.patch.object(module, name, lambda path=path: path)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.api = self.make_api()
        self.server = self.api._serve_server
        # Системный порт: демо и тесты не делят 1001. `Api._serve_port`
        # держим равным фактическому: в работе они и так совпадают
        # (порт из настроек), а здесь порт выбрала система.
        self.server._port = 0
        self.port = self.server.start()
        self.api._serve_port = self.port
        self.addCleanup(self.server.stop)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.token = self.bind_client()

    # -- помощники ----------------------------------------------------------

    def request(self, method, path, *, port=None, body=None, token=None,
                timeout=5.0):
        """Запрос клиента к слушателю (TLS без проверки цепочки: сертификат
        эфемерный). Разрыв соединения поднимается как OSError - тест называет
        его, а не ждёт молча."""
        conn = http.client.HTTPSConnection(
            "127.0.0.1", port or self.server.port, timeout=timeout,
            context=self.ctx)
        try:
            headers = {}
            data = None
            if body is not None:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            if token is not None:
                headers["Authorization"] = "Bearer " + token
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            text = response.read().decode("utf-8")
            return response.status, (json.loads(text) if text else None), text
        finally:
            conn.close()

    def bind_client(self) -> str:
        """Клиент вводит код, который показал человек у сервера, и получает ключ."""
        shown = self.api.serve_pair_begin({"format": "digits"})
        self.assertTrue(shown.get("ok"), shown)
        status, payload, _ = self.request("POST", "/pair",
                                          body=[{"code": shown["code"]}])
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload.get("token"), payload)
        return payload["token"]

    def audit_lines(self) -> list:
        try:
            text = self.audit_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return [line for line in text.splitlines() if line]

    # -- сценарий -----------------------------------------------------------

    def test_break_is_a_named_refusal_not_a_hang(self):
        """Слушатель снят: клиент получает отказ соединения, а не висит."""
        port = self.server.port
        self.server.stop()
        self.assertFalse(self.server.running, "снятый слушатель числится поднятым")
        state = self.api.serve_state()
        self.assertFalse(state["running"], "состояние называет снятый слушатель поднятым")
        self.assertEqual(state["url"], "", "адрес снятого слушателя остался в состоянии")

        started = time.monotonic()
        with self.assertRaises(OSError) as caught:
            self.request("GET", "/whoami", port=port, token=self.token,
                         timeout=5)
        elapsed = time.monotonic() - started
        self.assertIsInstance(caught.exception, ConnectionError,
                              "разрыв назван не отказом соединения, а "
                              f"{type(caught.exception).__name__}: "
                              f"{caught.exception}")
        self.assertLess(elapsed, 5.0,
                        f"клиент ждал {elapsed:.1f} с вместо отказа - разрыв "
                        "не назван, а повис")
        # Процесс не упал: фасад отвечает, состояние читается.
        self.assertTrue(self.api.poll(0), "Api перестал отвечать после разрыва")
        self.assertIn("running", self.api.serve_state())

    def test_restarted_listener_takes_the_same_key_and_appends_audit(self):
        """Рестарт на том же профиле: тот же ключ работает, аудит дописывается."""
        port = self.server.port
        before = len(self.audit_lines())
        self.server.stop()

        self.server._port = port            # тот же адрес, что до разрыва
        self.server.start()
        self.assertEqual(self.server.port, port, "рестарт занял другой порт")

        state = self.api.serve_state()
        self.assertTrue(state["running"],
                        "поднятый слушатель назван снятым - состояние старое")
        self.assertEqual(state["url"], self.server.base_url(),
                         "состояние показывает не тот адрес, что слушает слушатель")
        self.assertEqual(state["port"], port)
        self.assertEqual(state["count"], 1, "ключ потерян при рестарте слушателя")

        status, payload, _ = self.request("GET", "/whoami", token=self.token)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload.get("scopes"), ["read", "watch"],
                         "тот же ключ читается с другими правами")

        lines = self.audit_lines()
        self.assertGreater(len(lines), before, "аудит не дописался после рестарта")
        self.assertIn("whoami", lines[-1])
        self.assertIn("код 200", lines[-1])
        self.assertNotIn(self.token, "\n".join(lines),
                         "значение ключа попало в журнал аудита")

        # Тот же TokenStore-файл профиля: настоящий перезапуск процесса
        # (новый экземпляр читает файл заново) ключ не потеряет.
        fresh = serve_tokens.TokenStore(self.tokens_path)
        self.assertIsNotNone(fresh.verify(self.token),
                             "ключ не лёг в файл профиля - перезапуск "
                             "процесса его потеряет")


if __name__ == "__main__":
    unittest.main()
