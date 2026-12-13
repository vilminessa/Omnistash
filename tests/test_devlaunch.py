"""Dev-запуск Flutter-окна поверх сервера (app/http/devlaunch.py + omnistash.py --dev-window).

Модель от 09.11.2026: сервер headless, окно программы - `omnistash_ui.exe`,
Stashroom - второй клиент `stashroom.exe` (flavor-сборка W3d). Проверки
офлайн: профиль, реестр токенов и коды
привязки во временной папке; слушатель - loopback с системным портом (тот же
класс, что test_serve). Реальное окно не запускается: `subprocess.Popen`
мокируется (факт прогона консоли человека строит пункт [I]).

Что проверяется:
  * форма dev_client.env: три ключа, пустое значение не читается, файла нет -
    пустой результат с названным отказом вызывающего кода;
  * значение токена не печатается в stdout ни на одном шаге выдачи;
  * dev-ключи одной метки снимаются перед выдачей (лимит реестра не копится);
  * права окна = операторский пресет (всё кроме desktop);
  * отказ по лимиту ключей и отказ чужого/повторного кода - подписью i18n,
    не молчанием;
  * пин Flutter-клиента: sha256 всего DER (форма api_client.dart) отличается
    от SPKI-отпечатка, и сверяется с реальным рукопожатием loopback-слушателя;
  * spawn_window: бинарь не построен - причина названа; Popen получает env,
    DEVNULL без режима логов и None с ним;
  * tools/launch_ui.py: Stashroom запускает свой exe (или называет сборку
    [I], если его нет); omni без env и без бинаря - отказ с причиной.
"""

import hashlib
import importlib.util
import io
import socket
import ssl
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from app import i18n
from app.http import audit as serve_audit
from app.http import devlaunch
from app.http import pair as serve_pair
from app.http import server as serve_http
from app.http import tls as serve_tls
from app.http import tokens as serve_tokens
from app.http.scopes import SCOPES
from tests.test_serve import occupy_port

ROOT = Path(__file__).resolve().parent.parent


class DevLaunchCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = serve_tokens.TokenStore(self.root / "tokens.json")
        self.logs: list[str] = []
        self.pairing = serve_pair.Pairing(self.store, log=self.logs.append)

    # -- env-файл ---------------------------------------------------------

    def test_env_form_and_round_trip(self):
        path = self.root / "dev_client.env"
        devlaunch.write_env(path, "https://127.0.0.1:1001", "sekret-tOKEN",
                            "abc123")
        raw = path.read_bytes()
        self.assertNotIn(b"sekret-tOKEN", raw,
                         "токен лежит в dev_client.env открытым текстом")
        self.assertNotIn(b"OMNISTASH_API_TOKEN=", raw,
                         "env-файл читается как текст: DPAPI-блок не записан")
        self.assertEqual(devlaunch.read_env(path), {
            "OMNISTASH_API_URL": "https://127.0.0.1:1001",
            "OMNISTASH_API_TOKEN": "sekret-tOKEN",
            "OMNISTASH_API_CERT_SHA256": "abc123",
        })

    def test_read_env_keeps_legacy_plain_text_readable(self):
        """Файл прежней версии (открытый текст) не теряет ключ при обновлении."""
        path = self.root / "dev_client.env"
        path.write_text("OMNISTASH_API_URL=https://127.0.0.1:1\n"
                        "OMNISTASH_API_TOKEN=legacy\n", encoding="utf-8")
        self.assertEqual(devlaunch.read_env(path),
                         {"OMNISTASH_API_URL": "https://127.0.0.1:1",
                          "OMNISTASH_API_TOKEN": "legacy"})

    def test_read_env_blank_and_missing_are_empty(self):
        """Пустое значение - не право: read_env его не отдаёт; файла нет -
        пустой результат (вызывающий код называет «сервер не запущен» сам)."""
        path = self.root / "dev_client.env"
        path.write_text("OMNISTASH_API_URL=\nOMNISTASH_API_TOKEN=x\n",
                        encoding="utf-8")
        self.assertEqual(devlaunch.read_env(path), {"OMNISTASH_API_TOKEN": "x"},
                         "пустое значение прочитано как право")
        self.assertEqual(devlaunch.read_env(self.root / "нет.env"), {})

    def test_token_value_never_printed(self):
        """Ни один шаг выдачи и записи не печатает значение токена."""
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            result = devlaunch.issue_key(self.store, self.pairing)
            devlaunch.write_env(self.root / "dev_client.env",
                                "https://127.0.0.1:1", result["token"], "пин")
        self.assertNotIn(result["token"], buf.getvalue(),
                         "значение токена попало в консоль - отказ по модели §5")

    # -- выдача ключа -----------------------------------------------------

    def test_issue_key_operator_scopes_and_label(self):
        result = devlaunch.issue_key(self.store, self.pairing)
        self.assertTrue(result.get("ok"), f"выдача не удалась: {result}")
        self.assertEqual(result["label"], devlaunch.DEV_LABEL)
        self.assertEqual(sorted(result["scopes"]),
                         sorted(s for s in SCOPES if s != "desktop"),
                         "права окна - не операторский пресет (без desktop)")
        self.assertEqual(result["dev_revoked_prev"], 0)
        self.assertTrue(result["token"])
        self.assertEqual(self.store.list()[0]["label"], devlaunch.DEV_LABEL)

    def test_prev_dev_keys_revoked_before_issue(self):
        first = devlaunch.issue_key(self.store, self.pairing)
        second = devlaunch.issue_key(self.store, self.pairing)
        self.assertEqual(second["dev_revoked_prev"], 1,
                         "предыдущий dev-ключ не снят - реестр копится молча")
        self.assertEqual(len(self.store.list()), 1)
        self.assertNotEqual(first["token"], second["token"])
        # Снятый ключ не право: реестр знает только второй.
        self.assertIsNone(self.store.verify(first["token"]))

    def test_other_labels_not_touched(self):
        client = self.store.issue(["read", "watch"], label="ноутбук клиента")
        devlaunch.issue_key(self.store, self.pairing)
        ids = [record["id"] for record in self.store.list()]
        self.assertIn(client.id, ids, "чужой ключ снят dev-запуском")

    def test_limit_refusal_named_from_i18n(self):
        """Лимит реестра: отказ подписью i18n с числом, право не выдано."""
        other = serve_tokens.TokenStore(self.root / "limit.json", max_tokens=1)
        other.issue(["read"], label="единственный")
        pairing = serve_pair.Pairing(other)
        buf = io.StringIO()
        with redirect_stdout(buf):
            result = devlaunch.issue_key(other, pairing)
        self.assertFalse(result.get("ok"))
        self.assertEqual(result["code"], "tokens")
        self.assertTrue(result["error"].startswith(
            i18n.t("http.tokens_limit", "ru")),
            f"отказ по лимиту назван иначе: {result['error']}")
        self.assertEqual(len(other.list()), 1)
        self.assertNotIn("token", result,
                         "отказ по лимиту не должен отдавать выдуманный token")

    def test_wrong_code_denied_and_reuse_named(self):
        """Неверный код - «не принят» с попыткой; повтор снятого кода -
        «уже использован», а не «не принят» (право выдано кому-то)."""
        shown = self.pairing.begin(devlaunch.DEV_PRESET, 3.0, "digits")
        wrong = self.pairing.consume("000000" if shown["code"] != "000000"
                                     else "111111", "127.0.0.1", devlaunch.DEV_LABEL)
        self.assertFalse(wrong.get("ok"))
        self.assertEqual(wrong["error"], i18n.t("http.pair_denied", "ru"))
        self.assertEqual(self.pairing.attempts("127.0.0.1"), 1)
        ok = self.pairing.consume(shown["code"], "127.0.0.1", devlaunch.DEV_LABEL)
        self.assertTrue(ok.get("ok"))
        again = self.pairing.consume(shown["code"], "127.0.0.1")
        self.assertFalse(again.get("ok"))
        self.assertEqual(again["error"], i18n.t("http.pair_used", "ru"))

    # -- пин сертификата --------------------------------------------------

    def test_der_fingerprint_differs_from_spki(self):
        cert_pem, _ = serve_tls.material(("127.0.0.1",))
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding
        whole = x509.load_pem_x509_certificate(cert_pem).public_bytes(Encoding.DER)
        self.assertEqual(serve_tls.der_fingerprint(cert_pem),
                         hashlib.sha256(whole).hexdigest(),
                         "der_fingerprint сверяется не со всем DER")
        self.assertNotEqual(serve_tls.der_fingerprint(cert_pem),
                            serve_tls.fingerprint(cert_pem),
                            "DER-пин и SPKI-отпечатки совпали - формы пина не различаются")

    def test_cert_pin_matches_loopback_handshake(self):
        server = serve_http.ServeServer(object(), bind="127.0.0.1", port=0,
                                        tokens=self.store,
                                        audit=serve_audit.Audit(self.root / "audit.log"),
                                        pairing=self.pairing)
        self.assertEqual(server.cert_der_sha256, "",
                         "пин известен до подъёма слушателя")
        port = server.start()
        try:
            # DER снимается с рукопожатия (у HTTPSConnection нет getpeercert -
            # тот же приём, что test_serve читает TLS-версию и SAN).
            sock = socket.create_connection(("127.0.0.1", port), timeout=10)
            try:
                tlssock = ssl._create_unverified_context().wrap_socket(
                    sock, server_hostname="127.0.0.1")
                der = tlssock.getpeercert(binary_form=True)
                tlssock.close()
            finally:
                sock.close()
            self.assertEqual(hashlib.sha256(der).hexdigest(),
                             server.cert_der_sha256,
                             "Flutter-окно с pin из env отвергло бы живой слушатель")
        finally:
            server.stop()

    # -- запуск окна ------------------------------------------------------

    def test_env_carries_the_actual_port_when_the_configured_one_is_busy(self):
        """dev_client.env получает адрес слушателя, а не настроенный порт.

        Окно ходит по URL из env: если занятый serve_port остался бы в
        адресе, окно не подключилось бы к слушателю на свободном порту.
        """
        holder, busy = occupy_port()
        self.addCleanup(holder.close)
        server = serve_http.ServeServer(
            object(), bind="127.0.0.1", port=busy, tokens=self.store,
            audit=serve_audit.Audit(self.root / "audit.log"),
            pairing=self.pairing, log=self.logs.append)
        self.addCleanup(server.stop)
        actual = server.start()
        self.assertNotEqual(actual, busy)
        path = self.root / "dev_client.env"
        devlaunch.write_env(path, server.base_url(), "t", "p")
        env = devlaunch.read_env(path)
        self.assertEqual(env["OMNISTASH_API_URL"],
                         f"https://127.0.0.1:{actual}",
                         "окно получило настроенный порт вместо фактического")

    def test_spawn_missing_exe_names_reason(self):
        result = devlaunch.spawn_window({"OMNISTASH_API_URL": "https://x"},
                                        exe=self.root / "нет.exe")
        self.assertFalse(result["ok"])
        self.assertIn("не построено", result["error"])
        self.assertIn("debug.bat [I]", result["error"],
                      "отказ не называет, где собирать бинарь")

    class Process:
        """Замена Popen: poll() отдаёт код выхода (None - процесс жив)."""

        pid = 4242

        def __init__(self, code=None):
            self.code = code

        def poll(self):
            return self.code

    def test_spawn_passes_env_and_log_mode(self):
        exe = self.root / "omnistash_ui.exe"
        exe.write_bytes(b"MZ")
        calls: list[dict] = []

        def fake_popen(argv, env=None, stdout=None, stderr=None, **kwargs):
            calls.append({"argv": argv, "env": env, "stdout": stdout,
                          "stderr": stderr})
            return self.Process()

        env = {"OMNISTASH_API_URL": "https://127.0.0.1:1",
               "OMNISTASH_API_TOKEN": "t", "OMNISTASH_API_CERT_SHA256": "p"}
        with mock.patch.object(devlaunch.subprocess, "Popen", fake_popen), \
                mock.patch.object(devlaunch, "SPAWN_SETTLE_SECONDS", 0):
            quiet = devlaunch.spawn_window(env, exe=exe)
            self.assertTrue(quiet["ok"])
            self.assertEqual(quiet["pid"], 4242)
            self.assertEqual(calls[0]["stdout"], devlaunch.subprocess.DEVNULL,
                             "окно без режима логов не DEVNULL")
            loud = devlaunch.spawn_window(env, logs=True, exe=exe)
            self.assertTrue(loud["ok"])
            self.assertIsNone(calls[1]["stdout"],
                              "режим логов должен отдавать stdout консоли")
        self.assertEqual(calls[0]["env"]["OMNISTASH_API_TOKEN"], "t")
        self.assertEqual(calls[0]["env"]["OMNISTASH_API_URL"],
                         "https://127.0.0.1:1")
        self.assertEqual(calls[0]["argv"], [str(exe)])

    def test_spawn_names_immediate_exit_code(self):
        """Popen успешен, но окно упало с 0xC0000135 (нет DLL) - отказ."""
        exe = self.root / "omnistash_ui.exe"
        exe.write_bytes(b"MZ")
        with mock.patch.object(devlaunch.subprocess, "Popen",
                               return_value=self.Process(0xC0000135)), \
                mock.patch.object(devlaunch, "SPAWN_SETTLE_SECONDS", 0):
            result = devlaunch.spawn_window({}, exe=exe)
        self.assertFalse(result["ok"], "упавшее окно названо успехом")
        self.assertIn("0xC0000135", result["error"])
        self.assertIn("DLL", result["error"])
        self.assertIn("Visual C++", result["error"])
        self.assertEqual(result["exit_code"], 0xC0000135)

    def test_spawn_decodes_signed_exit_code_and_dll_init(self):
        """Windows отдаёт код знаковым - маска 32 бита сохраняет 0xC0000142."""
        exe = self.root / "omnistash_ui.exe"
        exe.write_bytes(b"MZ")
        signed = 0xC0000142 - 2 ** 32
        with mock.patch.object(devlaunch.subprocess, "Popen",
                               return_value=self.Process(signed)), \
                mock.patch.object(devlaunch, "SPAWN_SETTLE_SECONDS", 0):
            result = devlaunch.spawn_window({}, exe=exe)
        self.assertFalse(result["ok"])
        self.assertIn("0xC0000142", result["error"])
        self.assertIn("DLL не инициализировалась", result["error"])

    def test_popen_refusal_is_named(self):
        exe = self.root / "omnistash_ui.exe"
        exe.write_bytes(b"MZ")
        with mock.patch.object(devlaunch.subprocess, "Popen",
                               side_effect=OSError("нет прав")):
            result = devlaunch.spawn_window({}, exe=exe)
        self.assertFalse(result["ok"])
        self.assertIn("не запущено", result["error"])
        self.assertIn("нет прав", result["error"])

    def test_exit_reason_unknown_code_still_names_a_number(self):
        text = devlaunch.exit_reason(1)
        self.assertIn("0x00000001", text)
        self.assertIn("завершилось", text)


