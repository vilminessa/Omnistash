"""Распознавание речи: faster-whisper (MIT) на CTranslate2.

Пакет faster-whisper в поставку НЕ входит: requirements.txt проекта не
меняется - решение о поставке зависимостей за человеком. Модуль поэтому
импортирует его лениво, а без пакета честно отказывает текстом с именем
пакета и лицензией (EngineUnavailable), а не ImportError наружу.

Модель - локальная папка CTranslate2 в профиле (subtitle-models): веса
человек кладёт сам, сеть в работе не нужна. word_timestamps и VAD включены:
тайминги слов точнее, а тишина не превращается в пустые cue. Язык - из
параметра: он приходит из задания (lang дорожки), None - автоопределение.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from . import paths
from .subtitles import (SUBTITLE_MODELS_DIR_NAME, AsrEngine, EngineUnavailable,
                        SubtitleCancelled)

PACKAGE = "faster_whisper"
NAME = "faster-whisper"
LICENSE = "MIT"


def _installed(name: str) -> bool:
    """Пакет установлен в это окружение (без импорта - дешёвая проверка)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _models_dir() -> Path:
    """Папка весов моделей субтитров в профиле (может быть пустой)."""
    return paths.profile_dir() / SUBTITLE_MODELS_DIR_NAME


def _model_path() -> Path | None:
    """Локальная модель CTranslate2: сама папка или подпапка с model.bin.

    Имена моделей человек выбирает сам, поэтому смотрим subtitle-models
    и одну вложенность: раскладка «модель прямо в папке» и «модель в
    подпапке» одинаково годятся. Сеть не трогаем - только диск.
    """
    root = _models_dir()
    candidates = [root]
    try:
        candidates += sorted(path for path in root.iterdir() if path.is_dir())
    except OSError:
        pass
    for candidate in candidates:
        if (candidate / "model.bin").is_file():
            return candidate
    return None


def _refusal() -> str:
    """Честный отказ: имя пакета и лицензия, без ImportError наружу."""
    return (f"движок {NAME} недоступен: пакет {NAME} ({LICENSE}) не "
            f"установлен - поставьте его сами (pip install faster-whisper); "
            f"requirements.txt проекта намеренно не меняется")


def cues_from_segments(segments, *, stop=None, on_segment=None) -> list[dict]:
    """Сегменты faster-whisper -> cue [{start, end, text}].

    stop проверяется между сегментами (отмена - SubtitleCancelled),
    on_segment(index, cue) - тик прогресса после готового сегмента.
    Пустые и нулевые сегменты пропускаются: показывать нечего.
    """
    cues: list[dict] = []
    for index, segment in enumerate(segments or []):
        if stop is not None and stop.is_set():
            raise SubtitleCancelled("остановлено до сегмента распознавания")
        text = str(getattr(segment, "text", "") or "").strip()
        if not text:
            continue
        start = round(float(getattr(segment, "start", 0.0) or 0.0), 3)
        end = round(float(getattr(segment, "end", 0.0) or 0.0), 3)
        if end <= start:
            continue
        cue = {"start": start, "end": end, "text": text}
        cues.append(cue)
        if on_segment is not None:
            on_segment(index, cue)
    return cues


class FasterWhisperEngine(AsrEngine):
    """faster-whisper на CTranslate2: word timestamps, VAD, язык параметром.

    version - версия адаптера, а не пакета: она участвует в ключе кэша,
    поэтому меняются параметры распознавания - её надо поднять.
    """

    name = NAME
    version = "1"

    @classmethod
    def availability(cls) -> tuple[bool, str]:
        """(готов ли движок, причина отказа) - проверка до очереди задания."""
        if not _installed(PACKAGE):
            return False, _refusal()
        if _model_path() is None:
            return False, (f"движок {NAME}: модель не найдена - положите "
                           f"веса CTranslate2 в {_models_dir()} "
                           f"(нужен model.bin)")
        return True, ""

    def transcribe(self, audio_path, *, lang=None, stop=None,
                   on_segment=None) -> list[dict]:
        ready, reason = self.availability()
        if not ready:
            raise EngineUnavailable(reason)
        model_path = _model_path()
        if model_path is None:      # модель пропала между проверкой и запуском
            raise EngineUnavailable(
                f"движок {NAME}: модель не найдена - {_models_dir()}")
        from faster_whisper import WhisperModel
        model = WhisperModel(str(model_path), device="cpu",
                             compute_type="int8")
        segments, _info = model.transcribe(
            str(audio_path), language=str(lang).strip() if lang else None,
            word_timestamps=True, vad_filter=True)
        return cues_from_segments(segments, stop=stop, on_segment=on_segment)
