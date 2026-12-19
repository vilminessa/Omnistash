"""Ф4: индексация лиц по видео-кадрам (app/faces_index.py).

Видео-проверки гоняются на настоящем ffmpeg (он внешняя опция проекта:
нет его - skip, а не тихая зелень). Модели везде подменены фейками
(FaceModels с фейковыми detector/embedder), поэтому cv2 не нужен:
декодирование кадра и резкость - тоже подмены, как в tests/test_faces.py.

Чистые части (потолок кадров, IoU, трекинг, дедупликация, спаривание
кадров с метками, план извлечения) проверяются без видео и без БД.
"""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from app import db as db_mod
from app import faces, faces_index

FFMPEG = shutil.which("ffmpeg")
HAVE_FFMPEG = bool(FFMPEG)


# ---------------------------------------------------------------------- #
#  Подмены: модели лиц, изображение, строки YuNet
# ---------------------------------------------------------------------- #

class _FakeImage:
    """Замена ndarray: детекции нужна только форма кадра."""

    def __init__(self, width, height):
        self.shape = (height, width, 3)


class _FakeDetector:
    """Детектор-подмена: отдаёт заданные строки YuNet и помнит кадры."""

    def __init__(self, rows):
        self.rows = rows
        self.images = []

    def detect(self, image):
        self.images.append(image)
        return list(self.rows)


class _FakeEmbedder:
    """Эмбеддер-подмена: один вектор на все лица, помнит вызовы."""

    def __init__(self, vector=(1.0, 0.0)):
        self.vector = list(vector)
        self.calls = 0

    def embed(self, image, row):
        self.calls += 1
        return list(self.vector)


def _row(x, y, w, h, score=0.95):
    """Строка в формате YuNet: x, y, w, h, 5 точек, score."""
    values = [x, y, w, h]
    for index in range(5):
        values += [x + index + 1, y + index + 1]
    values.append(score)
    return values


def _face(bbox, vector, score=0.9, sharpness=100.0, ts=0.0):
    """Лицо для чистых тестов трекинга: detect_and_embed-подобный словарь."""
    return {"frame_ts": ts, "bbox": bbox, "score": score,
            "sharpness": sharpness,
            "embedding": faces.l2_normalize(vector)}


# ---------------------------------------------------------------------- #
#  Синтетическое видео настоящим ffmpeg
# ---------------------------------------------------------------------- #

def _make_video(path, seconds=3, source="testsrc", size="160x120", rate=10):
    """Сгенерировать тестовое видео; ffmpeg не смог - skip, не немой провал.

    source - lavfi-источник: "testsrc" (имя без опций) или "color=c=gray"
    (имя с первой опцией) - разделитель опций у них разный.
    """
    options = f"duration={seconds}:size={size}:rate={rate}"
    separator = ":" if "=" in source else "="
    command = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"{source}{separator}{options}",
               "-pix_fmt", "yuv420p", "-c:v", "mpeg4", str(path)]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise unittest.SkipTest(
            f"ffmpeg не сгенерировал видео: {(proc.stderr or '')[-200:]}")
    return Path(path)


# ---------------------------------------------------------------------- #
#  База: настоящая схема v17+ на временном файле
# ---------------------------------------------------------------------- #

