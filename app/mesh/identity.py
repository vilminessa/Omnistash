"""Идентичность узла mesh: ключ Ed25519, приватная часть под DPAPI.

Роль ключа в сети:
  * подпись манифестов («у меня файл с хешом H») - заявление нельзя
    подделать по пути, адрес привязан к ключу;
  * node_id = sha1(pubkey) -20 байт, валидный идентификатор узла для DHT.

Приватный ключ шифруется тем же DPAPI-швом, что куки аккаунтов
(google_auth.encrypt): файл в профиле бесполезен без учётки Windows.
Потеря ключа = новая идентичность в сети (старые заявления остаются
у других узлов, но мы их больше не подтверждаем) - это осознанно.
Нечитаемый файл (сменилась учётка Windows, сбой DPAPI) НЕ удаляется:
он откладывается рядом как mesh_key.bin.bak-<ts>, чтобы ключ можно
было вернуть, а мы продолжаем с новой идентичностью.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey)

from .. import google_auth
from ..paths import profile_dir

KEY_FILE = "mesh_key.bin"

_lock = threading.Lock()
_identity: tuple[Ed25519PrivateKey, bytes] | None = None   # (priv, pub_raw)


def _key_path() -> Path:
    return profile_dir() / KEY_FILE


def _public_raw(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _load(pem: bytes) -> Ed25519PrivateKey:
    return serialization.load_pem_private_key(pem, password=None)


def _log(message: str) -> None:
    """Одна строка в stderr: у identity нет своего журнала.

    В pythonw stderr может отсутствовать - диагностика не должна
    валить загрузку ключа.
    """
    stream = sys.stderr
    if stream is None:
        return
    try:
        print(f"mesh: {message}", file=stream)
    except Exception:  # noqa: BLE001 - диагностика не валит ключ
        pass


def _quarantine(path: Path) -> Path | None:
    """Нечитаемый файл ключа - в .bak-<ts>; НИКОГДА не удалять.

    Потеря ключа = новая идентичность без возврата. А нечитаемым файл
    бывает и по временной причине (другая учётка Windows, сбой DPAPI) -
    исходник обязан пережить это, чтобы ключ можно было вернуть.
    """
    stamp = int(time.time())
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    suffix = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.bak-{stamp}-{suffix}")
        suffix += 1
    try:
        path.replace(backup)
    except OSError as exc:
        _log(f"ключ идентичности не расшифрован, отложить не удалось "
             f"({exc}) - файл оставлен как есть")
        return None
    _log(f"ключ идентичности не расшифрован - сохранён как "
         f"{backup.name}, будет создан новый")
    return backup


def get_identity() -> tuple[Ed25519PrivateKey, bytes]:
    """(приватный ключ, сырой публичный 32 байта); создаёт при первом
    обращении. Кэшируется в памяти - DPAPI не дёргаем на каждый манифест.
    """
    global _identity
    with _lock:
        if _identity is not None:
            return _identity
        path = _key_path()
        key = None
        blob = None
        unreadable = False
        if path.is_file():
            try:
                blob = path.read_bytes()
            except OSError:
                # Временная ошибка (файл занят, нет доступа) - НЕ повод
                # удалять ключ: потеря идентичности необратима. Работаем
                # сессионным ключом в памяти, файл не трогаем.
                blob, unreadable = None, True
            if blob is not None:
                try:
                    key = _load(google_auth.decrypt(blob))
                except Exception:  # noqa: BLE001 - битый/чужой файл
                    # НЕ удаляем: нечитаемость бывает временной (смена
                    # учётки, сбой DPAPI), а потеря идентичности
                    # необратима. Откладываем в .bak-<ts> и заводим новый.
                    key = None
                    _quarantine(path)
        if key is None:
            key = Ed25519PrivateKey.generate()
            pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption())
            if not unreadable:
                try:
                    path.write_bytes(google_auth.encrypt(pem))
                except OSError:
                    # Профиль недоступен: работаем в памяти (сессионная
                    # идентичность) - лучше, чем не работать.
                    pass
        _identity = (key, _public_raw(key))
        return _identity


def node_id() -> bytes:
    """20-байтный id узла = sha1(pubkey): валиден для DHT-протокола."""
    _pub = get_identity()[1]
    return hashlib.sha1(_pub).digest()


def sign(message: bytes) -> bytes:
    key = get_identity()[0]
    return key.sign(message)


def verify(public_raw: bytes, message: bytes, signature: bytes) -> bool:
    """Проверка подписи ЧУЖОГО ключа (ключ из манифеста/записи DHT)."""
    # Дегенерат «все нули» (и ключ, и подпись): замечено, что такая пара
    # может пройти провайдеру - фильтруем прямо здесь, это ровно тот
    # случай, которым подделывают адреса в DHT.
    if not public_raw or not signature or not any(public_raw) \
            or not any(signature):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(signature, message)
        return True
    except Exception:  # noqa: BLE001 - неверная длина/подделанная подпись
        return False


def fingerprint(public) -> str:
    """Короткий отпечаток ключа: первые 8 байт hex, группы по 4.

    Ник в сети НЕ идентифицирует (коллизии и подмена возможны) -
    идентифицирует отпечаток; он же показывается в поиске участников.
    Принимает сырой 32-байтный ключ или hex-строку.
    """
    if isinstance(public, str):
        try:
            public = bytes.fromhex(public.strip())
        except ValueError:
            return ""
    raw = bytes(public or b"")
    if len(raw) < 8:
        return ""
    head = raw[:8].hex()
    return " ".join(head[i:i + 4] for i in range(0, 16, 4))


def reset_cache() -> None:
    """Сброс кэша (тесты подменяют профиль - идентичность не должна
    тащиться между тестами)."""
    global _identity
    with _lock:
        _identity = None
