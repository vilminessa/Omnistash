"""Аватары каналов: URL из метаданных, кэш в профиле и чтение файла.

Аватар - картинка автора канала, а не обложка видео. URL приходит из
info-dict площадки в ссылке канала (`avatar_url`) и хранится в raw_json
канала, файл кладётся в профиль при первом запросе окна, а
`channels.avatar_path` запоминает имя файла. Сеть - только в рабочем потоке
HTTP-сервера (`get_channel_avatar`), не в UI: отказ сети оставляет канал
без аватара, но не ломает ни дерево, ни запрос.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from . import paths

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10.0
USER_AGENT = "Omnistash/1.0 (+https://github.com/vilminessa/Omnistash)"


def avatars_dir() -> Path:
    """Каталог аватаров в профиле (создаётся при первом обращении)."""
    directory = paths.profile_dir() / "avatars"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def raw_with_avatar(url: str | None) -> str | None:
    """raw_json канала с URL аватара (None - URL нет)."""
    if not url:
        return None
    return json.dumps({"avatar_url": url}, ensure_ascii=False)


def url_from_raw(raw) -> str | None:
    """URL аватара из raw_json канала; None - нет, битый или не http(s)."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    url = data.get("avatar_url")
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        return url
    return None


def fetch(url: str) -> bytes | None:
    """Байты картинки; None - отказ сети или размер выше лимита.

    Тесты подменяют эту функцию фикстурой: в наборе нет сети.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
    except OSError:
        return None
    return body if body and len(body) <= MAX_BYTES else None


def extension(body: bytes) -> str:
    """Расширение по сигнатуре: MIME data-URI берётся из него (THUMB_MIME)."""
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if body.startswith(b"\xff\xd8"):
        return ".jpg"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return ".webp"
    if body[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return ".img"
