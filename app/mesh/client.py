"""Mesh-клиент: манифесты участников и загрузка файла с резюме.

Порядок (см. verify.review): адресаты -> подписанные манифесты ->
выбор хеша -> загрузка в .part с дозапиской -> своя проверка. Клиент
НЕ принимает решений за человека: он собирает факты, фильтрует
стоп-лист и подписи, а барьеры - у verify.review.

Транспорт - только TLS (mesh.channel): аттестация сертификата пира
верифицируется ДО первого байта запроса (в connect), запрос с id
видео уходит уже в зашифрованном канале по подтверждённому ключу.
Манифест обязан быть подписан ТЕМ же ключом, что открыл канал, -
иначе пара отбрасывается.

Сетевые сбои адресатов не фатальны: недоступный участник просто
выпадает из выборки (у нас же могли не ответить все).
"""

from __future__ import annotations

import http.client
import json
import secrets
import ssl
import time
from concurrent.futures import ThreadPoolExecutor

from . import auth
from . import catalog as catalog_mod
from . import channel as channel_mod
from . import crypt as crypt_mod
from . import manifest as manifest_mod
from . import pacing

CONNECT_TIMEOUT = 6.0
READ_TIMEOUT = 60.0          # большие файлы читаем чанками долго
CHUNK = 256 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
MAX_CATALOG_BYTES = 4 * 1024 * 1024
MAX_REQUEST_BYTES = 64 * 1024     # ответ /request: короткий JSON-итог
USER_AGENT = "OmnistashMesh/1"


class MeshCancelled(Exception):
    """Остановлено пользователем (stop-событие очереди/окна)."""


def _routable(host: str) -> bool:
    """Глобально маршрутизируемый IPv4? (для TOFU-пина адреса)

    Пин loopback/private/link-local адреса бесполезен для безопасности и
    вреден: подставной DHT-адрес занял бы пин, и настоящий сосед по LAN
    с другим ключом потом получал бы отказ. Такой адрес всё равно можно
    опросить (ручные LAN-адреса - штатный случай), просто не запоминаем.
    """
    import ipaddress
    try:
        return bool(ipaddress.IPv4Address(str(host)).is_global)
    except (ipaddress.AddressValueError, ValueError):
        return False


def _connect(addr: str, timeout: float, expect: str | None,
             pin: bool = True):
    """TLS-соединение к участнику; проверка аттестации В connect().

    http.client шлёт запрос только после conn.connect() - значит
    verify_peer внутри переопределённого connect() гарантированно
    выполняется ДО первого байта (в спайке это подтверждено счётчиком
    обращений сервера: при отказе - ноль). pin=False - проверить ключ,
    но НЕ записывать пин (поиск участников так и делает); пин адреса
    пишется только для маршрутизируемых адресов или при явном expect.
    """
    host, _, port = str(addr).partition(":")
    conn = http.client.HTTPSConnection(
        host, int(port or 443), timeout=timeout,
        context=channel_mod.client_context())
    base_connect = conn.connect
    try:
        base_connect()
    except ssl.SSLError as exc:
        conn.close()
        raise channel_mod.ChannelError(
            f"{addr} не отвечает на шифрованный канал (возможно, старая "
            f"версия участника): {exc}") from exc
    try:
        conn.mesh_identity = channel_mod.verify_peer(
            conn.sock.getpeercert(binary_form=True), expected=expect,
            addr=addr if pin and (expect or _routable(host)) else None)
    except Exception:
        # Любой сбой проверки (не только ChannelError) закрывает канал:
        # иначе сокет утёк бы вместе с половиной рукопожатия.
        conn.close()
        raise
    return conn


def _request(addr: str, path: str, *, timeout: float = CONNECT_TIMEOUT,
             headers: dict | None = None,
             expect: str | None = None):
    """GET по TLS -> (conn, response); вызывающий обязан закрыть conn."""
    conn = _connect(addr, timeout, expect)
    try:
        # Соединение открыто - дальше ждём ответа с READ_TIMEOUT, а не с
        # коротким connect-таймаутом (большие файлы читаются долго).
        conn.sock.settimeout(READ_TIMEOUT)
        conn.request("GET", path,
                     headers={"User-Agent": USER_AGENT, **(headers or {})})
        return conn, conn.getresponse()
    except Exception:
        conn.close()
        raise


