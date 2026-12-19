"""Ф6: API-домен лиц (app/api/faces.py) на настоящей схеме v17.

База - временный файл профиля (GuiCase), никаких моков SQL: проверяется
поведение фасада Api - права целей, честные отказы, CRUD людей/лиц,
взрослый гейт кропов и приватность (пути файлов наружу не уходят).
"""

import ast
import hashlib
import json
import os
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app import faces, faces_models, legal as legal_mod
from app.http.context import http_call
from tests.test_gui import GuiCase, wait_until

ROOT = Path(__file__).resolve().parent.parent

SCOPE_OF_FACES = {
    # read: чтение
    "faces_status": "read", "people_list": "read", "person_get": "read",
    "get_face_thumbs": "read",
    # mark: ручные пометки
    "person_rename": "mark", "person_hide": "mark",
    "face_assign": "mark", "face_unassign": "mark",
    # sources: запись в индекс
    "faces_recluster": "sources", "person_merge": "sources",
    "person_split": "sources", "person_delete": "sources",
    "faces_wipe_all": "sources",
    # согласие: включение решает человек у машины сервера (server_config),
    # выключение доступно и удалённо (sources); установка моделей - тоже
    # server_config: качает машина сервера
    "faces_enable": "server_config", "faces_disable": "sources",
    "faces_models_start": "server_config", "faces_models_stop": "server_config",
}

