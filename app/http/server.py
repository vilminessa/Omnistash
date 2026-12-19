"""HTTP-сервер клиента (docs/SERVER-CLIENT.md §3, шаг S1).

Тот же приём, что mesh-сервер (app/mesh/server.py): ThreadingHTTPServer без
`socket.getfqdn` в server_bind - на Windows обратный DNS для 0.0.0.0 висит на
таймаутах (замер: 17 с на подъём), TLS на приёме (эфемерный материал в памяти,
TLS 1.3 минимум), отказ handshake не валит сервер, отдача - чанками под
`pacing.RateLimiter`.

Материал TLS берёт `app/http/tls.py`, а не `channel.server_context()`: там
ключ Ed25519, а TLS-стек браузера его не принимает (замер: отказ рукопожатия
до предупреждения о доверии). Mesh-канал остаётся Ed25519 со SPKI-аттестацией.

Чем отличается от mesh-сервера: здесь права решает токен со скоупами, а не
аттестация собеседника, и тело запроса - JSON. Байтовые маршруты (/thumb,
/media, /subs, /hls) - в http.media и http.hls: Range, зрители под одним
лимитом, HLS-кеш с перекладкой по probe.

Честность ответов: сервер называет причину сам ({error, code}); клиент, если
тела нет, подписывает по коду ответа. Ни выдуманных пустых списков, ни
молчаливого null (docs/SERVER-CLIENT.md §3).
"""

from __future__ import annotations

import inspect
import json
import hashlib
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import i18n
from .. import ui
from ..mesh import channel as channel_mod
from ..mesh import pacing
from . import bind as bind_rule
from . import hls
from . import media
from . import pair as pair_mod
from . import scopes
from . import tls
from .audit import Audit
from .context import http_call
from .tokens import TokenStore, TokenStoreError

# Тело JSON-запроса: больше - честный 413, а не тихая обрезка.
MAX_BODY_BYTES = 1_000_000
CHUNK = 256 * 1024
HANDSHAKE_TIMEOUT = channel_mod.HANDSHAKE_TIMEOUT
# Потолок одновременных соединений: поток на соединение не растёт без предела
# (медленный чужак держит не accept-цикл, а один поток из пула).
MAX_CONNECTIONS = 64
# Срок одного чтения/записи в обработчике: медленный клиент не держит поток
# вечно ни на заголовках, ни на теле, ни на отдаче байтов.
REQUEST_TIMEOUT = 60.0
# Общий срок чтения тела запроса: медленная отправка кусками не растягивает
# его до бесконечности (срок считается от начала чтения тела).
BODY_TIMEOUT = 30.0

# Байтовые маршруты (§3): путь -> (маршрут, id). `/hls/<id>/<имя>` -
# плейлист и сегменты из кеша (http.hls, S3).
BYTE_ROUTES = ("thumb", "media", "subs", "hls")


def route_scope(route: str) -> str:
    """Право байтового маршрута (§4): обложка - read, медиа и субтитры - watch.

    Один источник правды для GET-маршрутов: `/thumb` не путается с `/media`,
    и тест сверяет эту карту со списком скоупов.
    """
    if route == "thumb":
        return "read"
    if route in ("media", "subs", "hls"):
        return "watch"
    return ""


def byte_route(path: str) -> tuple[str, str]:
    """/media/12 -> ("media", "12"); чужой путь -> ("", путь)."""
    parts = path.strip("/").split("/", 1)
    if len(parts) == 2 and parts[0] in BYTE_ROUTES:
        return parts[0], parts[1]
    return "", path


# Статические файлы клиента (S4): рантайм грузит только свой адрес, поэтому
# карта одна и traversal по ней не проходит - чужой путь = 404 с подписью.
CLIENT_ASSETS = {
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/watch.js": ("watch.js", "application/javascript; charset=utf-8"),
    "/vendor/hls.js": ("vendor/hls.js", "application/javascript; charset=utf-8"),
}


def asset_etag(body: bytes) -> str:
    """ETag файла интерфейса: sha256 от байтов (клиент подтверждает 304)."""
    return f'"{hashlib.sha256(body).hexdigest()[:32]}"'


class ServeError(Exception):
    """Сервер не поднялся: нет TLS-материала, порт занят, токены не читаются."""


def bind_address(value) -> str:
    """Значение `serve_bind` -> адрес привязки БЕЗ согласия человека.

    Любой режим (lan, tailscale, 0.0.0.0, случайный текст) остаётся на этом
    компьютере: наружу слушатель выходит только через `http.bind.resolve` с
    явным согласием `serve_expose_consent` (и allowlist для 0.0.0.0). Это
    страховка: выбор адреса не может «забыть» согласие.
    """
    return bind_rule.resolve(value, False, "")["address"]


def _san_hosts(bind: str) -> list:
    """Имена сертификата для браузера: localhost + адреса, по которым войдут.

    Браузер верифицирует SAN (CN больше не читается), поэтому SAN обязан
    содержать то, по которому человек открывает страницу. IP передаётся
    строкой: SAN строит channel._san_extension (тип IP там же).

    Привязка на 0.0.0.0 («обычный порт») сама по себе не адрес для входа:
    человек откроет страницу по адресу интерфейса (LAN/Tailscale), поэтому в
    SAN идут все IPv4-адреса машины, а не только localhost (иначе браузер
    отказал бы «сертификат не для этого адреса»).
    """
    hosts = ["localhost", "127.0.0.1"]
    if bind == bind_rule.WILDCARD:
        hosts.extend(bind_rule.read_addresses())
    elif bind:
        hosts.append(bind)
    unique: list = []
    for host in hosts:
        if host and host not in unique:
            unique.append(host)
    return unique


