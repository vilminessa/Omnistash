"""Mesh-M2: сервер участника, клиент с резюме, восстановление целиком.

Сеть - локальная (127.0.0.1, системный порт): «два участника» живут в
одной прогонке - у каждого своя база, как у настоящих машин. Структурная
сверка (probe) в интеграции подменяется: её логика покрыта в test_mesh,
здесь важен сам путь переноса и проверки.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import db as db_mod, repo
from app.mesh import auth
from app.mesh import channel as channel_mod
from app.mesh import catalog as catalog_mod
from app.mesh import client, fetch as mesh_fetch, identity, manifest, server
from app.mesh import crypt as crypt_mod
from app.mesh import pacing
from app.mesh import verify as mesh_verify


def signed_manifest(private_key, remote_id: str, digest: str,
                    size: int = 10) -> dict:
    """Манифест, подписанный ЗАДАННЫМ ключом (не глобальной идентичностью)."""
    from cryptography.hazmat.primitives import serialization
    pub = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    payload = {"remote_id": remote_id, "sha256": digest, "size": size,
               "synced_at": "", "ts": 1}
    sig = private_key.sign(manifest._canonical(payload))
    return {**payload, "pubkey": pub.hex(), "sig": sig.hex()}


class MeshNetCase(unittest.TestCase):
    """Два узла: А (владеет файлом) и Б (восстанавливает)."""

    def setUp(self):
        # Идентичность - свежая на тестовый профиль (подписи манифестов).
        self._prof = tempfile.TemporaryDirectory()
        self.addCleanup(self._prof.cleanup)
        for module in (identity, channel_mod):
            # Каждый модуль берёт profile_dir именем из paths - патчим
            # оба: пины TLS (channel) не должны уезжать в настоящий профиль.
            patcher = mock.patch.object(module, "profile_dir",
                                        lambda: Path(self._prof.name))
            patcher.start()
            self.addCleanup(patcher.stop)
        identity.reset_cache()
        self.addCleanup(identity.reset_cache)
        # Пины TLS-канала живут в профиле - между тестами не должны течь.
        channel_mod.reset_cache()
        self.addCleanup(channel_mod.reset_cache)

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db_a = db_mod.Database(self.root / "a.db")
        self.db_b = db_mod.Database(self.root / "b.db")
        self.addCleanup(self.db_a.close)
        self.addCleanup(self.db_b.close)
        self.server = None

    def tearDown(self):
        if self.server is not None:
            self.server.stop()

    def trust_self(self, *, verified: bool = False) -> str:
        """Свой ключ - в truststore узла А (non-strict: TOFU достаточно)."""
        key = identity.get_identity()[1].hex()
        repo.truststore_add(self.db_a.conn, key)
        if verified:
            repo.truststore_verify(self.db_a.conn, key)
        return key

    def signed_get(self, path: str, *, key=None, ts: int | None = None,
                   nonce: str | None = None, addr: str | None = None):
        """GET с подписью; key - чужой Ed25519-ключ (для отказов)."""
        from cryptography.hazmat.primitives import serialization
        if key is None:
            private_key, public_raw = identity.get_identity()
        else:
            private_key = key
            public_raw = key.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        headers = auth.sign_request(private_key, public_raw, path,
                                    ts=ts, nonce=nonce)
        return self.raw_get(path, headers=headers, addr=addr)

    def raw_get(self, path: str, headers: dict | None = None,
                addr: str | None = None):
        """TLS-GET в обход пинов - прямая проверка ответов сервера.

        (Пин-логику проверяет channel/collect_manifests отдельно; здесь
        важны статусы, заголовки и тела.)
        """
        import http.client
        import ssl
        addr = addr or f"127.0.0.1:{self.port}"
        host, _, port = addr.partition(":")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(host, int(port), timeout=10,
                                           context=context)
        try:
            conn.request("GET", path, headers=headers or {})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def seed_holder(self) -> dict:
        """Узел А: файл лежит, хеш известен, строка синкована."""
        folder = self.root / "files"
        folder.mkdir(exist_ok=True)
        path = folder / "Клип [vid000000001].mp4"
        path.write_bytes(b"ftyp-fake-payload-" + b"x" * 64)
        from app.indexer import file_hash
        digest = file_hash(path)
        vid, _ = repo.upsert_video(self.db_a.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "key": "youtube:vid000000001", "title": "Клип",
            "webpage_url": "https://youtu.be/vid000000001",
            "origin": "yt-dlp"})
        repo.record_file(self.db_a.conn, vid, str(path), "video",
                         size=os.path.getsize(path), mtime=1.0,
                         digest=digest)
        conn = self.db_a.conn
        conn.execute(
            "UPDATE videos SET synced_at='2026-10-11T09:00:00' WHERE id=?",
            (vid,))
        self.server = server.PeerServer(self.db_a, port=0)
        self.port = self.server.start()
        return {"path": path, "digest": digest, "vid": vid}

    def seed_receiver(self) -> dict:
        """Узел Б: метаданные свои (синк есть), файла нет."""
        vid, _ = repo.upsert_video(self.db_b.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "key": "youtube:vid000000001", "title": "Клип",
            "duration_s": 213,
            "webpage_url": "https://youtu.be/vid000000001",
            "origin": "yt-dlp"})
        self.db_b.conn.execute(
            "UPDATE videos SET synced_at='2026-10-11T09:00:00' WHERE id=?",
            (vid,))
        return {"vid": vid, "addr": f"127.0.0.1:{self.port}"}


class TestServer(MeshNetCase):
    def test_manifest_is_signed_and_truthful(self):
        holder = self.seed_holder()
        status, _headers, body = self.raw_get("/manifest/vid000000001")
        self.assertEqual(status, 200, "манифест должен отдаваться по TLS")
        item = json.loads(body)
        self.assertIsNone(manifest.verify(item), "манифест должен подписываться")
        self.assertEqual(item["sha256"], holder["digest"])
        self.assertEqual(item["synced_at"], "2026-10-11T09:00:00")

    def test_manifest_404_without_verified_hash(self):
        # Файл без хеша в индексе - отдаваться не должен (ничего непроверенного).
        vid, _ = repo.upsert_video(self.db_a.conn, {
            "platform": "youtube", "remote_id": "vid000000009",
            "key": "youtube:vid000000009", "title": "X", "origin": "yt-dlp"})
        path = self.root / "nohash.mp4"
        path.write_bytes(b"ftyp...")
        repo.record_file(self.db_a.conn, vid, str(path), "video",
                         size=7, mtime=1.0, digest=None)
        self.server = server.PeerServer(self.db_a, port=0)
        self.port = self.server.start()
        status, _headers, body = self.raw_get("/manifest/vid000000009")
        self.assertEqual(status, 404)
        self.assertIn("нет проверенного файла",
                      json.loads(body).get("error", ""))

    def test_file_with_and_without_range(self):
        holder = self.seed_holder()
        total = os.path.getsize(holder["path"])
        status, _headers, whole = self.raw_get("/file/vid000000001")
        self.assertEqual(status, 200)
        self.assertEqual(len(whole), total)

        status, headers, piece = self.raw_get("/file/vid000000001",
                                              headers={"Range": "bytes=5-9"})
        self.assertEqual(status, 206)
        self.assertEqual(headers.get("Content-Range"),
                         f"bytes 5-9/{total}")
        self.assertEqual(piece, whole[5:10])

        # bytes=-N - ПОСЛЕДНИЕ N байт (RFC 9110), а не 0..N.
        status, headers, tail = self.raw_get("/file/vid000000001",
                                             headers={"Range": "bytes=-5"})
        self.assertEqual(status, 206)
        self.assertEqual(tail, whole[-5:])
        self.assertEqual(headers.get("Content-Range"),
                         f"bytes {total - 5}-{total - 1}/{total}")

    def test_unknown_paths_404(self):
        self.seed_holder()
        for path in ("/manifest/nope", "/file/nope", "/whatever"):
            status, _headers, _body = self.raw_get(path)
            self.assertEqual(status, 404, path)

    def test_plaintext_client_gets_nothing(self):
        """Старый клиент (http без TLS) не должен получить ни байта."""
        self.seed_holder()
        import socket
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=5) as probe:
            probe.sendall(b"GET /manifest/vid000000001 HTTP/1.1\r\n"
                          b"Host: x\r\n\r\n")
            probe.settimeout(3)
            try:
                data = probe.recv(64)
            except OSError:
                data = b""
        self.assertTrue(not data or not data.startswith(b"HTTP/"),
                        f"plaintext не должен получать HTTP: {data[:20]!r}")
        # Сервер после такой попытки жив и отдаёт по TLS.
        status, _h, _b = self.raw_get("/manifest/vid000000001")
        self.assertEqual(status, 200)


class TestServerAccept(MeshNetCase):
    """Приём соединений: TLS в рабочем потоке, таймаут чтения, предел потоков."""

    def test_stalled_handshake_does_not_block_accept_loop(self):
        """Соединение без TLS не задерживает приём новых (handshake - в потоке)."""
        import socket
        self.seed_holder()
        stalled = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        try:
            status, _headers, _body = self.raw_get("/manifest/vid000000001")
            self.assertEqual(status, 200,
                             "медленный клиент держал accept-цикл")
        finally:
            stalled.close()

    def test_idle_tls_client_dropped_by_request_timeout(self):
        """Клиент без запроса закрывается по REQUEST_TIMEOUT, не висит вечно."""
        import socket
        import ssl
        import time
        self.seed_holder()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with mock.patch.object(server, "REQUEST_TIMEOUT", 0.3):
            sock = socket.create_connection(("127.0.0.1", self.port),
                                            timeout=5)
            tls = context.wrap_socket(sock)
            try:
                tls.settimeout(5)
                started = time.time()
                try:
                    data = tls.recv(16)
                except OSError:
                    data = b""
                self.assertEqual(data, b"", "сервер должен молча закрыть канал")
                self.assertLess(time.time() - started, 4,
                                "закрытие по таймауту, а не по клиентскому")
            finally:
                tls.close()

    def _tls(self):
        import socket
        import ssl
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        return context.wrap_socket(sock)

    def test_slow_body_hits_overall_deadline(self):
        """Тело по байту: дедлайн ОБЩИЙ, а не таймаут каждого recv."""
        import time
        self.seed_holder()
        with mock.patch.object(server, "REQUEST_TIMEOUT", 0.5):
            tls = self._tls()
            try:
                tls.settimeout(5)
                tls.sendall(b"POST /request HTTP/1.1\r\nHost: x\r\n"
                            b"Content-Length: 1000\r\n\r\n")
                for _ in range(3):      # медленно, но в пределах окна
                    tls.sendall(b"x")
                    time.sleep(0.1)
                # Дальше молчим: сервер обязан ответить по дедлайну.
                data = b""
                try:
                    while b"\r\n\r\n" not in data:
                        piece = tls.recv(4096)
                        if not piece:
                            break
                        data += piece
                except OSError:
                    pass
                self.assertIn(b"408", data.split(b"\r\n", 1)[0], data[:200])
            finally:
                tls.close()

    def test_nonreading_client_send_times_out(self):
        """Клиент не читает файл - отдача не висит вечно в wfile.write."""
        import socket
        import ssl
        import time
        holder = self.seed_holder()
        # Больше, чем окна TCP: отдача реально упрётся в нечитающего.
        holder["path"].write_bytes(b"x" * (4 * 1024 * 1024))
        logs: list = []
        self.server.stop()
        self.server = server.PeerServer(self.db_a, port=0, log=logs.append)
        self.port = self.server.start()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with mock.patch.object(server, "FILE_SEND_TIMEOUT", 0.2):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
            sock.settimeout(5)
            sock.connect(("127.0.0.1", self.port))
            tls = context.wrap_socket(sock)
            try:
                tls.sendall(b"GET /file/vid000000001 HTTP/1.1\r\n"
                            b"Host: x\r\n\r\n")
                deadline = time.time() + 5
                while time.time() < deadline and not any(
                        "отдача" in line for line in logs):
                    time.sleep(0.05)
            finally:
                tls.close()
        self.assertTrue(any("отдача" in line for line in logs),
                        f"отдача должна прерваться по таймауту: {logs}")

    def test_slow_reader_is_not_cut(self):
        """Медленный, но ЧИТАЮЩИЙ клиент не режется ОБЩИМ дедлайном.

        FILE_SEND_TIMEOUT - бюджет ОДНОЙ записи в сокет, а не всей отдачи:
        пока читатель двигает окно, соединение живёт. Проверка детер-
        минированная: на время отдачи общий дедлайн запроса
        (REQUEST_TIMEOUT) подменяется крошечным. Заголовки к этому моменту
        уже прочитаны, приём запроса не задет; если отдача где-то возьмёт
        общий дедлайн вместо своего бюджета - перенос оборвётся, а он
        гарантированно дольше подмены (1 МиБ идёт по 16 КиБ на recv с
        паузой 20 мс). Узкий бюджет записи тут не годится: под нагрузкой
        одна запись 256 КиБ занимала 1.008 с, и тест ловил планировщик,
        а не сервер.
        """
        import time
        holder = self.seed_holder()
        whole = b"x" * (1024 * 1024)
        holder["path"].write_bytes(whole)
        short_deadline = 0.5
        original = server._Handler._send_file

        def send_under_short_deadline(handler_self, remote_id, query=""):
            with mock.patch.object(server, "REQUEST_TIMEOUT", short_deadline):
                return original(handler_self, remote_id, query)

        with mock.patch.object(server._Handler, "_send_file",
                               send_under_short_deadline):
            tls = self._tls()
            try:
                tls.settimeout(10)
                tls.sendall(b"GET /file/vid000000001 HTTP/1.1\r\n"
                            b"Host: x\r\n\r\n")
                data = b""
                while b"\r\n\r\n" not in data:
                    data += tls.recv(4096)
                _head, _sep, body = data.partition(b"\r\n\r\n")
                started = time.monotonic()
                while len(body) < len(whole):
                    piece = tls.recv(65536)
                    if not piece:
                        break
                    body += piece
                    time.sleep(0.02)      # читаем медленно, но регулярно
                elapsed = time.monotonic() - started
                self.assertEqual(len(body), len(whole),
                                 "честная медленная отдача оборвалась")
                # Смысл проверки: перенос ДОЛЬШЕ подменённого общего
                # дедлайна - значит его держит только бюджет записи.
                self.assertGreater(
                    elapsed, short_deadline,
                    "перенос короче подменённого дедлайна - проверка "
                    "ничего не доказала бы")
            finally:
                tls.close()

    def test_trickled_headers_closed_by_watchdog(self):
        """Заголовки по байту: таймаут recv их не ограничивает - сторож рвёт.

        readline буферизованного файла делает много recv, и пока байты
        приходят чаще таймаута, запрос длится бесконечно. Абсолютный
        дедлайн обязан закрыть соединение, пока клиент ещё шлёт.
        """
        import select
        import time
        self.seed_holder()
        with mock.patch.object(server, "REQUEST_TIMEOUT", 0.3):
            tls = self._tls()
            try:
                tls.settimeout(5)
                tls.sendall(b"GET /manifest/vid000000001 HTTP/1.1\r\n"
                            b"Host: x\r\nX-Slow: ")
                started = time.monotonic()
                closed = False
                while time.monotonic() - started < 4:
                    try:
                        tls.sendall(b"a")     # заголовок не кончается
                    except OSError:
                        closed = True
                        break
                    time.sleep(0.05)
                    readable, _, _ = select.select([tls], [], [], 0)
                    if not readable:
                        continue
                    try:
                        if tls.recv(16) == b"":
                            closed = True
                            break
                    except OSError:
                        closed = True
                        break
                elapsed = time.monotonic() - started
            finally:
                tls.close()
        self.assertTrue(closed, "сторож обязан закрыть соединение")
        self.assertLess(elapsed, 3.0,
                        "закрытие по дедлайну, а не по концу отправки")

    def test_trickled_body_hits_overall_deadline(self):
        """Тело по байту БЕЗ пауз: дедлайн общий, а не на каждый recv.

        Пока байты приходят чаще таймаута, буферизованный read(n) тянул
        чтение дольше дедлайна. read1 в цикле обязан ответить 408 вовремя.
        """
        import select
        import time
        self.seed_holder()
        with mock.patch.object(server, "REQUEST_TIMEOUT", 0.5):
            tls = self._tls()
            try:
                tls.settimeout(5)
                tls.sendall(b"POST /request HTTP/1.1\r\nHost: x\r\n"
                            b"Content-Length: 1000\r\n\r\n")
                started = time.monotonic()
                data = b""
                while time.monotonic() - started < 4 and not data:
                    try:
                        tls.sendall(b"x")     # медленно, но НЕПРЕРЫВНО
                    except OSError:
                        break
                    time.sleep(0.05)
                    readable, _, _ = select.select([tls], [], [], 0)
                    if not readable:
                        continue
                    try:
                        data = tls.recv(4096)
                    except OSError:
                        break
                elapsed = time.monotonic() - started
            finally:
                tls.close()
        self.assertIn(b"408", data.split(b"\r\n", 1)[0], data[:200])
        self.assertLess(elapsed, 3.0,
                        "Ответ обязан прийти по дедлайну, а не после "
                        "прекращения отправки")

    def test_slow_drain_aborts_file_by_min_rate_window(self):
        """Клиент вычитывает по чуть-чуть: окно минимума рвёт отдачу.

        Таймаут одной записи такой перенос не ловит (каждая send
        успевает), и слот остаётся занятым часами.
        """
        import socket
        import ssl
        import time
        holder = self.seed_holder()
        holder["path"].write_bytes(b"x" * (8 * 1024 * 1024))
        logs: list = []
        self.server.stop()
        self.server = server.PeerServer(self.db_a, port=0, log=logs.append)
        self.port = self.server.start()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        # Минимум заведомо недостижим: проверяется САМО окно, а
        # семантика минимума покрыта TestSendWindow.
        with mock.patch.object(server, "FILE_SEND_WINDOW", 0.1), \
                mock.patch.object(server, "FILE_SEND_MIN_BYTES", 10 ** 9):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            sock.settimeout(5)
            sock.connect(("127.0.0.1", self.port))
            tls = context.wrap_socket(sock)
            try:
                tls.sendall(b"GET /file/vid000000001 HTTP/1.1\r\n"
                            b"Host: x\r\n\r\n")
                deadline = time.time() + 8
                while time.time() < deadline and not any(
                        "отдача" in line for line in logs):
                    # Читаем понемногу, но регулярно: send'ы не виснут.
                    try:
                        tls.recv(4096)
                    except OSError:
                        break
                    time.sleep(0.02)
            finally:
                tls.close()
        self.assertTrue(any("отдача" in line for line in logs),
                        f"отдача должна прерваться по окну: {logs}")

    def test_connection_limit_refuses_extra_and_recovers(self):
        """Семафор: сверх предела соединение отклоняется, после обрыва - снова."""
        import socket
        import time
        self.seed_holder()
        with mock.patch.object(server._Server, "max_connections", 1):
            self.server.stop()
            self.server = server.PeerServer(self.db_a, port=0)
            self.port = self.server.start()
            slots = self.server._httpd._slots
            stalled = socket.create_connection(("127.0.0.1", self.port),
                                               timeout=5)
            try:
                deadline = time.time() + 3
                while time.time() < deadline and slots._value:
                    time.sleep(0.01)
                self.assertEqual(slots._value, 0, "занятый слот не виден")
                with self.assertRaises(OSError):
                    self.raw_get("/manifest/vid000000001")
            finally:
                stalled.close()
            deadline = time.time() + 5
            while time.time() < deadline and not slots._value:
                time.sleep(0.05)
            status, _headers, _body = self.raw_get("/manifest/vid000000001")
            self.assertEqual(status, 200, "слот не освободился после обрыва")


class TestSendWindow(unittest.TestCase):
    """Окно минимальной скорости отдачи (таймаут записи его не заменяет)."""

    def test_window_requires_minimum(self):
        now = [0.0]
        window = server._SendWindow(10.0, 100, clock=lambda: now[0])
        window.add(30)
        now[0] = 5.0
        window.add(30)          # 60 за 5 с - окно ещё не истекло
        now[0] = 10.0
        with self.assertRaises(TimeoutError):
            window.add(30)      # 90 за 10 с - меньше минимума 100

    def test_fast_window_passes_and_resets(self):
        now = [0.0]
        window = server._SendWindow(10.0, 100, clock=lambda: now[0])
        window.add(60)
        now[0] = 10.0
        window.add(60)          # 120 за 10 с - окно сброшено
        now[0] = 15.0
        window.add(10)          # новое окно: 10 за 5 с - проверки ещё нет
        now[0] = 20.0
        with self.assertRaises(TimeoutError):
            window.add(10)      # 20 за 10 с нового окна - мало


class TestClient(MeshNetCase):
    def test_collect_skips_dead_peers(self):
        self.seed_holder()
        pairs = client.collect_manifests(
            "vid000000001", [self.seed_receiver()["addr"], "127.0.0.1:1"])
        self.assertEqual(len(pairs), 1, "мёртвый адрес просто выпадает")
        self.assertIsNone(manifest.verify(pairs[0][1]))

    def test_expect_mismatch_rejected_before_request(self):
        """Пин не совпал: запрос к серверу НЕ уходит (спайк: hits=0)."""
        self.seed_holder()
        addr = self.seed_receiver()["addr"]
        from app.mesh import server as server_mod
        hits: list = []
        original = server_mod._Handler.do_GET

        def counting(handler_self, *args, **kwargs):
            hits.append(handler_self.path)
            return original(handler_self, *args, **kwargs)

        with mock.patch.object(server_mod._Handler, "do_GET", counting):
            pairs = client.collect_manifests(
                "vid000000001", [addr], expects={addr: "bb" * 32})
        self.assertEqual(pairs, [], "чужой пин - пара не должна собраться")
        self.assertEqual(hits, [], "сервер не должен увидеть запрос вообще")

    def test_expect_match_returns_manifest_over_tls(self):
        self.seed_holder()
        addr = self.seed_receiver()["addr"]
        own_pub = identity.get_identity()[1].hex()
        pairs = client.collect_manifests(
            "vid000000001", [addr], expects={addr: own_pub})
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][1]["pubkey"], own_pub,
                         "канал и манифест - один ключ")
        # Пин первого контакта запомнился в профиле.
        self.assertEqual(channel_mod.pin_get(addr), own_pub)

    def test_non_routable_addr_not_pinned_without_expect(self):
        """Loopback/private из сети не занимает TOFU-пин (отравление адреса)."""
        self.seed_holder()
        addr = self.seed_receiver()["addr"]
        pairs = client.collect_manifests("vid000000001", [addr])
        self.assertEqual(len(pairs), 1, "адрес всё равно опрашивается")
        self.assertEqual(channel_mod.pin_get(addr), "",
                         "недостижимый извне адрес не должен пиниться")

    def test_manifest_key_must_match_channel(self):
        """Манифест подписан не тем ключом, что открыл канал - отбрасывается."""
        self.seed_holder()
        addr = self.seed_receiver()["addr"]
        with mock.patch.object(channel_mod, "verify_peer",
                               return_value="ff" * 32):
            pairs = client.collect_manifests("vid000000001", [addr])
        self.assertEqual(pairs, [], "несовпадение ключа канала и подписи")

    def test_pick_digest_majority_and_filters(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import \
            Ed25519PrivateKey
        keys = [Ed25519PrivateKey.generate() for _ in range(3)]
        good = signed_manifest(keys[0], "vid000000001", "sha256:" + "aa" * 32)
        also = signed_manifest(keys[1], "vid000000001", "sha256:" + "aa" * 32)
        other = signed_manifest(keys[2], "vid000000001", "sha256:" + "bb" * 32)
        forged = {**good, "sha256": "sha256:" + "cc" * 32}  # подпись не сойдётся
        picked = client.pick_digest(
            [("a", good), ("b", also), ("c", other), ("d", forged)])
        self.assertEqual(picked, "sha256:" + "aa" * 32)
        # Забаненный мажоритарный хеш не выбирается.
        picked = client.pick_digest([("a", good), ("b", also)],
                                    banned={"sha256:" + "aa" * 32})
        self.assertIsNone(picked)

    def test_pick_digest_counts_keys_not_addresses(self):
        """Один узел с трёх адресов - один голос; ничья не зависит от
        порядка ответов."""
        from cryptography.hazmat.primitives.asymmetric.ed25519 import \
            Ed25519PrivateKey
        key_a, key_b = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        a = signed_manifest(key_a, "vid000000001", "sha256:" + "aa" * 32)
        b = signed_manifest(key_b, "vid000000001", "sha256:" + "bb" * 32)
        pairs = [("addr1", a), ("addr2", a), ("addr3", b)]
        first = client.pick_digest(pairs)
        self.assertEqual(first, client.pick_digest(list(reversed(pairs))),
                         "порядок адресов не должен решать ничью")
        self.assertEqual(first, "sha256:" + "aa" * 32,
                         "ничья - детерминированно меньший хеш")
        # Два РАЗНЫХ ключа за bb перевешивают один голос aa.
        extra = signed_manifest(Ed25519PrivateKey.generate(),
                                "vid000000001", "sha256:" + "bb" * 32)
        self.assertEqual(client.pick_digest([("a", a), ("b", b), ("c", extra)]),
                         "sha256:" + "bb" * 32)

    def test_manifest_for_other_file_rejected(self):
        """Чужой подписанный манифест под нашим id не принимается."""
        foreign = manifest.build("vid000000002", "sha256:" + "aa" * 32, 5)

        class FakeConn:
            mesh_identity = foreign["pubkey"]

            def close(self):
                pass

        class FakeResponse:
            status = 200

            def read(self, size=-1):
                return json.dumps(foreign).encode("utf-8")

        with mock.patch.object(client, "_request",
                               return_value=(FakeConn(), FakeResponse())):
            pairs = client.collect_manifests("vid000000001", ["127.0.0.1:1"])
        self.assertEqual(pairs, [],
                         "манифест о vid000000002 не должен пройти как ответ "
                         "на запрос vid000000001")

    def test_fetch_resumes_from_part(self):
        holder = self.seed_holder()
        part = self.root / "resume.part"
        whole = holder["path"].read_bytes()
        part.write_bytes(whole[:20])               # уже скачано 20 байт
        progress = []
        result = client.fetch("vid000000001", self.seed_receiver()["addr"],
                              str(part), progress=lambda done, total:
                              progress.append((done, total)))
        self.assertEqual(result["resumed_from"], 20)
        self.assertEqual(part.read_bytes(), whole, "дозапись должна собрать файл")

    def test_resume_restarts_when_content_range_mismatch(self):
        """Сервер отдал не тот диапазон - part не смешивается, качаем заново."""
        class FakeConn:
            def close(self):
                pass

        class FakeResponse:
            def __init__(self, status, body, headers):
                self.status = status
                self._body = body
                self.headers = headers

            def read(self, size=-1):
                chunk, self._body = self._body[:size], self._body[size:]
                return chunk

        whole = b"0123456789"
        part = self.root / "mismatch.part"
        part.write_bytes(b"OLD")
        calls: list = []

        def fake_request(addr, path, *, timeout=None, headers=None,
                         expect=None):
            calls.append(dict(headers or {}))
            if len(calls) == 1:
                return FakeConn(), FakeResponse(
                    206, whole[:4],
                    {"Content-Range": "bytes 0-3/10", "Content-Length": "4"})
            return FakeConn(), FakeResponse(
                200, whole, {"Content-Length": str(len(whole))})

        with mock.patch.object(client, "_request", fake_request):
            result = client.fetch("vid000000001", "127.0.0.1:1", str(part))
        self.assertEqual(calls[0].get("Range"), "bytes=3-")
        self.assertEqual(result["resumed_from"], 0,
                         "несовпавший диапазон - начинаем с нуля")
        self.assertEqual(part.read_bytes(), whole,
                         "старые байты не должны смешаться с новыми")

    def test_sniffer_ext(self):
        mp4 = self.root / "a.mp4"
        mp4.write_bytes(b"\x00\x00\x00\x18ftypisom....")
        self.assertEqual(client.sniffer_ext(mp4), "mp4")
        mkv = self.root / "a.mkv"
        mkv.write_bytes(b"\x1a\x45\xdf\xa3" + b"\x00" * 32)
        self.assertEqual(client.sniffer_ext(mkv), "mkv")
        junk = self.root / "a.bin"
        junk.write_bytes(b"GARBAGE-NOT-MEDIA")
        self.assertEqual(client.sniffer_ext(junk), "mp4",
                         "неизвестное - безопасный дефолт")


class TestLimits(MeshNetCase):
    """B1.7: лимит размера - с обеих сторон (сервер не отдаёт, клиент не пишет)."""

    BIG = 11 * 1024 * 1024          # больше лимита по умолчанию (10 МиБ)
    LIMIT = 10 * 1024 * 1024

    def _big_holder(self) -> dict:
        """Холдер с файлом больше лимита (сервер смотрит размер на лету)."""
        holder = self.seed_holder()
        holder["path"].write_bytes(b"\x00" * self.BIG)
        return holder

    def test_server_refuses_oversized_file(self):
        """Сервер с лимитом: отказ 413, ни байта тела файла."""
        self._big_holder()
        limited = server.PeerServer(self.db_a, 0, max_bytes=self.LIMIT)
        port = limited.start()
        self.addCleanup(limited.stop)
        status, _headers, body = self.raw_get(
            "/file/vid000000001", addr=f"127.0.0.1:{port}")
        self.assertEqual(status, 413)
        error = json.loads(body).get("error", "")
        self.assertIn("лимит", error)
        self.assertIn("не отдаётся", error)

    def test_client_refuses_oversized_before_writing_part(self):
        """Клиентский лимит: отказ по Content-Length ДО создания part."""
        self._big_holder()
        receiver = self.seed_receiver()
        part = self.root / "limit" / "video.part"
        with self.assertRaises(RuntimeError) as caught:
            client.fetch("vid000000001", receiver["addr"], str(part),
                         max_bytes=self.LIMIT)
        self.assertIn("лимит", str(caught.exception))
        self.assertFalse(part.exists(),
                         "part не должен появиться при отказе по размеру")

    def test_encrypted_stream_limit_from_envelope(self):
        """Шифропуть: размер лежит в конверте - отказ до записи part."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.x25519 import \
            X25519PrivateKey
        self._big_holder()
        receiver = self.seed_receiver()
        part = self.root / "limit-enc" / "video.part"
        recipient = X25519PrivateKey.generate().public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        with self.assertRaises(RuntimeError) as caught:
            client.fetch("vid000000001", receiver["addr"], str(part),
                         encrypt_to=recipient, max_bytes=self.LIMIT)
        self.assertIn("лимит", str(caught.exception))
        self.assertFalse(part.exists(),
                         "шифропоток не должен начинаться сверх лимита")