# Подмена манифеста в тестах: файлы b"x" считаются настоящими весами.
# Пины настоящего манифеста проверяет tests/test_faces_models.py.
FAKE_MODELS = tuple(
    {"name": name, "component": f"тест {name}", "license": "MIT",
     "url": f"https://example.invalid/{name}", "page": "",
     "size": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
    for name in (faces.DETECTOR_MODEL, faces.EMBEDDER_MODEL))


# ---------------------------------------------------------------------- #
#  Подмены моделей: воркер гоняется без cv2 и без настоящих весов
# ---------------------------------------------------------------------- #

class _FakeImage:
    """Замена ndarray: детекции нужна только форма кадра."""

    def __init__(self, width, height):
        self.shape = (height, width, 3)


class _FakeDetector:
    """Детектор-подмена: заданные строки YuNet на каждый кадр."""

    def __init__(self, rows=None):
        self.rows = rows or [_row(50, 50, 40, 40)]
        self.calls = 0

    def detect(self, image):
        self.calls += 1
        return list(self.rows)


class _FakeEmbedder:
    """Эмбеддер-подмена: один вектор на все лица."""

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


class FacesApiCase(GuiCase):
    """Временная база профиля + строки видео/файлов для лиц."""

    def setUp(self):
        super().setUp()
        for target, value in (
                ("app.legal.legal_path", self.dir / "legal.json"),
                ("app.faces_models.profile_dir", self.dir / "profile"),
                ("app.faces.profile_dir", self.dir / "profile")):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("app.faces_models.MODELS", FAKE_MODELS)
        patcher.start()
        self.addCleanup(patcher.stop)
        faces_models.clear_hash_cache()
        self.addCleanup(faces_models.clear_hash_cache)
        self.api = self.make_api()
        self.conn = self.api.db.conn
        self._n = 0

    def add_video(self, platform="youtube", remote_id=None):
        """Строка видео и её файл: (video_id, file_id)."""
        self._n += 1
        remote_id = remote_id or f"v{self._n}"
        cursor = self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, status, "
            "first_seen_at, updated_at) VALUES (?,?,?,?,?,?)",
            (f"{platform}:{remote_id}", platform, remote_id, "downloaded",
             "t", "t"))
        video_id = int(cursor.lastrowid)
        path = self.dir / f"video-{video_id}.mp4"
        path.write_bytes(b"placeholder")
        stat = path.stat()
        cursor = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime) "
            "VALUES (?,?,?,?,?)",
            (video_id, "video", str(path), stat.st_size, stat.st_mtime))
        return video_id, int(cursor.lastrowid)

    def add_person(self, name=None, hidden=0, cover=None):
        cursor = self.conn.execute(
            "INSERT INTO persons (name, hidden, cover_face_id, created_at, "
            "updated_at) VALUES (?,?,?,?,?)", (name, hidden, cover, "t", "t"))
        return int(cursor.lastrowid)

    def add_face(self, video_id, file_id, *, person_id=None,
                 assigned_by="cluster", crop=None, embedding=(1.0, 0.0)):
        self._n += 1
        cursor = self.conn.execute(
            "INSERT INTO faces (file_id, video_id, frame_ts, bbox_json, "
            "det_score, embedding, embedding_model, crop_path, person_id, "
            "assigned_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (file_id, video_id, float(self._n),
             json.dumps([0, 0, 10 + self._n, 10]), 0.9,
             faces.pack_embedding(embedding), "sface-test", crop, person_id,
             assigned_by, "t"))
        return int(cursor.lastrowid)

    def add_crop(self, name="crop.jpg", data=b"\xff\xd8\xff\xd9"):
        folder = self.dir / "crops"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return str(path)

    def add_models(self):
        """Веса моделей в папке профиля: без них faces_enable отказывает."""
        models = self.dir / "profile" / faces.MODELS_DIR_NAME
        models.mkdir(parents=True, exist_ok=True)
        for name in (faces.DETECTOR_MODEL, faces.EMBEDDER_MODEL):
            (models / name).write_bytes(b"x")
        return models

    def add_photo(self, name=None):
        """Видео-строка фото и её файл kind='video' (как после скана).

        media_kind='image': индексатор лиц читает файл как картинку и не
        зовёт ffmpeg - тест воркера не зависит от внешнего ffmpeg.
        """
        self._n += 1
        path = self.dir / (name or f"photo-{self._n}.jpg")
        path.write_bytes(b"\xff\xd8\xff\xd9" + bytes([self._n]))
        cursor = self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, status, "
            "media_kind, first_seen_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (f"local:p{self._n}", "local", f"p{self._n}", "downloaded",
             "image", "t", "t"))
        video_id = int(cursor.lastrowid)
        stat = path.stat()
        cursor = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime) "
            "VALUES (?,?,?,?,?)",
            (video_id, "video", str(path), stat.st_size, stat.st_mtime))
        return video_id, int(cursor.lastrowid), path

    def enable_faces(self):
        """Согласие + включение напрямую через app/legal.py (без окна)."""
        self.add_models()
        legal_mod.accept(biometrics=True)
        legal_mod.set_faces_enabled(True)

    def patch_models(self, detector=None, embedder=None):
        """Подмены моделей и cv2-частей: FaceModels.load -> готовые фейки.

        Кроп-кэш тоже подменён: 112x112-кроп требует cv2, а его в
        requirements нет. Вызовы записываются в self.crop_calls
        (папка, потолок, bbox), файл-заглушка пишется в папку кэша.
        """
        detector = detector or _FakeDetector()
        embedder = embedder or _FakeEmbedder()
        loader = mock.patch(
            "app.api.faces.faces_mod.FaceModels.load",
            return_value=faces.FaceModels(detector, embedder))
        loader_mock = loader.start()
        self.addCleanup(loader.stop)
        self.crop_calls = []

        def fake_crop(image, bbox, cache_dir, lru_bytes):
            self.crop_calls.append((Path(cache_dir), lru_bytes,
                                    tuple(bbox)))
            path = Path(cache_dir) / f"crop-{len(self.crop_calls)}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"crop")
            return str(path)

        crops = mock.patch("app.faces.crop_to_cache", side_effect=fake_crop)
        crops.start()
        self.addCleanup(crops.stop)
        for target, value in (
                ("app.faces._decode_image", _FakeImage(320, 240)),
                ("app.faces._sharpness", 100.0)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return detector, embedder, loader_mock

    def wait_faces(self, api, timeout=15.0):
        """Дождаться конца прогона лиц и вернуть честный faces_status."""
        wait_until(lambda: not api.faces_status()["running"],
                   timeout=timeout, message="индексация лиц не завершилась")
        return api.faces_status()

    def person(self, person_id):
        return self.conn.execute(
            "SELECT * FROM persons WHERE id=?", (person_id,)).fetchone()

    def face(self, face_id):
        return self.conn.execute(
            "SELECT * FROM faces WHERE id=?", (face_id,)).fetchone()

    def count(self, table):
        return self.conn.execute(
            f"SELECT COUNT(*) n FROM {table}").fetchone()["n"]


class TestFacesStatus(FacesApiCase):
    def test_consent_and_enabled_are_real_facts_not_invented(self):
        got = self.api.faces_status()
        self.assertTrue(got["ok"], got)
        self.assertIs(got["enabled"], False)
        self.assertIs(got["consent"], False)
        self.assertEqual(got["consent_at"], "")
        self.assertEqual(got["consent_note"], "не настроено")
        self.assertIs(got["running"], False)
        self.assertIn("согласие", got["reason"],
                      "отказ не называет, чего не хватает")
        self.assertIn("согласие", got["running_reason"],
                      "запуск не назвал, что мешает")
        self.assertEqual(got["progress"], {"done": 0, "total": 0, "path": "",
                                           "frames": 0, "faces": 0})
        self.assertIsNone(got["summary"])

    def test_status_shows_the_consent_date_and_the_switch(self):
        legal_mod.accept(biometrics=True)
        got = self.api.faces_status()
        self.assertIs(got["consent"], True)
        self.assertTrue(got["consent_at"])
        self.assertEqual(got["consent_note"], got["consent_at"])
        self.assertIs(got["enabled"], False,
                      "согласие само включило распознавание")
        self.add_models()
        enabled = self.api.faces_enable({})
        self.assertTrue(enabled["ok"], enabled)
        status = self.api.faces_status()
        self.assertIs(status["enabled"], True)
        self.assertEqual(status["reason"], "")
        self.assertEqual(status["running_reason"], "",
                         "всё готово, а запуск всё ещё назван заблокированным")

    def test_model_presence_reads_the_profile_folder(self):
        models = self.dir / "profile" / faces.MODELS_DIR_NAME
        models.mkdir(parents=True)
        self.assertIs(self.api.faces_status()["model_present"], False)
        (models / faces.DETECTOR_MODEL).write_bytes(b"x")
        self.assertIs(self.api.faces_status()["model_present"], False)
        (models / faces.EMBEDDER_MODEL).write_bytes(b"x")
        self.assertIs(self.api.faces_status()["model_present"], True)

    def test_ffmpeg_presence_is_a_field_not_an_error(self):
        with mock.patch("app.faces_index.find_ffmpeg", return_value=None):
            self.assertIs(self.api.faces_status()["ffmpeg"], False)
        with mock.patch("app.faces_index.find_ffmpeg",
                        return_value="C:/ffmpeg.exe"):
            self.assertIs(self.api.faces_status()["ffmpeg"], True)

    def test_counts_are_real_rows(self):
        video_id, file_id = self.add_video()
        person_id = self.add_person()
        self.add_face(video_id, file_id, person_id=person_id)
        self.add_face(video_id, file_id)
        counts = self.api.faces_status()["counts"]
        self.assertEqual(counts, {"persons": 1, "faces": 2,
                                  "unassigned": 1, "videos": 1})


class TestFacesConsent(FacesApiCase):
    """Ф8: согласие - явное действие, включение - у машины сервера."""

    def test_enable_without_consent_is_refused_with_reason(self):
        self.add_models()
        got = self.api.faces_enable({})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("need_consent"), True)
        self.assertIn("согласие", got["error"].lower())
        self.assertIn("биометри", got["error"].lower())
        self.assertIs(self.api.faces_status()["enabled"], False,
                      "отказ всё равно включил распознавание")
        self.assertEqual(legal_mod.state()["biometrics_ok"], "",
                         "отказ-гейт сам записал согласие - авто-accept")

    def test_enable_without_models_is_refused_and_writes_no_consent(self):
        """Без весов «успех» был бы ложью: индекс упал бы на первом видео."""
        got = self.api.faces_enable({"biometrics": True})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("model_present"), False)
        self.assertIn("модели", got["error"].lower())
        self.assertIn("профил", got["error"].lower())
        self.assertEqual(legal_mod.state()["biometrics_ok"], "",
                         "отказ без моделей всё равно записал согласие")
        self.assertIs(self.api.faces_status()["enabled"], False)

    def test_enable_with_one_model_file_is_still_refused(self):
        models = self.add_models()
        (models / faces.EMBEDDER_MODEL).unlink()
        got = self.api.faces_enable({"biometrics": True})
        self.assertIs(got["ok"], False)
        self.assertIn("модели", got["error"].lower())
        self.assertIs(self.api.faces_status()["enabled"], False)

    def test_enable_with_models_succeeds(self):
        self.add_models()
        got = self.api.faces_enable({"biometrics": True})
        self.assertTrue(got["ok"], got)
        self.assertIs(self.api.faces_status()["enabled"], True)

    def test_explicit_consent_enables_and_the_date_is_written_once(self):
        self.add_models()
        stamps = ["2026-01-01T00:00:00", "2099-12-31T23:59:59"]

        def fake_stamp(_fmt: str) -> str:
            return stamps.pop(0) if stamps else "2099-12-31T23:59:59"

        with mock.patch("app.legal.time.strftime", side_effect=fake_stamp):
            first = self.api.faces_enable({"biometrics": True})
            self.assertTrue(first["ok"], first)
            self.assertEqual(first["consent_at"], "2026-01-01T00:00:00")
            again = self.api.faces_enable({"biometrics": True})
        self.assertTrue(again["ok"], again)
        self.assertEqual(again["consent_at"], "2026-01-01T00:00:00",
                         "повторное включение откатило дату согласия")
        self.assertEqual(legal_mod.state()["biometrics_ok"],
                         "2026-01-01T00:00:00")

    def test_accept_date_does_not_roll_back(self):
        stamps = ["2026-01-01T00:00:00", "2099-12-31T23:59:59"]

        def fake_stamp(_fmt: str) -> str:
            return stamps.pop(0) if stamps else "2099-12-31T23:59:59"

        with mock.patch("app.legal.time.strftime", side_effect=fake_stamp):
            first = legal_mod.accept(biometrics=True)
            second = legal_mod.accept(biometrics=True)
        self.assertEqual(first["biometrics_ok"], "2026-01-01T00:00:00")
        self.assertEqual(second["biometrics_ok"], "2026-01-01T00:00:00")

    def test_disable_keeps_faces_people_crops_and_consent(self):
        legal_mod.accept(biometrics=True)
        self.add_models()
        video_id, file_id = self.add_video()
        person_id = self.add_person("Аня")
        self.add_face(video_id, file_id, person_id=person_id,
                      crop=self.add_crop())
        self.assertTrue(self.api.faces_enable({})["ok"])
        got = self.api.faces_disable({})
        self.assertTrue(got["ok"], got)
        self.assertIs(got["enabled"], False)
        self.assertIs(got["consent"], True)
        self.assertEqual(self.count("persons"), 1, "выключение удалило людей")
        self.assertEqual(self.count("faces"), 1, "выключение удалило лица")
        self.assertTrue(legal_mod.state()["biometrics_ok"],
                        "выключение стёрло дату согласия")
        self.assertIs(self.api.faces_status()["enabled"], False)

    def test_enable_is_refused_from_a_foreign_http_client(self):
        """Включение решает человек у сервера, даже с полным правом."""
        legal_mod.accept(biometrics=True)
        with http_call(peer="10.9.8.7", scopes=("sources", "server_config")):
            got = self.api.faces_enable({})
        self.assertIs(got["ok"], False)
        self.assertEqual(got.get("code"), "window")
        self.assertIn("машины сервера", got["error"])
        self.assertIs(self.api.faces_status()["enabled"], False)

    def test_enable_is_allowed_at_the_server_loopback(self):
        legal_mod.accept(biometrics=True)
        self.add_models()
        with http_call(peer="127.0.0.1", scopes=("server_config",)):
            got = self.api.faces_enable({})
        self.assertTrue(got["ok"], got)
        self.assertIs(self.api.faces_status()["enabled"], True)

    def test_disable_is_allowed_remotely(self):
        legal_mod.accept(biometrics=True)
        self.add_models()
        self.assertTrue(self.api.faces_enable({})["ok"])
        with http_call(peer="10.9.8.7", scopes=("sources",)):
            got = self.api.faces_disable({})
        self.assertTrue(got["ok"], got)
        self.assertIs(self.api.faces_status()["enabled"], False)

    def test_deletion_still_works_while_enabled(self):
        legal_mod.accept(biometrics=True)
        self.add_models()
        video_id, file_id = self.add_video()
        person_id = self.add_person()
        self.add_face(video_id, file_id, person_id=person_id)
        self.assertTrue(self.api.faces_enable({})["ok"])
        deleted = self.api.person_delete({"id": person_id})
        self.assertTrue(deleted["ok"], deleted)
        self.assertEqual(self.count("faces"), 1,
                         "удаление человека стёрло его лица")
        wiped = self.api.faces_wipe_all({"confirm": "УДАЛИТЬ"})
        self.assertTrue(wiped["ok"], wiped)
        self.assertEqual(self.count("faces"), 0)
        self.assertIs(self.api.faces_status()["enabled"], True,
                      "стирание данных изменило переключатель")


