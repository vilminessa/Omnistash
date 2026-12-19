"""Индексация лиц по видео-кадрам (Ф4): ffmpeg -> кадры -> лица -> треки -> БД.

Модуль не знает ни про UI, ни про сеть: кадры извлекает внешний ffmpeg
(в проект он не вшивается - GPL, см. app/ffmpeg_installer.py), лица считает
инжектированный FaceModels, а результат пишется в переданное соединение
SQLite (таблицы v17: faces/face_files).

Конвейер одного файла:

  1. кадры из видео - смена сцены (select='gt(scene,0.3)') или запасные
     1 fps, минимальный интервал 1 с, потолок кадров на файл (MAX_FRAMES,
     пропорционально длительности), даунскейл до 720p - одним проходом
     ffmpeg; кадры лежат во временной папке профиля и удаляются по мере
     обработки;
  2. detect_and_embed на кадр -> bbox/score/эмбеддинг/резкость;
  3. трекинг между соседними кадрами (IoU рамок > 0.3 и косинус > 0.5),
     из трека хранится одно лучшее лицо (score × площадь × резкость);
  4. межтрековая дедупликация (косинус >= 0.6);
  5. запись faces + upsert face_files одной транзакцией файла.

Повторный прогон идемпотентен: неизменённый файл (size+mtime+model)
пропускается, изменившийся переиндексируется (строки faces по file_id
сначала удаляются), UNIQUE(file_id, frame_ts, bbox_json) - второй замок от
дублей. Смена модели - полная переиндексация, причина пишется в note.
Отмена - stop-событие: проверяется между кадрами и файлами (и во время
работы ffmpeg); недоделанный файл не пишет ничего, отчёт говорит «отменено».
Без ffmpeg видео честно пропускается с причиной в отчёте, а фото
продолжают индексироваться: им ffmpeg не нужен.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from . import audio as audio_mod
from . import faces, paths
from .util import now_iso

# ---------------------------------------------------------------------- #
#  Параметры извлечения кадров
# ---------------------------------------------------------------------- #

# Порог смены сцены: 0.3 отсекает и движение камеры, и мелкий шум.
SCENE_THRESHOLD = 0.3
# Запасной режим, если сцены не нашлись (статичное видео): 1 кадр в секунду.
FALLBACK_FPS = 1.0
# Кадры ближе этого интервала не нужны: один и тот же человек на секунду.
MIN_FRAME_INTERVAL = 1.0
# Жёсткий потолок кадров на файл: остальное - дорога и мусор в лицевой базе.
MAX_FRAMES = 300
# Даунскейл кадра: 720p - это предел по высоте, 1280 - по ширине (21:9).
FRAME_MAX_WIDTH = 1280
FRAME_MAX_HEIGHT = 720
# JPEG-качество кадров: выше - больше диск, ниже - хуже резкость лиц.
FRAME_JPEG_QUALITY = 3   # шкала ffmpeg (-q:v): меньше = лучше
FRAME_SUFFIX = ".jpg"
FRAMES_DIR_NAME = "face-frames"

# ---------------------------------------------------------------------- #
#  Параметры трекинга и дедупликации
# ---------------------------------------------------------------------- #

# Связь лиц соседних кадров: рамки должны пересекаться...
TRACK_IOU = 0.3
# ...и эмбеддинг подтверждать, что это тот же человек.
TRACK_COSINE = 0.5
# Межтрековая дедупликация: два трека с косинусом выше порога - один человек.
DEDUP_COSINE = 0.6

# Идентификатор модели по умолчанию: имя файла весов без расширения. Он
# пишется в faces.embedding_model и face_files.model; смена весов = смена
# имени = полная переиндексация.
DEFAULT_MODEL = Path(faces.EMBEDDER_MODEL).stem

_PTS_TIME = re.compile(r"pts_time:\s*(-?[0-9]+(?:\.[0-9]+)?)")
_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


class FacesIndexError(Exception):
    """Файл не проиндексирован: причина названа, путь есть в тексте."""


class FfmpegMissing(FacesIndexError):
    """Внешнего ffmpeg нет: видео-кадры не извлечь (фото не затронуты)."""


class IndexCancelled(Exception):
    """Прогон остановлен stop-событием: не ошибка, отчёт скажет «отменено»."""


class StopSignal:
    """stop-событие из нескольких причин: кнопка «Стоп» И закрытие окна.

    index_files проверяет у stop только is_set(), поэтому адаптер сводит
    события в один ответ: прогон останавливается и тогда, когда человек
    закрыл приложение (app/api/core.py поднимает _closing), - поток не
    должен дописывать в закрытую базу. set/clear правят только главное
    событие: «Стоп» не должен взводить закрытие и наоборот.
    """

    def __init__(self, stop, *also) -> None:
        self._stop = stop
        self._also = [event for event in also if event is not None]

    def is_set(self) -> bool:
        return self._stop.is_set() or any(
            event.is_set() for event in self._also)

    def set(self) -> None:
        self._stop.set()

    def clear(self) -> None:
        self._stop.clear()


class Frame:
    """Извлечённый кадр: время в видео (None у фото) и файл на диске."""

    __slots__ = ("ts", "path")

    def __init__(self, ts: float | None, path: Path | str) -> None:
        self.ts = ts
        self.path = Path(path)

    def __repr__(self) -> str:
        return f"Frame(ts={self.ts}, path={self.path})"


# ---------------------------------------------------------------------- #
#  Пути и инструменты: ffmpeg - внешняя опция, а не вшитая зависимость
# ---------------------------------------------------------------------- #

def find_ffmpeg() -> str | None:
    """Путь к внешнему ffmpeg: PATH, bin рядом с программой, профиль.

    ffmpeg не вшивается (GPL), его ставит человек. Цепочка короткая и
    локальная - тот же приём, что у audio.find_ffprobe: не тянем yt-dlp
    ради одного пути.
    """
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = (paths.base_dir() / "bin" / "ffmpeg.exe",
                  paths.profile_dir() / "bin" / "ffmpeg.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def frames_dir() -> Path:
    """Временная папка кадров в профиле: создаётся, чистится по файлам."""
    folder = paths.profile_dir() / FRAMES_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# ---------------------------------------------------------------------- #
#  Потолок кадров
# ---------------------------------------------------------------------- #

def frame_cap(duration_s: float | None, max_frames: int = MAX_FRAMES) -> int:
    """Потолок кадров на файл: не больше max_frames и не больше длительности+1.

    Кадры реже MIN_FRAME_INTERVAL, поэтому видео длиной D секунд физически не
    даёт больше D+1 кадров: потолок пропорционален длительности, а
    max_frames - жёсткий предел сверху. Длительность неизвестна - остаётся
    только жёсткий предел.
    """
    if max_frames < 1:
        raise ValueError(f"max_frames должен быть >= 1: {max_frames}")
    if duration_s is None or duration_s < 0:
        return max_frames
    return max(1, min(max_frames, int(duration_s) + 1))


# ---------------------------------------------------------------------- #
#  Геометрия и трекинг: чистые функции (без видео, без БД)
# ---------------------------------------------------------------------- #

def iou(left: Sequence[float], right: Sequence[float]) -> float:
    """Пересечение рамок (x, y, w, h) над объединением: 0..1.

    Пустая или вывернутая рамка даёт 0.0: пересекать нечего.
    """
    lx, ly, lw, lh = (float(value) for value in left)
    rx, ry, rw, rh = (float(value) for value in right)
    if lw <= 0 or lh <= 0 or rw <= 0 or rh <= 0:
        return 0.0
    width = max(0.0, min(lx + lw, rx + rw) - max(lx, rx))
    height = max(0.0, min(ly + lh, ry + rh) - max(ly, ry))
    intersection = width * height
    union = lw * lh + rw * rh - intersection
    return intersection / union if union > 0 else 0.0


def face_quality(face: dict) -> float:
    """Качество лица для выбора лучшего в треке: score × площадь × резкость.

    Резкость входит множителем: большой, но размытый кадр не должен
    выигрывать у чёткого. Её считает detect_and_embed (фильтр качества).
    """
    _x, _y, width, height = face["bbox"]
    area = max(0.0, float(width)) * max(0.0, float(height))
    return float(face["score"]) * area * float(face.get("sharpness") or 0.0)


def _new_track(ts: float | None, face: dict) -> dict:
    """Новый трек по первому лицу: последнее лицо плюс лучшее за трек."""
    return {
        "last_ts": ts,
        "last_bbox": tuple(face["bbox"]),
        "last_embedding": face["embedding"],
        "frames": 1,
        "best": face,
        "best_quality": face_quality(face),
    }


def _track_frame(tracks: list[dict], previous_ts: float | None,
                 ts: float | None, found: Iterable[dict]) -> None:
    """Связать лица кадра с треками предыдущего кадра и обновить лучшее.

    Связь - только с треком, чьё последнее лицо было в СОСЕДНЕМ кадре
    (previous_ts): пропущенный кадр рвёт трек, а не перескакивает через
    него. Условия связи: IoU рамок > TRACK_IOU И косинус эмбеддингов >
    TRACK_COSINE. Из нескольких кандидатов - лучший по (IoU, косинус).
    Один трек получает не больше одного лица за кадр: после связывания у
    него last_ts == ts, и второй раз он кандидатом уже не станет.
    """
    for face in found:
        match: dict | None = None
        match_key: tuple[float, float] | None = None
        for track in tracks:
            if track["last_ts"] != previous_ts:
                continue
            overlap = iou(track["last_bbox"], face["bbox"])
            if overlap <= TRACK_IOU:
                continue
            similarity = faces.cosine_similarity(track["last_embedding"],
                                                face["embedding"])
            if similarity <= TRACK_COSINE:
                continue
            key = (overlap, similarity)
            if match_key is None or key > match_key:
                match, match_key = track, key
        if match is None:
            tracks.append(_new_track(ts, face))
            continue
        match["last_ts"] = ts
        match["last_bbox"] = tuple(face["bbox"])
        match["last_embedding"] = face["embedding"]
        match["frames"] += 1
        quality = face_quality(face)
        if quality > match["best_quality"]:
            match["best"] = face
            match["best_quality"] = quality


def track_faces(frames: Iterable[tuple[float | None,
                                      Sequence[dict]]]) -> list[dict]:
    """Связать лица соседних кадров в треки; вернуть треки с лучшим лицом.

    frames - пары (frame_ts, лица кадра) по порядку времени. Каждое лицо -
    словарь detect_and_embed (bbox, score, embedding, sharpness, frame_ts).
    Повтор одного человека на десятках кадров не раздувает базу: трек
    отдаёт одно лучшее лицо (см. face_quality).
    """
    tracks: list[dict] = []
    previous_ts: float | None = None
    for ts, found in frames:
        _track_frame(tracks, previous_ts, ts, found)
        previous_ts = ts
    return tracks


def dedupe_tracks(tracks: Sequence[dict],
                  threshold: float = DEDUP_COSINE) -> tuple[list[dict], int]:
    """Убрать треки, похожие на уже оставленные (косинус >= threshold).

    Возвращает (оставленные, сколько убрано). Порядок - порядок появления:
    остаётся первый трек, поздние дубли отбрасываются. Сравнение по лучшему
    лицу трека: именно оно попадёт в базу.
    """
    kept: list[dict] = []
    kept_vectors: list[list[float]] = []
    dropped = 0
    for track in tracks:
        embedding = track["best"]["embedding"]
        if any(faces.cosine_similarity(embedding, other) >= threshold
               for other in kept_vectors):
            dropped += 1
            continue
        kept.append(track)
        kept_vectors.append(embedding)
    return kept, dropped


# ---------------------------------------------------------------------- #
#  Извлечение кадров: ffmpeg одним проходом, кадры - файлами на диске
# ---------------------------------------------------------------------- #

def _video_filter(*, scene: bool) -> str:
    """Цепочка ffmpeg: отбор кадров, showinfo (метки), 720p, формат JPEG.

    showinfo стоит сразу после отбора: его строки в stderr - единственный
    честный источник времени кадра (fps-фильтр даёт ровные 0,1,2..., а
    сцены - произвольные pts). format=yuvj420p - полный диапазон, которого
    требует JPEG-кодировщик (иначе свежий ffmpeg отказывается писать кадр).
    """
    select = (f"select='gt(scene,{SCENE_THRESHOLD})'" if scene
              else f"fps={FALLBACK_FPS:g}")
    scale = (f"scale='min({FRAME_MAX_WIDTH},iw)':"
             f"'min({FRAME_MAX_HEIGHT},ih)':"
             "force_original_aspect_ratio=decrease")
    return f"{select},showinfo,{scale},format=yuvj420p"


def _timestamps(stderr: str) -> list[float]:
    """pts_time из строк showinfo по порядку кадров (единственный источник)."""
    return [float(value) for value in _PTS_TIME.findall(stderr)]


def _pair_frames(folder: Path, stderr: str) -> list[Frame]:
    """Файлы кадров + метки showinfo -> Frame'ы с интервалом и чисткой лишних.

    Времена и файлы идут в одном порядке, поэтому пара - по индексу; лишние
    файлы (ffmpeg не успел за метками) удаляются. Кадр ближе
    MIN_FRAME_INTERVAL к предыдущему тоже удаляется: сцены бывают чаще
    секунды, а одно и то же лицо дважды за секунду не нужно.
    """
    files = sorted(folder.glob(f"*{FRAME_SUFFIX}"))
    stamps = _timestamps(stderr)
    count = min(len(files), len(stamps))
    for extra in files[count:]:
        extra.unlink(missing_ok=True)
    frames: list[Frame] = []
    last_ts: float | None = None
    for path, ts in zip(files[:count], stamps[:count]):
        if last_ts is not None and ts - last_ts < MIN_FRAME_INTERVAL:
            path.unlink(missing_ok=True)
            continue
        frames.append(Frame(ts, path))
        last_ts = ts
    if not frames:
        shutil.rmtree(folder, ignore_errors=True)
    return frames


def _run_extract(ffmpeg: str, video_path: str | Path, folder: Path,
                 graph: str, cap: int, stop) -> list[Frame]:
    """Один проход ffmpeg: кадры на диск, отмена - terminate процесса.

    stop проверяется каждые 0.2 с ожидания: длинное видео не должно
    держать «Стоп» до конца извлечения. Закрытые кадры и полуостатки
    удаляются перед отменой/ошибкой - временная папка не мусорит.
    """
    if stop is not None and stop.is_set():
        raise IndexCancelled("остановлено до извлечения кадров")
    folder.mkdir(parents=True, exist_ok=True)
    pattern = folder / f"frame_%05d{FRAME_SUFFIX}"
    command = [
        ffmpeg, "-hide_banner", "-nostats", "-loglevel", "info",
        "-i", str(video_path),
        "-vf", graph,
        "-fps_mode", "vfr",          # без него image2 дублирует кадры до CFR
        "-frames:v", str(cap),
        "-q:v", str(FRAME_JPEG_QUALITY),
        "-f", "image2",
        str(pattern),
    ]
    try:
        proc = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise FacesIndexError(f"ffmpeg не запустился: {exc}") from exc
    cancelled = False
    while True:
        try:
            _, stderr = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if stop is not None and stop.is_set():
                cancelled = True
                proc.terminate()
                try:
                    _, stderr = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    _, stderr = proc.communicate()
                break
    if cancelled:
        shutil.rmtree(folder, ignore_errors=True)
        raise IndexCancelled("остановлено во время извлечения кадров")
    if proc.returncode != 0:
        tail = " | ".join((stderr or "").strip().splitlines()[-3:])
        shutil.rmtree(folder, ignore_errors=True)
        raise FacesIndexError(
            f"ffmpeg не извлёк кадры (код {proc.returncode}): "
            f"{tail or 'без вывода'}")
    return _pair_frames(folder, stderr or "")


def extract_frames(ffmpeg: str, video_path: str | Path,
                   work_dir: str | Path, *, duration_s: float | None = None,
                   max_frames: int = MAX_FRAMES,
                   stop=None) -> list[Frame]:
    """Кадры видео на диск: сцены, а если их нет - запасные 1 fps.

    work_dir - папка этого файла (вызывающий удаляет её целиком после
    обработки). duration_s сужает потолок кадров пропорционально
    длительности (frame_cap), max_frames - жёсткий предел.
    Пустой список - ffmpeg отработал, но не дал ни кадра (битый файл без
    потока): это не исключение, вызывающий назовёт причину.
    """
    if not ffmpeg:
        raise FfmpegMissing("ffmpeg не найден: кадры видео не извлечь")
    cap = frame_cap(duration_s, max_frames)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    frames = _run_extract(ffmpeg, video_path, work / "scene",
                          _video_filter(scene=True), cap, stop)
    if not frames:
        # Сцен нет (статичное видео или медленный проход): честный запасной
        # путь - ровно 1 кадр в секунду, тот же потолок и та же отмена.
        frames = _run_extract(ffmpeg, video_path, work / "fps",
                              _video_filter(scene=False), cap, stop)
    return frames


# ---------------------------------------------------------------------- #
#  Длительность: ffprobe рядом с ffmpeg или строка Duration самого ffmpeg
# ---------------------------------------------------------------------- #

def _run_capture(command: list[str], timeout: float = 30.0) -> str:
    """Один запуск ffmpeg/ffprobe: stdout+stderr текстом; сбой - пусто."""
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return ""
    return (proc.stdout or "") + (proc.stderr or "")


def _find_ffprobe(ffmpeg: str) -> str | None:
    """ffprobe рядом с ffmpeg или в PATH (для точной длительности)."""
    exe = Path(ffmpeg)
    if exe.parent not in (Path(""), Path(".")):
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = exe.with_name(name)
            if candidate.is_file():
                return str(candidate)
    return shutil.which("ffprobe")


def _probe_duration(ffmpeg: str, video_path: str | Path, stop) -> float | None:
    """Длительность видео для потолка кадров; None - узнать не удалось.

    Сначала ffprobe (если он есть), без него - строка Duration из stderr
    самого ffmpeg. Неудача не ошибка файла: потолок останется жёстким
    MAX_FRAMES, индексация продолжится.
    """
    if stop is not None and stop.is_set():
        raise IndexCancelled()
    probe = _find_ffprobe(ffmpeg)
    if probe is not None:
        output = _run_capture(
            [probe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)])
        try:
            return max(0.0, float(output.strip()))
        except ValueError:
            return None
    output = _run_capture(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(video_path)])
    match = _DURATION.search(output)
    if match is None:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


# ---------------------------------------------------------------------- #
#  Обработка кадров и запись в БД
# ---------------------------------------------------------------------- #

def _bbox_json(bbox: Sequence[float]) -> str:
    """bbox -> faces.bbox_json: целые пиксели в стабильном формате.

    Стабильность обязательна: UNIQUE(file_id, frame_ts, bbox_json) сравнивает
    строку, и другой формат того же прямоугольника был бы «другим лицом».
    """
    return json.dumps([int(round(float(value))) for value in bbox])


def _notify(progress, *, done: int, total: int, frames: int, faces_found: int,
            file: str | Path) -> None:
    """Один тик прогресса: done/total файлов, кадры и лица накопительно."""
    if progress is None:
        return
    progress({"done": done, "total": total, "frames": frames,
              "faces": faces_found, "file": str(file)})


def _detect(data: bytes, models: faces.FaceModels, crops, ts: float | None,
            where: str) -> list[dict]:
    """detect_and_embed кадра плюс контекст индексатора: ts и кроп.

    Ошибка модели/кадра - FacesIndexError с местом («кадр 1.5 с» / файл):
    проглоченная ошибка выглядела бы как «лиц нет».
    """
    try:
        found = faces.detect_and_embed(data, models)
    except faces.FaceError as exc:
        raise FacesIndexError(f"{where}: {exc}") from exc
    for face in found:
        face["frame_ts"] = ts
        if crops is not None:
            # Кроп-кэш Ф3 требует пикселей; индексатор отдаёт их только на
            # время кадра, поэтому кроп пишется сразу, а лучший из трека
            # сохранит свой путь в faces.crop_path.
            try:
                face["crop_path"] = crops(data, face["bbox"])
            except faces.FaceError as exc:
                raise FacesIndexError(
                    f"{where}: кроп лица не сохранён: {exc}") from exc
    return found


def _write_file(conn, file_id: int, video_id: int, tracks: Sequence[dict],
                size: int, mtime: float, model_name: str, frames_done: int,
                note: str | None) -> None:
    """faces + face_files одного файла одной транзакцией: полуфайла не бывает.

    Все лица файла сначала удаляются: переиндексация заменяет, а не
    добавляет. INSERT OR IGNORE - второй замок (UNIQUE), face_files -
    upsert по file_id. Чужая открытая транзакция не закрывается:
    BEGIN/COMMIT делает только владелец.
    """
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM faces WHERE file_id=?", (file_id,))
        created = now_iso()
        for track in tracks:
            best = track["best"]
            conn.execute(
                "INSERT OR IGNORE INTO faces (file_id, video_id, frame_ts, "
                "bbox_json, det_score, embedding, embedding_model, crop_path, "
                "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (file_id, video_id, best.get("frame_ts"),
                 _bbox_json(best["bbox"]), float(best["score"]),
                 faces.pack_embedding(best["embedding"]), model_name,
                 best.get("crop_path"), created))
        conn.execute(
            "INSERT INTO face_files (file_id, size, mtime, model, frames, "
            "faces, scanned_at, note) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(file_id) DO UPDATE SET size=excluded.size, "
            "mtime=excluded.mtime, model=excluded.model, "
            "frames=excluded.frames, faces=excluded.faces, "
            "scanned_at=excluded.scanned_at, note=excluded.note",
            (file_id, size, mtime, model_name, frames_done, len(tracks),
             created, note))
    except BaseException:
        if owns:
            conn.execute("ROLLBACK")
        raise
    else:
        if owns:
            conn.execute("COMMIT")


def _index_one(conn, row, models, *, ffmpeg: str | None, stop, progress,
               model_name: str, work_root: Path, max_frames: int, crops,
               counters: dict, done: int, total: int) -> dict:
    """Один файл: кэш -> кадры -> лица -> треки -> запись.

    Возвращает {"status": "indexed"|"skipped", ...}: "skipped" - файл не
    изменился (size+mtime+model). Ошибки - FacesIndexError, отмена -
    IndexCancelled; в обоих случаях во временной папке не остаётся мусора,
    а в базе - половины файла (запись одна на весь файл).
    """
    file_id = int(row["id"])
    video_id = int(row["video_id"])
    path = str(row["path"])
    try:
        stat = os.stat(path)
    except OSError as exc:
        raise FacesIndexError(f"файл недоступен: {exc}") from exc
    size, mtime = int(stat.st_size), float(stat.st_mtime)

    cached = conn.execute(
        "SELECT size, mtime, model FROM face_files WHERE file_id=?",
        (file_id,)).fetchone()
    note: str | None = None
    model_changed = False
    if cached is not None:
        same_file = (cached["size"] == size and cached["mtime"] is not None
                     and abs(float(cached["mtime"]) - mtime) <= 1e-6)
        if cached["model"] == model_name and same_file:
            return {"status": "skipped"}
        if cached["model"] != model_name:
            model_changed = True
            note = f"model changed: {cached['model']} -> {model_name}"

    media = audio_mod.media_kind_of(path)      # 'audio'/'image'/None
    if media == "audio":
        raise FacesIndexError("аудио-файл: лица ищутся только в видео и фото")
    if media != "image" and not ffmpeg:
        raise FfmpegMissing(
            "ffmpeg не найден: видео пропущено (кадры не извлечь); "
            "фото индексируются без ffmpeg")

    tracks: list[dict] = []
    frames_done = 0
    faces_found = 0
    work = Path(tempfile.mkdtemp(prefix="faces-", dir=str(work_root)))
    try:
        if media == "image":
            data = Path(path).read_bytes()
            found = _detect(data, models, crops, None, path)
            faces_found = len(found)
            _track_frame(tracks, None, None, found)
            frames_done = 1
            counters["frames"] += 1
            counters["faces"] += faces_found
            _notify(progress, done=done, total=total,
                    frames=counters["frames"],
                    faces_found=counters["faces"], file=path)
        else:
            duration = _probe_duration(ffmpeg, path, stop)
            extracted = extract_frames(
                ffmpeg, path, work, duration_s=duration,
                max_frames=max_frames, stop=stop)
            if not extracted:
                raise FacesIndexError(
                    "кадры не извлечены: ffmpeg не увидел видео-потока")
            previous_ts: float | None = None
            for frame in extracted:
                if stop is not None and stop.is_set():
                    raise IndexCancelled()
                data = frame.path.read_bytes()
                found = _detect(data, models, crops, frame.ts,
                                f"{path} (кадр {frame.ts:.3f} с)")
                faces_found += len(found)
                _track_frame(tracks, previous_ts, frame.ts, found)
                previous_ts = frame.ts
                frames_done += 1
                # Кадр обработан - файл больше не нужен: место не растёт.
                frame.path.unlink(missing_ok=True)
                counters["frames"] += 1
                counters["faces"] += len(found)
                _notify(progress, done=done, total=total,
                        frames=counters["frames"],
                        faces_found=counters["faces"], file=path)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    kept, dropped = dedupe_tracks(tracks)
    _write_file(conn, file_id, video_id, kept, size, mtime, model_name,
                frames_done, note)
    return {"status": "indexed", "frames": frames_done,
            "faces": faces_found, "tracks": len(kept), "dedup": dropped,
            "model_changed": model_changed}


# ---------------------------------------------------------------------- #
#  Точка входа прогона
# ---------------------------------------------------------------------- #

def library_files(conn) -> list:
    """Файлы библиотеки для индексации лиц: медиа видео и фото.

    kind='video' - роль ГЛАВНОГО медиафайла записи: фото тоже лежит этой
    строкой (см. app/indexer.py), а обложки/субтитры/сайдкары лицами не
    индексируются. missing=0 - пропавший файл не открыть. media_kind
    строки видео решает, что это: audio лицами не занимаемся вовсе, а
    video/image идут (image индексируется без ffmpeg).
    """
    return conn.execute(
        "SELECT f.id, f.video_id, f.path FROM files f "
        "JOIN videos v ON v.id = f.video_id "
        "WHERE f.missing = 0 AND f.kind = 'video' "
        "AND v.media_kind IN ('video', 'image') "
        "ORDER BY f.id").fetchall()


def index_files(conn, files: Iterable, models: faces.FaceModels, *,
                ffmpeg: str | None = None, stop=None,
                progress: Callable[[dict], None] | None = None,
                model_name: str = DEFAULT_MODEL,
                work_dir: str | Path | None = None,
                max_frames: int = MAX_FRAMES,
                crops: Callable[[bytes, Sequence[float]],
                                str | None] | None = None) -> dict:
    """Проиндексировать файлы библиотеки: отчёт прогона (словарь).

    files - строки files (id, video_id, path; sqlite3.Row или dict).
    ffmpeg - путь к внешнему ffmpeg; None - найти (PATH/bin/профиль), "" -
    явное «нет»: видео пропускается с причиной, фото индексируются.
    stop - threading.Event: отмена между кадрами/файлами и во время ffmpeg.
    progress - callable({"done","total","frames","faces","file"}).
    models - FaceModels (в тестах - подмены, cv2 не нужен).
    model_name - идентификатор эмбеддера: faces.embedding_model и
    face_files.model; смена имени = полная переиндексация (note назовёт).
    work_dir - корень временных кадров (None - папка профиля).
    max_frames - жёсткий потолок кадров на файл (пропорционально длительности).
    crops - callable(кадр_байты, bbox) -> путь кропа | None (кэш Ф3).

    Отчёт: files_total/indexed/skipped/failed, frames (кадров), faces
    (найдено до трекинга), tracks (строк после дедупликации), dedup
    (треков убрано), model_changed (переиндексаций из-за смены модели),
    errors [{"file","reason"}], cancelled (да/нет), ffmpeg (путь или None).
    """
    if max_frames < 1:
        raise ValueError(f"max_frames должен быть >= 1: {max_frames}")
    if not model_name:
        raise ValueError("model_name пуст: нечем подписать эмбеддинги")
    rows = list(files)
    report = {
        "files_total": len(rows), "files_indexed": 0, "files_skipped": 0,
        "files_failed": 0, "frames": 0, "faces": 0, "tracks": 0,
        "dedup": 0, "model_changed": 0, "errors": [], "cancelled": False,
        "ffmpeg": None,
    }
    resolved = find_ffmpeg() if ffmpeg is None else ffmpeg
    if resolved is not None and not str(resolved).strip():
        resolved = None
    report["ffmpeg"] = resolved
    root = Path(work_dir) if work_dir is not None else frames_dir()
    root.mkdir(parents=True, exist_ok=True)

    counters = {"frames": 0, "faces": 0}
    total = len(rows)
    done = 0
    for row in rows:
        if stop is not None and stop.is_set():
            report["cancelled"] = True
            break
        path = str(row["path"])
        try:
            result = _index_one(
                conn, row, models, ffmpeg=resolved, stop=stop,
                progress=progress, model_name=model_name, work_root=root,
                max_frames=max_frames, crops=crops, counters=counters,
                done=done, total=total)
        except IndexCancelled:
            report["cancelled"] = True
            break
        except FacesIndexError as exc:
            report["files_failed"] += 1
            report["errors"].append({"file": path, "reason": str(exc)})
            done += 1
            continue
        except OSError as exc:
            report["files_failed"] += 1
            report["errors"].append({"file": path, "reason": str(exc)})
            done += 1
            continue
        done += 1
        if result["status"] == "skipped":
            report["files_skipped"] += 1
        else:
            report["files_indexed"] += 1
            for key in ("frames", "faces", "tracks", "dedup"):
                report[key] += result[key]
            if result["model_changed"]:
                report["model_changed"] += 1
        _notify(progress, done=done, total=total,
                frames=counters["frames"], faces_found=counters["faces"],
                file=path)
    return report