class TestNetworkFetch(MeshNetCase):
    """Fallback: подкачка из сети участников при недоступной площадке."""

    def _mirror(self, digest, title="Клип"):
        """Зеркало каталога: видели строку у устройства; ключ - наш
        (в тестах оба узла в одном процессе, канал откроется)."""
        origin = identity.get_identity()[1].hex()
        self.db_b.conn.execute(
            "INSERT INTO mesh_catalog (origin, remote_id, title, "
            "duration_s, sha256, synced_at, updated_at, addr, fetched_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (origin, "vid000000001", title, 213, digest,
             "2026-10-11T09:00:00", "2026-10-11T09:00:00",
             f"127.0.0.1:{self.port}", "2026-10-11T09:00:00"))
        repo.truststore_add(self.db_b.conn, origin,
                            addr=f"127.0.0.1:{self.port}")
        return origin

    def test_network_sources_from_catalog(self):
        holder = self.seed_holder()
        self.seed_receiver()
        self._mirror(holder["digest"])
        addrs, expects = mesh_fetch.network_sources(
            self.db_b.conn, "vid000000001")
        self.assertIn(f"127.0.0.1:{self.port}", addrs)
        self.assertEqual(expects.get(f"127.0.0.1:{self.port}"),
                         identity.get_identity()[1].hex())

    def test_fetch_from_network_via_mirror(self):
        """Площадка недоступна - файл приходит из сети участников."""
        holder = self.seed_holder()
        self.seed_receiver()
        self._mirror(holder["digest"])
        dest = self.root / "net-out"
        dest.mkdir()
        logs = []
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "errors": []}):
            result = mesh_fetch.fetch_from_network(
                self.db_b.conn, "vid000000001", platform="youtube",
                dest_dir=str(dest), log=logs.append)
        self.assertTrue(result["ok"], result)
        files = list(dest.glob("*.mp4"))
        self.assertEqual(len(files), 1, files)
        from app.indexer import file_hash
        self.assertEqual(file_hash(files[0]), holder["digest"],
                         "sha256 сверен с подписанным манифестом")
        # строка появилась в индексе (контент виден в библиотеке)
        row = self.db_b.conn.execute(
            "SELECT id FROM videos WHERE key='youtube:vid000000001'"
        ).fetchone()
        self.assertIsNotNone(row, "строка должна создаться")
        # провенанс помечен сетью
        payload = self.db_b.conn.execute(
            "SELECT format_json FROM files WHERE video_id=?",
            (row["id"],)).fetchone()
        self.assertIn("from_network", payload["format_json"])

    def test_network_fetch_empty_reason(self):
        self.seed_holder()
        self.seed_receiver()
        result = mesh_fetch.fetch_from_network(
            self.db_b.conn, "vid000000001", platform="youtube",
            dest_dir=str(self.root))
        self.assertFalse(result["ok"])
        self.assertIn("не знает", result["reason"],
                      "честный вердикт: сеть не объявила файл")


    def test_explicit_paths_do_not_consult_strict(self):
        """Граница 1.2 закреплена: strict спрашивает только restore.

        fetch_from_network и restore_friend - явные запросы человека: сам
        запрос есть разрешение (это названо в docstring fetch_from_network),
        поэтому strict в них не вызывается. Появление барьера в явном пути
        молча изменило бы проверяемое поведение, и тесты восстановления его
        не ловят - проверка структурная. Барьеры явных путей (подпись
        манифеста, стоп-лист, отзыв) сверены отдельными проверками.
        """
        import inspect
        for fn in (mesh_fetch.fetch_from_network, mesh_fetch.restore_friend):
            self.assertNotIn("_strict_filter", inspect.getsource(fn),
                             f"{fn.__name__}: strict появился в явном пути - "
                             "граница 1.2 изменена без пересмотра текстов")
        self.assertIn("_strict_filter", inspect.getsource(mesh_fetch.restore),
                      "strict-барьер пропал из автоматического восстановления "
                      "- режим «только друзья» стал молчаливым")

    def test_revoked_origin_blocks_network_fetch(self):
        """Явный сетевой забор держит барьер отзыва (без strict)."""
        holder = self.seed_holder()
        self.seed_receiver()
        origin = self._mirror(holder["digest"])
        repo.truststore_revoke(self.db_b.conn, origin)
        dest = self.root / "net-revoked"
        dest.mkdir()
        logs: list = []
        result = mesh_fetch.fetch_from_network(
            self.db_b.conn, "vid000000001", platform="youtube",
            dest_dir=str(dest), log=logs.append)
        self.assertFalse(result["ok"], result)
        self.assertIn("нет пригодных манифестов", result["reason"],
                      "отказ обязан называть причину, а не молчать")
        self.assertTrue(any("отозванным доверием" in line for line in logs),
                        logs)
        self.assertEqual(list(dest.iterdir()), [],
                         "отказ не должен оставить файл или часть файла")