def _checked_id(remote_id: str) -> str:
    """remote_id перед подстановкой в URL: только безопасный сегмент.

    Значение приходит из своей базы, зеркала каталога или манифеста -
    доверять ему как куску пути нельзя ('?', '#', '/', '..').
    """
    text = str(remote_id or "")
    if not catalog_mod.remote_id_ok(text):
        raise ValueError(f"небезопасный remote_id: {text[:40]!r}")
    return text


def collect_manifests(remote_id: str, addrs: list[str],
                      expects: dict | None = None) -> list[tuple]:
    """Манифесты всех адресатов: [(addr, manifest)], сбой - молча мимо.

    Подписи здесь НЕ проверяются - это делает verify.review, чтобы
    недействительные заявления просто не участвовали в счётчиках.
    ЕДИНСТВЕННОЕ правило здесь: ключ подписи манифеста должен совпасть
    с ключом, открывшим TLS-канал - чужой канал с чужим манифестом
    (или подменённый манифест) отбрасываются.
    expects: {addr: pubkey_hex} - ожидаемый ключ (DHT/пины/друзья).
    """
    expects = expects or {}
    remote_id = _checked_id(remote_id)

    def one(addr: str):
        conn, response = _request(addr, f"/manifest/{remote_id}",
                                  timeout=CONNECT_TIMEOUT,
                                  expect=expects.get(addr))
        try:
            if response.status != 200:
                response.read()
                raise RuntimeError(f"участник ответил {response.status}")
            raw = response.read(MAX_MANIFEST_BYTES)
        finally:
            conn.close()
        item = json.loads(raw.decode("utf-8"))
        if not isinstance(item, dict):
            raise RuntimeError("манифест - не объект")
        channel_key = getattr(conn, "mesh_identity", "")
        if channel_key and str(item.get("pubkey") or "") != channel_key:
            raise RuntimeError("манифест подписан другим ключом, чем канал")
        mismatch = manifest_mod.check_id(item, remote_id)
        if mismatch:
            # Подпись верна, но манифест про ДРУГОЙ файл: подсунуть чужое
            # валидное заявление под нашим id нельзя (см. manifest.check_id).
            raise RuntimeError(mismatch)
        return addr, item

    out: list[tuple] = []
    if not addrs:
        return out
    with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
        for future in [pool.submit(one, addr) for addr in addrs]:
            try:
                out.append(future.result())
            except Exception:  # noqa: BLE001 - участник недоступен/соврал
                continue
    return out


def pick_digest(pairs: list[tuple], banned=frozenset()) -> str | None:
    """Хеш для загрузки: мажоритарный среди подписанных незабаненных.

    Голос - УНИКАЛЬНЫЙ ключ, а не адрес: один узел, отвечающий с нескольких
    адресов, не получает несколько голосов (адреса дёшевы). Ничью решает
    лексикографически меньший хеш, а не порядок ответов - результат не
    зависит от того, кто ответил первым.
    """
    votes: dict[str, set] = {}
    for _addr, item in pairs:
        if manifest_mod.verify(item) is not None:
            continue
        digest = str(item.get("sha256") or "")
        key = str(item.get("pubkey") or "").lower()
        if not digest or digest in banned or not key:
            continue
        votes.setdefault(digest, set()).add(key)
    if not votes:
        return None
    return min(votes, key=lambda digest: (-len(votes[digest]), digest))


def _http_reason(status: int, raw: bytes) -> str:
    """«участник ответил N: причина» из JSON-тела отказа (или текста)."""
    try:
        payload = json.loads(raw.decode("utf-8"))
        detail = str(payload.get("error") or "") if isinstance(
            payload, dict) else ""
    except (UnicodeDecodeError, ValueError):
        detail = raw.decode("utf-8", "replace")
    detail = " ".join(detail.split())[:160]
    return (f"участник ответил {status}" + (f": {detail}" if detail else ""))


