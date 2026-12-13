"""Чистая логика субтитров (S1): форматы, имена дорожек, ключ кэша.

Модуль намеренно без сети, БД и внешних зависимостей - только stdlib: его
зовут и воркер субтитров, и UI, и тесты, а правила форматов должны жить в
одном месте.

Что внутри:
  * разбор VTT/SRT в cue [{start, end, text}] - терпимо к BOM, CRLF,
    пустым и битым блокам, отсутствующему индексу, многострочному тексту,
    настройкам cue и блокам NOTE/STYLE/REGION;
  * сборка VTT/SRT обратно (секунды -> HH:MM:SS.mmm / HH:MM:SS,mmm);
  * нормализация: end > start, обрезка перекрытий, пустые cue, потолок
    длительности, перенос строк (<= 2 x 42 символа), cps и подсказки;
  * декодирование байтов: utf-8-sig -> cp1251 -> replace с честным именем
    полученной кодировки;
  * схема имён sidecar и next_version;
  * tracks_of(files) - дорожки видео из строк files (format_json главнее
    имени, имя - fallback);
  * cache_key - sha256 структурной JSON-сериализации входа задачи;
  * движки: интерфейсы AsrEngine/Translator, EngineUnavailable, фейковые
    реализации и реестры имён; реальные движки (faster-whisper, OPUS-MT)
    живут в app/asr.py и app/translate.py и дополняют реестры из фасада -
    сам модуль остаётся чистым и без внешних пакетов.

Схема имён (design 13.12):

    <stem>.<lang>.asr.v<n>.vtt        распознавание, origin=asr
    <stem>.<src>-<tgt>.mt.v<n>.vtt    перевод, origin=mt

Коды языков - только белый список [A-Za-z0-9-]{2,15} (без точек и
разделителей пути: кусок имени никогда не станет путём). Коды приводятся к
нижнему регистру - язык сравнивается без учёта регистра.
"""

from __future__ import annotations

import codecs
import hashlib
import json
import math
import re
import wave
from typing import Any, Iterable, Mapping

MAX_LINE = 42          # символов в строке субтитра - стандарт читаемости
MAX_LINES = 2          # строк на cue
MAX_DURATION = 7.0     # секунд на cue: дольше глаз не держит
MAX_CPS = 20.0         # символов в секунду: быстрее - не прочитать

CODE_RE = re.compile(r"[A-Za-z0-9-]{2,15}")


# --- время ---------------------------------------------------------------

_TS_RE = re.compile(r"(?:(\d{1,4}):)?(\d{1,2}):(\d{1,2})[.,](\d{1,3})")