class _ServeServer(ThreadingHTTPServer):
    """TCPServer без getfqdn + TLS в рабочем потоке (тот же обход, что mesh)."""

    allow_reuse_address = True
    ctx: ssl.SSLContext | None = None
    log = staticmethod(lambda message: None)
    limiter = None            # один лимит полосы на сервер (не на ответ)

    def __init__(self, *args, max_connections: int = MAX_CONNECTIONS, **kwargs):
        self.max_connections = int(max_connections or 0)
        # Семафор на соединения: accept-цикл не создаёт поток сверх предела.
        self.connection_slots = (
            threading.BoundedSemaphore(self.max_connections)
            if self.max_connections > 0 else None)
        super().__init__(*args, **kwargs)

    def server_bind(self) -> None:
        """Привязка без getfqdn; на Windows порт - эксклюзивно за слушателем.

        SO_REUSEADDR на Windows, в отличие от POSIX, позволяет ВТОРОМУ сокету
        сесть на уже занятый порт: два слушателя делят один порт, и фолбэк
        «занят -> свободный» (ServeServer._open_server) не срабатывает.
        SO_EXCLUSIVEADDRUSE держит порт за одним сокетом, а занятость честно
        приходит как OSError. На POSIX остаётся SO_REUSEADDR.
        """
        if self.allow_reuse_address:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET,
                                      socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                self.socket.setsockopt(socket.SOL_SOCKET,
                                      socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()

    def process_request(self, request, client_address) -> None:
        """Принять соединение и запустить поток (без TLS - он в потоке).

        Семафор берётся здесь, в accept-цикле: сверх предела соединение
        отклоняется сразу, а не копит поток за потоком.
        """
        slots = self.connection_slots
        if slots is not None and not slots.acquire(blocking=False):
            self.log(f"HTTP-сервер: соединений уже {self.max_connections} - "
                     f"отказ {client_address[0]}")
            try:
                request.close()
            except OSError:
                pass
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            if slots is not None:
                slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        """TLS-рукопожатие и весь запрос - в этом потоке, не в accept-цикле.

        Раньше get_request делал wrap_socket прямо в цикле приёма: одно
        медленное/чужое рукопожатие останавливало ВСЕ следующие соединения,
        а после рукопожатия таймаут снимался. Теперь приём не ждёт TLS,
        рукопожатие ограничено HANDSHAKE_TIMEOUT, а запрос - REQUEST_TIMEOUT.
        """
        conn = request
        try:
            request.settimeout(HANDSHAKE_TIMEOUT)
            conn = self.ctx.wrap_socket(request, server_side=True)
            conn.settimeout(REQUEST_TIMEOUT)
            self.finish_request(conn, client_address)
        except Exception:  # noqa: BLE001 - отказ соединения не валит сервер
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(conn)
            if self.connection_slots is not None:
                self.connection_slots.release()

    def handle_error(self, request, client_address) -> None:
        """Отказ handshake - не авария сервера; разрыв соединения молчим."""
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
        self.log(f"HTTP-сервер: соединение от {client_address[0]} "
                 f"отклонено: {type(error).__name__}: {error}")


class _DeadlineReader:
    """rfile под общим сроком запроса: заголовки не растягиваются на recv.

    REQUEST_TIMEOUT ограничивает ОДНО чтение сокета, а строка запроса и
    заголовки читаются множеством readline: клиент, присылающий по байту
    внутри таймаута, держал бы поток (и слот из MAX_CONNECTIONS) сколько
    угодно. Здесь перед каждым приёмом срок сокета = min(REQUEST_TIMEOUT,
    остаток бюджета запроса): заголовки обязаны прийти целиком за
    REQUEST_TIMEOUT от начала запроса. Тело живёт под своим сроком
    (BODY_TIMEOUT в _Handler._read_exact) и читается через read1.
    """

    CHUNK = 8192

    def __init__(self, stream, connection, deadline: float):
        self._stream = stream
        self._connection = connection
        self._deadline = deadline
        self._pending = b""

    def _arm(self) -> None:
        """Срок сокета на следующее чтение: не больше остатка бюджета."""
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout("срок запроса истёк")
        self._connection.settimeout(min(REQUEST_TIMEOUT, remaining))

    def _fill(self) -> bool:
        """Один приём под сроком; False - конец потока."""
        self._arm()
        piece = self._stream.read1(self.CHUNK)
        if not piece:
            return False
        self._pending += piece
        return True

    def readline(self, limit: int = -1) -> bytes:
        """Строка из буфера; новые байты читаются кусками под сроком."""
        bounded = None if limit is None or limit < 0 else int(limit)
        while True:
            newline = self._pending.find(b"\n")
            if newline >= 0 and (bounded is None or newline < bounded):
                cut = newline + 1
                break
            if bounded is not None and len(self._pending) >= bounded:
                cut = bounded
                break
            if not self._fill():
                cut = len(self._pending) if bounded is None \
                    else min(bounded, len(self._pending))
                break
        line, self._pending = self._pending[:cut], self._pending[cut:]
        return line

    def read1(self, size: int = -1) -> bytes:
        """Тело: сначала байты, уже прочитанные под заголовки (порядок цел)."""
        if self._pending:
            if size is None or size < 0:
                size = len(self._pending)
            piece, self._pending = self._pending[:size], self._pending[size:]
            return piece
        return self._stream.read1(size)

    def close(self) -> None:
        self._stream.close()

    def __getattr__(self, name):
        return getattr(self._stream, name)


class _Handler(BaseHTTPRequestHandler):
    server_version = "OmnistashServe/1"
    protocol_version = "HTTP/1.1"     # Range и keep-alive (S2/S3) читаются так

    api = None                # app.gui.Api (тот же фасад, что окну)
    tokens = None             # http.tokens.TokenStore
    audit = None              # http.audit.Audit
    page = b""                # страница с меткой сервера (строится при старте)
    watch_page = None         # страница воспроизведения (S4) или None - не собрана
    assets = None             # статические файлы клиента: путь -> (байты, mime, etag)
    rate_bps = 0              # 0 = без ограничения отдачи
    viewers = None            # http.media.Viewers (зрители и сессии HLS, S2/S3)
    hls_builder = None        # http.hls.HlsBuilder (кеш HLS, S3)
    settings = staticmethod(lambda: {})     # настройки сервера (serve_hls_transcode)
    language = staticmethod(lambda: "ru")   # язык подписей сервера
    # Экспозиция и привязка (S6, §7, §5): режим, список адресов и коды
    # привязки. Право на СОЕДИНЕНИЕ решает адрес (allowlist), право на
    # данные - скоупы на ключе; одно другое не заменяет.
    expose_mode = "loopback"
    allowlists: list = []
    pairing = None            # http.pair.Pairing или None: коды не показываются
    _head_only = False        # HEAD: заголовки без тела (плеер спрашивает Range)
    _responded = False        # заголовки этого ответа уже ушли клиенту

    def log_message(self, *args) -> None:   # noqa: D102 - в stderr не пишем
        pass

    def end_headers(self) -> None:
        """Пометить «ответ уже начат»: после этого второй HTTP-ответ нельзя."""
        super().end_headers()
        self._responded = True

    def finish(self) -> None:
        """Конец соединения: закрыть соединение базы этого потока.

        Поток обработчика умирает вместе с соединением, а sqlite-соединение
        на поток иначе оставалось бы в реестре Database до конца процесса.
        """
        try:
            super().finish()
        finally:
            db = getattr(self.api, "db", None)
            if db is not None and hasattr(db, "close_thread"):
                db.close_thread()

    def handle_one_request(self) -> None:
        """Запрос под общим сроком: строка и заголовки не растягиваются recv.

        Каждое чтение заголовков получает min(REQUEST_TIMEOUT, остаток
        бюджета), а не новый полный таймаут: медленный клиент не держит
        поток и слот соединения. Тело и ответ живут под обычным сроком
        (parse_request возвращает сокету REQUEST_TIMEOUT после заголовков).
        """
        deadline = time.monotonic() + REQUEST_TIMEOUT
        raw = self.rfile
        self.rfile = _DeadlineReader(raw, self.connection, deadline)
        try:
            super().handle_one_request()
        finally:
            self.rfile = raw

    def parse_request(self) -> bool:
        """После заголовков - обычный срок сокета для тела и отдачи ответа."""
        ok = super().parse_request()
        try:
            self.connection.settimeout(REQUEST_TIMEOUT)
        except OSError:
            pass
        return ok

    # -- запись ответа -------------------------------------------------------

    def _limiter(self):
        """Лимит полосы: один на сервер (не свой на каждый ответ)."""
        shared = getattr(self.server, "limiter", None)
        return shared if shared is not None else pacing.RateLimiter(self.rate_bps)

    def _write(self, code: int, body: bytes, content_type: str,
               extra: dict | None = None) -> None:
        self.send_response(code)
        if code not in (204, 304):
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self._head_only or code in (204, 304):
            # HEAD - только заголовки; 304/204 не несут тела по протоколу.
            return
        limiter = self._limiter()
        left = body
        while left:
            piece, left = left[:CHUNK], left[CHUNK:]
            try:
                self.wfile.write(piece)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
                return
            limiter.consume(len(piece))

    def _json(self, code: int, payload, extra: dict | None = None) -> None:
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            # Не сериализуемый результат - причина видна, а не пустое тело.
            body = json.dumps({"error": f"результат не сериализуется: {exc}",
                               "code": "server"}, ensure_ascii=False).encode("utf-8")
            code = 500
        self._write(code, body, "application/json; charset=utf-8", extra)

    def _error(self, code: int, message: str, key: str = "") -> None:
        payload = {"error": message}
        if key:
            payload["code"] = key
        self._json(code, payload)

    # -- помощники для http.media --------------------------------------------

    def addr(self) -> str:
        return str(self.client_address[0]) if self.client_address else "-"

    @property
    def token_label(self) -> str:
        return getattr(self, "_token_label", "")

    def text(self, key: str) -> str:
        return i18n.t(key, self.language()) or key

    def _record(self, name: str, code: int, scope: str = "", note: str = "") -> None:
        self.audit.record(name, code, self.addr(), key_label=self.token_label,
                          scope=scope, note=note)

    def respond_problem(self, code: int, message: str, key: str = "",
                        target: str = "", note: str = "", route: str = "") -> None:
        """Честный отказ байтового маршрута: причина в теле, журнал раньше ответа.

        Ни пустой картинки, ни пустого трека, ни «отдали целиком» вместо
        битого Range: 404/415/416/429/501 называют то, что не найдено или
        почему отказали (docs/SERVER-CLIENT.md §3).
        """
        self._record(f"{route or key} {target}".strip(), code,
                     scope=route_scope(route), note=note or key)
        self._error(code, message, key)

    def write(self, code: int, body: bytes, content_type: str,
              extra: dict | None = None, route: str = "", scope: str = "",
              target: str = "") -> None:
        """Ответ с телом (или только заголовки для HEAD)."""
        self._record(f"{route or 'page'} {target}".strip(), code, scope=scope,
                     note=f"{len(body)} байт")
        if self._head_only:
            self._headers(code, content_type, len(body), extra)
            return
        self._write(code, body, content_type, extra)

    def send_file(self, path: str, start: int, length: int, content_type: str,
                  extra: dict | None = None, route: str = "", scope: str = "",
                  target: str = "", status: int = 200) -> None:
        """Отдать файл (или часть) чанками под лимит скорости.

        Раздача прервана клиентом - не авария сервера; файл, пропавший в
        середине раздачи, называется причиной, а не «додаётся молча».
        """
        self._record(f"{route} {target}".strip(), status, scope=scope,
                     note=f"{length} байт")
        self._headers(status, content_type, length, extra)
        if self._head_only or length <= 0:
            return
        limiter = self._limiter()
        try:
            with open(path, "rb") as handle:
                handle.seek(start)
                left = length
                while left > 0:
                    piece = handle.read(min(CHUNK, left))
                    if not piece:
                        break
                    self.wfile.write(piece)
                    limiter.consume(len(piece))
                    left -= len(piece)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
            return
        except OSError as exc:
            # Заголовки уже ушли: второй HTTP-ответ писать нельзя - клиент
            # прочитал бы его как начало тела. Соединение закрывается, а
            # причина остаётся в журнале сервера.
            self.close_connection = True
            self.server.log(f"Раздача {route} {target}: файл не читается: {exc}")

    def _headers(self, code: int, content_type: str, length: int,
                 extra: dict | None = None) -> None:
        self.send_response(code)
        if code not in (204, 304):
            # У 304 нет тела: Content-Type/Length здесь врали бы клиенту.
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()

    def _authorize(self, name: str, scope: str) -> bool:
        """Ключ и право для байтового маршрута. False - отказ уже отвечен."""
        token = self.tokens.verify(self._bearer()) if self.tokens else None
        if token is None:
            self._answer(401, {"error": self.text("http.pairing"),
                               "code": "pairing"}, name=name)
            return False
        self._token_label = token.label
        if scope not in token.scopes:
            self._answer(403, {"error": self.text("http.scope_denied") + " " + scope,
                               "code": "scope", "scope": scope},
                         name=name, scope=scope, label=token.label)
            return False
        return True

    def _client_allowed(self) -> bool:
        """Адрес клиента принимается? False - отказ уже отвечен (§7, S6).

        Списка адресов нет (LAN и Tailscale по своему адресу) - принимает
        любой, кто достает порт: право на данные решают скоупы на ключе, а не
        адрес. Allowlist задан (режим 0.0.0.0) - принимаются только сети из
        списка; loopback всегда свой, потому что слушатель на этом компьютере
        не «чужой». Отказ называется до раздачи любой страницы: «кто-то
        подключился» не равно «доступ есть».
        """
        if not self.allowlists:
            return True
        if bind_rule.allowed(self.addr(), self.allowlists):
            return True
        self._answer(403, {"error": self.text("http.allowlist"),
                           "code": "allowlist", "addr": self.addr()},
                     name="connect", note=f"режим {self.expose_mode}")
        return False

    # -- страница воспроизведения и файлы клиента (S4) ------------------------

    def _serve_watch(self, target: str) -> None:
        """GET/HEAD /watch/<video_id>: страница плеера клиента.

        id страницы не «данные»: плеер по ней ничего не отдаёт наружу, и
        доступ к байтам решает токен со скоупами внутри страницы.
        """
        if not target.isdigit():
            self._answer(404, {"error": self.text("http.missing"),
                               "code": "missing", "target": target},
                         name=f"watch {target}")
            return
        if self.watch_page is None:
            # ui_src/watch.html не в этом источнике (например, exe собран без
            # данных) - отказ называет причину, а не пустая страница.
            self._answer(404, {"error": self.text("http.watch_missing"),
                               "code": "missing"}, name=f"watch {target}")
            return
        self._record(f"watch {target}", 200, note=f"{len(self.watch_page)} байт")
        if self._head_only:
            self._headers(200, "text/html; charset=utf-8", len(self.watch_page),
                          {"Cache-Control": "no-store"})
            return
        self._write(200, self.watch_page, "text/html; charset=utf-8",
                    {"Cache-Control": "no-store"})

    def _serve_whoami(self) -> None:
        """GET /whoami: какие скоупы выданы предъявленному ключу (§4, S5).

        Клиент подписывает недоступные цели до запроса, а не тыкает 403 на
        каждую кнопку: список прав своего ключа - не секрет, он принадлежит
        тому, кто его предъявил. Значений токенов в ответе нет: метка ключа и
        имена скоупов. Без ключа ответ называет причину привязки, а не пустой
        список прав (пустой список означал бы «доступ есть, но никакой»).
        """
        token = self.tokens.verify(self._bearer()) if self.tokens else None
        if token is None:
            self._answer(401, {"error": self.text("http.pairing"),
                               "code": "pairing"}, name="whoami")
            return
        self._token_label = token.label
        self._answer(200, {"ok": True, "paired": True, "label": token.label,
                           "scopes": list(token.scopes)},
                     name="whoami", label=token.label,
                     note="права: " + "+".join(token.scopes))

    def _serve_pair(self) -> None:
        """POST /pair: клиент вводит короткий код - сервер выдаёт ключ (§5, S6).

        Без Bearer: привязка - это и есть получение ключа. Причина отказа
        называется всегда («код не принят», «сервер не показывал код»,
        «перебор затормозен»), а не молчание и не выдуманный успех. Значений
        кода и токена в журнале нет: метка выданного ключа и причина отказа.
        """
        if self.pairing is None:
            # Реестра кодов нет (слушатель поднят без привязки): отказ назван,
            # а не «тихий успех» или пустое тело. Тело не читаем - соединение
            # закрывается, чтобы остаток не стал следующим keep-alive запросом.
            self.close_connection = True
            self._answer(409, {"error": self.text("http.pair_no_code"),
                               "code": "pairing"}, name="pair")
            return
        wait = self.pairing.blocked(self.addr())
        if wait > 0:
            # Тело не читаем: адрес уже заторможен, и мегабайты от него -
            # работа без права. Соединение закрывается (тело осталось в сокете).
            self.close_connection = True
            self._answer(429, {"error": self.text("http.pair_throttle") +
                                        f" ({int(wait)} с)",
                               "code": "throttle", "retry_in": int(wait)},
                         name="pair", scope="pairing",
                         note=f"перебор: {int(wait)} с")
            return
        args, kwargs, problem = self._body()
        if problem is not None:
            self._answer(413 if problem.get("code") == "too_large" else 400,
                         problem, name="pair")
            return
        code = kwargs.get("code")
        if code is None and args:
            first = args[0]
            code = first.get("code") if isinstance(first, dict) else first
        result = self.pairing.consume(code, self.addr())
        reason = result.get("code") or ""
        if reason == "throttle":
            self._answer(429, result, name="pair", scope="pairing",
                         note=f"перебор: {result.get('retry_in')} с")
            return
        if not result.get("ok"):
            # Хранилище токенов не ответило - 500 с причиной; код не принят -
            # 401: привязка не завершена, клиент читает подпись.
            self._answer(500 if reason == "tokens" else 401, result,
                         name="pair", scope="pairing",
                         note=reason or "отказ")
            return
        self._answer(200, result, name="pair", scope="pairing",
                     label=result.get("label") or "",
                     note="ключ выдан: " + "+".join(result.get("scopes") or []))

    def _serve_asset(self, path: str, asset: tuple) -> None:
        """Файл интерфейса клиента: ETag и 304, без чужих путей (карта одна)."""
        ctype, body, etag = asset
        extra = {"ETag": etag, "Cache-Control": "public, max-age=3600"}
        if self.headers.get("If-None-Match") == etag:
            self._record(path, 304)
            if self._head_only:
                self._headers(304, ctype, 0, extra)
                return
            self.send_response(304)
            for name, value in extra.items():
                self.send_header(name, value)
            self.end_headers()
            return
        self._record(path, 200, note=f"{len(body)} байт")
        if self._head_only:
            self._headers(200, ctype, len(body), extra)
            return
        self._write(200, body, ctype, extra)

    # -- маршруты ------------------------------------------------------------

    def _answer(self, code: int, payload, name: str = "", scope: str = "",
                label: str = "", note: str = "") -> None:
        """Записать обращение в журнал и ответить.

        Журнал раньше ответа: иначе клиент, прочитавший ответ, мог увидеть
        пустой журнал (гонка между потоками), и «кто что спросил» пропал бы
        при обрыве соединения в середине раздачи.
        """
        self.audit.record(name or (self.path or "-"), code, self.addr(),
                          key_label=label, scope=scope, note=note)
        self._json(code, payload)

    def do_GET(self) -> None:  # noqa: N802 - имя из http.server
        self._head_only = False
        self._route()

    def do_HEAD(self) -> None:  # noqa: N802 - плеер спрашивает длину и Range
        self._head_only = True
        self._route()

    def _route(self) -> None:
        self._responded = False
        # Метка ключа не переживает запрос: одно keep-alive соединение может
        # и предъявить ключ, и нет - аудит обязан говорить про ЭТОТ запрос.
        self._token_label = ""
        self._token_scopes = ()
        path = (self.path or "").partition("?")[0]
        try:
            if not self._client_allowed():
                # Адрес не в allowlist: ни страницы, ни байтов, ни вызова
                # (§7) - соединение с чужого адреса не означает доступ.
                return
            if path in ("/", "/index.html"):
                self._record("page", 200)
                self._write(200, self.page, "text/html; charset=utf-8",
                            {"Cache-Control": "no-store"})
                return
            if path.startswith("/api/"):
                # Тот же контракт, что окну: вызов метода - POST.
                self._answer(405, {"error": self.text("http.post_only"),
                                   "code": "http"}, name=path[len("/api/"):])
                return
            if path == "/whoami":
                # Права этого ключа (§4): клиент знает, что ему выдано, и
                # подписывает недоступные цели, а не получает 403 вслепую.
                self._serve_whoami()
                return
            if path == "/pair":
                # Привязка - выдача права, поэтому только POST (GET сюда
                # не читает код: значение кода отдаёт окно сервера, §5).
                self._answer(405, {"error": self.text("http.pair_post_only"),
                                   "code": "http"}, name="pair")
                return
            if path.startswith("/watch/"):
                # Страница воспроизведения клиента (S4): сама она не данные,
                # данные плеер спрашивает по скоупам ключа.
                self._serve_watch(path[len("/watch/"):])
                return
            asset = (self.assets or {}).get(path)
            if asset:
                self._serve_asset(path, asset)
                return
            route, target = byte_route(path)
            if route:
                # Право проверяется до раздачи байтов: карта прав одна
                # (route_scope), отказ уже назван в _authorize.
                if not self._authorize(f"{route} {target}", route_scope(route)):
                    return
                if route == "thumb":
                    media.send_thumb(self, target)
                elif route == "media":
                    media.send_media(self, target)
                elif route == "subs":
                    media.send_subs(self, target)
                else:
                    # /hls/<video_id>/<имя>: плейлист и сегменты из кеша (S3).
                    # Право `watch` уже проверено выше; имя файла читается
                    # только из кеша этого видео (http.hls.serve).
                    video_id, _, rest = target.partition("/")
                    hls.serve(self, video_id, rest)
                return
            self._answer(404, {"error": self.text("http.missing"),
                               "code": "missing"}, name=path)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as exc:  # noqa: BLE001 - сервер не должен умереть
            if self._responded:
                # Заголовки (и, может, часть тела) уже у клиента: второй
                # HTTP-ответ он прочитал бы как данные. Только закрыть.
                self.close_connection = True
                return
            try:
                self._error(500, f"{type(exc).__name__}: {exc}", "server")
            except Exception:  # noqa: BLE001
                pass

    def do_POST(self) -> None:  # noqa: N802 - имя из http.server
        self._responded = False
        self._head_only = False   # HEAD на том же keep-alive не глушит POST
        self._token_label = ""
        self._token_scopes = ()
        path = (self.path or "").partition("?")[0]
        name = path[len("/api/"):] if path.startswith("/api/") else ""
        addr = self.addr()
        try:
            if not self._client_allowed():
                # Отказ по адресу тоже не читает тело: соединение закрывается.
                self.close_connection = True
                return
            if path == "/pair":
                # Привязка по короткому коду (§5): без ключа, поэтому до
                # проверки Bearer - иначе «код не принят» читался бы как
                # «ключа нет», и человек не понял бы, что код уже истёк.
                self._serve_pair()
                return
            if not name:
                # Ранний отказ (405/404) не читает тело: закрываем соединение,
                # чтобы остаток тела не разобрался как следующий keep-alive
                # запрос (то же - во всех отказах ниже до чтения тела).
                self.close_connection = True
                if path == "/whoami":
                    # Права ключа читаются GET; POST сюда - не вызов метода.
                    self._answer(405, {"error": self.text("http.get_only"),
                                       "code": "http"}, name="whoami")
                    return
                self._answer(404, {"error": self.text("http.missing"),
                                   "code": "missing"}, name="-")
                return

            token = self.tokens.verify(self._bearer()) if self.tokens else None
            if token is None:
                # Ключа нет или он не из нашего реестра: привязка не завершена.
                self.close_connection = True
                self._answer(401, {"error": self.text("http.pairing"),
                                   "code": "pairing"}, name=name)
                return
            label = token.label
            self._token_label = label
            self._token_scopes = tuple(token.scopes)

            if scopes.is_native(name):
                # Цели нативного окна удалены из бэка с переложением запуска
                # (09.11.2026): список NATIVE держит честный 403 для
                # устаревших клиентов - «не найдено» был бы молчанием о том,
                # почему цель не выполняется (тост читает res.error как есть).
                self.close_connection = True
                self._answer(403, {"error": self.text("http.desktop"),
                                   "code": "desktop", "target": name},
                             name=name, scope="desktop", label=label)
                return

            scope = scopes.scope_for(name)
            if scope is None:
                # Цели нет по HTTP (локальная или внутренняя) - честный 404.
                self.close_connection = True
                code = "local" if scopes.is_local(name) else "missing"
                self._answer(404, {"error": self.text("http.missing"),
                                   "code": code, "target": name},
                             name=name, scope=code, label=label)
                return

            if scope not in token.scopes:
                self.close_connection = True
                self._answer(403, {"error": self.text("http.scope_denied") + " " + scope,
                                   "code": "scope", "scope": scope},
                             name=name, scope=scope, label=label)
                return

            code, payload, note = self._dispatch(name)
            self._answer(code, payload, name=name, scope=scope,
                         label=label, note=note)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as exc:  # noqa: BLE001 - сервер не должен умереть
            # Причину называем и пишем сразу: 500 без строки в журнале - это
            # «сервер упал, но никто не видел почему».
            if self._responded:
                self.close_connection = True
                return
            try:
                self.audit.record(name, 500, addr)
                self._error(500, f"{type(exc).__name__}: {exc}", "server")
            except Exception:  # noqa: BLE001
                pass

    def _bearer(self) -> str:
        header = self.headers.get("Authorization") or ""
        return header[len("Bearer "):].strip() if header.startswith("Bearer ") else ""

    def _read_exact(self, length: int, discard: bool = False) -> bytes | None:
        """Прочитать length байт под общий срок; None - обрыв или таймаут.

        Срок общий на всё тело (BODY_TIMEOUT), а не на каждый recv: клиент,
        присылающий байт раз в минуту, не держал бы поток часами. При обрыве
        соединение помечается закрытым - недочитанное тело нельзя оставлять
        для следующего запроса на этом keep-alive.
        """
        deadline = time.monotonic() + BODY_TIMEOUT
        pieces: list[bytes] = []
        left = int(length)
        try:
            while left > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.close_connection = True
                    return None
                self.connection.settimeout(min(REQUEST_TIMEOUT, remaining))
                try:
                    # read1: не больше одного приёма за вызов - срок проверяется
                    # между кусками, а не после «прочитать всё тело».
                    piece = self.rfile.read1(min(CHUNK, left))
                except OSError:
                    self.close_connection = True
                    return None
                if not piece:
                    break
                left -= len(piece)
                if not discard:
                    pieces.append(piece)
        finally:
            try:
                self.connection.settimeout(REQUEST_TIMEOUT)
            except OSError:
                pass
        return b"".join(pieces)

    def _body(self):
        """Аргументы вызова: список позиционных или объект kwargs ({} - пусто).

        Нюанс транспорта: метод без параметров не должен получить
        позиционный None, поэтому пустое тело - ноль аргументов.
        """
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length < 0:
            # Отрицательный Content-Length раньше читался как «до EOF»:
            # клиент держал поток, не закрывая соединение.
            self.close_connection = True
            return None, None, {"error": self.text("http.bad_body") +
                                ": Content-Length < 0", "code": "bad_json"}
        if length > MAX_BODY_BYTES:
            # Читаем и выбрасываем тело, иначе соединение «съедит» следующий запрос.
            self._read_exact(length, discard=True)
            return None, None, {"error": self.text("http.body_too_large") +
                                f" ({MAX_BODY_BYTES} байт)", "code": "too_large"}
        raw = self._read_exact(length) if length else b""
        if raw is None:
            return None, None, {"error": self.text("http.bad_body") +
                                ": тело не прочитано (таймаут или обрыв)",
                                "code": "bad_json"}
        if not raw.strip():
            return [], {}, None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, None, {"error": self.text("http.bad_body") + f": {exc}",
                                "code": "bad_json"}
        if isinstance(payload, list):
            return payload, {}, None          # позиционные аргументы (контракт фасада)
        if isinstance(payload, dict):
            return [], payload, None          # именованные аргументы
        return None, None, {"error": self.text("http.bad_body") +
                            f": {type(payload).__name__}", "code": "bad_json"}

    def _dispatch(self, name: str) -> tuple[int, object, str]:
        """Вызвать метод фасада и вернуть (код, тело, заметку для аудита)."""
        method = getattr(self.api, name, None)
        if method is None or not callable(method) or scopes.is_internal(name):
            return 404, {"error": self.text("http.missing"),
                         "code": "missing", "target": name}, ""

        args, kwargs, problem = self._body()
        if problem is not None:
            return (413 if problem.get("code") == "too_large" else 400), problem, ""

        # Аргументы сверяются с сигнатурой ДО вызова: «битый запрос» - это
        # только несовпадение с сигнатурой. TypeError из тела самого метода -
        # ошибка сервера (500), а не 400 (раньше оба ловились одним except).
        try:
            signature = inspect.signature(method)
        except (TypeError, ValueError):
            signature = None
        if signature is not None:
            try:
                signature.bind(*args, **kwargs)
            except TypeError as exc:
                return 400, {"error": f"битый запрос для {name}: {exc}",
                             "code": "bad_json"}, ""

        try:
            # Поток помечается как HTTP-вызов с адресом клиента и скоупами
            # ключа: цели, которые решает только человек у сервера (согласие
            # «что уходит наружу», значение кода привязки), различают
            # loopback+server_config и чужий адрес (app/http/context.py);
            # удалённый вызов отказывает подписью, а не выполняет действие.
            with http_call(peer=self.addr(),
                           scopes=getattr(self, "_token_scopes", ())):
                result = method(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - причину называем, не глотаем
            return 500, {"error": f"{type(exc).__name__}: {exc}",
                         "code": "server"}, ""

        # Тело = ровно результат метода фасада: без обёрток и без
        # выдуманных {"ok": true}. Массив остаётся массивом, None - null.
        if result is None:
            return 200, None, "пусто"
        if isinstance(result, dict):
            # Отказ процесса (скан/перенос уже идут) Api отвечает своей
            # подписью {error} при 200 - клиент читает её как тост; 409
            # оставлен байтовым маршрутам (зрители и кеш, S2/S3).
            return 200, result, ("отказ" if result.get("error") else "")
        if isinstance(result, (list, tuple)):
            return 200, list(result), ""
        return 200, result, ""


class _SharedRateLimiter:
    """Один лимит полосы на весь сервер, а не свой на каждый ответ.

    `pacing.RateLimiter` не потокобезопасен, а несколько раздач идут
    параллельно: без общего замка каждая получала бы полный лимит и сумма
    была бы в N раз выше настройки. Замок держится и во время паузы -
    раздачи стоят в одной честной очереди, суммарная скорость = лимиту.
    """

    def __init__(self, rate_bps: int):
        self._inner = pacing.RateLimiter(rate_bps)
        self._lock = threading.Lock()

    @property
    def rate(self) -> float:
        return self._inner.rate

    def consume(self, nbytes: int) -> None:
        with self._lock:
            self._inner.consume(nbytes)


class ServeServer:
    """HTTPS-сервер клиента: start() - фоном рядом с окном, stop() - дожидается."""

    def __init__(self, api, *, bind: str = "127.0.0.1", port: int = 1001,
                 rate_bps: int = 0, watchers_max: int = 0, log=None,
                 tokens: TokenStore | None = None, audit: Audit | None = None,
                 settings=None, language=None, page_marker: dict | None = None,
                 mode: str = "loopback", allow_text: str = "", note: str = "",
                 pairing: pair_mod.Pairing | None = None):
        self._api = api
        self._bind = str(bind or "127.0.0.1")
        # Экспозиция (S6, §7): режим выбран человеком с согласием; адрес
        # решает `app/http.bind.resolve`, здесь только проводка в обработчик.
        self._mode = bind_rule.normalize_mode(mode)
        self._allow_text = str(allow_text or "")
        self._note = str(note or "")
        # Коды привязки живут вместе с сервером: обработчик выдаёт ключ из
        # того же реестра кодов, который показывает человек у сервера (http.pair).
        self._pairing = pairing
        # 0 = системный порт (тесты и «порт не задан»); `port or 1001`
        # превращал 0 в 1001 - тест попадал бы на чужой слушатель этого порта.
        self._port = 1001 if port is None else int(port)
        self._rate_bps = int(rate_bps or 0)
        self._watchers_max = int(watchers_max or 0)
        # Один лимит зрителей на всё: раздачи /media держат место до конца,
        # сессии /hls живут TTL (http.media.Viewers).
        self._viewers = media.Viewers(self._watchers_max)
        # Строитель HLS: замок на видео, второй зритель ждёт кеш, а не
        # перекладывает файл параллельно с первым.
        self._log = log or (lambda message: None)
        self._hls_builder = hls.HlsBuilder(log=self._log)
        # Настройки читаются при каждом запросе HLS: `serve_hls_transcode`
        # человек может включить, не перезапуская слушатель.
        self._settings = settings or (lambda: {})
        # Реестр токенов и журнал читаются лениво - при первом старте: битый
        # файл токенов не должен ронять окно (Api строится до слушателя), а
        # отказ стартовать с неизвестными правами - виден в журнале.
        self._tokens = tokens
        self._audit = audit
        self._language = language or (lambda: i18n.DEFAULT_LANGUAGE)
        self._marker = page_marker if page_marker is not None else {"base": ""}
        self._httpd: _ServeServer | None = None
        self._thread: threading.Thread | None = None
        # Смена/снятие/подъём слушателя из разных потоков (окно, HTTP-вызов
        # server_config, закрытие) - один замок на весь цикл stop->build->start.
        self._lock = threading.RLock()
        # Эфемерный PEM текущего подъёма: Flutter-клиент (W0 форма) пинит
        # DER-хеш всего сертификата - dev-запуск отдаёт его один раз за
        # прогон (app/http/devlaunch.py); материал меняется при каждом старте.
        self._cert_pem: bytes | None = None

    @property
    def port(self) -> int:
        """Фактический порт (0 в конструкторе -> системный, для тестов)."""
        return self._httpd.server_address[1] if self._httpd else self._port

    @property
    def running(self) -> bool:
        return self._httpd is not None and self._thread is not None \
            and self._thread.is_alive()

    @property
    def mode(self) -> str:
        """Режим экспозиции, ради которого слушатель поднят (§7)."""
        return self._mode

    @property
    def pairing(self) -> pair_mod.Pairing | None:
        """Реестр кодов привязки (окно показывает код, клиент вводит его)."""
        return self._pairing

    @property
    def tokens_store(self) -> TokenStore | None:
        """Реестр ключей доступа (dpapi-файл профиля). Dev-запуск окна
        (app/http/devlaunch.py) выдаёт ключ этим же объектом, что
        обслуживает клиентов наружу: право живёт в одном реестре, а не в
        втором списке, который слушатель бы не видел."""
        return self._tokens

    def base_url(self) -> str:
        """Адрес, с которого человек открывает страницу (https всегда)."""
        host = self._bind if self._bind not in ("0.0.0.0", "") else "127.0.0.1"
        return f"https://{host}:{self.port}"

    @property
    def cert_der_sha256(self) -> str:
        """DER-хеш эфемерного сертификата текущего подъёма - пин для
        Flutter-окна (форма api_client.dart). Пусто - слушатель не поднят."""
        if not self._cert_pem:
            return ""
        try:
            return tls.der_fingerprint(self._cert_pem)
        except Exception:  # noqa: BLE001 - сертификат не разобран
            return ""

    def _open_server(self, handler) -> _ServeServer:
        """Привязать слушатель: занятый порт - свободный на ТОМ ЖЕ адресе.

        Настроенный порт - предпочтение, а не единственный вариант: чужая
        служба на 1001 раньше валила весь слушатель (WinError 10013/10048),
        и debug.bat 1 завершался кодом 1 без окна. Пробуем 0 на том же
        адресе и называем оба порта в журнале.

        Недоступный АДРЕС (не порт) так не маскируется: повтор на том же
        адресе тоже откажет, и наружу уходит прежний честный отказ с
        причиной - без тихой подмены адреса или порта.
        """
        try:
            return _ServeServer((self._bind, self._port), handler)
        except OSError as exc:
            if self._port == 0:
                raise
            try:
                httpd = _ServeServer((self._bind, 0), handler)
            except OSError:
                raise exc from None
            chosen = httpd.server_address[1]
            reason = " ".join(str(exc).split()) or type(exc).__name__
            self._log(f"настроенный порт {self._port} недоступен ({reason}), "
                      f"выбран свободный {chosen}")
            return httpd

    def start(self) -> int:
        """Поднять слушатель. Возвращает порт (повторный вызов - без вреда)."""
        with self._lock:
            return self._start_locked()

    def _start_locked(self) -> int:
        if self.running:
            return self.port
        try:
            page = ui.build_page(marker=self._marker).encode("utf-8")
        except Exception as exc:  # noqa: BLE001 - нет ui_src - сервер не поднимется
            raise ServeError(str(exc)) from exc

        # Страница воспроизведения и файлы клиента (S4): читаются один раз при
        # старте. Если watch.html не в этом источнике (exe собран без
        # ui_src/watch.html), маршрут называет причину при запросе - пустой
        # страницы или молчания нет.
        watch_page = None
        if ui.watch_page_available():
            try:
                watch_page = ui.build_watch_page(marker=self._marker).encode("utf-8")
            except Exception as exc:  # noqa: BLE001 - страница не собрана
                self._log(f"Страница воспроизведения не собрана: {exc}")
        assets: dict[str, tuple] = {}
        for route, (name, ctype) in CLIENT_ASSETS.items():
            try:
                body = ui.asset(name)
            except Exception as exc:  # noqa: BLE001 - файл не в источнике
                self._log(f"Файл клиента не найден ({name}): {exc}")
                continue
            assets[route] = (ctype, body, asset_etag(body))

        # Права читаются до подъёма: поднимать слушатель с неизвестными
        # скоупами - это «доступ есть, но какой - непонятно».
        try:
            self._tokens = self._tokens or TokenStore()
            self._audit = self._audit or Audit()
        except TokenStoreError as exc:
            raise ServeError(str(exc)) from exc

        # Allowlist читается до подъёма: битый элемент списка - отказ поднимать
        # «обычный порт», а не «половина списка понята» и открытый доступ.
        try:
            nets = bind_rule.parse_allowlist(self._allow_text)
        except ValueError as exc:
            raise ServeError(str(exc)) from exc
        if self._mode == "wildcard" and not nets \
                and self._bind == bind_rule.WILDCARD:
            # «Обычный порт» без списка адресов открылся бы всему, кто
            # достает порт: это не отказ «молча оставили loopback», а
            # названная причина, по которой слушатель не поднят. На loopback
            # (согласия нет - resolve вернул 127.0.0.1) список не нужен:
            # наружу ничего не уходит.
            raise ServeError(i18n.t("http.allowlist_required", "ru"))

        handler = type("_BoundHandler", (_Handler,), {
            "api": self._api,
            "tokens": self._tokens,
            "audit": self._audit,
            "page": page,
            "watch_page": watch_page,
            "assets": assets,
            "rate_bps": self._rate_bps,
            # Зрители и строитель кеша живут вместе с сервером: обработчики
            # новых соединений не получают своих (иначе лимит зрителей
            # считался бы «на соединение», а кеш перекладывался параллельно).
            "viewers": self._viewers,
            "hls_builder": self._hls_builder,
            "settings": staticmethod(self._settings),
            "language": staticmethod(self._language),
            # Экспозиция и привязка (S6): режим, адресная проверка и коды
            # едины для всех соединений - новый поток не получает «свой» список.
            "expose_mode": self._mode,
            "allowlists": nets,
            "pairing": self._pairing,
        })
        httpd = self._open_server(handler)
        httpd.daemon_threads = True
        httpd.log = self._log
        # Один лимит полосы на сервер: параллельные раздачи делят настройку,
        # а не получают каждая полную.
        httpd.limiter = _SharedRateLimiter(self._rate_bps)
        # TLS обязателен. Материал эфемерный (память), SAN - адрес привязки,
        # ключ ECDSA: TLS-стек браузера отказывает Ed25519 ещё до решения
        # человека о доверии (app/http/tls.py). Отпечаток SPKI пишем в журнал,
        # чтобы человек видел, какой ключ у слушателя СЕЙЧАС: материал
        # меняется при каждом подъёме, поэтому якорь доверия для клиента -
        # одноразовый код привязки (§5), а не пин сертификата в localStorage.
        try:
            cert_pem, key_pem = tls.material(_san_hosts(self._bind))
            httpd.ctx = tls.context_from(cert_pem, key_pem)
            self._cert_pem = cert_pem
        except Exception as exc:  # noqa: BLE001 - нет профиля и материала TLS
            httpd.server_close()
            raise ServeError(f"TLS-контекст не построен: {exc}") from exc
        self._log(f"Доступ по HTTPS: отпечаток ключа страницы "
                  f"{tls.fingerprint(cert_pem)[:16]}… (эфемерный: меняется при "
                  f"каждом подъёме, якорь доверия - одноразовый код привязки)")
        if self._mode != "loopback":
            self._log(f"Экспозиция: режим {self._mode} на {self._bind}"
                      + (f"; {self._note}" if self._note else "")
                      + (f"; allowlist: {len(nets)} сетей" if nets else ""))
        else:
            self._log("Экспозиция: loopback - наружу ничего не уходит")
        if self._pairing is not None:
            self._log("Привязка: код показывает человек у сервера (одноразовый, "
                      "права по пресету); клиент вводит его на странице")
        else:
            self._log("Привязка не настроена: окно не показывало код - "
                      "POST /pair ответит причиной")

        try:
            self._audit.rotate()
        except Exception as exc:  # noqa: BLE001 - сокет не должен остаться
            httpd.server_close()
            raise ServeError(f"журнал аудита не открыт: {exc}") from exc
        self._httpd = httpd
        # Что человек может открыть: главная страница и плеер по id строки
        # (порт уже известен: base_url читает фактический адрес слушателя).
        if watch_page is not None:
            self._log(f"Страница воспроизведения: {self.base_url()}/watch/<video_id> "
                      f"(HLS и байты - по праву watch на ключе)")
        else:
            self._log("Страница воспроизведения не собрана: ui_src/watch.html "
                      "не найден - /watch/<video_id> ответит причиной")
        self._thread = threading.Thread(
            # poll_interval 0.1с вместо штатных 0.5: stop() ждёт, пока
            # serve_forever заметит флаг, и это ожидание - ровно окно
            # плавающего зависания; чаще просыпаться дешевле, чем ждать.
            target=httpd.serve_forever, kwargs={"poll_interval": 0.1},
            daemon=True, name="omnistash-serve")
        try:
            self._thread.start()
        except BaseException:
            # Поток не пошёл: сокет уже привязан - закрываем его здесь, иначе
            # он остался бы жить без владельца, а stop() ждал бы shutdown()
            # у serve_forever, который никогда не запускался.
            self._thread = None
            self._httpd = None
            try:
                httpd.server_close()
            except Exception:  # noqa: BLE001 - уже закрываем после отказа
                pass
            raise
        return self.port

    def stop(self, timeout: float = 10.0) -> None:
        """Снять слушатель; соединение в середине ответа не валит выход.

        timeout ограничивает ожидание потока serve_forever: закрытие не
        должно жить дольше отведённого ему времени (Api._close зовёт с
        остатком общего срока)."""
        with self._lock:
            self._stop_locked(timeout)

    def _stop_locked(self, timeout: float = 10.0) -> None:
        httpd, self._httpd = self._httpd, None
        thread, self._thread = self._thread, None
        if httpd is not None:
            # shutdown() ждёт события, которое ставит serve_forever. Если
            # поток так и не стартовал, ждать нечего - только закрываем сокет.
            if thread is not None and thread.is_alive():
                try:
                    httpd.shutdown()
                except Exception as exc:  # noqa: BLE001 - выход важнее
                    self._log(f"Слушатель: остановка не удалась: {exc}")
            try:
                httpd.server_close()
            except Exception as exc:  # noqa: BLE001 - выход важнее
                self._log(f"Слушатель: сокет не закрыт: {exc}")
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.0, float(timeout)))
            if thread.is_alive():
                self._log(f"Слушатель: поток не остановился за "
                          f"{max(0.0, float(timeout)):.1f} с")

    def tokens_state(self) -> dict:
        """Сколько ключей живёт и какие права (значений токенов здесь нет)."""
        if self._tokens is None:
            # Реестр ещё не читался: слушатель не поднят или стартовал с
            # отказом - «ключей ноль» было бы правдой только про счёт.
            return {"tokens": [], "count": 0,
                    "error": "реестр токенов не прочитан: слушатель не поднят"}
        try:
            listed = self._tokens.list()
        except TokenStoreError as exc:
            return {"error": str(exc), "tokens": [], "count": 0}
        return {"tokens": listed, "count": len(listed)}

    def drop_video(self, video_id: int) -> None:
        """Снять места этого видео у зрителей (строка убрана, файл переехал).

        Без этого плеер числился бы зрителем до TTL сессии, даже когда видео
        уже нет в индексе, и держал бы слот `serve_watchers_max`.
        """
        self._viewers.drop_video(int(video_id))
