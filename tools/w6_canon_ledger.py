r"""Леджер канона ui_src: таблица судьбы каждой группы проверок.

Удаление `ui_src/app.js` и `ui_src/index.html` снимает канон, на который
ссылаются mirror-страж (`tools/check_flutter_mirror.py`, десятки групп
`*_problems`) и тест-модули окна. Таблица `docs/W6-CANON-LEDGER.md` называет
судьбу каждой группы: `retarget` (проверка переписана на тест), `fixture`
(снимок канона), `widget` (widget-тест Flutter) или `retire` (снята осознанно,
с причиной и подписью волны). `pending` - решение ещё не принято и допустим
только пока канон на месте.

    python tools/w6_canon_ledger.py --check    # отказ называет строку и причину
    python tools/w6_canon_ledger.py --report   # сводка до/после удаления канона

Проверки:
  * пока существует `ui_src/app.js`: каждый якорь `app.js:<строка>` (и
    `index.html:<строка>`) попадает в файл, каждая группа `*_problems`
    покрыта ровно одной строкой `G-<имя>`, каждый тест-модуль, читающий
    `app.js`/`index.html`, назван строкой `T-<модуль>`;
  * после удаления `app.js`: у каждой строки решение принято; `retarget` и
    `widget` называют существующий тест (`tests/` или `ui_flutter/test/`),
    `fixture` - существующий ключ JSON, `retire` - причину с подписью волны и
    замену «нет»;
  * счётчик `retire` в шапке равен числу retire-строк: поднять его можно
    только вместе с решением по строке, а не чтобы закрыть проверку.
"""

from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "W6-CANON-LEDGER.md"

FATES = ("pending", "retarget", "fixture", "widget", "retire")
NO_REPLACEMENT = ("", "нет", "-", "—")
HEADER_RETIRE = re.compile(r"retire:\s*(\d+)", re.IGNORECASE)
ANCHOR = re.compile(r"(app\.js|index\.html):(\d+)")
CANON_REF = re.compile(r"(app\.js|index\.html)(?![:\w])")
WAVE = re.compile(r"\bW\d")
SEPARATOR = re.compile(r":?-{3,}:?")


class Row:
    """Строка таблицы леджера: id, что проверяет, якорь, судьба, замена, причина."""

    def __init__(self, number: int, cells: list[str]) -> None:
        self.number = number
        self.id, self.what, self.anchor, self.fate, self.replacement, self.reason = cells

    def __repr__(self) -> str:  # pragma: no cover - только для отладки
        return f"Row({self.number}, {self.id!r}, {self.fate!r})"


class Context:
    """Пути проверки; тесты подменяют леджер и состояние канона.

    `canon` - True/False, чтобы упражнять «после удаления» без удаления
    файлов; None - определяется по ui_src/app.js.
    """

    def __init__(self, root: pathlib.Path | str = ROOT,
                 ledger: pathlib.Path | str | None = None,
                 canon: bool | None = None) -> None:
        self.root = pathlib.Path(root)
        self.ledger = (pathlib.Path(ledger) if ledger is not None
                       else self.root / "docs" / "W6-CANON-LEDGER.md")
        self.mirror = self.root / "tools" / "check_flutter_mirror.py"
        self.app_js = self.root / "ui_src" / "app.js"
        self.index_html = self.root / "ui_src" / "index.html"
        self.tests = self.root / "tests"
        self.flutter_tests = self.root / "ui_flutter" / "test"
        self.canon = self.app_js.is_file() if canon is None else bool(canon)

    def fixture_files(self) -> list[pathlib.Path]:
        """JSON-источники fixture-ключей: docs/, tests/fixtures/w6_canon/, tests/canon/."""
        files: list[pathlib.Path] = []
        explicit = self.root / "docs" / "w6_canon_fixtures.json"
        if explicit.is_file():
            files.append(explicit)
        for base in (self.tests / "fixtures" / "w6_canon", self.tests / "canon"):
            if base.is_dir():
                files.extend(sorted(base.rglob("*.json")))
        return files


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def parse(text: str) -> tuple[int | None, list[Row], list[str]]:
    """Шапка (счётчик retire), строки таблицы и отказы разбора."""
    header: int | None = None
    rows: list[Row] = []
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        in_table = stripped.startswith("|") and stripped.endswith("|")
        if header is None and not in_table:
            match = HEADER_RETIRE.search(line)
            if match:
                header = int(match.group(1))
        if not in_table:
            continue
        cells = _cells(stripped)
        if not cells or cells[0].lower() == "id":
            continue
        if all(SEPARATOR.fullmatch(cell) for cell in cells if cell):
            continue
        if len(cells) != 6:
            problems.append(f"строка {number}: в таблице {len(cells)} колонок, нужно 6 "
                            "(id | что проверяет | якорь | судьба | замена | причина)")
            continue
        rows.append(Row(number, cells))
    if header is None:
        problems.append("шапка не называет счётчик retire (ожидается «Счётчик retire: N»)")
    return header, rows, problems


