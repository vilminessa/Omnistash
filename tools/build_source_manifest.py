"""Сборка SOURCE-MANIFEST.json - SPDX-подобной описи сторонних компонентов.

Карта `licenses/manifest.json` - это карта текстов лицензий, а не SBOM: она не
называет pip- и Dart-зависимости. Этот инструмент собирает из четырёх
источников репозитория плоский список компонентов (имя, версия, лицензия,
источник, путь):

    licenses/manifest.json   - компоненты, чьи тексты лицензий уезжают в пакет
    requirements.txt         - прямые pip-зависимости (диапазоны, не пины)
    ui_flutter/pubspec.lock  - Dart-пакеты окна (точные версии из lock)
    version.py               - версия самого Omnistash

    python tools/build_source_manifest.py             # release_pack/SOURCE-MANIFEST.json
    python tools/build_source_manifest.py --check     # сверить, не писать
    python tools/build_source_manifest.py --out Путь  # другая цель

Из сети ничего не скачивается. Версии pip-пакетов - диапазоны
`requirements.txt`, а не пин: состав exe сверяется по TOC
(`tools/check_exe_contents.py`), а не по этой описи. Лицензия, которой нет в
карте текстов, честно называется NOASSERTION (значение SPDX для
«не проверено»), а не выдумывается.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "release_pack"
OUT_NAME = "SOURCE-MANIFEST.json"
OUT = DIST / OUT_NAME
CARD = "licenses/manifest.json"
REQUIREMENTS = "requirements.txt"
PUBSPEC_LOCK = "ui_flutter/pubspec.lock"
VERSION = "version.py"
NOASSERTION = "NOASSERTION"
# Имя pip-пакета -> имя компонента в карте текстов, когда они расходятся.
PIP_TO_CARD = {"pyinstaller": "PyInstaller"}


def read(name: str) -> str:
    target = ROOT / name
    if not target.is_file():
        raise ValueError(f"файл описи не найден ({name}): SOURCE-MANIFEST не собирается")
    return target.read_text(encoding="utf-8")


def project_version() -> str:
    """Версия из version.py - единственной правды (app.__version__)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    namespace: dict = {}
    exec(compile(read(VERSION), VERSION, "exec"), namespace)  # noqa: S102
    value = namespace.get("__version__")
    if not value:
        raise ValueError(f"{VERSION} не экспортирует __version__")
    return str(value)


def card_components(card: dict) -> list[dict]:
    """Компоненты карты текстов лицензий с путями к их текстам."""
    records = []
    for entry in card.get("entries") or []:
        files = [str(item.get("path") or "") for item in entry.get("files") or []]
        source = entry.get("source") or {}
        records.append({
            "name": str(entry.get("component") or ""),
            "version": str(entry.get("version") or "не пинится"),
            "license": str(entry.get("license") or NOASSERTION),
            "source": str(source.get("detail") or source.get("kind") or ""),
            "path": files[0] if files else "",
            "paths": files,
            "origin": CARD,
        })
    return records


def parse_requirements(text: str) -> list[dict]:
    """Прямые pip-зависимости: имя и диапазон (это не пин)."""
    records = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.match(r"([A-Za-z0-9_.-]+)(\[[^\]]*\])?\s*(.*)$", line)
        if not match:
            continue
        name = match.group(1)
        spec = match.group(3).strip()
        records.append({
            "name": name,
            "version": spec or "не пинится",
            "license": NOASSERTION,
            "source": REQUIREMENTS,
            "path": REQUIREMENTS,
            "origin": REQUIREMENTS,
        })
    return records


