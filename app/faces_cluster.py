"""Ф5: кластеризация лиц в людей (persons) и ручные операции над ними.

Модуль не знает ни про UI, ни про сеть: работает с соединением SQLite
(таблицы v17: persons/faces) и возвращает отчёты-словари. Математика
(DBSCAN, центроиды, косинус) не дублируется - она живёт в app/faces.py
и переиспользуется; здесь только выборка строк, группировка и запись
решений.

Автоматические операции двигают ТОЛЬКО непривязанные лица, и только те,
что отмечены assigned_by='cluster':
- ручная привязка ('human'; любое значение кроме 'cluster' считается
  ручной) автоматически не двигается;
- имена не присваиваются автоматически: новые люди безымянные;
- два ИМЕНОВАННЫХ человека никогда не сливаются автоматически - отчёт
  лишь предлагает слияние (merge_suggestions), решает человек.

Пороги - константы модуля и КАЛИБРУЮТСЯ на реальных фото и видео:
значения ниже - стартовая оценка, а не истина.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import TypeVar

from . import faces
from .util import now_iso

T = TypeVar("T")

# ---------------------------------------------------------------------- #
#  Пороги: КАЛИБРУЮТСЯ на реальных фото и видео
# ---------------------------------------------------------------------- #

# Соседство DBSCAN: косинусная дистанция 1 - cos (та же метрика, что у
# faces.dbscan). Своя константа, а не faces.EPS: группировка лиц в людей
# калибруется отдельно от общей дедупликации.
CLUSTER_EPS = 0.5
# Минимум лиц в eps-окрестности (включая само лицо), как в sklearn.
CLUSTER_MIN_SAMPLES = 3
# Косинус, с которого новое лицо привязывается к человеку (assign_face).
ATTACH_THRESHOLD = 0.5
# «Пересобрать группы»: от этого косинуса кластер прикрепляется к человеку.
REBUILD_ATTACH_THRESHOLD = 0.55
# Предложение слить двух ИМЕНОВАННЫХ людей: только отчёт, не действие.
MERGE_SUGGEST_THRESHOLD = 0.6

# assigned_by: авто-решение (двигается автоматикой) и ручное (закреплено).
ASSIGNED_CLUSTER = "cluster"
ASSIGNED_HUMAN = "human"


# ---------------------------------------------------------------------- #
#  Общие помощники: транзакция, выборки, обложка
# ---------------------------------------------------------------------- #

def _transaction(conn: sqlite3.Connection, work: Callable[[], T]) -> T:
    """Одна транзакция на операцию: падение откатывает всё.

    autocommit (isolation_level=None) пишет каждую строку сразу, поэтому
    без транзакции отказ на середине оставил бы людей «наполовину»
    пересобранными. Чужая уже открытая транзакция не закрывается: BEGIN и
    COMMIT делает только владелец.
    """
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        result = work()
    except BaseException:
        if owns:
            conn.execute("ROLLBACK")
        raise
    if owns:
        conn.execute("COMMIT")
    return result


def _require_person(conn: sqlite3.Connection, person_id: int) -> sqlite3.Row:
    """Строка человека или ValueError с id: молча «нет» не бывает."""
    row = conn.execute(
        "SELECT id, name, hidden, cover_face_id FROM persons WHERE id=?",
        (int(person_id),)).fetchone()
    if row is None:
        raise ValueError(f"человека {person_id} нет")
    return row


def _require_face(conn: sqlite3.Connection, face_id: int) -> sqlite3.Row:
    """Строка лица (id, person_id, assigned_by) или ValueError с id."""
    row = conn.execute(
        "SELECT id, person_id, assigned_by FROM faces WHERE id=?",
        (int(face_id),)).fetchone()
    if row is None:
        raise ValueError(f"лица {face_id} нет")
    return row


def _create_person(conn: sqlite3.Connection, name: str | None = None) -> int:
    """Новый человек; имя по умолчанию не задаётся (авто имён не даёт)."""
    stamp = now_iso()
    cursor = conn.execute(
        "INSERT INTO persons (name, hidden, cover_face_id, created_at, "
        "updated_at) VALUES (?, 0, NULL, ?, ?)",
        (name, stamp, stamp))
    return int(cursor.lastrowid)


def _move_faces(conn: sqlite3.Connection, face_ids: Iterable[int],
                person_id: int) -> int:
    """Перенести лица к человеку (assigned_by не меняется): сколько строк."""
    ids = [int(face_id) for face_id in face_ids]
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    cursor = conn.execute(
        f"UPDATE faces SET person_id=? WHERE id IN ({marks})",
        (int(person_id), *ids))
    return cursor.rowcount


def _face_rank(row: sqlite3.Row) -> tuple:
    """Лучший кроп: с файлом кропа, выше score, меньше id (детерминизм)."""
    return (1 if row["crop_path"] else 0,
            float(row["det_score"] or 0.0),
            -int(row["id"]))


def _best_face_id(conn: sqlite3.Connection, person_id: int) -> int | None:
    """Лучшее лицо человека для обложки; None - лиц нет."""
    rows = conn.execute(
        "SELECT id, crop_path, det_score FROM faces WHERE person_id=?",
        (int(person_id),)).fetchall()
    if not rows:
        return None
    return int(max(rows, key=_face_rank)["id"])


def refresh_cover(conn: sqlite3.Connection, person_id: int) -> int | None:
    """Обложка человека = лучший кроп его лиц; висячая ссылка подчищается.

    Лучший кроп - лицо с файлом кропа (его можно показать), затем выше
    det_score, затем меньший id. cover_face_id - не FK: после split или
    удаления лица ссылка может указывать в пустоту - здесь она
    заменяется. У человека без лиц обложка становится NULL.
    """
    person = _require_person(conn, person_id)
    best = _best_face_id(conn, person_id)
    if person["cover_face_id"] != best:
        conn.execute(
            "UPDATE persons SET cover_face_id=?, updated_at=? WHERE id=?",
            (best, now_iso(), int(person_id)))
    return best


# ---------------------------------------------------------------------- #
#  Выборки: кандидаты автоматики и центроиды людей
# ---------------------------------------------------------------------- #

def _dominant_model(rows: Sequence[sqlite3.Row]) -> str | None:
    """Самая частая модель эмбеддингов: сравнивать можно только внутри неё.

    Эмбеддинги разных моделей несравнимы даже при совпадающей
    размерности, поэтому операция берёт одну (доминирующую) модель. При
    равенстве голосов - лексикографически первая: выбор детерминирован.
    """
    counts: dict[str, int] = {}
    for row in rows:
        model = row["embedding_model"]
        counts[model] = counts.get(model, 0) + 1
    if not counts:
        return None
    return min(counts, key=lambda model: (-counts[model], model))


def _auto_faces(conn: sqlite3.Connection,
                model: str | None = None) -> tuple[list[dict], int, str | None]:
    """Непривязанные лица, которые автоматика вправе двигать.

    Возвращает (лица [{'id','embedding'}], пропущено, модель).
    Пропущены: ручные привязки (assigned_by != 'cluster'), лица другой
    модели эмбеддингов и битые/пустые BLOB - отчёт назовёт их числом,
    а не тихим молчанием.
    """
    rows = conn.execute(
        "SELECT id, embedding, embedding_model, assigned_by FROM faces "
        "WHERE person_id IS NULL ORDER BY id").fetchall()
    auto = [row for row in rows if row["assigned_by"] == ASSIGNED_CLUSTER]
    skipped = len(rows) - len(auto)
    chosen = model if model is not None else _dominant_model(auto)
    result: list[dict] = []
    for row in auto:
        if chosen is not None and row["embedding_model"] != chosen:
            skipped += 1
            continue
        try:
            vector = faces.unpack_embedding(row["embedding"])
        except ValueError:
            skipped += 1
            continue
        if not vector:
            skipped += 1
            continue
        result.append({"id": int(row["id"]), "embedding": vector})
    return result, skipped, chosen


def _person_centroids(conn: sqlite3.Connection,
                      model: str | None = None) -> list[dict]:
    """Центроиды людей: [{'id','name','hidden','cover_face_id','centroid'}].

    Порядок - по id человека (детерминирован). Считаются только лица
    одной модели эмбеддингов (model; None - доминирующая среди всех):
    среднее по разным моделям смысла не имеет. Люди без пригодных лиц в
    список не попадают - сравнивать не с чем.
    """
    rows = conn.execute(
        "SELECT person_id, embedding, embedding_model FROM faces "
        "WHERE person_id IS NOT NULL ORDER BY person_id, id").fetchall()
    chosen = model if model is not None else _dominant_model(rows)
    grouped: dict[int, list[list[float]]] = {}
    for row in rows:
        if chosen is not None and row["embedding_model"] != chosen:
            continue
        try:
            vector = faces.unpack_embedding(row["embedding"])
        except ValueError:
            continue
        if not vector:
            continue
        grouped.setdefault(int(row["person_id"]), []).append(vector)
    meta = {int(row["id"]): row for row in conn.execute(
        "SELECT id, name, hidden, cover_face_id FROM persons").fetchall()}
    result: list[dict] = []
    for person_id in sorted(grouped):
        center = faces.centroid(grouped[person_id])
        if not center:
            continue
        person = meta.get(person_id)
        result.append({
            "id": person_id,
            "name": person["name"] if person is not None else None,
            "hidden": bool(person["hidden"]) if person is not None else False,
            "cover_face_id": (person["cover_face_id"]
                              if person is not None else None),
            "centroid": center,
        })
    return result


def _centroid_of(conn: sqlite3.Connection, person_id: int,
                 model: str | None) -> list[float]:
    """Центроид одного человека заново из БД (после переноса лиц)."""
    if model is None:
        rows = conn.execute(
            "SELECT embedding FROM faces WHERE person_id=? ORDER BY id",
            (int(person_id),)).fetchall()
    else:
        rows = conn.execute(
            "SELECT embedding FROM faces WHERE person_id=? "
            "AND embedding_model=? ORDER BY id",
            (int(person_id), model)).fetchall()
    vectors: list[list[float]] = []
    for row in rows:
        try:
            vector = faces.unpack_embedding(row["embedding"])
        except ValueError:
            continue
        if vector:
            vectors.append(vector)
    return faces.centroid(vectors)


def _merge_suggestions(conn: sqlite3.Connection,
                       model: str | None = None) -> list[dict]:
    """Пары ИМЕНОВАННЫХ людей, похожих на слияние: только отчёт, не действие.

    Инвариант: автоматически именованных людей не сливаем никогда -
    решение принимает человек. source - человек с большим id (его
    предложено слить в target), чтобы пара сразу ложилась в merge_persons.
    """
    named = [person for person in _person_centroids(conn, model)
             if _clean_name(person["name"])]
    suggestions: list[dict] = []
    for left in range(len(named)):
        for right in range(left + 1, len(named)):
            similarity = faces.cosine_similarity(named[left]["centroid"],
                                                named[right]["centroid"])
            if similarity >= MERGE_SUGGEST_THRESHOLD:
                suggestions.append({
                    "source": named[right]["id"],
                    "target": named[left]["id"],
                    "source_name": named[right]["name"],
                    "target_name": named[left]["name"],
                    "similarity": round(similarity, 6),
                })
    return suggestions


# ---------------------------------------------------------------------- #
#  Автоматические операции: кластеризация, привязка, пересборка
# ---------------------------------------------------------------------- #

def _new_report(faces_count: int, skipped: int) -> dict:
    """Пустой отчёт авто-операции: счётчики и предложения слияний."""
    return {
        "faces": faces_count,      # непривязанных лиц рассмотрено
        "skipped": skipped,        # не двигались: ручные, другая модель, битые
        "clusters": 0,             # кластеров DBSCAN найдено
        "persons_created": 0,      # людей создано
        "faces_grouped": 0,        # лиц ушло в новых людей
        "faces_attached": 0,       # лиц привязано к существующим людям
        "noise": 0,                # лиц осталось непривязанными (шум)
        "merge_suggestions": [],   # пары именованных людей - только отчёт
    }


def _clusters(labels: Sequence[int], items: Sequence[dict]) -> list[list[int]]:
    """Метки DBSCAN -> списки id лиц по кластерам (шум отброшен).

    Порядок кластеров - по номеру метки (он детерминирован порядком
    входа), внутри - порядок items. Поэтому запись в БД повторяема.
    """
    groups: dict[int, list[int]] = {}
    for item, label in zip(items, labels):
        if label == faces.NOISE:
            continue
        groups.setdefault(label, []).append(int(item["id"]))
    return [groups[label] for label in sorted(groups)]


def cluster_unassigned(conn: sqlite3.Connection, *,
                       eps: float = CLUSTER_EPS,
                       min_samples: int = CLUSTER_MIN_SAMPLES) -> dict:
    """Сгруппировать непривязанные лица в новых безымянных людей.

    DBSCAN по косинусной дистанции (eps, min_samples): каждый кластер
    становится человеком (name NULL) с центроидом из его эмбеддингов.
    Шум остаётся непривязанным - это «Неразобранные лица». Ручные
    привязки не двигаются. Отчёт - см. _new_report; повторный прогон
    идемпотентен (новых кандидатов, кроме шума, не появляется).
    """
    candidates, skipped, model = _auto_faces(conn)
    report = _new_report(len(candidates), skipped)
    if candidates:
        labels = faces.dbscan([item["embedding"] for item in candidates],
                              eps=eps, min_samples=min_samples)
        groups = _clusters(labels, candidates)
        report["clusters"] = len(groups)
        report["noise"] = labels.count(faces.NOISE)

        def work() -> None:
            for face_ids in groups:
                person_id = _create_person(conn)
                _move_faces(conn, face_ids, person_id)
                refresh_cover(conn, person_id)
                report["persons_created"] += 1
                report["faces_grouped"] += len(face_ids)

        _transaction(conn, work)
    report["merge_suggestions"] = _merge_suggestions(conn, model)
    return report


def assign_face(conn: sqlite3.Connection, face_id: int, *,
                threshold: float = ATTACH_THRESHOLD) -> dict:
    """Привязать одно непривязанное лицо: к похожему человеку или новому.

    Лицо сравнивается с центроидами людей (assign_embedding): лучший
    косинус >= threshold - уходит этому человеку, иначе создаётся новый
    безымянный человек. Ручные привязки и уже привязанные лица не
    трогаются (status 'skipped', reason называет почему). Отчёт:
    {'face','status': 'attached'|'created'|'skipped','reason','person',
    'similarity'}.
    """
    key = int(face_id)
    face = conn.execute(
        "SELECT id, person_id, assigned_by, embedding, embedding_model "
        "FROM faces WHERE id=?", (key,)).fetchone()
    if face is None:
        raise ValueError(f"лица {face_id} нет")
    report = {"face": key, "status": "skipped", "reason": None,
              "person": face["person_id"], "similarity": None}
    if face["person_id"] is not None:
        report["reason"] = "assigned"
        return report
    if face["assigned_by"] != ASSIGNED_CLUSTER:
        report["reason"] = "pinned"
        return report
    vector = faces.unpack_embedding(face["embedding"])
    if not vector:
        report["reason"] = "empty"
        return report
    people = _person_centroids(conn, face["embedding_model"])
    index, similarity = faces.assign_embedding(
        vector, [person["centroid"] for person in people],
        threshold=threshold)
    report["similarity"] = round(similarity, 6)

    def work() -> None:
        if index >= 0:
            person_id = people[index]["id"]
            report["status"] = "attached"
        else:
            person_id = _create_person(conn)
            report["status"] = "created"
        conn.execute("UPDATE faces SET person_id=? WHERE id=?",
                     (person_id, key))
        refresh_cover(conn, person_id)
        report["person"] = person_id

    _transaction(conn, work)
    return report


def rebuild_groups(conn: sqlite3.Connection, *,
                   eps: float = CLUSTER_EPS,
                   min_samples: int = CLUSTER_MIN_SAMPLES,
                   attach_threshold: float = REBUILD_ATTACH_THRESHOLD) -> dict:
    """«Пересобрать группы»: dbscan по непривязанным и привязка к людям.

    Кластер с центроидом >= attach_threshold к центроиду существующего
    человека прикрепляется к нему, иначе становится новым безымянным
    человеком. Именованные люди не сливаются между собой - отчёт только
    предлагает пары (merge_suggestions). Ручные привязки не двигаются.
    Повторный прогон идемпотентен.
    """
    candidates, skipped, model = _auto_faces(conn)
    report = _new_report(len(candidates), skipped)
    people = _person_centroids(conn, model)
    if candidates:
        labels = faces.dbscan([item["embedding"] for item in candidates],
                              eps=eps, min_samples=min_samples)
        groups = _clusters(labels, candidates)
        report["clusters"] = len(groups)
        report["noise"] = labels.count(faces.NOISE)
        vectors = {item["id"]: item["embedding"] for item in candidates}

        def work() -> None:
            for face_ids in groups:
                center = faces.centroid(
                    [vectors[face_id] for face_id in face_ids])
                index, _similarity = faces.assign_embedding(
                    center, [person["centroid"] for person in people],
                    threshold=attach_threshold)
                if index >= 0:
                    person_id = people[index]["id"]
                    _move_faces(conn, face_ids, person_id)
                    # Центроид изменился: следующие кластеры должны
                    # сравниваться с уже пополненным человеком.
                    people[index]["centroid"] = _centroid_of(
                        conn, person_id, model)
                    report["faces_attached"] += len(face_ids)
                else:
                    person_id = _create_person(conn)
                    _move_faces(conn, face_ids, person_id)
                    people.append({"id": person_id, "name": None,
                                   "hidden": False, "cover_face_id": None,
                                   "centroid": center})
                    report["persons_created"] += 1
                    report["faces_grouped"] += len(face_ids)
                refresh_cover(conn, person_id)

        _transaction(conn, work)
    report["merge_suggestions"] = _merge_suggestions(conn, model)
    return report


# ---------------------------------------------------------------------- #
#  Ручные операции: слияние, разделение, имя, скрытие, привязка лица
# ---------------------------------------------------------------------- #

def _clean_name(name) -> str | None:
    """Имя человека: обрезанные пробелы; пусто - «имени нет» (None)."""
    if name is None:
        return None
    text = str(name).strip()
    return text or None


def merge_persons(conn: sqlite3.Connection, source_id: int,
                  target_id: int) -> dict:
    """Слить source в target: лица переезжают, имя - если цель безымянна.

    Ручная операция: именованных тоже можно (решает человек), но
    авто-путь этого не делает. Пустой source после переезда удаляется;
    обложка цели пересчитывается по её (уже общим) лицам. assigned_by
    лиц сохраняется: привязка остаётся такой, какой была сделана.
    Отчёт: {'source','target','moved','name','name_transferred',
    'source_deleted'}.
    """
    source_key, target_key = int(source_id), int(target_id)
    if source_key == target_key:
        raise ValueError("нельзя слить человека с самим собой")
    source = _require_person(conn, source_key)
    target = _require_person(conn, target_key)

    def work() -> dict:
        moved = conn.execute(
            "UPDATE faces SET person_id=? WHERE person_id=?",
            (target_key, source_key)).rowcount
        source_name = _clean_name(source["name"])
        target_name = _clean_name(target["name"])
        name = target_name or source_name
        conn.execute("DELETE FROM persons WHERE id=?", (source_key,))
        conn.execute(
            "UPDATE persons SET name=?, updated_at=? WHERE id=?",
            (name, now_iso(), target_key))
        refresh_cover(conn, target_key)
        return {"source": source_key, "target": target_key, "moved": moved,
                "name": name,
                "name_transferred": bool(source_name and not target_name),
                "source_deleted": True}

    return _transaction(conn, work)


def split_person(conn: sqlite3.Connection, person_id: int,
                 face_ids: Iterable[int], *,
                 target_person_id: int | None = None) -> dict:
    """Отделить лица от человека: в нового безымянного или существующего.

    Все face_ids обязаны принадлежать person_id - частичный перенос по
    опечатке хуже, чем названный отказ. target_person_id None - новый
    безымянный человек. assigned_by лиц не меняется, обложки обоих людей
    пересчитываются. Если у источника не осталось лиц, он остаётся
    (пустой человек с именем удаляется только явным решением человека).
    Отчёт: {'source','target','created','moved'}.
    """
    source_key = int(person_id)
    _require_person(conn, source_key)
    ids = sorted({int(face_id) for face_id in face_ids})
    if not ids:
        raise ValueError("split без лиц: нечего отделять")
    target_key: int | None = None
    if target_person_id is not None:
        target_key = int(target_person_id)
        if target_key == source_key:
            raise ValueError("split в того же человека: нечего менять")
        _require_person(conn, target_key)
    marks = ",".join("?" * len(ids))
    owned = {int(row["id"]) for row in conn.execute(
        f"SELECT id FROM faces WHERE id IN ({marks}) AND person_id=?",
        (*ids, source_key))}
    if owned != set(ids):
        raise ValueError(
            f"лица не принадлежат человеку {source_key}: "
            f"{sorted(set(ids) - owned)}")

    def work() -> dict:
        created = target_key is None
        target = _create_person(conn) if created else target_key
        conn.execute(f"UPDATE faces SET person_id=? WHERE id IN ({marks})",
                     (target, *ids))
        refresh_cover(conn, source_key)
        refresh_cover(conn, target)
        return {"source": source_key, "target": target,
                "created": created, "moved": len(ids)}

    return _transaction(conn, work)


def rename_person(conn: sqlite3.Connection, person_id: int, name) -> dict:
    """Назвать человека: имя живёт на персоне, лица его не копируют.

    Пробелы обрезаются, пустое имя - снова безымянный (None).
    Отчёт: {'person','name'}.
    """
    key = int(person_id)
    _require_person(conn, key)
    clean = _clean_name(name)
    conn.execute(
        "UPDATE persons SET name=?, updated_at=? WHERE id=?",
        (clean, now_iso(), key))
    return {"person": key, "name": clean}


def hide_person(conn: sqlite3.Connection, person_id: int,
                hidden: bool = True) -> dict:
    """Скрыть/показать человека в сетке и подсказках: лица остаются.

    hidden - только вид списков; faces, эмбеддинги и обложка не
    трогаются, и кластеризация скрытого человека по-прежнему видит.
    Отчёт: {'person','hidden'}.
    """
    key = int(person_id)
    _require_person(conn, key)
    value = 1 if hidden else 0
    conn.execute(
        "UPDATE persons SET hidden=?, updated_at=? WHERE id=?",
        (value, now_iso(), key))
    return {"person": key, "hidden": bool(value)}


def face_assign(conn: sqlite3.Connection, face_id: int,
                person_id: int) -> dict:
    """Привязать лицо к человеку вручную: assigned_by='human'.

    Ручная привязка закрепляет лицо: автоматические операции его больше
    не двигают. Обложки прежнего и нового человека пересчитываются.
    Отчёт: {'face','person','previous','moved'}.
    """
    face = _require_face(conn, face_id)
    person_key = int(person_id)
    _require_person(conn, person_key)
    face_key = int(face_id)
    previous = face["person_id"]

    def work() -> None:
        conn.execute(
            "UPDATE faces SET person_id=?, assigned_by=? WHERE id=?",
            (person_key, ASSIGNED_HUMAN, face_key))
        if previous is not None and int(previous) != person_key:
            refresh_cover(conn, int(previous))
        refresh_cover(conn, person_key)

    _transaction(conn, work)
    return {"face": face_key, "person": person_key, "previous": previous,
            "moved": previous != person_key}


def face_unassign(conn: sqlite3.Connection, face_id: int) -> dict:
    """Отвязать лицо: person_id NULL, assigned_by снова 'cluster'.

    Лицо возвращается в авто-пул («Неразобранные лица»): следующая
    кластеризация вправе его снова сгруппировать. Обложка прежнего
    человека пересчитывается. Отчёт: {'face','previous'}.
    """
    face = _require_face(conn, face_id)
    face_key = int(face_id)
    previous = face["person_id"]

    def work() -> None:
        conn.execute(
            "UPDATE faces SET person_id=NULL, assigned_by=? WHERE id=?",
            (ASSIGNED_CLUSTER, face_key))
        if previous is not None:
            refresh_cover(conn, int(previous))

    _transaction(conn, work)
    return {"face": face_key, "previous": previous}


def delete_person(conn: sqlite3.Connection, person_id: int) -> dict:
    """Удалить человека: его лица остаются, но снова в авто-пуле.

    person_id лиц становится NULL, а assigned_by - 'cluster': ручная
    привязка закрепляла лицо за человеком, и после его удаления адресата
    закрепления нет - иначе лицо навсегда выпало бы из автоматики.
    Отчёт: {'person','faces','deleted'}.
    """
    key = int(person_id)
    _require_person(conn, key)

    def work() -> dict:
        moved = conn.execute(
            "UPDATE faces SET person_id=NULL, assigned_by=? WHERE person_id=?",
            (ASSIGNED_CLUSTER, key)).rowcount
        conn.execute("DELETE FROM persons WHERE id=?", (key,))
        return {"person": key, "faces": moved, "deleted": True}

    return _transaction(conn, work)


def wipe_all(conn: sqlite3.Connection, *,
             crops_dir: str | Path | None = None) -> dict:
    """Стереть все лица, людей, кэш скана и (если папка дана) кропы на диске.

    face_files чистится вместе с ними: иначе повторный скан считал бы
    файлы уже просканированными, а лиц в базе нет. Пути кропов собираются
    ДО удаления строк, а файлы удаляются уже после успешной транзакции и
    только внутри crops_dir - путь из базы не даёт права удалить что-то
    ещё. Ошибка удаления отдельного файла не отменяет остальные.
    Отчёт: {'persons','faces','files'} - сколько строк удалено; 'crops' -
    сколько файлов удалено, только если crops_dir передан.
    """
    crop_paths: list[str] = []

    def work() -> dict:
        crop_paths[:] = [str(row[0]) for row in conn.execute(
            "SELECT crop_path FROM faces "
            "WHERE crop_path IS NOT NULL AND crop_path <> ''")]
        counts = conn.execute(
            "SELECT (SELECT COUNT(*) FROM faces) AS faces, "
            "(SELECT COUNT(*) FROM persons) AS persons, "
            "(SELECT COUNT(*) FROM face_files) AS files").fetchone()
        conn.execute("DELETE FROM faces")
        conn.execute("DELETE FROM persons")
        conn.execute("DELETE FROM face_files")
        return {"persons": int(counts["persons"]),
                "faces": int(counts["faces"]),
                "files": int(counts["files"])}

    report = _transaction(conn, work)
    if crops_dir is not None:
        report["crops"] = faces.remove_cached_crops(crop_paths, crops_dir)
    return report
