"""Ф6: API-домен лиц (app/api/faces.py) на настоящей схеме v17.

База - временный файл профиля (GuiCase), никаких моков SQL: проверяется
поведение фасада Api - права целей, честные отказы, CRUD людей/лиц,
взрослый гейт кропов и приватность (пути файлов наружу не уходят).
"""

import ast
import json
import unittest
from pathlib import Path
from unittest import mock

from app import faces, legal as legal_mod
from app.http.context import http_call
from tests.test_gui import GuiCase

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
    # выключение доступно и удалённо (sources)
    "faces_enable": "server_config", "faces_disable": "sources",
}


class FacesApiCase(GuiCase):
    """Временная база профиля + строки видео/файлов для лиц."""

    def setUp(self):
        super().setUp()
        for target, value in (
                ("app.legal.legal_path", self.dir / "legal.json"),
                ("app.api.faces.profile_dir", self.dir / "profile")):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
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
        self.assertIn("не построено", got["running_reason"])
        self.assertIn("воркер", got["running_reason"])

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
        self.assertIs(self.api.faces_status()["enabled"], True)
        self.assertEqual(self.api.faces_status()["reason"], "")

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


# Сеть в домене лиц запрещена: кадры извлекает внешний ffmpeg, лица считают
# локальные модели. Страж - AST, а не поиск подстроки: комментарий или
# строка «http» не считаются импортом.
NETWORK_MODULES = frozenset({"socket", "urllib", "http", "requests",
                             "curl_cffi"})
FACE_CODE_FILES = ("app/faces.py", "app/faces_index.py",
                   "app/faces_cluster.py", "app/api/faces.py")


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
    """Ф8: домен лиц не тянет сетевые модули - только внешний ffmpeg."""

    def test_face_domain_never_imports_the_network(self):
        problems = []
        for name in FACE_CODE_FILES:
            path = ROOT / name
            self.assertTrue(path.is_file(), f"{name} пропал")
            for module in network_imports(path.read_text(encoding="utf-8")):
                problems.append(f"{name}: импорт сетевого модуля {module}")
        self.assertEqual(problems, [], "\n".join(problems))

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
                               "files": 0})
        for table in ("faces", "persons", "face_files"):
            self.assertEqual(self.count(table), 0, table)


class TestScopesAreDeclared(unittest.TestCase):
    """Права целей - в реестре; точное зеркало держит test_ui_http_scopes."""

    def test_each_face_target_has_its_scope(self):
        from app.http import scopes
        for name, scope in SCOPE_OF_FACES.items():
            with self.subTest(name=name):
                self.assertEqual(scopes.scope_for(name), scope)


if __name__ == "__main__":
    unittest.main()