def _seconds(value: Any) -> float | None:
    """Число секунд или None: мусор, NaN и бесконечность не проходят."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _parse_ts(value: str) -> float | None:
    match = _TS_RE.search(value or "")
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4).ljust(3, "0"))
    return round(hours * 3600 + minutes * 60 + seconds + millis / 1000, 3)


def _to_ms(seconds: Any) -> int:
    value = _seconds(seconds)
    if value is None:
        return 0
    return max(0, int(round(value * 1000)))


def format_timestamp(seconds: Any, *, srt: bool = False) -> str:
    """Секунды -> HH:MM:SS.mmm (VTT) или HH:MM:SS,mmm (SRT)."""
    millis = _to_ms(seconds)
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    separator = "," if srt else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def format_timestamp_vtt(seconds: Any) -> str:
    return format_timestamp(seconds)


def format_timestamp_srt(seconds: Any) -> str:
    return format_timestamp(seconds, srt=True)


# --- разбор --------------------------------------------------------------

_VTT_SKIP = ("NOTE", "STYLE", "REGION")
_FORMATS = ("auto", "vtt", "srt")


def _blocks(text: str) -> list[list[str]]:
    """Текст -> блоки строк, разделённые пустыми строками (CRLF/CR/BOM - ок)."""
    lines = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _parse_block(block: list[str], fmt: str) -> dict | None:
    lines = list(block)
    if lines and lines[0].strip().upper().startswith("WEBVTT"):
        lines = lines[1:]
        while lines and re.match(r"^[A-Za-z][\w-]*\s*:", lines[0]):
            lines = lines[1:]           # метаданные шапки: Kind, Language, ...
    if not lines:
        return None
    first = lines[0].strip()
    word = first.split()[0].upper() if first.split() else ""
    if fmt != "srt" and word in _VTT_SKIP:
        return None                     # NOTE/STYLE/REGION - не cue
    arrow = next((index for index, line in enumerate(lines) if "-->" in line), None)
    if arrow is None:
        return None                     # просто текст (идентификатор без cue)
    left, _, right = lines[arrow].partition("-->")
    start, end = _parse_ts(left), _parse_ts(right)
    if start is None or end is None:
        return None                     # битый таймкод - блок пропускается
    text_lines = [line.rstrip() for line in lines[arrow + 1:]]
    while text_lines and not text_lines[0].strip():
        text_lines.pop(0)
    while text_lines and not text_lines[-1].strip():
        text_lines.pop()
    return {"start": start, "end": end, "text": "\n".join(text_lines)}


def _parse(text: str, fmt: str = "auto") -> list[dict]:
    if fmt not in _FORMATS:
        raise ValueError(f"формат только {_FORMATS}: {fmt!r}")
    cues = []
    for block in _blocks(text):
        cue = _parse_block(block, fmt)
        if cue is not None:
            cues.append(cue)
    return cues


def parse_vtt(text: str) -> list[dict]:
    """VTT -> cue; терпим к пустым/битым блокам, настройкам cue и шапке."""
    return _parse(text, "vtt")


def parse_srt(text: str) -> list[dict]:
    """SRT -> cue; индекс необязателен, пустые блоки пропускаются."""
    return _parse(text, "srt")


def parse_subtitles(text: str) -> list[dict]:
    """Авто: общий разбор VTT/SRT (форматы различаются только сборкой)."""
    return _parse(text, "auto")


# --- байты ---------------------------------------------------------------

def decode_bytes(data: bytes) -> tuple[str, str]:
    """Байты субтитра -> (текст, честное имя кодировки).

    Порядок: utf-8-sig -> cp1251 -> cp1251 с заменой. Имя в ответе - то,
    чем реально декодировано: "utf-8", "utf-8-sig" (был BOM), "cp1251",
    "cp1251-replace" (часть байтов не прочиталась и заменена).
    """
    raw = bytes(data or b"")
    has_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        return raw.decode("utf-8-sig"), "utf-8-sig" if has_bom else "utf-8"
    except UnicodeDecodeError:
        pass
    payload = raw[len(codecs.BOM_UTF8):] if has_bom else raw
    try:
        return payload.decode("cp1251"), "cp1251"
    except UnicodeDecodeError:
        pass
    return payload.decode("cp1251", "replace"), "cp1251-replace"


def parse_bytes(data: bytes, fmt: str = "auto") -> tuple[list[dict], str]:
    """Байты -> (cue, имя кодировки); fmt - "auto"/"vtt"/"srt"."""
    text, encoding = decode_bytes(data)
    return _parse(text, fmt), encoding


# --- сборка --------------------------------------------------------------

def _cue_text(cue: Mapping) -> str:
    text = str(cue.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    # Канон: без хвостовых пробелов и пустых строк внутри cue - иначе
    # пустая строка разорвала бы блок при обратном разборе.
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line.strip())


def _cue_span(cue: Mapping) -> tuple[float, float] | None:
    start, end = _seconds(cue.get("start")), _seconds(cue.get("end"))
    if start is None or end is None or end <= start:
        return None
    return max(0.0, start), end


def build_vtt(cues: Iterable[Mapping]) -> str:
    """Cue -> VTT. Пустые и невалидные (end <= start) cue пропускаются."""
    out = ["WEBVTT", ""]
    for cue in cues or []:
        span = _cue_span(cue)
        text = _cue_text(cue)
        if span is None or not text.strip():
            continue
        out.append(f"{format_timestamp(span[0])} --> {format_timestamp(span[1])}")
        out.append(text)
        out.append("")
    return "\n".join(out)


def build_srt(cues: Iterable[Mapping]) -> str:
    """Cue -> SRT с нумерацией; пустые и невалидные cue пропускаются."""
    out: list[str] = []
    index = 0
    for cue in cues or []:
        span = _cue_span(cue)
        text = _cue_text(cue)
        if span is None or not text.strip():
            continue
        index += 1
        out.append(str(index))
        out.append(f"{format_timestamp_srt(span[0])} --> {format_timestamp_srt(span[1])}")
        out.append(text)
        out.append("")
    return "\n".join(out)


# --- перенос строк -------------------------------------------------------

_CONJUNCTIONS = frozenset({
    "и", "а", "но", "или", "что", "чтобы", "как", "когда", "если", "пока",
    "потому", "поэтому", "чем", "где",
    "and", "but", "or", "because", "while", "when", "if", "that", "which", "so",
})
_SENTENCE_END = (".", "!", "?", "…")
_SOFT_END = (",", ";", ":", "—", "-")


def _greedy_lines(words: list[str], max_line: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if current and len(candidate) > max_line:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _best_split(words: list[str], max_line: int) -> int | None:
    """Лучшая точка разрыва на 2 строки: пунктуация > союз > баланс."""
    best: tuple[tuple[int, int], int] | None = None
    for k in range(1, len(words)):
        left = " ".join(words[:k])
        right = " ".join(words[k:])
        if len(left) > max_line or len(right) > max_line:
            continue
        prev, nxt = words[k - 1], words[k]
        if prev.endswith(_SENTENCE_END):
            rank = 3
        elif prev.endswith(_SOFT_END):
            rank = 2
        elif nxt.lower().strip(".,!?;:") in _CONJUNCTIONS:
            rank = 1
        else:
            rank = 0
        score = (rank, -abs(len(left) - len(right)))
        if best is None or score > best[0]:
            best = (score, k)
    return best[1] if best else None


def wrap_text(text: str, *, max_line: int = MAX_LINE, max_lines: int = MAX_LINES) -> str:
    """Разложить текст на строки <= max_line, по возможности <= max_lines.

    Приоритет переноса: конец предложения, другая пунктуация, союз, и лишь
    потом баланс строк. Если текст не влезает в max_lines - строк будет
    больше: терять слова нельзя (переполнение видно в hints()).
    """
    words = str(text or "").split()
    if not words:
        return ""
    if max_line < 1:
        return " ".join(words)
    joined = " ".join(words)
    if len(joined) <= max_line:
        return joined
    if max_lines >= 2:
        split = _best_split(words, max_line)
        if split is not None:
            return "\n".join([" ".join(words[:split]), " ".join(words[split:])])
    return "\n".join(_greedy_lines(words, max_line))


# --- нормализация --------------------------------------------------------

def _round(value: float) -> float:
    return round(value, 3)


def normalize_cues(cues: Iterable[Mapping], *, max_duration: float = MAX_DURATION,
                   min_gap: float = 0.0, max_line: int = MAX_LINE,
                   max_lines: int = MAX_LINES) -> list[dict]:
    """Привести cue к пригодному для показа виду.

    По порядку: выбросить битые (NaN, end <= start) и пустые, отсортировать
    по началу, обрезать длительность потолком max_duration, срезать
    перекрытия (следующий start >= предыдущий end + min_gap), перенести
    длинные строки. Cue, который перекрытием съеден целиком, выбрасывается.
    """
    prepared: list[dict] = []
    for cue in cues or []:
        start, end = _seconds(cue.get("start")), _seconds(cue.get("end"))
        if start is None or end is None:
            continue
        start = max(0.0, start)
        if end <= start:
            continue
        text = str(cue.get("text") or "").strip("\n")
        if not text.strip():
            continue
        if max_duration is not None and max_duration > 0 and end - start > max_duration:
            end = start + max_duration
        prepared.append({"start": start, "end": end, "text": text})
    prepared.sort(key=lambda item: (item["start"], item["end"]))
    gap = max(0.0, float(min_gap or 0))
    result: list[dict] = []
    previous_end: float | None = None
    for cue in prepared:
        start, end = cue["start"], cue["end"]
        if previous_end is not None and start < previous_end:
            start = previous_end + gap
        if end <= start:
            continue
        text = wrap_text(cue["text"], max_line=max_line, max_lines=max_lines)
        if not text:
            continue
        result.append({"start": _round(start), "end": _round(end), "text": text})
        previous_end = end
    return result


# --- читаемость ----------------------------------------------------------

def cue_cps(cue: Mapping) -> float:
    """Символов в секунду (переносы строк не считаются)."""
    start, end = _seconds(cue.get("start")), _seconds(cue.get("end"))
    if start is None or end is None or end <= start:
        return 0.0
    text = str(cue.get("text") or "").replace("\r", "").replace("\n", "")
    return len(text) / (end - start)


def hints(cues: Iterable[Mapping], *, max_cps: float = MAX_CPS,
          max_lines: int = MAX_LINES) -> list[dict]:
    """Подсказки по готовым cue: слишком быстро (cps) и слишком много строк."""
    found: list[dict] = []
    for index, cue in enumerate(cues or []):
        cps = cue_cps(cue)
        if cps > max_cps:
            found.append({"index": index, "kind": "cps",
                          "value": round(cps, 1), "limit": max_cps})
        lines = str(cue.get("text") or "").splitlines()
        if len(lines) > max_lines:
            found.append({"index": index, "kind": "lines",
                          "value": len(lines), "limit": max_lines})
    return found


# --- имена дорожек -------------------------------------------------------

_ORIGINS = ("asr", "mt")
_NAME_RE = re.compile(
    r"^(?P<video>.+)\.(?P<tag>[A-Za-z0-9-]{2,15})\."
    r"(?P<kind>asr|mt)\.v(?P<version>\d{1,4})\.(?P<ext>vtt|srt)$",
    re.IGNORECASE,
)
_PRIMARY = re.compile(r"[A-Za-z]{2,3}")
_TAG = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8})*")


def _code(value: Any) -> str | None:
    text = str(value or "").strip()
    if not CODE_RE.fullmatch(text):
        return None
    return text.lower()


def _origin(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    return text if text in _ORIGINS else None


def _version(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 9999 else None


def _split_mt(tag: str) -> tuple[str, str] | None:
    """'src-tgt' -> (src, tgt) с белым списком кодов.

    Неоднозначность вида zh-Hans-en решается в пользу простого целевого
    кода: цель - язык интерфейса, он обычно короткий.
    """
    candidates = []
    for index, char in enumerate(tag):
        if char != "-":
            continue
        left, right = tag[:index], tag[index + 1:]
        if _code(left) is None or _code(right) is None:
            continue
        rank = 0
        if _PRIMARY.fullmatch(right):
            rank += 2
        if _TAG.fullmatch(right):
            rank += 1
        if _TAG.fullmatch(left):
            rank += 1
        candidates.append((rank, index, left, right))
    if not candidates:
        return None
    _, _, left, right = max(candidates, key=lambda item: (item[0], item[1]))
    return _code(left), _code(right)


def parse_name(name: Any) -> dict | None:
    """Имя файла дорожки -> {video, kind, origin, lang, source_lang, version, ext}.

    Мусор (не по схеме) - None: разбор ничего не выдумывает.
    """
    base = re.split(r"[\\/]", str(name or ""))[-1].strip()
    match = _NAME_RE.match(base)
    if not match:
        return None
    kind = match.group("kind").lower()
    version = _version(match.group("version"))
    if version is None:
        return None
    parsed = {
        "video": match.group("video"),
        "kind": kind,
        "origin": kind,
        "lang": None,
        "source_lang": None,
        "version": version,
        "ext": match.group("ext").lower(),
    }
    if kind == "asr":
        lang = _code(match.group("tag"))
        if lang is None:
            return None
        parsed["lang"] = lang
    else:
        pair = _split_mt(match.group("tag"))
        if pair is None:
            return None
        parsed["source_lang"], parsed["lang"] = pair
    return parsed


def build_name(video: Any, kind: Any, lang: Any, version: Any,
               source_lang: Any = None) -> str:
    """Собрать имя sidecar.

    asr -> <stem>.<lang>.asr.v<n>.vtt
    mt  -> <stem>.<src>-<tgt>.mt.v<n>.vtt
    """
    stem = str(video or "").strip()
    if not stem or stem in (".", "..") or re.search(r'[\\/:*?"<>|\x00-\x1f]', stem):
        raise ValueError(f"имя видео не годится для файла: {video!r}")
    kind_text = str(kind or "").strip().lower()
    if kind_text not in _ORIGINS:
        raise ValueError(f"вид дорожки только asr/mt: {kind!r}")
    target = _code(lang)
    if target is None:
        raise ValueError(f"язык не по белому списку: {lang!r}")
    number = _version(version)
    if number is None:
        raise ValueError(f"версия - целое 1..9999: {version!r}")
    if kind_text == "asr":
        return f"{stem}.{target}.asr.v{number}.vtt"
    source = _code(source_lang)
    if source is None:
        raise ValueError(f"исходный язык не по белому списку: {source_lang!r}")
    return f"{stem}.{source}-{target}.mt.v{number}.vtt"


def next_version(names: Iterable[Any], video: Any, kind: Any, lang: Any) -> int:
    """Следующая свободная версия для (video, kind, lang): max + 1 или 1."""
    kind_text = str(kind or "").strip().lower()
    if kind_text not in _ORIGINS:
        raise ValueError(f"вид дорожки только asr/mt: {kind!r}")
    target = _code(lang)
    if target is None:
        raise ValueError(f"язык не по белому списку: {lang!r}")
    stem = str(video or "").strip()
    best = 0
    for name in names or []:
        parsed = parse_name(name)
        if parsed is None:
            continue
        if parsed["video"] != stem or parsed["kind"] != kind_text:
            continue
        if parsed["lang"] != target:
            continue
        best = max(best, parsed["version"])
    return best + 1


# --- дорожки видео -------------------------------------------------------

def _row_get(row: Any, *keys: str) -> Any:
    """Поле строки files: dict, sqlite3.Row и прочие mapping-подобные."""
    for key in keys:
        try:
            value = row[key]
        except (KeyError, IndexError, TypeError):
            continue
        if value is not None and value != "":
            return value
    return None


def _meta(raw: Any) -> dict:
    if isinstance(raw, Mapping):
        return dict(raw)
    if not raw:
        return {}
    try:
        value = json.loads(str(raw))
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def tracks_of(files: Iterable[Any]) -> list[dict]:
    """Дорожки субтитров видео из строк files (kind='subtitle').

    Строка - mapping (dict или sqlite3.Row) с ключами id/kind/path/format_json
    либо просто путь строкой. format_json главнее имени, но только валидными
    значениями: мусор в поле откатывается к разбору имени. Дорожка без языка
    и origin в список не попадает - показать её нечем. Порядок стабилен.
    """
    tracks: list[dict] = []
    for row in files or []:
        if isinstance(row, bytes):
            path_text, kind, file_id, meta = row.decode("utf-8", "replace"), None, None, {}
        elif isinstance(row, str):
            path_text, kind, file_id, meta = row, None, None, {}
        elif hasattr(row, "__getitem__"):
            path_text = str(_row_get(row, "path", "rel_path", "name") or "")
            kind = _row_get(row, "kind")
            file_id = _row_get(row, "id", "file_id")
            meta = _meta(_row_get(row, "format_json"))
        else:
            continue
        if kind is not None and str(kind).strip().lower() != "subtitle":
            continue
        if kind is None and not path_text.lower().endswith((".vtt", ".srt")):
            continue
        parsed = parse_name(path_text) or {}
        origin = _origin(meta.get("origin")) or parsed.get("origin")
        lang = _code(meta.get("lang")) or parsed.get("lang")
        source_lang = _code(meta.get("source_lang")) or parsed.get("source_lang")
        version = _version(meta.get("version")) or parsed.get("version")
        if origin is None or lang is None:
            continue
        engine = meta.get("engine")
        tracks.append({
            "file_id": file_id,
            "path": path_text or None,
            "origin": origin,
            "lang": lang,
            "source_lang": source_lang,
            "version": version,
            "engine": engine.strip() if isinstance(engine, str) and engine.strip() else None,
        })
    tracks.sort(key=lambda item: (item["lang"], item["origin"],
                                  item["version"] or 0,
                                  str(item["file_id"] or ""),
                                  str(item["path"] or "")))
    return tracks


# --- ключ кэша -----------------------------------------------------------

CACHE_FIELDS = ("source_hash", "kind", "lang", "source_lang",
                "engine", "engine_version", "settings_hash")
_CASE_FIELDS = ("kind", "lang", "source_lang")


def cache_payload(source_hash: Any, kind: Any, lang: Any, *,
                  source_lang: Any = None, engine: Any = None,
                  engine_version: Any = None, settings_hash: Any = None) -> dict:
    """Структурный вход ключа: фиксированные поля, None -> '', без регистра."""
    values = {
        "source_hash": source_hash, "kind": kind, "lang": lang,
        "source_lang": source_lang, "engine": engine,
        "engine_version": engine_version, "settings_hash": settings_hash,
    }
    payload = {}
    for field in CACHE_FIELDS:
        value = values[field]
        text = "" if value is None else str(value).strip()
        payload[field] = text.lower() if field in _CASE_FIELDS else text
    return payload


def cache_key(source_hash: Any, kind: Any, lang: Any, *,
              source_lang: Any = None, engine: Any = None,
              engine_version: Any = None, settings_hash: Any = None) -> str:
    """sha256 от структурной JSON-сериализации (ключи отсортированы).

    Один вход в любом порядке аргументов даёт один ключ; регистр
    языков/вида не важен - они и так сравниваются без учёта регистра.
    """
    payload = cache_payload(source_hash, kind, lang, source_lang=source_lang,
                            engine=engine, engine_version=engine_version,
                            settings_hash=settings_hash)
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


# --- движки распознавания и перевода --------------------------------------

class SubtitleCancelled(Exception):
    """Прогон остановлен stop-событием: не ошибка, задание станет cancelled."""


class EngineUnavailable(RuntimeError):
    """Движок не готов: пакет или модель не на месте - причина названа.

    Реальные движки (app/asr.py, app/translate.py) импортируют тяжёлые
    пакеты лениво: отсутствие - это честный отказ текстом, а не ImportError
    наружу. Фасад проверяет его до очереди задания, воркер - в работе.
    """


# Папка весов моделей субтитров в профиле: человек кладёт их сам, сеть для
# этого не нужна. Имя одно на всех: движки, фасад и тесты.
SUBTITLE_MODELS_DIR_NAME = "subtitle-models"


class AsrEngine:
    """Распознавание речи: аудио 16 кГц mono -> cue [{start, end, text}]."""

    name = ""
    version = "0"

    def transcribe(self, audio_path, *, lang=None, stop=None,
                   on_segment=None) -> list[dict]:
        """Cue из аудио; stop проверяется между сегментами.

        on_segment(index, cue) - тик прогресса после готового сегмента.
        """
        raise NotImplementedError


class Translator:
    """Перевод cue: тайминги сохраняются, меняется только текст."""

    name = ""
    version = "0"

    def translate(self, cues, *, source_lang=None, target_lang=None,
                  stop=None, on_segment=None) -> list[dict]:
        """Переведённые cue в том же порядке и с теми же start/end."""
        raise NotImplementedError


def _wav_duration(path) -> float | None:
    """Длительность WAV по заголовку; битый файл - None (не ошибка)."""
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            if not rate:
                return None
            return handle.getnframes() / float(rate)
    except (OSError, EOFError, wave.Error):
        return None


class FakeAsrEngine(AsrEngine):
    """Фейковое распознавание: детерминированные cue по длительности.

    Реальные модели - следующий этап; фейк нужен, чтобы конвейер (аудио ->
    сегменты -> VTT -> сайдкар -> кэш) работал и проверялся целиком.
    Сегмент - до SEGMENT секунд, текст явно помечен как фейковый.
    """

    name = "fake"
    version = "0"
    SEGMENT = 5.0

    def transcribe(self, audio_path, *, lang=None, stop=None,
                   on_segment=None) -> list[dict]:
        duration = _wav_duration(audio_path)
        if duration is None or duration <= 0:
            count = 1
        else:
            count = max(1, int(math.ceil(duration / self.SEGMENT)))
        cues = []
        for index in range(count):
            if stop is not None and stop.is_set():
                raise SubtitleCancelled("остановлено до сегмента")
            start = round(index * self.SEGMENT, 3)
            end = (round(min(duration, start + self.SEGMENT), 3)
                   if duration else round(start + self.SEGMENT, 3))
            if end <= start:
                end = round(start + 1.0, 3)
            cue = {"start": start, "end": end,
                   "text": f"Фейковое распознавание {index + 1} "
                           f"({lang or 'auto'})"}
            cues.append(cue)
            if on_segment is not None:
                on_segment(index, cue)
        return cues


class FakeTranslator(Translator):
    """Фейковый перевод: тот же тайминг, текст с меткой целевого языка."""

    name = "fake"
    version = "0"

    def translate(self, cues, *, source_lang=None, target_lang=None,
                  stop=None, on_segment=None) -> list[dict]:
        out = []
        for index, cue in enumerate(cues or []):
            if stop is not None and stop.is_set():
                raise SubtitleCancelled("остановлено до сегмента перевода")
            text = str(cue.get("text") or "").strip()
            if not text:
                continue
            translated = {"start": cue.get("start"), "end": cue.get("end"),
                          "text": f"[{target_lang or '?'}] {text}"}
            out.append(translated)
            if on_segment is not None:
                on_segment(index, translated)
        return out


# Реестр движков: имя -> класс. Фейковые - всегда; реальные (faster-whisper,
# opus-mt) дополняет фасад (app/api/subtitles.py): здесь их нет, чтобы
# чистый модуль не зависел от app/asr.py/app/translate.py. Неизвестное
# имя - отказ, а не молчаливая подмена фейком.
ASR_ENGINES: dict[str, type] = {"fake": FakeAsrEngine}
TRANSLATORS: dict[str, type] = {"fake": FakeTranslator}
