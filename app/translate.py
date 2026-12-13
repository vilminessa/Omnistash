"""Перевод субтитров: CTranslate2 (MIT) + OPUS-MT (веса CC-BY 4.0).

Пакеты ctranslate2, sentencepiece и huggingface_hub в поставку НЕ входят:
requirements.txt проекта не меняется - решение о поставке зависимостей за
человеком. Импорт ленивый, отсутствие честно называется текстом
(EngineUnavailable), а не ImportError наружу.

Модели OPUS-MT (ru-en/en-ru) - папки CTranslate2 int8 в профиле:
subtitle-models/opus-mt-<src>-<tgt> (или <src>-<tgt>); внутри model.bin,
source.spm, target.spm. Если в профиле модели нет, смотрим локальный кэш
huggingface_hub - строго без сети. Перевод идёт по cue: start/end не
меняются, переводится только текст.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from . import paths
from .subtitles import (SUBTITLE_MODELS_DIR_NAME, EngineUnavailable,
                        SubtitleCancelled, Translator)

NAME = "opus-mt"
# (пакет, лицензия): отказ называет каждый пропавший пакет честно.
PACKAGES = (("ctranslate2", "MIT"),
            ("sentencepiece", "Apache-2.0"),
            ("huggingface_hub", "Apache-2.0"))
BEAM_SIZE = 4          # 2..4: качество против скорости, 4 - верх диапазона


def _installed(name: str) -> bool:
    """Пакет установлен в это окружение (без импорта - дешёвая проверка)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _models_dir() -> Path:
    """Папка весов моделей субтитров в профиле (может быть пустой)."""
    return paths.profile_dir() / SUBTITLE_MODELS_DIR_NAME


def _pair(source_lang, target_lang) -> tuple[str, str] | None:
    """Основные коды пары: en-US -> en; мусор и пустота - None."""
    source = str(source_lang or "").strip().lower().split("-")[0]
    target = str(target_lang or "").strip().lower().split("-")[0]
    if not source or not target:
        return None
    return source, target


def _repo(source_lang: str, target_lang: str) -> str:
    """Имя репозитория OPUS-MT для пары - адрес модели и будущей доставки."""
    return f"Helsinki-NLP/opus-mt-{source_lang}-{target_lang}"


def _hub_snapshot(source_lang: str, target_lang: str) -> Path | None:
    """Локальный снапшот модели из кэша huggingface_hub - без сети.

    Доставка моделей - следующий шаг; но если человек уже качал OPUS-MT
    через huggingface_hub, снапшот лежит в кэше. local_files_only
    гарантирует: сеть не трогается, нет кэша - None.
    """
    if not _installed("huggingface_hub"):
        return None
    from huggingface_hub import snapshot_download
    try:
        return Path(snapshot_download(_repo(source_lang, target_lang),
                                      local_files_only=True))
    except Exception:  # noqa: BLE001 - кэша нет/битый: модели просто нет
        return None


def _model_dir(source_lang: str, target_lang: str) -> Path | None:
    """Папка модели пары: профиль главнее, локальный кэш hub - запасной."""
    root = _models_dir()
    for name in (f"{NAME}-{source_lang}-{target_lang}",
                 f"{source_lang}-{target_lang}"):
        candidate = root / name
        if (candidate / "model.bin").is_file():
            return candidate
    return _hub_snapshot(source_lang, target_lang)


def _stack():
    """Ленивый импорт стека перевода: (ctranslate2, sentencepiece).

    huggingface_hub проверяется здесь же (он нужен доставке моделей и
    локальному кэшу) и импортируется только там, где действительно нужен -
    в _hub_snapshot. Отсутствие любого пакета - один честный отказ.
    """
    missing = [f"{name} ({license})" for name, license in PACKAGES
               if not _installed(name)]
    if missing:
        raise EngineUnavailable(
            f"движок {NAME} недоступен: не установлены пакеты "
            + ", ".join(missing)
            + " - поставьте их сами (pip install ctranslate2 sentencepiece "
              "huggingface-hub); requirements.txt проекта намеренно не "
              "меняется")
    import ctranslate2
    import sentencepiece
    return ctranslate2, sentencepiece


