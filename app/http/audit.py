"""Журнал аудита HTTP-сервера: ключ -> метод -> код -> адрес.

Зачем отдельный файл от omnistash.log: обращения клиента - это «кто и что
спросил», а не ход программы; человек смотрит журнал, чтобы понять, какой
ключ что делал (docs/SERVER-CLIENT.md §7).

Что НЕ пишется: значения токенов, пути дисков и тела ответов. Вместо токена
- его метка («read+watch»), вместо файла - id строки. Хвост обрезается при
старте сервера - тот же приём, что `Api.rotate_log_file` для omnistash.log.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from ..paths import serve_audit_path
from ..util import clean_text, rotate_tail

MAX_AUDIT_BYTES = 400_000      # больше - обрезаем хвост
KEEP_AUDIT_BYTES = 200_000
ROTATION_MARKER = b"--- rotated (audit log too big) ---\n"
MAX_FIELD_CHARS = 160         # клиентское поле длиннее - хвост не нужен журналу


def _clean(value) -> str:
    """Поле журнала одной строкой: без ANSI, переводов строк и мусорных знаков.

    Метод/цель/заметка приходят из запроса (неаутентифицированный клиент тоже
    пишет в журнал), поэтому поле не может ни подделать строку журнала
    переводом строки, ни раздуть файл килобайтами.
    """
    text = clean_text(value)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return " ".join(text.split())[:MAX_FIELD_CHARS]


class Audit:
    """Одна строка на обращение; ошибки записи не поднимаем (журнал не валит сервер)."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else serve_audit_path()
        self._lock = threading.Lock()

    def rotate(self) -> None:
        """Обрезать хвост, если журнал разросся (старт сервера/запись)."""
        rotate_tail(self._path, max_bytes=MAX_AUDIT_BYTES,
                    keep_bytes=KEEP_AUDIT_BYTES,
                    marker=ROTATION_MARKER)

    def _rotate_if_big(self) -> None:
        """Ротация при записи: журнал не растёт безгранично между стартами.

        Писать в него может и клиент без ключа (отказ 401/403), поэтому
        «обрежем при следующем старте» оставляло бы файл расти от чужого
        трафика до перезапуска.
        """
        try:
            size = self._path.stat().st_size
        except OSError:
            return
        if size > MAX_AUDIT_BYTES:
            self.rotate()

    def record(self, method: str, code: int, addr: str,
               key_label: str = "", scope: str = "", note: str = "") -> None:
        parts = [f"ключ {_clean(key_label) or 'не привязан'}",
                 f"метод {_clean(method) or '-'}", f"код {int(code)}"]
        if scope:
            parts.append(f"право {_clean(scope)}")
        if note:
            parts.append(_clean(note))
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] " + \
               " ".join(parts) + f" | клиент {_clean(addr) or '-'}"
        try:
            with self._lock:
                self._rotate_if_big()
                with open(self._path, "a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except OSError:
            pass

    def tail(self, limit: int = 40) -> list[str]:
        """Хвост журнала для карточки diagnostics (без токенов и путей)."""
        try:
            with open(self._path, "rb") as handle:
                data = handle.read()
        except OSError:
            return []
        lines = data.decode("utf-8", errors="replace").splitlines()
        return lines[-limit:]
