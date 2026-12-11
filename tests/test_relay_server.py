"""Relay-сервер: подписанный /request, отказы, квоты, журнал и «Отклонить».

Сеть настоящая, но локальная (127.0.0.1, системный порт) - как в
test_mesh_net: поднимается настоящий mesh-сервер участника с TLS, а
клиент ходит в него штатным client.relay_request. Политика решения
отдельно покрыта в test_relay (admit без сети); здесь проверяется
КАНАЛ: что подпись/окно времени/лимит тела проверяются до политики, а
итог решения (accepted/declined/quota) ложится в relay_journal.
"""

import json
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import db as db_mod, repo
from app.mesh import channel as channel_mod
from app.mesh import client, identity, relay, server

AUP_OK = {"aup_accepted_at": "2026-12-01T10:00:00",
          "first_send_accepted": False, "adult_ok": ""}
AUP_EMPTY = {"aup_accepted_at": "", "first_send_accepted": False,
             "adult_ok": ""}
MIB = 1024 * 1024
REMOTE_ID = "vid000000001"


class RelayServerCase(unittest.TestCase):
    """Один узел-ретранслятор: настоящая база, TLS-сервер и живой клиент."""

    def setUp(self):
        # Идентичность и пины канала - в тестовом профиле (как test_mesh_net).
        self._prof = tempfile.TemporaryDirectory()
        self.addCleanup(self._prof.cleanup)
        for module in (identity, channel_mod):
            patcher = mock.patch.object(module, "profile_dir",
                                        lambda: Path(self._prof.name))
            patcher.start()
            self.addCleanup(patcher.stop)
        identity.reset_cache()
        self.addCleanup(identity.reset_cache)
        channel_mod.reset_cache()
        self.addCleanup(channel_mod.reset_cache)
        # AUP - согласие человека; факт подменяем, чтобы не писать профиль.
        patcher = mock.patch("app.legal.state", return_value=AUP_OK)
        patcher.start()
        self.addCleanup(patcher.stop)

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db = db_mod.Database(self.root / "relay.db")
        self.addCleanup(self.db.close)
        self.config = {"relay_enabled": True, "relay_daily_mb": 2,
                       "relay_daily_files": 2, "relay_monthly_mb": 0}
        self.logs: list = []
        self.server = None
        self.start_server()

    def start_server(self) -> None:
        """Поднять сервер с текущим конфигом (настройки читаются на запрос)."""
        if self.server is not None:
            self.server.stop()
        self.server = server.PeerServer(
            self.db, port=0, log=self.logs.append,
            settings=lambda: dict(self.config))
        self.port = self.server.start()
        self.addr = f"127.0.0.1:{self.port}"

    def tearDown(self):
        if self.server is not None:
            self.server.stop()

    # -- данные ------------------------------------------------------------

    def seed_own(self, remote_id: str = REMOTE_ID, *,
                 status: str | None = None) -> int:
        """Своя строка библиотеки с известным хешом - то, что можно отдать."""
        vid, _ = repo.upsert_video(self.db.conn, {
            "platform": "youtube", "remote_id": remote_id,
            "key": f"youtube:{remote_id}", "title": f"Видео {remote_id}",
            "webpage_url": f"https://youtu.be/{remote_id}",
            "raw_json": "{}", "origin": "yt-dlp",
        })
        path = self.root / f"{remote_id}.mp4"
        path.write_bytes(b"x")
        self.db.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, hash) "
            "VALUES (?, 'video', ?, ?, ?)",
            (vid, str(path), 1, "sha256:" + "a" * 64))
        if status:
            repo.set_status(self.db.conn, [vid], status)
        return vid

    def status_of(self, vid: int) -> str:
        return str(self.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()["status"])

    def journal(self) -> list[dict]:
        return relay.journal(self.db.conn)

    # -- транспорт ---------------------------------------------------------

    def raw_post(self, path: str, body) -> tuple[int, dict]:
        """TLS-POST без пинов: прямая проверка ответов сервера."""
        import http.client
        import ssl
        host, _, port = self.addr.partition(":")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(host, int(port), timeout=10,
                                           context=context)
        try:
            data = body if isinstance(body, bytes) else json.dumps(
                body).encode("utf-8")
            conn.request("POST", path, body=data,
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def signed(self, remote_id: str = REMOTE_ID, size: int = MIB,
               ts: int | None = None, key=None,
               nonce: str | None = None) -> dict:
        """Тело запроса; key=None - наш ключ, иначе подпись заданного."""
        ts = int(time.time()) if ts is None else int(ts)
        nonce = nonce or secrets.token_hex(16)
        message = relay.request_message(remote_id, size, ts, nonce)
        if key is None:
            pub = identity.get_identity()[1]
            sig = identity.sign(message)
        else:
            pub = key.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            sig = key.sign(message)
        return {"remote_id": remote_id, "pubkey": pub.hex(), "size": size,
                "ts": ts, "nonce": nonce, "sig": sig.hex()}


class TestAccepted(RelayServerCase):
    def test_request_queues_row_and_journals_accepted(self):
        """Принятый запрос: строка в очереди, accepted в журнале."""
        vid = self.seed_own()
        answer = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertTrue(answer["ok"], answer)
        self.assertEqual(answer["state"], "queued")
        self.assertEqual(self.status_of(vid), "queued")
        rows = self.journal()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], "accepted")
        self.assertEqual(rows[0]["requester"],
                         identity.get_identity()[1].hex())
        self.assertEqual(rows[0]["remote_id"], REMOTE_ID)
        self.assertEqual(rows[0]["size"], 1,
                         "квота - по своему размеру файла, не по заявке")

    def test_claimed_size_cannot_dodge_quota(self):
        """Запросчик заявил 0 байт - в журнал и квоту идёт реальный размер."""
        self.seed_own()
        self.db.conn.execute("UPDATE files SET size=123456")
        self.assertTrue(client.relay_request(self.addr, REMOTE_ID,
                                             0)["ok"])
        self.assertEqual(self.journal()[0]["size"], 123456)

    def test_replayed_request_refused(self):
        """Та же подпись второй раз: nonce одноразовый - 403, не выдача."""
        self.seed_own()
        body = self.signed()
        first_status, first = self.raw_post("/request", body)
        second_status, second = self.raw_post("/request", body)
        self.assertEqual(first_status, 200, first)
        self.assertEqual(second_status, 403, second)
        self.assertIn("повтор", second["reason"])
        decisions = [row["decision"] for row in self.journal()]
        self.assertEqual(decisions[:2], ["declined", "accepted"])

    def test_missing_nonce_refused(self):
        body = self.signed()
        del body["nonce"]
        status, answer = self.raw_post("/request", body)
        self.assertEqual(status, 400)
        self.assertIn("nonce", answer["reason"])

    def test_already_downloaded_state_is_honest(self):
        """Скачанное не переставляется в очередь - ответ называет итог."""
        vid = self.seed_own(status="downloaded")
        answer = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertTrue(answer["ok"], answer)
        self.assertEqual(answer["state"], "downloaded")
        self.assertEqual(self.status_of(vid), "downloaded")

    def test_repeat_request_keeps_one_queue_row(self):
        """Повтор не дублирует очередь: строка та же, обе выдачи в журнале."""
        vid = self.seed_own()
        first = client.relay_request(self.addr, REMOTE_ID, MIB)
        second = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertEqual((first["state"], second["state"]),
                         ("queued", "queued"))
        self.assertEqual(self.status_of(vid), "queued")
        self.assertEqual([row["decision"] for row in self.journal()],
                         ["accepted", "accepted"])


