"""Мелкие помощники: время, числа, даты, имена файлов.

Здесь только то, что нужно нескольким модулям и что не относится к
какой-то одной задаче. Главное правило модуля: наружу отдаём
нормализованные значения (дата -> "YYYY-MM-DD", размер -> байты int),
а не сырые строки площадки.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

# Имя sidecar-файла рядом с видео: "video.mp4" -> "video.post.json".
# Общий для загрузчика (пишет), сканера (читает) и репозитория (удаляет
# вместе с копией) - поэтому лежит здесь, а не в одном из них.
SIDECAR_SUFFIX = ".post.json"

# Запрещённые в Windows символы и управляющие коды.
_ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Имена, зарезервированные системой (с расширением тоже нельзя).
_RESERVED = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
# "20250101", "2025-01-01", "2025-01-01T12:00:00Z" - год в начале обязательно.
_DATE_RE = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})")


def now_iso() -> str:
    """Момент сейчас в ISO-8601 (секунды, без микросекунд).

    Строковое представление выбрано намеренно: сортируется как текст,
    переживает переезд БД между машинами и не зависит от часового пояса
    в колонке - весь UI показывает локальное время.
    """
    return datetime.now().replace(microsecond=0).isoformat()


def iso_date(value) -> str | None:
    """Дата площадки -> "YYYY-MM-DD" или None.

    yt-dlp отдаёт upload_date как "20250101", в плоских записях плейлиста
    встречается уже готовый ISO. Всё, что не распознано, - None: лучше
    пустая дата, чем мусор, из-за которого ломается сортировка и шаблоны.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    match = _DATE_RE.match(text)
    if not match:
        return None
    year, month, day = match.groups()
    try:
        datetime(int(year), int(month), int(day))
    except ValueError:
        return None
    return f"{year}-{month}-{day}"


def to_int(value, default: int | None = None) -> int | None:
    """Число из чего угодно; мусор -> default.

    Пустая строка и None - это «нет значения» (None), а не 0: нулевая
    длительность и «длительности нет» - разные вещи.
    """
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def to_text(value) -> str | None:
    """Строка или None: пустое и отсутствующее сводятся к None.

    В БД не должно быть "" - иначе «пусто» и «не заполнено» неразличимы
    при запросах вроде WHERE title IS NOT NULL.
    """
    if value is None:
        return None
    text = str(value).strip()
    return text or None


CHUNK_SIZE = 400  # меньше лимита SQLite на ?-параметры, с запасом


def chunked(seq, size: int = CHUNK_SIZE):
    """Часть последовательности не длиннее size (IN (...) пачками)."""
    for start in range(0, len(seq), size):
        yield seq[start:start + size]


# ---------------------------------------------------------------------- #
#  Файлы: чтение JSON с fallback и атомарная запись (tmp -> replace)
# ---------------------------------------------------------------------- #