def parse_pubspec_lock(text: str) -> list[dict]:
    """Пакеты из pubspec.lock: имя, версия и источник (pub.dev или path).

    Разбирается только нужное подмножество формата pub (packages: имя ->
    dependency/description/source/version): без YAML-зависимости и без
    внешних библиотек. Незнакомые ключи пропускаются, а не угадываются.
    """
    records: list[dict] = []
    section = ""
    current: dict | None = None
    in_description = False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if indent == 0:
            section = line.rstrip(":")
            current = None
            continue
        if section != "packages":
            continue
        if indent == 2 and line.endswith(":"):
            current = {"name": line[:-1], "description": {}}
            records.append(current)
            in_description = False
        elif current is not None and indent == 4:
            key, _, value = line.partition(":")
            value = value.strip().strip('"')
            if key == "description":
                in_description = True
            elif key in ("dependency", "source", "version"):
                current[key] = value
                in_description = False
            else:
                in_description = False
        elif current is not None and in_description and indent >= 6:
            key, _, value = line.partition(":")
            current["description"][key.strip()] = value.strip().strip('"')
    out = []
    for item in records:
        desc = item.get("description") or {}
        source = desc.get("url") or (f"path: {desc['path']}" if desc.get("path") else
                                    item.get("source") or PUBSPEC_LOCK)
        out.append({
            "name": item["name"],
            "version": item.get("version") or "не пинится",
            "license": NOASSERTION,
            "source": source,
            "path": PUBSPEC_LOCK,
            "origin": PUBSPEC_LOCK,
        })
    return out


def manifest() -> dict:
    """Опись целиком: проект, карта текстов, pip- и Dart-компоненты."""
    card = json.loads(read(CARD))
    carded = card_components(card)
    by_name = {record["name"].lower(): record for record in carded}

    project = {
        "name": "Omnistash",
        "version": project_version(),
        "license": "GPL-3.0-or-later",
        "source": "https://github.com/vilminessa/Omnistash",
        "path": VERSION,
    }

    pip = parse_requirements(read(REQUIREMENTS))
    extra_pip: list[dict] = []
    for record in pip:
        key = PIP_TO_CARD.get(record["name"].lower(), record["name"]).lower()
        match = by_name.get(key)
        if match:
            # Диапазон requirements.txt не пин: он дописывается к записи карты
            # отдельным полем, а не выдаётся за точную версию.
            match.setdefault("requirements", []).append(record["version"])
        else:
            extra_pip.append(record)

    dart = parse_pubspec_lock(read(PUBSPEC_LOCK))
    for record in dart:
        match = by_name.get(record["name"].lower())
        if match:
            record["license"] = match["license"]
            record["licensePath"] = match["path"]

    def order(records: list[dict]) -> list[dict]:
        return sorted(records, key=lambda item: item["name"].lower())

    components = order(carded) + order(extra_pip) + order(dart)
    return {
        "tool": "tools/build_source_manifest.py",
        "format": "SPDX-like JSON (не SPDX-документ)",
        "note": ("Собрано из файлов репозитория, из сети ничего не скачивается. "
                 "Версии pip-пакетов - диапазоны requirements.txt, а не пины; "
                 "состав exe сверяется по TOC (tools/check_exe_contents.py). "
                 "NOASSERTION - лицензия не проверена, а не выдумана."),
        "project": project,
        "components": components,
    }


def render(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def check(target: Path) -> list[str]:
    """Сверка файла с собранной описью: расхождение называется, не молчится."""
    if not target.is_file():
        return [f"{target} нет - опись не собрана"]
    expected = render(manifest())
    actual = target.read_text(encoding="utf-8")
    if actual != expected:
        return [f"{target} расходится с собранной описью - пересоберите "
                "python tools/build_source_manifest.py"]
    return []


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    args = parser.parse_args(argv)
    if args.help:
        print(__doc__)
        return 0
    target = Path(args.out)
    try:
        if args.check:
            errors = check(target)
            if errors:
                for line in errors:
                    print(f"отказ: {line}", file=sys.stderr)
                return 1
            print(f"опись проверена: {target} совпадает с собранной")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render(manifest()), encoding="utf-8", newline="\n")
    except ValueError as exc:
        print(f"отказ: {exc}", file=sys.stderr)
        return 1
    print(f"собрано: {target} (компонентов "
          f"{len(json.loads(target.read_text(encoding='utf-8'))['components'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
