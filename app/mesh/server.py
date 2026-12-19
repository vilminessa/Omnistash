"""Mesh-сервер: отдаёт манифесты и файлы участникам (с Range).

Только то, что у меня проверено: файл отдаётся, если для него известен
sha256 (files.hash) - ничем непроверенным не делимся. Манифест
подписывается нашим ключом на лету (manifest.build), поэтому дата синка
и хеш всегда свежие относительно базы.

Модель доверия GET-маршрутов (подробно - auth.py и docs/mesh-platform.md):
  * /manifest/<id> и /file/<id> - обмен по id: запросчик НЕ
    аутентифицируется, сервер доказывает личность TLS-аттестацией, а
    принимающая сторона проверяет подпись манифеста (ключ = ключ
    канала), sha256, свою строку, стоп-лист, отзыв и strict;
  * /catalog - снимок индекса: только устройству из truststore с
    подписанным запросом (auth.check_request; без подписи - 401,
    незнакомому/отозванному - 403, в strict - только verified).

POST /request - канал «друг просит файл у меня как у ретранслятора»:
подписанный запрос проверяется здесь (ключ, окно 5 минут, лимит тела),
а решение выдаёт relay.accept (AUP, своя библиотека, квоты, журнал).

Работает в отдельном потоке (ThreadingHTTPServer): соединения участников
не трогают ни окно, ни очередь. Логи http.server глушим - строки уходят
в журнал программы самим сервером, а не в stderr.
"""

from __future__ import annotations

import json
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from urllib.parse import parse_qs

from . import auth
from . import catalog as catalog_mod
from . import channel as channel_mod
from . import crypt as crypt_mod
from . import manifest as manifest_mod
from . import pacing

# Отдаём только байты: тела файлов чанками, без чтения в память целиком.
CHUNK = 256 * 1024
# Тело /request: подписанный JSON ~400 байт; 64 КиБ - запас на будущие
# поля, а не транспорт для файлов (файлы идут /file чанками). Больше -
# 413 с причиной, тело дочитывается и выбрасывается.
RELAY_MAX_BODY = 64 * 1024
# Сколько ждём заголовки/тело запроса после рукопожатия: медленный клиент
# не держит рабочий поток вечно. Для ТЕЛА это общий дедлайн на весь запрос,
# а не таймаут каждого recv: иначе клиент, присылающий по байту, держал бы
# поток бесконечно. Раздача файла живёт по своему правилу ниже.
REQUEST_TIMEOUT = 30.0
# Отдача файла: большому файлу можно отдаваться минутами (общего дедлайна
# нет), но если клиент перестал читать и TCP-окно не двигается - соединение
# закрывается, а не висит вечно в wfile.write.
FILE_SEND_TIMEOUT = 120.0
# Минимальная скорость отдачи: за FILE_SEND_WINDOW секунд должно уйти не
# меньше FILE_SEND_MIN_BYTES. Таймаут одной записи не ловит клиента, который
# вычитывает по чуть-чуть (каждая send успевает, а файл «идёт» часами и
# держит слот из MAX_CONNECTIONS); окно ловит именно это. Минимум занижен
# намеренно (≈273 байт/с): даже самый медленный канал проходит, рвётся
# только вырожденный «по байту в минуту».
FILE_SEND_WINDOW = 60.0
FILE_SEND_MIN_BYTES = 16 * 1024
# Запас к REQUEST_TIMEOUT для сторожа запроса: штатный ответ (408) должен
# успеть уйти раньше, чем сторож закроет сокет.
WATCHDOG_GRACE = 1.0
# Предел одновременных соединений: поток на соединение не бесконечен.
MAX_CONNECTIONS = 32