class _BlockingDetector(_FakeDetector):
    """Детектор, который держит первый кадр, пока тест не отпустит."""

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def detect(self, image):
        if not self.entered.is_set():
            self.entered.set()
            self.release.wait(10)
        return super().detect(image)


class TestFacesIndexWorker(FacesApiCase):
    """L2.2: воркер индексации лиц - кнопка, общий замок, честный прогресс."""

    def test_start_without_consent_is_refused_by_name(self):
        got = self.api.faces_index_start({})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("need_consent"), True)
        self.assertIn("согласие", got["error"].lower())
        self.assertIn("биометри", got["error"].lower())
        self.assertIs(self.api.faces_status()["running"], False)
        self.assertIs(self.api.poll(0)["busy"], False)

    def test_start_without_enable_is_refused_by_name(self):
        self.add_models()
        legal_mod.accept(biometrics=True)
        got = self.api.faces_index_start({})
        self.assertIs(got["ok"], False)
        self.assertIn("выключено", got["error"].lower())
        self.assertIs(self.api.faces_status()["running"], False)

    def test_start_without_models_is_refused_by_name(self):
        legal_mod.accept(biometrics=True)
        legal_mod.set_faces_enabled(True)
        got = self.api.faces_index_start({})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("model_present"), False)
        self.assertIn("модели", got["error"].lower())

    def test_start_while_busy_is_refused_by_name(self):
        self.enable_faces()
        self.api._busy = True
        self.addCleanup(setattr, self.api, "_busy", False)
        got = self.api.faces_index_start({})
        self.assertIs(got["ok"], False)
        self.assertIn("занято", got["error"].lower())
        self.assertIs(self.api.faces_status()["running"], False)

    def test_repeat_run_skips_unchanged_files(self):
        self.enable_faces()
        self.add_photo()
        self.add_photo()
        _detector, _embedder, loader = self.patch_models()
        self.assertTrue(self.api.faces_index_start({})["ok"])
        status = self.wait_faces(self.api)
        self.assertEqual(loader.call_count, 1,
                         "модели загружены не один раз за прогон")
        self.assertIn("проиндексировано 2", status["summary"])
        self.assertEqual(self.count("face_files"), 2)
        faces_before = self.count("faces")
        self.assertEqual(faces_before, 2)
        self.assertIs(self.api.poll(0)["busy"], False)

        self.assertTrue(self.api.faces_index_start({})["ok"])
        status = self.wait_faces(self.api)
        self.assertIn("проиндексировано 0", status["summary"])
        self.assertIn("пропущено 2", status["summary"])
        self.assertEqual(self.count("faces"), faces_before,
                         "повторный прогон удвоил лица")
        self.assertEqual(loader.call_count, 2,
                         "модели должны грузиться раз на прогон")

    def test_indexer_writes_crops_to_the_profile_cache(self):
        """Ф3 подключён к воркеру: кроп пишется в кэш профиля под потолком."""
        self.enable_faces()
        self.add_photo()
        self.patch_models()
        self.assertTrue(self.api.faces_index_start({})["ok"])
        self.wait_faces(self.api)
        rows = self.conn.execute(
            "SELECT crop_path FROM faces WHERE crop_path IS NOT NULL"
        ).fetchall()
        self.assertTrue(rows, "кропы не записаны в faces.crop_path")
        cache = faces.crops_dir().resolve()
        for row in rows:
            path = Path(row["crop_path"])
            self.assertTrue(path.is_file(), f"кропа нет на диске: {path}")
            self.assertTrue(path.resolve().is_relative_to(cache),
                            f"кроп вне папки кэша профиля: {path}")
        self.assertTrue(self.crop_calls, "crop_to_cache не вызывался")
        folder, cap, _bbox = self.crop_calls[0]
        self.assertEqual(folder.resolve(), cache)
        self.assertEqual(cap, faces.CROPS_LRU_BYTES)

    def test_changed_file_is_reindexed(self):
        self.enable_faces()
        _video, file_id, path = self.add_photo()
        self.add_photo()
        self.patch_models()
        self.assertTrue(self.api.faces_index_start({})["ok"])
        self.wait_faces(self.api)
        first = self.conn.execute(
            "SELECT size, mtime FROM face_files WHERE file_id=?",
            (file_id,)).fetchone()
        faces_before = self.count("faces")
        time.sleep(0.01)
        path.write_bytes(path.read_bytes() + b"changed")
        os.utime(path, (time.time() + 5, time.time() + 5))
        self.assertTrue(self.api.faces_index_start({})["ok"])
        status = self.wait_faces(self.api)
        self.assertIn("проиндексировано 1", status["summary"])
        self.assertIn("пропущено 1", status["summary"])
        again = self.conn.execute(
            "SELECT size, mtime FROM face_files WHERE file_id=?",
            (file_id,)).fetchone()
        self.assertNotEqual(first["mtime"], again["mtime"])
        self.assertEqual(again["size"], path.stat().st_size)
        self.assertEqual(self.count("faces"), faces_before,
                         "переиндексация добавила лиц вместо замены")

    def test_running_progress_and_second_start(self):
        self.enable_faces()
        self.add_photo()
        self.add_photo()
        detector = _BlockingDetector()
        self.patch_models(detector=detector)
        self.addCleanup(detector.release.set)
        self.assertTrue(self.api.faces_index_start({})["ok"])
        self.assertTrue(detector.entered.wait(5), "воркер не дошёл до кадра")
        status = self.api.faces_status()
        self.assertIs(status["running"], True)
        self.assertEqual(status["running_reason"], "")
        self.assertEqual(status["progress"]["total"], 2)
        self.assertEqual(status["progress"]["done"], 0)
        self.assertIs(self.api.poll(0)["busy"], True)
        second = self.api.faces_index_start({})
        self.assertIs(second["ok"], False)
        self.assertIn("уже идёт", second["error"])
        detector.release.set()
        status = self.wait_faces(self.api)
        self.assertIs(status["running"], False)
        self.assertEqual(status["progress"]["done"], 2)
        self.assertIn("Готово", status["summary"])
        self.assertIs(self.api.poll(0)["busy"], False)

    def test_stop_leaves_files_whole_and_names_the_run(self):
        self.enable_faces()
        self.add_photo()
        self.add_photo()
        detector = _BlockingDetector()
        self.patch_models(detector=detector)
        self.addCleanup(detector.release.set)
        self.assertTrue(self.api.faces_index_start({})["ok"])
        self.assertTrue(detector.entered.wait(5), "воркер не дошёл до кадра")
        self.assertTrue(self.api.faces_index_stop({})["ok"])
        detector.release.set()
        status = self.wait_faces(self.api)
        self.assertIs(status["running"], False)
        self.assertIn("Остановлено", status["summary"])
        self.assertIs(self.api.poll(0)["busy"], False)
        # Один файл успел целиком (кадр атомарен), второй не тронут:
        # половины файла в базе быть не может.
        self.assertEqual(self.count("face_files"), 1)
        for row in self.conn.execute("SELECT file_id, faces FROM face_files"):
            stored = self.conn.execute(
                "SELECT COUNT(*) n FROM faces WHERE file_id=?",
                (row["file_id"],)).fetchone()["n"]
            self.assertEqual(stored, row["faces"],
                             "запись кэша врёт о числе лиц файла")

    def test_stop_when_idle_is_named(self):
        got = self.api.faces_index_stop({})
        self.assertIs(got["ok"], False)
        self.assertIn("не идёт", got["error"])

    def test_model_error_is_named_and_the_lock_is_released(self):
        self.enable_faces()
        self.add_photo()
        with mock.patch(
                "app.api.faces.faces_mod.FaceModels.load",
                side_effect=faces.FaceModelError(
                    "модели лиц не загрузились из профиля: тест")):
            self.assertTrue(self.api.faces_index_start({})["ok"])
            status = self.wait_faces(self.api)
        self.assertIn("Ошибка", status["summary"])
        self.assertIn("модели", status["summary"].lower())
        self.assertIsNotNone(status["error"])
        self.assertIs(self.api.poll(0)["busy"], False)

    def test_ffmpeg_missing_is_named_per_file(self):
        self.enable_faces()
        self.add_video()  # .mp4: без ffmpeg кадры не извлечь
        self.patch_models()
        with mock.patch("app.faces_index.find_ffmpeg", return_value=None):
            self.assertTrue(self.api.faces_index_start({})["ok"])
            status = self.wait_faces(self.api)
        self.assertIn("ошибок 1", status["summary"])
        self.assertIn("ffmpeg", status["summary"].lower())
        self.assertEqual(self.count("face_files"), 0)


