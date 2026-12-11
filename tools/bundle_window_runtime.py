"""Собрать рядом с окном DLL, без которых libmpv-2.dll не загрузится.

libmpv-2.dll собран в MSYS2/clang64 и сам зависит от MinGW-сборок libass,
libplacebo, zlib и их транзитивных библиотек. CMake плагина Choreia кладёт в
папку окна только сам libmpv-2.dll (`choreia_bundled_libraries`), поэтому на
машине без MSYS2 в PATH загрузчик Windows падает с 0xC0000135
(STATUS_DLL_NOT_FOUND).

Скрипт читает таблицы импорта и отложенного импорта через pefile, обходит
зависимости рекурсивно, отличает системные DLL (есть в Windows System32 или
это API set) от поставляемых MSYS2 и копирует в папку Release ровно замыкание:

    python tools/bundle_window_runtime.py            # скопировать недостающее
    python tools/bundle_window_runtime.py --check    # что положить, ничего не копируя
    python tools/bundle_window_runtime.py --list     # замыкание с импортёрами

Источник несистемных DLL - `C:\\msys64\\clang64\\bin` (или MSYS2_CLANG64_BIN,
или --search-dir). Существующий файл не перетирается: совпадающий по sha256
пропускается, отличающийся называется отказом. Ненайденная DLL - тоже отказ
с именем того, кто её импортирует. DLL в git не попадают: они появляются
только в сборочном каталоге (gitignored).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_DIR = (ROOT / "ui_flutter" / "build" / "windows" / "x64"
               / "runner" / "Release")
MPV_DLL_NAME = "libmpv-2.dll"
MSYS2_ENV = "MSYS2_CLANG64_BIN"
MSYS2_DEFAULT = Path(r"C:\msys64\clang64\bin")
# API set'ы живут в System32 не файлом с таким именем, а виртуально: это система.
API_SET_PREFIXES = ("api-ms-win-", "ext-ms-")

# Раннер Windows отдаёт cp1252, а сообщения проекта русские: без этого
# собственный print() уронил бы сборку (тот же приём, что в build_installer).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        pass


try:
    import pefile
except ImportError:  # скрипт остаётся загружаемым: отказ назван при чтении PE
    pefile = None


class BundleError(Exception):
    """Отказ с причиной: молча пропущенной DLL не бывает."""


@dataclass(frozen=True)
class Dependency:
    name: str                 # имя импортируемой DLL
    source: Path | None       # где найдена (None - не найдена)
    imported_by: str          # кто её импортирует


@dataclass
class Closure:
    entries: list[Dependency] = field(default_factory=list)  # несистемные
    system: list[str] = field(default_factory=list)           # системные
    missing: list[Dependency] = field(default_factory=list)   # не найдены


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


def pe_imports(path: Path) -> list[str]:
    """Имена DLL из таблиц импорта и отложенного импорта, без повторов.

    Порядок таблиц сохраняется: отчёт называет импортёра так, как он записан
    в PE, а не по догадке. pefile читает только заголовки директорий
    (fast_load), поэтому 149 МБ libmpv разбираются без загрузки секций в код.
    """
    if pefile is None:
        raise BundleError("pefile не установлен: разбор импортов невозможен "
                          "(pip install pefile)")
    try:
        pe = pefile.PE(str(path), fast_load=True)
    except pefile.PEFormatError as exc:
        raise BundleError(f"{path.name}: не PE-файл ({exc})") from exc
    try:
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        names: list[str] = []
        for attribute in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for entry in getattr(pe, attribute, None) or []:
                raw = entry.dll
                name = (raw.decode("utf-8", "replace")
                        if isinstance(raw, bytes) else str(raw))
                name = name.replace("\\", "/").rsplit("/", 1)[-1]
                if name and name.lower() not in (item.lower() for item in names):
                    names.append(name)
        return names
    finally:
        pe.close()


def directory_index(directory: Path) -> dict[str, Path]:
    """Файлы каталога по нижнему регистру имени: Windows не различает регистр."""
    if not directory.is_dir():
        return {}
    return {item.name.lower(): item for item in directory.iterdir() if item.is_file()}


def is_system(name: str, system32: dict[str, Path]) -> bool:
    lower = name.lower()
    return lower in system32 or lower.startswith(API_SET_PREFIXES)


def resolve_closure(root: Path, search_dirs: list[Path], system32: Path) -> Closure:
    """Рекурсивно обойти импорты root и отделить систему от поставляемых DLL.

    Имя считается один раз (регистр не важен): повторный импорт той же DLL
    разными библиотеками не размножает отчёт. Системная DLL записывается в
    `system` и не обходится: её состав - часть Windows, а не поставки.
    """
    system_index = directory_index(system32)
    search = [(directory, directory_index(directory)) for directory in search_dirs]
    closure = Closure()
    seen: set[str] = set()
    queued: set[str] = set()
    queue: deque[tuple[Path, str, str]] = deque()

    def enqueue(path: Path, name: str, imported_by: str) -> None:
        lower = name.lower()
        if lower in queued:
            return
        queued.add(lower)
        queue.append((path, name, imported_by))

    enqueue(root, root.name, "(корень)")
    while queue:
        path, name, imported_by = queue.popleft()
        lower = name.lower()
        if lower in seen:
            continue
        seen.add(lower)
        try:
            imports = pe_imports(path)
        except BundleError as exc:
            closure.missing.append(
                Dependency(name, None, f"{imported_by} ({exc})"))
            continue
        for imported in imports:
            key = imported.lower()
            if key in seen or key in queued:
                continue
            if is_system(imported, system_index):
                seen.add(key)
                closure.system.append(imported)
                continue
            found = None
            for _directory, index in search:
                if key in index:
                    found = index[key]
                    break
            if found is None:
                seen.add(key)
                closure.missing.append(Dependency(imported, None, name))
                continue
            closure.entries.append(Dependency(imported, found, name))
            enqueue(found, imported, name)
    return closure


def default_search_dirs() -> list[Path]:
    override = os.environ.get(MSYS2_ENV)
    return [Path(override) if override else MSYS2_DEFAULT]


def default_system32() -> Path:
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"


def find_mpv_dll(release_dir: Path, mpv_dll: Path | None = None,
                 mpv_root: Path | None = None) -> tuple[Path | None, list[Path]]:
    """libmpv-2.dll: явный флаг, затем та, что уедет с окном, затем сборка."""
    candidates: list[Path] = []
    if mpv_dll is not None:
        candidates.append(mpv_dll)
    if mpv_root is not None:
        candidates.append(mpv_root / MPV_DLL_NAME)
    candidates.append(release_dir / MPV_DLL_NAME)
    env_root = os.environ.get("MPV_ROOT")
    if env_root:
        candidates.append(Path(env_root) / MPV_DLL_NAME)
    candidates.append(ROOT / "vendor" / "choreia" / "mpv" / MPV_DLL_NAME)
    for candidate in candidates:
        if candidate.is_file():
            return candidate, candidates
    return None, candidates


def missing_lines(closure: Closure) -> list[str]:
    return [f"{item.name}: не найдена (импортируется {item.imported_by}) - "
            "скопируйте её в каталог поиска или назовите --search-dir"
            for item in closure.missing]


def check(release_dir: Path, search_dirs: list[Path], system32: Path,
          mpv_dll: Path | None = None, mpv_root: Path | None = None) -> Report:
    """Разрешается ли libmpv-2.dll системой или файлами в Release-папке."""
    root, candidates = find_mpv_dll(release_dir, mpv_dll, mpv_root)
    if root is None:
        named = "\n  ".join(str(path) for path in candidates)
        return Report(1, errors=[
            f"{MPV_DLL_NAME} не найдена - нечего разбирать; искала:\n  {named}\n"
            "соберите окно или задайте MPV_ROOT/--mpv-dll"])

    report = Report()
    closure = resolve_closure(root, [*search_dirs, release_dir], system32)
    report.errors += missing_lines(closure)
    release_index = directory_index(release_dir)
    absent: list[Dependency] = []
    if MPV_DLL_NAME.lower() not in release_index:
        absent.append(Dependency(MPV_DLL_NAME, root, "(корень)"))
    absent += [item for item in closure.entries
               if item.name.lower() not in release_index]
    for item in absent:
        report.errors.append(
            f"положить: {item.name} (импортируется {item.imported_by})")
    report.lines.append(
        f"разобрано: {len(closure.entries)} несистемных DLL, "
        f"{len(closure.system)} системных, отсутствует в Release: {len(absent)}")
    if not report.errors:
        report.lines.append(
            f"все импорты {MPV_DLL_NAME} разрешаются системой или файлами "
            f"в {release_dir}")
    else:
        report.code = 1
    return report


def bundle(release_dir: Path, search_dirs: list[Path], system32: Path) -> Report:
    """Скопировать в Release ровно замыкание, не перетирая чужие файлы."""
    if not release_dir.is_dir():
        return Report(1, errors=[
            f"нет папки окна {release_dir}: сначала соберите окно "
            "(flutter build windows --release)"])
    root = release_dir / MPV_DLL_NAME
    if not root.is_file():
        return Report(1, errors=[
            f"нет {MPV_DLL_NAME} в {release_dir}: окно не собрано или CMake не "
            "положил DLL (задайте MPV_ROOT)"])

    report = Report()
    closure = resolve_closure(root, [*search_dirs, release_dir], system32)
    report.errors += missing_lines(closure)
    if report.errors:
        report.code = 1
        return report

    release_index = directory_index(release_dir)
    copied = kept = 0
    for item in closure.entries:
        assert item.source is not None
        existing = release_index.get(item.name.lower())
        if existing is not None:
            if sha256_file(existing) == sha256_file(item.source):
                kept += 1
                report.lines.append(f"уже на месте: {existing.name}")
            else:
                report.errors.append(
                    f"{item.name}: в Release лежит другой файл "
                    f"({existing.name}, sha256 не совпадает) - не перетираю; "
                    "удалите его сами, если он лишний")
            continue
        target = release_dir / item.source.name
        shutil.copy2(item.source, target)
        release_index[target.name.lower()] = target
        copied += 1
        report.lines.append(f"скопировано: {target.name} <- {item.source}")
    report.lines.append(
        f"итог: скопировано {copied}, уже было {kept}, системных "
        f"{len(closure.system)}, отказов {len(report.errors)}")
    if report.errors:
        report.code = 1
    return report


def list_closure(release_dir: Path, search_dirs: list[Path], system32: Path,
                 mpv_dll: Path | None = None,
                 mpv_root: Path | None = None) -> Report:
    """Печать замыкания с импортёрами и путями источника (ничего не копируя)."""
    root, candidates = find_mpv_dll(release_dir, mpv_dll, mpv_root)
    if root is None:
        named = "\n  ".join(str(path) for path in candidates)
        return Report(1, errors=[
            f"{MPV_DLL_NAME} не найдена - нечего разбирать; искала:\n  {named}"])
    closure = resolve_closure(root, [*search_dirs, release_dir], system32)
    report = Report(errors=missing_lines(closure))
    report.lines.append(f"корень: {root}")
    for item in closure.entries:
        report.lines.append(f"{item.name} <- {item.imported_by}  [{item.source}]")
    for name in closure.system:
        report.lines.append(f"{name} - системная (System32/API set), не копируется")
    report.lines.append(
        f"итог: несистемных {len(closure.entries)}, системных "
        f"{len(closure.system)}, не найдено {len(closure.missing)}")
    if report.errors:
        report.code = 1
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Собрать DLL-замыкание libmpv-2.dll рядом с окном Omnistash.")
    parser.add_argument("--check", action="store_true",
                        help="назвать, чего не хватает в Release, ничего не копируя")
    parser.add_argument("--list", dest="list_only", action="store_true",
                        help="напечатать замыкание с импортёрами")
    parser.add_argument("--release-dir", type=Path, default=RELEASE_DIR,
                        help=f"папка окна (по умолчанию {RELEASE_DIR})")
    parser.add_argument("--search-dir", type=Path, action="append",
                        help="где искать несистемные DLL "
                             f"(по умолчанию {MSYS2_DEFAULT} или ${MSYS2_ENV})")
    parser.add_argument("--system32", type=Path, default=None,
                        help="каталог системных DLL (для проверки/тестов)")
    parser.add_argument("--mpv-dll", type=Path, default=None,
                        help="libmpv-2.dll для --check/--list, если её нет в Release")
    parser.add_argument("--mpv-root", type=Path, default=None,
                        help="каталог с libmpv-2.dll (альтернатива --mpv-dll)")
    args = parser.parse_args(argv)
    if args.check and args.list_only:
        print("отказ: --check и --list не сочетаются", file=sys.stderr)
        return 1
    if not (args.check or args.list_only) and (args.mpv_dll or args.mpv_root):
        print("отказ: --mpv-dll/--mpv-root относятся к --check/--list: при сборке "
              "берётся libmpv из Release", file=sys.stderr)
        return 1

    search_dirs = args.search_dir or default_search_dirs()
    system32 = args.system32 or default_system32()
    if args.check:
        report = check(args.release_dir, search_dirs, system32,
                       args.mpv_dll, args.mpv_root)
    elif args.list_only:
        report = list_closure(args.release_dir, search_dirs, system32,
                              args.mpv_dll, args.mpv_root)
    else:
        report = bundle(args.release_dir, search_dirs, system32)
    for line in report.lines:
        print(line)
    for line in report.errors:
        print(f"отказ: {line}", file=sys.stderr)
    return report.code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