class _Watchdog:
    """Абсолютный дедлайн запроса: закрывает сокет, если не успели.

    Таймаут сокета действует на ОДИН recv, а readline/read буферизованного
    файла делают их много: клиент, присылающий заголовки по байту, держал
    бы рабочий поток (и слот из MAX_CONNECTIONS) бесконечно. Таймер - предел
    на весь запрос целиком; запас WATCHDOG_GRACE оставляет штатному ответу
    (408) время уйти раньше принудительного закрытия.
    """

    def __init__(self, sock, timeout: float, log) -> None:
        self._sock = sock
        self._timeout = float(timeout)
        self._log = log
        self._timer: threading.Timer | None = None

    def arm(self) -> None:
        self.disarm()
        timer = threading.Timer(max(0.1, self._timeout), self._fire)
        timer.daemon = True
        timer.start()
        self._timer = timer

    def disarm(self) -> None:
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()

    def _fire(self) -> None:
        try:
            self._log(f"Mesh-сервер: запрос не дочитан за "
                      f"{self._timeout:g} с - соединение закрыто")
        except Exception:  # noqa: BLE001 - журнал не валит сторож
            pass
        try:
            # shutdown, а не close: блокирующийся recv в рабочем потоке
            # просыпается с EOF/ошибкой, и поток освобождает слот сам.
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class _SendWindow:
    """Окно минимальной скорости отдачи: за W секунд - не меньше M байт.

    Таймаут одной записи не ловит клиента, который вычитывает понемногу:
    каждая send возвращается, а перенос идёт часами. Скорость меряется
    окном от последней удачной проверки; окно без минимума - отдача
    прерывается (TimeoutError ловит вызывающий и пишет в журнал).
    """

    def __init__(self, window: float, minimum: int, clock=time.monotonic):
        self._window = float(window)
        self._minimum = int(minimum)
        self._clock = clock
        self._start = clock()
        self._sent = 0

    def add(self, count: int) -> None:
        self._sent += int(count)
        now = self._clock()
        elapsed = now - self._start
        if elapsed < self._window:
            return
        if self._sent < self._minimum:
            raise TimeoutError(
                f"за {elapsed:.0f} с отдано {self._sent} байт - меньше "
                f"{self._minimum} (клиент почти не читает)")
        self._start = now
        self._sent = 0


class _Server(ThreadingHTTPServer):
    """TCPServer без socket.getfqdn в server_bind + TLS на приёме.

    Стандартный server_bind зовёт getfqdn(адрес): на Windows обратный
    DNS для 0.0.0.0 висит на таймаутах - замер на этой машине: 17 секунд
    на ПОДЪЁМ сервера. Имя хоста участнику не нужно - только порт.

    Рукопожатие TLS идёт в РАБОЧЕМ потоке (finish_request), не в
    accept-цикле: медленный/чужой клиент не задерживает приём новых
    соединений. Число потоков ограничено семафором, а чтение запроса -
    таймаутом (см. REQUEST_TIMEOUT).
    """

    allow_reuse_address = True
    ctx: ssl.SSLContext | None = None
    log = staticmethod(lambda message: None)
    max_connections = MAX_CONNECTIONS

    def __init__(self, *args, rate_bps: int = 0, **kwargs) -> None:
        self._slots = threading.BoundedSemaphore(self.max_connections)
        # Один лимит отдачи на сервер, а не свой на каждое из 32
        # соединений: иначе суммарная скорость была бы в N раз выше.
        self.rate_limiter = pacing.SharedRateLimiter(rate_bps)
        super().__init__(*args, **kwargs)

    def server_bind(self) -> None:
        if self.allow_reuse_address:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()

    def process_request(self, request, client_address) -> None:
        """Поток на соединение - только под пределом; TLS - уже в потоке."""
        if not self._slots.acquire(blocking=False):
            self.log(f"Mesh-сервер: соединение от {client_address[0]} "
                     "отклонено: предел одновременных соединений")
            self.shutdown_request(request)
            return
        try:
            thread = threading.Thread(target=self._serve_connection,
                                      args=(request, client_address),
                                      daemon=True)
            thread.start()
        except BaseException:
            self._slots.release()
            raise

    def _serve_connection(self, request, client_address) -> None:
        try:
            self.process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def finish_request(self, request, client_address) -> None:
        """TLS поверх сокета - в рабочем потоке, с таймаутами.

        Рукопожатие ограничено HANDSHAKE_TIMEOUT, чтение заголовков/тела -
        REQUEST_TIMEOUT. Сбой рукопожатия уходит в handle_error (одна
        строка журнала), сервер продолжает принимать.
        """
        tls = None
        try:
            request.settimeout(channel_mod.HANDSHAKE_TIMEOUT)
            tls = self.ctx.wrap_socket(request, server_side=True)
            tls.settimeout(REQUEST_TIMEOUT)
            super().finish_request(tls, client_address)
        finally:
            if tls is not None:
                self.close_request(tls)

    def handle_error(self, request, client_address) -> None:
        """Отказ handshake (старый клиент, мусор) - не авария сервера.

        Ошибки внутри do_GET ловятся самим обработчиком и уходят
        участнику как HTTP-ответ; сюда попадает только то, что случилось
        до/вне запроса - печатаем одну строку вместо стектрейса.
        Разрыв соединения (клиент открыл канал и закрыл без запроса -
        ровно так делает «Проверить адрес») это НОРМА: молчим, а то
        журнал пугал строкой «соединение отклонено» на каждой пробе.
        """
        import sys
        error = sys.exc_info()[1]
        if error is None:
            return
        if isinstance(error, (ConnectionResetError, BrokenPipeError,
                              ConnectionAbortedError, TimeoutError)):
            return
        if isinstance(error, OSError) and getattr(error, "winerror", None) in (
                10053, 10054, 10060):
            return
        self.log(f"Mesh-сервер: соединение от {client_address[0]} "
                 f"отклонено: {type(error).__name__}: {error}")