def read_json(path, default=None):
    """JSON из файла UTF-8; нет файла или битый JSON - default.

    Файл-кэш, реестр или настройки не должны ронять вызывающего своим
    мусором: сбой чтения - это «значения нет», а не исключение.
    Не-UTF-8 содержимое НЕ глотается: UnicodeDecodeError - это «файл не
    наш», и вызывающий решает сам (кто-то ловит его отдельно, а
    настройки не должны молча перезаписать чужой файл дефолтами).
    """
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def atomic_write(path, data, *, encoding: str = "utf-8") -> None:
    """Записать файл целиком и атомарно: tmp рядом -> replace.

    data - str (пишется в encoding) или bytes. Читатель видит либо старый
    файл, либо новый, но не половину; при любом сбое (не только OSError:
    UnicodeEncodeError, KeyboardInterrupt) временный файл убирается.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        if isinstance(data, bytes):
            tmp.write_bytes(data)
        else:
            tmp.write_text(data, encoding=encoding)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def write_json(path, data, *, indent: int | None = None,
               ensure_ascii: bool = False) -> None:
    """Атомарная запись JSON (см. atomic_write); отступ - как у вызывающего."""
    atomic_write(path, json.dumps(data, ensure_ascii=ensure_ascii,
                                  indent=indent))


def rotate_tail(path, *, max_bytes: int, keep_bytes: int,
                marker: bytes) -> None:
    """Обрезать журнал до хвоста, если он разросся больше max_bytes.

    Сверху остаётся marker + последние keep_bytes: старые записи не жалко,
    а последние - то, ради чего журнал читают. Нет файла или не пишется -
    молча выходим (журнал не должен валить вызывающего).
    """
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size <= max_bytes:
        return
    # keep_bytes больше файла - читаем столько, сколько есть: seek(-keep)
    # за начало файла иначе бросает OSError, и журнал не обрезался бы
    # никогда (молча, при каждом запуске).
    keep = min(keep_bytes, size)
    try:
        with open(path, "rb") as handle:
            handle.seek(-keep, os.SEEK_END)
            tail = handle.read()
        path.write_bytes(marker + tail)
    except OSError:
        pass


def clean_text(value) -> str:
    """Текст без ANSI-escape'ов ([0;31m и подобные).

    Логгер yt-dlp кладёт коды цвета в str(исключения), и они проходят в
    журнал приложения и в диалог пользователя - там они мусор, а не
    форматирование (журнал - plain text).
    """
    text = str(value or "")
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text).strip()


class QuietLogger:
    """Logger для yt-dlp: `params["logger"]` должен иметь методы
    error/warning/info (в текущей версии это объект, не вызываемая).

    quiet=True логгер НЕ глушит: без него «ERROR: [youtube:tab] …»
    печатается в консоль и лезет ANSI-кодами в журнал. Сюда пишем только
    ошибки, и уже без escape-кодов; info/warning - молчат.
    """

    def __init__(self, sink=None) -> None:
        self.sink = sink          # callable(text) -> журнал приложения

    def error(self, message) -> None:
        if self.sink:
            self.sink(clean_text(message))

    def warning(self, message) -> None:
        pass                      # предупреждения площадки не нужны в журнале

    def info(self, message) -> None:
        pass                      # прогресс каталога считаем из ответа

    def debug(self, message) -> None:
        pass                      # отладочные строки площадки нам не нужны

    def write_debug(self, message) -> None:
        pass

    def to_screen(self, message) -> None:
        pass                      # «печатается в консоль» - не печатается

    def to_stderr(self, message) -> None:
        pass


def human_size(size) -> str:
    """Байты -> «1.4 ГиБ» (бинарные единицы: так считают диски и файловые системы)."""
    try:
        left = float(size)
    except (TypeError, ValueError):
        return "-"
    units = ("Б", "КиБ", "МиБ", "ГиБ", "ТиБ", "ПиБ")
    index = 0
    while left >= 1024 and index < len(units) - 1:
        left /= 1024
        index += 1
    if index == 0:
        return f"{int(left)} {units[0]}"
    return f"{left:.1f} {units[index]}"


def sanitize_name(name: str, limit: int = 150) -> str:
    """Имя файла/папки, безопасное для Windows.

    NFC-нормализация (иначе один и тот же текст с разными юникод-последовательностями
    даёт два пути), запрещённые символы -> «_», хвостовые точки и пробелы
    срезаются (Windows их молча убирает), зарезервированные имена дополняются.
    """
    text = unicodedata.normalize("NFC", str(name or ""))
    text = _ILLEGAL_RE.sub("_", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.rstrip(". ")
    if not text:
        return "_"
    stem = text.split(".")[0].upper()
    if stem in _RESERVED:
        text = "_" + text
    if len(text) > limit:
        text = text[:limit].rstrip(". ")
    return text or "_"


def norm_title(title) -> str:
    """Ключ сравнения названий для матча файлов: без регистра и лишних пробелов."""
    text = unicodedata.normalize("NFC", str(title or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()