def collect_catalogs(addrs: list[str], expects: dict | None = None,
                     errors: dict | None = None) -> list[tuple]:
    """Каталоги адресатов (B3): [(addr, pubkey, записи, generated_at)].

    Запрос /catalog подписан ключом устройства (auth.signed_headers):
    сервер отдаёт снимок только доверенному устройству, поэтому адресат
    обязан знать наш ключ в своём truststore.

    Сбой одного адресата не валит остальных (как в манифестах). Ключ
    канала обязан совпасть с ключом подписи каталога: чужой каталог,
    подсунутый по нашему каналу, отбрасывается.

    errors (если дан) - словарь addr -> причина отказа: вызывающий
    показывает 401/403 ПО АДРЕСУ, а не «никто не ответил».
    """
    expects = expects or {}

    def one(addr: str):
        conn, response = _request(addr, "/catalog",
                                  timeout=CONNECT_TIMEOUT,
                                  expect=expects.get(addr),
                                  headers=auth.signed_headers("/catalog"))
        try:
            if response.status != 200:
                raise RuntimeError(_http_reason(response.status,
                                                response.read(4096)))
            raw = response.read(MAX_CATALOG_BYTES)
        finally:
            conn.close()
        try:
            snapshot = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise RuntimeError("каталог пришёл не JSON") from exc
        channel_key = str(getattr(conn, "mesh_identity", "") or "")
        if str((snapshot or {}).get("pubkey") or "") != channel_key:
            raise RuntimeError("каталог подписан другим ключом, чем канал")
        entries, error = catalog_mod.verify(snapshot)
        if error:
            raise RuntimeError(f"каталог не прошёл проверку: {error}")
        return (addr, channel_key, entries or [],
                str((snapshot or {}).get("generated_at") or ""))

    out: list[tuple] = []
    if not addrs:
        return out
    with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
        pending = {pool.submit(one, addr): addr for addr in addrs}
        for future, addr in pending.items():
            try:
                out.append(future.result())
            except Exception as exc:  # noqa: BLE001 - участник недоступен/соврал
                if errors is not None:
                    errors[addr] = str(exc)
                continue
    return out


def probe(addr: str, expect: str | None = None,
          timeout: float = CONNECT_TIMEOUT, pin: bool = True) -> str:
    """Открыть канал и тут же закрыть: проверка адреса/ключа без запросов.

    Кнопка «Проверить адрес» (pin=True - ключ запоминается) и поиск
    участников (pin=False - только отпечаток): handshake + аттестация
    в connect, никаких id наружу. Возвращает ключ, открывший канал;
    отказы - ChannelError/OSError наверх.
    """
    conn = _connect(addr, timeout, expect, pin=pin)
    try:
        return str(getattr(conn, "mesh_identity", ""))
    finally:
        conn.close()