def mirror_groups(path: pathlib.Path) -> list[str]:
    """Имена групп `*_problems`, объявленных в mirror-страже (AST, без импорта)."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    return [node.name for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name.endswith("_problems")]


def canon_test_modules(tests: pathlib.Path) -> list[str]:
    """Тест-модули tests/, читающие app.js или index.html."""
    if not tests.is_dir():
        return []
    return sorted(path.stem for path in tests.glob("*.py")
                  if CANON_REF.search(path.read_text(encoding="utf-8-sig", errors="replace")))


def _row_problems(rows: list[Row]) -> list[str]:
    problems: list[str] = []
    seen: dict[str, int] = {}
    for row in rows:
        if row.fate not in FATES:
            problems.append(f"строка {row.number} ({row.id}): неизвестная судьба "
                            f"{row.fate!r} - допустимы {', '.join(FATES)}")
        if row.id in seen:
            problems.append(f"строка {row.number}: id {row.id} повторён "
                            f"(первая строка - {seen[row.id]})")
        else:
            seen[row.id] = row.number
    return problems


def _counter_problems(header: int, rows: list[Row]) -> list[str]:
    retired = sum(1 for row in rows if row.fate == "retire")
    if header == retired:
        return []
    if header > retired:
        return [f"счётчик retire в шапке ({header}) больше retire-строк ({retired}) - "
                "рост без решения: счётчик поднимается только вместе с retire-строкой"]
    return [f"счётчик retire в шапке ({header}) меньше retire-строк ({retired}) - "
            "шапка отстала от таблицы"]


def _anchor_problems(ctx: Context, rows: list[Row]) -> list[str]:
    problems: list[str] = []
    files = {"app.js": ctx.app_js, "index.html": ctx.index_html}
    counts: dict[str, int | None] = {}
    for row in rows:
        for match in ANCHOR.finditer(row.anchor):
            name, number = match.group(1), int(match.group(2))
            if name not in counts:
                path = files[name]
                counts[name] = (len(path.read_text(encoding="utf-8", errors="replace").splitlines())
                                if path.is_file() else None)
            count = counts[name]
            if count is None:
                problems.append(f"строка {row.number}: якорь {match.group(0)}, "
                                f"а ui_src/{name} не существует")
            elif not 1 <= number <= count:
                problems.append(f"строка {row.number}: якорь {match.group(0)} не найден "
                                f"в ui_src/{name} ({count} строк)")
    return problems


def _pre_problems(ctx: Context, rows: list[Row]) -> list[str]:
    """Канон на месте: якоря, группы и тест-модули покрыты."""
    problems: list[str] = []
    if ctx.mirror.is_file():
        defined = set(mirror_groups(ctx.mirror))
    else:
        defined = set()
        problems.append(f"нет {ctx.mirror} - список групп проверок неизвестен")
    covered: dict[str, list[Row]] = {}
    for row in rows:
        if not row.id.startswith("G-"):
            continue
        name = row.id[2:]
        if name not in defined:
            problems.append(f"строка {row.number}: неизвестная группа {name!r} - "
                            "в tools/check_flutter_mirror.py нет такой *_problems")
        covered.setdefault(name, []).append(row)
    for name in sorted(defined):
        found = covered.get(name, [])
        if not found:
            problems.append(f"группа {name}_problems не покрыта ни одной строкой леджера")
        elif len(found) > 1:
            problems.append(f"группа {name}_problems покрыта {len(found)} строками "
                            f"({', '.join(str(row.number) for row in found)}) - нужна ровно одна")

    modules = canon_test_modules(ctx.tests)
    test_rows: dict[str, list[Row]] = {}
    for row in rows:
        if not row.id.startswith("T-"):
            continue
        stem = row.id[2:]
        test_rows.setdefault(stem, []).append(row)
        if not (ctx.tests / f"{stem}.py").is_file():
            problems.append(f"строка {row.number}: тест-модуль tests/{stem}.py не существует")
    for stem in modules:
        found = test_rows.get(stem, [])
        if not found:
            problems.append(f"tests/{stem}.py читает app.js/index.html, "
                            "но не назван в леджере")
        elif len(found) > 1:
            problems.append(f"tests/{stem}.py покрыт {len(found)} строками - нужна ровно одна")

    problems += _anchor_problems(ctx, rows)
    return problems


def _retire_problems(row: Row) -> list[str]:
    problems: list[str] = []
    if row.replacement.strip().lower() not in NO_REPLACEMENT:
        problems.append(f"строка {row.number} ({row.id}): retire снимает проверку - "
                        f"замена обязана быть «нет», а стоит {row.replacement!r}")
    reason = row.reason.strip()
    if not reason or reason.lower() == "к решению":
        problems.append(f"строка {row.number} ({row.id}): retire без причины - "
                        "назови, что заменило проверку")
    elif not WAVE.search(reason):
        problems.append(f"строка {row.number} ({row.id}): retire без подписи волны - "
                        "причина обязана назвать W-волну решения")
    return problems


def _find_test(ctx: Context, name: str, roots: list[pathlib.Path]) -> str | None:
    """Путь теста по имени `файл.py` или `файл.py::Класс.метод`, иначе None."""
    file_part, _, selector = name.partition("::")
    file_part = pathlib.PurePath(file_part.strip()).name
    if not file_part:
        return None
    if not file_part.endswith(".py"):
        file_part += ".py"
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob(file_part):
            if not path.is_file():
                continue
            if selector:
                text = path.read_text(encoding="utf-8", errors="replace")
                parts = [part for chunk in selector.split("::")
                         for part in chunk.split(".") if part]
                if any(part not in text for part in parts):
                    continue
            return str(path.relative_to(ctx.root))
    return None


def _test_replacement_problems(ctx: Context, row: Row) -> list[str]:
    if row.replacement.strip().lower() in NO_REPLACEMENT:
        return [f"строка {row.number} ({row.id}): {row.fate} без замены - "
                "назови имя теста"]
    roots = ([ctx.flutter_tests] if row.fate == "widget"
             else [ctx.tests, ctx.flutter_tests])
    found = _find_test(ctx, row.replacement, roots)
    if found is not None:
        return []
    where = "ui_flutter/test/" if row.fate == "widget" else "tests/ и ui_flutter/test/"
    return [f"строка {row.number} ({row.id}): замена {row.replacement!r} не существует "
            f"в {where}"]


def _fixture_keys(ctx: Context) -> tuple[set[str], list[str]]:
    keys: set[str] = set()
    problems: list[str] = []

    def walk(node: object, prefix: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                path = f"{prefix}.{key}" if prefix else str(key)
                keys.add(str(key))
                keys.add(path)
                walk(value, path)
        elif isinstance(node, list):
            for item in node:
                walk(item, prefix)

    for path in ctx.fixture_files():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            problems.append(f"fixture {path.relative_to(ctx.root)} не читается: {error}")
            continue
        walk(data, "")
    return keys, problems


def _fixture_problems(ctx: Context, row: Row) -> list[str]:
    if row.replacement.strip().lower() in NO_REPLACEMENT:
        return [f"строка {row.number} ({row.id}): fixture без ключа - назови ключ JSON"]
    keys, problems = _fixture_keys(ctx)
    if not ctx.fixture_files():
        problems.append(f"строка {row.number} ({row.id}): fixture {row.replacement!r}, "
                        "а JSON-источников нет (docs/w6_canon_fixtures.json или "
                        "tests/fixtures/w6_canon/*.json)")
    elif row.replacement not in keys:
        problems.append(f"строка {row.number} ({row.id}): ключ fixture "
                        f"{row.replacement!r} не найден в JSON")
    return problems


def _post_row_problems(ctx: Context, row: Row) -> list[str]:
    """Судьба строки после удаления канона."""
    if row.fate == "pending":
        return [f"строка {row.number} ({row.id}): канон удалён, а решение не принято "
                "(pending) - выбери retarget, fixture, widget или retire"]
    if row.fate == "retire":
        return _retire_problems(row)
    if row.fate in ("retarget", "widget"):
        return _test_replacement_problems(ctx, row)
    if row.fate == "fixture":
        return _fixture_problems(ctx, row)
    return []


def _post_problems(ctx: Context, rows: list[Row]) -> list[str]:
    problems: list[str] = []
    for row in rows:
        problems += _post_row_problems(ctx, row)
    return problems


def check(ctx: Context | None = None) -> list[str]:
    """Все отказы леджера; пустой список - таблица сходится."""
    ctx = ctx or Context()
    if not ctx.ledger.is_file():
        return [f"леджер не найден: {ctx.ledger}"]
    header, rows, problems = parse(ctx.ledger.read_text(encoding="utf-8"))
    problems += _row_problems(rows)
    if header is not None:
        problems += _counter_problems(header, rows)
    if ctx.canon:
        problems += _pre_problems(ctx, rows)
    else:
        problems += _post_problems(ctx, rows)
    return problems


def report(ctx: Context | None = None) -> str:
    """Сводка «до/после»: строки, судьбы, счётчик и готовность к удалению канона."""
    ctx = ctx or Context()
    if not ctx.ledger.is_file():
        return f"леджер не найден: {ctx.ledger}"
    header, rows, _ = parse(ctx.ledger.read_text(encoding="utf-8"))
    groups = sum(1 for row in rows if row.id.startswith("G-"))
    tests = sum(1 for row in rows if row.id.startswith("T-"))
    by_fate = {fate: sum(1 for row in rows if row.fate == fate) for fate in FATES}
    unresolved = [row for row in rows if _post_row_problems(ctx, row)]
    lines = [
        f"леджер: {ctx.ledger}",
        f"канон: {'ui_src/app.js на месте' if ctx.canon else 'ui_src/app.js удалён'}",
        f"строк: {len(rows)} (групп {groups}, тест-модулей {tests})",
        "судьбы: " + ", ".join(f"{fate} {count}" for fate, count in by_fate.items()),
        f"retire: шапка {header}, строк {by_fate['retire']}"
        + ("" if header == by_fate["retire"] else " - расходится"),
        f"до удаления: {'проверка якорей и групп доступна' if ctx.canon else 'канон уже удалён'}",
        f"после удаления (прогноз): решено {len(rows) - len(unresolved)} из {len(rows)}, "
        f"не решено {len(unresolved)}",
    ]
    problems = check(ctx)
    lines.append("--check: ok" if not problems else f"--check: {len(problems)} отказ(ов)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Леджер канона ui_src (W6).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="проверить леджер (по умолчанию)")
    mode.add_argument("--report", action="store_true",
                      help="сводка до/после удаления канона")
    args = parser.parse_args(argv)
    ctx = Context()
    if args.report:
        print(report(ctx))
        return 0
    problems = check(ctx)
    if problems:
        print("отказ леджера канона:", file=sys.stderr)
        for problem in problems:
            print("  ", problem, file=sys.stderr)
        return 1
    header, rows, _ = parse(ctx.ledger.read_text(encoding="utf-8"))
    print(f"леджер канона сходится: строк {len(rows)}, retire {header}, канон "
          f"{'на месте' if ctx.canon else 'удалён'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