class TestRestore(MeshNetCase):
    """Полный путь восстановления: от манифеста до скачанной строки."""

    def _settings(self, extra=None):
        settings = {"mesh_enabled": True,
                    "mesh_peers": f"127.0.0.1:{self.port}"}
        settings.update(extra or {})
        return settings

    def test_happy_path_records_file_and_provenance(self):
        holder = self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        dest = self.root / "out"
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                    str(dest), reason="удалено")
        self.assertTrue(ok)
        final = dest / "Клип [vid000000001].mp4"
        self.assertTrue(final.is_file(), "файл должен ложиться по шаблону с [id]")
        from app.indexer import file_hash
        self.assertEqual(file_hash(final), holder["digest"])

        files = [dict(r) for r in self.db_b.conn.execute(
            "SELECT path, kind, hash, format_json FROM files WHERE video_id=?",
            (receiver["vid"],))]
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["kind"], "video")
        provenance = json.loads(files[0]["format_json"])
        self.assertEqual(provenance["source"], "mesh")
        self.assertEqual(provenance["peer"], identity.get_identity()[1].hex())
        self.assertEqual(provenance["peer_synced_at"], "2026-10-11T09:00:00")
        status = self.db_b.conn.execute(
            "SELECT status FROM videos WHERE id=?",
            (receiver["vid"],)).fetchone()["status"]
        self.assertEqual(status, "downloaded")

    def test_tampered_bytes_rejected(self):
        self.seed_holder()
        # Файл подменили ПОСЛЕ того, как манифест подписал настоящий хеш.
        holder_path = self.root / "files" / "Клип [vid000000001].mp4"
        holder_path.write_bytes(b"totally-different-bytes")
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        dest = self.root / "out2"
        logs = []
        ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                str(dest), log=logs.append, reason="")
        self.assertFalse(ok, "подменённые байты обязаны отклониться")
        self.assertTrue(any("хеш не сошёлся" in line for line in logs))
        self.assertFalse(list(dest.glob("*.mp4")),
                         "непроверенный файл не должен остаться")

    def test_banned_hash_never_fetched(self):
        holder = self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        from app.mesh import feedback
        feedback.ban(self.db_b.conn, holder["digest"], note="тест")
        logs = []
        ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                str(self.root / "out3"), log=logs.append,
                                reason="")
        self.assertFalse(ok, "забаненный хеш не должен выбираться")
        self.assertTrue(any("стоп-листе" in line or
                            "пригодных" in line for line in logs), logs)

    def test_restore_tries_trusted_last_addr(self):
        """F5: последний рабочий адрес доверенного - в очереди адресатов.

        DHT мог не знать его (переезд, истёкший TTL): восстановление
        обязано пробовать проверенный путь и сразу ожидать по нему ключ
        устройства - личность подтверждается по TLS с первой пробы.
        """
        self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        key = "cd" * 32
        repo.truststore_add(self.db_b.conn, key, addr="198.51.100.7:4444")
        seen = {}

        def capture(remote_id, addrs, expects=None, **kw):
            seen["addrs"] = list(addrs)
            seen["expects"] = expects or {}
            return []

        with mock.patch.object(client, "collect_manifests",
                               side_effect=capture):
            ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                    str(self.root / "out-f5"), reason="")
        self.assertFalse(ok, "без манифестов восстановление не пройдёт")
        self.assertIn("198.51.100.7:4444", seen["addrs"],
                      "адрес доверенного устройства обязан пробоваться")
        self.assertEqual(
            seen["addrs"][:2],
            [f"127.0.0.1:{self.port}", "198.51.100.7:4444"],
            "порядок: явные адреса участников, затем проверенный путь "
            "доверенного, и только потом DHT-перебор")
        self.assertEqual(seen["expects"].get("198.51.100.7:4444"), key,
                         "ожидание ключа = личность с первой пробы")

    def test_strict_blocks_unverified_holder(self):
        """1.2: strict принимает манифесты только от подтверждённых."""
        self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        settings = self._settings({"mesh_strict": True})
        logs = []
        ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                str(self.root / "out-strict"),
                                log=logs.append, reason="")
        self.assertFalse(ok, "неподтверждённый держатель в strict - отказ")
        self.assertTrue(any("strict" in line for line in logs), logs)
        self.assertFalse(list((self.root / "out-strict").glob("*.mp4"))
                         if (self.root / "out-strict").exists() else False)

        # подтверждаем ключ держателя - путь открывается
        pubkey = identity.get_identity()[1].hex()
        repo.truststore_verify(self.db_b.conn, pubkey)
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                    str(self.root / "out-strict2"),
                                    log=logs.append, reason="")
        self.assertTrue(ok, logs)
    def test_friend_fetch_of_strangers_row(self):
        """2.1: чужая строка у друга - проверенный файл + провенанс.

        Правило B3 не ломается: строка в индекс НЕ заводится, хеш
        берётся из ПОДПИСАННОГО манифеста автора каталога (origin).
        """
        holder = self.seed_holder()
        receiver = self.seed_receiver()
        origin = identity.get_identity()[1].hex()
        dest = self.root / "friend-out"
        dest.mkdir()
        logs = []
        before = self.db_b.conn.execute(
            "SELECT COUNT(*) AS c FROM videos").fetchone()["c"]
        from app.mesh import verify as mesh_verify
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                              "errors": []}):
            ok = mesh_fetch.restore_friend(
                self.db_b.conn,
                {"remote_id": "vid000000001", "origin": origin,
                 "title": "Клип"},
                receiver["addr"], str(dest), log=logs.append)
        self.assertTrue(ok, logs)
        files = list(dest.glob("*.mp4"))
        self.assertEqual(len(files), 1, files)
        from app.indexer import file_hash
        self.assertEqual(file_hash(files[0]), holder["digest"],
                         "sha256 сверен с подписанным манифестом")
        sidecar = files[0].with_suffix(".post.json")
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(payload["origin"], "friend")
        self.assertEqual(payload["from"], origin)
        self.assertEqual(payload["sha256"], holder["digest"])
        after = self.db_b.conn.execute(
            "SELECT COUNT(*) AS c FROM videos").fetchone()["c"]
        self.assertEqual(after, before, "строка в индекс НЕ заводится")

    def test_friend_fetch_refuses_foreign_key(self):
        """2.1: канал обязан открыться ключом автора каталога."""
        self.seed_holder()
        receiver = self.seed_receiver()
        dest = self.root / "friend-bad"
        dest.mkdir()
        logs = []
        ok = mesh_fetch.restore_friend(
            self.db_b.conn,
            {"remote_id": "vid000000001", "origin": "ab" * 32,
             "title": "Клип"},
            receiver["addr"], str(dest), log=logs.append)
        self.assertFalse(ok, "чужой ключ не должен проходить: " + str(logs))
        self.assertEqual(list(dest.iterdir()), [], "ничего не должно ляг")

    def test_revoked_origin_blocks_friend_fetch(self):
        """Забор у друга по чужой строке держит барьер отзыва.

        restore_friend не спрашивает strict (граница 1.2 сверена отдельной
        проверкой), но штатный фильтр отзыва обязан отсекать отозванный ключ
        автора каталога и не оставлять на диске ни файла, ни части.
        """
        self.seed_holder()
        receiver = self.seed_receiver()
        origin = identity.get_identity()[1].hex()
        repo.truststore_revoke(self.db_b.conn, origin)
        dest = self.root / "friend-revoked"
        dest.mkdir()
        logs: list = []
        ok = mesh_fetch.restore_friend(
            self.db_b.conn,
            {"remote_id": "vid000000001", "origin": origin,
             "title": "Клип"},
            receiver["addr"], str(dest), log=logs.append)
        self.assertFalse(ok, "отозванный ключ обязан закрывать забор: "
                            + str(logs))
        self.assertTrue(any("отозванным доверием" in line for line in logs),
                        logs)
        self.assertEqual(list(dest.iterdir()), [],
                         "отказ не должен оставить файл или часть")

    def test_redial_after_ip_change(self):
        """Критерий приёмки этапа 1: смена IP дружбы восстанавливается сама.

        mesh_peers пуст, DHT не поднят - единственный источник адресов -
        адресная книга (1.3): старый мёртвый адрес + свежий «новый IP».
        """
        self.seed_holder()
        receiver = self.seed_receiver()
        pubkey = identity.get_identity()[1].hex()
        repo.truststore_verify(self.db_b.conn, pubkey)
        repo.peer_addr_add(self.db_b.conn, pubkey, "127.0.0.1:1",
                           "probe")           # старый IP дружбы (мёртв)
        repo.peer_addr_add(self.db_b.conn, pubkey, receiver["addr"],
                           "fetch")           # «новый IP» после переезда
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        settings = {"mesh_enabled": True, "mesh_strict": True}
        logs = []
        dest = self.root / "out-redial"
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                    str(dest), log=logs.append, reason="")
        self.assertTrue(ok, f"редиал по адресной книге должен найти "
                            f"друга после смены IP: {logs}")
        self.assertTrue((dest / "Клип [vid000000001].mp4").is_file())
        # успешный перенос обновил свежесть адреса (источник fetch)
        fresh = repo.peer_addr_list(self.db_b.conn, pubkey, limit=1)
        self.assertEqual(fresh[0]["addr"], receiver["addr"])

    def test_revoked_device_is_refused_and_restorable(self):
        """Отзыв доверия (truststore) отсекает манифесты и будущие файлы.

        Ключ держателя известен (в тестах оба узла в одном процессе) -
        отзываем его у восстанавливающего и проверяем, что путь закрыт,
        а снятие отзыва открывает его снова.
        """
        self.seed_holder()
        receiver = self.seed_receiver()
        pubkey = identity.get_identity()[1].hex()
        repo.truststore_revoke(self.db_b.conn, pubkey)
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        dest = self.root / "out-revoked"
        logs = []
        ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                str(dest), log=logs.append, reason="")
        self.assertFalse(ok, "отзыв обязан отсекать и будущие файлы")
        self.assertTrue(any("отозванным доверием" in line for line in logs),
                        logs)
        self.assertTrue(any("нет пригодных манифестов" in line
                            for line in logs), logs)
        self.assertFalse(list(dest.glob("*.mp4")))

        # Снятие отзыва возвращает путь восстановления
        repo.truststore_restore(self.db_b.conn, pubkey)
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                    str(dest), reason="")
        self.assertTrue(ok, "после снятия отзыва файл должен дойти")

    def test_missing_own_metadata_refused(self):
        self.seed_holder()
        row = {"id": 777, "remote_id": "vid000000001", "title": "Без меты"}
        self.db_b.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:vid000000002','youtube','vid000000002','X','known',"
            "'t','t')")
        row["id"] = self.db_b.conn.execute(
            "SELECT id FROM videos WHERE remote_id='vid000000002'"
        ).fetchone()["id"]
        logs = []
        ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                str(self.root / "out4"), log=logs.append)
        self.assertFalse(ok, "без своих метаданных сверять нечего")
        self.assertTrue(any("нет своих метаданных" in line for line in logs))

    def test_unsafe_remote_id_refused_before_part_path(self):
        """remote_id проверяется ДО склейки .part-пути (иначе '..' уводит)."""
        vid, _ = repo.upsert_video(self.db_b.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "key": "youtube:vid000000001", "title": "Клип",
            "origin": "yt-dlp"})
        row = {"id": vid, "remote_id": "../evil", "title": "x"}
        dest = self.root / "out-unsafe"
        logs: list = []
        ok = mesh_fetch.restore(self.db_b.conn, row, {"mesh_enabled": True},
                                str(dest), log=logs.append)
        self.assertFalse(ok)
        self.assertTrue(any("небезопасный" in line for line in logs), logs)
        self.assertFalse((self.root / "evil.mesh.part").exists(),
                         "part-файл не должен выйти из папки назначения")

    def test_peer_reputation_is_informational(self):
        """Носитель с историей: приём проходит, пометка - обязательна.

        Репутация ключа (сколько раз он приносил «несовпадение») - это
        информация для человека в журнале и в провенансе, а не барьер:
        блокирует только стоп-лист по самому хешу.
        """
        self.seed_holder()
        receiver = self.seed_receiver()
        from app.mesh import feedback
        pubkey = identity.get_identity()[1].hex()
        feedback.ban(self.db_b.conn, "sha256:" + "77" * 32,
                     peer=pubkey, note="старое несовпадение")
        feedback.ban(self.db_b.conn, "sha256:" + "78" * 32,
                     peer=pubkey, note="ещё одно")
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        logs = []
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                    str(self.root / "out7"),
                                    log=logs.append, reason="")
        self.assertTrue(ok, "репутация - информация, не барьер")
        self.assertTrue(any("несовпадения" in line for line in logs),
                        f"в журнале должна быть пометка: {logs}")
        files = [dict(r) for r in self.db_b.conn.execute(
            "SELECT format_json FROM files WHERE video_id=?",
            (receiver["vid"],))]
        provenance = json.loads(files[0]["format_json"])
        self.assertEqual(provenance["peer_offenses"], 2,
                         "провенанс обязан хранить историю носителя")

    def test_structure_failure_rejected(self):
        self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": False,
                                             "duration": 5.0,
                                             "errors": ["длительность"]}):
            logs = []
            ok = mesh_fetch.restore(self.db_b.conn, row, self._settings(),
                                    str(self.root / "out5"),
                                    log=logs.append)
        self.assertFalse(ok)
        self.assertTrue(any("структурная проверка" in line for line in logs))

    def test_dht_lookup_supplies_addresses(self):
        """restore БЕЗ ручных адресов находит участника через DHT.

        Сквозной путь: узел-анонсер объявляет файл (TCP-сервер А) ->
        значение лежит у узел-слушателя -> restore берёт адрес из DHT ->
        манифесты -> перенос -> проверки -> скачанный файл.
        """
        from app.mesh import dht as dht_mod
        holder = self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        # own в конструкторе: подмена после создания оставила бы в
        # RoutingTable устаревший id (самопроверка перестала бы ловить).
        announcer = dht_mod.DHTNode(multicast=False, port=0,
                                    own=os.urandom(dht_mod.NODE_ID_LEN))
        listener = dht_mod.DHTNode(multicast=False, port=0,
                                   own=os.urandom(dht_mod.NODE_ID_LEN))
        with mock.patch.object(dht_mod, "BOOTSTRAP", ()):
            pa = announcer.start_sync()
            pl = listener.start_sync()
            try:
                announcer.table.add(dht_mod.Contact(listener.own, "127.0.0.1", pl))
                listener.table.add(dht_mod.Contact(announcer.own, "127.0.0.1", pa))
                accepted = announcer.announce_sync("vid000000001", self.port)
                self.assertGreater(accepted, 0, "значение должно дойти")
                dht_mod.set_current(listener)
                settings = {"mesh_enabled": True}    # БЕЗ ручных адресов!
                logs = []
                with mock.patch.object(mesh_verify, "probe",
                                       return_value={"checked": True,
                                                     "ok": None,
                                                     "duration": 213.0,
                                                     "errors": []}):
                    ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                            str(self.root / "out6"),
                                            log=logs.append, reason="")
                self.assertTrue(ok, logs)
                self.assertTrue((self.root / "out6" /
                                 "Клип [vid000000001].mp4").is_file())
            finally:
                dht_mod.set_current(None)
                announcer.stop_sync()
                listener.stop_sync()