def relay_request(addr: str, remote_id: str, size: int = 0,
                  timeout: float = CONNECT_TIMEOUT) -> dict:
    """POST /request: подписанный запрос файла у участника-ретранслятора.

    Сценарий: у друга нет доступа к площадке - он просит у меня файл,
    который я как ретранслятор скачаю своей очередью. Подпись Ed25519 по
    канону relay.request_message (remote_id, size, ts, nonce), ts -
    секунды UNIX: сервер принимает только окно 5 минут, а nonce делает
    запрос одноразовым (анти-replay) - поэтому часы должны идти.
    Аттестация канала - в _connect до первого байта. Ответ сервера
    возвращается как есть ({"ok", "state"/"reason"}); HTTP-отказ -
    RuntimeError с причиной из тела.
    """
    from . import identity
    from . import relay

    remote_id = str(remote_id or "").strip()
    if not remote_id:
        raise ValueError("нужен remote_id")
    size = max(0, int(size or 0))
    ts = int(time.time())
    nonce = secrets.token_hex(16)
    message = relay.request_message(remote_id, size, ts, nonce)
    body = json.dumps({
        "remote_id": remote_id,
        "pubkey": identity.get_identity()[1].hex(),
        "size": size,
        "ts": ts,
        "nonce": nonce,
        "sig": identity.sign(message).hex(),
    }).encode("utf-8")
    conn = _connect(addr, timeout, None)
    try:
        conn.request("POST", "/request", body=body,
                     headers={"User-Agent": USER_AGENT,
                              "Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(MAX_REQUEST_BYTES)
        status = response.status
    finally:
        conn.close()
    try:
        answer = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError(f"ответ /request не JSON (код {status})") from exc
    if status != 200:
        reason = (answer.get("reason") if isinstance(answer, dict) else "") \
            or answer
        raise RuntimeError(f"участник ответил {status}: {reason}")
    return answer


def sas_begin(addr: str, method: str = "words",
              timeout: float = CONNECT_TIMEOUT) -> dict:
    """Начать SAS-сверку с устройством по адресу (1.1, канон a3fa9c7).

    method выбирает инициатор дружбы: words/emoji/icons/digits.
    pin=False: пин НЕ пишем - устройство запоминается только после того,
    как человек сверил сверку (gui.trust_sas_confirm -> truststore_verify).
    Возвращает {addr, pubkey, fingerprint, method, shown}; сверка - голосом
    или лично; MITM не пройдёт (см. mesh/sas.py).
    """
    from . import identity
    from . import sas as sas_mod

    if method not in sas_mod.METHODS:
        raise RuntimeError(f"формат сверки: {sas_mod.METHODS}")
    my_id = identity.get_identity()[1].hex()
    eph_priv, eph_pub_hex = sas_mod.own_ephemeral()
    conn = _connect(addr, timeout, None, pin=False)
    try:
        peer_pubkey = str(getattr(conn, "mesh_identity", ""))
        conn.request("GET",
                     f"/sas/?eph={eph_pub_hex}&id={my_id}&method={method}",
                     headers={"User-Agent": USER_AGENT})
        response = conn.getresponse()
        raw = response.read(4096)
        if response.status != 200:
            detail = raw.decode("utf-8", "replace")
            raise RuntimeError(f"участник ответил {response.status}: "
                               f"{detail[:120]}")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise RuntimeError("ответ /sas/ не JSON") from exc
        peer_eph = str(payload.get("eph") or "")
    finally:
        conn.close()
    shown = sas_mod.sas_render(eph_priv, peer_eph, my_id, peer_pubkey,
                               method)
    result = {"addr": addr, "pubkey": peer_pubkey,
              "fingerprint": identity.fingerprint(peer_pubkey),
              "method": method, "shown": shown}
    if method == "icons":
        # Индексы 0..63 рядом с готовыми SVG: Flutter рисует иконки сам
        # (CustomPainter не умеет SVG), а канон сайта продолжает брать
        # строки shown. Срез тот же, что в sas.icons - один источник.
        digest = sas_mod.digest_for(eph_priv, peer_eph, my_id, peer_pubkey)
        result["shown_indexes"] = sas_mod.icons(digest)
    return result


def _range_start(header) -> int | None:
    """Начало диапазона из Content-Range «bytes N-M/T»; None - нет/битый."""
    text = str(header or "")
    if not text.startswith("bytes "):
        return None
    spec = text[len("bytes "):].partition("/")[0]
    first, _sep, _last = spec.partition("-")
    try:
        return int(first)
    except ValueError:
        return None


def fetch(remote_id: str, addr: str, part_path, *, progress=None,
          stop=None, expect: str | None = None,
          encrypt_to: bytes | None = None,
          max_bytes: int = 0, rate_bps: int = 0) -> dict:
    """Загрузка (или дозагрузка) в part_path. Возвращает
    {resumed_from, written, total} - хеш считает вызывающая сторона.

    expect - ключ, которым открыт канал (обычно pubkey из манифеста,
    по которому выбрали этого адресата): запрос id идёт только после
    прохождения аттестации.
    encrypt_to - X25519-ключ (32 байта): файл уходит шифроблоками под
    него (B2), читается только нашим ключом; в этом режиме дозапись
    не поддерживается - начинается с нуля.
    max_bytes/rate_bps (B1.7) - лимит размера (0 = без) и скорость
    приёма: размер проверяем ДО записи part, темп держим на чтении.
    """
    import os
    remote_id = _checked_id(remote_id)
    existing = 0
    path = f"/file/{remote_id}"
    if encrypt_to:
        path += f"?enc=v1&pk={bytes(encrypt_to).hex()}"
    elif os.path.exists(part_path):
        existing = os.path.getsize(part_path)
    headers = {"Range": f"bytes={existing}-"} if existing else {}
    mode = "wb"
    conn = None
    try:
        conn, response = _request(addr, path,
                                  timeout=CONNECT_TIMEOUT, headers=headers,
                                  expect=expect)
        status = getattr(response, "status", 200)
        if status not in (200, 206):
            detail = response.read(300).decode("utf-8", "replace")
            raise RuntimeError(f"участник ответил {status}: {detail[:120]}")
        if encrypt_to:
            envelope = crypt_mod.parse_envelope(
                response.headers.get(crypt_mod.HEADER))
            if envelope is None:
                raise RuntimeError("участник не поддержал шифрование "
                                   "(старая версия?)")
            # Лимит размера: размер plaintext лежит в конверте - отказ
            # ДО записи (шифрование пишет part с нуля).
            plain_size = int(envelope.get("size") or 0)
            if max_bytes and plain_size > max_bytes:
                raise RuntimeError(
                    f"файл {plain_size / pacing.MIB:.1f} МиБ больше "
                    f"лимита {max_bytes // pacing.MIB} МиБ")

            def enc_progress(done: int, _total: int) -> None:
                if stop is not None and stop.is_set():
                    raise MeshCancelled("остановлено пользователем")
                if max_bytes and done > max_bytes:
                    # Страховка: сервер мог соврать в конверте.
                    raise RuntimeError(
                        f"перенос превысил лимит "
                        f"{max_bytes // pacing.MIB} МиБ")
                if progress:
                    progress(done, _total)

            limiter = pacing.RateLimiter(rate_bps)

            class _Paced:
                """Чтение с темпом: recv-цикл шифропотока учитывает байты."""

                def __init__(self, inner, pace):
                    self._inner, self._pace = inner, pace

                def read(self, size=-1):
                    chunk = self._inner.read(size)
                    self._pace.consume(len(chunk))
                    return chunk

                def __getattr__(self, name):
                    return getattr(self._inner, name)

            wrapped = _Paced(response, limiter)
            written = crypt_mod.open_stream(part_path, wrapped, envelope,
                                            progress=enc_progress)
            return {"resumed_from": 0, "written": written}
        if existing and status == 206:
            start = _range_start(response.headers.get("Content-Range"))
            if start != existing:
                # Сервер отдал не тот диапазон (или не назвал его) -
                # дописывать нельзя, part смешался бы с чужими байтами.
                # Честный путь: канал закрыть и начать файл с нуля.
                conn.close()
                conn = None
                existing = 0
                conn, response = _request(addr, path,
                                          timeout=CONNECT_TIMEOUT,
                                          headers={}, expect=expect)
                status = getattr(response, "status", 200)
                if status != 200:
                    raise RuntimeError(f"участник ответил {status} на "
                                       "повторный запрос без Range")
        if existing and status != 206:
            # Участник проигнорировал Range: начинаем заново.
            existing = 0
        mode = "ab" if existing else "wb"
        declared = response.headers.get("Content-Length")
        total = existing + int(declared) if declared else None
        # Лимит размера (B1.7): известен из заголовка - отказ ДО записи,
        # part не создаём и не дописываем.
        if max_bytes and total and total > max_bytes:
            raise RuntimeError(
                f"файл {total / pacing.MIB:.1f} МиБ больше лимита "
                f"{max_bytes // pacing.MIB} МиБ")
        limiter = pacing.RateLimiter(rate_bps)
        written = 0
        with open(part_path, mode) as out:
            while True:
                if stop is not None and stop.is_set():
                    raise MeshCancelled("остановлено пользователем")
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                written += len(chunk)
                limiter.consume(len(chunk))
                if max_bytes and existing + written > max_bytes:
                    # Страховка: сервер соврал про Content-Length.
                    raise RuntimeError(
                        f"перенос превысил лимит "
                        f"{max_bytes // pacing.MIB} МиБ")
                if progress:
                    progress(existing + written, total)
    except MeshCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - причину показывает вызывающий
        raise RuntimeError(f"перенос с {addr} не удался: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()
    return {"resumed_from": existing, "written": written}


def sniffer_ext(path) -> str:
    """Расширение файла по сигнатуре содержимого (не по чужим словам).

    Имя мы формируем САМИ (шаблон с [id]), поэтому стороннее расширение
    не используется - оно лишь подсказка; а подделать «внутренности»
    всё равно не даёт проверка хеша.
    """
    try:
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError:
        return "mp4"
    if len(head) >= 8 and head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        # EBML: matroska/webm - разводим по DocType внутри (первые КБ).
        try:
            with open(path, "rb") as handle:
                blob = handle.read(4096)
            return "webm" if b"webm" in blob else "mkv"
        except OSError:
            return "mkv"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "webp"
    return "mp4"   # YouTube по умолчанию отдаёт mp4