class _FakeResponse:
    """Ответ urllib для установщика моделей: тело частями и Content-Length."""

    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0
        self.headers = {"Content-Length": str(len(data))}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self._data) - self._pos
        chunk = self._data[self._pos:self._pos + size]
        self._pos += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


INSTALL_BODIES = {
    f"https://example.invalid/{faces.DETECTOR_MODEL}": b"yunet-weights",
    f"https://example.invalid/{faces.EMBEDDER_MODEL}": b"sface-weights",
}
INSTALL_MODELS = tuple(
    {"name": name, "component": f"тест {name}", "license": "MIT",
     "url": f"https://example.invalid/{name}", "page": "",
     "size": len(INSTALL_BODIES[f"https://example.invalid/{name}"]),
     "sha256": hashlib.sha256(
         INSTALL_BODIES[f"https://example.invalid/{name}"]).hexdigest()}
    for name in (faces.DETECTOR_MODEL, faces.EMBEDDER_MODEL))


class TestFacesModelsInstall(FacesApiCase):
    """Установка весов лиц по кнопке: фон, прогресс в статусе, отмена, пины."""

    def setUp(self):
        super().setUp()
        for target, value in (
                ("app.faces_models.MODELS", INSTALL_MODELS),
                ("app.faces_models.RETRY_DELAY", 0)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        faces_models.clear_hash_cache()
        self.addCleanup(faces_models.clear_hash_cache)
        self.calls: list[str] = []

    def serve(self, bodies=None, fail=None):
        """Подменить сеть установщика: тела по URL или один общий сбой."""
        bodies = bodies if bodies is not None else INSTALL_BODIES

        def fake_open(request, timeout=120):
            self.calls.append(request.full_url)
            if fail is not None:
                raise fail
            return _FakeResponse(bodies[request.full_url])

        patcher = mock.patch("app.faces_models._open", fake_open)
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait_models(self, timeout=15.0):
        wait_until(lambda: not self.api.faces_status()["models"]["running"],
                   timeout=timeout, message="установка моделей не завершилась")
        return self.api.faces_status()["models"]

    def test_start_installs_and_repeat_is_already(self):
        self.serve()
        got = self.api.faces_models_start({})
        self.assertTrue(got["ok"], got)
        state = self.wait_models()
        self.assertEqual(state["phase"], "done")
        self.assertEqual(state["pct"], 100)
        self.assertIsNone(state["error"])
        self.assertIs(self.api.faces_status()["model_present"], True)
        folder = self.dir / "profile" / faces_models.MODELS_DIR_NAME
        for name, data in INSTALL_BODIES.items():
            self.assertEqual((folder / name.rsplit("/", 1)[-1]).read_bytes(),
                             data)
        calls = len(self.calls)
        again = self.api.faces_models_start({})
        self.assertEqual(again, {"ok": True, "already": True,
                                 "model_present": True})
        self.assertEqual(len(self.calls), calls, "повтор пошёл в сеть")

    def test_bad_hash_is_not_installed(self):
        bad = dict(INSTALL_BODIES)
        original = bad[f"https://example.invalid/{faces.EMBEDDER_MODEL}"]
        bad[f"https://example.invalid/{faces.EMBEDDER_MODEL}"] = b"y" * len(original)
        self.serve(bad)
        self.assertTrue(self.api.faces_models_start({})["ok"])
        state = self.wait_models()
        self.assertEqual(state["phase"], "error")
        self.assertIn("sha256", state["error"])
        self.assertIs(self.api.faces_status()["model_present"], False)

    def test_no_network_is_named(self):
        self.serve(fail=urllib.error.URLError("нет соединения"))
        self.assertTrue(self.api.faces_models_start({})["ok"])
        state = self.wait_models()
        self.assertEqual(state["phase"], "error")
        self.assertIn("сеть", state["error"].lower())
        self.assertEqual(len(self.calls), faces_models.ATTEMPTS)

    def test_stop_cancels_the_install(self):
        entered = threading.Event()
        release = threading.Event()

        class _Blocking(_FakeResponse):
            def read(inner, size=-1):
                if not entered.is_set():
                    entered.set()
                    release.wait(10)
                return super().read(size)

        def fake_open(request, timeout=120):
            self.calls.append(request.full_url)
            return _Blocking(INSTALL_BODIES[request.full_url])

        with mock.patch("app.faces_models._open", fake_open):
            self.assertTrue(self.api.faces_models_start({})["ok"])
            self.assertTrue(entered.wait(5), "установка не дошла до сети")
            self.assertTrue(self.api.faces_models_stop({})["ok"])
            release.set()
            state = self.wait_models()
        self.assertEqual(state["phase"], "cancelled")
        self.assertIs(self.api.faces_status()["model_present"], False)

    def test_stop_when_idle_is_named(self):
        got = self.api.faces_models_stop({})
        self.assertIs(got["ok"], False)
        self.assertIn("не идёт", got["error"])


# Сеть в домене лиц запрещена: кадры извлекает внешний ffmpeg, лица считают
# локальные модели. Единственное исключение - установка весов по кнопке:
# сетевой код живёт только в app/faces_models.py, а API лиц его вызывает.
# Страж - AST, а не поиск подстроки: комментарий или строка «http» не
# считаются импортом.
NETWORK_MODULES = frozenset({"socket", "urllib", "http", "requests",
                             "curl_cffi"})
FACE_CODE_FILES = ("app/faces.py", "app/faces_index.py",
                   "app/faces_cluster.py", "app/api/faces.py")
MODELS_INSTALLER = "app/faces_models.py"


def network_imports(source: str) -> list[str]:
    """Имена сетевых модулей, импортированных в коде (AST), по порядку.

    Относительные импорты (level > 0) - свои модули пакета (app.http -
    наш), а не сетевой stdlib; динамический импорт с литеральным именем
    (__import__("socket"), importlib.import_module("urllib.request"))
    ловится как вызов.
    """
    hits: list[str] = []
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module or ""]
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            dynamic = (
                (isinstance(func, ast.Name) and func.id == "__import__")
                or (isinstance(func, ast.Attribute)
                    and func.attr == "import_module"))
            arg = node.args[0]
            if dynamic and isinstance(arg, ast.Constant) \
                    and isinstance(arg.value, str):
                names = [arg.value]
        for name in names:
            if name.split(".")[0] in NETWORK_MODULES:
                hits.append(name)
    return hits


