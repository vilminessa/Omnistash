---
title: SUBTITLES-ENGINES - движки субтитров
tags: [area/product, kind/note, status/current]
updated: 2026-12-14
aliases: [SUBTITLES-ENGINES, Движки субтитров]
---

# Движки субтитров: faster-whisper и OPUS-MT

Этап M2/M3 плана субтитров: реальные движки стали **опцией**. Дефолт
по-прежнему фейковый (`fake`): конвейер (ffmpeg -> сегменты -> VTT ->
сайдкар -> кэш) работает и проверяется без моделей и без сети. Реальный
движок выбирается полем запроса `engine` или настройкой
`subtitle_asr_engine` / `subtitle_mt_engine`.

## Зависимости не поставляются

`requirements.txt` намеренно **не менялся**: решение о поставке
зависимостей - за человеком. Модули импортируют пакеты лениво и без них
честно отказывают текстом (`EngineUnavailable`) с именем пакета и
лицензией, а не `ImportError` наружу.

| Движок | Модуль | Пакеты (лицензия) |
| --- | --- | --- |
| Распознавание | `app/asr.py` | `faster-whisper` (MIT) |
| Перевод | `app/translate.py` | `ctranslate2` (MIT), `sentencepiece` (Apache-2.0), `huggingface_hub` (Apache-2.0) |

## Модели

Веса лежат в профиле: `%LOCALAPPDATA%\Omnistash\subtitle-models`
(`app.paths.profile_dir() / "subtitle-models"`). Сеть для работы не нужна.

- **ASR**: папка CTranslate2 с `model.bin` - либо прямо в `subtitle-models`,
  либо в подпапке. `faster-whisper` запускается с `word_timestamps=True`,
  `vad_filter=True`, язык берётся из задания (`lang`, иначе автоопределение).
- **Перевод**: папка на пару языков - `opus-mt-<src>-<tgt>` или
  `<src>-<tgt>` (например `opus-mt-ru-en`), внутри `model.bin`,
  `source.spm`, `target.spm`. Модели OPUS-MT (ru-en/en-ru) - веса CC-BY 4.0
  (Helsinki-NLP). Если папки нет, движок смотрит локальный кэш
  `huggingface_hub` строго без сети (`local_files_only`).
- Параметры перевода: CTranslate2 int8 на CPU, beam 4 (диапазон 2..4),
  потоки - по числу ядер (`intra_threads = os.cpu_count()`).

## Поведение

- Перевод идёт по cue: `start`/`end` не меняются, переводится только текст;
  многострочный текст cue перед переводом схлопывается в одну строку.
- Неизвестный движок, отсутствие пакета или модели - названный отказ до
  очереди задания (проверка `availability()`), а не тихое «ничего не
  сделано». Модель может пропасть позже - воркер тогда завершит задание
  `failed` с той же причиной.
- Проверка: `python -m unittest tests.test_asr tests.test_translate
  tests.test_subtitles_api tests.test_subtitles`. Тесты реального стека
  пропускаются (`skipUnless`), если пакет не установлен; сеть не
  используется.