def load_launch_ui():
    spec = importlib.util.spec_from_file_location(
        "omnistash_launch_ui", ROOT / "tools" / "launch_ui.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LauncherCase(unittest.TestCase):
    """tools/launch_ui.py: flavor'ы окна (Stashroom - клиент W3d)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.module = load_launch_ui()

    def run_ui(self, argv):
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            rc = self.module.main(argv)
        return rc, err.getvalue(), out.getvalue()

    def test_stashroom_not_built_names_build_command(self):
        with mock.patch.object(self.module, "STASHROOM_EXE",
                               self.root / "нет-такого" / "stashroom.exe"):
            rc, err, _ = self.run_ui(["--flavor", "stashroom"])
        self.assertEqual(rc, 2)
        self.assertIn("Stashroom.exe не построен", err)
        self.assertIn("main_stashroom.dart", err)

    def test_stashroom_logs_mode_checks_exe_too(self):
        with mock.patch.object(self.module, "STASHROOM_EXE",
                               self.root / "нет-такого" / "stashroom.exe"):
            rc, err, _ = self.run_ui(["--flavor", "stashroom", "--logs"])
        self.assertEqual(rc, 2)
        self.assertIn("Stashroom.exe не построен", err)

    def test_stashroom_built_without_server_names_env(self):
        exe = self.root / "stashroom.exe"
        exe.write_bytes(b"MZ")
        with mock.patch.object(self.module, "STASHROOM_EXE", exe), \
                mock.patch.object(devlaunch, "env_path",
                                  lambda: self.root / "нет.env"):
            rc, err, _ = self.run_ui(["--flavor", "stashroom"])
        self.assertEqual(rc, 2)
        self.assertIn("--dev-window", err,
                      "отказ не называет, как поднять сервер")

    def test_stashroom_launches_the_client_exe(self):
        """Найденный stashroom.exe запускается с env и режимом логов."""
        exe = self.root / "stashroom.exe"
        exe.write_bytes(b"MZ")
        env = {"OMNISTASH_API_URL": "https://127.0.0.1:1",
               "OMNISTASH_API_TOKEN": "t",
               "OMNISTASH_API_CERT_SHA256": "p"}
        calls = []

        def fake_spawn(spawn_env, logs=False, exe=None):
            calls.append((spawn_env, logs, exe))
            return {"ok": True, "exe": str(exe)}

        with mock.patch.object(self.module, "STASHROOM_EXE", exe), \
                mock.patch.object(devlaunch, "env_path",
                                  lambda: self.root / "dev_client.env"), \
                mock.patch.object(devlaunch, "read_env", lambda _path: env), \
                mock.patch.object(devlaunch, "spawn_window", fake_spawn):
            rc, err, out = self.run_ui(["--flavor", "stashroom", "--logs"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(calls, [(env, True, exe)],
                         "лаунчер передал не тот exe или потерял режим логов")
        self.assertIn("Stashroom запущен", out)

    def test_omni_without_env_names_server_not_started(self):
        with mock.patch.object(devlaunch, "env_path",
                               lambda: self.root / "нет.env"):
            rc, err, _ = self.run_ui([])
        self.assertEqual(rc, 2)
        self.assertIn("--dev-window", err,
                      "отказ не называет, как поднять сервер")

    def test_omni_partial_env_names_missing_keys(self):
        path = self.root / "dev_client.env"
        path.write_text("OMNISTASH_API_TOKEN=t\n", encoding="utf-8")
        with mock.patch.object(devlaunch, "env_path", lambda: path), \
                mock.patch.object(devlaunch, "UI_EXE", self.root / "нет.exe"):
            rc, err, _ = self.run_ui([])
        self.assertEqual(rc, 2)
        self.assertIn("не прочитаны ключи", err)
        self.assertIn("OMNISTASH_API_URL", err)
        self.assertIn("OMNISTASH_API_CERT_SHA256", err)

    def test_omni_without_exe_names_build_point(self):
        path = self.root / "dev_client.env"
        devlaunch.write_env(path, "https://127.0.0.1:1", "t", "p")
        with mock.patch.object(devlaunch, "env_path", lambda: path), \
                mock.patch.object(devlaunch, "UI_EXE", self.root / "нет.exe"):
            rc, err, _ = self.run_ui([])
        self.assertEqual(rc, 2)
        self.assertIn("debug.bat [I]", err)

    def test_unknown_flavor_is_named(self):
        rc, err, _ = self.run_ui(["--flavor", "watchroom"])
        self.assertEqual(rc, 2)
        self.assertIn("неизвестный flavor", err)


if __name__ == "__main__":
    unittest.main()