class TestCatalog(MeshNetCase):
    """B3: каталог держателя - подпись, канал, зеркало, восстановление."""

    def test_catalog_endpoint_signed_and_truthful(self):
        holder = self.seed_holder()
        self.trust_self()
        status, _headers, body = self.signed_get("/catalog")
        self.assertEqual(status, 200)
        snapshot = json.loads(body)
        self.assertEqual(snapshot["pubkey"],
                         identity.get_identity()[1].hex())
        entries, error = catalog_mod.verify(snapshot)
        self.assertIsNone(error, error)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["remote_id"], "vid000000001")
        self.assertEqual(entries[0]["sha256"], holder["digest"])
        self.assertTrue(entries[0]["title"])

    def test_tampered_catalog_refused_by_client(self):
        """Подмена тела после подписи ловится проверкой каталога."""
        self.seed_holder()
        self.trust_self()
        status, _headers, body = self.signed_get("/catalog")
        snapshot = json.loads(body)
        snapshot["entries"][0]["sha256"] = "sha256:" + "ff" * 32
        entries, error = catalog_mod.verify(snapshot)
        self.assertIsNone(entries)
        self.assertIn("подпись", error)
        self.assertEqual(status, 200, "сам сервер отвечает честно")

    def test_collect_and_apply_lww_snapshot(self):
        self.seed_holder()
        receiver = self.seed_receiver()
        self.trust_self()
        found = client.collect_catalogs([receiver["addr"]])
        self.assertEqual(len(found), 1)
        addr, pubkey, entries, generated_at = found[0]
        self.assertEqual(pubkey, identity.get_identity()[1].hex())
        self.assertTrue(generated_at, "снимок несёт метку свежести")

        stats = repo.catalog_apply(self.db_b.conn, pubkey, entries,
                                   addr=addr, generated_at=generated_at)
        self.assertEqual(stats["added"], 1)
        rows = repo.catalog_list(self.db_b.conn)
        self.assertEqual(rows[0]["remote_id"], "vid000000001")
        self.assertEqual(rows[0]["own"], 1, "строка есть и в моём индексе")

        stats = repo.catalog_apply(self.db_b.conn, pubkey, entries,
                                   addr=addr, generated_at=generated_at)
        self.assertEqual((stats["added"], stats["updated"]), (0, 0),
                         "повторный снапшот без изменений - тихо")

        stats = repo.catalog_apply(self.db_b.conn, pubkey, [], addr=addr,
                                   generated_at=str(float(generated_at) + 1))
        self.assertEqual(stats["removed"], 1,
                         "снимок без строки = файл у участника ушёл")
        self.assertEqual(repo.catalog_list(self.db_b.conn), [])

    def test_restore_from_catalog_with_pinned_key(self):
        """Зеркало -> своя строка -> восстановление с expect=origin."""
        self.seed_holder()
        receiver = self.seed_receiver()
        self.trust_self()
        found = client.collect_catalogs([receiver["addr"]])
        addr, pubkey, entries, generated_at = found[0]
        repo.catalog_apply(self.db_b.conn, pubkey, entries, addr=addr,
                           generated_at=generated_at)

        own = repo.catalog_own(self.db_b.conn, "vid000000001")
        self.assertIsNotNone(own)
        row = {"id": own["id"], "remote_id": "vid000000001",
               "title": own["title"]}
        # Канал обязан открыться ключом автора каталога
        settings = {"mesh_enabled": True,
                    "mesh_peers": f"{addr}@{pubkey}"}
        dest = self.root / "out-catalog"
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                    str(dest), reason="каталог")
        self.assertTrue(ok, "восстановление из зеркала должно пройти")
        self.assertTrue((dest / "Клип [vid000000001].mp4").is_file())