class TestFacesNetworkGuard(unittest.TestCase):
    """Ф8: домен лиц не тянет сеть - только внешний ffmpeg и установщик."""

    def test_face_domain_never_imports_the_network(self):
        problems = []
        for name in FACE_CODE_FILES:
            path = ROOT / name
            self.assertTrue(path.is_file(), f"{name} пропал")
            for module in network_imports(path.read_text(encoding="utf-8")):
                problems.append(f"{name}: импорт сетевого модуля {module}")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_network_code_lives_only_in_the_models_installer(self):
        """Установка весов - единственное место с сетью, и оно названо.

        Пустой список здесь означал бы, что страж проверяет не то: без
        сети установщик моделей не скачает ничего.
        """
        source = (ROOT / MODELS_INSTALLER).read_text(encoding="utf-8")
        self.assertEqual(network_imports(source),
                         ["http.client", "urllib.error", "urllib.request"],
                         f"{MODELS_INSTALLER}: сетевые импорты изменились - "
                         "обнови страж осознанно")
        self.assertIn("def _open(", source,
                      "сетевой шов установщика пропал - тесты не смогут "
                      "подменить сеть")

    def test_guard_catches_network_imports(self):
        """Образец доказывает, что страж не пустой."""
        sample = ("import socket\n"
                  "from urllib.request import urlopen\n"
                  "import requests\n"
                  "import curl_cffi\n"
                  "from http import client\n"
                  "import importlib\n"
                  "importlib.import_module('socket')\n"
                  "from ..http import context\n")
        self.assertEqual(network_imports(sample),
                         ["socket", "urllib.request", "requests",
                          "curl_cffi", "http", "socket"])

    def test_faces_index_uses_the_external_ffmpeg_not_the_network(self):
        """Кадры извлекает только внешний ffmpeg (subprocess), без сети."""
        source = (ROOT / "app" / "faces_index.py").read_text(encoding="utf-8")
        self.assertEqual(network_imports(source), [])
        self.assertIn("subprocess", source,
                      "внешний ffmpeg больше не запускается - страж проверяет "
                      "не то")
        self.assertIn("ffmpeg", source)