class _Handler(BaseHTTPRequestHandler):
    server_version = "OmnistashMesh/1"
    database = None          # app.db.Database (своё соединение - в потоке)
    max_bytes = 0            # лимит размера файла (0 = без лимита)
    settings = staticmethod(lambda: {})   # настройки для relay-политики

    def log_message(self, *args) -> None:   # noqa: D102 - в stderr не пишем
        pass

    # -- дедлайн запроса ----------------------------------------------------

    _watchdog: _Watchdog | None = None

    def _disarm_watchdog(self) -> None:
        watchdog = getattr(self, "_watchdog", None)
        self._watchdog = None
        if watchdog is not None:
            watchdog.disarm()

    def handle_one_request(self) -> None:
        """Один запрос под абсолютным дедлайном (см. _Watchdog).

        Таймаут сокета ограничивает один recv, но не запрос: заголовки
        читаются readline (много recv), тело - read1-циклом со своим
        дедлайном. Сторож - последняя линия для заголовков и всего, что
        не уложилось: сокет закрывается, поток и слот освобождаются.
        """
        watchdog = _Watchdog(self.connection,
                             REQUEST_TIMEOUT + WATCHDOG_GRACE,
                             self.server.log)
        self._watchdog = watchdog
        watchdog.arm()
        try:
            super().handle_one_request()
        finally:
            self._disarm_watchdog()

    # -- разбор ------------------------------------------------------------

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code: int, reason: str) -> None:
        self._json(code, {"error": reason})

    def _find_file(self, remote_id: str):
        """(path, digest, size, synced_at) - только с известным хешом."""
        conn = self.database.conn
        row = conn.execute(
            """SELECT f.path, f.hash, f.size, v.synced_at
                 FROM videos v JOIN files f ON f.video_id = v.id
                WHERE v.remote_id = ? AND v.platform <> 'local'
                  AND f.kind = 'video' AND f.missing = 0
                  AND f.hash IS NOT NULL
                ORDER BY f.id LIMIT 1""",
            (str(remote_id),)).fetchone()
        if row is None:
            return None
        return dict(row)

    def _send_catalog_auth(self) -> None:
        """GET /catalog: снимок индекса - только доверенному устройству.

        Не обмен по id: запрос обязан быть подписан ключом устройства
        (auth.check_request) и устройство - быть в truststore. Успех
        обновляет контакты: truststore (last_addr не трогаем - порт
        источника эфемерный, по нему не дозвониться) и peer_addrs
        (источник catalog; известный рабочий адрес важнее наблюдённого).
        """
        from .. import repo

        key, code, reason = auth.check_request(
            self.database.conn, "/catalog", self.headers,
            strict=bool(self.settings().get("mesh_strict")))
        if code:
            self._error(code, reason)
            return
        # Запись уже есть (её проверил auth.check_request): не зовём
        # truststore_add и не трогаем решение человека - только адрес.
        device = repo.truststore_get(self.database.conn, key) or {}
        known = str(device.get("last_addr") or "")
        if known:
            # Порт источника у HTTP-клиента эфемерный: записать
            # "ip:случайный_порт" значило бы дать редиалу мёртвый адрес.
            # Нет известного рабочего адреса - не записываем ничего.
            repo.peer_addr_add(self.database.conn, key, known, "catalog")
        self._send_catalog()

    def _send_catalog(self) -> None:
        """Снапшот «что у меня есть» (B3): подписывается на лету.

        Попадают только строки с проверенным файлом - каталог не должен
        обещать того, чем участник не готов делиться. Вызывается только
        после auth.check_request (см. _send_catalog_auth).
        """
        conn = self.database.conn
        entries = [dict(row) for row in conn.execute(
            """SELECT v.remote_id, v.title, v.duration_s, v.synced_at,
                      v.updated_at, f.hash AS sha256
                 FROM videos v JOIN files f ON f.video_id = v.id
                WHERE v.platform <> 'local'
                  AND f.kind = 'video' AND f.missing = 0
                  AND f.hash IS NOT NULL
                ORDER BY v.updated_at DESC LIMIT ?""",
            (catalog_mod.MAX_ENTRIES,))]
        self._json(200, catalog_mod.build(entries))

    def _send_sas(self, query: str) -> None:
        """Обмен ephemeral для SAS-сверки (1.1, B2+S, канон a3fa9c7).

        Вызывается ТОЛЬКО внутри аттестованного TLS-канала. Запрос:
        /sas/?eph=<hex>&id=<ed25519 hex клиента>&method=<words|emoji|
        icons|digits>. id клиента нужен канону HKDF (info = пара идентич-
        ностей); ложный id ломает сверку только самому лжецу (его слова
        с сервером разойдутся). Свой ephemeral свежий на каждый запрос;
        сверяемый дайджест журналируется рендером выбранного формата.
        """
        from . import identity
        from . import sas as sas_mod

        params = parse_qs(query)
        try:
            peer_eph_hex = (params.get("eph") or [""])[0]
            peer_eph = bytes.fromhex(peer_eph_hex)
            if len(peer_eph) != 32:
                raise ValueError("не 32 байта")
            client_id = (params.get("id") or [""])[0].strip().lower()
            if len(client_id) != 64 or any(c not in "0123456789abcdef"
                                            for c in client_id):
                raise ValueError("id - 64 hex")
        except ValueError as exc:
            self._error(400, f"битый запрос SAS: {exc}")
            return
        method = (params.get("method") or ["words"])[0]
        if method not in sas_mod.METHODS:
            self._error(400, f"формат сверки: {sas_mod.METHODS}")
            return
        eph, eph_pub_hex = sas_mod.own_ephemeral()
        own_id = identity.get_identity()[1].hex()
        try:
            digest = sas_mod.digest_for(eph, peer_eph_hex, client_id, own_id)
        except ValueError as exc:
            # Нулевой/малого порядка ephemeral: сверка ничего не докажет.
            self._error(400, f"эфемерный ключ отклонён: {exc}")
            return
        rendered = sas_mod.render(method, digest)
        if method == "icons":
            shown = "индексы " + " ".join(
                str(i) for i in sas_mod.icons(digest))
        elif isinstance(rendered, str):
            shown = rendered          # digits - строка, не список
        else:
            shown = " ".join(str(x) for x in rendered)
        self.server.log(f"SAS[{method}] для собеседника "
                        f"(сверьте на его экране): {shown}")
        self._json(200, {"eph": eph_pub_hex, "method": method})

    # -- маршруты ----------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - имя из http.server
        # Заголовки прочитаны, тела у GET нет: дальше - работа и ответ,
        # сторож запроса больше не нужен (отдача файла живёт по окну).
        self._disarm_watchdog()
        raw_path = self.path or ""
        path, _, query = raw_path.partition("?")
        try:
            if path == "/catalog":
                self._send_catalog_auth()
                return

            if path == "/sas/":
                self._send_sas(query)
                return

            if path.startswith("/manifest/"):
                remote_id = path[len("/manifest/"):]
                found = self._find_file(remote_id)
                if not found:
                    self._error(404, "нет проверенного файла")
                    return
                item = manifest_mod.build(
                    remote_id=remote_id, digest=found["hash"],
                    size=int(found["size"] or 0),
                    synced_at=found["synced_at"])
                self._json(200, item)
                return

            if path.startswith("/file/"):
                self._send_file(path[len("/file/"):], query)
                return

            self._error(404, "неизвестный путь")
        except (BrokenPipeError, ConnectionResetError):
            pass                             # участник отключился - не беда
        except Exception as exc:             # noqa: BLE001 - сервер не должен умереть
            self._server_error(path, exc)

    def do_POST(self) -> None:  # noqa: N802 - имя из http.server
        path = (self.path or "").partition("?")[0]
        try:
            if path == "/request":
                self._relay_request()
                return
            self._error(404, "неизвестный путь")
        except (BrokenPipeError, ConnectionResetError):
            pass                             # участник отключился - не беда
        except Exception as exc:             # noqa: BLE001 - сервер не должен умереть
            self._server_error(path, exc)

    def _server_error(self, path: str, exc: Exception) -> None:
        """Внутренняя ошибка: подробности - в журнал, клиенту - общее.

        Текст исключения может нести пути, ключи и прочее с машины -
        участнику он не уходит. Ответ честный: 500 и «внутренняя ошибка».
        """
        try:
            self.server.log(f"Mesh-сервер: ошибка {path}: "
                            f"{type(exc).__name__}: {exc}")
        except Exception:  # noqa: BLE001 - журнал не должен валить ответ
            pass
        try:
            self._error(500, "внутренняя ошибка сервера")
        except Exception:  # noqa: BLE001
            pass

    # -- relay: подписанный запрос файла ------------------------------------

    def _read_body(self, limit: int) -> tuple[bytes | None, int, str]:
        """Тело запроса целиком -> (байты, 0, "") или (None, код, причина).

        Дедлайн ОДИН на всё тело (REQUEST_TIMEOUT), а не на каждый recv:
        медленный клиент не может удлинить ожидание, присылая по байту.
        Для этого читаем read1 (один recv за вызов) и перед каждым куском
        сверяемся с дедлайном: буферизованный read(n) внутри крутит recv,
        пока не наберёт n, и таймаут одного recv его не ограничивает.
        Больше лимита тело дочитывается и выбрасывается: иначе остаток
        «съел» бы следующий запрос в том же соединении; не успели
        дочитать - соединение закрывается (close_connection).
        """
        deadline = time.monotonic() + REQUEST_TIMEOUT
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return None, 400, "битая длина тела"
        if length <= 0:
            return None, 400, "пустое тело запроса"

        def read_piece(count: int) -> bytes | None:
            """Один кусок до count байт в пределах дедлайна; None - не успели."""
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.connection.settimeout(left)
            try:
                return self.rfile.read1(min(CHUNK, count))
            except (TimeoutError, OSError):
                return None           # дедлайн или обрыв - тело не получено

        def read_exact(count: int) -> bytes | None:
            """Прочитать count байт до общего дедлайна; None - не успели."""
            chunks: list[bytes] = []
            while count > 0:
                piece = read_piece(count)
                if not piece:
                    return None
                chunks.append(piece)
                count -= len(piece)
            return b"".join(chunks)

        def discard(count: int) -> bool:
            """Дочитать и ВЫБРОСИТЬ тело сверх лимита; False - не успели.

            Не `read_exact`: тот копит куски в список и склеивает, то есть
            тело в 8 МиБ при лимите 64 КиБ заняло бы вдвое больше (замер
            ревью 12.12). Здесь память - один кусок CHUNK.
            """
            while count > 0:
                piece = read_piece(count)
                if not piece:
                    return False
                count -= len(piece)
            return True

        try:
            if length > limit:
                if not discard(length):
                    # Остаток не дочитан: следующий запрос в этом
                    # соединении разбирать уже нельзя - закрываем.
                    self.close_connection = True
                return None, 413, f"тело больше лимита {limit} байт"
            body = read_exact(length)
            if body is None:
                self.close_connection = True
                return None, 408, f"тело не получено за {REQUEST_TIMEOUT:g} с"
            # Ответ надо успеть записать: чтение оставило таймаут «до дедлайна».
            self.connection.settimeout(REQUEST_TIMEOUT)
            return body, 0, ""
        finally:
            # Тело прочитано/отброшено: сторож запроса больше не нужен.
            self._disarm_watchdog()

    def _relay_request(self) -> None:
        """POST /request: друг просит файл у меня как у ретранслятора.

        Тело - подписанный JSON {remote_id, pubkey, size, ts, nonce, sig}.
        Подпись Ed25519 проверяется по заявленному ключу (identity.verify;
        отпечаток - identity.fingerprint, он же в журнале), ts - секунды
        UNIX в окне 5 минут, nonce - одноразовый маркер (анти-replay:
        повтор той же подписи отвергается). Дальше relay.accept: AUP, своя
        библиотека, квоты и журнал; ответ называет итог, а не молчит.
        """
        from .. import repo
        from . import identity
        from . import relay

        # Адрес источника - вторая ось квот: новый ключ с того же адреса
        # не обнуляет израсходованное (relay.usage).
        source = str(self.client_address[0])
        raw, code, reason = self._read_body(RELAY_MAX_BODY)
        if raw is None:
            self._json(code, {"ok": False, "reason": reason})
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._json(400, {"ok": False, "reason": "тело не JSON"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"ok": False, "reason": "тело - не объект"})
            return

        value = payload.get("remote_id")
        remote_id = value.strip() if isinstance(value, str) else ""
        if (not remote_id or len(remote_id) > relay.MAX_REMOTE_ID
                or any(ch.isspace() or ord(ch) < 32 for ch in remote_id)):
            self._json(400, {"ok": False, "reason": "пустой/битый remote_id"})
            return
        try:
            size = int(payload.get("size") or 0)
            ts = int(payload.get("ts") or 0)
        except (TypeError, ValueError, OverflowError):
            # JSON 1e400 -> float('inf'): int() бросает OverflowError, и без
            # него запрос уходил бы в 500 вместо честного 400.
            self._json(400, {"ok": False, "reason": "size/ts - не числа"})
            return
        if size < 0 or ts <= 0:
            self._json(400, {"ok": False, "reason": "size/ts вне диапазона"})
            return
        nonce = str(payload.get("nonce") or "").strip().lower()
        if not relay.nonce_ok(nonce):
            self._json(400, {"ok": False, "reason": "пустой/битый nonce"})
            return
        claimed = str(payload.get("pubkey") or "").strip().lower()
        try:
            pub_raw = bytes.fromhex(claimed)
            sig = bytes.fromhex(str(payload.get("sig") or "").strip())
        except ValueError:
            pub_raw, sig = b"", b""
        message = relay.request_message(remote_id, size, ts, nonce)
        if len(pub_raw) != 32 or not identity.verify(pub_raw, message, sig):
            # Отказ тоже в журнал: запрос назвался ключом - разбор
            # полезен тому же ключу, а declined квоту не расходует.
            # requester="-" обязательно: подпись не сошлась, ключ не
            # доказан, и подделка не должна выглядеть в журнале как
            # запрос от реального устройства. Заявленный отпечаток -
            # только в тексте причины.
            shown = (identity.fingerprint(pub_raw) if len(pub_raw) == 32
                     else claimed[:16])
            reason = "подпись запроса не сошлась"
            if shown:
                reason += ", заявлен " + shown
            relay.decline(self.database.conn,
                          requester="-",
                          remote_id=remote_id, size=size,
                          reason=reason, source=source)
            self._json(403, {"ok": False,
                             "reason": "подпись запроса не сошлась"})
            return
        # Отзыв действует всегда: подпись доказала ключ, а отозванному
        # устройству relay не помогает. Незнакомый ключ не запрещаем -
        # обмен по id рассчитан и на участников без SAS (TOFU).
        device = repo.truststore_get(self.database.conn, claimed)
        if device and device.get("revoked_at"):
            relay.decline(self.database.conn, requester=claimed,
                          remote_id=remote_id, size=size,
                          reason="доверие устройству отозвано", source=source)
            self._json(403, {"ok": False,
                             "reason": "доверие устройству отозвано"})
            return
        if abs(time.time() - ts) > relay.WINDOW_SECONDS:
            relay.decline(self.database.conn, requester=claimed,
                          remote_id=remote_id, size=size,
                          reason="запрос вне окна 5 минут", source=source)
            self._json(403, {"ok": False, "reason":
                             "запрос вне окна 5 минут - повторите"})
            return
        if not relay.remember_nonce(self.database.conn, nonce):
            # Подпись верна, но этот nonce уже был: та же подпись
            # пришла повторно (replay/двойная отправка) - не исполняем.
            relay.decline(self.database.conn, requester=claimed,
                          remote_id=remote_id, size=size,
                          reason="повтор запроса (nonce уже использован)",
                          source=source)
            self._json(403, {"ok": False, "reason":
                             "повтор запроса - nonce уже использован"})
            return
        # Квота считается по СВОЕМУ размеру файла, а не по числу из
        # запроса: заявку делает запросчик, и через неё лимит не обойти.
        # Размер из индекса - единственный факт, который у нас есть.
        own = self.database.conn.execute(
            "SELECT MAX(f.size) AS size FROM files f "
            "JOIN videos v ON v.id = f.video_id "
            "WHERE v.remote_id=? AND f.kind='video' "
            "AND f.hash IS NOT NULL", (remote_id,)).fetchone()
        actual = int((own["size"] if own else 0) or 0)
        if actual > 0:
            size = actual
        self._json(200, relay.accept(self.database.conn, requester=claimed,
                                     remote_id=remote_id, size=size,
                                     config=self.settings(), source=source))

    def _send_file(self, remote_id: str, query: str = "") -> None:
        import os
        found = self._find_file(remote_id)
        if not found:
            self._error(404, "нет проверенного файла")
            return
        path = found["path"]
        try:
            total = os.path.getsize(path)
        except OSError:
            self._error(404, "файл недоступен")
            return

        # Лимит размера (B1.7): больше - не отдаём ВООБЩЕ, ни байта и
        # ни в шифрованном виде; клиенту - честный отказ в журнал.
        if self.max_bytes and total > self.max_bytes:
            self._error(413, f"файл {total / pacing.MIB:.1f} МиБ больше "
                             f"лимита {self.max_bytes // pacing.MIB} МиБ - "
                             "не отдаётся")
            return

        start, end = 0, total - 1
        range_header = self.headers.get("Range")

        # Шифрование под ключ получателя (B2): ?enc=v1&pk=<x25519 hex>.
        # Дозапись в этом режиме не поддерживаем (блоки шифруются с
        # нуля) - честный отказ вместо тихой порчи файла.
        params = parse_qs(query)
        enc = (params.get("enc") or [""])[0]
        pk = (params.get("pk") or [""])[0]
        if enc or pk:
            if enc != "v1" or not pk:
                self._error(400, "непонятный запрос шифрования")
                return
            if range_header:
                self._error(400, "с шифрованием дозапись не поддерживается")
                return
            try:
                recipient_pub = bytes.fromhex(pk)
                envelope, eph = crypt_mod.build_envelope(
                    recipient_pub, str(found["hash"] or ""), total)
            except (ValueError, crypt_mod.CryptError) as exc:
                self._error(400, f"ключ получателя отклонён: {exc}")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length",
                             str(crypt_mod.cipher_size(total)))
            self.send_header(crypt_mod.HEADER,
                             crypt_mod.envelope_header(envelope))
            self.end_headers()
            # Не общий дедлайн (файл может идти долго), а простой на
            # запись: клиент, переставший читать, не держит поток вечно.
            self.connection.settimeout(FILE_SEND_TIMEOUT)
            try:
                # Темп действует и на шифропоток: обёртка пишет и
                # учитывает байты, не меняя crypt-код. Лимитер общий на
                # сервер - параллельные отдачи делят одну полосу.
                limiter = self.server.rate_limiter
                window = _SendWindow(FILE_SEND_WINDOW, FILE_SEND_MIN_BYTES)

                def writer(data: bytes) -> None:
                    self.wfile.write(data)
                    limiter.consume(len(data))
                    window.add(len(data))

                crypt_mod.seal_file(writer, path, envelope, eph)
            except TimeoutError:
                self.server.log("Mesh-сервер: отдача прервана - клиент "
                                "не читает")
            except (OSError, crypt_mod.CryptError):
                pass                        # файл пропал во время отдачи
            return

        partial = False
        if range_header and range_header.startswith("bytes="):
            try:
                first, _, last = range_header[len("bytes="):].partition("-")
                if not first and last:
                    # bytes=-N - ПОСЛЕДНИЕ N байт (RFC 9110), а не 0..N.
                    suffix = int(last)
                    start = max(0, total - suffix) if suffix > 0 else total
                    end = total - 1
                else:
                    start = int(first) if first else 0
                    end = int(last) if last else total - 1
                    end = min(end, total - 1)
                if start > end or start >= total:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                partial = True
            except ValueError:
                start, end, partial = 0, total - 1, False

        length = end - start + 1
        # Файл открываем ДО заголовков: пропавший файл - честный 404,
        # а не 200 с пустым телом.
        try:
            handle = open(path, "rb")
            handle.seek(start)
        except OSError:
            self._error(404, "файл недоступен")
            return
        try:
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(length))
            if partial:
                self.send_header("Content-Range",
                                 f"bytes {start}-{end}/{total}")
            self.end_headers()
            # Отдача файла может идти минутами - общего дедлайна нет, но
            # простой на запись ограничен (FILE_SEND_TIMEOUT), а скорость -
            # окном минимума: клиент, вычитывающий по чуть-чуть, не держит
            # поток и слот часами.
            self.connection.settimeout(FILE_SEND_TIMEOUT)
            limiter = self.server.rate_limiter
            window = _SendWindow(FILE_SEND_WINDOW, FILE_SEND_MIN_BYTES)
            left = length
            try:
                while left > 0:
                    chunk = handle.read(min(CHUNK, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    limiter.consume(len(chunk))
                    window.add(len(chunk))
                    left -= len(chunk)
            except TimeoutError:
                self.server.log("Mesh-сервер: отдача прервана - клиент "
                                "не читает")
            except OSError:
                pass                        # клиент отключился - не беда
        finally:
            handle.close()


class PeerServer:
    """HTTPS-сервер участника: start() - фоном, stop() - дожидается."""

    def __init__(self, database, port: int = 0, log=None,
                 max_bytes: int = 0, rate_bps: int = 0, settings=None):
        self._database = database
        self._port = int(port)
        self._log = log or (lambda message: None)
        self._max_bytes = int(max_bytes or 0)   # 0 = без лимита
        self._rate_bps = int(rate_bps or 0)     # 0 = без ограничения
        # Настройки читаются на каждый /request: включение relay и квоты
        # применяются без перезапуска сервера (как serve_hls_transcode).
        self._settings = settings or (lambda: {})
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        """Фактический порт (0 в конструкторе -> системный, для тестов)."""
        return self._httpd.server_address[1] if self._httpd else self._port

    @property
    def running(self) -> bool:
        return self._httpd is not None and self._thread is not None \
            and self._thread.is_alive()

    def start(self) -> int:
        """Поднять сервер. Возвращает порт (повторный вызов - без вреда)."""
        if self.running:
            return self.port
        handler = type("_BoundHandler", (_Handler,),
                       {"database": self._database,
                        "max_bytes": self._max_bytes,
                        "settings": staticmethod(self._settings)})
        httpd = _Server(("0.0.0.0", self._port), handler,
                        rate_bps=self._rate_bps)
        httpd.daemon_threads = True
        httpd.log = self._log
        # TLS обязателен: материал эфемерный (память), аттестация - в
        # сертификате; отказ здесь = сервер не поднимется (журнал скажет).
        try:
            httpd.ctx = channel_mod.server_context()
        except Exception as exc:  # noqa: BLE001 - нет идентичности/профиля
            httpd.server_close()
            self._log(f"Mesh-сервер не поднялся (нет TLS-материала): {exc}")
            raise
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever,
                                        daemon=True,
                                        name="omnistash-mesh-server")
        self._thread.start()
        return self.port

    def stop(self) -> None:
        httpd, thread = self._httpd, self._thread
        self._httpd, self._thread = None, None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None:
            thread.join(timeout=5)