class TestCatalogAuth(MeshNetCase):
    """Б1: /catalog - только подписанный запрос доверенного устройства."""

    def test_unsigned_catalog_401(self):
        self.seed_holder()
        status, _headers, body = self.raw_get("/catalog")
        self.assertEqual(status, 401)
        self.assertIn("не подписан", json.loads(body)["error"])

    def test_unknown_key_403(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import \
            Ed25519PrivateKey
        self.seed_holder()
        status, _headers, body = self.signed_get(
            "/catalog", key=Ed25519PrivateKey.generate())
        self.assertEqual(status, 403)
        self.assertIn("не знакомо", json.loads(body)["error"])

    def test_revoked_key_403(self):
        self.seed_holder()
        key = self.trust_self()
        repo.truststore_revoke(self.db_a.conn, key)
        status, _headers, body = self.signed_get("/catalog")
        self.assertEqual(status, 403)
        self.assertIn("отозвано", json.loads(body)["error"])

    def test_replayed_nonce_403(self):
        self.seed_holder()
        self.trust_self()
        nonce = "ab" * 16
        first, _h, _b = self.signed_get("/catalog", nonce=nonce)
        second, _h2, body = self.signed_get("/catalog", nonce=nonce)
        self.assertEqual(first, 200)
        self.assertEqual(second, 403)
        self.assertIn("повтор", json.loads(body)["error"])

    def test_stale_timestamp_403(self):
        import time
        self.seed_holder()
        self.trust_self()
        status, _headers, body = self.signed_get(
            "/catalog", ts=int(time.time()) - 301)
        self.assertEqual(status, 403)
        self.assertIn("окна", json.loads(body)["error"])

    def test_strict_requires_verified(self):
        self.seed_holder()
        key = self.trust_self()               # TOFU - в strict недостаточно
        self.server.stop()
        self.server = server.PeerServer(
            self.db_a, port=0, settings=lambda: {"mesh_strict": True})
        self.port = self.server.start()
        status, _headers, body = self.signed_get("/catalog")
        self.assertEqual(status, 403)
        self.assertIn("strict", json.loads(body)["error"])
        repo.truststore_verify(self.db_a.conn, key)
        status, _headers, _body = self.signed_get("/catalog")
        self.assertEqual(status, 200, "verified - каталог отдаётся")

    def test_collect_catalogs_signed_end_to_end(self):
        self.seed_holder()
        receiver = self.seed_receiver()
        self.trust_self()
        found = client.collect_catalogs([receiver["addr"]])
        self.assertEqual(len(found), 1, "подписанный запрос принят")
        _addr, _key, entries, generated_at = found[0]
        self.assertEqual(entries[0]["remote_id"], "vid000000001")
        self.assertTrue(generated_at)

    def test_collect_catalogs_reports_403_by_address(self):
        """Отказ не проглатывается: адрес и причина видны вызывающему."""
        self.seed_holder()
        receiver = self.seed_receiver()
        errors: dict = {}
        found = client.collect_catalogs([receiver["addr"]], errors=errors)
        self.assertEqual(found, [])
        self.assertIn(receiver["addr"], errors)
        self.assertIn("403", errors[receiver["addr"]])

    def test_unsafe_remote_id_refused(self):
        """remote_id от участника - не кусок пути: '..' не проходит."""
        import time
        self.assertFalse(catalog_mod.remote_id_ok("../../x"))
        self.assertFalse(catalog_mod.remote_id_ok("a/b"))
        self.assertFalse(catalog_mod.remote_id_ok("a\\b"))
        self.assertTrue(catalog_mod.remote_id_ok("vid000000001"))

        snapshot = {
            "generated_at": str(time.time()),
            "entries": [{"remote_id": "../../x", "title": "x",
                         "duration_s": None, "synced_at": "",
                         "updated_at": "", "sha256": ""}],
            "pubkey": identity.get_identity()[1].hex()}
        snapshot["sig"] = identity.sign(
            catalog_mod._canonical(snapshot)).hex()
        entries, error = catalog_mod.verify(snapshot)
        self.assertIsNone(entries)
        self.assertIn("небезопасный", error)

        with self.assertRaises(ValueError):
            client.fetch("../../x", "127.0.0.1:1", str(self.root / "p.part"))

    def test_catalog_does_not_save_ephemeral_source_port(self):
        """Порт источника эфемерный - без известного адреса не пишем ничего."""
        self.seed_holder()
        key = self.trust_self()
        status, _headers, _body = self.signed_get("/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(repo.peer_addr_list(self.db_a.conn, key), [],
                         "эфемерный порт стал бы мёртвым адресом редиала")

    def test_catalog_refreshes_known_address(self):
        """Известный рабочий адрес устройства обновляется источником catalog."""
        self.seed_holder()
        key = self.trust_self()
        repo.truststore_add(self.db_a.conn, key, addr="192.0.2.10:4444")
        status, _headers, _body = self.signed_get("/catalog")
        self.assertEqual(status, 200)
        rows = repo.peer_addr_list(self.db_a.conn, key)
        self.assertEqual(rows[0]["addr"], "192.0.2.10:4444")
        self.assertEqual(rows[0]["source"], "catalog")

    def test_shared_rate_limiter_per_server(self):
        """Один лимитер на сервер, а не на каждое из 32 соединений."""
        self.seed_holder()
        self.server.stop()
        self.server = server.PeerServer(self.db_a, port=0, rate_bps=1_000_000)
        self.port = self.server.start()
        limiter = self.server._httpd.rate_limiter
        self.assertIsInstance(limiter, pacing.SharedRateLimiter)
        self.assertEqual(limiter.rate, 1_000_000)


class TestEncryptedFetch(MeshNetCase):
    """B2: файл уходит шифроблоками под ключ получателя."""

    def test_encrypted_fetch_roundtrip(self):
        holder = self.seed_holder()
        self.seed_receiver()
        part = self.root / "enc.part"
        result = client.fetch(
            "vid000000001", f"127.0.0.1:{self.port}", str(part),
            encrypt_to=crypt_mod.own_x25519_public())
        self.assertEqual(result["resumed_from"], 0,
                         "шифрованный путь начинается с нуля")
        self.assertEqual(result["written"], os.path.getsize(holder["path"]))
        from app.indexer import file_hash
        self.assertEqual(file_hash(str(part)), holder["digest"],
                         "расшифрованный файл должен сходиться по хешу")

    def test_range_with_encryption_refused(self):
        self.seed_holder()
        key = crypt_mod.own_x25519_public().hex()
        status, _headers, body = self.raw_get(
            f"/file/vid000000001?enc=v1&pk={key}",
            headers={"Range": "bytes=10-"})
        self.assertEqual(status, 400, "дозапись шифропотока не поддержана")
        self.assertIn("дозапись", json.loads(body).get("error", ""))

    def test_plaintext_still_works_beside_encryption(self):
        """Старый клиент (без ?enc) не замечен - обратная совместимость."""
        holder = self.seed_holder()
        status, _headers, body = self.raw_get("/file/vid000000001")
        self.assertEqual(status, 200)
        from app.indexer import file_hash
        part = self.root / "plain.bin"
        part.write_bytes(body)
        self.assertEqual(file_hash(str(part)), holder["digest"])

    def test_restore_with_mesh_encrypt_setting(self):
        self.seed_holder()
        receiver = self.seed_receiver()
        row = {"id": receiver["vid"], "remote_id": "vid000000001",
               "title": "Клип"}
        settings = {"mesh_enabled": True,
                    "mesh_peers": f"127.0.0.1:{self.port}",
                    "mesh_encrypt": True}
        logs = []
        dest = self.root / "out-enc"
        with mock.patch.object(mesh_verify, "probe",
                               return_value={"checked": True, "ok": None,
                                             "duration": 213.0,
                                             "errors": [], "skipped": "тест"}):
            ok = mesh_fetch.restore(self.db_b.conn, row, settings,
                                    str(dest), log=logs.append, reason="")
        self.assertTrue(ok, logs)
        self.assertTrue(any("под мой ключ" in line for line in logs), logs)
        self.assertTrue((dest / "Клип [vid000000001].mp4").is_file())


class TestSasConfirmationSides(MeshNetCase):
    """Односторонность подтверждения SAS (ограничение названо в §4 docs/mesh-platform.md).

    Сервер считает те же слова и показывает их оператору в журнале, но
    доверие НЕ записывает: verified_via="sas" пишет только инициатор после
    подтверждения человека (gui.trust_sas_confirm). Клиент до подтверждения
    не пишет пин адреса - устройство запоминается сверкой, а не её началом.
    Если эти ветки молча перестроятся (сервер начнёт подтверждать сам или
    пин появится до сверки), проверка отказывает и требует пересмотра
    текстов - поведение меняется, а не только вид.
    """

    def test_server_shows_words_but_writes_no_trust(self):
        self.seed_holder()
        status, _headers, body = self.raw_get(
            "/sas/?eph=" + "ab" * 32 + "&id=" + "cd" * 32 + "&method=words")
        self.assertEqual(status, 200, body)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload.get("method"), "words",
                         "сервер обязан вернуть тот же формат сверки")
        self.assertEqual(len(payload.get("eph") or ""), 64,
                         "эфемерный ключ сервера (32 байта hex) обязан "
                         "присутствовать в ответе")
        rows = self.db_a.conn.execute(
            "SELECT COUNT(*) AS c FROM truststore").fetchone()["c"]
        self.assertEqual(rows, 0,
                         "сервер записал доверие сам - подтверждение стало "
                         "неявным со стороны принимающей машины")
        import inspect
        src = inspect.getsource(server._Handler._send_sas)
        self.assertIn('log(f"SAS[', src,
                      "сервер перестал журналировать слова для оператора - "
                      "«сверьте на его экране» исчезло из принимающей стороны")

    def test_no_pin_before_human_confirmation(self):
        self.seed_holder()
        addr = f"127.0.0.1:{self.port}"
        result = client.sas_begin(addr, method="words")
        self.assertEqual(len(result["shown"]), 12, result)
        self.assertEqual(channel_mod.pin_get(addr), "",
                         "пин адреса появился до подтверждения человека - "
                         "устройство запомнилось бы без сверки")

    def test_icon_format_carries_indexes_for_the_painter(self):
        """Иконки: SVG для сайта + индексы 0..63 для Flutter-рисовальщика.

        Flutter не умеет SVG без новой зависимости, поэтому рисует те же
        пиктограммы по индексам (sas._ICON_SHAPES/_ICON_COLORS). Контракт:
        восемь целых индексов рядом с восемью SVG-строками.
        """
        self.seed_holder()
        result = client.sas_begin(f"127.0.0.1:{self.port}", method="icons")
        self.assertEqual(result["method"], "icons")
        self.assertEqual(len(result["shown"]), 8)
        indexes = result.get("shown_indexes")
        self.assertIsInstance(indexes, list, result)
        self.assertEqual(len(indexes), 8)
        self.assertTrue(all(isinstance(i, int) and 0 <= i < 64
                            for i in indexes), indexes)


if __name__ == "__main__":
    unittest.main()