class TestPeopleRead(FacesApiCase):
    def setUp(self):
        super().setUp()
        self.video_yt, self.file_yt = self.add_video("youtube")
        self.video_ph, self.file_ph = self.add_video("pornhub")

    def test_people_list_fields_and_adult_flag(self):
        mixed = self.add_person("Смешанный")
        adult = self.add_person("Взрослый")
        hidden = self.add_person("Скрытый", hidden=1)
        empty = self.add_person("Пустой")
        cover = self.add_face(self.video_yt, self.file_yt, person_id=mixed)
        self.add_face(self.video_ph, self.file_ph, person_id=mixed)
        self.add_face(self.video_ph, self.file_ph, person_id=adult)
        self.add_face(self.video_yt, self.file_yt, person_id=hidden)

        people = {item["id"]: item for item in
                  self.api.people_list()["people"]}
        self.assertEqual(set(people), {mixed, adult, hidden, empty})
        self.assertEqual(set(people[mixed]),
                         {"id", "name", "hidden", "faces", "adult",
                          "cover_face_id"})
        self.assertEqual(people[mixed]["faces"], 2)
        self.assertIs(people[mixed]["adult"], False,
                      "лицо на обычной площадке снимает взрослость")
        self.assertIs(people[adult]["adult"], True)
        self.assertIs(people[hidden]["hidden"], True)
        self.assertIs(people[hidden]["adult"], False)
        self.assertIs(people[empty]["adult"], False,
                      "человек без лиц не взрослый")
        self.assertEqual(people[mixed]["cover_face_id"], None)

    def test_cover_face_id_comes_from_persons(self):
        person_id = self.add_person()
        face_id = self.add_face(self.video_yt, self.file_yt,
                                person_id=person_id)
        self.conn.execute("UPDATE persons SET cover_face_id=? WHERE id=?",
                          (face_id, person_id))
        got = self.api.people_list()["people"][0]
        self.assertEqual(got["cover_face_id"], face_id)

    def test_person_get_returns_faces_without_file_paths(self):
        person_id = self.add_person("Аня")
        crop = self.add_crop()
        face_id = self.add_face(self.video_yt, self.file_yt,
                                person_id=person_id, crop=crop)
        got = self.api.person_get({"id": person_id})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["person"]["id"], person_id)
        self.assertEqual(got["person"]["name"], "Аня")
        self.assertEqual(got["person"]["faces"], 1)
        self.assertEqual(len(got["faces"]), 1)
        face = got["faces"][0]
        self.assertEqual(face["id"], face_id)
        self.assertIs(face["has_crop"], True)
        self.assertEqual(face["bbox"], [0, 0, 10 + self._n, 10])
        text = json.dumps(got, ensure_ascii=False)
        self.assertNotIn(crop, text, "путь кропа утёк наружу")
        self.assertNotIn("crop_path", text)
        self.assertNotIn("embedding", text)

    def test_person_get_missing_is_named(self):
        got = self.api.person_get({"id": 999})
        self.assertIs(got["ok"], False)
        self.assertIn("999", got["error"])
        self.assertIs(self.api.person_get({"id": "мусор"})["ok"], False)