class TestRefused(RelayServerCase):
    def test_foreign_signature_named(self):
        """Чужая подпись под нашим ключом: 403 с причиной, declined."""
        self.seed_own()
        body = self.signed()
        body["sig"] = "00" * 64            # подпись не сходится с ключом
        status, answer = self.raw_post("/request", body)
        self.assertEqual(status, 403)
        self.assertFalse(answer["ok"])
        self.assertIn("подпись", answer["reason"])

        # Подпись ЧУЖИМ ключом, а ключ заявлен наш: та же причина.
        other = Ed25519PrivateKey.generate()
        body = self.signed(key=other)
        body["pubkey"] = identity.get_identity()[1].hex()
        status, answer = self.raw_post("/request", body)
        self.assertEqual(status, 403)
        self.assertIn("подпись", answer["reason"])

        rows = self.journal()
        self.assertTrue(rows, "отказ по подписи тоже обязан быть в журнале")
        self.assertTrue(all(row["decision"] == "declined" for row in rows))
        # Недоказанный ключ не называется отправителем: подделка не должна
        # выглядеть как запрос от реального устройства. Заявленный
        # отпечаток - только в причине.
        self.assertTrue(all(row["requester"] == "-" for row in rows),
                        "недоказанный ключ попал в requester")
        claimed_fp = identity.fingerprint(identity.get_identity()[1])
        self.assertTrue(all(f"заявлен {claimed_fp}" in row["reason"]
                            for row in rows), rows)

    def test_stale_and_future_ts_refused(self):
        """Окно 5 минут: старый (replay) и будущий ts одинаково вне окна."""
        self.seed_own()
        now = int(time.time())
        for ts in (now - relay.WINDOW_SECONDS - 60,
                   now + relay.WINDOW_SECONDS + 60):
            status, answer = self.raw_post("/request",
                                           self.signed(ts=ts))
            self.assertEqual(status, 403, ts)
            self.assertFalse(answer["ok"])
            self.assertIn("5 минут", answer["reason"])
        rows = self.journal()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["decision"] == "declined" for row in rows))

    def test_revoked_device_refused(self):
        """Отзыв действует и на relay: подпись верна, но устройство отозвано."""
        self.seed_own()
        pubkey = identity.get_identity()[1].hex()
        repo.truststore_add(self.db.conn, pubkey)
        repo.truststore_revoke(self.db.conn, pubkey)
        status, answer = self.raw_post("/request", self.signed())
        self.assertEqual(status, 403)
        self.assertIn("отозвано", answer["reason"])
        rows = self.journal()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], "declined")
        self.assertIn("отозвано", rows[0]["reason"])

    def test_unknown_remote_id_declined(self):
        """Неизвестная строка: отказ политики с причиной и declined."""
        self.seed_own()
        answer = client.relay_request(self.addr, "vid999999999", MIB)
        self.assertFalse(answer["ok"])
        self.assertIn("своей библиотеке", answer["reason"])
        rows = self.journal()
        self.assertEqual(rows[0]["decision"], "declined")
        self.assertEqual(rows[0]["remote_id"], "vid999999999")

    def test_empty_remote_id_refused(self):
        status, answer = self.raw_post("/request", self.signed(remote_id=""))
        self.assertEqual(status, 400)
        self.assertIn("remote_id", answer["reason"])

    def test_infinite_size_is_400_not_500(self):
        """JSON 1e400 -> float('inf'): int() бросает OverflowError - 400."""
        body = self.signed()
        body["size"] = float("inf")
        raw = json.dumps(body).replace("Infinity", "1e400").encode("utf-8")
        status, answer = self.raw_post("/request", raw)
        self.assertEqual(status, 400, answer)
        self.assertFalse(answer["ok"])

    def test_bad_json_refused(self):
        status, answer = self.raw_post("/request", b"not json")
        self.assertEqual(status, 400)
        self.assertFalse(answer["ok"])

    def test_oversized_body_refused_and_server_survives(self):
        """Тело сверх лимита: 413, тело выброшено, сервер жив."""
        big = b'{"remote_id": "' + b"a" * (server.RELAY_MAX_BODY + 10) + b'"}'
        status, answer = self.raw_post("/request", big)
        self.assertEqual(status, 413)
        self.assertFalse(answer["ok"])
        self.assertIn("лимит", answer["reason"])
        # Соединение не «съело» следующий запрос: сервер отвечает штатно.
        self.seed_own()
        self.assertTrue(client.relay_request(self.addr, REMOTE_ID, 1)["ok"])

    def test_unauthenticated_refusals_do_not_spend_quota(self):
        """Declined не расходует квоту: после отказов выдача проходит."""
        self.seed_own()
        self.raw_post("/request", {**self.signed(), "sig": "00" * 64})
        self.raw_post("/request", self.signed(ts=int(time.time()) - 400))
        answer = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertTrue(answer["ok"], answer)


