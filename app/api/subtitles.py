"""Домен субтитров (S3): распознавание речи, перевод и удаление дорожек.

Работа - фоновый воркер по образцу лиц (app/api/faces.py): один поток на
домен, общий тяжёлый замок `Api._busy`, итог прогона в `runs` (kind
'subtitles'), живой прогресс - в `poll` и `subtitles_status`, отмена
проверяется между файлами и сегментами. Тяжёлые задания живут строками
`subtitle_jobs` (v23): воркер берёт их через repo.job_*, а повторный запуск
той же работы возвращает кэш, а не делает её заново.

Движки - узкие интерфейсы AsrEngine и Translator. Фейковые реализации
детерминированы, поэтому конвейер - извлечение аудио, нарезка, запись
сайдкара, кэш и отмена - проверяется целиком без моделей и без сети.
Реальные движки - опция: faster-whisper (app/asr.py) и OPUS-MT на
CTranslate2 (app/translate.py) регистрируются здесь же, но дефолт остаётся
фейковым. Выбор движка - настройка (subtitle_asr_engine /
subtitle_mt_engine) или поле запроса; неизвестный движок или недоступный
пакет/модель - названный отказ, а не тихое «ничего не сделано».

ffmpeg - внешний (downloader.find_ffmpeg, GPL не вшивается): без него
распознавание честно отказывает, а перевод идёт - ему нужен только текст.

Гейты: строки взрослой площадки требуют подтверждения 18+ (adult_confirm,
как у массовых операций), онлайн-перевод в этом шаге не настроен, модели
субтитров не построены (subtitle_models_start/stop честно отказывают).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
from pathlib import Path

from .. import downloader as downloader_mod
from .. import legal as legal_mod
from .. import paths
from .. import repo
from .. import subtitles as subtitles_mod
from ..asr import FasterWhisperEngine
# Движки живут в отдельных модулях (app/asr.py, app/translate.py), а чистый
# модуль логики (app/subtitles.py) держит только интерфейсы и фейки: иначе
# цикл импортов. Фасад читает реестры оттуда же, откуда воркер, и дополняет
# их реальными движками ниже.
from ..subtitles import (ASR_ENGINES, SUBTITLE_MODELS_DIR_NAME, TRANSLATORS,
                         FakeAsrEngine, FakeTranslator, SubtitleCancelled)
from ..translate import OpusMtTranslator

# Реальные движки - опция, а не дефолт: имена в реестрах, но выбор остаётся
# за настройкой (subtitle_asr_engine / subtitle_mt_engine) или запросом.
ASR_ENGINES.setdefault(FasterWhisperEngine.name, FasterWhisperEngine)
TRANSLATORS.setdefault(OpusMtTranslator.name, OpusMtTranslator)

# Временная папка извлечённого аудио: удаляется по файлу, профиль не мусорит.
SUBTITLE_WORK_DIR_NAME = "subtitle-work"

DEFAULT_ASR_ENGINE = "fake"
DEFAULT_MT_ENGINE = "fake"

# Частота и каналы аудио для распознавания: стандарт ASR-моделей.
ASR_SAMPLE_RATE = 16000
ASR_CHANNELS = 1

# Движки, которым нужна сеть: в этом шаге онлайн-перевод не настроен.
ONLINE_ENGINES = frozenset({"online", "google", "yandex", "deepl", "bing",
                           "mymemory"})


class SubtitleError(Exception):
    """Задание не выполнено: причина названа, работа не записана."""


# ---------------------------------------------------------------------- #
#  Инструменты: ffmpeg, файлы, хеши
# ---------------------------------------------------------------------- #

def _find_ffmpeg() -> str | None:
    """Внешний ffmpeg: PATH, bin программы, профиль (downloader - один путь)."""
    return downloader_mod.find_ffmpeg()


def _models_dir() -> Path:
    """Папка весов моделей субтитров в профиле (пока может быть пустой)."""
    return paths.profile_dir() / SUBTITLE_MODELS_DIR_NAME


def _model_files() -> list[Path]:
    """Файлы моделей на месте (пусто - моделей нет)."""
    folder = _models_dir()
    try:
        return sorted(path for path in folder.iterdir() if path.is_file())
    except OSError:
        return []


def _work_dir() -> Path:
    """Временная папка аудио в профиле: создаётся, чистится по файлам."""
    folder = paths.profile_dir() / SUBTITLE_WORK_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _source_hash(path) -> str:
    """Отпечаток исходника: содержимое дорожки или size+mtime медиа.

    Медиа бывает на гигабайты - читать его целиком на каждый запуск дорого,
    а size+mtime_ns ловит и правку, и перезапись. Текстовая дорожка мала -
    для неё честный sha256 содержимого.
    """
    stat = os.stat(path)
    if stat.st_size <= 8 * 1024 * 1024:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return hashlib.sha256(
        f"{stat.st_size}:{stat.st_mtime_ns}".encode("utf-8")).hexdigest()


def _settings_hash(config: dict) -> str:
    """Отпечаток настроек субтитров: меняются - меняется и кэш."""
    payload = {key: config.get(key) for key in sorted(config or {})
               if str(key).startswith("subtitle_")}
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _engine_name(request: dict, config: dict, key: str, default: str) -> str:
    """Имя движка: поле запроса главнее настройки, настройка - дефолта."""
    value = (request or {}).get("engine") or (config or {}).get(key) or default
    return str(value).strip().lower()


def _engine_refusal(engine_cls) -> str | None:
    """Причина отказа движка до очереди задания: пакет или модель не на месте.

    Фейковые движки проверки не требуют - у них нет availability(). Реальный
    движок проверяет себя сам (app/asr.py, app/translate.py) и возвращает
    честный текст, а не бросает ImportError.
    """
    check = getattr(engine_cls, "availability", None)
    if check is None:
        return None
    ready, reason = check()
    if ready:
        return None
    return str(reason or "движок недоступен")


def _atomic_write(path: Path, text: str) -> None:
    """Записать файл целиком: .part рядом, затем атомарный replace.

    Половина сайдкара не должна выглядеть готовой дорожкой: при отмене или
    ошибке .part удаляется, старое имя не трогается.
    """
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _run_process(command: list[str], stop) -> None:
    """Запуск ffmpeg с отменой: stop -> terminate, затем kill.

    Ожидание по 0.2 с: длинное извлечение аудио не держит «Стоп» до конца.
    """
    if stop is not None and stop.is_set():
        raise SubtitleCancelled("остановлено до запуска ffmpeg")
    try:
        proc = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        raise SubtitleError(f"ffmpeg не запустился: {exc}") from exc
    while True:
        try:
            _, stderr = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if stop is not None and stop.is_set():
                proc.terminate()
                try:
                    proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                raise SubtitleCancelled(
                    "остановлено во время извлечения аудио")
    if proc.returncode != 0:
        tail = " | ".join((stderr or "").strip().splitlines()[-3:])
        raise SubtitleError(
            f"ffmpeg не извлёк аудио (код {proc.returncode}): "
            f"{tail or 'без вывода'}")


def _extract_audio(ffmpeg: str, source_path, target_path, stop) -> None:
    """Аудио 16 кГц mono PCM WAV из медиафайла - один проход ffmpeg."""
    command = [
        ffmpeg, "-hide_banner", "-nostats", "-loglevel", "error", "-y",
        "-i", str(source_path), "-vn",
        "-ac", str(ASR_CHANNELS), "-ar", str(ASR_SAMPLE_RATE),
        "-c:a", "pcm_s16le", "-f", "wav", str(target_path),
    ]
    _run_process(command, stop)


def _bump(counter: dict, reason: str) -> None:
    counter[reason] = counter.get(reason, 0) + 1


def _track_summary(report: dict, skipped: dict) -> str:
    """Короткий итог запуска: что принято, что пропущено и почему."""
    parts = []
    if report["queued"]:
        parts.append(f"в работу {report['queued']}")
    if report["cached"]:
        parts.append(f"из кэша {report['cached']}")
    if report["already"]:
        parts.append(f"уже идёт {report['already']}")
    if skipped:
        reasons = ", ".join(f"{why}: {n}" for why, n in sorted(skipped.items()))
        parts.append(f"пропущено ({reasons})")
    return ", ".join(parts) or "нечего делать"


class SubtitlesMixin:
    """Субтитры: состояние, запуск ASR/MT, воркер, удаление дорожек."""

    # ------------------------------------------------------------------ #
    #  Состояние: живой воркер + счётчики базы
    # ------------------------------------------------------------------ #

    def _subtitles_state(self) -> dict:
        """Живое состояние воркера; создаётся лениво (вызывать под _lock)."""
        state = getattr(self, "_subs", None)
        if state is None:
            state = {"running": False, "done": 0, "total": 0, "job": 0,
                     "kind": "", "file": "", "segments": 0,
                     "summary": None, "error": None}
            self._subs = state
            self._subs_stop = threading.Event()
            self._subs_thread: threading.Thread | None = None
        return state

    def _subtitles_poll(self) -> dict:
        """Снимок воркера для poll: дешёвый, без запросов к базе."""
        with self._lock:
            state = getattr(self, "_subs", None)
            if state is None:
                return {"running": False, "done": 0, "total": 0, "job": 0,
                        "kind": "", "file": "", "segments": 0,
                        "summary": None, "error": None}
            return {"running": bool(state.get("running")),
                    "done": int(state.get("done") or 0),
                    "total": int(state.get("total") or 0),
                    "job": int(state.get("job") or 0),
                    "kind": str(state.get("kind") or ""),
                    "file": str(state.get("file") or ""),
                    "segments": int(state.get("segments") or 0),
                    "summary": state.get("summary"),
                    "error": state.get("error")}

    def _subtitles_close(self) -> None:
        """Остановить воркер перед закрытием базы (зовёт Api._close)."""
        stop = getattr(self, "_subs_stop", None)
        if stop is not None:
            stop.set()
        thread = getattr(self, "_subs_thread", None)
        if (thread is not None and thread.is_alive()
                and thread is not threading.current_thread()):
            thread.join(5.0)

    def subtitles_status(self, request=None) -> dict:
        """Состояние домена: ffmpeg, модели, прогон, прогресс и счётчики.

        Модели - факт папки профиля: «нет/есть» без обещаний. Прогресс -
        живой снимок воркера (done/total заданий, сегменты, текущий файл),
        счётчики - база: задания по статусам и число дорожек.
        """
        conn = self.db.conn
        counts: dict = {"jobs": 0, "queued": 0, "running": 0, "done": 0,
                        "failed": 0, "cancelled": 0, "skipped": 0,
                        "tracks": 0}
        for row in conn.execute(
                "SELECT status, COUNT(*) AS n FROM subtitle_jobs "
                "GROUP BY status"):
            counts[str(row["status"])] = int(row["n"])
            counts["jobs"] += int(row["n"])
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM files WHERE kind='subtitle' "
            "AND missing=0").fetchone()
        counts["tracks"] = int(row["n"])
        models = _model_files()
        with self._lock:
            state = self._subtitles_state()
            snapshot = {"running": bool(state.get("running")),
                        "done": int(state.get("done") or 0),
                        "total": int(state.get("total") or 0),
                        "job": int(state.get("job") or 0),
                        "kind": str(state.get("kind") or ""),
                        "file": str(state.get("file") or ""),
                        "segments": int(state.get("segments") or 0),
                        "summary": state.get("summary"),
                        "error": state.get("error")}
        return {
            "ok": True,
            "ffmpeg": bool(_find_ffmpeg()),
            "models": {"present": bool(models), "count": len(models)},
            "running": snapshot["running"],
            "progress": snapshot,
            "counts": counts,
            "summary": snapshot["summary"],
            "error": snapshot["error"],
        }

    # ------------------------------------------------------------------ #
    #  Гейты
    # ------------------------------------------------------------------ #

    def _subtitles_adult_gate(self, video_ids) -> dict | None:
        """Гейт 18+ для строк взрослой площадки: None - можно, иначе отказ."""
        ids = sorted({int(value) for value in video_ids or []})
        if not ids:
            return None
        if legal_mod.state().get("adult_ok"):
            return None
        adult = repo.count_adult(self.db.conn, ids)
        if not adult:
            return None
        self._log(f"Субтитры: {adult} строк взрослой площадки - нужно "
                  "подтверждение 18+")
        return {"ok": False, "adult_confirm": True,
                "error": "Есть строки взрослой площадки: подтвердите, что "
                         "вам есть 18 лет, и повторите"}

    def _subtitles_ids(self, request: dict, *keys) -> tuple[list[int], dict | None]:
        """Список id из первого непустого ключа: dedupe, мусор - отказ."""
        for key in keys:
            values = (request or {}).get(key)
            if values is None:
                continue
            if not isinstance(values, (list, tuple)):
                return [], {"ok": False, "error": f"{key}: нужен список id"}
            try:
                ids = [int(value) for value in values]
            except (TypeError, ValueError):
                return [], {"ok": False,
                            "error": f"{key}: id должны быть целыми"}
            return [value for value in dict.fromkeys(ids) if value > 0], None
        return [], None

    def _subtitles_limit(self, ids: list[int]) -> dict | None:
        if len(ids) > repo.BULK_LIMIT:
            return {"ok": False,
                    "error": f"слишком много id за раз: {len(ids)} "
                             f"(лимит {repo.BULK_LIMIT}) - разбейте на части"}
        return None

    # ------------------------------------------------------------------ #
    #  Запуск воркера: один поток, общий _busy
    # ------------------------------------------------------------------ #

    def _subtitles_start_worker(self) -> dict:
        """Поднять поток воркера: отказы называют, что мешает."""
        with self._lock:
            state = self._subtitles_state()
            if state.get("running"):
                return {"ok": False,
                        "error": "Обработка субтитров уже идёт"}
            if self._busy:
                return {"ok": False, "busy": True,
                        "error": "Занято: идёт другая тяжёлая операция - "
                                 "дождитесь её конца"}
            self._subs_stop.clear()
            state.update({"running": True, "done": 0, "total": 0, "job": 0,
                          "kind": "", "file": "", "segments": 0,
                          "summary": None, "error": None})
            self._busy = True
            self._status = "Субтитры…"
            thread = threading.Thread(target=self._subtitles_worker,
                                      name="omnistash-subtitles", daemon=True)
            self._subs_thread = thread
        try:
            thread.start()
        except RuntimeError as exc:
            with self._lock:
                state.update({"running": False, "error": str(exc)})
                self._busy = False
                self._status = "Ошибка запуска субтитров"
            return {"ok": False, "error": f"поток не запустился: {exc}"}
        return {"ok": True}

    def _subtitles_stop(self) -> dict:
        """Попросить воркер остановиться между файлами/сегментами."""
        with self._lock:
            state = self._subtitles_state()
            thread = getattr(self, "_subs_thread", None)
        if (not state.get("running") or thread is None
                or not thread.is_alive()):
            return {"ok": False, "error": "Обработка субтитров не идёт"}
        self._subs_stop.set()
        self._log("Субтитры: остановка запрошена")
        return {"ok": True}

    def _subtitles_job_outcome(self, job: dict, **key) -> str:
        """Судьба строки задания: cached | queued.

        done с живым выходом - кэш; done без файла и running от прошлого
        запуска сбрасываются, а вызывающий повторно зовёт repo.job_create:
        тот переиспользует строку (итоговые статусы), иначе работа никогда
        бы не повторилась.
        """
        conn = self.db.conn
        if job.get("status") == "done":
            if repo.job_find_cache(conn, **key) is not None:
                return "cached"
            repo.job_finish(conn, int(job["id"]), "failed",
                            error="готовый файл пропал: задание повторено")
        elif job.get("status") == "running":
            repo.job_finish(conn, int(job["id"]), "cancelled",
                            error="прервано: задание осталось от прошлого запуска")
        return "queued"

    # ------------------------------------------------------------------ #
    #  ASR: старт/стоп
    # ------------------------------------------------------------------ #

    def subtitle_generate_start(self, request=None) -> dict:
        """Поставить распознавание речи в работу (ASR -> VTT-сайдкар).

        ids/video_ids - видео библиотеки; lang - язык результата; engine
        необязателен (иначе настройка subtitle_asr_engine, потом fake).
        Без ffmpeg - названный отказ: извлечь аудио нечем.
        """
        request = request or {}
        with self._lock:
            if self._subtitles_state().get("running"):
                return {"ok": False,
                        "error": "Обработка субтитров уже идёт"}
        ids, error = self._subtitles_ids(request, "ids", "video_ids")
        if error:
            return error
        if not ids:
            return {"ok": False, "error": "Не выбраны видео"}
        limit = self._subtitles_limit(ids)
        if limit:
            return limit
        gate = self._subtitles_adult_gate(ids)
        if gate:
            return gate
        lang = str(request.get("lang") or "").strip().lower()
        if not lang:
            return {"ok": False, "error": "Не указан язык субтитров (lang)"}
        try:
            subtitles_mod.build_name("probe", "asr", lang, 1)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        config = self._current_settings()
        engine_name = _engine_name(request, config, "subtitle_asr_engine",
                                   DEFAULT_ASR_ENGINE)
        engine_cls = ASR_ENGINES.get(engine_name)
        if engine_cls is None:
            return {"ok": False, "engine": engine_name,
                    "error": f"неизвестный движок распознавания: {engine_name}"}
        refusal = _engine_refusal(engine_cls)
        if refusal:
            return {"ok": False, "engine": engine_name, "error": refusal}
        if not _find_ffmpeg():
            return {"ok": False, "ffmpeg": False,
                    "error": "ffmpeg не найден: распознавание речи требует "
                             "извлечения аудио - установите ffmpeg"}
        conn = self.db.conn
        engine_version = str(getattr(engine_cls, "version", "0"))
        settings_hash = _settings_hash(config)
        report = {"queued": 0, "cached": 0, "already": 0}
        skipped: dict = {}
        job_ids: list[int] = []
        for video_id in ids:
            video = conn.execute(
                "SELECT id, media_kind FROM videos WHERE id=?",
                (video_id,)).fetchone()
            if video is None:
                _bump(skipped, "видео нет")
                continue
            if video["media_kind"] == "image":
                _bump(skipped, "фото: речи нет")
                continue
            source = conn.execute(
                "SELECT id, path FROM files WHERE video_id=? AND kind='video' "
                "AND missing=0 ORDER BY id LIMIT 1", (video_id,)).fetchone()
            if source is None:
                _bump(skipped, "нет медиафайла")
                continue
            try:
                source_hash = _source_hash(source["path"])
            except OSError as exc:
                _bump(skipped, f"файл недоступен: {exc}")
                continue
            key = {"kind": "asr", "lang": lang, "source_lang": None,
                   "engine": engine_name, "engine_version": engine_version,
                   "settings_hash": settings_hash,
                   "source_hash": source_hash}
            try:
                job = repo.job_create(
                    conn, video_id, kind="asr", lang=lang, engine=engine_name,
                    engine_version=engine_version,
                    settings_hash=settings_hash, source_hash=source_hash,
                    source_file_id=int(source["id"]))
                outcome = self._subtitles_job_outcome(job, **key)
                if outcome != "queued":
                    report[outcome] += 1
                    continue
                job = repo.job_create(
                    conn, video_id, kind="asr", lang=lang, engine=engine_name,
                    engine_version=engine_version,
                    settings_hash=settings_hash, source_hash=source_hash,
                    source_file_id=int(source["id"]))
            except Exception as exc:  # noqa: BLE001 - строка не должна ронять пачку
                _bump(skipped, f"задание не создано: {exc}")
                continue
            report["queued"] += 1
            job_ids.append(int(job["id"]))
        result = {"ok": True, **report, "skipped": sum(skipped.values()),
                  "reasons": skipped, "jobs": job_ids, "engine": engine_name,
                  "lang": lang}
        if report["queued"]:
            started = self._subtitles_start_worker()
            if not started.get("ok"):
                result.update({"ok": False, "error": started.get("error")})
            else:
                self._log("Распознавание речи: " + _track_summary(report,
                                                                 skipped))
        elif not report["cached"] and not report["already"]:
            result.update({"ok": False,
                           "error": "Ничего не поставлено: "
                                    + _track_summary(report, skipped)})
        else:
            self._log("Распознавание речи: " + _track_summary(report,
                                                             skipped))
        return result

    def subtitle_generate_stop(self, request=None) -> dict:
        """Остановить распознавание: текущий файл не останется половиной."""
        return self._subtitles_stop()

    # ------------------------------------------------------------------ #
    #  MT: старт/стоп
    # ------------------------------------------------------------------ #

    def subtitle_translate_start(self, request=None) -> dict:
        """Перевести существующие дорожки по cue, сохраняя тайминги.

        file_ids/ids - строки files kind='subtitle'; lang - язык перевода;
        source_lang необязателен (берётся из метаданных дорожки или её языка).
        Онлайн-движок в этом шаге не настроен - названный отказ.
        """
        request = request or {}
        with self._lock:
            if self._subtitles_state().get("running"):
                return {"ok": False,
                        "error": "Обработка субтитров уже идёт"}
        file_ids, error = self._subtitles_ids(request, "file_ids", "ids")
        if error:
            return error
        if not file_ids:
            return {"ok": False, "error": "Не выбраны дорожки субтитров"}
        limit = self._subtitles_limit(file_ids)
        if limit:
            return limit
        marks = ",".join("?" * len(file_ids))
        rows = self.db.conn.execute(
            f"SELECT id, video_id, path, kind, format_json FROM files "
            f"WHERE id IN ({marks}) AND kind='subtitle'", file_ids).fetchall()
        if not rows:
            return {"ok": False, "error": "Дорожки субтитров не найдены"}
        gate = self._subtitles_adult_gate(
            [int(row["video_id"]) for row in rows])
        if gate:
            return gate
        lang = str(request.get("lang") or "").strip().lower()
        if not lang:
            return {"ok": False, "error": "Не указан язык перевода (lang)"}
        config = self._current_settings()
        engine_name = _engine_name(request, config, "subtitle_mt_engine",
                                   DEFAULT_MT_ENGINE)
        if engine_name in ONLINE_ENGINES:
            return {"ok": False, "engine": engine_name, "online": True,
                    "error": f"онлайн-перевод не настроен: движок "
                             f"{engine_name} требует сети и ключа - доступен "
                             "только локальный перевод (fake/opus-mt)"}
        translator_cls = TRANSLATORS.get(engine_name)
        if translator_cls is None:
            return {"ok": False, "engine": engine_name,
                    "error": f"неизвестный движок перевода: {engine_name}"}
        refusal = _engine_refusal(translator_cls)
        if refusal:
            return {"ok": False, "engine": engine_name, "error": refusal}
        conn = self.db.conn
        engine_version = str(getattr(translator_cls, "version", "0"))
        settings_hash = _settings_hash(config)
        report = {"queued": 0, "cached": 0, "already": 0}
        skipped: dict = {}
        job_ids: list[int] = []
        for row in rows:
            track = subtitles_mod.tracks_of([row])
            if not track:
                _bump(skipped, "дорожка без языка")
                continue
            track = track[0]
            source_lang = str(request.get("source_lang")
                              or track.get("source_lang")
                              or track.get("lang") or "").strip().lower()
            if not source_lang:
                _bump(skipped, "неизвестен исходный язык")
                continue
            if source_lang == lang:
                _bump(skipped, "язык перевода совпадает с исходным")
                continue
            try:
                subtitles_mod.build_name("probe", "mt", lang, 1,
                                         source_lang=source_lang)
            except ValueError as exc:
                _bump(skipped, str(exc))
                continue
            try:
                source_hash = _source_hash(row["path"])
            except OSError as exc:
                _bump(skipped, f"файл недоступен: {exc}")
                continue
            key = {"kind": "mt", "lang": lang, "source_lang": source_lang,
                   "engine": engine_name, "engine_version": engine_version,
                   "settings_hash": settings_hash,
                   "source_hash": source_hash}
            try:
                job = repo.job_create(
                    conn, int(row["video_id"]), kind="mt", lang=lang,
                    source_lang=source_lang, engine=engine_name,
                    engine_version=engine_version,
                    settings_hash=settings_hash, source_hash=source_hash,
                    source_file_id=int(row["id"]))
                outcome = self._subtitles_job_outcome(job, **key)
                if outcome != "queued":
                    report[outcome] += 1
                    continue
                job = repo.job_create(
                    conn, int(row["video_id"]), kind="mt", lang=lang,
                    source_lang=source_lang, engine=engine_name,
                    engine_version=engine_version,
                    settings_hash=settings_hash, source_hash=source_hash,
                    source_file_id=int(row["id"]))
            except Exception as exc:  # noqa: BLE001 - строка не роняет пачку
                _bump(skipped, f"задание не создано: {exc}")
                continue
            report["queued"] += 1
            job_ids.append(int(job["id"]))
        result = {"ok": True, **report, "skipped": sum(skipped.values()),
                  "reasons": skipped, "jobs": job_ids, "engine": engine_name,
                  "lang": lang}
        if report["queued"]:
            started = self._subtitles_start_worker()
            if not started.get("ok"):
                result.update({"ok": False, "error": started.get("error")})
            else:
                self._log("Перевод субтитров: " + _track_summary(report,
                                                                skipped))
        elif not report["cached"] and not report["already"]:
            result.update({"ok": False,
                           "error": "Ничего не поставлено: "
                                    + _track_summary(report, skipped)})
        else:
            self._log("Перевод субтитров: " + _track_summary(report, skipped))
        return result

    def subtitle_translate_stop(self, request=None) -> dict:
        """Остановить перевод: готовые cue остаются в .part, файл не выйдет."""
        return self._subtitles_stop()

    # ------------------------------------------------------------------ #
    #  Модели: в этом шаге честный отказ
    # ------------------------------------------------------------------ #

    def subtitle_models_start(self, request=None) -> dict:
        """Скачивание/установка моделей субтитров: ещё не построено."""
        models = _model_files()
        return {"ok": False, "built": False,
                "models": {"present": bool(models), "count": len(models)},
                "error": "не построено: модели субтитров - движки появятся "
                         "на следующем этапе"}

    def subtitle_models_stop(self, request=None) -> dict:
        """Остановка установки моделей: в этом шаге останавливать нечего."""
        return {"ok": False, "built": False,
                "error": "не построено: модели субтитров - останавливать "
                         "нечего"}

    # ------------------------------------------------------------------ #
    #  Удаление дорожек: строки files и файлы на диске
    # ------------------------------------------------------------------ #

    def subtitle_delete(self, request=None) -> dict:
        """Удалить дорожки субтитров (file_ids): строку индекса и файл.

        Задания, ссылавшиеся на файл выходом, отвязываются (SET NULL), а не
        удаляются: история работы остаётся. Чужие id не трогаются - они
        считаются пропуском, а не ошибкой всей пачки.
        """
        request = request or {}
        file_ids, error = self._subtitles_ids(request, "file_ids", "ids")
        if error:
            return error
        if not file_ids:
            return {"ok": False, "error": "Не выбраны дорожки субтитров"}
        limit = self._subtitles_limit(file_ids)
        if limit:
            return limit
        marks = ",".join("?" * len(file_ids))
        rows = self.db.conn.execute(
            f"SELECT id, video_id, path FROM files "
            f"WHERE id IN ({marks}) AND kind='subtitle'", file_ids).fetchall()
        gate = self._subtitles_adult_gate(
            [int(row["video_id"]) for row in rows])
        if gate:
            return gate
        conn = self.db.conn
        removed = 0
        gone = 0
        errors: list[str] = []
        for row in rows:
            path = str(row["path"] or "")
            if path:
                target = Path(path)
                if not target.is_file():
                    gone += 1
                try:
                    target.unlink(missing_ok=True)
                except OSError as exc:
                    errors.append(f"{path}: {exc}")
                    continue
            conn.execute("DELETE FROM files WHERE id=?", (int(row["id"]),))
            removed += 1
        self._log(f"Субтитры: удалено дорожек {removed}"
                  + (f", файлов уже не было {gone}" if gone else "")
                  + (f", ошибок {len(errors)}" if errors else ""))
        result = {"ok": True, "removed": removed, "gone": gone,
                  "skipped": len(file_ids) - len(rows), "errors": errors}
        if not removed and errors:
            result.update({"ok": False, "error": errors[0]})
        return result

    # ------------------------------------------------------------------ #
    #  Воркер: задания из subtitle_jobs, прогресс в poll, отмена
    # ------------------------------------------------------------------ #

    def _subtitles_segment(self, totals: dict) -> None:
        """Тик движка: сегмент готов - обновить прогресс в poll."""
        totals["segments"] = int(totals.get("segments") or 0) + 1
        with self._lock:
            state = self._subtitles_state()
            state["segments"] = totals["segments"]

    def _subtitles_worker(self) -> None:
        """Фон: очередь заданий -> каждое -> итог в runs и снимок в poll."""
        started = time.time()
        run_id = 0
        totals = {"done": 0, "skipped": 0, "failed": 0, "cancelled": 0,
                  "segments": 0}
        error = ""
        closing = getattr(self, "_closing", None)
        # Закрытие Api тоже взводит _subs_stop (Api._close ->
        # _subtitles_close), поэтому здесь одно событие: «Стоп» и «закрыть»
        # не расходятся.
        stop = self._subs_stop
        try:
            run_id = repo.start_run(self.db.conn, "subtitles")
            pending = self.db.conn.execute(
                "SELECT COUNT(*) AS n FROM subtitle_jobs "
                "WHERE status IN ('queued','running')").fetchone()["n"]
            with self._lock:
                self._subtitles_state()["total"] = int(pending)
            while not stop.is_set():
                job = repo.job_next(self.db.conn)
                if job is None:
                    break
                with self._lock:
                    state = self._subtitles_state()
                    state["job"] = int(job["id"])
                    state["kind"] = str(job["kind"])
                    state["file"] = str(job.get("source_file_id") or "")
                try:
                    outcome = self._subtitles_run_job(job, stop, totals)
                except SubtitleCancelled:
                    repo.job_finish(self.db.conn, int(job["id"]),
                                    "cancelled", error="остановлено")
                    totals["cancelled"] += 1
                    break
                except SubtitleError as exc:
                    repo.job_finish(self.db.conn, int(job["id"]), "failed",
                                    error=str(exc))
                    totals["failed"] += 1
                    self._log(f"Субтитры: задание {job['id']}: {exc}")
                except Exception as exc:  # noqa: BLE001 - фон не умирает молча
                    repo.job_finish(self.db.conn, int(job["id"]), "failed",
                                    error=f"{type(exc).__name__}: {exc}")
                    totals["failed"] += 1
                    self._log("Субтитры: задание упало: "
                              + traceback.format_exc(limit=3))
                else:
                    totals[outcome] = totals.get(outcome, 0) + 1
                with self._lock:
                    state = self._subtitles_state()
                    state["done"] = int(state.get("done") or 0) + 1
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            error = f"{type(exc).__name__}: {exc}"
            self._log("Субтитры: воркер упал: "
                      + traceback.format_exc(limit=3))

        parts = [f"готово {totals['done']}",
                 f"пропущено {totals['skipped']}"]
        if totals["failed"]:
            parts.append(f"ошибок {totals['failed']}")
        if totals["segments"]:
            parts.append(f"сегментов {totals['segments']}")
        body = ", ".join(parts)
        if error:
            summary, status = "Ошибка: " + error, "Ошибка субтитров"
        elif totals["cancelled"] or stop.is_set():
            summary, status = "Остановлено: " + body, "Остановлено"
        else:
            summary, status = "Готово: " + body, "Готово"
        with self._lock:
            state = self._subtitles_state()
            state.update({"running": False, "job": 0, "file": "",
                          "summary": summary, "error": error or None})
            self._busy = False
            self._status = status
        if run_id and not (closing is not None and closing.is_set()):
            try:
                stats = {"error": error} if error else {
                    **totals, "duration_s": round(time.time() - started, 3)}
                repo.finish_run(self.db.conn, run_id, stats)
            except Exception as exc:  # noqa: BLE001 - журнал не роняет воркер
                self._log(f"Журнал субтитров не закрыт: {exc}")
        self._log(summary)

    def _subtitles_run_job(self, job, stop, totals: dict) -> str:
        """Одно задание: asr или mt; возвращает done/skipped."""
        if stop.is_set():
            raise SubtitleCancelled()
        kind = str(job.get("kind") or "")
        if kind == "asr":
            return self._subtitles_run_asr(job, stop, totals)
        if kind == "mt":
            return self._subtitles_run_mt(job, stop, totals)
        raise SubtitleError(f"неизвестный вид задания: {kind}")

    def _subtitles_names(self, video_id: int, folder: Path,
                         stem: str) -> list[str]:
        """Имена дорожек видео для next_version: база плюс файлы папки.

        Папка важна не меньше базы: осиротевший сайдкар (строку удалили
        руками) не должен быть перезаписан новой версией с тем же именем.
        """
        names = [str(row["path"]) for row in self.db.conn.execute(
            "SELECT path FROM files WHERE video_id=? AND kind='subtitle'",
            (int(video_id),))]
        try:
            for entry in folder.iterdir():
                parsed = subtitles_mod.parse_name(entry.name)
                if parsed is not None and parsed["video"] == stem:
                    names.append(entry.name)
        except OSError:
            pass
        return names

    def _subtitles_store(self, job: dict, folder: Path, stem: str, kind: str,
                         lang: str, source_lang: str | None, version: int,
                         text: str) -> tuple[int, Path]:
        """Сайдкар на диск (.part -> replace) и строка files: (file_id, путь).

        Ошибка записи или индекса не оставляет ни половины файла, ни строки,
        которая врёт о пропавшем файле.
        """
        name = subtitles_mod.build_name(stem, kind, lang, version,
                                       source_lang=source_lang)
        path = folder / name
        _atomic_write(path, text)
        conn = self.db.conn
        try:
            stat = path.stat()
            meta = {"origin": kind, "lang": lang, "version": version,
                    "source_lang": source_lang,
                    "engine": job.get("engine"),
                    "engine_version": job.get("engine_version")}
            repo.record_file(
                conn, int(job["video_id"]), str(path), "subtitle",
                size=stat.st_size, mtime=stat.st_mtime,
                format_json=json.dumps(meta, ensure_ascii=False,
                                       sort_keys=True))
            row = conn.execute("SELECT id FROM files WHERE path=?",
                               (str(path),)).fetchone()
            if row is None:
                raise SubtitleError(
                    "сайдкар записан, но строка files не появилась")
            return int(row["id"]), path
        except BaseException:
            try:
                conn.execute("DELETE FROM files WHERE path=?", (str(path),))
            except Exception:  # noqa: BLE001 - уборка не должна скрывать ошибку
                pass
            path.unlink(missing_ok=True)
            raise

    def _subtitles_run_asr(self, job: dict, stop, totals: dict) -> str:
        """ASR одного видео: аудио ffmpeg -> движок -> VTT -> сайдкар."""
        conn = self.db.conn
        source = conn.execute("SELECT * FROM files WHERE id=?",
                              (job.get("source_file_id"),)).fetchone()
        if source is None or not source["path"]:
            raise SubtitleError("исходный медиафайл не найден в индексе")
        path = str(source["path"])
        if not os.path.isfile(path):
            raise SubtitleError(f"исходный файл пропал: {path}")
        video = conn.execute("SELECT media_kind FROM videos WHERE id=?",
                             (int(job["video_id"]),)).fetchone()
        if video is not None and video["media_kind"] == "image":
            raise SubtitleError("фото: речи для распознавания нет")
        ffmpeg = _find_ffmpeg()
        if not ffmpeg:
            raise SubtitleError(
                "ffmpeg не найден: аудио не извлечь")
        engine_cls = ASR_ENGINES.get(str(job.get("engine") or ""))
        if engine_cls is None:
            raise SubtitleError(
                f"неизвестный движок распознавания: {job.get('engine')}")
        work = Path(tempfile.mkdtemp(prefix="subs-", dir=str(_work_dir())))
        try:
            audio = work / "audio.wav"
            _extract_audio(ffmpeg, path, audio, stop)
            try:
                cues = engine_cls().transcribe(
                    audio, lang=job.get("lang"), stop=stop,
                    on_segment=lambda index, cue: self._subtitles_segment(
                        totals))
            except subtitles_mod.EngineUnavailable as exc:
                raise SubtitleError(str(exc)) from exc
        finally:
            shutil.rmtree(work, ignore_errors=True)
        cues = subtitles_mod.normalize_cues(cues)
        if not cues:
            repo.job_finish(conn, int(job["id"]), "skipped",
                            error="речь не распознана")
            return "skipped"
        stem = Path(path).stem
        lang = str(job["lang"])
        names = self._subtitles_names(int(job["video_id"]), Path(path).parent,
                                      stem)
        version = subtitles_mod.next_version(names, stem, "asr", lang)
        file_id, _out = self._subtitles_store(
            job, Path(path).parent, stem, "asr", lang, None, version,
            subtitles_mod.build_vtt(cues))
        repo.job_finish(conn, int(job["id"]), "done", output_file_id=file_id)
        return "done"

    def _subtitles_run_mt(self, job: dict, stop, totals: dict) -> str:
        """MT одной дорожки: cue с таймингами -> перевод -> VTT-сайдкар."""
        conn = self.db.conn
        source = conn.execute("SELECT * FROM files WHERE id=?",
                              (job.get("source_file_id"),)).fetchone()
        if source is None or not source["path"]:
            raise SubtitleError("исходная дорожка не найдена в индексе")
        path = str(source["path"])
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            raise SubtitleError(f"дорожка не читается: {exc}") from exc
        cues, _encoding = subtitles_mod.parse_bytes(data)
        if not cues:
            raise SubtitleError("в исходной дорожке нет читаемых cue")
        engine_cls = TRANSLATORS.get(str(job.get("engine") or ""))
        if engine_cls is None:
            raise SubtitleError(
                f"неизвестный движок перевода: {job.get('engine')}")
        try:
            translated = engine_cls().translate(
                cues, source_lang=job.get("source_lang"),
                target_lang=job.get("lang"), stop=stop,
                on_segment=lambda index, cue: self._subtitles_segment(totals))
        except subtitles_mod.EngineUnavailable as exc:
            raise SubtitleError(str(exc)) from exc
        translated = [cue for cue in translated
                      if str(cue.get("text") or "").strip()]
        if not translated:
            repo.job_finish(conn, int(job["id"]), "skipped",
                            error="перевод пуст")
            return "skipped"
        parsed = subtitles_mod.parse_name(path) or {}
        stem = parsed.get("video") or Path(path).stem
        lang = str(job["lang"])
        source_lang = str(job.get("source_lang") or "")
        names = self._subtitles_names(int(job["video_id"]), Path(path).parent,
                                      stem)
        version = subtitles_mod.next_version(names, stem, "mt", lang)
        file_id, _out = self._subtitles_store(
            job, Path(path).parent, stem, "mt", lang, source_lang or None,
            version, subtitles_mod.build_vtt(translated))
        repo.job_finish(conn, int(job["id"]), "done", output_file_id=file_id)
        return "done"
