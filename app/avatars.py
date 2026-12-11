"""Аватары каналов и версии обложек: кэш в профиле, хеши и имена файлов.

Аватар канала - картинка автора: URL приходит из info-dict площадки
(`avatar_url`) и лежит в raw_json канала, файл кладётся в профиль при
первом запросе окна, `channels.avatar_path` запоминает имя. Обложка видео
(thumbnail) - тоже картинка-версия, но её пишет загрузчик/скан по своему
пути. Обе истории живут в avatar_history (app/repo.py), а здесь - общее
для них: sha256, нормализация хеша и запись НОВОГО файла
`<prefix>_<sha8><ext>` без перезаписи старого. Сеть - только в рабочем
потоке HTTP-сервера (`get_channel_avatar`), не в UI: отказ сети оставляет
канал без аватара, но не ломает ни дерево, ни запрос.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path

from . import paths

MAX_BYTES = 2 * 1024 * 1024
HASH_CHUNK = 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Расширения, которые уже понимает _thumb_data_uri (app/gui.py): чужое
# расширение архива сломало бы MIME data-URI, поэтому его решает сигнатура.
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif")
TIMEOUT = 10.0
USER_AGENT = "Omnistash/1.0 (+https://github.com/vilminessa/Omnistash)"


def avatars_dir() -> Path:
    """Каталог аватаров в профиле (создаётся при первом обращении)."""
    directory = paths.profile_dir() / "avatars"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def avatar_path(name: str) -> Path:
    """Файл аватара канала по имени из channels.avatar_path (без mkdir).

    Читатели (фасад, миграция-бэкфилл) не должны создавать каталог ради
    проверки «а файл есть?» - его создаёт только запись новой версии.
    """
    return paths.profile_dir() / "avatars" / name


def sha256_bytes(body: bytes) -> str:
    """sha256 байтов как hex без префикса (колонка avatar_history.sha256)."""
    return hashlib.sha256(body).hexdigest()


def sha256_file(path: str | Path) -> str | None:
    """sha256 файла hex-ом; None - файла нет или он не читается."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(HASH_CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def normalize_sha256(value) -> str | None:
    """Хеш к одному виду: hex без префикса «sha256:» (files.hash - с ним).

    None означает «хеш неизвестен», а не «пустая строка»: в истории это
    отдельное состояние (файл не прочитался), и уникальность по NULL в
    SQLite не склеивает такие версии в одну.
    """
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):]
    return text if _SHA256_RE.match(text) else None


def store_version(prefix: str, body: bytes) -> tuple[str, str] | None:
    """Сохранить картинку НОВЫМ файлом `<prefix>_<sha8><ext>` в профиле.

    Имя содержит sha8, поэтому та же картинка - тот же файл (повтор не
    плодит копий), а другая картинка не может перезаписать старую: история
    версий остаётся целой. Возвращает (имя файла, sha256 hex) или None,
    если записать не удалось.
    """
    if not body:
        return None
    digest = sha256_bytes(body)
    name = f"{prefix}_{digest[:8]}{extension(body)}"
    target = avatars_dir() / name
    try:
        if not target.exists():
            target.write_bytes(body)
    except OSError:
        return None
    return name, digest


def archive_version(path: str | Path, prefix: str) -> tuple[str, str | None]:
    """Копия файла под именем с sha8; исходник не трогаем.

    Нужна обложкам видео: их пишет загрузчик/скан по своему пути, и новый
    файл может лечь поверх старого. Копия в профиле фиксирует содержимое
    версии в момент записи в историю - даже если исходный путь позже
    перезапишут, старая картинка в истории останется прежней.

    Возвращает (путь копии, sha256). Если файл не читается - (исходный
    путь, None): факт версии всё равно попадает в историю без хеша.
    """
    path = Path(path)
    try:
        body = path.read_bytes()
    except OSError:
        return str(path), None
    digest = sha256_bytes(body)
    ext = path.suffix.lower()
    if ext not in IMAGE_EXT:
        ext = extension(body)
    target = avatars_dir() / f"{prefix}_{digest[:8]}{ext}"
    try:
        if not target.exists():
            target.write_bytes(body)
    except OSError:
        return str(path), digest
    return str(target), digest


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