class TestQuota(RelayServerCase):
    def test_new_key_from_same_address_hits_quota(self):
        """Свежий ключ на каждый запрос не обходит квоту: считаем и адрес."""
        self.seed_own()
        self.config["relay_daily_files"] = 1
        first = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertTrue(first["ok"], first)
        # Новый Ed25519-ключ - новый "запросчик", но адрес тот же.
        other = Ed25519PrivateKey.generate()
        status, answer = self.raw_post("/request", self.signed(key=other))
        self.assertEqual(status, 200)
        self.assertFalse(answer["ok"])
        self.assertIn("квота", answer["reason"])
        rows = self.journal()
        self.assertEqual(rows[0]["source"], "127.0.0.1",
                         "адрес источника обязан храниться в журнале")

    def test_second_request_hits_file_quota(self):
        """Квота: вторая выдача - отказ quota, причина названа."""
        self.seed_own("vid000000001")
        self.seed_own("vid000000002")
        self.config["relay_daily_files"] = 1
        first = client.relay_request(self.addr, "vid000000001", MIB)
        second = client.relay_request(self.addr, "vid000000002", MIB)
        self.assertTrue(first["ok"], first)
        self.assertFalse(second["ok"])
        self.assertIn("квота", second["reason"])
        decisions = [row["decision"] for row in self.journal()]
        self.assertEqual(decisions[:2], ["quota", "accepted"])


