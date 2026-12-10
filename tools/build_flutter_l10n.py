r"""ARB-файлы Flutter из единого словаря подписей app/i18n.py (gen_l10n).

    python tools/build_flutter_l10n.py           # пишет app_ru.arb и app_en.arb
    python tools/build_flutter_l10n.py --write   # то же явным режимом
    python tools/build_flutter_l10n.py --check   # сверяет ARB с генерацией

Один источник текстов - app/i18n.py: _TEXTS (ключ -> {ru, en}). ARB - вход
официального генератора Flutter (`flutter gen-l10n`, конфиг ui_flutter/l10n.yaml):

    ui_flutter/lib/l10n/app_ru.arb   шаблон (template-arb-file), все ключи;
    ui_flutter/lib/l10n/app_en.arb   второй язык; ключи без английского
                                    варианта (i18n.RU_ONLY) сюда не попадают -
                                    gen_l10n для них подставляет шаблон ru.

Ключи словаря с точками ("tab.library") gen_l10n НЕ принимает: имя ресурса
обязано быть валидным именем метода Dart (факт прогона: «Invalid ARB resource
name "tab.library" ... cannot contain non-alphanumeric characters»), и сам он
имена не нормализует. Поэтому ресурс называется геттером camelCase
("tab.library" -> tabLibrary), а исходные ключи сохраняются в самом ARB
служебным атрибутом "@@x-i18n-keys" (геттер -> ключ): карта явная и живёт
рядом с текстами. getter_name() - единственное правило нормализации, а
getter_map() - полная карта «ключ -> геттер» для стража.

Метаданные @-ключей сообщений минимальные: description не пишется,
плейсхолдеров в словаре нет. Ассет детерминирован (без дат и случайностей):
повторный запуск даёт байт-в-байт тот же файл, поэтому --check сверяет ARB с
генерацией, а отказ называет расхождение.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import i18n  # noqa: E402 - путь добавлен выше

OUT_DIR = ROOT / "ui_flutter" / "lib" / "l10n"
RU = OUT_DIR / "app_ru.arb"
EN = OUT_DIR / "app_en.arb"

# Служебный атрибут файла: карта «геттер gen_l10n -> исходный ключ словаря».
# gen_l10n пропускает ключи, начинающиеся с "@", поэтому карта не мешает ему,
# а исходные ключи остаются в ARB после нормализации имён ресурсов.
KEY_MAP = "@@x-i18n-keys"


def getter_name(key: str) -> str:
    """Имя геттера gen_l10n из ключа словаря: camelCase по словам.

    gen_l10n требует валидное имя метода Dart, поэтому ключ режется по
    не-буквам и не-цифрам, слова склеиваются верблюжьим регистром. Это
    единственное правило нормализации: исходный ключ не меняется и лежит в
    ARB картой KEY_MAP.
    """
    words = [word for word in re.split(r"[^A-Za-z0-9]+", key) if word]
    if not words:
        return ""
    return words[0].lower() + "".join(word[0].upper() + word[1:]
                                     for word in words[1:])


def getter_map() -> dict[str, str]:
    """Явная карта «ключ словаря -> геттер gen_l10n» для всех ключей."""
    return {key: getter_name(key) for key in i18n._TEXTS}


def getter_collisions() -> dict[str, list[str]]:
    """Геттеры, на которые претендуют два ключа: gen_l10n сольёт их молча."""
    by_getter: dict[str, list[str]] = {}
    for key, getter in getter_map().items():
        by_getter.setdefault(getter, []).append(key)
    return {getter: keys for getter, keys in by_getter.items() if len(keys) > 1}


def _names(raw: dict[str, str]) -> dict[str, str]:
    """Ресурсы ARB по имени геттера; коллизия имён - отказ, а не слияние."""
    seen: dict[str, str] = {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        getter = getter_name(key)
        if getter in seen:
            raise SystemExit(f"отказ: ключи {seen[getter]!r} и {key!r} дают одно "
                             f"имя геттера gen_l10n {getter!r} - подписи "
                             "молча сольются")
        seen[getter] = key
        out[getter] = value
    return out


def messages_ru() -> dict[str, str]:
    """Русские подписи по геттерам - шаблон ARB, порядок словаря сохранён."""
    return _names({key: entry["ru"] for key, entry in i18n._TEXTS.items()})


def messages_en() -> dict[str, str]:
    """Английские подписи; RU_ONLY и ключи без en в файл не попадают.

    Ключ без английского варианта, которого нет в RU_ONLY, - отказ: второй
    язык показал бы пустоту, а не русский fallback.
    """
    raw: dict[str, str] = {}
    for key, entry in i18n._TEXTS.items():
        if key in i18n.RU_ONLY:
            continue
        value = entry.get("en")
        if not value:
            raise SystemExit(f"отказ: у ключа {key} нет английского варианта, "
                             "и он не назван в i18n.RU_ONLY - перевод потерян")
        raw[key] = value
    return _names(raw)


def render_arb(locale: str, messages: dict[str, str]) -> str:
    """ARB как JSON: @@locale, карта исходных ключей и ресурсы по порядку."""
    keys = {getter: key for key, getter in getter_map().items()
            if getter in messages}
    data = {"@@locale": locale, KEY_MAP: keys, **messages}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render() -> dict[pathlib.Path, str]:
    """Оба ассета: путь -> текст (детерминированно, байт-в-байт)."""
    return {
        RU: render_arb("ru", messages_ru()),
        EN: render_arb("en", messages_en()),
    }


def main(argv: list[str]) -> int:
    collisions = getter_collisions()
    if collisions:
        for getter, keys in sorted(collisions.items()):
            print(f"отказ: ключи {keys} дают одно имя геттера gen_l10n "
                  f"{getter!r} - подписи молча сольются", file=sys.stderr)
        return 1
    rendered = render()
    if "--check" in argv:
        problems = []
        for path, text in rendered.items():
            if not path.is_file():
                problems.append(f"{path} не построен")
                continue
            if path.read_text(encoding="utf-8") != text:
                problems.append(f"{path} не совпадает с генерацией "
                                "tools/build_flutter_l10n.py")
        if problems:
            for line in problems:
                print(f"отказ --check: {line}", file=sys.stderr)
            return 1
        print("ARB Flutter совпадают с генерацией из app/i18n.py")
        return 0
    for path, text in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"записано: {RU.name} ({len(messages_ru())} ключей), "
          f"{EN.name} ({len(messages_en())} ключей)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
