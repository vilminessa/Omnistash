"""Подписанный GET-запрос к mesh-серверу: кто просит и не повтор ли это.

Два разных доверия у одного сервера:

  * /manifest/<id> и /file/<id> - обмен по id: запросчик НЕ
    аутентифицируется, сервер доказывает свою личность TLS-аттестацией,
    а принимающая сторона проверяет подпись манифеста (ключ = ключ
    TLS-канала), sha256 файла, свою строку, стоп-лист, отзыв и strict.
    Здесь подписи запроса нет - и не появляется;
  * /catalog - снимок индекса, а не обмен по id: его отдаёт только
    устройство из truststore, и запрос подписан ключом устройства.

Канон подписи GET (одно поле на строку, как у relay.request_message):

    omnistash-get-v1\nGET\n<catalog>\n<ts>\n<nonce>

ts - секунды UNIX в окне relay.WINDOW_SECONDS (часы могут и отставать,
и спешить), nonce - hex 16..64 и одноразовый (таблица relay_nonces:
повтор той же подписи отвергается). Заголовки:
X-Omnistash-Key/Ts/Nonce/Sig.

Политика доверия: ключ обязан быть в truststore. Незнакомый - 403 при
любом режиме; revoked_at - 403; strict (mesh_strict) требует
verified_at. В НЕ-strict допускается TOFU-устройство из truststore -
оно уже было принято каналом/пином раньше, отзыв же действует всегда.
Без подписи (или с битым форматом) - 401.
"""

from __future__ import annotations

import secrets
import time

GET_PREFIX = "omnistash-get-v1"
KEY_HEADER = "X-Omnistash-Key"
TS_HEADER = "X-Omnistash-Ts"
NONCE_HEADER = "X-Omnistash-Nonce"
SIG_HEADER = "X-Omnistash-Sig"


def get_message(path: str, ts: int, nonce: str) -> bytes:
    """Байты подписи GET-запроса: префикс и поля по строкам.

    Подписывается ровно эта строка, а не заголовки целиком: порядок и
    регистр заголовков тогда не важны, а сервер собирает канон из уже
    проверенных полей. path - маршрут без query (например /catalog).
    """
    return (f"{GET_PREFIX}\nGET\n{path}\n{int(ts)}\n{nonce}").encode("utf-8")


def sign_request(private_key, public_raw: bytes, path: str, *,
                 ts: int | None = None, nonce: str | None = None) -> dict:
    """Подписанные заголовки GET; ключ передаётся явно (тесты/иные роли)."""
    ts = int(time.time()) if ts is None else int(ts)
    nonce = secrets.token_hex(16) if nonce is None else str(nonce)
    signature = private_key.sign(get_message(path, ts, nonce))
    return {KEY_HEADER: bytes(public_raw).hex(), TS_HEADER: str(ts),
            NONCE_HEADER: nonce, SIG_HEADER: signature.hex()}


def signed_headers(path: str, *, ts: int | None = None,
                   nonce: str | None = None) -> dict:
    """Подписанные заголовки GET нашим ключом устройства."""
    from . import identity

    private_key, public_raw = identity.get_identity()
    return sign_request(private_key, public_raw, path, ts=ts, nonce=nonce)


def _hex_bytes(text, length: int) -> bytes:
    """hex -> ровно length байт; пусто при любом мусоре."""
    try:
        raw = bytes.fromhex(str(text or "").strip())
    except ValueError:
        return b""
    return raw if len(raw) == length else b""


def check_request(conn, path: str, headers, *, strict: bool = False,
                  now: float | None = None) -> tuple[str | None, int, str]:
    """Проверить подпись GET: (pubkey_hex, 0, "") или (None, код, причина).

    Порядок: формат -> окно -> подпись -> truststore -> nonce. nonce
    запоминается ПОСЛЕДНИМ: иначе неверная подпись сжигала бы чужие
    одноразовые маркеры. Окно проверяется до криптографии - это дешевле
    и отсекает старые повторы раньше доверия.
    """
    from .. import repo
    from . import identity, relay

    key = _hex_bytes(headers.get(KEY_HEADER), 32)
    sig = _hex_bytes(headers.get(SIG_HEADER), 64)
    nonce = str(headers.get(NONCE_HEADER) or "").strip().lower()
    try:
        ts = int(str(headers.get(TS_HEADER) or "").strip())
    except ValueError:
        ts = 0
    if not key or not sig or ts <= 0 or not relay.nonce_ok(nonce):
        return None, 401, ("запрос не подписан: нужны "
                           "X-Omnistash-Key/Ts/Nonce/Sig")
    now = time.time() if now is None else now
    if abs(now - ts) > relay.WINDOW_SECONDS:
        return None, 403, "запрос вне окна подписи - повторите"
    if not identity.verify(key, get_message(path, ts, nonce), sig):
        return None, 403, "подпись запроса не сошлась"
    key_hex = key.hex()
    device = repo.truststore_get(conn, key_hex)
    if device is None:
        return None, 403, "устройство не знакомо (нет в truststore)"
    if device.get("revoked_at"):
        return None, 403, "доверие устройству отозвано"
    if strict and not device.get("verified_at"):
        return None, 403, "strict: устройство не подтверждено"
    if not relay.remember_nonce(conn, nonce, now=now):
        return None, 403, "повтор запроса (nonce уже использован)"
    return key_hex, 0, ""
