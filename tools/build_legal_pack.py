"""Сборка юридического пакета для релиза (docs/LEGAL-REVIEW.md §5.1 и §5.2).

GPL-3.0 требует, чтобы каждый, кто получил копию программы, получил вместе
с ней текст условий, уведомления о третьих сторонах и путь к Corresponding
Source. Релизный конвейер до этого шага отдавал
только `Omnistash.exe` и бандл клиента: получатель exe не получал ни LICENSE, ни
THIRD_PARTY_NOTICES.md — условие выглядело выполненным в репозитории и не
выполненным для человека, который скачал бинарник. Этот инструмент кладёт
рядом с exe то, что требует лицензия:

    LICENSE                     — точный текст GNU GPL v3
    NOTICE                      — copyright, контакт и source offer
    SOURCE-OFFER.md             — где взять Corresponding Source
    README.md                   — раздел о лицензии, Disclaimer и условиях распространения
    THIRD_PARTY_NOTICES.md      — уведомления о сторонах по фактическому составу exe
    docs/ACCEPTABLE_USE.md      — правила использования (AUP)
    docs/LEGAL_FAQ.md           — правовые вопросы и ответы
    ui_src/vendor/hls.js.LICENSE.txt — текст Apache-2.0 для вендора в бандле
    licenses/**                  — тексты лицензий бандла по карте licenses/manifest.json

    python tools/build_legal_pack.py           # собрать release_pack/ и manifest
    python tools/build_legal_pack.py --check   # сверить состав и тексты, не писать
    python tools/build_legal_pack.py --zip     # дополнительно release_pack/omnistash-notices.zip

Из сети ничего не скачивается: файлы читаются из репозитория. Канонический текст
лицензии закреплён по sha256 в `docs/GPL-3.0.txt` (получен
один раз вручную), поэтому «совпадает с каноническим» проверяется офлайн и без
правка текста лицензии: лицензии «не улучшают» — редистрибьюторы сверяют их
по SPDX. Отсутствие файла, несовпадение пина, непокрытый компонент или имя
взрослой площадки в публичном тексте называются причиной; молчания нет.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "release_pack"
ZIP_NAME = "omnistash-notices.zip"
REQUIREMENTS = "requirements.txt"

# Что уезжает в пакет. Пути внутри архива те же, что в репозитории: получатель
# копии должен увидеть те же имена файлов, которые называет README и notices.
PACK_FILES = (
    "LICENSE",
    "NOTICE",
    "SOURCE-OFFER.md",
    "README.md",
    "THIRD_PARTY_NOTICES.md",
    "docs/ACCEPTABLE_USE.md",
    "docs/LEGAL_FAQ.md",
    "ui_src/vendor/hls.js.LICENSE.txt",
)

# Канонический текст лицензии (офлайн-якорь сверки). Получен вручную с
# gnu.org 2026-12-11; рантайм и CI его не скачивают.
CANONICAL_FILE = "docs/GPL-3.0.txt"
CANONICAL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
CANONICAL_SOURCE = "https://www.gnu.org/licenses/gpl-3.0.txt"
CANONICAL_SPDX = "GPL-3.0-or-later"
CANONICAL_FETCHED = "2026-12-11"
# URL самих условий: читаемая страница лицензии для README, FAQ и UI.
LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"

# Компоненты, которые обязаны быть в уведомлениях, и лицензии, которыми они
# названы. Проверка по строке таблицы: компонент обязан присутствовать, и его
# лицензия названа тем же именем, что у стороны (не «почти то же»).
LICENSES_OF = {
    "Python": ("PSF",),
    "OpenSSL": ("Apache-2.0",),
    "SQLite": ("Public Domain",),
    "yt-dlp": ("Unlicense",),
    "curl_cffi": ("MIT", "curl"),          # плюс notice от libcurl
    "cryptography": ("Apache-2.0", "BSD-3"),
    "requests": ("Apache-2.0",),
    "urllib3": ("MIT",),
    "certifi": ("MPL-2.0",),
    "charset-normalizer": ("MIT",),
    "idna": ("BSD",),
    "PySocks": ("BSD", "Dan-Haim"),
    "cffi": ("MIT-0", "No Attribution"),   # upstream текст: MIT No Attribution
    "pycparser": ("BSD",),
    "pywin32-ctypes": ("BSD",),
    "packaging": ("Apache-2.0", "BSD"),
    "altgraph": ("MIT",),
    "pefile": ("MIT",),
    "setuptools": ("MIT",),
    "PyInstaller": ("GPL-2.0-or-later", "exception"),
    "UPX": ("GPL-2.0-or-later", "exception", "неизменённого"),
    "hls.js": ("Apache-2.0", "sha256"),
    "pyinstaller-hooks-contrib": ("Apache-2.0",),
    "brotli": ("MIT",),
    "zstd": ("BSD", "GPL"),
    "nghttp2": ("MIT",),
    "ngtcp2": ("MIT",),
    "nghttp3": ("MIT",),
    "BoringSSL": ("ISC", "OpenSSL"),
    "libffi": ("MIT",),
    "bzip2": ("BSD",),
    "liblzma": ("Public Domain",),
    "expat": ("MIT",),
    "mpdecimal": ("BSD",),
    "Unicode": ("Unicode-3.0",),
    "libuuid": ("BSD",),
    "MSVC runtime": ("Microsoft",),
    "OpenCV YuNet": ("MIT",),
    "OpenCV SFace": ("Apache-2.0",),
}

# Прямые зависимости из requirements.txt обязаны быть в перечне: перечень по
# одному имени из списка был бы враньём о составе exe.
# name в requirements -> name в перечне уведомлений
PIP_TO_NOTICE = {"pyinstaller": "PyInstaller", "curl_cffi": "curl_cffi"}

# Тексты лицензий бандла: каталог в репозитории, карта с пинами - его manifest.
# Собран вручную (шаг LC2): copy из dist-info установленного пакета или текст
# upstream по названному URL. Рантайм и CI ничего не скачивают.
LICENSES_DIR = "licenses"
LICENSES_MANIFEST = "licenses/manifest.json"

# Что обязано быть названо в уведомлениях где угодно в файле (не в одной строке).
NOTICES_ASSERTIONS = (
    "Условия для тех, кто распространяет Omnistash",
    "Dailymotion",
    "Brightcove",
    "GPL-3.0.txt",                       # канонический якорь сверки лицензии
    "GPL-3.0-or-later",                  # текущая лицензия проекта
    "tools/build_legal_pack.py",         # пакет, который уезжает рядом с exe
    "omnistash-notices.zip",
    "licenses/manifest.json",            # тексты лицензий бандла уезжают в пакете
    "ffmpeg",
    "GPL",
    "zeroconf",
    "LGPL",
    "magic-wormhole",
    "libmpv",
    "не поставляет",
)

# Обязательные утверждения в каждом файле пакета: отсутствие называется файлом.
STATEMENTS = {
    "LICENSE": (
        "GNU GENERAL PUBLIC LICENSE",
        "Version 3, 29 June 2007",
        "TERMS AND CONDITIONS",
        "https://www.gnu.org/licenses/",
        "END OF TERMS AND CONDITIONS",
    ),
    "NOTICE": (
        "Copyright (C) 2026 vilminessa",
        "GNU General Public License",
        "https://github.com/vilminessa/Omnistash",
    ),
    "SOURCE-OFFER.md": (
        "GPL-3.0-or-later",
        "Corresponding Source",
        "https://github.com/vilminessa/Omnistash",
    ),
    "README.md": (
        "не аффилирован, не одобрен и не спонсируется",
        "Кто распространяет программу",
        "THIRD_PARTY_NOTICES.md",
        "docs/ACCEPTABLE_USE.md",
        "docs/LEGAL_FAQ.md",
        "GPL-3.0-or-later",
        "SOURCE-OFFER.md",
        "взрослая площадка",
        "omnistash-notices.zip",
        "tools/build_legal_pack.py",
        "licenses/manifest.json",
    ),
    "THIRD_PARTY_NOTICES.md": NOTICES_ASSERTIONS,
    "docs/ACCEPTABLE_USE.md": (
        "1. Контент",
        "2. Передача файлов другим людям",
        "3. Ретрансляция",
        "4. Аккаунты",
        "5. Возрастное подтверждение",
        "6. Чего не должно быть",
        "7. Ответственность",
        "8. Жалобы",
        "не проверяет возраст",
        "Подтверждения с датой",
        "взрослая площадка",
    ),
    "docs/LEGAL_FAQ.md": (
        "не юридическая консультация",
        "GPL-3.0-or-later",
        "THIRD_PARTY_NOTICES.md",
        "ACCEPTABLE_USE.md",
        "18 лет",
        "не проверяет возраст",
        "куки",
        "relay",
        "ffmpeg",
        "zapret",
        "omnistash-notices.zip",
    ),
    "ui_src/vendor/hls.js.LICENSE.txt": (
        "Apache License, Version 2.0",
        "Dailymotion",
        "Brightcove",
    ),
}

# Название взрослой площадки и её домены: в публичных текстах их быть не должно
# (контракт из docs/archive/REVIEW-WAVE1.md, п.4). Внутренние id и домены классификатора
# в пакете нет: пакет - тексты, которые читает человек.
ADULT_NAME = re.compile(r"PornHub|PORNHUB|Pornhub")
ADULT_DOMAINS = re.compile(r"pornhub\.(com|org|net)", re.I)

# Утверждения, которые читались бы как inducement, circumvention или
# endorsement. Отрицания («не поставляет», «не проверяет возраст») сюда не
# попадают: они честны и нужны.
FORBIDDEN_CLAIMS = (
    (re.compile(r"обходит\s+(ограничения|блокировки|защиту|запреты|анти-бот|капчу)", re.I),
     "звучит как circumvent (YouTube ToS п.2)"),
    (re.compile(r"преодолевает\s+(блокировки|запреты|ограничения)", re.I),
     "звучит как обход ограничений площадки"),
    (re.compile(r"обход\s+(блокиров|DPI|цензур|анти-бот|капчи)", re.I),
     "публичный текст об обходе фильтров/цензуры"),
    (re.compile(r"анти-?DPI|zapret[-\s]обход", re.I),
     "формулировка «средство обхода DPI»"),
    (re.compile(r"ломает\s+капчу|обходит\s+анти-?бот", re.I),
     "звучит как обход анти-бот/капчи"),
    (re.compile(r"снимает\s+DRM|расшифровыв", re.I),
     "прямой circumvention-claim (DRM)"),
    (re.compile(r"скачивает\s+любой\s+контент|качает\s+всё\s+подряд", re.I),
     "описывает инструмент как mass-download"),
    (re.compile(r"официальный\s+клиент|клиент\s+(YouTube|Google)", re.I),
     "statement о partnership/endorsement (API ToS §13)"),
    (re.compile(r"не\s+несёт\s+ответственности\s+за\s+(незаконн\w*|любые\s+действия)", re.I),
     "выглядит как «инструмент допускает незаконное»"),
    (re.compile(r"(?<!не\s)(?<!не\s)проверяет\s+возраст|(?<!не\s)верифицирует\s+возраст", re.I),
     "ложное утверждение о verification возраста"),
    (re.compile(r"неограниченная\s+квота|безлимитн\w*\s+(квот|API)", re.I),
     "противоречит квотам API (ToS §15)"),
    (re.compile(r"license-free|public\s+domain\s+весь\s+код", re.I),
     "утверждение, что у кода нет правообладателя"),
)

# маркеры, которые обязаны быть в собранном тексте лицензии: текст сам говорит,
# под чем распространяется компонент (имя из метадаты или из текста файла).
MIT_MARKER = ("Permission is hereby granted",)
BSD_MARKER = ("Redistribution and use",)
APACHE_MARKER = ("Apache License",)
TEXT_TOKENS = {
    "Python": ("PYTHON SOFTWARE FOUNDATION LICENSE",),
    "OpenSSL": APACHE_MARKER,
    "yt-dlp": ("public domain",),
    "curl_cffi": MIT_MARKER,
    "libcurl": ("Daniel Stenberg",),
    "curl-impersonate": MIT_MARKER,
    "cryptography": APACHE_MARKER + BSD_MARKER,
    "requests": APACHE_MARKER + ("Kenneth Reitz",),
    "urllib3": MIT_MARKER,
    "certifi": ("Mozilla Public License",),
    "charset-normalizer": MIT_MARKER,
    "idna": BSD_MARKER,
    "PySocks": BSD_MARKER + ("Dan-Haim",),
    "cffi": ("MIT No Attribution",),
    "pycparser": BSD_MARKER,
    "pywin32-ctypes": BSD_MARKER,
    "packaging": APACHE_MARKER + BSD_MARKER,
    "altgraph": MIT_MARKER,
    "pefile": MIT_MARKER,
    "setuptools": MIT_MARKER,
    "PyInstaller": ("GNU GENERAL PUBLIC LICENSE",),
    "UPX": ("GNU GENERAL PUBLIC LICENSE", "special exception"),
    "libmpv": ("GNU LESSER GENERAL PUBLIC LICENSE",),
    "Choreia": ("Permission is hereby granted",),
    "brotli": MIT_MARKER,
    "zstd": BSD_MARKER,
    "libffi": MIT_MARKER,
    "bzip2": BSD_MARKER,
    "expat": MIT_MARKER,
    "mpdecimal": BSD_MARKER,
    "Unicode": ("UNICODE LICENSE",),
    "MSVC runtime": ("Microsoft Distributable Code",),
    "pyinstaller-hooks-contrib": APACHE_MARKER + ("Runtime hooks",),
    "OpenCV YuNet": MIT_MARKER,
    "OpenCV SFace": APACHE_MARKER,
}

# Компоненты, у которых текста лицензии нет или он лежит не в licenses/: причина
# обязана быть названа в карте (молчание = «покрыто» было бы враньём).
NO_TEXT_COMPONENTS = ("SQLite", "hls.js")

LINK_MARKDOWN = re.compile(r"\[([^\]]+)\]\([^)]*\)")
BACKTICK = chr(96)


def sha256_bytes(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def read(name: str) -> bytes:
    """Файл из репозитория. Отсутствие называется причиной, а не пустым текстом."""
    target = ROOT / name
    if not target.is_file():
        raise ValueError(f"файл пакета не найден ({name}): юридический пакет не "
                         "собирается - текст условия лицензии отсутствует")
    return target.read_bytes()


def normalize_license(text: str) -> list[str]:
    """Канонический вид текста лицензии: без markdown-ссылок, emphasis и markup.

    Ссылки `[Distribution License](#distribution-license)` сводятся к имени,
    `**bold**` и `` `code` `` снимаются, заголовки теряют решки, цитата - хвост
    `>`. Пробелы внутри абзаца схлопываются: перенос строк в тексте лицензии -
    форматирование, а не содержательная правка.
    """
    text = LINK_MARKDOWN.sub(lambda m: m.group(1), text)
    text = text.replace(BACKTICK, "").replace("*", "")
    paragraphs: list[str] = []
    current: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        line = re.sub(r"^#+\s*", "", line)
        line = re.sub(r"^>\s*", "", line)
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        current.append(re.sub(r"\s+", " ", line))
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs


def license_checks(license_text: str) -> list[str]:
    """Сверка LICENSE с каноническим текстом и с обязательными маркерами."""
    errors: list[str] = []
    try:
        canonical = read(CANONICAL_FILE).decode("utf-8")
    except ValueError as exc:
        return [str(exc)]
    digest = sha256_bytes(canonical.encode("utf-8"))
    if digest != CANONICAL_SHA256:
        errors.append(f"канонический текст лицензии не совпадает с пином: "
                      f"{CANONICAL_FILE} файл {digest}, пин {CANONICAL_SHA256} "
                      f"(источник {CANONICAL_SOURCE})")
        return errors

    canon_paras = normalize_license(canonical)
    ours_paras = normalize_license(license_text)
    missing = [para for para in canon_paras if para not in ours_paras]
    if missing:
        errors.append(f"LICENSE не покрывает канонический текст лицензии "
                      f"({CANONICAL_SPDX}): отсутствуют абзацы - "
                      f"{[para[:60] for para in missing]}")
    kept = [para for para in ours_paras if para in canon_paras]
    if kept != canon_paras:
        errors.append("LICENSE отличается от канонического текста по порядку "
                      "разделов - правки в тексте лицензии не «улучшают» его, "
                      "они расходятся со сверкой по SPDX")
    extras = [para for para in ours_paras if para not in canon_paras]
    if extras:
        errors.append(f"в LICENSE появились лишние абзацы, которых нет в "
                      f"каноническом тексте лицензии ({CANONICAL_SOURCE}): "
                      f"{[para[:60] for para in extras]} - текст лицензии править нельзя")
    return errors


def notice_rows(text: str) -> list[tuple[str, str]]:
    """Строки таблиц уведомлений: (первая колонка, вся строка целиком)."""
    rows = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or cells[0] in ("", "Компонент") or set(cells[0]) <= {"-", " ", ":"}:
            continue
        rows.append((cells[0], line))
    return rows


def direct_dependencies(text: str) -> list[str]:
    """Прямые зависимости из requirements.txt (имена пакетов pip)."""
    names = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        for part in line.split(","):
            name = re.split(r"[<>=!~;\[\s]", part.strip())[0].strip()
            if name:
                names.append(name)
    return names


def notices_checks(notices_text: str, requirements_text: str) -> list[str]:
    """Покрытие уведомлений: компоненты, их лицензии и прямые зависимости."""
    errors: list[str] = []
    rows = notice_rows(notices_text)
    for component, tokens in LICENSES_OF.items():
        matching = [row for head, row in rows if component.lower() in head.lower()]
        if not matching:
            errors.append(f"THIRD_PARTY_NOTICES.md не называет компонент {component} - "
                          "уведомления неполны для распространяемого состава exe")
            continue
        joined = "\n".join(matching)
        absent = [token for token in tokens if token.lower() not in joined.lower()]
        if absent:
            errors.append(f"THIRD_PARTY_NOTICES.md называет {component}, но лицензия "
                          f"не указана так, как у стороны: нет {absent}")
    for name in direct_dependencies(requirements_text):
        notice_name = PIP_TO_NOTICE.get(name.lower(), name)
        if not any(name.lower() in head.lower() or notice_name.lower() in head.lower()
                   for head, _row in rows):
            errors.append(f"THIRD_PARTY_NOTICES.md не покрывает прямую зависимость "
                          f"{name} (requirements.txt) - состав exe описан не полным "
                          "перечнем")
    for assertion in NOTICES_ASSERTIONS:
        if assertion not in notices_text:
            errors.append(f"THIRD_PARTY_NOTICES.md не называет {assertion!r} - "
                          "условие стороны или состав сборки описаны не полностью")
    return errors


def license_texts() -> tuple[dict[str, bytes], list[str], dict]:
    """Тексты лицензий бандла по карте `licenses/manifest.json`.

    Карта - единственный список того, что кладётся: файл вне карты не уезжает,
    пин сверяется по байтам, отсутствие текста или отсутствие причины - отказ.
    """
    try:
        raw_manifest = read(LICENSES_MANIFEST)
    except ValueError as exc:
        return {}, [str(exc)], {}

    errors: list[str] = []
    try:
        manifest = json.loads(raw_manifest.decode("utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [f"{LICENSES_MANIFEST}: карта читается, но не разбирается - "
                    f"состав текстов лицензий не сверяется ({exc})"], {}

    entries = manifest.get("entries") or []
    not_required = manifest.get("notRequired") or []
    covered: dict[str, str] = {}
    files: dict[str, bytes] = {}
    for entry in entries:
        component = str(entry.get("component") or "")
        if not component:
            errors.append(f"{LICENSES_MANIFEST}: запись без имени компонента - "
                          "карта не называет, чей это текст")
            continue
        source = entry.get("source") or {}
        if not source.get("kind") or not source.get("detail"):
            errors.append(f"{LICENSES_MANIFEST}: {component} не называет, откуда взят "
                          "текст (установленный дистрибутив или URL с датой)")
        if not str(entry.get("license") or "").strip():
            errors.append(f"{LICENSES_MANIFEST}: {component} без имени лицензии")
        blobs = []
        for record in entry.get("files") or []:
            path = str(record.get("path") or "")
            if not path.startswith(f"{LICENSES_DIR}/"):
                errors.append(f"{LICENSES_MANIFEST}: путь {path} вне каталога "
                              f"{LICENSES_DIR} - карта описывает не тексты бандла")
                continue
            try:
                body = read(path)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            digest = sha256_bytes(body)
            if digest != str(record.get("sha256") or ""):
                errors.append(f"пин текста лицензии не совпадает: {path} файл {digest}, "
                              f"карта {record.get('sha256')}")
            if len(body) != int(record.get("bytes") or 0):
                errors.append(f"{path}: размер текста не совпадает с картой: "
                              f"{len(body)} против {record.get('bytes')}")
            files[path] = body
            blobs.append(body.decode("utf-8", "replace"))
        if not blobs:
            errors.append(f"{LICENSES_MANIFEST}: {component} назван без файла - "
                          "текст лицензии не собран, а выглядит покрытым")
        covered[component] = "\n".join(blobs)
        tokens = TEXT_TOKENS.get(component)
        if tokens:
            absent = [token for token in tokens if token not in covered[component]]
            if absent:
                errors.append(f"лицензия {component} названа {entry.get('license')!r}, но её "
                              f"текст об этом не говорит: нет {absent}")
        elif component not in NO_TEXT_COMPONENTS:
            errors.append(f"{LICENSES_MANIFEST}: компонент {component} не сверяется по "
                          "тексту - его имя лицензии никто не проверяет")

    reasons = {str(item.get("component") or ""): str(item.get("reason") or "").strip()
               for item in not_required}
    for component, reason in reasons.items():
        if not reason:
            errors.append(f"{LICENSES_MANIFEST}: {component} назван без текста без "
                          "причины - условие стороны молча пропущено")
        if component in covered:
            errors.append(f"{LICENSES_MANIFEST}: {component} одновременно назван с "
                          "текстом и без текста")
    for component in LICENSES_OF:
        if component not in covered and component not in reasons:
            errors.append(f"текст лицензии не собран для {component}: распространяемый "
                          "состав exe не покрыт своими лицензиями")

    summary = {
        "dir": LICENSES_DIR,
        "manifest": LICENSES_MANIFEST,
        "collected": str(manifest.get("collected") or ""),
        "components": len(entries),
        "files": len(files),
        "bytes": sum(len(body) for body in files.values()),
        "notRequired": sorted(reasons),
        "note": ("тексты кладутся байт-в-байт из установленного дистрибутива или с "
                 "upstream по названному URL; в рантайме и в CI ничего не скачивается"),
    }
    if not summary["collected"]:
        errors.append(f"{LICENSES_MANIFEST}: не названа дата, когда тексты собраны")
    return files, errors, summary


def claim_hit(pattern: re.Pattern, line: str, match: re.Match) -> bool:
    """Совпадение считается утверждением, а не честным отрицанием или вопросом.

    «не поставляет средства обхода», «программа не проверяет возраст» и
    вопрос «Вы поставляете инструменты обхода?» - это то, что проект говорит
    о себе правду; запретной формулировкой они не становятся.
    """
    if "?" in line:
        return False
    before = line[max(0, match.start() - 15):match.start()].lower()
    return not (before.startswith("не ") or "не " in before or "нет " in before
                or before.endswith("не") or before.endswith("ни"))


def neutral_checks(bodies: dict[str, str]) -> list[str]:
    """Публичные тексты пакета: имя/домены взрослой площадки и запретные утверждения."""
    errors: list[str] = []
    for name, text in bodies.items():
        for index, line in enumerate(text.splitlines(), 1):
            if ADULT_NAME.search(line) or ADULT_DOMAINS.search(line):
                errors.append(f"{name}:{index}: название или домен взрослой площадки "
                              "в публичном тексте пакета - нейтральная форма "
                              "«взрослая площадка»")
            for pattern, reason in FORBIDDEN_CLAIMS:
                for match in pattern.finditer(line):
                    if claim_hit(pattern, line, match):
                        errors.append(f"{name}:{index}: {reason}: "
                                      f"«{match.group(0)[:60]}»")
    return errors


def statements_checks(bodies: dict[str, str]) -> list[str]:
    """Обязательные утверждения: отсутствие названо файлом, а не «тихо прошло»."""
    errors: list[str] = []
    for name, needles in STATEMENTS.items():
        text = bodies.get(name)
        if text is None:
            continue
        absent = [needle for needle in needles if needle not in text]
        if absent:
            errors.append(f"{name}: нет обязательных формулировок {absent} - пакет "
                          "передаёт условия не полностью")
    return errors


def checks(bodies: dict[str, str]) -> list[str]:
    """Все сверки пакета: отказ называется причиной, молчания нет."""
    errors = license_checks(bodies["LICENSE"])
    errors += notices_checks(bodies["THIRD_PARTY_NOTICES.md"],
                             read(REQUIREMENTS).decode("utf-8"))
    errors += neutral_checks(bodies)
    errors += statements_checks(bodies)
    return errors


def manifest(bodies: dict[str, bytes], license_texts_summary: dict) -> dict:
    return {
        "tool": "tools/build_legal_pack.py",
        "note": ("пак читается из репозитория, из сети ничего не скачивается; "
                 "рядом с exe уезжают текст условий лицензии, NOTICE, source offer, "
                 "уведомления о третьих сторонах, правила использования, FAQ и "
                 "тексты лицензий бандла"),
        "license": {
            "spdx": CANONICAL_SPDX,
            "canonicalFile": CANONICAL_FILE,
            "canonicalSha256": CANONICAL_SHA256,
            "source": CANONICAL_SOURCE,
            "fetched": CANONICAL_FETCHED,
            "copyright": "Copyright (C) 2026 vilminessa",
            "notice": "NOTICE",
        },
        "licenseTexts": license_texts_summary,
        "files": {name: {"bytes": len(body), "sha256": sha256_bytes(body)}
                  for name, body in sorted(bodies.items())},
        "archive": ZIP_NAME,
    }


def build(check_only: bool, want_zip: bool) -> tuple[int, list[str]]:
    bodies: dict[str, str] = {}
    raw: dict[str, bytes] = {}
    try:
        for name in PACK_FILES:
            body = read(name)
            raw[name] = body
            bodies[name] = body.decode("utf-8", "replace")
    except ValueError as exc:
        return 1, [str(exc)]

    # Тексты лицензий бандла уезжают по карте: она же и список, и пины.
    texts, text_errors, summary = license_texts()
    for name, body in texts.items():
        raw[name] = body
        bodies[name] = body.decode("utf-8", "replace")
    # Карта текстов тоже уезжает: получатель должен видеть, откуда взят каждый
    # текст и какой он байт-в-байт, а не просто «лицензии приложены».
    try:
        raw[LICENSES_MANIFEST] = read(LICENSES_MANIFEST)
    except ValueError as exc:  # карта уже сверена - повторная читка называет причину
        return 1, text_errors + [str(exc)]

    try:
        errors = checks(bodies)
    except ValueError as exc:  # сверка требует requirements.txt - отказ назван
        return 1, [str(exc)]
    errors += text_errors
    if errors:
        return 1, errors

    if check_only:
        print(f"юр-пак проверен: файлов {len(raw)}, из них текстов лицензий бандла "
              f"{summary['files']} ({summary['components']} компонентов, "
              f"{summary['bytes']} байт, без текста названо "
              f"{len(summary['notRequired'])} с причиной), текст лицензии совпадает с "
              f"каноническим ({CANONICAL_SPDX}), уведомления покрывают "
              f"{len(LICENSES_OF)} компонентов и прямые зависимости, публичные "
              "тексты нейтральны")
        return 0, []

    DIST.mkdir(parents=True, exist_ok=True)
    for name, body in raw.items():
        target = DIST / name
        # Пути в пакете - те же, что в репозитории (docs/, ui_src/vendor/),
        # поэтому промежуточный каталог создаётся вместе с вложенным.
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    (DIST / "manifest.json").write_text(
        json.dumps(manifest(raw, summary), ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"собрано: {DIST} ({len(raw)} файла плюс manifest.json; текстов лицензий "
          f"бандла {summary['files']} плюс карта; пути внутри - те же, что в "
          "репозитории)")
    if want_zip:
        zip_path = DIST / ZIP_NAME
        # Список берётся до создания архива и без самого архива: иначе zipfile
        # читает собственный растущий файл и сборка виснет.
        members = [name for name in sorted(DIST.rglob("*"))
                   if name.is_file() and name != zip_path]
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as pack:
            for name in members:
                pack.write(name, name.relative_to(DIST).as_posix())
        print(f"архив: {zip_path} ({zip_path.stat().st_size} байт)")
    return 0, []


def main(argv: list[str]) -> int:
    code, errors = build("--check" in argv, "--zip" in argv)
    for line in errors:
        print(f"отказ: {line}", file=sys.stderr)
    if code:
        print("юр-пак не собран: причины названы выше - молчания нет", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