class TestFaceThumbs(FacesApiCase):
    def setUp(self):
        super().setUp()
        self.video_yt, self.file_yt = self.add_video("youtube")
        self.video_ph, self.file_ph = self.add_video("pornhub")

    def test_batch_of_crops_as_data_uri(self):
        crop = self.add_crop()
        face_id = self.add_face(self.video_yt, self.file_yt, crop=crop)
        missing = self.add_face(self.video_yt, self.file_yt)
        got = self.api.get_face_thumbs({"ids": [face_id, missing]})
        self.assertTrue(got["ok"], got)
        self.assertEqual(list(got["thumbs"]), [str(face_id)])
        self.assertTrue(got["thumbs"][str(face_id)].startswith(
            "data:image/jpeg;base64,"))
        self.assertNotIn(crop, json.dumps(got), "путь кропа утёк наружу")

    def test_empty_and_bad_ids(self):
        self.assertEqual(self.api.get_face_thumbs({"ids": []}),
                         {"ok": True, "thumbs": {}})
        self.assertIs(self.api.get_face_thumbs({"ids": "мусор"})["ok"], False)

    def test_batch_limit_is_the_same_as_get_thumbs(self):
        first = self.add_face(self.video_yt, self.file_yt)
        second = self.add_face(self.video_yt, self.file_yt)
        with mock.patch("app.gui.THUMB_BATCH_LIMIT", 1):
            got = self.api.get_face_thumbs({"ids": [first, second]})
        self.assertIs(got["ok"], False)
        self.assertIn("максимум 1", got["error"])

    def test_adult_person_crops_need_18_confirm(self):
        person_id = self.add_person()
        crop = self.add_crop()
        face_id = self.add_face(self.video_ph, self.file_ph,
                                person_id=person_id, crop=crop)
        refused = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertIs(refused["ok"], False)
        self.assertIs(refused["adult_confirm"], True)
        legal_mod.accept(adult=True)
        got = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertTrue(got["ok"], got)
        self.assertIn(str(face_id), got["thumbs"])

    def test_non_adult_person_crops_do_not_need_confirm(self):
        person_id = self.add_person()
        crop = self.add_crop()
        face_id = self.add_face(self.video_yt, self.file_yt,
                                person_id=person_id, crop=crop)
        got = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertTrue(got["ok"], got)
        self.assertIn(str(face_id), got["thumbs"])

    def test_face_without_person_on_adult_platform_needs_18_confirm(self):
        """Гейт - по платформе видео КАЖДОГО лица, а не только персоны."""
        face_id = self.add_face(self.video_ph, self.file_ph,
                                crop=self.add_crop())
        refused = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertIs(refused["ok"], False)
        self.assertIs(refused["adult_confirm"], True)
        legal_mod.accept(adult=True)
        got = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertTrue(got["ok"], got)
        self.assertIn(str(face_id), got["thumbs"])

    def test_mixed_person_is_gated_per_face_not_by_person(self):
        """Смешанный человек: взрослый кроп закрыт, обычный - открыт."""
        person_id = self.add_person()
        youtube = self.add_face(self.video_yt, self.file_yt,
                                person_id=person_id, crop=self.add_crop("yt.jpg"))
        adult = self.add_face(self.video_ph, self.file_ph,
                              person_id=person_id,
                              crop=self.add_crop("ph.jpg"))
        refused = self.api.get_face_thumbs({"ids": [adult]})
        self.assertIs(refused["ok"], False)
        self.assertIs(refused["adult_confirm"], True)
        got = self.api.get_face_thumbs({"ids": [youtube]})
        self.assertTrue(got["ok"], got)
        self.assertIn(str(youtube), got["thumbs"])

    def test_person_heuristic_is_additional_to_the_platform_gate(self):
        """Взрослый человек закрывает пачку, даже если платформа обычная."""
        rows = [{"id": 1, "platform": "youtube", "person_id": 7}]
        with mock.patch("app.api.faces._adult_person_ids",
                        return_value={7}):
            refused = self.api._face_adult_gate(rows)
        self.assertIsNotNone(refused)
        self.assertIs(refused["adult_confirm"], True)

    def test_total_crop_size_limit_is_named(self):
        """Пачка крупных кропов сверх предела - отказ с названным лимитом."""
        first = self.add_face(self.video_yt, self.file_yt,
                              crop=self.add_crop("first.jpg", b"x" * 1000))
        second = self.add_face(self.video_yt, self.file_yt,
                               crop=self.add_crop("second.jpg", b"x" * 1000))
        with mock.patch("app.api.faces.FACE_THUMBS_MAX_BYTES", 2000):
            got = self.api.get_face_thumbs({"ids": [first, second]})
        self.assertIs(got["ok"], False)
        self.assertIn("2000", got["error"], "отказ не назвал лимит")
        self.assertIn("кроп", got["error"].lower())
        self.assertNotIn("thumbs", got, "отказ вернул часть кропов")

    def test_small_crops_pass_under_the_total_limit(self):
        face_id = self.add_face(self.video_yt, self.file_yt,
                                crop=self.add_crop("small.jpg", b"x" * 100))
        with mock.patch("app.api.faces.FACE_THUMBS_MAX_BYTES", 2000):
            got = self.api.get_face_thumbs({"ids": [face_id]})
        self.assertTrue(got["ok"], got)
        self.assertIn(str(face_id), got["thumbs"])


