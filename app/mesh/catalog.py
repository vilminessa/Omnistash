"""Подписанные каталоги участников: «что у меня есть» (B3, синхронизация).

Каталог - снимок скачанного индекса узла: список строк (remote_id, имя,
длительность, дата синка, версия строки, хеш файла). Подписан ключом
узла тем же способом, что манифесты, поэтому у зеркала есть проверяемый
автор, а чужой каталог нельзя подделать по пути.

Зачем синхронизация индексу, если восстановление принимает только СВОИ
метаданные: каталог отвечает на вопрос «где это лежит сейчас» - после
утраты файла, «переезда» или чистой установки второй машине видно, что
файл жив у участника (и с каким хешом), а восстановление идёт привычным
путём mesh.fetch со сверкой по своей строке.

Мерж (repo.catalog_apply) - LWW по версии строки (videos.updated_at) в
рамках одного origin: у каждого узла своя шкала времени, сравнивать
времена РАЗНЫХ узлов нельзя и не нужно. Снимок авторитетен для своего
origin: строк, которых в нём больше нет, в зеркале не остаётся.
"""

from __future__ import annotations

import json
import time

from . import identity

ENTRY_KEYS = ("remote_id", "title", "duration_s", "synced_at",
              "updated_at", "sha256")
MAX_ENTRIES = 5000            # больше - уже не каталог, а выгрузка базы
REMOTE_ID_MAX = 128          # как relay.MAX_REMOTE_ID - один порядок длины
# remote_id приходит от участника и попадает в URL /file/<id> и в имена
# .part-файлов: только буквы/цифры/._- и никогда '..' или разделитель пути.
_REMOTE_ID_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


def remote_id_ok(value) -> bool:
    """Безопасен ли remote_id как сегмент URL и как часть имени файла.

    Граница доверия: значение пришло от участника (каталог/манифест/
    строка БД). '..', '/', '\\', пробелы и управляющие символы не
    проходят - иначе '../../x' увёл бы .part за пределы каталога назначения.
    """
    text = str(value or "")
    return (0 < len(text) <= REMOTE_ID_MAX and ".." not in text
            and all(ch in _REMOTE_ID_CHARS for ch in text))


def _generated_at(snapshot: dict) -> float | None:
    """Метка снимка числом; None - её нет/она битая."""
    try:
        value = float(snapshot.get("generated_at"))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _canonical(snapshot: dict) -> bytes:
    """Байты подписи: детерминированный JSON снапшота (без pubkey/sig)."""
    return json.dumps(
        {"generated_at": snapshot.get("generated_at"),
         "entries": snapshot.get("entries")},
        ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")


def build(entries: list[dict], now: int | None = None) -> dict:
    """Снапшот собственного каталога, подписанный нашим ключом."""
    clean = []
    for item in (entries or [])[:MAX_ENTRIES]:
        remote_id = str(item.get("remote_id") or "")
        if not remote_id_ok(remote_id):
            continue                    # небезопасное имя не раздаём
        clean.append({
            "remote_id": remote_id,
            "title": str(item.get("title") or ""),
            "duration_s": (int(item["duration_s"])
                           if isinstance(item.get("duration_s"), int)
                           else None),
            "synced_at": str(item.get("synced_at") or ""),
            "updated_at": str(item.get("updated_at") or ""),
            "sha256": str(item.get("sha256") or ""),
        })
    clean.sort(key=lambda entry: entry["remote_id"])
    snapshot = {"generated_at": str(now if now is not None else time.time()),
                "entries": clean}
    snapshot["pubkey"] = identity.get_identity()[1].hex()
    snapshot["sig"] = identity.sign(_canonical(snapshot)).hex()
    return snapshot


def verify(snapshot) -> tuple[list[dict] | None, str | None]:
    """(чистые записи, None) или (None, причина отказа).

    Проверяется подпись ЧУЖОГО ключа; отдельно вызывающая сторона
    сверяет pubkey с ключом, открывшим TLS-канал (как в манифестах).
    """
    if not isinstance(snapshot, dict):
        return None, "каталог не объект"
    entries = snapshot.get("entries")
    if not isinstance(entries, list):
        return None, "в каталоге нет списка записей"
    if len(entries) > MAX_ENTRIES:
        return None, f"слишком много записей ({len(entries)})"
    try:
        pub = bytes.fromhex(str(snapshot.get("pubkey") or ""))
        sig = bytes.fromhex(str(snapshot.get("sig") or ""))
    except ValueError:
        return None, "ключ или подпись не hex"
    if len(pub) != 32:
        return None, "недопустимая длина ключа"
    if not identity.verify(pub, _canonical(snapshot), sig):
        return None, "подпись каталога не сходится"
    if _generated_at(snapshot) is None:
        # Метка нужна свежести зеркала: без неё старый снимок не отличить
        # от нового, и он молча откатил бы строки назад.
        return None, "нет/битая метка снимка (generated_at)"

    clean: list[dict] = []
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            return None, "запись каталога не объект"
        remote_id = str(item.get("remote_id") or "")
        if not remote_id or remote_id in seen:
            return None, "пустой или повторяющийся remote_id"
        if not remote_id_ok(remote_id):
            return None, f"небезопасный remote_id: {remote_id[:40]!r}"
        seen.add(remote_id)
        clean.append({
            "remote_id": remote_id,
            "title": str(item.get("title") or ""),
            "duration_s": (int(item["duration_s"])
                           if isinstance(item.get("duration_s"), int)
                           else None),
            "synced_at": str(item.get("synced_at") or ""),
            "updated_at": str(item.get("updated_at") or ""),
            "sha256": str(item.get("sha256") or ""),
        })
    return clean, None
