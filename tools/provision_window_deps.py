r"""Проверить и подготовить зависимости окна Omnistash по пинам sha256.

Окно (ui_flutter) линкуется с libmpv и грузит его MinGW-зависимости:

  * MPV_ROOT - каталог с libmpv-2.dll, mpv.lib и include/mpv;
  * MSYS2_CLANG64_BIN - каталог MinGW-сборок (libass, libplacebo, zlib
    и их транзитивы).

Каждый файл закреплён sha256 в tools/window_deps.json: подменённая или
обновлённая DLL называется отказом, а не уезжает в установщик молча.

    python tools/provision_window_deps.py --check      # сверить источники с пином
    python tools/provision_window_deps.py --pin        # пересчитать пины (нужен pefile)
    python tools/provision_window_deps.py --copy DIR   # разложить DLL в каталог

Без источника - отказ с именем переменной, а не пропуск: MPV_ROOT (или
--mpv-root) и MSYS2_CLANG64_BIN (или --msys2-bin; по умолчанию
C:\\msys64\\clang64\\bin).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN_FILE = ROOT / "tools" / "window_deps.json"
MPV_DLL_NAME = "libmpv-2.dll"
MPV_ENV = "MPV_ROOT"
MSYS2_ENV = "MSYS2_CLANG64_BIN"
MSYS2_DEFAULT = Path(r"C:\msys64\clang64\bin")
MPV_DEFAULT = ROOT / "vendor" / "choreia" / "mpv"
SOURCES = ("mpv", "msys2")
SCHEMA = 1

# Раннер Windows отдаёт cp1252, а сообщения проекта русские: без этого
# собственный print() уронил бы сборку (тот же приём, что в bundle_window_runtime).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        pass


class ProvisionError(Exception):
    """Отказ с причиной: молча пропущенной зависимости не бывает."""


@dataclass(frozen=True)
class Entry:
    name: str       # имя DLL
    source: str     # "mpv" (MPV_ROOT) или "msys2" (MSYS2_CLANG64_BIN)
    sha256: str


@dataclass
class Report:
    code: int = 0
    lines: list[str] = field(default_factory=list)   # что сделано/найдено
    errors: list[str] = field(default_factory=list)  # отказы с причиной


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_dir(path: Path, origin: str) -> Path:
    if not path.is_dir():
        raise ProvisionError(f"{origin}={path}: каталога нет - источник назван, "
                             "но пуст")
    return path


def resolve_mpv_root(explicit: Path | None = None) -> Path:
    """MPV_ROOT: явный флаг, переменная окружения, затем vendor/choreia/mpv."""
    if explicit is not None:
        return _require_dir(explicit, "--mpv-root")
    override = os.environ.get(MPV_ENV)
    if override:
        return _require_dir(Path(override), MPV_ENV)
    if (MPV_DEFAULT / MPV_DLL_NAME).is_file():
        return MPV_DEFAULT
    raise ProvisionError(
        f"нет источника libmpv: {MPV_ENV} не задан, а {MPV_DEFAULT} пуст; "
        f"задайте {MPV_ENV} (каталог с {MPV_DLL_NAME}, mpv.lib и include/mpv) "
        "или --mpv-root")


def resolve_msys2_bin(explicit: Path | None = None) -> Path:
    """MSYS2 clang64 bin: явный флаг, переменная окружения, затем стандартный путь."""
    if explicit is not None:
        return _require_dir(explicit, "--msys2-bin")
    override = os.environ.get(MSYS2_ENV)
    if override:
        return _require_dir(Path(override), MSYS2_ENV)
    if MSYS2_DEFAULT.is_dir():
        return MSYS2_DEFAULT
    raise ProvisionError(
        f"нет источника MSYS2: {MSYS2_ENV} не задан, а {MSYS2_DEFAULT} не найден; "
        f"задайте {MSYS2_ENV} (каталог MinGW-сборок libass/libplacebo) "
        "или --msys2-bin")


def load_pins(path: Path = PIN_FILE) -> list[Entry]:
    """Прочитать пин: каждая запись - имя, источник и sha256."""
    if not path.is_file():
        raise ProvisionError(
            f"нет пина {path} - пересчитайте: "
            "python tools/provision_window_deps.py --pin")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProvisionError(f"{path}: пин не читается ({exc})") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ProvisionError(
            f"{path}: схема {data.get('schema') if isinstance(data, dict) else data!r}, "
            f"ожидалась {SCHEMA}")
    entries: list[Entry] = []
    seen: set[str] = set()
    for item in data.get("files") or []:
        try:
            entry = Entry(str(item["name"]), str(item["source"]),
                          str(item["sha256"]))
        except (KeyError, TypeError) as exc:
            raise ProvisionError(
                f"{path}: запись без name/source/sha256 ({exc})") from exc
        if entry.source not in SOURCES:
            raise ProvisionError(
                f"{path}: {entry.name}: неизвестный источник {entry.source!r} "
                f"(ожидалось {', '.join(SOURCES)})")
        if len(entry.sha256) != 64:
            raise ProvisionError(
                f"{path}: {entry.name}: sha256 {entry.sha256!r} - не 64 hex-символа")
        if entry.name.lower() in seen:
            raise ProvisionError(f"{path}: {entry.name} записан дважды")
        seen.add(entry.name.lower())
        entries.append(entry)
    if not entries:
        raise ProvisionError(f"{path}: пин пуст - нечего проверять")
    return entries


def _dirs(mpv_root: Path, msys2_bin: Path) -> dict[str, Path]:
    return {"mpv": mpv_root, "msys2": msys2_bin}


def check(mpv_root: Path, msys2_bin: Path, pins: list[Entry]) -> Report:
    """Сверить каждый файл источника с пином; ничего не копируя."""
    report = Report()
    dirs = _dirs(mpv_root, msys2_bin)
    matched = 0
    for entry in pins:
        directory = dirs[entry.source]
        path = directory / entry.name
        if not path.is_file():
            report.errors.append(
                f"{entry.name}: нет в {directory} (источник {entry.source})")
            continue
        actual = sha256_file(path)
        if actual != entry.sha256:
            report.errors.append(
                f"{entry.name}: sha256 не совпал - файл {actual}, "
                f"пин {entry.sha256}")
        else:
            matched += 1
    report.lines.append(f"сверено по пину: {len(pins)} файлов, совпало "
                        f"{matched}, отказов {len(report.errors)}")
    if report.errors:
        report.code = 1
        report.lines.append(
            "источники не совпали с пином: обновите сборку или пересчитайте "
            "пин (--pin)")
    return report


def _load_bundle():
    """Загрузить bundle_window_runtime.py из того же каталога (обход импортов)."""
    import importlib.util

    path = Path(__file__).resolve().with_name("bundle_window_runtime.py")
    spec = importlib.util.spec_from_file_location("bundle_window_runtime", path)
    if spec is None or spec.loader is None:
        raise ProvisionError(f"не загружается {path}: разбор импортов невозможен")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def pin(mpv_root: Path, msys2_bin: Path, system32: Path | None = None,
        pin_path: Path = PIN_FILE, reason: str | None = None) -> Report:
    """Пересчитать пин: libmpv-2.dll и всё несистемное замыкание его импортов.

    reason записывается в комментарий пина: следующий --pin без причины не
    должен выглядеть как «пины всегда были такие».
    """
    bundle = _load_bundle()
    root = mpv_root / MPV_DLL_NAME
    if not root.is_file():
        raise ProvisionError(f"нет {MPV_DLL_NAME} в {mpv_root}: --pin нечего считать")
    closure = bundle.resolve_closure(
        root, [msys2_bin], system32 or bundle.default_system32())
    if closure.missing:
        raise ProvisionError(
            "импорты libmpv не разрешаются - пин был бы неполным:\n  "
            + "\n  ".join(bundle.missing_lines(closure)))
    entries = [Entry(MPV_DLL_NAME, "mpv", sha256_file(root))]
    for item in closure.entries:
        assert item.source is not None
        entries.append(Entry(item.name, "msys2", sha256_file(item.source)))
    comment = ("Пины DLL окна: MPV_ROOT/libmpv-2.dll и несистемное замыкание "
               "MSYS2 clang64. Пересчитать: python tools/provision_window_deps.py --pin")
    if reason:
        comment += f". Причина пересчёта: {reason}"
    data = {
        "schema": SCHEMA,
        "comment": comment,
        "files": [{"name": entry.name, "source": entry.source,
                   "sha256": entry.sha256} for entry in entries],
    }
    try:
        pin_path.parent.mkdir(parents=True, exist_ok=True)
        # newline="\n": пин - переносимый артефакт, CRLF рабочей копии Windows
        # не должен менять его байты при пересчёте.
        pin_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ProvisionError(f"{pin_path}: пин не записывается ({exc})") from exc
    return Report(lines=[
        f"записано: {pin_path} - {len(entries)} файлов "
        f"({len(closure.entries)} DLL замыкания + {MPV_DLL_NAME})"])


def copy(mpv_root: Path, msys2_bin: Path, target: Path,
         pins: list[Entry]) -> Report:
    """Разложить пиновые DLL в каталог, не перетирая чужие файлы.

    Сначала сверяются все источники: при расхождении не копируется ничего -
    половина замыкания хуже его отсутствия.
    """
    verified = check(mpv_root, msys2_bin, pins)
    if verified.code:
        return verified
    if target.exists() and not target.is_dir():
        raise ProvisionError(f"--copy {target}: это файл, а нужен каталог")
    target.mkdir(parents=True, exist_ok=True)
    report = Report()
    dirs = _dirs(mpv_root, msys2_bin)
    copied = kept = 0
    for entry in pins:
        source = dirs[entry.source] / entry.name
        dest = target / entry.name
        if dest.is_file():
            if sha256_file(dest) == entry.sha256:
                kept += 1
                report.lines.append(f"уже на месте: {dest.name}")
            else:
                report.errors.append(
                    f"{entry.name}: в {target} лежит другой файл - не перетираю; "
                    "удалите его сами, если он лишний")
            continue
        shutil.copy2(source, dest)
        copied += 1
        report.lines.append(f"скопировано: {dest.name} <- {source}")
    report.lines.append(f"итог: скопировано {copied}, уже было {kept}, "
                        f"отказов {len(report.errors)}")
    if report.errors:
        report.code = 1
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Проверить и подготовить зависимости окна Omnistash "
                    "по пинам sha256.")
    parser.add_argument("--check", action="store_true",
                        help="сверить источники с tools/window_deps.json")
    parser.add_argument("--pin", action="store_true",
                        help="пересчитать tools/window_deps.json по источникам")
    parser.add_argument("--copy", type=Path, metavar="DIR",
                        help="разложить пиновые DLL в каталог")
    parser.add_argument("--mpv-root", type=Path, default=None,
                        help=f"каталог libmpv (по умолчанию ${MPV_ENV} или "
                             f"{MPV_DEFAULT})")
    parser.add_argument("--msys2-bin", type=Path, default=None,
                        help=f"каталог MinGW DLL (по умолчанию ${MSYS2_ENV} или "
                             f"{MSYS2_DEFAULT})")
    parser.add_argument("--pin-file", type=Path, default=PIN_FILE,
                        help=f"файл пина (по умолчанию {PIN_FILE})")
    parser.add_argument("--system32", type=Path, default=None,
                        help="каталог системных DLL (для --pin; по умолчанию System32)")
    parser.add_argument("--reason", default=None,
                        help="причина пересчёта - пишется в комментарий пина (--pin)")
    args = parser.parse_args(argv)

    modes = [args.check, args.pin, args.copy is not None]
    if sum(modes) != 1:
        print("отказ: выберите один режим: --check, --pin или --copy <dir>",
              file=sys.stderr)
        return 1
    if args.reason and not args.pin:
        print("отказ: --reason относится к --pin: причина нужна пересчёту",
              file=sys.stderr)
        return 1
    try:
        mpv_root = resolve_mpv_root(args.mpv_root)
        msys2_bin = resolve_msys2_bin(args.msys2_bin)
        if args.pin:
            report = pin(mpv_root, msys2_bin, args.system32, args.pin_file,
                         args.reason)
        else:
            pins = load_pins(args.pin_file)
            if args.check:
                report = check(mpv_root, msys2_bin, pins)
            else:
                report = copy(mpv_root, msys2_bin, args.copy, pins)
    except ProvisionError as exc:
        print(f"отказ: {exc}", file=sys.stderr)
        return 1
    for line in report.lines:
        print(line)
    for line in report.errors:
        print(f"отказ: {line}", file=sys.stderr)
    return report.code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