def _sentencepiece(spm, path: Path):
    """Загрузчик SentencePiece: пропавший файл назван, а не проглочен."""
    if not path.is_file():
        raise EngineUnavailable(
            f"движок {NAME}: в модели нет токенизатора {path.name} ({path}) - "
            f"нужны source.spm и target.spm рядом с model.bin")
    return spm.SentencePieceProcessor(model_file=str(path))


def translated_cues(cues, translate_text, *, stop=None,
                    on_segment=None) -> list[dict]:
    """Cue -> переведённые cue: тайминги те же, меняется только текст.

    translate_text(text) -> str - сама пара (модель или фейк в тестах).
    Текст cue схлопывается в одну строку перед переводом (модель училась
    на предложениях), пустые cue пропускаются, stop проверяется между cue,
    on_segment(index, cue) - тик прогресса после готового перевода.
    """
    out: list[dict] = []
    for index, cue in enumerate(cues or []):
        if stop is not None and stop.is_set():
            raise SubtitleCancelled("остановлено до сегмента перевода")
        text = " ".join(str(cue.get("text") or "").split())
        if not text:
            continue
        translated = {"start": cue.get("start"), "end": cue.get("end"),
                      "text": str(translate_text(text) or "").strip()}
        if not translated["text"]:
            continue
        out.append(translated)
        if on_segment is not None:
            on_segment(index, translated)
    return out


class OpusMtTranslator(Translator):
    """OPUS-MT на CTranslate2: int8, beam 4, потоки по числу ядер.

    version - версия адаптера, а не модели: она участвует в ключе кэша,
    поэтому меняются параметры перевода - её надо поднять.
    """

    name = NAME
    version = "1"
    beam_size = BEAM_SIZE

    @classmethod
    def availability(cls) -> tuple[bool, str]:
        """(готов ли движок, причина отказа): модели зависят от пары языков.

        Пакеты проверяются здесь; модель конкретной пары - в translate():
        до запуска пара может быть неизвестна (source_lang из дорожки).
        """
        missing = [f"{name} ({license})" for name, license in PACKAGES
                   if not _installed(name)]
        if missing:
            return False, (
                f"движок {NAME} недоступен: не установлены пакеты "
                + ", ".join(missing)
                + " - поставьте их сами; requirements.txt проекта намеренно "
                  "не меняется")
        return True, ""

    def translate(self, cues, *, source_lang=None, target_lang=None,
                  stop=None, on_segment=None) -> list[dict]:
        ctranslate2, spm = _stack()
        pair = _pair(source_lang, target_lang)
        if pair is None:
            raise EngineUnavailable(
                f"движок {NAME}: нужны исходный и целевой язык")
        source, target = pair
        model_dir = _model_dir(source, target)
        if model_dir is None:
            raise EngineUnavailable(
                f"движок {NAME}: модель {_repo(source, target)} не найдена - "
                f"положите CTranslate2-модель OPUS-MT в "
                f"{_models_dir() / f'{NAME}-{source}-{target}'} "
                f"(model.bin, source.spm, target.spm)")
        source_sp = _sentencepiece(spm, model_dir / "source.spm")
        target_sp = _sentencepiece(spm, model_dir / "target.spm")
        translator = ctranslate2.Translator(
            str(model_dir), device="cpu", compute_type="int8",
            intra_threads=max(1, os.cpu_count() or 1))

        def translate_text(text: str) -> str:
            tokens = source_sp.encode(text, out_type=str)
            result = translator.translate_batch([tokens],
                                                beam_size=self.beam_size)
            return target_sp.decode(result[0].hypotheses[0])

        return translated_cues(cues, translate_text, stop=stop,
                               on_segment=on_segment)
