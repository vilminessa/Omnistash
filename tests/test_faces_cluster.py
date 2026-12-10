"""Ф5: кластеризация лиц в людей и ручные операции (app/faces_cluster.py).

База - настоящая схема v17 на временном файле (Database), без моков SQL.
Лица - синтетические эмбеддинги: облака вокруг ортогональных центров плюс
шум, поэтому «кто с кем» известно заранее. Пороги сверяются с константами
модуля (они КАЛИБРУЮТСЯ): проверяется поведение, а не зашитое число.
"""

import json
import random
import tempfile
import unittest
from pathlib import Path

from app import db as db_mod
from app import faces, faces_cluster


def _cloud(center, spread, count, rng):
    """count нормированных точек вокруг center с гауссовым разбросом."""
    return [faces.l2_normalize([value + rng.gauss(0.0, spread)
                               for value in center])
            for _ in range(count)]


def _sample():
    """Два человека по 4 лица и 2 шумовых лица - детерминированно."""
    rng = random.Random(7)
    first = _cloud([1.0, 0.0, 0.0, 0.0], 0.03, 4, rng)
    second = _cloud([0.0, 1.0, 0.0, 0.0], 0.03, 4, rng)
    noise = [[0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    return first, second, noise


class _DbCase(unittest.TestCase):
    """Временная база библиотеки: настоящая схема v17, файл и видео в ней."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db = db_mod.Database(self.root / "library.db")
        self.addCleanup(self.db.close)
        self.conn = self.db.conn
        path = self.root / "video.mp4"
        path.write_bytes(b"placeholder")
        stat = path.stat()
        cursor = self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, status, "
            "first_seen_at, updated_at) VALUES (?,?,?,?,?,?)",
            ("youtube:v1", "youtube", "v1", "downloaded", "t", "t"))
        self.video_id = cursor.lastrowid
        cursor = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime) "
            "VALUES (?,?,?,?,?)",
            (self.video_id, "video", str(path), stat.st_size, stat.st_mtime))
        self.file_id = cursor.lastrowid
        self._faces = 0

    def add_person(self, name=None, hidden=0, cover=None):
        cursor = self.conn.execute(
            "INSERT INTO persons (name, hidden, cover_face_id, created_at, "
            "updated_at) VALUES (?,?,?,?,?)", (name, hidden, cover, "t", "t"))
        return int(cursor.lastrowid)

    def add_face(self, embedding, *, person_id=None, assigned_by="cluster",
                 score=0.9, crop=None, model="sface-test"):
        self._faces += 1
        cursor = self.conn.execute(
            "INSERT INTO faces (file_id, video_id, frame_ts, bbox_json, "
            "det_score, embedding, embedding_model, crop_path, person_id, "
            "assigned_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (self.file_id, self.video_id, float(self._faces),
             json.dumps([0, 0, 10, 10]), score,
             faces.pack_embedding(embedding), model, crop, person_id,
             assigned_by, "t"))
        return int(cursor.lastrowid)

    def person(self, person_id):
        return self.conn.execute(
            "SELECT * FROM persons WHERE id=?", (person_id,)).fetchone()

    def face(self, face_id):
        return self.conn.execute(
            "SELECT * FROM faces WHERE id=?", (face_id,)).fetchone()

    def persons(self):
        return self.conn.execute(
            "SELECT * FROM persons ORDER BY id").fetchall()

    def person_face_ids(self, person_id):
        return [int(row["id"]) for row in self.conn.execute(
            "SELECT id FROM faces WHERE person_id=? ORDER BY id",
            (person_id,))]

    def unassigned_ids(self):
        return [int(row["id"]) for row in self.conn.execute(
            "SELECT id FROM faces WHERE person_id IS NULL ORDER BY id")]


# ---------------------------------------------------------------------- #
#  Автоматическая кластеризация
# ---------------------------------------------------------------------- #

class TestClusterUnassigned(_DbCase):
    """DBSCAN по непривязанным: кластеры -> безымянные люди, шум остаётся."""

    def test_creates_unnamed_persons_and_leaves_noise(self):
        first, second, noise = _sample()
        ids_first = [self.add_face(vector) for vector in first]
        ids_second = [self.add_face(vector) for vector in second]
        ids_noise = [self.add_face(vector) for vector in noise]
        report = faces_cluster.cluster_unassigned(self.conn)
        self.assertEqual(report["faces"], 10)
        self.assertEqual(report["clusters"], 2)
        self.assertEqual(report["persons_created"], 2)
        self.assertEqual(report["faces_grouped"], 8)
        self.assertEqual(report["noise"], 2)
        people = self.persons()
        self.assertEqual(len(people), 2)
        self.assertTrue(all(person["name"] is None for person in people),
                        "автоматика не должна давать имён")
        self.assertTrue(all(person["cover_face_id"] is not None
                            for person in people),
                        "у человека с лицами обложка должна быть")
        groups = sorted(sorted(self.person_face_ids(person["id"]))
                        for person in people)
        self.assertEqual(groups, sorted([sorted(ids_first),
                                         sorted(ids_second)]))
        self.assertEqual(self.unassigned_ids(), ids_noise)
        for face_id in ids_noise:
            self.assertEqual(self.face(face_id)["assigned_by"], "cluster")

    def test_repeat_run_is_idempotent(self):
        first, second, _noise = _sample()
        for vector in first + second:
            self.add_face(vector)
        faces_cluster.cluster_unassigned(self.conn)
        before = [(person["id"], person["cover_face_id"])
                  for person in self.persons()]
        report = faces_cluster.cluster_unassigned(self.conn)
        self.assertEqual(report["persons_created"], 0)
        self.assertEqual(report["clusters"], 0)
        self.assertEqual([(person["id"], person["cover_face_id"])
                          for person in self.persons()], before)

    def test_human_faces_are_not_moved(self):
        first, _second, _noise = _sample()
        human = [self.add_face(vector, assigned_by="human")
                 for vector in first]
        auto = [self.add_face(vector) for vector in first]
        report = faces_cluster.cluster_unassigned(self.conn)
        self.assertEqual(report["skipped"], len(human))
        self.assertEqual(report["persons_created"], 1)
        for face_id in human:
            row = self.face(face_id)
            self.assertIsNone(row["person_id"])
            self.assertEqual(row["assigned_by"], "human")
        people = self.persons()
        self.assertEqual([self.person_face_ids(person["id"])
                          for person in people], [auto])

    def test_other_model_faces_are_skipped(self):
        old = self.add_face([1.0, 0.0, 0.0, 0.0], model="old-model")
        rng = random.Random(8)
        fresh = [self.add_face(vector, model="new-model")
                 for vector in _cloud([0.0, 1.0, 0.0, 0.0], 0.02, 3, rng)]
        report = faces_cluster.cluster_unassigned(self.conn)
        self.assertEqual(report["skipped"], 1)
        self.assertIsNone(self.face(old)["person_id"])
        grouped = {int(row["id"]) for row in self.conn.execute(
            "SELECT id FROM faces WHERE person_id IS NOT NULL")}
        self.assertEqual(grouped, set(fresh))


# ---------------------------------------------------------------------- #
#  Инкрементальная привязка
# ---------------------------------------------------------------------- #

class TestAssignFace(_DbCase):
    """Одно лицо: к похожему человеку или новый человек; повтор - skipped."""

    def test_attaches_to_existing_or_creates(self):
        rng = random.Random(1)
        for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.02, 3, rng):
            self.add_face(vector)
        faces_cluster.cluster_unassigned(self.conn)
        person = self.persons()[0]
        similar = self.add_face(faces.l2_normalize([0.97, 0.05, 0.0, 0.0]))
        report = faces_cluster.assign_face(self.conn, similar)
        self.assertEqual(report["status"], "attached")
        self.assertEqual(report["person"], person["id"])
        self.assertGreaterEqual(report["similarity"],
                                faces_cluster.ATTACH_THRESHOLD)
        self.assertEqual(len(self.persons()), 1)

        stranger = self.add_face([0.0, 0.0, 1.0, 0.0])
        report = faces_cluster.assign_face(self.conn, stranger)
        self.assertEqual(report["status"], "created")
        self.assertIsNone(self.person(report["person"])["name"])
        self.assertEqual(len(self.persons()), 2)

        again = faces_cluster.assign_face(self.conn, stranger)
        self.assertEqual(again["status"], "skipped")
        self.assertEqual(again["reason"], "assigned")
        self.assertEqual(len(self.persons()), 2)

    def test_pinned_face_is_skipped(self):
        face_id = self.add_face([1.0, 0.0, 0.0, 0.0], assigned_by="human")
        report = faces_cluster.assign_face(self.conn, face_id)
        self.assertEqual(report["status"], "skipped")
        self.assertEqual(report["reason"], "pinned")
        self.assertIsNone(self.face(face_id)["person_id"])
        self.assertEqual(self.persons(), [])

    def test_missing_face_is_named(self):
        with self.assertRaises(ValueError):
            faces_cluster.assign_face(self.conn, 999)


# ---------------------------------------------------------------------- #
#  «Пересобрать группы»
# ---------------------------------------------------------------------- #

class TestRebuildGroups(_DbCase):
    """DBSCAN по непривязанным: к существующему человеку или новый."""

    def test_attaches_cluster_to_existing_person(self):
        rng = random.Random(2)
        person = self.add_person()
        for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 4, rng):
            self.add_face(vector, person_id=person)
        original = self.person_face_ids(person)
        fresh = [self.add_face(vector) for vector in
                 _cloud([0.99, 0.08, 0.0, 0.0], 0.01, 3, rng)]
        report = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual(report["persons_created"], 0)
        self.assertEqual(report["faces_attached"], 3)
        self.assertEqual(len(self.persons()), 1)
        self.assertEqual(set(self.person_face_ids(person)),
                         set(fresh) | set(original))

    def test_creates_person_when_nobody_is_close(self):
        person = self.add_person()
        for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 3,
                             random.Random(3)):
            self.add_face(vector, person_id=person)
        # Косинус с [1, 0] ~ 0.4 < REBUILD_ATTACH_THRESHOLD.
        for vector in _cloud([0.4, 0.9165, 0.0, 0.0], 0.01, 3,
                             random.Random(4)):
            self.add_face(vector)
        report = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual(report["persons_created"], 1)
        self.assertEqual(report["faces_attached"], 0)
        people = self.persons()
        self.assertEqual(len(people), 2)
        self.assertIsNone(people[1]["name"])

    def test_rebuild_is_idempotent(self):
        person = self.add_person()
        for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 3,
                             random.Random(5)):
            self.add_face(vector, person_id=person)
        for vector in _cloud([0.99, 0.05, 0.0, 0.0], 0.01, 3,
                             random.Random(6)):
            self.add_face(vector)
        first = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual(first["faces_attached"], 3)
        snapshot = [(p["id"], p["cover_face_id"]) for p in self.persons()]
        second = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual(second["persons_created"], 0)
        self.assertEqual(second["faces_attached"], 0)
        self.assertEqual([(p["id"], p["cover_face_id"])
                          for p in self.persons()], snapshot)


# ---------------------------------------------------------------------- #
#  Инварианты: именованные люди и предложения слияний
# ---------------------------------------------------------------------- #

class TestNamedInvariant(_DbCase):
    """Два ИМЕНОВАННЫХ человека не сливаются: только предложение в отчёт."""

    def test_named_persons_are_never_merged(self):
        first = self.add_person(name="Аня")
        second = self.add_person(name="Аня-2")
        rng = random.Random(7)
        for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 3, rng):
            self.add_face(vector, person_id=first)
        for vector in _cloud([0.98, 0.02, 0.0, 0.0], 0.01, 3, rng):
            self.add_face(vector, person_id=second)
        report = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual([person["id"] for person in self.persons()],
                         [first, second])
        self.assertEqual([person["name"] for person in self.persons()],
                         ["Аня", "Аня-2"])
        pairs = [(item["source"], item["target"])
                 for item in report["merge_suggestions"]]
        self.assertIn((second, first), pairs)
        for item in report["merge_suggestions"]:
            self.assertTrue(item["source_name"])
            self.assertTrue(item["target_name"])
            self.assertGreaterEqual(item["similarity"],
                                    faces_cluster.MERGE_SUGGEST_THRESHOLD)

    def test_unnamed_persons_are_not_suggested(self):
        first = self.add_person()
        second = self.add_person()
        for person_id in (first, second):
            for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 2,
                                 random.Random(8)):
                self.add_face(vector, person_id=person_id)
        report = faces_cluster.rebuild_groups(self.conn)
        self.assertEqual(report["merge_suggestions"], [])

    def test_suggestion_appears_after_naming(self):
        first = self.add_person()
        second = self.add_person()
        for person_id in (first, second):
            for vector in _cloud([1.0, 0.0, 0.0, 0.0], 0.01, 2,
                                 random.Random(9)):
                self.add_face(vector, person_id=person_id)
        self.assertEqual(
            faces_cluster.rebuild_groups(self.conn)["merge_suggestions"], [])
        faces_cluster.rename_person(self.conn, first, "Аня")
        faces_cluster.rename_person(self.conn, second, "Аня-2")
        suggestions = faces_cluster.rebuild_groups(
            self.conn)["merge_suggestions"]
        self.assertEqual([(item["source"], item["target"])
                          for item in suggestions], [(second, first)])


# ---------------------------------------------------------------------- #
#  Ручные операции
# ---------------------------------------------------------------------- #

class TestMerge(_DbCase):
    """Слияние: лица переезжают, имя - только на безымянную цель."""

    def test_moves_faces_and_keeps_target_name(self):
        target = self.add_person(name="Цель")
        source = self.add_person(name="Источник")
        source_faces = [self.add_face([1.0, 0.0, 0.0, 0.0],
                                     person_id=source) for _ in range(2)]
        target_faces = [self.add_face([0.0, 1.0, 0.0, 0.0],
                                      person_id=target) for _ in range(2)]
        report = faces_cluster.merge_persons(self.conn, source, target)
        self.assertEqual(report["moved"], 2)
        self.assertFalse(report["name_transferred"])
        self.assertTrue(report["source_deleted"])
        self.assertIsNone(self.person(source))
        self.assertEqual(self.person(target)["name"], "Цель")
        self.assertEqual(set(self.person_face_ids(target)),
                         set(source_faces + target_faces))

    def test_name_transfers_to_unnamed_target(self):
        target = self.add_person()
        source = self.add_person(name="Аня")
        self.add_face([1.0, 0.0, 0.0, 0.0], person_id=source)
        report = faces_cluster.merge_persons(self.conn, source, target)
        self.assertTrue(report["name_transferred"])
        self.assertEqual(report["name"], "Аня")
        self.assertEqual(self.person(target)["name"], "Аня")

    def test_empty_source_is_deleted_and_self_rejected(self):
        target = self.add_person()
        source = self.add_person()
        report = faces_cluster.merge_persons(self.conn, source, target)
        self.assertEqual(report["moved"], 0)
        self.assertIsNone(self.person(source))
        with self.assertRaises(ValueError):
            faces_cluster.merge_persons(self.conn, target, target)

    def test_cover_becomes_best_of_merged(self):
        target = self.add_person()
        source = self.add_person()
        self.add_face([1.0, 0.0, 0.0, 0.0], person_id=target, score=0.1)
        best = self.add_face([0.0, 1.0, 0.0, 0.0], person_id=source,
                             score=0.9, crop="crop.jpg")
        faces_cluster.merge_persons(self.conn, source, target)
        self.assertEqual(self.person(target)["cover_face_id"], best)


class TestSplit(_DbCase):
    """Разделение: лица уходят в нового безымянного или существующего."""

    def test_into_new_unnamed_person(self):
        person = self.add_person(name="Аня")
        ids = [self.add_face([1.0, 0.0, 0.0, 0.0], person_id=person)
               for _ in range(4)]
        report = faces_cluster.split_person(self.conn, person, ids[:2])
        self.assertTrue(report["created"])
        target = report["target"]
        self.assertIsNone(self.person(target)["name"])
        self.assertEqual(self.person_face_ids(person), ids[2:])
        self.assertEqual(self.person_face_ids(target), ids[:2])

    def test_into_existing_person(self):
        source = self.add_person()
        target = self.add_person(name="Цель")
        ids = [self.add_face([1.0, 0.0, 0.0, 0.0], person_id=source)
               for _ in range(2)]
        report = faces_cluster.split_person(
            self.conn, source, ids, target_person_id=target)
        self.assertFalse(report["created"])
        self.assertEqual(self.person_face_ids(target), ids)
        self.assertEqual(self.person_face_ids(source), [])
        self.assertIsNone(self.person(source)["cover_face_id"])

    def test_rejects_foreign_empty_and_same_target(self):
        person = self.add_person()
        other = self.add_person()
        foreign = self.add_face([1.0, 0.0, 0.0, 0.0], person_id=other)
        with self.assertRaises(ValueError):
            faces_cluster.split_person(self.conn, person, [foreign])
        with self.assertRaises(ValueError):
            faces_cluster.split_person(self.conn, person, [])
        with self.assertRaises(ValueError):
            faces_cluster.split_person(self.conn, person, [foreign],
                                       target_person_id=person)


class TestRenameHide(_DbCase):
    """Имя и скрытие: меняются только поля человека, лица остаются."""

    def test_rename_trims_and_clears(self):
        person = self.add_person()
        self.assertEqual(
            faces_cluster.rename_person(self.conn, person, "  Аня  ")["name"],
            "Аня")
        self.assertEqual(self.person(person)["name"], "Аня")
        self.assertIsNone(
            faces_cluster.rename_person(self.conn, person, "   ")["name"])
        self.assertIsNone(self.person(person)["name"])

    def test_hide_keeps_faces(self):
        person = self.add_person()
        face_id = self.add_face([1.0, 0.0, 0.0, 0.0], person_id=person)
        faces_cluster.hide_person(self.conn, person)
        self.assertEqual(self.person(person)["hidden"], 1)
        self.assertEqual(self.person_face_ids(person), [face_id])
        faces_cluster.hide_person(self.conn, person, hidden=False)
        self.assertEqual(self.person(person)["hidden"], 0)


class TestFaceAssign(_DbCase):
    """Ручная привязка лица: assigned_by='human' и возврат в авто-пул."""

    def test_assign_and_unassign(self):
        person = self.add_person()
        face_id = self.add_face([1.0, 0.0, 0.0, 0.0])
        report = faces_cluster.face_assign(self.conn, face_id, person)
        self.assertTrue(report["moved"])
        row = self.face(face_id)
        self.assertEqual(row["person_id"], person)
        self.assertEqual(row["assigned_by"], "human")
        self.assertEqual(self.person(person)["cover_face_id"], face_id)

        faces_cluster.face_unassign(self.conn, face_id)
        row = self.face(face_id)
        self.assertIsNone(row["person_id"])
        self.assertEqual(row["assigned_by"], "cluster")
        self.assertIsNone(self.person(person)["cover_face_id"])

    def test_assign_moves_between_persons_and_refreshes_both_covers(self):
        first = self.add_person()
        second = self.add_person()
        face_id = self.add_face([1.0, 0.0, 0.0, 0.0], person_id=first)
        faces_cluster.refresh_cover(self.conn, first)
        report = faces_cluster.face_assign(self.conn, face_id, second)
        self.assertEqual(report["previous"], first)
        self.assertIsNone(self.person(first)["cover_face_id"])
        self.assertEqual(self.person(second)["cover_face_id"], face_id)

    def test_missing_ids_are_named(self):
        with self.assertRaises(ValueError):
            faces_cluster.face_assign(self.conn, 999, 999)
        with self.assertRaises(ValueError):
            faces_cluster.rename_person(self.conn, 999, "x")


class TestCover(_DbCase):
    """Обложка: лучший кроп, подчистка висячей ссылки, пустой человек."""

    def test_best_crop_wins_and_dangling_is_replaced(self):
        person = self.add_person(cover=999)
        plain = self.add_face([1.0, 0.0, 0.0, 0.0], person_id=person,
                              score=0.99)
        cropped = self.add_face([0.0, 1.0, 0.0, 0.0], person_id=person,
                                score=0.1, crop="crop.jpg")
        self.assertEqual(faces_cluster.refresh_cover(self.conn, person),
                         cropped)
        self.assertEqual(self.person(person)["cover_face_id"], cropped)
        self.assertNotEqual(cropped, plain, "кроп важнее более высокого score")

    def test_cover_follows_face_out(self):
        person = self.add_person()
        keep = self.add_face([1.0, 0.0, 0.0, 0.0], person_id=person,
                             score=0.1)
        best = self.add_face([0.0, 1.0, 0.0, 0.0], person_id=person,
                             score=0.9, crop="crop.jpg")
        faces_cluster.refresh_cover(self.conn, person)
        other = self.add_person()
        faces_cluster.face_assign(self.conn, best, other)
        self.assertEqual(self.person(person)["cover_face_id"], keep)
        self.assertEqual(self.person(other)["cover_face_id"], best)

    def test_no_faces_clears_cover(self):
        person = self.add_person(cover=123)
        self.assertIsNone(faces_cluster.refresh_cover(self.conn, person))
        self.assertIsNone(self.person(person)["cover_face_id"])


if __name__ == "__main__":
    unittest.main()