class _DbCase(unittest.TestCase):
    """Временная база библиотеки и файлы в ней - как в жизни, без моков SQL."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db = db_mod.Database(self.root / "library.db")
        self.addCleanup(self.db.close)
        self.conn = self.db.conn
        self.work = self.root / "frames"
        self._files = 0

    def add_file(self, path, kind="video", media_kind="video", missing=0):
        """Строка files (+ своё видео) для пути; файл создаётся заглушкой."""
        path = Path(path)
        if not path.exists():
            path.write_bytes(b"placeholder")
        self._files += 1
        cur = self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, status, "
            "media_kind, first_seen_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (f"youtube:v{self._files}", "youtube", f"v{self._files}",
             "downloaded", media_kind, "t", "t"))
        video_id = cur.lastrowid
        stat = path.stat()
        cur = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime, missing) "
            "VALUES (?,?,?,?,?,?)",
            (video_id, kind, str(path), stat.st_size, stat.st_mtime, missing))
        return self.conn.execute(
            "SELECT id, video_id, path, size, mtime FROM files WHERE id=?",
            (cur.lastrowid,)).fetchone()

    def run_index(self, rows, *, detector=None, embedder=None, **kwargs):
        """index_files с подменёнными моделями и cv2-частями кадра."""
        detector = detector or _FakeDetector([_row(50, 50, 40, 40)])
        embedder = embedder or _FakeEmbedder()
        models = faces.FaceModels(detector, embedder)
        with mock.patch.object(faces, "_decode_image",
                               return_value=_FakeImage(320, 240)), \
                mock.patch.object(faces, "_sharpness", return_value=100.0):
            return faces_index.index_files(self.conn, rows, models,
                                           work_dir=self.work, **kwargs)

    def count(self, table):
        return self.conn.execute(
            f"SELECT COUNT(*) n FROM {table}").fetchone()["n"]


# ---------------------------------------------------------------------- #
#  Потолок кадров и геометрия
# ---------------------------------------------------------------------- #

class TestFrameCap(unittest.TestCase):
    """Потолок кадров: жёсткий предел и пропорция длительности."""

    def test_proportional_to_duration_and_capped(self):
        self.assertEqual(faces_index.frame_cap(None), faces_index.MAX_FRAMES)
        # D секунд при интервале 1 с - максимум D+1 кадров.
        self.assertEqual(faces_index.frame_cap(2.4), 3)
        self.assertEqual(faces_index.frame_cap(0.2), 1)
        # Длинное видео упирается в жёсткий потолок.
        self.assertEqual(faces_index.frame_cap(10000), faces_index.MAX_FRAMES)
        self.assertEqual(faces_index.frame_cap(10000, max_frames=5), 5)
        # Короткое - в свою пропорцию, даже если жёсткий потолок больше.
        self.assertEqual(faces_index.frame_cap(3.0, max_frames=300), 4)

    def test_bad_cap_is_a_value_error(self):
        with self.assertRaises(ValueError):
            faces_index.frame_cap(1.0, max_frames=0)


class TestIou(unittest.TestCase):
    """IoU рамок: тождество, непересечение, частичное пересечение."""

    def test_basics(self):
        self.assertAlmostEqual(
            faces_index.iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertEqual(
            faces_index.iou((0, 0, 10, 10), (50, 50, 10, 10)), 0.0)
        # Пересечение 5x10=50, объединение 100+100-50=150.
        self.assertAlmostEqual(
            faces_index.iou((0, 0, 10, 10), (5, 0, 10, 10)), 50 / 150)

    def test_degenerate_boxes_are_zero(self):
        self.assertEqual(faces_index.iou((0, 0, 0, 10), (0, 0, 10, 10)), 0.0)
        self.assertEqual(faces_index.iou((0, 0, -5, 10), (0, 0, 10, 10)), 0.0)


# ---------------------------------------------------------------------- #
#  Трекинг и дедупликация: синтетика без видео
# ---------------------------------------------------------------------- #

class TestTracking(unittest.TestCase):
    """Связь соседних кадров: IoU, косинус, разрывы, лучшее лицо трека."""

    def test_links_face_across_neighbour_frames(self):
        frames = [
            (0.0, [_face((10, 10, 40, 40), (1.0, 0.0))]),
            (1.0, [_face((12, 10, 40, 40), (0.99, 0.1))]),
            (2.0, [_face((14, 10, 40, 40), (0.98, 0.2))]),
        ]
        tracks = faces_index.track_faces(frames)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["frames"], 3)

    def test_breaks_on_low_iou(self):
        frames = [
            (0.0, [_face((10, 10, 40, 40), (1.0, 0.0))]),
            (1.0, [_face((300, 300, 40, 40), (1.0, 0.0))]),
        ]
        self.assertEqual(len(faces_index.track_faces(frames)), 2)

    def test_breaks_on_dissimilar_embedding(self):
        frames = [
            (0.0, [_face((10, 10, 40, 40), (1.0, 0.0))]),
            (1.0, [_face((10, 10, 40, 40), (0.0, 1.0))]),
        ]
        self.assertEqual(len(faces_index.track_faces(frames)), 2)

    def test_gap_frame_breaks_track(self):
        # Кадр без лиц между ними: трек рвётся, а не перескакивает.
        frames = [
            (0.0, [_face((10, 10, 40, 40), (1.0, 0.0))]),
            (1.0, []),
            (2.0, [_face((10, 10, 40, 40), (1.0, 0.0))]),
        ]
        self.assertEqual(len(faces_index.track_faces(frames)), 2)

    def test_best_face_by_quality(self):
        # Резкость множитель: чёткое лицо с меньшим score выигрывает.
        frames = [
            (0.0, [_face((10, 10, 40, 40), (1.0, 0.0), score=0.95,
                         sharpness=100.0)]),
            (1.0, [_face((10, 10, 40, 40), (1.0, 0.0), score=0.90,
                         sharpness=300.0)]),
            (2.0, [_face((10, 10, 40, 40), (1.0, 0.0), score=0.99,
                         sharpness=10.0)]),
        ]
        tracks = faces_index.track_faces(frames)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["best"]["score"], 0.90)

    def test_quality_formula(self):
        face = _face((0, 0, 10, 20), (1.0, 0.0), score=0.5, sharpness=2.0)
        self.assertAlmostEqual(faces_index.face_quality(face),
                               0.5 * 200 * 2.0)


class TestDedupe(unittest.TestCase):
    """Межтрековая дедупликация: похожие треки схлопываются в один."""

    def _track(self, vector):
        return {"best": _face((0, 0, 40, 40), vector)}

    def test_similar_tracks_are_dropped(self):
        tracks = [self._track((1.0, 0.0)), self._track((0.0, 1.0)),
                  self._track((0.99, 0.05))]
        kept, dropped = faces_index.dedupe_tracks(tracks)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept), 2)
        self.assertEqual(kept[0]["best"]["embedding"],
                         faces.l2_normalize((1.0, 0.0)))

    def test_threshold_is_respected(self):
        tracks = [self._track((1.0, 0.0)), self._track((0.0, 1.0))]
        kept, dropped = faces_index.dedupe_tracks(tracks, threshold=0.0)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept), 1)


class TestStopSignal(unittest.TestCase):
    """StopSignal: «Стоп» и закрытие окна останавливают прогон одинаково."""

    def test_either_event_stops(self):
        main, closing = threading.Event(), threading.Event()
        signal = faces_index.StopSignal(main, closing)
        self.assertFalse(signal.is_set())
        closing.set()
        self.assertTrue(signal.is_set())
        signal.clear()
        self.assertTrue(signal.is_set(),
                        "clear снял чужое событие закрытия окна")
        main.set()
        self.assertTrue(signal.is_set())
        signal.clear()
        self.assertTrue(signal.is_set(),
                        "закрытие окна всё ещё держит остановку")
        closing.clear()
        self.assertFalse(signal.is_set())

    def test_set_touches_only_the_main_event(self):
        main, closing = threading.Event(), threading.Event()
        signal = faces_index.StopSignal(main, closing)
        signal.set()
        self.assertTrue(main.is_set())
        self.assertFalse(closing.is_set(),
                         "«Стоп» взвёл событие закрытия приложения")

    def test_none_is_ignored(self):
        self.assertFalse(
            faces_index.StopSignal(threading.Event(), None).is_set())


# ---------------------------------------------------------------------- #
#  Извлечение: план проходов и спаривание кадров с метками
# ---------------------------------------------------------------------- #

class TestExtractionPlan(unittest.TestCase):
    """Сцены -> запасные 1 fps, цепочка фильтров и честные отказы."""

    def test_scene_then_fps_fallback(self):
        calls = []

        def fake_run(ffmpeg, video, folder, graph, cap, stop):
            calls.append(graph)
            if len(calls) == 1:
                return []
            return [faces_index.Frame(0.0, Path("x.jpg"))]

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(faces_index, "_run_extract",
                                  side_effect=fake_run):
            frames = faces_index.extract_frames("ffmpeg", "v.mp4", tmp,
                                                duration_s=10)
        self.assertEqual(len(frames), 1)
        self.assertIn("gt(scene,", calls[0])
        self.assertIn("showinfo", calls[0])
        self.assertIn("720", calls[0])          # даунскейл до 720p
        self.assertIn("fps=1", calls[1])        # запасной режим

    def test_scene_frames_skip_fallback(self):
        calls = []

        def fake_run(ffmpeg, video, folder, graph, cap, stop):
            calls.append(graph)
            return [faces_index.Frame(1.0, Path("x.jpg"))]

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(faces_index, "_run_extract",
                                  side_effect=fake_run):
            frames = faces_index.extract_frames("ffmpeg", "v.mp4", tmp)
        self.assertEqual(len(frames), 1)
        self.assertEqual(len(calls), 1)

    def test_stop_before_extraction(self):
        stop = threading.Event()
        stop.set()
        with tempfile.TemporaryDirectory() as tmp, \
                self.assertRaises(faces_index.IndexCancelled):
            faces_index.extract_frames("ffmpeg", "v.mp4", tmp, stop=stop)

    def test_no_ffmpeg_is_a_named_refusal(self):
        with tempfile.TemporaryDirectory() as tmp, \
                self.assertRaises(faces_index.FfmpegMissing) as caught:
            faces_index.extract_frames("", "v.mp4", tmp)
        self.assertIn("ffmpeg", str(caught.exception))


class TestPairFrames(unittest.TestCase):
    """Файлы кадров + pts_time: пара по порядку, интервал, чистка лишних."""

    def test_min_interval_and_unpaired_files_are_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for index in range(4):
                (folder / f"frame_{index + 1:05d}.jpg").write_bytes(b"x")
            frames = faces_index._pair_frames(
                folder, "pts_time:0 pts_time:0.5 pts_time:2.2 pts_time:3.0")
            self.assertEqual([frame.ts for frame in frames], [0.0, 2.2])
            self.assertEqual(sorted(path.name for path in folder.iterdir()),
                             ["frame_00001.jpg", "frame_00003.jpg"])

    def test_no_stamps_cleans_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "frame_00001.jpg").write_bytes(b"x")
            self.assertEqual(faces_index._pair_frames(folder, ""), [])
            self.assertFalse(folder.exists())


# ---------------------------------------------------------------------- #
#  Отбор файлов библиотеки для воркера лиц
# ---------------------------------------------------------------------- #

class TestLibraryFiles(_DbCase):
    """library_files: медиа видео и фото, без аудио, обложек и пропавших."""

    def test_selects_video_and_image_media_only(self):
        video = self.add_file(self.root / "clip.mp4")
        image = self.add_file(self.root / "photo.jpg", media_kind="image")
        self.add_file(self.root / "song.mp3", media_kind="audio")
        self.add_file(self.root / "gone.mp4", missing=1)
        self.add_file(self.root / "cover.jpg", kind="thumbnail")
        self.add_file(self.root / "subs.srt", kind="subtitle")

        rows = faces_index.library_files(self.conn)
        self.assertEqual([row["id"] for row in rows],
                         [video["id"], image["id"]])
        self.assertEqual([row["video_id"] for row in rows],
                         [video["video_id"], image["video_id"]])
        self.assertEqual([row["path"] for row in rows],
                         [video["path"], image["path"]])

    def test_empty_library_gives_an_empty_list(self):
        self.assertEqual(faces_index.library_files(self.conn), [])


class TestCropWiring(_DbCase):
    """crops= индексатора: кроп лучшего лица трека попадает в faces.crop_path."""

    def test_crop_is_stored_for_the_kept_face(self):
        row = self.add_file(self.root / "photo.jpg", media_kind="image")
        calls = []

        def crops(data, bbox):
            calls.append((data, tuple(bbox)))
            return "C:/crops/face.jpg"

        report = self.run_index([row], crops=crops)
        self.assertEqual(report["files_indexed"], 1)
        self.assertTrue(calls, "crops не вызывался на найденном лице")
        stored = self.conn.execute("SELECT crop_path FROM faces").fetchall()
        self.assertEqual([item["crop_path"] for item in stored],
                         ["C:/crops/face.jpg"])

    def test_crop_error_is_a_named_file_error(self):
        row = self.add_file(self.root / "photo.jpg", media_kind="image")

        def crops(_data, _bbox):
            raise faces.CropCacheError("диск полон")

        report = self.run_index([row], crops=crops)
        self.assertEqual(report["files_failed"], 1)
        self.assertIn("кроп", report["errors"][0]["reason"])
        self.assertIn("диск полон", report["errors"][0]["reason"])
        self.assertEqual(self.count("faces"), 0)


# ---------------------------------------------------------------------- #
#  Полный конвейер на настоящем видео
# ---------------------------------------------------------------------- #

@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg не установлен: видео-проверки "
                                 "пропущены (внешняя опция проекта)")
class TestVideoPipeline(_DbCase):
    """Видео целиком: запись, повтор, изменение, модель, отмена, потолок."""

    def test_pipeline_writes_faces_and_cache_then_skips(self):
        video = _make_video(self.root / "clip.mp4", seconds=3)
        row = self.add_file(video)
        states = []
        report = self.run_index([row], progress=states.append)

        self.assertEqual(report["files_total"], 1)
        self.assertEqual(report["files_indexed"], 1)
        self.assertEqual(report["files_failed"], 0)
        self.assertFalse(report["cancelled"])
        self.assertIsNotNone(report["ffmpeg"])
        self.assertGreater(report["frames"], 0)
        self.assertGreater(report["faces"], 0)
        self.assertGreaterEqual(report["tracks"], 1)
        # Прогресс: done/total файлов, кадры и лица накопительно.
        self.assertTrue(states)
        self.assertEqual(states[-1]["done"], states[-1]["total"])
        self.assertEqual(states[-1]["frames"], report["frames"])
        self.assertEqual(states[-1]["faces"], report["faces"])

        rows = self.conn.execute(
            "SELECT * FROM faces WHERE file_id=? ORDER BY frame_ts",
            (row["id"],)).fetchall()
        self.assertEqual(len(rows), report["tracks"])
        self.assertEqual(rows[0]["embedding_model"], faces_index.DEFAULT_MODEL)
        self.assertGreater(len(rows[0]["embedding"]), 0)
        self.assertIsNotNone(rows[0]["frame_ts"])
        self.assertEqual(len(json.loads(rows[0]["bbox_json"])), 4)
        cache = self.conn.execute(
            "SELECT * FROM face_files WHERE file_id=?",
            (row["id"],)).fetchone()
        self.assertIsNotNone(cache)
        self.assertEqual(cache["frames"], report["frames"])
        self.assertEqual(cache["faces"], report["tracks"])
        self.assertEqual(cache["model"], faces_index.DEFAULT_MODEL)
        self.assertIsNone(cache["note"])
        # Временная папка за файлом вычищена.
        self.assertEqual(list(self.work.iterdir()), [])

        # Повтор без изменений: пропуск, ни одного нового лица.
        before = self.count("faces")
        again = self.run_index([row])
        self.assertEqual(again["files_skipped"], 1)
        self.assertEqual(again["files_indexed"], 0)
        self.assertEqual(self.count("faces"), before)

    def test_changed_file_is_reindexed_without_duplicates(self):
        video = _make_video(self.root / "clip.mp4", seconds=2)
        row = self.add_file(video)
        self.run_index([row])
        before = self.count("faces")
        # Файл изменился: другой размер и mtime.
        _make_video(video, seconds=3)
        os.utime(video, (time.time() + 10, time.time() + 10))
        report = self.run_index([row])
        self.assertEqual(report["files_indexed"], 1)
        self.assertEqual(self.count("faces"), before,
                         "повторная индексация удвоила лица")
        cache = self.conn.execute(
            "SELECT * FROM face_files WHERE file_id=?",
            (row["id"],)).fetchone()
        self.assertAlmostEqual(cache["mtime"], os.path.getmtime(video),
                               places=3)

    def test_model_change_is_a_full_reindex_with_named_reason(self):
        video = _make_video(self.root / "clip.mp4", seconds=2)
        row = self.add_file(video)
        self.run_index([row])
        report = self.run_index([row], model_name="other-model")
        self.assertEqual(report["model_changed"], 1)
        self.assertEqual(report["files_indexed"], 1)
        cache = self.conn.execute(
            "SELECT * FROM face_files WHERE file_id=?",
            (row["id"],)).fetchone()
        self.assertEqual(cache["model"], "other-model")
        self.assertIn("model changed", cache["note"])
        models = {item["embedding_model"] for item in
                  self.conn.execute("SELECT embedding_model FROM faces")}
        self.assertEqual(models, {"other-model"})

    def test_cancel_mid_file_writes_nothing(self):
        # Статичное видео гарантирует запасные 1 fps: кадров заведомо > 1.
        video = _make_video(self.root / "static.mp4", seconds=4,
                            source="color=c=gray")
        row = self.add_file(video)
        stop = threading.Event()

        def progress(state):
            if state["frames"] >= 1:
                stop.set()

        report = self.run_index([row], stop=stop, progress=progress)
        self.assertTrue(report["cancelled"])
        self.assertEqual(self.count("faces"), 0,
                         "недоделанный файл записал половину лиц")
        self.assertIsNone(self.conn.execute(
            "SELECT * FROM face_files").fetchone())
        self.assertEqual(list(self.work.iterdir()), [])

    def test_inter_track_dedupe_on_video(self):
        # Два разных места кадра с одинаковым эмбеддингом: два трека, но
        # межтрековая дедупликация оставляет одного человека.
        video = _make_video(self.root / "clip.mp4", seconds=2)
        row = self.add_file(video)
        detector = _FakeDetector([_row(10, 10, 40, 40),
                                  _row(200, 100, 40, 40)])
        report = self.run_index([row], detector=detector,
                                embedder=_FakeEmbedder((1.0, 0.0)))
        self.assertGreaterEqual(report["dedup"], 1)
        self.assertEqual(report["tracks"], 1)
        self.assertEqual(self.count("faces"), 1)

    def test_frame_cap_limits_extraction(self):
        # Статичное видео: 5 кадров по 1 fps, потолок 2 обязан срезать.
        video = _make_video(self.root / "static.mp4", seconds=5,
                            source="color=c=gray")
        row = self.add_file(video)
        report = self.run_index([row], max_frames=2)
        self.assertEqual(report["frames"], 2)


# ---------------------------------------------------------------------- #
#  Без ffmpeg: видео пропущено с причиной, фото индексируются
# ---------------------------------------------------------------------- #

class TestNoFfmpeg(_DbCase):
    """Честный отказ без ffmpeg: причина в отчёте, фото не затронуты."""

    def test_video_is_refused_and_photo_continues(self):
        video = self.root / "clip.mp4"
        video.write_bytes(b"not really a video")
        photo = self.root / "photo.jpg"
        photo.write_bytes(b"not really a photo either")
        video_row = self.add_file(video)
        photo_row = self.add_file(photo, kind="thumbnail")

        with mock.patch.object(faces_index, "find_ffmpeg",
                               return_value=None):
            report = self.run_index([video_row, photo_row], ffmpeg=None)

        self.assertIsNone(report["ffmpeg"])
        self.assertEqual(report["files_indexed"], 1)   # фото прошло
        self.assertEqual(report["files_failed"], 1)    # видео отказано
        reasons = " ".join(item["reason"] for item in report["errors"])
        self.assertIn("ffmpeg", reasons)
        self.assertIn("видео", reasons)
        # Фото действительно в базе, и у него нет времени кадра.
        rows = self.conn.execute(
            "SELECT * FROM faces WHERE file_id=?",
            (photo_row["id"],)).fetchall()
        self.assertGreaterEqual(len(rows), 1)
        self.assertIsNone(rows[0]["frame_ts"])
        # По видео не осталось ни лиц, ни записи кэша.
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM faces WHERE file_id=?",
            (video_row["id"],)).fetchone()["n"], 0)


# ---------------------------------------------------------------------- #
#  Подпись эмбеддинга: резкость доходит из detect_and_embed
# ---------------------------------------------------------------------- #

class TestSharpnessExposed(unittest.TestCase):
    """detect_and_embed отдаёт резкость: по ней индексатор выбирает лучшее."""

    def test_detect_and_embed_returns_sharpness(self):
        models = faces.FaceModels(_FakeDetector([_row(50, 50, 40, 40)]),
                                  _FakeEmbedder())
        with mock.patch.object(faces, "_decode_image",
                               return_value=_FakeImage(320, 240)), \
                mock.patch.object(faces, "_sharpness", return_value=77.0):
            found = faces.detect_and_embed(b"jpeg-bytes", models)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["sharpness"], 77.0)


if __name__ == "__main__":
    unittest.main()
