r"""Вписывает версию из тега в рабочее дерево - коммиты с бампом не нужны.

    python tools/stamp_version.py v0.1.5
    python tools/stamp_version.py b0.1.4

Формат тега: [vb]X.Y.Z (максимум четыре компонента - Windows VersionInfo
не принимает больше). Префикс отбрасывается: из b0.1.4 получается 0.1.4.

Пишет __version__ в app/__init__.py (version.py импортирует оттуда же) и
version: в ui_flutter/pubspec.yaml - Flutter передаёт из него
FLUTTER_VERSION_* в Runner.rc, то есть из него берётся VERSIONINFO окна
(omnistash_ui.exe). Четвёртый компонент тега уходит в build-номер pubspec
(+N): pub принимает только major.minor.patch.

Обе записи - байтовой заменой внутри строки: переводы строк и кодировки
не трогаются (ни одного лишнего диффа, если запустить локально). Сначала
проверяются оба файла, потом пишутся: половина стампа не остаётся.

Кто зовёт: beta.yml в джобе build ПЕРЕД сборкой exe и окна - артефакты
уезжают с теговой версией; в git ничего не попадает (рабочее дерево CI
одноразовое). release.yml (v*) версию не вписывает: он сверяет
version.py с тегом. Локально - перед ручной сборкой из тега.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG_RE = re.compile(r"^([vb])(\d+\.\d+\.\d+(?:\.\d+)?)$")

APP_INIT = Path("app") / "__init__.py"
PUBSPEC = Path("ui_flutter") / "pubspec.yaml"
APP_VERSION_RE = rb'__version__\s*=\s*"[^"]*"'
PUBSPEC_VERSION_RE = rb"(?m)^version:[ \t]*([^\s#]+)"


def stamp(tag: str) -> str:
    """Версия из тега; ValueError - формат не распознан."""
    match = TAG_RE.match((tag or "").strip())
    if not match:
        raise ValueError(
            f"тег {tag!r} не распознан: ожидается v0.1.5 или b0.1.4")
    return match.group(2)


def pubspec_version(version: str, current: str = "") -> str:
    """Версия для pubspec: четвёртый компонент тега - это build-номер окна.

    pub принимает major.minor.patch[+build], поэтому из v1.2.3.4 получается
    1.2.3+4 (четыре поля VersionInfo окна сохраняются). Для трёхкомпонентного
    тега build-номер файла остаётся прежним.
    """
    parts = version.split(".")
    if len(parts) == 4:
        return ".".join(parts[:3]) + "+" + parts[3]
    build = current.partition("+")[2]
    return version + ("+" + build if build else "")


def _stamped(raw: bytes, pattern: bytes,
             replacement: bytes) -> tuple[bytes, bool]:
    updated, count = re.subn(pattern, replacement, raw, count=1)
    return updated, bool(count)


def _replace(path: Path, pattern: bytes, replacement: bytes) -> bool:
    """Байтовая замена внутри файла: кодировки и переводы строк не трогаем."""
    raw = path.read_bytes()
    updated, ok = _stamped(raw, pattern, replacement)
    if ok:
        path.write_bytes(updated)
    return ok


def apply(root: Path, version: str) -> list[str]:
    """Вписать версию в app/__init__.py и pubspec.yaml; вернуть строки отчёта.

    ValueError - если хотя бы одного поля нет: тогда не переписывается ни один
    файл (проверка обоих до записи).
    """
    app_init = root / APP_INIT
    pubspec = root / PUBSPEC
    app_raw = app_init.read_bytes()
    pub_raw = pubspec.read_bytes()
    app_new, app_ok = _stamped(
        app_raw, APP_VERSION_RE,
        f'__version__ = "{version}"'.encode("ascii"))
    match = re.search(PUBSPEC_VERSION_RE, pub_raw)
    pub_value = ""
    pub_new = pub_raw
    if match:
        current = match.group(1).decode("ascii", "replace").strip("\"'")
        pub_value = pubspec_version(version, current)
        pub_new = (pub_raw[:match.start()]
                   + f"version: {pub_value}".encode("ascii")
                   + pub_raw[match.end():])
    missing = []
    if not app_ok:
        missing.append(APP_INIT.as_posix())
    if match is None:
        missing.append(PUBSPEC.as_posix())
    if missing:
        raise ValueError("не нашёл версию в " + ", ".join(missing))
    app_init.write_bytes(app_new)
    pubspec.write_bytes(pub_new)
    return [f"app/__init__.py: __version__ = {version}",
            f"ui_flutter/pubspec.yaml: version: {pub_value}"]


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip())
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
    try:
        version = stamp(argv[1])
        lines = apply(ROOT, version)
    except (OSError, ValueError) as exc:
        print(f"ошибка: {exc}")
        return 1
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
