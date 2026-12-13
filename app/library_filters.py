"""Единственный компилятор фильтров медиатек (Б3).

Медиатека - сохранённый фильтр над videos (таблица libraries, миграция v15):
пресет задаёт вид, filter_json - правила. Схема спецификации версионируется
внутри JSON - схема таблицы не меняется, и v1 читается без миграции БД:

    v1: {"version": 1, "match": "all",
         "rules": [{"field": "platform", "op": "in", "values": ["youtube"]},
                   {"field": "user_tag", "op": "contains", "values": ["рок"],
                    "not": true}]}

    v2: {"version": 2, "match": "all" | "any",
         "rules": [<правило>, ...],
         "groups": [{"match": "any" | "all", "rules": [<правило>, ...],
                     "groups": [...]}]}

v1 - историческая схема: плоское И (PLAN-3D: «фильтр v1 - плоский И»),
match=all - единственный режим, групп нет. Отсутствие version тоже значит
v1: старые сохранённые фильтры читаются как читались.

v2 - вложенные И/ИЛИ: у каждого узла (верхний уровень и каждая группа)
свой match, правила и группы узла соединяются им. Предел вложенности -
MAX_DEPTH уровней групп (константа ниже), глубже - ValueError с путём
узла. Пустая группа нейтральна: она не добавляет условия ни в И, ни в
ИЛИ (добавленная, но ещё не заполненная группа редактора не сужает и не
расширяет выдачу), пустой фильтр целиком - тождество 1=1.

Семантика правила одна в обеих версиях: значения одного правила - через
ИЛИ, not инвертирует правило целиком и NULL-безопасно: строка без значения
(NULL) тоже попадает под «не ...» - и в UI-отрицании, и в not результат
одинаков для строк без значения.

Безопасность: имена полей и операторов из спецификации НИКОГДА не попадают
в SQL текстом. Их разбирает белый список FIELD_SPECS, и каждое поле само
отдаёт готовое SQL-выражение; значения уходят только bind-параметрами.
Строка "youtube'; DROP TABLE videos; --" - просто значение, которое ни с
чем не совпадёт. Путь правила в отказе (rules[0], groups[1].rules[2]) -
только для человека: в SQL он не попадает.

Фрагмент рассчитан на запрос с алиасом `videos AS v`:

    sql, args = compile_filter(spec)
    conn.execute(f"SELECT v.id FROM videos v WHERE {sql}", args)

Поле user_tag использует nlow() - юникод-casefold, зарегистрированный в
соединениях db.Database (на голом sqlite3.connect его нет). Это самый
дорогой оператор: contains по user_tags - полный скан videos с вызовом
UDF nlow на каждую строку и на каждое значение правила; лимиты значений
не поднимать без нормализованной таблицы тегов.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from . import repo

SPEC_VERSION = 2
SUPPORTED_VERSIONS = (1, 2)

# Лимиты: фильтр приходит из окна и хранится строкой в БД - он не должен
# уметь раздуть запрос или заставить компилятор долго работать.
# MAX_VALUES_PER_RULE не поднимать без нормализованной таблицы тегов:
# user_tag contains - полный скан с UDF nlow на каждое значение.
MAX_RULES = 50                 # правил в одном узле (одном списке rules)
MAX_VALUES_PER_RULE = 100
MAX_STRING = 500
MAX_SPEC_BYTES = 64 * 1024
# v2 обходится рекурсивно, поэтому сверх лимитов одного правила ограничены
# глубина, общее число узлов и общее число значений: каждый уровень - это
# ещё пара скобок и ещё один проход по тем же строкам videos, а каждое
# значение user_tag - ещё один вызов nlow на каждую строку.
# MAX_DEPTH = 3 - больше вложенных И/ИЛИ человек в окне не читает.
MAX_DEPTH = 3
MAX_NODES = 100                # всего узлов: правил и групп во всём фильтре
MAX_VALUES_TOTAL = 500         # всего значений во всём фильтре (только v2)

OPERATORS = ("in", "not_in", "eq", "gte", "lte", "between", "contains", "match")
MATCH_MODES = ("all", "any")       # v2; v1 - только all (LEGACY_MATCH_MODES)
LEGACY_MATCH_MODES = ("all",)      # v1: PLAN-3D - плоское И
MEDIA_TYPES = ("video", "audio", "image")  # image появится в v16
WATCHED_VALUES = ("any", "yes", "no")

# Сколько значений принимает оператор: (минимум, максимум).
_ARITY: dict[str, tuple[int, int]] = {
    "in": (1, MAX_VALUES_PER_RULE),
    "not_in": (1, MAX_VALUES_PER_RULE),
    "contains": (1, MAX_VALUES_PER_RULE),
    "eq": (1, 1),
    "gte": (1, 1),
    "lte": (1, 1),
    "match": (1, 1),
    "between": (2, 2),
}


# --------------------------------------------------------------------------- #
#  Проверка значений: тип и смысл - свойство поля, а не оператора.
# --------------------------------------------------------------------------- #

def _check_text(field: str, value: Any) -> None:
    if not isinstance(value, str):
        raise ValueError(f"поле {field!r}: значение должно быть строкой")
    if not value.strip():
        raise ValueError(f"поле {field!r}: пустое значение")
    if len(value) > MAX_STRING:
        raise ValueError(
            f"поле {field!r}: значение длиннее {MAX_STRING} символов")


def _check_enum(allowed: tuple[str, ...]) -> Callable[[str, Any], None]:
    def check(field: str, value: Any) -> None:
        _check_text(field, value)
        if value not in allowed:
            raise ValueError(
                f"поле {field!r}: значение {value!r} не из {allowed}")
    return check


# SQLite принимает только знаковые 64-битные целые: 2**64 прошёл бы
# isinstance(int), а sqlite3 бросил бы OverflowError уже на bind-параметре.
_INT64_MIN = -(2**63)
_INT64_MAX_EXCLUSIVE = 2**63


def _check_int(field: str, value: Any) -> None:
    # bool - подкласс int: true из JSON не должен становиться id=1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"поле {field!r}: значение должно быть целым числом")
    if not _INT64_MIN <= value < _INT64_MAX_EXCLUSIVE:
        raise ValueError(
            f"поле {field!r}: значение {value} вне 64-битного диапазона "
            "целых SQLite")


def _check_bool(field: str, value: Any) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"поле {field!r}: значение должно быть true/false")


# --------------------------------------------------------------------------- #
#  SQL-строители: поле отдаёт выражение по оператору и значениям.
# --------------------------------------------------------------------------- #

def _marks(values: list) -> str:
    """Плейсхолдеры для IN: значения - только bind-параметры."""
    return ",".join("?" * len(values))


def _plain(column: str) -> Callable[[str, list], tuple[str, list]]:
    """Обычная колонка videos: eq -> =, in/not_in -> IN/NOT IN."""
    def build(op: str, values: list) -> tuple[str, list]:
        if op == "eq":
            return f"{column} = ?", [values[0]]
        marks = _marks(values)
        if op == "not_in":
            # NULL - тоже «не в списке»: иначе строка без канала молча
            # пропадала бы из отрицательного фильтра (NULL NOT IN (...) -
            # это NULL, а не TRUE), в отличие от not_in у EXISTS-полей.
            return (f"({column} NOT IN ({marks}) OR {column} IS NULL)",
                    list(values))
        return f"{column} IN ({marks})", list(values)
    return build


def _exists(template: str) -> Callable[[str, list], tuple[str, list]]:
    """EXISTS-подзапрос: in -> EXISTS, not_in -> NOT EXISTS."""
    def build(op: str, values: list) -> tuple[str, list]:
        exists = f"EXISTS (SELECT 1 FROM {template.format(marks=_marks(values))})"
        return (f"NOT ({exists})" if op == "not_in" else exists), list(values)
    return build


def _date(column: str, keyword: str) -> Callable[[str, list], tuple[str, list]]:
    """TEXT-дата: лексикографическое сравнение работает для ISO-формата."""
    def build(op: str, values: list) -> tuple[str, list]:
        if op == "eq":
            return f"{column} = ?", [values[0]]
        return f"{column} {keyword} ?", [values[0]]
    return build


def _build_has_file(op: str, values: list) -> tuple[str, list]:
    exists = ("EXISTS (SELECT 1 FROM files f WHERE f.video_id=v.id "
              "AND f.kind='video' AND f.missing=0)")
    return (exists if values[0] else f"NOT ({exists})"), []


def _build_watched(op: str, values: list) -> tuple[str, list]:
    value = values[0]
    if value == "yes":
        return "v.watched_at IS NOT NULL", []
    if value == "no":
        return "v.watched_at IS NULL", []
    return "1=1", []                      # any - ограничения нет


def _build_rating(op: str, values: list) -> tuple[str, list]:
    column = "COALESCE(v.user_rating, 0)"
    if op == "between":
        return f"{column} BETWEEN ? AND ?", [values[0], values[1]]
    keyword = {"eq": "=", "gte": ">=", "lte": "<="}[op]
    return f"{column} {keyword} ?", [values[0]]


def _build_user_tag(op: str, values: list) -> tuple[str, list]:
    """Токенное совпадение в «рок, живой»: не подстрока, а целый тег.

    Список тегов (normalize_tags: разделитель «, ») оборачивается запятыми,
    разделитель приводится к одному виду, искомое тоже оборачивается - так
    «рок» не найдёт «рок-н-ролл». nlow - юникод-casefold обеих сторон.

    Стоимость: это полный скан videos (индекса по user_tags нет) с вызовом
    UDF nlow на каждую строку и на каждое значение правила - самый дорогой
    оператор фильтра. Лимиты значений не поднимать без нормализованной
    таблицы тегов (video_tags/tags): тогда можно будет EXISTS-запрос.
    """
    token = ("instr(',' || replace(nlow(COALESCE(v.user_tags, '')), ', ', ',')"
             " || ',', ',' || nlow(?) || ',') > 0")
    exprs, args = [], []
    for value in values:
        exprs.append(token)
        args.append(value.strip())
    return "(" + " OR ".join(exprs) + ")", args


def _build_query(op: str, values: list) -> tuple[str, list]:
    fts = repo.fts_query(values[0])
    if not fts:
        return "1=1", []                   # из одних пробелов ничего не ищем
    return ("v.id IN (SELECT rowid FROM videos_fts "
            "WHERE videos_fts MATCH ?)"), [fts]


# Белый список полей v1: имя -> (допустимые операторы, SQL-строитель,
# проверка значений). Имя поля в SQL не подставляется - его выбирает этот
# словарь, а наружу уходит уже готовое выражение.
Field = tuple[tuple[str, ...], Callable[[str, list], tuple[str, list]],
              Callable[[str, Any], None]]

FIELD_SPECS: dict[str, Field] = {
    "media_type": (("in", "not_in"), _plain("v.media_kind"),
                   _check_enum(MEDIA_TYPES)),
    "platform": (("in", "not_in", "eq"), _plain("v.platform"), _check_text),
    "storage": (("in", "not_in"),
                _exists("files f WHERE f.video_id=v.id AND f.missing=0 "
                        "AND f.storage_id IN ({marks})"),
                _check_text),
    "status": (("in", "not_in", "eq"), _plain("v.status"), _check_text),
    "has_file": (("eq",), _build_has_file, _check_bool),
    "watched": (("eq",), _build_watched, _check_enum(WATCHED_VALUES)),
    "rating_min": (("eq", "gte", "lte", "between"), _build_rating,
                   _check_int),
    "user_tag": (("contains",), _build_user_tag, _check_text),
    "platform_tag": (("in", "not_in"),
                     _exists("video_tags vt JOIN tags t ON t.id=vt.tag_id "
                             "WHERE vt.video_id=v.id AND t.slug IN ({marks})"),
                     _check_text),
    "channel": (("in", "not_in", "eq"), _plain("v.channel_id"), _check_int),
    "playlist": (("in", "not_in"),
                 _exists("playlist_items pi WHERE pi.video_id=v.id "
                         "AND pi.removed_at IS NULL "
                         "AND pi.playlist_id IN ({marks})"),
                 _check_int),
    "collection": (("in", "not_in"),
                   _exists("collection_items ci WHERE ci.video_id=v.id "
                           "AND ci.collection_id IN ({marks})"),
                   _check_int),
    "query": (("match",), _build_query, _check_text),
    # «added» - когда строка появилась в библиотеке (first_seen_at), а не
    # downloaded_at: фильтр отвечает на вопрос «что нового в индексе».
    "uploaded_from": (("gte", "eq"), _date("v.uploaded_at", ">="),
                      _check_text),
    "uploaded_to": (("lte", "eq"), _date("v.uploaded_at", "<="), _check_text),
    "added_from": (("gte", "eq"), _date("v.first_seen_at", ">="),
                   _check_text),
    "added_to": (("lte", "eq"), _date("v.first_seen_at", "<="), _check_text),
}


# --------------------------------------------------------------------------- #
#  Проверка спецификации
# --------------------------------------------------------------------------- #

def validate_filter(spec: Any) -> None:
    """Проверить спецификацию целиком; ValueError называет путь и причину.

    None трактуется как пустой фильтр ({}): «ничего не выбрано» - это
    легальное состояние редактора, а не ошибка. Отсутствие version - v1:
    старые сохранённые фильтры читаются как читались.
    """
    if spec is None:
        spec = {}
    if not isinstance(spec, dict):
        raise ValueError("фильтр должен быть объектом")
    try:
        size = len(json.dumps(spec, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise ValueError("фильтр не сериализуется в JSON") from None
    if size > MAX_SPEC_BYTES:
        raise ValueError(
            f"фильтр больше {MAX_SPEC_BYTES} байт JSON (сейчас {size})")

    version = spec.get("version", 1)
    # Строго int: 1.0 == 1 в Python, но JSON-версия - целое, и float из
    # клиента должен быть назван, а не молча принят (bool тоже отвергаем).
    if type(version) is not int or version not in SUPPORTED_VERSIONS:
        raise ValueError(
            f"версия фильтра {version!r} не поддерживается "
            f"(допустимы: {', '.join(map(str, SUPPORTED_VERSIONS))})")
    if version == 1:
        _validate_v1(spec)
    else:
        _validate_v2(spec)


def _validate_v1(spec: dict) -> None:
    """v1: плоское И и никаких групп - схема заморожена."""
    if "groups" in spec:
        raise ValueError("groups - только в версии 2 фильтра")
    match = spec.get("match", "all")
    if match not in LEGACY_MATCH_MODES:
        raise ValueError(
            f"режим match {match!r} не поддерживается в версии 1 "
            f"(только 'all')")
    rules = spec.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError("rules фильтра должен быть списком")
    if len(rules) > MAX_RULES:
        raise ValueError(
            f"в фильтре больше {MAX_RULES} правил (сейчас {len(rules)})")
    for index, rule in enumerate(rules):
        _validate_rule(f"правило #{index + 1}", rule)


V2_ROOT_KEYS = ("version", "match", "rules", "groups")
V2_GROUP_KEYS = ("match", "rules", "groups")


class _Budget:
    """Общий счётчик v2-фильтра: узлы и значения - на весь фильтр."""

    def __init__(self) -> None:
        self.nodes = 0
        self.values = 0


def _join(path: str, part: str) -> str:
    return f"{path}.{part}" if path else part


def _validate_v2(spec: dict) -> None:
    for key in spec:
        if key not in V2_ROOT_KEYS:
            raise ValueError(
                f"фильтр: неизвестный ключ {key!r} "
                f"(допустимы: {', '.join(V2_ROOT_KEYS)})")
    _validate_node(spec, "", 0, _Budget())


def _validate_node(node: dict, path: str, depth: int,
                   budget: _Budget) -> None:
    """Узел v2 (верхний уровень или группа): match, rules, groups.

    depth - уровень этой группы (0 - верхний уровень). Путь ребёнка -
    rules[i] / groups[0].rules[1] - называется в каждом отказе, чтобы
    человек нашёл правило в спецификации, а не угадывал.
    """
    where = path or "фильтр"
    match = node.get("match", "all")
    if match not in MATCH_MODES:
        raise ValueError(
            f"{where}: режим match {match!r} не поддерживается "
            f"(допустимы: {', '.join(MATCH_MODES)})")
    rules = node.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError(f"{_join(path, 'rules')}: должен быть списком")
    if len(rules) > MAX_RULES:
        raise ValueError(
            f"{_join(path, 'rules')}: больше {MAX_RULES} правил "
            f"(сейчас {len(rules)})")
    for index, rule in enumerate(rules):
        rule_path = _join(path, f"rules[{index}]")
        _count_node(rule_path, budget)
        _validate_rule(rule_path, rule, budget)
    groups = node.get("groups", [])
    if not isinstance(groups, list):
        raise ValueError(f"{_join(path, 'groups')}: должен быть списком")
    for index, group in enumerate(groups):
        group_path = _join(path, f"groups[{index}]")
        _count_node(group_path, budget)
        if depth + 1 > MAX_DEPTH:
            raise ValueError(
                f"{group_path}: вложенность групп больше {MAX_DEPTH} уровней")
        if not isinstance(group, dict):
            raise ValueError(f"{group_path}: группа должна быть объектом")
        for key in group:
            if key not in V2_GROUP_KEYS:
                raise ValueError(
                    f"{group_path}: неизвестный ключ {key!r} "
                    f"(допустимы: {', '.join(V2_GROUP_KEYS)})")
        _validate_node(group, group_path, depth + 1, budget)


def _count_node(path: str, budget: _Budget) -> None:
    budget.nodes += 1
    if budget.nodes > MAX_NODES:
        raise ValueError(
            f"{path}: во всём фильтре больше {MAX_NODES} условий "
            "(правил и групп)")


def _validate_rule(where: str, rule: Any,
                   budget: _Budget | None = None) -> None:
    if not isinstance(rule, dict):
        raise ValueError(f"{where}: должно быть объектом")
    field = rule.get("field")
    if not isinstance(field, str) or field not in FIELD_SPECS:
        raise ValueError(f"{where}: неизвестное поле фильтра {field!r}")
    ops, _build, check = FIELD_SPECS[field]
    op = rule.get("op")
    if not isinstance(op, str) or op not in OPERATORS:
        raise ValueError(f"{where}: неизвестный оператор фильтра {op!r}")
    if op not in ops:
        raise ValueError(
            f"{where}: оператор {op!r} не применим к полю {field!r} "
            f"(допустимы: {', '.join(ops)})")
    if not isinstance(rule.get("not", False), bool):
        raise ValueError(f"{where}: not должен быть true/false")
    values = rule.get("values")
    if not isinstance(values, list):
        raise ValueError(f"{where}: values должен быть списком")
    low, high = _ARITY[op]
    if not low <= len(values) <= high:
        raise ValueError(
            f"{where}: оператор {op!r} ждёт от {low} до {high} значений, "
            f"а их {len(values)}")
    for value in values:
        check(field, value)
    if budget is not None:
        # Общий счёт значений - только v2: уже сохранённые v1-фильтры
        # новая версия не отвергает (лимиты v1 заморожены).
        budget.values += len(values)
        if budget.values > MAX_VALUES_TOTAL:
            raise ValueError(
                f"{where}: во всём фильтре больше {MAX_VALUES_TOTAL} "
                f"значений (сейчас {budget.values})")


# --------------------------------------------------------------------------- #
#  Компиляция
# --------------------------------------------------------------------------- #

def compile_filter(spec: Any = None) -> tuple[str, list]:
    """Спецификация -> (SQL-фрагмент для alias v, bind-параметры).

    Пустой фильтр - тождество ("1=1", []): вызывающий вставляет фрагмент в
    WHERE без ветвления. Ошибки спецификации - ValueError (см. validate).
    v1 компилируется тем же узлом с match=all и без групп - эквивалентная
    v2-спецификация даёт тот же SQL и те же аргументы.
    """
    validate_filter(spec)
    spec = spec or {}
    if spec.get("version", 1) == 1:
        node = {"match": "all", "rules": spec.get("rules") or []}
    else:
        node = spec
    compiled = _compile_node(node)
    return ("1=1", []) if compiled is None else compiled


def _compile_node(node: dict) -> tuple[str, list] | None:
    """Узел -> (SQL, args) или None для пустого узла (он нейтрален).

    Пустой узел не добавляет условия: иначе пустая группа в ИЛИ сделала бы
    весь фильтр тождеством (1=1 в OR - это «всё»), а в редакторе пустая
    группа - ещё не выбранное условие.
    """
    fragments: list[str] = []
    args: list = []
    for rule in node.get("rules") or []:
        sql, rule_args = _compile_rule(rule)
        fragments.append(f"({sql})")
        args.extend(rule_args)
    for group in node.get("groups") or []:
        compiled = _compile_node(group)
        if compiled is None:
            continue
        sql, group_args = compiled
        fragments.append(f"({sql})")
        args.extend(group_args)
    if not fragments:
        return None
    joiner = " OR " if node.get("match") == "any" else " AND "
    return joiner.join(fragments), args


def _compile_rule(rule: dict) -> tuple[str, list]:
    _ops, build, _check = FIELD_SPECS[rule["field"]]
    sql, rule_args = build(rule["op"], list(rule["values"]))
    if rule.get("not"):
        # NULL-безопасное отрицание: NOT (NULL) - это NULL, и строка
        # без значения молча выпала бы из WHERE. В UI «не in» и
        # not_in дают одинаковый результат для строк без значения.
        # Выражение повторяется - значит, и bind-параметры тоже.
        sql = f"(NOT ({sql}) OR ({sql}) IS NULL)"
        rule_args = rule_args * 2
    return sql, rule_args