class TestGates(RelayServerCase):
    def test_disabled_relay_refused(self):
        self.seed_own()
        self.config["relay_enabled"] = False
        answer = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertFalse(answer["ok"])
        self.assertIn("выключена", answer["reason"])
        self.assertEqual(self.journal()[0]["decision"], "declined")

    def test_aup_required(self):
        self.seed_own()
        with mock.patch("app.legal.state", return_value=AUP_EMPTY):
            answer = client.relay_request(self.addr, REMOTE_ID, MIB)
        self.assertFalse(answer["ok"])
        self.assertIn("правила использования", answer["reason"])
        self.assertEqual(self.journal()[0]["decision"], "declined")


class TestCancel(RelayServerCase):
    def test_cancel_dequeues_and_journals_declined(self):
        """«Отклонить»: relay-строка снята с очереди, declined с причиной."""
        vid = self.seed_own()
        self.assertTrue(client.relay_request(self.addr, REMOTE_ID,
                                             MIB)["ok"])
        result = relay.cancel(self.db.conn, remote_id=REMOTE_ID)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.status_of(vid), "known")
        rows = self.journal()
        self.assertEqual(rows[0]["decision"], "declined")
        self.assertIn("отклонено", rows[0]["reason"])
        self.assertEqual(rows[1]["decision"], "accepted")

    def test_cancel_does_not_touch_manual_queue(self):
        """Без relay-запроса строка не снимается: чужую очередь не трогаем."""
        vid = self.seed_own()
        repo.set_status(self.db.conn, [vid], "queued")
        result = relay.cancel(self.db.conn, remote_id=REMOTE_ID)
        self.assertFalse(result["ok"])
        self.assertIn("relay", result["reason"])
        self.assertEqual(self.status_of(vid), "queued")
        self.assertEqual(self.journal(), [])

    def test_cancel_after_download_refused(self):
        vid = self.seed_own()
        self.assertTrue(client.relay_request(self.addr, REMOTE_ID, MIB)["ok"])
        repo.set_status(self.db.conn, [vid], "downloaded")
        result = relay.cancel(self.db.conn, remote_id=REMOTE_ID)
        self.assertFalse(result["ok"])
        self.assertEqual(self.status_of(vid), "downloaded")
        self.assertEqual([row["decision"] for row in self.journal()],
                         ["accepted"], "отказ не пишется выдачей")


if __name__ == "__main__":
    unittest.main()
