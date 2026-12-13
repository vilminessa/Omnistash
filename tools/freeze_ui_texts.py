r"""Заморозка текстового канона браузерного клиента (ui_src) в fixture.

Браузерный клиент - канон русских текстов окна: подписи, подсказки, тексты
диалогов живут строками в ui_src/app.js и ui_src/index.html. Когда ui_src
удалят (окно Flutter - единственный клиент), тексты пропадут молча, если их
не заморозить заранее. Fixture tests/canon/ui_texts.json держит каждый русский
строковый литерал app.js и каждый русский текстовый узел или значение
атрибута index.html вместе с номером строки и sha256 источника.

    python tools/freeze_ui_texts.py --write    # снять канон с ui_src заново
    python tools/freeze_ui_texts.py --check    # сверить fixture с источниками
    python tools/freeze_ui_texts.py --report   # сколько строк и уникальных

--check, пока источник существует, сверяет sha256 файла и каждую запись
(текст на указанной строке пересчитывается из источника); после удаления
источника остаются только схема fixture, уникальность ключей и отсутствие
пустых значений - канон читаем, даже когда сверять его больше не с чем.
Сети не касается: только чтение файлов (и запись fixture в --write).
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE_REL = pathlib.Path("tests") / "canon" / "ui_texts.json"
SOURCES = ("ui_src/app.js", "ui_src/index.html")

CYRILLIC = re.compile(r"[\u0400-\u04FF]")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class CanonError(Exception):
    """Fixture или источник не годятся: канон нельзя заморозить молча."""


# -- извлечение строк из JS ------------------------------------------------------

# После этих символов `/` - начало регулярного выражения, а не деление.
_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_KEYWORDS = {"return", "typeof", "instanceof", "in", "of", "new",
                   "delete", "void", "throw", "case", "do", "else", "yield",
                   "await"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f",
            "v": "\v", "0": "\0"}


def _decode_escape(text: str, index: int) -> tuple[str, int, int]:
    """Разобрать escape JS-строки: (символ, новый index, съеденных \\n).

    index указывает на обратную косую черту. Неизвестный escape в JS даёт
    сам символ без косой черты - так же и здесь, а не молча теряем текст.
    """
    nxt = text[index + 1]
    if nxt == "\n":                      # перенос строки внутри литерала
        return "", index + 2, 1
    if nxt == "\r" and text.startswith("\r\n", index + 1):
        return "", index + 3, 1
    if nxt in _ESCAPES:
        return _ESCAPES[nxt], index + 2, 0
    if nxt == "x":
        try:
            return chr(int(text[index + 2:index + 4], 16)), index + 4, 0
        except ValueError:
            pass
    if nxt == "u":
        if text.startswith("u{", index + 1):
            end = text.find("}", index + 3)
            if end > 0:
                try:
                    return chr(int(text[index + 3:end], 16)), end + 1, 0
                except ValueError:
                    pass
        else:
            chunk = text[index + 2:index + 6]
            try:
                code = int(chunk, 16)
            except ValueError:
                pass
            else:
                end = index + 6
                # Суррогатная пара: иначе в JSON попал бы одиночный
                # суррогат и --write упал бы на записи (шумно, но поздно).
                if 0xD800 <= code <= 0xDBFF and text.startswith("\\u", end):
                    low_chunk = text[end + 2:end + 6]
                    try:
                        low = int(low_chunk, 16)
                    except ValueError:
                        low = 0
                    if 0xDC00 <= low <= 0xDFFF:
                        return (chr(0x10000 + ((code - 0xD800) << 10)
                                   + (low - 0xDC00)), end + 6, 0)
                return chr(code), end, 0
    return nxt, index + 2, 0


def _regex_can_start(text: str, index: int) -> bool:
    """Эвристика JS: `/` после значения - деление, иначе - regexp."""
    position = index - 1
    while position >= 0 and text[position] in " \t\r\n":
        position -= 1
    if position < 0:
        return True
    previous = text[position]
    if previous in _REGEX_PRECEDERS:
        return True
    if previous.isalnum() or previous in "_$":
        start = position + 1
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] in "_$"):
            start -= 1
        return text[start:position + 1] in _REGEX_KEYWORDS
    return False


def _skip_regex(text: str, index: int) -> int | None:
    """Конец regexp-литерала (index указывает на `/`) или None - это деление.

    Регулярное выражение не переносится на другую строку: если закрывающей
    `/` на строке нет, `/` - деление, и мы ничего не съедаем.
    """
    position = index + 1
    in_class = False
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if char == "\n":
            return None
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            return position + 1
        position += 1
    return None


def _skip_template_expr(text: str, index: int) -> tuple[int, int]:
    """Пропустить ${...} шаблонного литерала: (index за `}`, съеденных \\n)."""
    depth = 1
    newlines = 0
    position = index
    length = len(text)
    while position < length and depth:
        char = text[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char in "'\"`":
            quote = char
            position += 1
            while position < length and text[position] != quote:
                if text[position] == "\\":
                    position += 1
                if position < length and text[position] == "\n":
                    newlines += 1
                position += 1
        elif char == "\n":
            newlines += 1
        position += 1
    return position, newlines


def js_texts(text: str) -> list[tuple[int, str]]:
    """(строка, текст) каждого строкового литерала JS в порядке источника.

    Комментарии и код внутри ${...} шаблонных литералов - не текст и в канон
    не попадают: канон - то, что человек видит, а не объяснения.
    """
    found: list[tuple[int, str]] = []
    index = 0
    line = 1
    length = len(text)
    while index < length:
        char = text[index]
        if char == "/" and text.startswith("//", index):
            end = text.find("\n", index)
            index = length if end < 0 else end
        elif char == "/" and text.startswith("/*", index):
            end = text.find("*/", index + 2)
            end = length if end < 0 else end + 2
            line += text.count("\n", index, end)
            index = end
        elif char == "/" and _regex_can_start(text, index):
            end = _skip_regex(text, index)
            index = end if end is not None else index + 1
        elif char in "'\"`":
            quote = char
            start_line = line
            index += 1
            buffer: list[str] = []
            while index < length:
                current = text[index]
                if current == "\\" and index + 1 < length:
                    decoded, index, newlines = _decode_escape(text, index)
                    buffer.append(decoded)
                    line += newlines
                elif current == quote:
                    index += 1
                    break
                elif quote == "`" and current == "$" \
                        and text.startswith("${", index):
                    index, newlines = _skip_template_expr(text, index + 2)
                    line += newlines
                else:
                    if current == "\n":
                        line += 1
                    buffer.append(current)
                    index += 1
            found.append((start_line, "".join(buffer)))
        else:
            if char == "\n":
                line += 1
            index += 1
    return found


# -- извлечение текстов из HTML --------------------------------------------------

_HTML_TOKEN = re.compile(
    r"<!--.*?-->|<script\b[^>]*>.*?</script\s*>|<style\b[^>]*>.*?</style\s*>|<[^>]*>",
    re.S | re.I)
_HTML_ATTR = re.compile(
    r"([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


def _line_starts(text: str) -> list[int]:
    return [0] + [match.end() for match in re.finditer("\n", text)]


def _line_at(starts: list[int], position: int) -> int:
    return bisect.bisect_right(starts, position)


def _text_node(found: list[tuple[int, str]], text: str, starts: list[int],
               start: int, end: int) -> None:
    chunk = text[start:end]
    if not CYRILLIC.search(chunk):
        return
    cleaned = html.unescape(chunk)
    if not CYRILLIC.search(cleaned):
        return
    offset = start
    while offset < end and text[offset].isspace():
        offset += 1
    found.append((_line_at(starts, offset), cleaned))


def html_texts(text: str) -> list[tuple[int, str]]:
    """(строка, текст) текстовых узлов и значений атрибутов с кириллицей.

    Комментарии, <script> и <style> - не текст окна и пропускаются: канон -
    то, что видит человек. Сущности (&laquo; и т.п.) раскрываются, чтобы
    канон читался как текст, а не как разметка.
    """
    found: list[tuple[int, str]] = []
    starts = _line_starts(text)
    position = 0
    for match in _HTML_TOKEN.finditer(text):
        _text_node(found, text, starts, position, match.start())
        token = match.group(0)
        lowered = token[:8].lower()
        is_hidden = (token.startswith("<!--")
                     or lowered.startswith("<script")
                     or lowered.startswith("<style"))
        if not is_hidden:
            for attr in _HTML_ATTR.finditer(token):
                group = 2 if attr.group(2) is not None else 3
                value = attr.group(group)
                if CYRILLIC.search(value):
                    found.append((_line_at(starts, match.start() + attr.start(group)),
                                  html.unescape(value)))
        position = match.end()
    _text_node(found, text, starts, position, len(text))
    return found


# -- записи fixture -------------------------------------------------------------

def _normalize(text: str) -> str:
    """Пробелы и переводы строк схлопнуты: текст канона, а не форматирование."""
    return " ".join(text.split())


def entries(pairs: list[tuple[int, str]]) -> dict[str, dict]:
    """Ключ -> {text, line}; одинаковый текст не затирает соседа.

    Уникальный текст - сам ключ; повторяющийся - текст@строка; несколько
    одинаковых текстов на одной строке (title и aria-label одной кнопки) -
    текст@строка#2, #3... в порядке источника. Ключ никогда не переиспользуется:
    иначе канон потерял бы одну из записей молча.
    """
    normalized = [(line, _normalize(text)) for line, text in pairs
                  if CYRILLIC.search(text)]
    counts: dict[str, int] = {}
    for _line, text in normalized:
        counts[text] = counts.get(text, 0) + 1
    result: dict[str, dict] = {}
    for line, text in normalized:
        key = text if counts[text] == 1 else f"{text}@{line}"
        ordinal = 2
        while key in result:
            key = f"{text}@{line}#{ordinal}"
            ordinal += 1
        result[key] = {"text": text, "line": line}
    return result


def _source_record(path: pathlib.Path) -> dict:
    data = path.read_bytes()
    text = data.decode("utf-8")
    if path.suffix == ".js":
        pairs = js_texts(text)
    elif path.suffix == ".html":
        pairs = html_texts(text)
    else:
        raise CanonError(f"{path.name}: неизвестный вид источника - канон "
                         "нельзя снять вслепую")
    return {"sha256": hashlib.sha256(data).hexdigest(), "entries": entries(pairs)}


def extract(root: pathlib.Path = ROOT, names: tuple[str, ...] = SOURCES) -> dict:
    """Fixture из существующих источников: {"source": {имя: запись}}."""
    source = {}
    for name in names:
        path = root / name
        if path.is_file():
            source[name] = _source_record(path)
    return {"source": source}


def write(root: pathlib.Path = ROOT,
          fixture_path: pathlib.Path | None = None) -> dict:
    """Снять канон с ui_src и записать fixture; отсутствие источника - отказ."""
    missing = [name for name in SOURCES if not (root / name).is_file()]
    if missing:
        raise CanonError(f"источников нет: {missing} - замораживать нечего; "
                         "канон снимается только с полного ui_src")
    fixture = extract(root)
    path = fixture_path or root / FIXTURE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2,
                               sort_keys=True) + "\n", encoding="utf-8")
    return fixture


def load(path: pathlib.Path) -> dict:
    """Прочитать fixture; дубликат ключа - отказ, а не тихая последняя запись."""
    def unique(pairs: list[tuple[str, object]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise CanonError(f"дубликат ключа {key!r} в {path.name}: "
                                 "одна запись канона молча затёрла бы другую")
            result[key] = value
        return result
    try:
        return json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=unique)
    except json.JSONDecodeError as error:
        raise CanonError(f"{path}: fixture не читается как JSON ({error})") from error


def schema_problems(fixture: object) -> list[str]:
    """Схема fixture: форма записей, sha256, непустые тексты и строки >= 1."""
    problems: list[str] = []
    if not isinstance(fixture, dict) or set(fixture) != {"source"}:
        return ["fixture: корень обязан быть объектом с единственным ключом "
                "'source'"]
    source = fixture["source"]
    if not isinstance(source, dict) or not source:
        return ["fixture: 'source' пуст - текстовый канон не заморожен"]
    for name, record in source.items():
        if not isinstance(name, str) or not name.strip():
            problems.append("fixture: имя источника пусто")
            continue
        if not isinstance(record, dict) or set(record) != {"sha256", "entries"}:
            problems.append(f"{name}: запись источника обязана держать "
                            "только 'sha256' и 'entries'")
            continue
        digest = record["sha256"]
        if not isinstance(digest, str) or not SHA256_HEX.fullmatch(digest):
            problems.append(f"{name}: sha256 {digest!r} не 64 hex-символа")
        items = record["entries"]
        if not isinstance(items, dict):
            problems.append(f"{name}: 'entries' обязан быть объектом")
            continue
        for key, entry in items.items():
            if not isinstance(key, str) or not key.strip():
                problems.append(f"{name}: ключ записи пуст")
                continue
            if not isinstance(entry, dict) or set(entry) != {"text", "line"}:
                problems.append(f"{name}: {key!r}: запись обязана держать "
                                "только 'text' и 'line'")
                continue
            text = entry["text"]
            if not isinstance(text, str) or not text.strip():
                problems.append(f"{name}: {key!r}: текст пуст - канон "
                                "потерял строку")
            line = entry["line"]
            if not isinstance(line, int) or isinstance(line, bool) or line < 1:
                problems.append(f"{name}: {key!r}: строка {line!r} не номер "
                                "строки источника")
    return problems


def _entry_problems(name: str, expected: dict[str, dict],
                    actual: dict[str, dict]) -> list[str]:
    problems: list[str] = []
    missing = sorted(set(expected) - set(actual))
    added = sorted(set(actual) - set(expected))
    for key in missing:
        entry = expected[key]
        same_line = [other for other in added
                     if actual[other]["line"] == entry["line"]]
        if same_line:
            other = same_line[0]
            added.remove(other)
            problems.append(
                f"{name}: строка {entry['line']}: текст изменился: fixture "
                f"{entry['text']!r} != источник {actual[other]['text']!r}")
        else:
            problems.append(f"{name}: строка {entry['line']}: текст "
                            f"{entry['text']!r} из fixture не найден "
                            "в источнике")
    for key in added:
        entry = actual[key]
        problems.append(f"{name}: строка {entry['line']}: в источнике "
                        f"появился незамороженный текст {entry['text']!r}")
    for key in sorted(set(expected) & set(actual)):
        if expected[key] != actual[key]:
            problems.append(f"{name}: {key!r}: fixture {expected[key]} != "
                            f"источник {actual[key]}")
    return problems


def check(root: pathlib.Path = ROOT,
          fixture_path: pathlib.Path | None = None) -> list[str]:
    """Сверить fixture с источниками; пустой список - канон на месте.

    Существующий источник сверяется по sha256 и записям; удалённый - только
    по схеме (она проверяется всегда), иначе после удаления ui_src fixture
    перестал бы проверяться вовсе.
    """
    path = fixture_path or root / FIXTURE_REL
    if not path.is_file():
        return [f"fixture {path} отсутствует - текстовый канон не заморожен "
                "(сначала --write)"]
    fixture = load(path)
    problems = schema_problems(fixture)
    if problems:
        return problems
    for name, record in fixture["source"].items():
        source = root / name
        if not source.is_file():
            continue                      # источника нет - остаётся схема
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != record["sha256"]:
            problems.append(f"{name}: sha256 источника {digest} != fixture "
                            f"{record['sha256']} - канон снят с другой версии")
        actual = _source_record(source)["entries"]
        problems += _entry_problems(name, record["entries"], actual)
    for name in SOURCES:
        if (root / name).is_file() and name not in fixture["source"]:
            problems.append(f"{name}: источник существует, но не заморожен "
                            "в fixture - прогоните --write")
    return problems


def report_lines(fixture: dict) -> list[str]:
    """Строки отчёта: записей и уникальных текстов по источникам и всего."""
    lines = []
    total = 0
    all_texts: list[str] = []
    for name in sorted(fixture["source"]):
        texts = [entry["text"]
                 for entry in fixture["source"][name]["entries"].values()]
        total += len(texts)
        all_texts.extend(texts)
        lines.append(f"{name}: {len(texts)} строк, {len(set(texts))} уникальных")
    lines.append(f"всего: {total} строк, {len(set(all_texts))} уникальных")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Заморозка текстового канона ui_src в tests/canon/ui_texts.json")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true",
                       help="снять канон с ui_src и записать fixture")
    group.add_argument("--check", action="store_true",
                       help="сверить fixture с источниками (или только схему)")
    group.add_argument("--report", action="store_true",
                       help="сколько строк и уникальных в fixture")
    arguments = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        if arguments.write:
            fixture = write()
            print(f"записано {FIXTURE_REL}:")
            for line in report_lines(fixture):
                print(f"  {line}")
            return 0
        if arguments.report:
            path = ROOT / FIXTURE_REL
            if not path.is_file():
                raise CanonError(f"fixture {FIXTURE_REL} отсутствует - "
                                 "сначала --write")
            fixture = load(path)
            problems = schema_problems(fixture)
            if problems:
                raise CanonError(problems[0])
            for line in report_lines(fixture):
                print(line)
            return 0
        problems = check()
    except CanonError as error:
        print(f"отказ: {error}", file=sys.stderr)
        return 1
    if problems:
        for problem in problems:
            print(f"отказ: {problem}", file=sys.stderr)
        return 1
    print("канон на месте: fixture совпадает с источниками")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
