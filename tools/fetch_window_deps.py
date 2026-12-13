r"""Скачать и распаковать опубликованный бандл зависимостей окна по пину.

Окно (ui_flutter) линкуется с libmpv и грузит его MinGW-замыкание. Сам бандл
(libmpv-2.dll, mpv.lib, include/mpv, runtime DLL, юр-тексты) в репозитории не
лежит: он публикуется отдельным артефактом и закрепляется в
tools/mpv_bundle_pin.json (url, sha256 и размер архива).

    python tools/fetch_window_deps.py                     # в build/mpv-bundle
    python tools/fetch_window_deps.py --dir DIR           # распаковать в DIR
    python tools/fetch_window_deps.py --env-file FILE     # дописать MPV_ROOT/MSYS2_CLANG64_BIN
    python tools/fetch_window_deps.py --check             # офлайн: только пин

Архив сверяется с пином по размеру и sha256 ДО распаковки, распаковка не
выпускает пути за пределы --dir (zip-slip), а содержимое проверяется против
пина (stripped libmpv и число runtime DLL). Пока url в пине - заглушка
<publish-url>, скачивание и --check отказывают по имени: артефакт ещё не
опубликован, и «собралось без окна» молча не бывает.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
PIN_FILE = ROOT / "tools" / "mpv_bundle_pin.json"
DEFAULT_DIR = ROOT / "build" / "mpv-bundle"
SCHEMA = 1
PLACEHOLDER_URL = "<publish-url>"
MPV_DLL_NAME = "libmpv-2.dll"
RUNTIME_DIR = "runtime"
MPV_ENV = "MPV_ROOT"
MSYS2_ENV = "MSYS2_CLANG64_BIN"
CHUNK = 1 << 20

# Раннер Windows отдаёт cp1252, а сообщения проекта русские: без этого
# собственный print() уронил бы сборку (тот же приём, что в provision_window_deps).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        pass


class FetchError(Exception):
    """Отказ с причиной: молча распакованного бандла не бывает."""


@dataclass(frozen=True)
class Pin:
    url: str
    sha256: str
    bytes: int
    libmpv_sha256: str
    runtime_dlls: int


@dataclass
class Report:
    code: int = 0
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_pin(path: Path = PIN_FILE) -> Pin:
    """Прочитать пин; заглушка url - названный отказ, а не попытка скачать."""
    if not path.is_file():
        raise FetchError(
            f"нет пина {path} - бандл ещё не закреплён; соберите его и впишите "
            "url, sha256 и размер")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FetchError(f"{path}: пин не читается ({exc})") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise FetchError(
            f"{path}: схема {data.get('schema') if isinstance(data, dict) else data!r}, "
            f"ожидалась {SCHEMA}")
    try:
        pin = Pin(url=str(data["url"]), sha256=str(data["sha256"]),
                  bytes=int(data["bytes"]),
                  libmpv_sha256=str(data["libmpv_sha256"]),
                  runtime_dlls=int(data["runtime_dlls"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise FetchError(
            f"{path}: запись без url/sha256/bytes/libmpv_sha256/runtime_dlls "
            f"({exc})") from exc
    if pin.url == PLACEHOLDER_URL or not pin.url.startswith(("https://", "http://")):
        raise FetchError(
            f"{path}: url {pin.url!r} - заглушка: бандл ещё не опубликован; "
            "впишите адрес артефакта после публикации")
    if len(pin.sha256) != 64 or len(pin.libmpv_sha256) != 64:
        raise FetchError(f"{path}: sha256 архива и libmpv - по 64 hex-символа")
    if pin.bytes <= 0 or pin.runtime_dlls <= 0:
        raise FetchError(f"{path}: bytes и runtime_dlls обязаны быть больше нуля")
    return pin


def download(url: str, dest: Path) -> None:
    """Скачать url в dest через .part: недокачанный файл не станет архивом."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with urlopen(url) as response, open(part, "wb") as handle:
            for chunk in iter(lambda: response.read(CHUNK), b""):
                handle.write(chunk)
        os.replace(part, dest)
    except (OSError, HTTPException) as exc:
        part.unlink(missing_ok=True)
        raise FetchError(f"скачивание {url} отказ: {exc}") from exc


def verify(path: Path, pin: Pin) -> None:
    """Размер, затем sha256: обрезанный и подменённый архив называются."""
    size = path.stat().st_size
    if size != pin.bytes:
        raise FetchError(
            f"{path.name}: размер {size} байт, пин {pin.bytes} - архив обрезан "
            "или подменён")
    actual = sha256_file(path)
    if actual != pin.sha256:
        raise FetchError(
            f"{path.name}: sha256 {actual}, пин {pin.sha256} - байт подменён")


def _parts(name: str) -> list[str]:
    """Сегменты имени записи zip; абсолютный путь и .. - отказ (zip-slip)."""
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[a-zA-Z]:", normalized):
        raise FetchError(f"zip-slip: {name!r} - абсолютный путь")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise FetchError(f"zip-slip: {name!r} выходит за каталог распаковки")
    return parts