class TestFacesMarks(FacesApiCase):
    def setUp(self):
        super().setUp()
        self.video_id, self.file_id = self.add_video()

    def test_person_rename_and_clear(self):
        person_id = self.add_person()
        got = self.api.person_rename({"id": person_id, "name": "  Аня  "})
        self.assertTrue(got["ok"], got)
        self.assertEqual(self.person(person_id)["name"], "Аня")
        self.api.person_rename({"person_id": person_id, "name": "   "})
        self.assertIsNone(self.person(person_id)["name"],
                          "пустое имя - снова безымянный")

    def test_person_hide_and_show(self):
        person_id = self.add_person()
        self.api.person_hide({"id": person_id})
        self.assertEqual(self.person(person_id)["hidden"], 1)
        self.api.person_hide({"id": person_id, "hidden": False})
        self.assertEqual(self.person(person_id)["hidden"], 0)

    def test_face_assign_and_unassign(self):
        person_id = self.add_person()
        face_id = self.add_face(self.video_id, self.file_id)
        got = self.api.face_assign({"face_id": face_id,
                                    "person_id": person_id})
        self.assertTrue(got["ok"], got)
        row = self.face(face_id)
        self.assertEqual(row["person_id"], person_id)
        self.assertEqual(row["assigned_by"], "human")
        got = self.api.face_unassign({"face_id": face_id})
        self.assertTrue(got["ok"], got)
        row = self.face(face_id)
        self.assertIsNone(row["person_id"])
        self.assertEqual(row["assigned_by"], "cluster")

    def test_missing_rows_are_named(self):
        self.assertIs(self.api.person_rename({"id": 999, "name": "x"})["ok"],
                      False)
        self.assertIn("999", self.api.person_hide({"id": 999})["error"])
        got = self.api.face_assign({"face_id": 999, "person_id": 1})
        self.assertIs(got["ok"], False)
        self.assertIn("999", got["error"])
        self.assertIs(self.api.face_unassign({"face_id": 999})["ok"], False)

    def test_bad_ids_are_refused_not_raised(self):
        self.assertIs(self.api.person_rename({"id": "мусор"})["ok"], False)
        self.assertIs(self.api.face_assign({"face_id": 1})["ok"], False)


class TestFacesSources(FacesApiCase):
    def setUp(self):
        super().setUp()
        self.video_id, self.file_id = self.add_video()

    def test_recluster_cluster_creates_people(self):
        for _ in range(3):
            self.add_face(self.video_id, self.file_id, embedding=(1.0, 0.0))
        got = self.api.faces_recluster({"mode": "cluster"})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["persons_created"], 1)
        self.assertEqual(self.count("persons"), 1)

    def test_recluster_rebuild_is_the_default(self):
        self.add_face(self.video_id, self.file_id)
        got = self.api.faces_recluster()
        self.assertTrue(got["ok"], got)
        self.assertIn("merge_suggestions", got)
        self.assertIs(self.api.faces_recluster({"mode": "выдумка"})["ok"],
                      False)

    def test_merge_moves_faces_and_deletes_source(self):
        source = self.add_person("Источник")
        target = self.add_person()
        moved = self.add_face(self.video_id, self.file_id, person_id=source)
        got = self.api.person_merge({"source": source, "target": target})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["moved"], 1)
        self.assertEqual(self.face(moved)["person_id"], target)
        self.assertIsNone(self.person(source))
        self.assertEqual(self.person(target)["name"], "Источник",
                         "имя источника переехало к безымянной цели")

    def test_split_creates_a_new_person(self):
        person_id = self.add_person()
        first = self.add_face(self.video_id, self.file_id,
                              person_id=person_id)
        second = self.add_face(self.video_id, self.file_id,
                               person_id=person_id)
        got = self.api.person_split({"id": person_id, "face_ids": [second]})
        self.assertTrue(got["ok"], got)
        self.assertIs(got["created"], True)
        self.assertEqual(self.face(second)["person_id"], got["target"])
        self.assertEqual(self.face(first)["person_id"], person_id)

    def test_split_into_existing_person(self):
        person_id = self.add_person()
        target = self.add_person()
        face_id = self.add_face(self.video_id, self.file_id,
                                person_id=person_id)
        got = self.api.person_split({"id": person_id, "face_ids": [face_id],
                                     "target_person_id": target})
        self.assertTrue(got["ok"], got)
        self.assertIs(got["created"], False)
        self.assertEqual(self.face(face_id)["person_id"], target)

    def test_delete_returns_faces_to_the_auto_pool(self):
        person_id = self.add_person()
        face_id = self.add_face(self.video_id, self.file_id,
                                person_id=person_id, assigned_by="human")
        got = self.api.person_delete({"id": person_id})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["faces"], 1)
        self.assertIsNone(self.person(person_id))
        row = self.face(face_id)
        self.assertIsNone(row["person_id"])
        self.assertEqual(row["assigned_by"], "cluster",
                         "лицо осталось бы закреплённым за удалённым человеком")

    def test_wipe_requires_typed_confirmation(self):
        person_id = self.add_person()
        self.add_face(self.video_id, self.file_id, person_id=person_id)
        refused = self.api.faces_wipe_all({"confirm": "да"})
        self.assertIs(refused["ok"], False)
        self.assertEqual(refused["needs_confirm"], "УДАЛИТЬ")
        self.assertEqual(self.count("faces"), 1, "данные стёрты без подтверждения")
        got = self.api.faces_wipe_all({"confirm": " удалить "})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got, {"ok": True, "persons": 1, "faces": 1,
                               "files": 0, "crops": 0})
        for table in ("faces", "persons", "face_files"):
            self.assertEqual(self.count(table), 0, table)

    def test_wipe_deletes_crop_files_only_inside_the_cache(self):
        """Кропы кэша уходят вместе со строками; файл вне кэша - нет."""
        cache = faces.crops_dir()
        cache.mkdir(parents=True, exist_ok=True)
        inside = cache / "inside.jpg"
        inside.write_bytes(b"crop")
        index = cache / faces.CROP_INDEX
        index.write_text("{}", encoding="utf-8")
        outside = self.dir / "outside.jpg"
        outside.write_bytes(b"keep")
        person_id = self.add_person()
        self.add_face(self.video_id, self.file_id, person_id=person_id,
                      crop=str(inside))
        self.add_face(self.video_id, self.file_id, crop=str(outside))
        got = self.api.faces_wipe_all({"confirm": "УДАЛИТЬ"})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["crops"], 1)
        self.assertFalse(inside.exists(), "кроп кэша остался сиротой")
        self.assertTrue(outside.exists(), "удалён файл вне папки кэша")
        self.assertTrue(index.exists(), "индекс кэша - не кроп, его не трогаем")


class TestScopesAreDeclared(unittest.TestCase):
    """Права целей - в реестре; точное зеркало держит test_ui_http_scopes."""

    def test_each_face_target_has_its_scope(self):
        from app.http import scopes
        for name, scope in SCOPE_OF_FACES.items():
            with self.subTest(name=name):
                self.assertEqual(scopes.scope_for(name), scope)


if __name__ == "__main__":
    unittest.main()