def _safe_target(root: Path, name: str) -> Path:
    """Путь распаковки внутри root: проверка сегментов и вложенности."""
    target = root.joinpath(*_parts(name))
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise FetchError(f"zip-slip: {name!r} выходит за {root}") from exc
    return target


def inspect_archive(zip_path: Path, pin: Pin) -> list[zipfile.ZipInfo]:
    """Имена и содержимое архива против пина - до записи хоть одного файла."""
    try:
        pack = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise FetchError(f"{zip_path.name}: не zip-архив ({exc})") from exc
    with pack:
        entries = [info for info in pack.infolist() if not info.is_dir()]
        for info in entries:
            _parts(info.filename)
        names = [info.filename for info in entries]
        if MPV_DLL_NAME not in names:
            raise FetchError(
                f"{zip_path.name}: в архиве нет {MPV_DLL_NAME} - это не бандл окна")
        runtime = [name for name in names
                   if name.startswith(RUNTIME_DIR + "/")
                   and name.lower().endswith(".dll")]
        if len(runtime) != pin.runtime_dlls:
            raise FetchError(
                f"{zip_path.name}: runtime DLL {len(runtime)}, пин "
                f"{pin.runtime_dlls} - состав бандла разошёлся с пином")
        with pack.open(MPV_DLL_NAME) as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        if digest != pin.libmpv_sha256:
            raise FetchError(
                f"{zip_path.name}: sha256 {MPV_DLL_NAME} {digest}, пин "
                f"{pin.libmpv_sha256} - в бандле не та сборка libmpv")
        return entries


def extract(zip_path: Path, target: Path, pin: Pin) -> int:
    """Распаковать архив в target: сначала проверка всех путей, потом запись."""
    entries = inspect_archive(zip_path, pin)
    target.mkdir(parents=True, exist_ok=True)
    written = 0
    with zipfile.ZipFile(zip_path) as pack:
        for info in entries:
            dest = _safe_target(target, info.filename)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with pack.open(info) as source, open(dest, "wb") as handle:
                shutil.copyfileobj(source, handle)
            written += 1
    return written


def append_env(path: Path, root: Path) -> list[str]:
    """Дописать окружение сборки в env-файл (формат GITHUB_ENV: NAME=value)."""
    lines = [f"{MPV_ENV}={root}", f"{MSYS2_ENV}={root / RUNTIME_DIR}"]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            for line in lines:
                handle.write(line + "\n")
    except OSError as exc:
        raise FetchError(f"{path}: env-файл не записывается ({exc})") from exc
    return lines


def check(pin_path: Path = PIN_FILE) -> Report:
    """Офлайн: только пин - url опубликован, sha256 и размер заданы."""
    pin = load_pin(pin_path)
    return Report(lines=[
        f"пин: {pin_path}",
        f"url: {pin.url}",
        f"архив: {pin.bytes} байт, sha256 {pin.sha256}",
        f"libmpv: sha256 {pin.libmpv_sha256}",
        f"runtime DLL: {pin.runtime_dlls}",
    ])


def fetch(pin_path: Path = PIN_FILE, target: Path = DEFAULT_DIR,
          env_file: Path | None = None) -> Report:
    pin = load_pin(pin_path)
    archive = target.parent / f"{target.name}.zip"
    if archive.is_file():
        try:
            verify(archive, pin)
        except FetchError:
            archive.unlink()
    if not archive.is_file():
        download(pin.url, archive)
        verify(archive, pin)
    written = extract(archive, target, pin)
    report = Report(lines=[
        f"бандл: {archive} ({pin.bytes} байт, sha256 {pin.sha256})",
        f"распаковано: {written} файлов в {target}",
    ])
    if env_file is not None:
        lines = append_env(env_file, target)
        report.lines += [f"env: {line}" for line in lines]
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Скачать и распаковать бандл зависимостей окна по пину.")
    parser.add_argument("--check", action="store_true",
                        help="офлайн: проверить только tools/mpv_bundle_pin.json")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR,
                        help=f"куда распаковать (по умолчанию {DEFAULT_DIR})")
    parser.add_argument("--env-file", type=Path, default=None,
                        help=f"дописать {MPV_ENV} и {MSYS2_ENV} в env-файл")
    args = parser.parse_args(argv)
    if args.check and (args.env_file is not None
                       or args.dir != DEFAULT_DIR):
        print("отказ: --check не сочетается с --dir/--env-file: он читает "
              "только пин", file=sys.stderr)
        return 1
    try:
        if args.check:
            report = check()
        else:
            report = fetch(target=args.dir, env_file=args.env_file)
    except FetchError as exc:
        print(f"отказ: {exc}", file=sys.stderr)
        return 1
    for line in report.lines:
        print(line)
    for line in report.errors:
        print(f"отказ: {line}", file=sys.stderr)
    return report.code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
