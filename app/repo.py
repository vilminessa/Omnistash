"""Репозиторий: запросы и записи в индекс библиотеки.

Всё, что трогает БД, живёт здесь - остальной код работает с нормальными
словарями и не знает SQL. Два принципа, которые держит модуль:

  * `plan_diff` - только чтение: диалог подтверждения обязан показывать
    честные счётчики, а отмена пользователя не должна оставить следов;
  * `commit_plan` - одна транзакция на все стадии: UI отдаёт прогресс
    по ходу, но падение на любой стадии откатывает всё, и «Повторить»
    начинает с чистого состояния.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from collections import OrderedDict
from pathlib import Path

from . import avatars
from . import platforms as platforms_mod
from . import storages as storages_mod
from .db import (JOB_KINDS, JOB_STATUSES, MEDIA_KINDS, STATUSES,
                 SYNC_MODES)
from .metadata import PLATFORM, local_key, video_key
from .util import SIDECAR_SUFFIX, chunked, now_iso

# Подписи статусов для таблицы и карточки.
STATUS_LABELS = {
    "known": "в индексе",
    "queued": "в очереди",
    "downloading": "качается",
    "downloaded": "скачано",
    "failed": "ошибка",
    "missing": "файл пропал",
    "unavailable": "удалено на площадке",
}

KIND_LABELS = {"uploads": "загрузки канала", "remote": "плейлист",
               "local": "подборка", "mix": "микс", "tag": "тег"}

# Подпись типа дорожки для колонки «Тип»: картинка - не видео.
MEDIA_LABELS = {"video": "видео", "audio": "аудио", "image": "изображение"}

# Виды субъектов истории аватарок (avatar_history.subject_kind).
AVATAR_KINDS = ("video", "channel")


def media_label(media_kind: str | None) -> str:
    """Подпись типа дорожки (audio/video/image); неизвестный тип - видео."""
    return MEDIA_LABELS.get(str(media_kind or ""), "видео")


def _media_kind_value(data: dict) -> str | None:
    """Тип строки для записи из площадки: 'audio' или None.

    None означает «не известно» и не превращает аудио-строку в видео при
    быстром синке без vcodec: SQL coalesce оставляет прежнее значение.
    'video' сюда не проходит: тип строки решают скан и человек, а площадка
    про «видео» ничего не говорит - признаём только явное 'audio'.
    """
    value = str(data.get("media_kind") or "").strip().lower()
    return value if value == "audio" else None


# --------------------------------------------------------------------------- #
#  Запись
# --------------------------------------------------------------------------- #

def upsert_channel(conn: sqlite3.Connection, ref: dict | None) -> int | None:
    """Канал по (platform, remote_id): создать или освежить название.

    ref с fallback-ключом «title:...» - заголовок вместо UC-id: такая
    строка помечена в metadata.channel_ref и позже может быть заменена
    настоящим каналом, когда площадка его наконец отдаст.
    """
    if not isinstance(ref, dict):
        return None
    platform = ref.get("platform") or PLATFORM
    remote_id = ref.get("remote_id")
    if not remote_id:
        return None
    now = now_iso()
    row = conn.execute(
        "SELECT id, title, avatar_path FROM channels WHERE platform=? AND remote_id=?",
        (platform, remote_id),
    ).fetchone()
    avatar = ref.get("avatar_url")
    if row:
        # Название площадка может сменить (ребрендинг канала) - обновляем,
        # но не затираем существующее пустым.
        title = ref.get("title")
        if title and title != row["title"]:
            conn.execute("UPDATE channels SET title=?, updated_at=? WHERE id=?",
                         (title, now, row["id"]))
        # URL аватара - в raw_json: файл скачает только запрос окна
        # (avatars.fetch), не этот цикл по строкам индекса. URL обновляем
        # и когда файл уже есть: иначе смену аватара на площадке не увидит
        # get_channel_avatar (он сравнивает URL с source_url истории).
        if avatar:
            conn.execute("UPDATE channels SET raw_json=? WHERE id=?",
                         (avatars.raw_with_avatar(avatar), row["id"]))
        return row["id"]
    cur = conn.execute(
        """INSERT INTO channels (platform, remote_id, title, handle, url,
                                 raw_json, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (platform, remote_id, ref.get("title") or "", ref.get("handle"),
         ref.get("url"), ref.get("raw_json") or avatars.raw_with_avatar(avatar),
         now, now),
    )
    return int(cur.lastrowid)


def upsert_video(conn: sqlite3.Connection, data: dict, *,
                 full: bool = False) -> tuple[int | None, bool]:
    """Видео по key: (id, создана ли строка).

    Существующая запись обновляется только сетевыми полями: title, дата,
    счётчики, raw_json. `status` и `user_*` - не трогаются никогда, это
    локальное состояние и оценка пользователя (см. db.py).

    full=False означает «данные из плоской записи плейлиста»: raw_json там
    тощий, затирая им богатую карточку, мы бы теряли метаданные при каждом
    синке - поэтому он обновляется только при full=True или если пуст.
    """
    remote_id = (data.get("remote_id") or "").strip()
    platform = data.get("platform") or PLATFORM
    if not remote_id:
        return None, False
    key = data.get("key") or video_key(platform, remote_id)
    now = now_iso()
    channel_id = upsert_channel(conn, data.get("channel"))

    row = conn.execute("SELECT id, raw_json FROM videos WHERE key=?", (key,)).fetchone()
    if row:
        vid = int(row["id"])
        new_raw = data.get("raw_json") or None
        old_raw = row["raw_json"] or None
        # Богатый карточку (full) можно перезаписать, но пустым не затирать;
        # тонкий набор из плоской записи плейлиста богатую не трогает,
        # зато заполняет пустую - иначе каждый синк терял бы метаданные.
        raw = (new_raw or old_raw) if full else (old_raw or new_raw)
        conn.execute(
            """UPDATE videos SET
                 title=coalesce(?, title),
                 description=coalesce(?, description),
                 uploaded_at=coalesce(?, uploaded_at),
                 duration_s=coalesce(?, duration_s),
                 view_count=coalesce(?, view_count),
                 like_count=coalesce(?, like_count),
                 comment_count=coalesce(?, comment_count),
                 category=coalesce(?, category),
                 webpage_url=coalesce(?, webpage_url),
                 thumb_url=coalesce(?, thumb_url),
                 raw_json=coalesce(?, raw_json),
                 channel_id=coalesce(?, channel_id),
                 -- тип строки правим ТОЛЬКО когда площадка сама сказала
                 -- 'audio' (music/soundcloud, audio-only поток): None
                 -- означает «не известно» и не должен превращать аудио
                 -- строку в видео при быстром синке без vcodec.
                 media_kind=coalesce(?, media_kind),
                 updated_at=?
               WHERE id=?""",
            (data.get("title"), data.get("description"), data.get("uploaded_at"),
             data.get("duration_s"), data.get("view_count"),
             data.get("like_count"), data.get("comment_count"),
             data.get("category"), data.get("webpage_url"),
             data.get("thumb_url"), raw,
             channel_id, _media_kind_value(data), now, vid),
        )
        if data.get("platform_tags") is not None:
            set_platform_tags(conn, vid, platform,
                              data.get("platform_tags"))
        return vid, False

    cur = conn.execute(
        """INSERT INTO videos (key, platform, remote_id, channel_id, title,
                               description, uploaded_at, duration_s, view_count,
                               like_count, comment_count, category, webpage_url,
                               thumb_url, raw_json, origin, status,
                               first_seen_at, updated_at, media_kind)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (key, platform, remote_id, channel_id, data.get("title"),
         data.get("description"), data.get("uploaded_at"), data.get("duration_s"),
         data.get("view_count"), data.get("like_count"),
         data.get("comment_count"), data.get("category"),
         data.get("webpage_url"), data.get("thumb_url"), data.get("raw_json"),
         data.get("origin") or "yt-dlp", "known", now, now,
         # INSERT не принимает None (колонка NOT NULL): новой строке,
         # о которой площадка ничего не сказала, - 'video'.
         _media_kind_value(data) or "video"),
    )
    vid = int(cur.lastrowid)
    if data.get("platform_tags") is not None:
        set_platform_tags(conn, vid, platform, data.get("platform_tags"))
    return vid, True


def set_platform_tags(conn: sqlite3.Connection, video_id: int,
                      platform: str, tags) -> None:
    """Связать видео с тегами ПЛОЩАДКИ (полная замена набора).

    Справочник tags пополняется при необходимости (platform+slug
    уникальны); slug = строчная нормализация (для юникода сохраняем
    буквы, прочее - в дефис) - он же ключ фильтра. Связи заменяются
    целиком: синк площадки - авторитетное состояние тегов строки.
    """
    cleaned: list[tuple[str, str]] = []
    for raw in (tags or [])[:50]:
        name = str(raw or "").strip()[:80]
        if not name:
            continue
        slug = tag_slug(name)
        if slug and (slug, name) not in cleaned:
            cleaned.append((slug, name))
    conn.execute("DELETE FROM video_tags WHERE video_id=?", (int(video_id),))
    for slug, name in cleaned:
        row = conn.execute(
            "SELECT id FROM tags WHERE platform=? AND slug=?",
            (platform, slug)).fetchone()
        if row:
            tag_id = int(row["id"])
        else:
            tag_id = int(conn.execute(
                "INSERT INTO tags (platform, slug, name) VALUES (?,?,?)",
                (platform, slug, name)).lastrowid)
        conn.execute(
            "INSERT OR IGNORE INTO video_tags (video_id, tag_id) VALUES (?,?)",
            (int(video_id), tag_id))


def tag_slug(name) -> str:
    """Ключ тега: строчная нормализация (буквы/цифры, прочее - дефис).
    Кириллический диапазон письмен escape'ами (а-я = \u0430-\u044f, ё = \u0451) -
    так склейки латиницы с кириллицей нет в исходнике, семантика та же."""
    return re.sub(r"[^0-9a-z\u0430-\u044f\u0451]+", "-", str(name or "").lower()).strip("-")


# ---------------------------------------------------------------- #
#  Коллекции-папки (P4/M17): свои группы из видео разных площадок.
# ---------------------------------------------------------------- #

def collection_list(conn: sqlite3.Connection) -> list[dict]:
    """Коллекции со счётчиками (для дерева и диалогов)."""
    return [dict(row) for row in conn.execute(
        """SELECT c.id, c.name, c.created_at,
                  COUNT(ci.video_id) AS total
             FROM collections c
             LEFT JOIN collection_items ci ON ci.collection_id = c.id
         GROUP BY c.id
         ORDER BY c.name COLLATE NOCASE""")]


def collection_create(conn: sqlite3.Connection, name: str) -> int:
    """Создать коллекцию; пустое/дубль - ValueError."""
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError("коллекции нужно имя")
    try:
        return int(conn.execute(
            "INSERT INTO collections (name, created_at) VALUES (?,?)",
            (name, now_iso())).lastrowid)
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"коллекция «{name}» уже есть") from exc


def collection_rename(conn: sqlite3.Connection, collection_id: int,
                      name: str) -> None:
    """Переименовать (уникальность имени проверяется)."""
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError("коллекции нужно имя")
    try:
        conn.execute("UPDATE collections SET name=? WHERE id=?",
                     (name, int(collection_id)))
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"коллекция «{name}» уже есть") from exc


def collection_delete(conn: sqlite3.Connection, collection_id: int) -> None:
    """Удалить папку (позиции уходят каскадом, строки видео нетронуты)."""
    conn.execute("DELETE FROM collections WHERE id=?", (int(collection_id),))


def collection_add(conn: sqlite3.Connection, collection_id: int,
                   video_ids) -> int:
    """Добавить строки (игнор дублей); возвращает число новых позиций.

    Позиция считается ОДНАЖДЕ до цикла: раньше на каждую строку шёл
    подзапрос MAX(position), который перебирал всю папку по строке
    (позиция не входит в индекс PRIMARY KEY). На группу из сотни строк
    это сотни обращений к индексу на потоке API - окно ждёт ответа и
    опрос в это время заблокирован. Дальше позиции идут списком от
    одного базового значения.
    """
    cid = int(collection_id)
    # Порядок входящий (не sorted): «добавить PH, потом YT» читается в папке
    # в том же порядке - position присваивается по порядку запроса.
    ids = _dedupe_ids(video_ids)
    if not ids:
        return 0
    base = int(conn.execute(
        "SELECT COALESCE(MAX(position), 0) + 1 FROM collection_items "
        "WHERE collection_id=?", (cid,)).fetchone()[0])
    stamp = now_iso()
    added = 0
    offset = 0
    for chunk in chunked(ids):
        cursor = conn.executemany(
            "INSERT OR IGNORE INTO collection_items "
            "(collection_id, video_id, position, added_at) "
            "VALUES (?,?,?,?)",
            [(cid, vid, base + offset + i, stamp)
             for i, vid in enumerate(chunk)])
        added += int(cursor.rowcount)
        offset += len(chunk)
    return added


def collection_remove(conn: sqlite3.Connection, collection_id: int,
                      video_ids) -> int:
    """Убрать строки из папки (сами строки не трогаем).

    Одним удалением на чанк, а не по строке: дубли схлопываются здесь,
    иначе «один id прислан три раза» считался бы тремя операциями.
    """
    cid = int(collection_id)
    ids = _dedupe_ids(video_ids)
    removed = 0
    for chunk in chunked(ids):
        marks = ",".join("?" * len(chunk))
        cursor = conn.execute(
            f"DELETE FROM collection_items WHERE collection_id=? "
            f"AND video_id IN ({marks})", [cid, *chunk])
        removed += int(cursor.rowcount)
    return removed


def collection_ids(conn: sqlite3.Connection, collection_id: int) -> list[int]:
    """Видео папки в порядке добавления.

    Нужно для массовых операций над коллекцией целиком (M17): те же
    эндпоинты, что для мультивыбора, но без выделения строк в окне.
    """
    return [int(row["video_id"]) for row in conn.execute(
        """SELECT ci.video_id FROM collection_items ci
            WHERE ci.collection_id=?
            ORDER BY ci.position, ci.added_at""", (int(collection_id),))]


# --------------------------------------------------------------------------- #
#  Медиатеки (Б3/Б6): сохранённые фильтры над videos (таблица libraries, v15).
# --------------------------------------------------------------------------- #

# Пресеты вида медиатеки: тот же набор, что CHECK таблицы (миграция v15).
LIBRARY_PRESETS = ("movies", "shows", "music", "photos", "mixed")

LIBRARY_SAMPLE_LIMIT = 20   # карточек в превью фильтра (сетка редактора)


def _library_id(value) -> int:
    """id медиатеки из запроса: целое число, иначе названный отказ."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("id медиатеки должен быть целым числом") from None


def _library_name(name) -> str:
    text = str(name or "").strip()[:80]
    if not text:
        raise ValueError("медиатеке нужно имя")
    return text


def _library_preset(preset) -> str:
    text = str(preset or "mixed").strip().lower()
    if text not in LIBRARY_PRESETS:
        raise ValueError(f"неизвестный пресет медиатеки {preset!r} "
                         f"(допустимы: {', '.join(LIBRARY_PRESETS)})")
    return text


def _library_filter_json(spec) -> str:
    """Фильтр медиатеки -> JSON для хранения; ошибка называет поле/оператор.

    None - пустой фильтр ({}), строка - готовый JSON (так лежит в базе),
    объект - спецификация из окна. Схему проверяет единственный
    компилятор app/library_filters.py - тот же, что исполняет фрагмент.
    """
    from . import library_filters      # локально: library_filters импортирует repo
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except json.JSONDecodeError:
            raise ValueError("фильтр медиатеки: не JSON") from None
    if spec is None:
        spec = {}
    library_filters.validate_filter(spec)
    return json.dumps(spec, ensure_ascii=False)


def _library_sort_json(sort) -> str | None:
    """Сортировка медиатеки -> JSON-строка (None - сортировки нет)."""
    if sort is None:
        return None
    if isinstance(sort, str):
        try:
            sort = json.loads(sort)
        except json.JSONDecodeError:
            raise ValueError("сортировка медиатеки: не JSON") from None
    try:
        return json.dumps(sort, ensure_ascii=False)
    except (TypeError, ValueError):
        raise ValueError("сортировка медиатеки не сериализуется в JSON") from None


def _library_where(conn, library_id) -> tuple[str, list]:
    """Сохранённый фильтр медиатеки -> (SQL для alias v, bind-параметры).

    Один и тот же фрагмент получают список (scope) и счётчик: параметры
    фильтра попадают в запрос ровно один раз и в одном порядке. Неизвестная
    медиатека и битый сохранённый фильтр - ValueError с именем.
    """
    from . import library_filters
    lid = _library_id(library_id)
    row = conn.execute("SELECT name, filter_json FROM libraries WHERE id=?",
                       (lid,)).fetchone()
    if row is None:
        raise ValueError(f"медиатека {lid} не найдена")
    try:
        spec = json.loads(row["filter_json"] or "{}")
    except json.JSONDecodeError:
        raise ValueError(f"медиатека «{row['name']}»: фильтр не JSON") from None
    return library_filters.compile_filter(spec)


# Кэш счётчиков медиатек: COUNT по фильтру - скан videos (для user_tag ещё и
# UDF nlow на каждую строку), а звать его может полоса чипсов после каждого
# изменения снимка. Ключ - само соединение: счётчик - свойство данных этого
# соединения, а sqlite3.Connection не поддерживает ни атрибуты, ни weakref,
# поэтому держим короткий FIFO ссылок (закрытое соединение занимает байты и
# ничего не держит на диске).
#
# Версия кэша - (data_version, total_changes): data_version меняется от
# коммитов ДРУГИХ соединений (скан, загрузчик, mesh), total_changes - от
# записей этого. Любая запись в любую таблицу сбрасывает кэш целиком, и это
# намеренно: фильтр медиатеки может зависеть от videos, files, video_tags,
# playlist_items, collection_items и channels. Консервативная инвалидация
# стоит одного COUNT после изменения, а не устаревшего счётчика в окне.
_COUNT_CACHE_LIMIT = 8
_count_cache: "OrderedDict[sqlite3.Connection, tuple[tuple[int, int], dict]]" = (
    OrderedDict())
_count_cache_lock = threading.Lock()


def _count_version(conn: sqlite3.Connection) -> tuple[int, int]:
    """Версия данных соединения: (data_version, total_changes)."""
    return (int(conn.execute("PRAGMA data_version").fetchone()[0]),
            int(conn.total_changes))


def _cached_count(conn: sqlite3.Connection, sql: str, args) -> int:
    """COUNT(*) по готовому фрагменту фильтра с кэшем на соединение."""
    key = (sql, tuple(args))
    version = _count_version(conn)
    with _count_cache_lock:
        entry = _count_cache.get(conn)
        if entry is None or entry[0] != version:
            entry = (version, {})
            _count_cache[conn] = entry
            while len(_count_cache) > _COUNT_CACHE_LIMIT:
                _count_cache.popitem(last=False)
        else:
            _count_cache.move_to_end(conn)
        counts = entry[1]
        cached = counts.get(key)
    if cached is not None:
        return cached
    n = int(conn.execute(
        f"SELECT COUNT(*) n FROM videos v WHERE {sql}", args).fetchone()["n"])
    with _count_cache_lock:
        entry = _count_cache.get(conn)
        if entry is not None and entry[0] == version:
            entry[1][key] = n
    return n


def library_count(conn: sqlite3.Connection, library_id) -> int:
    """Сколько строк подходит фильтру медиатеки (тот же фрагмент, что scope).

    Результат кэшируется до следующей записи в базу (см. _cached_count):
    счётчик - производная от данных, а не от времени, и повторный вызов
    на неизменной базе не должен снова сканировать videos.
    """
    sql, args = _library_where(conn, library_id)
    return _cached_count(conn, sql, args)


def _loads_json(text, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default


def _library_out(row) -> dict:
    """Строка libraries -> словарь окна: спецификации разобраны рядом с raw."""
    data = dict(row)
    data["filter"] = _loads_json(data.get("filter_json"), {})
    data["sort"] = _loads_json(data.get("sort_json"), None)
    return data


def libraries_list(conn: sqlite3.Connection) -> list[dict]:
    """Медиатеки по порядку вкладок, с числом подходящих строк.

    Единственный источник счётчиков медиатек: дерево (tree) отдаёт только
    узлы навигации, без COUNT на каждый poll. Счётчик - честный COUNT по
    фильтру каждой медиатеки (тем же фрагментом, что list_videos) через
    кэш library_count: медиатек у человека единицы, а не тысячи, а повторный
    снимок на неизменной базе не сканирует videos заново. Битый
    сохранённый фильтр не валит снимок окна: строка остаётся с total 0 и
    названной ошибкой.
    """
    out = []
    for row in conn.execute(
            "SELECT id, name, preset, filter_json, sort_json, position, "
            "created_at, updated_at FROM libraries "
            "ORDER BY position, name COLLATE NOCASE"):
        item = _library_out(row)
        try:
            item["total"] = library_count(conn, item["id"])
        except ValueError as exc:
            item["total"] = 0
            item["error"] = str(exc)
        out.append(item)
    return out


def library_get(conn: sqlite3.Connection, library_id) -> dict | None:
    """Медиатека по id (None - такой нет)."""
    row = conn.execute(
        "SELECT id, name, preset, filter_json, sort_json, position, "
        "created_at, updated_at FROM libraries WHERE id=?",
        (_library_id(library_id),)).fetchone()
    return _library_out(row) if row else None


def library_create(conn: sqlite3.Connection, name, preset="mixed",
                   filter=None) -> int:
    """Создать медиатеку; пустое имя, дубль, плохой пресет/фильтр - ValueError.

    Позиция - в конец списка вкладок (MAX+1), а не 0 у всех: иначе порядок
    новых медиатек решал бы план SQLite, а не человек.
    """
    clean_name = _library_name(name)
    clean_preset = _library_preset(preset)
    filter_json = _library_filter_json(filter)
    position = int(conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM libraries").fetchone()[0])
    now = now_iso()
    try:
        cur = conn.execute(
            """INSERT INTO libraries (name, preset, filter_json, position,
                                      created_at, updated_at)
               VALUES (?,?,?,?,?,?)""",
            (clean_name, clean_preset, filter_json, position, now, now))
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"медиатека «{clean_name}» уже есть") from exc
    return int(cur.lastrowid)


_UNSET = object()   # «аргумент не передан» для library_edit: None у sort - очистка


def library_edit(conn: sqlite3.Connection, library_id, *, name=None,
                 preset=None, filter=None, sort=_UNSET,
                 position=None) -> None:
    """Изменить медиатеку: только присланные поля.

    None у name/preset/filter значит «не менять» (очистить фильтр - это {},
    а не None); у sort отличие намеренное: явный None очищает сортировку,
    отсутствие аргумента - оставляет.
    """
    lid = _library_id(library_id)
    if not conn.execute("SELECT 1 FROM libraries WHERE id=?",
                        (lid,)).fetchone():
        raise ValueError(f"медиатека {lid} не найдена")
    sets, args = [], []
    chosen_name = None
    if name is not None:
        chosen_name = _library_name(name)
        sets.append("name=?")
        args.append(chosen_name)
    if preset is not None:
        sets.append("preset=?")
        args.append(_library_preset(preset))
    if filter is not None:
        sets.append("filter_json=?")
        args.append(_library_filter_json(filter))
    if sort is not _UNSET:
        sets.append("sort_json=?")
        args.append(_library_sort_json(sort))
    if position is not None:
        try:
            pos = int(position)
        except (TypeError, ValueError):
            raise ValueError("позиция медиатеки должна быть целым числом") from None
        sets.append("position=?")
        args.append(pos)
    if not sets:
        return
    sets.append("updated_at=?")
    args.append(now_iso())
    try:
        conn.execute(f"UPDATE libraries SET {', '.join(sets)} WHERE id=?",
                     [*args, lid])
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"медиатека «{chosen_name}» уже есть" if chosen_name
                         else "имя медиатеки уже занято") from exc


def library_delete(conn: sqlite3.Connection, library_id) -> bool:
    """Удалить медиатеку (это сохранённый фильтр - строки видео не трогаются).

    True - строка была и удалена; False - её уже нет (окно со старым снимком
    получает честное «не найдена», а не мнимый успех).
    """
    cursor = conn.execute("DELETE FROM libraries WHERE id=?",
                          (_library_id(library_id),))
    return bool(cursor.rowcount)


def library_preview(conn: sqlite3.Connection, spec=None) -> dict:
    """Сводка фильтра до сохранения: счётчики и первые карточки.

    Ничего не пишет: редактор медиатеки показывает «что попадёт» на каждое
    изменение. Спецификация проверяется тем же компилятором, что и при
    сохранении (ValueError называет поле/оператор). Образцы - самые свежие
    строки, как дефолтный порядок list_videos.
    """
    from . import library_filters
    sql, args = library_filters.compile_filter(spec)
    where = f"WHERE {sql}"

    def grouped(column: str) -> dict:
        return {row["k"]: row["n"] for row in conn.execute(
            f"SELECT {column} AS k, COUNT(*) AS n FROM videos v "
            f"{where} GROUP BY {column}", args)}

    samples = [dict(row) for row in conn.execute(
        f"""SELECT v.id, v.title, v.platform, v.status, v.media_kind,
                   v.duration_s, v.uploaded_at, v.user_rating, v.user_tags,
                   c.title AS channel
              FROM videos v
              LEFT JOIN channels c ON c.id = v.channel_id
              {where}
             ORDER BY v.uploaded_at DESC NULLS LAST, v.id DESC
             LIMIT ?""", [*args, LIBRARY_SAMPLE_LIMIT])]
    for row in samples:
        row["status_label"] = STATUS_LABELS.get(row["status"], row["status"])
        row["media_label"] = media_label(row.get("media_kind"))
    return {
        "total": int(conn.execute(
            f"SELECT COUNT(*) n FROM videos v {where}", args).fetchone()["n"]),
        "by_media_type": grouped("v.media_kind"),
        "by_platform": grouped("v.platform"),
        "by_status": grouped("v.status"),
        "samples": samples,
    }


def tags_popular(conn: sqlite3.Connection, platform: str | None = None,
                 limit: int = 40) -> list[dict]:
    """Теги счётчиками для чипсов фильтра: популярные первыми.

    Счёт - связанные строки: пустые теги (никто не носит) не показываем.
    """
    where = "WHERE t.platform=?" if platform else ""
    args = ([platform] if platform else []) + [int(limit)]
    return [dict(row) for row in conn.execute(
        f"""SELECT t.slug, t.name, t.platform,
                   COUNT(vt.video_id) AS n
              FROM tags t
              JOIN video_tags vt ON vt.tag_id = t.id
              {where}
             GROUP BY t.id
             HAVING n > 0
             ORDER BY n DESC, t.name COLLATE NOCASE
             LIMIT ?""", args)]


def channels_recent(conn: sqlite3.Connection, platform: str | None = None,
                    limit: int = 12) -> list[dict]:
    """Каналы, чьи видео сохранялись (или добавлены как источник-канал).

    Порядок - по последнему синку/скачиванию строки канала: «свежие
    загрузки» человека. Канал без строк и без источника-загрузок не
    участвует: каталог по нему показывать нечего.

    Тай-брейк c.remote_id: строки, сохранённые одной пачкой (upsert), дают
    одинаковую метку recent, и без третьего ключа ничью разрешает план
    SQLite - разные сборки (локальная и GitHub-раннер) показывают каналы в
    разном порядке.
    Это было измерено отказом CI run 42213175159 (test_site_catalog
    test_channels_partial_surfaces_in_status: на раннере первым встал
    канал с blocked-лентой, прогон упал до чтения второго канала, и список
    вышел пустым вместо «прочитанный канал остаётся»). Порядок обязан быть
    один на любой машине: тот, что задан стабильным ключом, а не планом.
    """
    where = "WHERE c.platform=?" if platform else ""
    args = [platform] if platform else []
    args.append(int(limit))
    return [dict(row) for row in conn.execute(
        f"""SELECT c.remote_id, c.title, c.url,
                   COUNT(v.id) AS n,
                   MAX(COALESCE(v.synced_at, v.downloaded_at, v.updated_at))
                       AS recent
              FROM channels c
              LEFT JOIN videos v ON v.channel_id = c.id
              LEFT JOIN playlists p ON p.channel_id = c.id AND p.kind = 'uploads'
              {where}
              GROUP BY c.id
              HAVING n > 0 OR p.id IS NOT NULL
              ORDER BY recent DESC, n DESC, c.remote_id ASC
              LIMIT ?""", args)]


def ensure_playlist(conn: sqlite3.Connection, data: dict) -> int:
    """Плейлист (источник) по (platform, remote_id): создать или освежить.

    sync_mode в снапшоте может отсутствовать (обычный ресинк не спрашивает
    про режим): тогда при создании берём дефолт, а у существующего плейлиста
    режим НЕ сбивается - его выбирает пользователь, а не площадка.
    """
    platform = data.get("platform") or PLATFORM
    remote_id = (data.get("remote_id") or "").strip()
    if not remote_id:
        raise ValueError("playlist: нет remote_id")
    sync_mode = data.get("sync_mode")
    if sync_mode is not None and sync_mode not in SYNC_MODES:
        raise ValueError(f"playlist: неизвестный режим {sync_mode!r}")
    now = now_iso()
    channel_id = upsert_channel(conn, data.get("channel"))
    row = conn.execute(
        "SELECT id FROM playlists WHERE platform=? AND remote_id=?",
        (platform, remote_id)).fetchone()
    if row:
        conn.execute(
            """UPDATE playlists SET title=coalesce(?, title),
                 description=coalesce(?, description),
                 kind=coalesce(?, kind), url=coalesce(?, url),
                 item_count=coalesce(?, item_count),
                 raw_json=coalesce(?, raw_json),
                 channel_id=coalesce(?, channel_id),
                 sync_mode=coalesce(?, sync_mode),
                 last_synced_at=?, updated_at=?
               WHERE id=?""",
            (data.get("title"), data.get("description"), data.get("kind"),
             data.get("url"), data.get("item_count"), data.get("raw_json"),
             channel_id, sync_mode, now, now, row["id"]))
        return int(row["id"])
    cur = conn.execute(
        """INSERT INTO playlists (platform, remote_id, title, description, kind,
                                  url, item_count, sync_mode, raw_json,
                                  channel_id, created_at, updated_at, last_synced_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (platform, remote_id, data.get("title"), data.get("description"),
         data.get("kind") or "remote", data.get("url"), data.get("item_count"),
         sync_mode or "partial", data.get("raw_json"), channel_id,
         now, now, now),
    )
    return int(cur.lastrowid)


def link_item(conn: sqlite3.Connection, playlist_id: int, video_id: int,
              position: int, title: str | None = None,
              removed_at: str | None = None) -> None:
    """Связь «видео в плейлисте»: позиция и флаг присутствия в снапшоте.

    ON CONFLICT нужен для идемпотентности: повторный синк и повторный
    запуск после сбоя не создают дублей связей.
    """
    conn.execute(
        """INSERT INTO playlist_items (playlist_id, video_id, position,
                                       added_at, removed_at, snapshot_title)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT (playlist_id, video_id) DO UPDATE SET
               position=excluded.position,
               removed_at=excluded.removed_at,
               snapshot_title=coalesce(excluded.snapshot_title, snapshot_title)""",
        (playlist_id, video_id, position, now_iso(), removed_at, title))


def record_file(conn: sqlite3.Connection, video_id: int, path: str, kind: str,
                size: int | None = None, mtime: float | None = None,
                digest: str | None = None, format_json: str | None = None,
                storages_list: list[dict] | None = None) -> None:
    """Файл на диске -> строка files (сразу с флагом «существует»).

    Здесь же проставляется каноническая привязка: storage_id + rel_path.
    Скан передаёт свой кэш хранилищ (storages_list), чтобы на десятках тысяч
    файлов не вычитывать таблицу заново; без кэша - один запрос на вызов.

    status='detached' в списке восстанавливаемых - не случайно: вернувшаяся
    из отвязанной папки копия снова делает видео «скачанным».
    """
    if storages_list is None:
        storages_list = storages_mod.all_storages(conn)
    storage, rel = storages_mod.split_path(storages_list, path)
    conn.execute(
        """INSERT INTO files (video_id, kind, path, size, hash, mtime, missing,
                              storage_id, rel_path, format_json)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT (path) DO UPDATE SET
               video_id=excluded.video_id, kind=excluded.kind,
               size=excluded.size, hash=coalesce(excluded.hash, files.hash),
               mtime=excluded.mtime, missing=0,
               storage_id=excluded.storage_id,
               rel_path=excluded.rel_path,
               format_json=coalesce(excluded.format_json, files.format_json)""",
        (video_id, kind, path, size, digest, mtime, 0,
         storage["id"] if storage else None, rel if storage else None,
         format_json))
    if kind == "thumbnail":
        # Обложка - версия картинки: копируем в профиль под именем с sha8
        # и пишем в историю. Так перезапись исходного пути (аудио-кэш
        # кладёт новую картинку поверх старой) не теряет прошлую версию.
        archived, sha = avatars.archive_version(path, f"video_{video_id}")
        row = conn.execute("SELECT thumb_url FROM videos WHERE id=?",
                           (video_id,)).fetchone()
        record_avatar(conn, "video", video_id, archived,
                      source_url=row["thumb_url"] if row else None,
                      sha256=sha or digest)
    if kind == "video":
        conn.execute(
            """UPDATE videos SET status='downloaded', downloaded_at=coalesce(downloaded_at, ?)
               WHERE id=? AND status IN ('known','queued','downloading',
                                         'failed','missing','detached')""",
            (now_iso(), video_id))


def record_avatar(conn: sqlite3.Connection, kind: str, subject_id: int,
                  path: str, source_url: str | None = None,
                  sha256: str | None = None) -> bool:
    """Версия картинки -> avatar_history; True - появилась новая строка.

    sha256 - уже посчитанный хеш (hex, с префиксом или без). Дубль по нему
    строку не добавляет: та же картинка с нового URL снова становится
    текущей, а source_url обновляется (иначе следующий запрос окна
    сравнивал бы URL со старым и качал бы заново каждый раз).
    """
    if kind not in AVATAR_KINDS:
        raise ValueError(f"неизвестный вид истории аватарок: {kind!r}")
    subject_id = int(subject_id)
    digest = avatars.normalize_sha256(sha256)
    if digest:
        row = conn.execute(
            """SELECT id FROM avatar_history
                WHERE subject_kind=? AND subject_id=? AND sha256=?""",
            (kind, subject_id, digest)).fetchone()
        if row:
            conn.execute(
                """UPDATE avatar_history SET is_current=0
                    WHERE subject_kind=? AND subject_id=? AND is_current=1""",
                (kind, subject_id))
            conn.execute(
                """UPDATE avatar_history
                      SET is_current=1, path=?,
                          source_url=coalesce(?, source_url)
                    WHERE id=?""", (path, source_url, row["id"]))
            return False
    conn.execute(
        """UPDATE avatar_history SET is_current=0
            WHERE subject_kind=? AND subject_id=? AND is_current=1""",
        (kind, subject_id))
    conn.execute(
        """INSERT INTO avatar_history
               (subject_kind, subject_id, path, source_url, sha256,
                captured_at, is_current)
           VALUES (?,?,?,?,?,?,1)""",
        (kind, subject_id, path, source_url, digest, now_iso()))
    return True


def avatar_history(conn: sqlite3.Connection, kind: str,
                   subject_id: int) -> list[dict]:
    """Версии картинки субъекта от новых к старым.

    Порядок - captured_at DESC, id DESC: метка времени хранится с точностью
    до секунды, и две версии одной секунды иначе зависели бы от плана.
    """
    if kind not in AVATAR_KINDS:
        raise ValueError(f"неизвестный вид истории аватарок: {kind!r}")
    return [dict(row) for row in conn.execute(
        """SELECT captured_at, source_url, sha256, path, is_current
             FROM avatar_history
            WHERE subject_kind=? AND subject_id=?
         ORDER BY captured_at DESC, id DESC""", (kind, int(subject_id)))]


def set_last_error(conn: sqlite3.Connection, video_id: int,
                   message: str | None) -> None:
    """Причина падения - в самой строке, а не только в журнале.

    Очередь показывает её списком: «нет хранилища: Внешний 4 ТБ не
    подключён» читается понятнее, чем общий «ошибка загрузки».
    """
    text = (str(message).strip()[:500] if message else None) or None
    conn.execute("UPDATE videos SET last_error=?, updated_at=? WHERE id=?",
                 (text, now_iso(), video_id))


def set_status(conn: sqlite3.Connection, video_ids, status: str) -> int:
    """Массовая смена статуса (очередь, ошибки, пропажа файла)."""
    if status not in STATUSES:
        raise ValueError(f"неизвестный статус {status!r}")
    changed = 0
    now = now_iso()
    for chunk in chunked([int(v) for v in video_ids]):
        marks = ",".join("?" * len(chunk))
        cur = conn.execute(
            f"UPDATE videos SET status=?, updated_at=? WHERE id IN ({marks})",
            [status, now, *chunk])
        changed += cur.rowcount
    return changed


def enqueue(conn: sqlite3.Connection, video_ids,
            storage_id: str | None = None, *,
            include_audio: bool = False) -> int:
    """Поставить в очередь: только то, что ещё не скачано и не качается.

    storage_id - куда качать. Цель записывается в строку, потому что фоновый
    воркер не может спрашивать пользователя: выбор делается в момент
    постановки (панель выделения, настройка канала, глобальное хранилище).
    None - цель остаётся прежней, а на старте загрузки её достроит
    storages.resolve_target.

    include_audio=False (по умолчанию) - аудиостроки в очередь не попадают:
    загрузчик собирает видео, а аудио-строка приходит из диска (скан) или из
    аудио-площадки. Качать её - осознанное действие человека («Скачать» в
    карточке или в панели выделения), а не следствие режима «Полная».
    include_audio=True открывает этот путь.
    """
    changed = 0
    now = now_iso()
    audio_sql = "" if include_audio else " AND media_kind<>'audio'"
    for chunk in chunked([int(v) for v in video_ids]):
        marks = ",".join("?" * len(chunk))
        cur = conn.execute(
            f"""UPDATE videos SET status='queued', updated_at=?,
                       target_storage_id=coalesce(?, target_storage_id)
                WHERE id IN ({marks})
                  AND status NOT IN ('downloaded','downloading','unavailable')
                   {audio_sql}""",
            [now, storage_id, *chunk])
        changed += cur.rowcount
    return changed


# --------------------------------------------------------------------------- #
#  План добавления (только чтение)
# --------------------------------------------------------------------------- #

def plan_diff(conn: sqlite3.Connection, snapshot: dict) -> dict:
    """Что изменится в БД, если принять снапшот плейлиста.

    Ничего не пишет: результат - аргумент диалога «Точно добавить?» и
    одновременно инструкция для commit_plan. Счётчики здесь честные,
    поэтому отмена пользователя бесплатна.
    """
    entries = [e for e in (snapshot.get("entries") or []) if isinstance(e, dict)]
    playlist = dict(snapshot.get("playlist") or {})
    # Платформа снапшота (PH1): youtube - дефолт старых снапшотов.
    platform = str(playlist.get("platform") or PLATFORM)

    # 1. Что уже есть в индексе: видео одним запросом, каналы - вторым.
    remote_ids = [e["remote_id"] for e in entries if e.get("remote_id")]
    known_ids: set[str] = set()
    for chunk in chunked(remote_ids):
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT id, key FROM videos WHERE key IN ({marks})",
            [video_key(platform, r) for r in chunk]).fetchall()
        known_ids.update(r["key"] for r in rows)

    channel_refs: dict[str, dict] = {}
    for entry in entries:
        ref = entry.get("channel")
        if isinstance(ref, dict) and ref.get("remote_id"):
            channel_refs.setdefault(ref["remote_id"], ref)
    known_channels: set[str] = set()
    for chunk in chunked(list(channel_refs)):
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT remote_id FROM channels WHERE platform=? AND remote_id IN ({marks})",
            [platform, *chunk]).fetchall()
        known_channels.update(r["remote_id"] for r in rows)

    # 2. Плейлист и его текущие связи.
    row = conn.execute(
        "SELECT id, sync_mode FROM playlists WHERE platform=? AND remote_id=?",
        (platform, playlist.get("remote_id"))).fetchone()
    playlist_row = dict(row) if row else None
    linked: set[str] = set()
    if playlist_row:
        rows = conn.execute(
            """SELECT v.key FROM playlist_items pi
                 JOIN videos v ON v.id = pi.video_id
                WHERE pi.playlist_id=? AND pi.removed_at IS NULL""",
            (playlist_row["id"],)).fetchall()
        linked.update(r["key"] for r in rows)

    # 3. Разбор записей: дубли внутри снапшота и «дырки» приватного/удалённого.
    seen: set[str] = set()
    new_videos, known_videos, skipped, dupes = [], [], 0, 0
    for entry in entries:
        remote_id = entry.get("remote_id")
        if entry.get("unavailable") or not remote_id:
            skipped += 1
            continue
        key = video_key(platform, remote_id)
        if key in seen:
            dupes += 1
            continue
        seen.add(key)
        if key in known_ids:
            known_videos.append({"entry": entry, "key": key,
                                 "linked": key in linked})
        else:
            new_videos.append({"entry": entry, "key": key})

    links_to_create = sum(1 for v in known_videos if not v["linked"]) + len(new_videos)
    plan = {
        "playlist": {
            "remote_id": playlist.get("remote_id"),
            "title": playlist.get("title"),
            "kind": playlist.get("kind"),
            "url": playlist.get("url"),
            "exists": playlist_row is not None,
            "id": playlist_row["id"] if playlist_row else None,
            "sync_mode": (playlist_row or {}).get("sync_mode")
                         or playlist.get("sync_mode") or "partial",
        },
        "counts": {
            "playlist": 1,
            "new_channels": len([r for r in channel_refs if r not in known_channels]),
            "known_channels": len([r for r in channel_refs if r in known_channels]),
            "new_videos": len(new_videos),
            "known_videos": len(known_videos),
            "links_to_create": links_to_create,
            "links_existing": len([v for v in known_videos if v["linked"]]),
            "skipped": skipped,
            "dupes": dupes,
        },
        "new_videos": new_videos,
        "known_videos": known_videos,
        "new_channel_refs": [r for k, r in channel_refs.items() if k not in known_channels],
        "is_mix": playlist.get("kind") == "mix",
        "entries_total": len(entries),
    }
    return plan


def commit_plan(conn: sqlite3.Connection, snapshot: dict, plan: dict,
                on_stage=None, storage_id: str | None = None,
                account_id: str | None = None) -> dict:
    """Принять план: плейлист -> авторы -> видео -> связи. Одна транзакция.

    on_stage(stage, state, current, total) вызывается по ходу - отсюда UI
    берёт чек-лист стадий. Исключение (в том числе отмена) откатывает всё
    до последней строки: частичных состояний не остаётся.

    storage_id - куда качать этот источник (выбор пользователя в диалоге
    добавления), account_id - чьи куки использовать при синке и загрузке
    (привязка аккаунта к источнику). Оба пишутся на плейлист В ТОЙ ЖЕ
    транзакции, что и само добавление: отмена не должна оставить за собой
    ни выбора папки, ни привязки аккаунта.
    """
    def stage(name, state, current=0, total=0):
        if on_stage:
            on_stage(name, state, current, total)

    stages = ("playlist", "channels", "videos", "links")
    for name in stages:
        stage(name, "wait")
    stats = dict(plan["counts"])
    platform = str(snapshot["playlist"].get("platform") or PLATFORM)

    # Явный BEGIN IMMEDIATE/COMMIT: соединения работают в autocommit (иначе
    # запись воркера висела бы незакоммиченной и держала лок файла базы).
    # IMMEDIATE - потому что транзакция пишущая: отложенная апгрейдится при
    # первой записи и на конфликте снимков (другой поток закоммитил после
    # нашего чтения) получает мгновенный SQLITE_BUSY мимо busy_timeout.
    conn.execute("BEGIN IMMEDIATE")
    try:
        # --- стадия 1: плейлист -------------------------------------------
        stage("playlist", "active", 0, 1)
        playlist_id = ensure_playlist(conn, snapshot["playlist"])
        if storage_id:
            # «Куда качать этот источник»: resolve_target в очереди читает
            # playlists.storage_id первым (см. storages.resolve_target).
            conn.execute(
                "UPDATE playlists SET storage_id=?, updated_at=? WHERE id=?",
                (storage_id, now_iso(), playlist_id))
        if account_id:
            # «Чьи куки у этого источника»: синк и качалка читают аккаунт
            # через цепочку playlist_items -> playlists.account_id.
            conn.execute(
                "UPDATE playlists SET account_id=?, updated_at=? WHERE id=?",
                (account_id, now_iso(), playlist_id))
        stage("playlist", "done", 1, 1)

        # --- стадия 2: авторы ---------------------------------------------
        refs = list({r["remote_id"]: r for r in plan["new_channel_refs"]}.values())
        # заодно освежаем названия уже известных каналов
        for entry in (snapshot.get("entries") or []):
            ref = entry.get("channel") if isinstance(entry, dict) else None
            if isinstance(ref, dict) and ref.get("remote_id"):
                refs.append(ref)
        refs = list({r["remote_id"]: r for r in refs}.values())
        stage("channels", "active", 0, len(refs))
        for index, ref in enumerate(refs, start=1):
            upsert_channel(conn, ref)
            stage("channels", "active" if index < len(refs) else "done", index, len(refs))

        # --- стадия 3: видео ----------------------------------------------
        entries = [e for e in (snapshot.get("entries") or []) if isinstance(e, dict)
                   and e.get("remote_id") and not e.get("unavailable")]
        todo = [{"entry": e["entry"], "key": e["key"]} for e in plan["new_videos"]]
        todo += [{"entry": e["entry"], "key": e["key"]} for e in plan["known_videos"]]
        stage("videos", "active", 0, len(todo))
        ids_by_key: dict[str, int] = {}
        for index, item in enumerate(todo, start=1):
            entry = item["entry"]
            data = _entry_to_video(entry, platform)
            vid, _created = upsert_video(conn, data, full=False)
            if vid:
                ids_by_key[item["key"]] = vid
            if index % 50 == 0 or index == len(todo):
                stage("videos", "active" if index < len(todo) else "done",
                      index, len(todo))

        # «Когда данные приходили с площадки» - отдельно от updated_at:
        # тот меняется и от скачивания, и от правок, а synced_at честно
        # отвечает только на вопрос «когда синк освежил эту строку».
        synced_at = now_iso()
        synced_ids = list(ids_by_key.values())
        for start in range(0, len(synced_ids), 400):
            chunk = synced_ids[start:start + 400]
            conn.execute(
                f"UPDATE videos SET synced_at=? "
                f"WHERE id IN ({','.join('?' * len(chunk))})",
                [synced_at, *chunk])
        # Строка, помеченная «удалено на площадке», снова отдалась площадкой
        # (синк её освежил) - метка снимается: скачанное остаётся
        # «скачанным», остальное снова «в индексе». Ничего не перекачиваем.
        if synced_ids:
            marks = ",".join("?" * len(synced_ids))
            conn.execute(
                f"""UPDATE videos SET status = CASE WHEN EXISTS(
                        SELECT 1 FROM files f WHERE f.video_id = videos.id
                             AND f.kind='video' AND f.missing=0)
                    THEN 'downloaded' ELSE 'known' END
                  WHERE status='unavailable' AND id IN ({marks})""",
                synced_ids)

        # --- стадия 4: связи ----------------------------------------------
        stage("links", "active", 0, len(entries))
        gone = now_iso()
        for index, entry in enumerate(entries, start=1):
            key = video_key(platform, entry["remote_id"])
            vid = ids_by_key.get(key)
            if vid is None:
                row = conn.execute("SELECT id FROM videos WHERE key=?", (key,)).fetchone()
                vid = int(row["id"]) if row else None
            if vid:
                link_item(conn, playlist_id, vid, entry.get("position") or index,
                          entry.get("title"), None)
            if index % 50 == 0 or index == len(entries):
                stage("links", "active" if index < len(entries) else "done",
                      index, len(entries))

        # Позиции, которых больше нет в снапшоте: помечаем убывшими.
        # Файлы и записи видео не трогаем - исчезнувшее из плейлиста
        # не значит «удалить у меня».
        #
        # Дырки (недоступные без входа: возрастное, приватное - в полном
        # режиме такие реальны) приходят БЕЗ remote_id: отличить «этот
        # ролик выпал» от «его просто не смогли прочитать» нельзя, а
        # гадать нельзя тем более - поэтому при наличии дырок сверку
        # пропускаем (removed=0), а не помечаем ложных убывших.
        raw_entries = [e for e in (snapshot.get("entries") or [])
                       if isinstance(e, dict)]
        holes = sum(1 for e in raw_entries
                    if e.get("unavailable") or not e.get("remote_id"))
        removed = 0
        if not holes:
            current = {video_key(platform, e["remote_id"]) for e in entries}
            rows = conn.execute(
                """SELECT pi.id, v.key FROM playlist_items pi
                     JOIN videos v ON v.id = pi.video_id
                    WHERE pi.playlist_id=? AND pi.removed_at IS NULL""",
                (playlist_id,)).fetchall()
            for row in rows:
                if row["key"] not in current:
                    conn.execute(
                        "UPDATE playlist_items SET removed_at=? WHERE id=?",
                        (gone, row["id"]))
                    removed += 1
        stats["removed"] = removed
        stats["holes"] = holes
        stats["playlist_id"] = playlist_id
        stats["total"] = stats["new_videos"] + stats["known_videos"]
        # Итоги стадий - для финального чек-листа: каждый «done» должен
        # приходить со своими числами, иначе последний вызов обнулил бы
        # счётчики, которые окно показывает как готовые.
        totals = {"playlist": 1, "channels": len(refs), "videos": len(todo),
                  "links": len(entries)}
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise

    for name in stages:
        stage(name, "done", totals[name], totals[name])
    return stats


def _entry_to_video(entry: dict, platform: str = PLATFORM) -> dict:
    """Запись снапшота -> аргумент upsert_video.

    raw_json здесь НЕ None: upsert с full=False сохраняет старую богатую
    карточку приоритетнее (old_raw or new_raw), а той, где raw_json ещё
    не было, - дописывает приходящий. Быстрый синк кладёт тонкую запись,
    полный - полную.
    """
    return {
        "platform": platform,
        "remote_id": entry.get("remote_id"),
        "key": video_key(platform, entry.get("remote_id")),
        "platform_tags": entry.get("platform_tags"),
        "title": entry.get("title"),
        "description": entry.get("description"),
        "uploaded_at": entry.get("uploaded_at"),
        "duration_s": entry.get("duration_s"),
        "view_count": entry.get("view_count"),
        "like_count": entry.get("like_count"),
        "comment_count": entry.get("comment_count"),
        "category": entry.get("category"),
        "webpage_url": entry.get("webpage_url"),
        "thumb_url": entry.get("thumb"),
        "raw_json": entry.get("raw"),
        "origin": "yt-dlp",
        "channel": entry.get("channel"),
        # Тип дорожки (E0): 'audio' из hint записи (flat_entry/normalize);
        # None - «не известно», и coalesce в upsert оставляет прежнее.
        "media_kind": entry.get("media_kind"),
    }


def start_run(conn: sqlite3.Connection, kind: str, source_id: int | None = None) -> int:
    """Открыть запись журнала запусков."""
    cur = conn.execute("INSERT INTO runs (kind, source_id, started_at) VALUES (?,?,?)",
                       (kind, source_id, now_iso()))
    return int(cur.lastrowid)


def finish_run(conn: sqlite3.Connection, run_id: int, stats: dict) -> None:
    """Закрыть запуск итогами (тот JSON, что показывает журнал)."""
    conn.execute("UPDATE runs SET finished_at=?, stats_json=? WHERE id=?",
                 (now_iso(), json.dumps(stats, ensure_ascii=False), run_id))


# --------------------------------------------------------------------------- #
#  Чтение для интерфейса
# --------------------------------------------------------------------------- #

def fts_query(text: str) -> str:
    """Пользовательский запрос -> безопасный для FTS5.

    Каждое слово в кавычки: иначе символы вроде * или : в названии
    превращались бы в синтаксис FTS и валяли бы поиск.
    """
    words = [w.replace('"', '""') for w in str(text or "").split() if w]
    return " ".join(f'"{w}"' for w in words)


def stats(conn: sqlite3.Connection) -> dict:
    """Счётчики для шапки и вкладок одним проходом."""
    by_status = {row["status"]: row["n"] for row in conn.execute(
        "SELECT status, COUNT(*) n FROM videos GROUP BY status")}
    total = sum(by_status.values())
    playlists = conn.execute("SELECT COUNT(*) n FROM playlists").fetchone()["n"]
    channels = conn.execute(
        "SELECT COUNT(*) n FROM channels c WHERE EXISTS "
        "(SELECT 1 FROM videos v WHERE v.channel_id=c.id)").fetchone()["n"]
    files = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(size),0) bytes FROM files "
        "WHERE kind='video' AND missing=0").fetchone()
    return {
        "total": total,
        "by_status": by_status,
        "downloaded": by_status.get("downloaded", 0),
        "queued": by_status.get("queued", 0),
        "playlists": playlists,
        "channels": channels,
        "files": files["n"],
        "bytes": files["bytes"],
    }


def tree(conn: sqlite3.Connection, *, pool: dict | None = None) -> dict:
    """Дерево «Пул / Каналы / Плейлисты» - виртуальные узлы над videos.

    pool можно передать: снимок окна считает stats сам и передаёт результат
    сюда, иначе агрегатный проход по библиотеке делается дважды на каждый
    тик опроса. Без переданного pool считаем сами (вызывающий из теста или
    из mesh не обязан знать счётчики).

    Плейлисты ограничены тем же лимитом, что каналы: без него список
    плейлистов рос без границ и попадал в снимок целиком, а окно на каждый
    тик сериализовало его целиком. count_all говорит честно, сколько
    плейлистов всего - окно показывает «показаны первые N из M».
    """
    if pool is None:
        pool = stats(conn)
    channels = []
    for row in conn.execute(
            """SELECT c.id, c.title, c.remote_id, c.avatar_path, c.raw_json,
                      COUNT(v.id) total,
                      SUM(CASE WHEN v.status='downloaded' THEN 1 ELSE 0 END) downloaded
                 FROM channels c
                 JOIN videos v ON v.channel_id = c.id
                GROUP BY c.id
                ORDER BY total DESC, c.title COLLATE NOCASE
                LIMIT 500"""):
        channel = dict(row)
        # has_avatar - булево для окна (JSON true, а не 1): либо файл уже
        # в профиле, либо есть URL и его скачает первый запрос аватара.
        channel["has_avatar"] = bool(channel.pop("avatar_path", None)) or bool(
            avatars.url_from_raw(channel.pop("raw_json", None)))
        channels.append(channel)
    playlists = [dict(row) for row in conn.execute(
        """SELECT p.id, p.title, p.kind, p.sync_mode, p.last_synced_at,
                  p.item_count, p.remote_id,
                  SUM(CASE WHEN pi.removed_at IS NULL THEN 1 ELSE 0 END) total,
                  SUM(CASE WHEN pi.removed_at IS NULL AND v.status='downloaded'
                           THEN 1 ELSE 0 END) downloaded
             FROM playlists p
             LEFT JOIN playlist_items pi ON pi.playlist_id = p.id
             LEFT JOIN videos v ON v.id = pi.video_id
            GROUP BY p.id
            ORDER BY p.title COLLATE NOCASE
            LIMIT 500""")]
    all_playlists = int(conn.execute(
        "SELECT COUNT(*) n FROM playlists").fetchone()["n"])
    # Медиатеки - рядом с коллекциями: узлы навигации верхнего уровня.
    # Счётчика здесь нет намеренно: COUNT по фильтру каждой медиатеки -
    # скан videos (на 100k строк сотни миллисекунд), а poll зовёт дерево
    # каждую секунду. Счётчики читает libraries_list (полоса чипсов),
    # когда они действительно нужны; библиотека при этом не теряет их -
    # дерево остаётся источником состава вкладок, а не чисел.
    libraries = [dict(row) for row in conn.execute(
        "SELECT id, name, preset FROM libraries "
        "ORDER BY position, name COLLATE NOCASE")]
    return {"pool": pool, "channels": channels, "playlists": playlists,
            "playlists_all": all_playlists,
            "collections": collection_list(conn),
            "libraries": libraries}


# Причина «файл битый»: очередь узнаёт по ней, что файл нужно скачать
# заново с перезаписью, а не пропустить как уже скачанный.
CHECKSUM_PREFIX = "контрольная сумма"


def normalize_tags(text) -> str | None:
    """«рок, живой,, 4К» -> «рок, живой, 4К».

    Теги идут в FTS5 (ищутся поиском), поэтому: без пустых, без дублей
    без учёта регистра, с ограничением на длину и количество - иначе
    одна строка могла бы раздуть индекс.
    """
    if text is None:
        return None
    parts: list[str] = []
    seen: set[str] = set()
    for chunk in str(text).replace("\n", ",").split(","):
        tag = chunk.strip()[:48]
        if not tag or tag.casefold() in seen:
            continue
        seen.add(tag.casefold())
        parts.append(tag)
        if len(parts) >= 40:
            break
    return ", ".join(parts) or None


def save_fields(conn, ids, fields: dict) -> int:
    """Записать ЛОКАЛЬНЫЕ поля: теги, рейтинг, заметка, «просмотрено».

    Whitelist обязателен: значения приходят из окна, а статус, хранилище
    и метаданные площадки менять оттуда нельзя - это состояние диска и
    источника, а не оценка пользователя. updated_at не трогаем: очередь
    сортуется по нему, и правка тега не должна менять порядок загрузки.
    """
    allowed: dict = {}
    if "user_tags" in fields:
        allowed["user_tags"] = normalize_tags(fields.get("user_tags"))
    if "user_rating" in fields:
        try:
            allowed["user_rating"] = max(0, min(5, int(fields.get("user_rating") or 0)))
        except (TypeError, ValueError):
            allowed["user_rating"] = 0
    if "notes" in fields:
        allowed["notes"] = str(fields.get("notes") or "").strip()[:2000] or None
    if "watched" in fields:
        allowed["watched_at"] = now_iso() if fields.get("watched") else None
    if not allowed or not ids:
        return 0

    columns = ", ".join(f"{key}=?" for key in allowed)
    marks = ",".join("?" * len(ids))
    cursor = conn.execute(
        f"UPDATE videos SET {columns} WHERE id IN ({marks})",
        [*allowed.values(), *[int(i) for i in ids]])
    return int(cursor.rowcount)


# --------------------------------------------------------------------------- #
#  Массовые операции (M17): выбранная группа строк или папка целиком
# --------------------------------------------------------------------------- #

BULK_LIMIT = 500  # страховка: одна операция не должна переписать всю библиотеку


def _dedupe_ids(video_ids) -> list[int]:
    """id из запроса -> список без дублей, ПОРЯДОК ВХОДЯЩИЙ.

    Дубли схлопываются («один id прислан три раза» — одна строка, не три
    работа), а порядок сохраняется: для папки («добавить PH, потом YT»)
    порядок добавления — это порядок чтения. Нечисловые id получают свою
    причину: сырой ValueError от int() («invalid literal for int()»)
    выглядел бы в окне как «Не удалось выполнить: …».
    """
    out: list[int] = []
    seen: set[int] = set()
    for value in video_ids:
        try:
            vid = int(value)
        except (TypeError, ValueError):
            raise ValueError("Некорректный список строк: id должны быть числами") \
                from None
        if vid <= 0 or vid in seen:
            continue
        seen.add(vid)
        out.append(vid)
    return out


def _limit(video_ids) -> list[int]:
    """Лимит группы здесь же, а не только в окне: вызов мог прийти из mesh
    или из теста без проверки окна, и одна операция не должна переписывать
    всю библиотеку разом. Дубли схлопываются здесь же: «три раза один id»
    считается одной строкой, а не тремя работа."""
    ids = _dedupe_ids(video_ids)
    if len(ids) > BULK_LIMIT:
        raise ValueError(f"Группа слишком большая: {len(ids)} строк, "
                         f"лимит {BULK_LIMIT} - разбейте на части")
    return ids


def _video_rows_by_id(conn, video_ids) -> dict[int, dict]:
    """Строки индекса по id - одним запросом на чанк.

    «Строки нет» это тоже результат: группа из окна могла устареть (другое
    окно удалило строку), и её нельзя молча «пометить». have - число
    видеофайлов на месте (missing=0): «уже скачано» решается по факту в
    индексе, а не по одному статусу (строка может быть 'known', а файл
    уже лежать - его нашёл скан).
    """
    ids = sorted({int(v) for v in video_ids})
    out: dict[int, dict] = {}
    for chunk in chunked(ids):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
            f"""SELECT v.id, v.title, v.status, v.platform, v.user_tags,
                       v.media_kind,
                       (SELECT COUNT(*) FROM files f
                          WHERE f.video_id=v.id AND f.kind='video'
                            AND f.missing=0) AS have
                  FROM videos v WHERE v.id IN ({marks})""", chunk):
            out[int(row["id"])] = dict(row)
    return out


def tag_names(value) -> list[str]:
    """Теги из запроса окна: список ИЛИ строка через запятую -> список имён.

    Окно присылает и то, и другое (поле ввода и чипсы) - разбор здесь, чтобы
    эндпоинт не зависел от формы ввода. Пустые и пробельные части отсекаются:
    «   » - это «тегов нет», а не «тег из пробелов».
    """
    if isinstance(value, str):
        parts = value.replace("\n", ",").split(",")
    else:
        parts = []
        for item in (value or []):
            parts.extend(str(item or "").replace("\n", ",").split(","))
    return [part.strip()[:48] for part in parts if part.strip()]


def _transaction(conn, work):
    """Одна транзакция на массовую запись: падение откатывает всё.

    autocommit (isolation_level=None) пишет каждую строку сразу, поэтому
    без транзакции half-way отказ оставил бы группу «наполовину помеченной».
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = work()
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


def count_adult(conn, video_ids) -> int:
    """Сколько строк группы принадлежат взрослой площадке (гейт 18+)."""
    adult = platforms_mod.adult_ids()
    if not adult:
        return 0
    rows = _video_rows_by_id(conn, video_ids)
    return sum(1 for row in rows.values() if row["platform"] in adult)


def bulk_enqueue(conn, video_ids, storage_id: str | None = None) -> dict:
    """Одним действием: группа -> очередь, с честными пропусками.

    Очередь однопоточная (app.queue), поэтому вся группа идёт списком id за
    один вызов: параллельных запросов площадке это не создаёт. Пропуски
    считаются по факту, а не угадываются: уже скачанный файл не уходит в
    очередь повторно, «удалено на площадке» не повторяется бессмысленно.
    """
    incoming = _limit(video_ids)
    rows = _video_rows_by_id(conn, incoming)
    reasons: dict[str, int] = {}
    go: list[int] = []
    for vid in sorted(rows):
        status = rows[vid]["status"]
        if int(rows[vid]["have"]) or status == "downloaded":
            reason = "уже скачано"
        elif status == "downloading":
            reason = "качается сейчас"
        elif status == "unavailable":
            reason = "удалено на площадке"
        elif rows[vid].get("media_kind") == "audio":
            # enqueue() молча отсекает аудио-строку (загрузчик собирает
            # видео), поэтому пропуск считается здесь и назван причиной:
            # иначе сводка «N из M» выглядела бы с дырой.
            reason = "аудио — качается только по явной команде"
        else:
            go.append(vid)
            continue
        reasons[reason] = reasons.get(reason, 0) + 1
    missing = len(incoming) - len(rows)
    if missing:
        reasons["нет строки в индексе"] = missing

    def write():
        return enqueue(conn, go, storage_id=storage_id) if go else 0

    queued = _transaction(conn, write)
    return {"queued": queued, "skipped": sum(reasons.values()),
            "reasons": reasons}


def bulk_tags(conn, video_ids, *, add=None, remove=None) -> dict:
    """Добавить/убрать ЛОКАЛЬНЫЕ теги (user_tags) у группы - сразу несколько.

    Теги площадки (tags/video_tags) не трогаем: они принадлежат источнику и
    перезаписываются синком. Здесь merge, а не замена: группа обычно
    разнородная, и замена стёрла бы метки, которые человек ставил раньше.
    updated_at не меняется (как в save_fields): правка тега не должна
    переставлять очередь.
    """
    add_tags = tag_names(add)
    drop = {tag.casefold() for tag in tag_names(remove)}
    incoming = _limit(video_ids)
    rows = _video_rows_by_id(conn, incoming)
    updated = 0

    def write():
        nonlocal updated
        for vid in sorted(rows):
            current = [part.strip() for part in (rows[vid]["user_tags"] or "").split(",")
                       if part.strip()]
            kept = [tag for tag in current if tag.casefold() not in drop]
            merged = normalize_tags(", ".join(kept + add_tags)) if (add_tags or drop) \
                else rows[vid]["user_tags"]
            if merged == rows[vid]["user_tags"]:
                continue
            conn.execute("UPDATE videos SET user_tags=? WHERE id=?",
                         (merged, vid))
            updated += 1
        return updated

    touched = _transaction(conn, write)
    return {"updated": touched, "unchanged": len(rows) - touched,
            "gone": len(incoming) - len(rows)}


def bulk_rating(conn, video_ids, rating: int) -> dict:
    """Рейтинг для группы: 1..5 (0 - сбросить). Ограничение - в save_fields."""
    incoming = _limit(video_ids)
    rows = _video_rows_by_id(conn, incoming)

    def write():
        return save_fields(conn, sorted(rows), {"user_rating": int(rating)})

    updated = _transaction(conn, write)
    return {"updated": updated, "unchanged": len(rows) - updated,
            "gone": len(incoming) - len(rows)}


def bulk_collection(conn, video_ids, collection_id: int, action: str) -> dict:
    """Строки в папку / из папки.

    Папка проверяется здесь: без неё «добавить» создал бы сиротские связи
    (INSERT OR IGNORE не отличает несуществующую папку от дубля позиции).
    Удаление строки видео каскадом убирает её позиции - сюда это не входит.
    """
    cid = int(collection_id)
    if action not in ("add", "remove"):
        raise ValueError(f"неизвестное действие {action!r}")
    if not conn.execute("SELECT id FROM collections WHERE id=?",
                        (cid,)).fetchone():
        raise ValueError(f"коллекция {cid} не найдена")
    incoming = _limit(video_ids)
    ids = sorted(_video_rows_by_id(conn, incoming))

    def write():
        if action == "add":
            return collection_add(conn, cid, ids)
        return collection_remove(conn, cid, ids)

    changed = _transaction(conn, write)
    key = "added" if action == "add" else "removed"
    untouched = len(ids) - changed
    return {key: changed, "unchanged": untouched,
            "gone": len(incoming) - len(ids)}


def bulk_delete_rows(conn, video_ids) -> dict:
    """Убрать строки из индекса. ФАЙЛЫ на диске остаются: здесь только DELETE.

    Связи (files, playlist_items, video_tags, позиции коллекций) уходят
    каскадом по FK - это записи об индексе, а не сами файлы. Скан
    (app.indexer) найдёт копии на диске заново, поэтому удаление строки
    ничего с диска не стирает и контент на носителе остаётся.

    Одно исключение из «файлы остаются»: обложки, которые мы извлекли из
    тега сами (кэш audio-covers, строка files kind='thumbnail'). Они
    принадлежат индексу, а не библиотеке человека, и без уборки кэш рос бы
    без границ: строки уходят, картинки остаются. Файлы пользователя
    (видео, сайдкеры, обложки рядом с файлом) не трогаются.
    """
    from . import audio          # локально: repo тянет audio только когда чистит кэш
    incoming = _limit(video_ids)
    rows = _video_rows_by_id(conn, incoming)
    ids = sorted(rows)
    removed = 0

    covers: list[str] = []
    for chunk in chunked(ids):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
                f"SELECT path FROM files WHERE kind='thumbnail' "
                f"AND video_id IN ({marks})", chunk):
            covers.append(str(row["path"]))

    def write():
        nonlocal removed
        for chunk in chunked(ids):
            marks = ",".join("?" * len(chunk))
            cursor = conn.execute(
                f"DELETE FROM videos WHERE id IN ({marks})", chunk)
            removed += int(cursor.rowcount)
        return removed

    deleted = _transaction(conn, write)
    cleaned = audio.drop_covers(covers) if covers else 0
    return {"removed": deleted,
            "gone": len(incoming) - len(rows),
            "covers_cleaned": cleaned}


# Метки аудио, которые list_videos отдаёт строкой из files.format_json
# основного файла (app/audio.py: audio_meta): артист/альбом/трек для
# группировки музыкальной медиатеки. Порядок ключей - порядок подписи групп
# окна; окно (group_headers.dart) читает ровно их (сверяет
# tools/check_flutter_mirror.py). Сериалы решением человека не группируются -
# полей сезона/серии здесь нет.
AUDIO_TAG_KEYS: tuple[str, ...] = ("artist", "album", "track")


# Сортировка списка: ключ из запроса окна -> выражение SQL. Только эти
# ключи умеет list_videos (белый список против SQL-инъекций); "size" -
# alias вычисляемого подзапроса, он же разрешён SQLite в ORDER BY.
ORDER_COLS: dict[str, str] = {
    "status": "v.status",
    # nlow() - юникод-casefold (зарегистрирован в db.Database.conn):
    # COLLATE NOCASE в SQLite знает только ASCII.
    "title": "nlow(v.title)",
    "channel": "nlow(c.title)",
    "duration": "v.duration_s",
    "date": "v.uploaded_at",
    "size": "size",
    "views": "v.view_count",
    "likes": "v.like_count",
    "comments": "v.comment_count",
    "sync": "v.synced_at",
    # Сортировка ПО ТЕГУ (PH3): алфавит первого тега строки; у строк
    # без тегов - NULL (последними в обе стороны).
    "tag": ("(SELECT MIN(t.name) FROM video_tags vt JOIN tags t "
            "ON t.id=vt.tag_id WHERE vt.video_id=v.id)"),
    # E0 (аудио): тип дорожки - сортировка складывает аудио- и видео-строки
    # в группы; колонка «Тип» списка тем же ключом сортируется.
    "media_kind": "v.media_kind",
}


def list_videos(conn: sqlite3.Connection, *, scope: dict | None = None,
                status: str | None = None, query: str = "",
                rating_min: int | None = None, order: dict | None = None,
                tag: str = "", platform: str = "",
                exclude_adult: bool = False,
                media_kind: str | None = None,
                exclude_audio: bool = False,
                person_ids: list[int] | None = None,
                person_mode: str = "any",
                offset: int = 0, limit: int = 200) -> dict:
    """Строки таблицы библиотеки: (total, rows) для виртуализированного списка.

    scope: {"type": "pool"|"channel"|"playlist"|"collection"|"library",
    "id": int}. Медиатека - сохранённый фильтр (app/library_filters.py):
    его фрагмент встаёт в общий WHERE, параметры - в общий список ровно
    один раз.
    Поиск - по FTS5 (название, описание, локальные теги), фильтры - по
    статусу, рейтингу, ТЕГУ ПЛОЩАДКИ (slug из video_tags) и ПЛОЩАДКЕ
    (platform: вкладка 18+ показывает только pornhub), страница -
    offset/limit. exclude_adult (P2) прячет возрастные площадки из
    ОБЩИХ списков - их вкладка «18+» отдельная.
    media_kind (E0): явный фильтр типа дорожки ('video'|'audio') -
    «только аудио»/«только видео» из toolbar окна; прочее значение
    отвергается молча (белый список). exclude_audio прячет аудио-строки
    из общего списка (настройка «Показывать аудио» выключена); с
    фильтром media_kind не работает: явный выбор человека важнее
    настройки.
    order: {"col": <ключ из ORDER_COLS>, "dir": "asc"|"desc"} - сортировка
    по белому списку: ключ из запроса окна попадает в SQL только через
    этот словарь, произвольный текст отвергается молча (дефолтная дата).
    person_ids (Ф6): только строки, где есть лицо одного из этих людей;
    person_mode 'all' требует КАЖДОГО человека (хотя бы по одному лицу на
    видео), 'any' (и всё неизвестное) - любого. Пустой список - без
    фильтра: «никого» не значит «ничего не показывать».
    """
    wanted_set: set[int] = set()
    for person_id in person_ids or ():
        try:
            value = int(person_id)
        except (TypeError, ValueError):
            continue  # мусор в списке не отменяет валидные id
        if value > 0:
            wanted_set.add(value)
    wanted = sorted(wanted_set)
    scope = scope or {"type": "pool"}
    joins, where, args = [], [], []
    if media_kind in MEDIA_KINDS:
        # Явный фильтр типа дорожки (E0): «только аудио»/«только видео».
        where.append("v.media_kind=?")
        args.append(str(media_kind))
    elif exclude_audio:
        # Настройка «Показывать аудио» выключена: общий список без аудио.
        where.append("v.media_kind<>'audio'")
    if platform:
        where.append("v.platform=?")
        args.append(str(platform))
    elif exclude_adult:
        adult = platforms_mod.adult_ids()
        if adult:
            marks = ",".join("?" * len(adult))
            where.append(f"v.platform NOT IN ({marks})")
            args.extend(adult)
    if scope.get("type") == "channel":
        where.append("v.channel_id=?")
        args.append(scope.get("id"))
    elif scope.get("type") == "playlist":
        joins.append("JOIN playlist_items pi ON pi.video_id=v.id "
                     "AND pi.playlist_id=? AND pi.removed_at IS NULL")
        args.append(scope.get("id"))
    elif scope.get("type") == "collection":
        # Порядок - как добавлялось (ci.position), не дата площадки.
        joins.append("JOIN collection_items ci "
                     "ON ci.video_id=v.id AND ci.collection_id=?")
        args.append(scope.get("id"))
    elif scope.get("type") == "library":
        # Медиатека - сохранённый фильтр: фрагмент компилятора и его
        # параметры встают в общий список один раз (COUNT и страница
        # используют один и тот же args - дублей параметров нет).
        filter_sql, filter_args = _library_where(conn, scope.get("id"))
        where.append(filter_sql)
        args.extend(filter_args)
    if status:
        where.append("v.status=?")
        args.append(status)
    if rating_min:
        where.append("COALESCE(v.user_rating, 0) >= ?")
        args.append(int(rating_min))
    tag = tag_slug(tag) if tag else ""
    if tag:
        # Тег площадки: подзапрос по связям (slug нормализуется тем же
        # правилом, что писал тег).
        where.append("v.id IN (SELECT vt.video_id FROM video_tags vt "
                     "JOIN tags t ON t.id=vt.tag_id WHERE t.slug=?)")
        args.append(tag)
    if wanted:
        marks = ",".join("?" * len(wanted))
        if str(person_mode or "").lower() == "all":
            # Каждый человек должен встретиться на видео хотя бы одним лицом:
            # COUNT(DISTINCT person_id) отсекает «есть только первый».
            where.append(
                f"v.id IN (SELECT video_id FROM faces WHERE person_id IN "
                f"({marks}) GROUP BY video_id "
                f"HAVING COUNT(DISTINCT person_id)=?)")
            args.extend(wanted)
            args.append(len(wanted))
        else:
            where.append(
                f"v.id IN (SELECT video_id FROM faces WHERE person_id IN "
                f"({marks}))")
            args.extend(wanted)
    query = (query or "").strip()
    if query:
        fts = fts_query(query)
        if fts:
            # Поиск задевает и ТЕГИ ПЛОЩАДКИ (PH4): справочник маленький,
            # LIKE по нему дёшев, а FTS-таблицу пересобирать ради колонки
            # нельзя (внешний content + триггеры - только полная реконструкция).
            # Функционально строка поиска ищет по названию/описанию/локальным
            # тегам (FTS) и по жанрам площадки (связи video_tags).
            where.append("(v.id IN (SELECT rowid FROM videos_fts "
                         "WHERE videos_fts MATCH ?) "
                         "OR v.id IN (SELECT vt.video_id FROM video_tags vt "
                         "JOIN tags t ON t.id=vt.tag_id "
                         "WHERE t.name LIKE ? OR t.slug LIKE ?))")
            needle = "%" + query.lower() + "%"
            args.extend([fts, needle, needle])

    join_sql = " ".join(joins)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(
        f"SELECT COUNT(*) n FROM videos v {join_sql} {where_sql}", args).fetchone()["n"]

    # Сортировка по белому списку; NULL - последним в обе стороны, чтобы
    # пустые даты/счётчики не занимали первую строку по возрастанию.
    order_sql = "v.uploaded_at DESC NULLS LAST, v.id DESC"
    if scope.get("type") == "collection":
        # Внутри коллекции важнее порядок добавления, чем дата площадки.
        order_sql = "ci.position, ci.added_at, v.id"
    direction = "DESC" if str((order or {}).get("dir") or "").lower() == "desc" else "ASC"
    col = str((order or {}).get("col") or "")
    if col in ORDER_COLS:
        order_sql = f"{ORDER_COLS[col]} {direction} NULLS LAST, v.id DESC"
    rows = [dict(row) for row in conn.execute(
        f"""SELECT v.id, v.key, v.title, v.status, v.duration_s, v.uploaded_at,
                   v.origin, v.user_rating, v.user_tags, v.watched_at,
                   v.view_count, v.like_count, v.comment_count, v.synced_at,
                   v.media_kind,
                   c.title AS channel,
                   (SELECT SUM(size) FROM files f
                     WHERE f.video_id=v.id AND f.kind='video' AND f.missing=0) AS size
              FROM videos v
              LEFT JOIN channels c ON c.id = v.channel_id
              {join_sql} {where_sql}
             ORDER BY {order_sql}
             LIMIT ? OFFSET ?""",
        [*args, int(limit), int(offset)])]
    for row in rows:
        row["status_label"] = STATUS_LABELS.get(row["status"], row["status"])
        # Подпись типа дорожки для колонки «Тип» (E0): окно рисует её
        # прямо из строки выборки, без ветвления по media_kind.
        row["media_label"] = media_label(row.get("media_kind"))

    # Музыкальные метки строки (AUDIO_TAG_KEYS) для группировки медиатеки:
    # они живут только в files.format_json основного файла (app/audio.py:
    # audio_meta), а список строк их не отдавал. Один запрос на страницу;
    # ключи есть у КАЖДОЙ строки (null - метки нет: «без тегов» - подпись
    # окна, а не выдуманное имя артиста, §8). У видео и изображений format_json
    # меток артиста не несёт - группируются только строки, где они есть.
    tag_slots: dict[int, dict] = {}
    ids = [row["id"] for row in rows]
    if ids:
        marks = ",".join("?" * len(ids))
        for file_row in conn.execute(
                f"""SELECT video_id, format_json FROM files
                     WHERE kind='video' AND video_id IN ({marks})
                       AND format_json IS NOT NULL
                     ORDER BY video_id, id""", ids):
            vid = int(file_row["video_id"])
            slot = tag_slots.setdefault(vid, {})
            if len(slot) == len(AUDIO_TAG_KEYS):
                continue
            try:
                meta = json.loads(file_row["format_json"] or "{}")
            except json.JSONDecodeError:
                continue
            if not isinstance(meta, dict):
                continue
            for key in AUDIO_TAG_KEYS:
                value = meta.get(key)
                if value and key not in slot:
                    slot[key] = str(value)
    for row in rows:
        tags = tag_slots.get(row["id"], {})
        row["artist"] = tags.get("artist")
        row["album"] = tags.get("album")
        row["track"] = tags.get("track")

    # Теги страницы одним запросом (PH4: колонка сетки «Теги»).
    ids = [row["id"] for row in rows]
    tags_by_video: dict[int, list] = {}
    if ids:
        marks = ",".join("?" * len(ids))
        for tag_row in conn.execute(
                f"""SELECT vt.video_id, t.name FROM video_tags vt
                      JOIN tags t ON t.id=vt.tag_id
                     WHERE vt.video_id IN ({marks})
                  ORDER BY t.name COLLATE NOCASE""", ids):
            tags_by_video.setdefault(int(tag_row["video_id"]),
                                     []).append(tag_row["name"])
    for row in rows:
        row["platform_tags"] = tags_by_video.get(row["id"], [])

    # Есть ли локальная обложка - одним запросом на страницу: коррелированный
    # подзапрос на каждую строку стоил бы столько же, сколько вся выборка,
    # а плитке нужен только флаг (саму картинку отдаёт get_thumbs).
    thumbs: set[int] = set()
    ids = [row["id"] for row in rows]
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ",".join("?" * len(chunk))
        thumbs.update(
            r["video_id"] for r in conn.execute(
                f"""SELECT DISTINCT video_id FROM files
                     WHERE kind='thumbnail' AND missing=0
                       AND video_id IN ({marks})""", chunk))
    for row in rows:
        row["has_thumb"] = row["id"] in thumbs
    return {"total": int(total), "rows": rows}


# Размер страницы серверного разрешения группы (L1.5): тот же предел, что
# list_videos даёт HTTP-слой, - резолв читает список теми же страницами.
GROUP_PAGE = 500


def _group_tag(value) -> str | None:
    """Метка строки для сверки группы: пусто и не строка - метки нет.

    Та же нормализация, что groupTagOf в ui_flutter/lib/group_headers.dart:
    пробелы вокруг имени не часть имени, отсутствие метки - null, а не
    подпись окна «без тегов» (её на сервер не шлют).
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def group_ids(conn: sqlite3.Connection, *, group: dict,
              page: int = GROUP_PAGE, **list_kwargs) -> dict:
    """Все id группы «артист/альбом» в области и фильтрах списка (L1.5).

    group: {"level": "artist"|"album", "artist": str|null, "album": str|null}
    - уровень артиста альбом не смотрит, уровень альбома требует обе метки;
    null - метки нет (строка попадёт в группу «без тегов»/«без альбома»).

    Страницы того же list_videos читаются до total: группа может быть шире
    загруженной окном страницы, и её состав решает сервер, а не окно. Строки
    сверяются эффективными метками строки (artist/album из format_json,
    которые кладёт list_videos) - тем же правилом, что группировка окна.

    Взрослые строки в группу не входят: площадка общего списка скрыта, как
    и в окне (exclude_adult), даже если клиент прислал false - гейт 18+ не
    обходится параметром. Явный platform снят по той же причине: взрослая
    площадка открывается своей вкладкой с подтверждением, а не группой.
    """
    level = str((group or {}).get("level") or "").strip().lower()
    if level not in ("artist", "album"):
        raise ValueError("Нужен уровень группы: artist или album")
    artist = _group_tag((group or {}).get("artist"))
    album = _group_tag((group or {}).get("album"))
    list_kwargs.pop("platform", None)
    list_kwargs["exclude_adult"] = True
    # Порядок не важен составу группы, а стабильный дефолт не теряет строки
    # между страницами; пейджинг запроса резолв задаёт сам.
    for key in ("offset", "limit", "order"):
        list_kwargs.pop(key, None)
    list_kwargs["order"] = None
    size = max(1, int(page))
    ids: list[int] = []
    seen: set[int] = set()
    offset = 0
    while True:
        result = list_videos(conn, **list_kwargs, offset=offset, limit=size)
        rows = result.get("rows") or []
        total = result.get("total")
        for row in rows:
            if _group_tag(row.get("artist")) != artist:
                continue
            if level == "album" and _group_tag(row.get("album")) != album:
                continue
            vid = row.get("id")
            if isinstance(vid, int) and vid not in seen:
                seen.add(vid)
                ids.append(vid)
        offset += len(rows)
        if not rows or not isinstance(total, int) or offset >= total:
            break
    return {"ok": True, "ids": ids, "total": len(ids)}


def video_detail(conn: sqlite3.Connection, video_id: int) -> dict | None:
    """Карточка видео: колонки + файлы + плейлисты + разобранный raw_json."""
    row = conn.execute(
        """SELECT v.*, c.title AS channel, c.remote_id AS channel_remote_id
             FROM videos v LEFT JOIN channels c ON c.id=v.channel_id
            WHERE v.id=?""", (video_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    data["status_label"] = STATUS_LABELS.get(data["status"], data["status"])
    data["files"] = [dict(f) for f in conn.execute(
        "SELECT id, kind, path, size, hash, mtime, missing, format_json "
        "FROM files WHERE video_id=? ORDER BY kind", (video_id,))]
    data["playlists"] = [dict(p) for p in conn.execute(
        """SELECT p.id, p.title, p.kind, pi.position, pi.removed_at
             FROM playlist_items pi JOIN playlists p ON p.id=pi.playlist_id
            WHERE pi.video_id=? ORDER BY p.title""", (video_id,))]
    try:
        data["raw"] = json.loads(data.get("raw_json") or "{}")
    except json.JSONDecodeError:
        data["raw"] = {}
    return data


def mesh_file(conn: sqlite3.Connection, video_id: int) -> dict | None:
    """Файл-копия, пришедшая из mesh (провенанс source=mesh в format_json).

    Даёт карточке ровно то, что ей нужно увидеть: путь, хеш и подпись
    происхождения. Скачанный с площадки файл возвращает None - отзыв
    «несовпадение» относится только к mesh-копиям.
    """
    for row in conn.execute(
            "SELECT path, hash, missing, format_json FROM files "
            "WHERE video_id=? AND kind='video'", (video_id,)):
        try:
            meta = json.loads(row["format_json"] or "{}")
        except json.JSONDecodeError:
            continue
        if isinstance(meta, dict) and meta.get("source") == "mesh":
            return {"path": row["path"], "hash": row["hash"],
                    "missing": int(row["missing"] or 0), "meta": meta}
    return None


# --------------------------------------------------------------------------- #
#  Mesh: хранилище доверия устройствам (B0)
# --------------------------------------------------------------------------- #

TRUST_STATUSES = ("tofu", "verified", "revoked")


def _trust_key(pubkey) -> str:
    """Валидация ключа: 64 символа hex - иначе в таблицу не пишем."""
    key = str(pubkey or "").strip().lower()
    if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("ключ устройства - 64 символа hex "
                         "(отпечаток берите в карточке участника)")
    return key


def _trust_row(row) -> dict:
    data = dict(row)
    data["status"] = ("revoked" if data.get("revoked_at")
                      else "verified" if data.get("verified_at")
                      else "tofu")
    return data


def truststore_list(conn: sqlite3.Connection) -> list[dict]:
    """Все устройства: подтверждённые и живые первыми, отозванные - в конце.

    Пустой label не вылезает вверх - сортируем названия по nlow (юникод-
    регистронезависимо, как и весь остальной список).
    """
    rows = [dict(row) for row in conn.execute(
        "SELECT pubkey, label, verified_at, verified_via, revoked_at, "
        "created_at, last_addr FROM truststore "
        "ORDER BY revoked_at IS NOT NULL, label = '', nlow(label), pubkey")]
    return [_trust_row(row) for row in rows]


def truststore_get(conn: sqlite3.Connection, pubkey) -> dict | None:
    row = conn.execute("SELECT * FROM truststore WHERE pubkey=?",
                       (_trust_key(pubkey),)).fetchone()
    return _trust_row(row) if row else None


def truststore_add(conn: sqlite3.Connection, pubkey, *, label: str = "",
                   addr: str = "", via: str = "tofu") -> dict:
    """Запомнить устройство (первый контакт); свежий адрес - всегда.

    INSERT OR IGNORE: повторный контакт НЕ переписывает решения человека -
    подтверждение и отзыв живут до ручного изменения.
    """
    key = _trust_key(pubkey)
    if via not in ("tofu", "manual"):
        raise ValueError(f"неизвестный способ проверки: {via!r}")
    conn.execute(
        "INSERT OR IGNORE INTO truststore (pubkey, label, verified_via, "
        "created_at, last_addr) VALUES (?,?,?,?,?)",
        (key, str(label or ""), via, now_iso(), str(addr or "")))
    if addr:
        conn.execute("UPDATE truststore SET last_addr=? WHERE pubkey=?",
                     (str(addr), key))
    device = truststore_get(conn, key)
    assert device is not None            # строку только что завели
    return device


def truststore_verify(conn: sqlite3.Connection, pubkey,
                      label: str | None = None,
                      via: str = "manual") -> dict:
    """Человек подтвердил устройство - ключ становится verified.

    via: 'manual' (сверка отпечатка глазами) или 'sas' (сверка 12 слов,
    этап 1.1) - способ хранится, чтобы понимать, как подтвердили.
    """
    key = _trust_key(pubkey)
    if via not in ("manual", "sas"):
        raise ValueError(f"неизвестный способ подтверждения: {via!r}")
    if not conn.execute("SELECT 1 FROM truststore WHERE pubkey=?",
                        (key,)).fetchone():
        truststore_add(conn, key)
    if label is None:
        conn.execute("UPDATE truststore SET verified_at=?, "
                     "verified_via=?, revoked_at=NULL WHERE pubkey=?",
                     (now_iso(), via, key))
    else:
        conn.execute("UPDATE truststore SET verified_at=?, "
                     "verified_via=?, revoked_at=NULL, label=? "
                     "WHERE pubkey=?",
                     (now_iso(), via, str(label or "").strip()[:64], key))
    return truststore_get(conn, key)


def truststore_set_label(conn: sqlite3.Connection, pubkey,
                         label: str) -> dict:
    key = _trust_key(pubkey)
    if not conn.execute("SELECT 1 FROM truststore WHERE pubkey=?",
                        (key,)).fetchone():
        truststore_add(conn, key)
    conn.execute("UPDATE truststore SET label=? WHERE pubkey=?",
                 (str(label or "").strip()[:64], key))
    return truststore_get(conn, key)


def truststore_revoke(conn: sqlite3.Connection, pubkey) -> dict:
    """Отозвать доверие: манифесты и файлы этого ключа больше не принимаем."""
    key = _trust_key(pubkey)
    if not conn.execute("SELECT 1 FROM truststore WHERE pubkey=?",
                        (key,)).fetchone():
        truststore_add(conn, key)
    conn.execute("UPDATE truststore SET revoked_at=? WHERE pubkey=?",
                 (now_iso(), key))
    return truststore_get(conn, key)


def truststore_restore(conn: sqlite3.Connection, pubkey) -> dict:
    """Снять отзыв: устройство возвращается в TOFU (сверку повторит человек)."""
    key = _trust_key(pubkey)
    conn.execute("UPDATE truststore SET revoked_at=NULL, "
                 "verified_at=NULL, verified_via='tofu' WHERE pubkey=?",
                 (key,))
    device = truststore_get(conn, key)
    assert device is not None
    return device


def truststore_forget(conn: sqlite3.Connection, pubkey) -> bool:
    """Забыть устройство совсем (строка уходит; TOFU вернётся при новом
    контакте). Возвращает True, если строка была."""
    cursor = conn.execute("DELETE FROM truststore WHERE pubkey=?",
                          (_trust_key(pubkey),))
    return bool(cursor.rowcount)


def truststore_revoked(conn: sqlite3.Connection) -> set:
    """Множество отозванных ключей - горячий путь барьера в mesh.fetch."""
    return {row["pubkey"] for row in
            conn.execute("SELECT pubkey FROM truststore "
                         "WHERE revoked_at IS NOT NULL")}


def truststore_verified(conn: sqlite3.Connection) -> set:
    """Подтверждённые и не отозванные ключи - круг «друзей» (strict, 1.2).

    Только этот круг участвует в strict-режиме: манифесты/файлы от
    неподтверждённых устройств отбрасываются (см. mesh.fetch.restore).
    """
    return {row["pubkey"] for row in
            conn.execute("SELECT pubkey FROM truststore "
                         "WHERE verified_at IS NOT NULL "
                         "AND revoked_at IS NULL")}


def truststore_import_pins(conn: sqlite3.Connection, pins: dict) -> int:
    """Перенос TOFU-пинов «адрес -> ключ» в устройства (идемпотентно).

    mesh_pins.json живёт как транспортный кэш (адрес может меняться), но
    человеку нужен список устройств - завести его из уже запомненных
    пинов один раз и не трогать дальше: повторный импорт ничего не
    дублирует и не переписывает подтверждения/отзывы (INSERT OR IGNORE).
    """
    imported = 0
    for addr, key in dict(pins or {}).items():
        try:
            key = _trust_key(key)
        except ValueError:
            continue                        # мусор в файле не должен валить
        cursor = conn.execute(
            "INSERT OR IGNORE INTO truststore (pubkey, verified_via, "
            "created_at, last_addr) VALUES (?, 'tofu', ?, ?)",
            (key, now_iso(), str(addr or "")))
        imported += int(cursor.rowcount or 0)
    return imported


# --------------------------------------------------------------------------- #
#  Mesh: зеркало каталогов участников (B3, синхронизация индекса)
# --------------------------------------------------------------------------- #

def _snapshot_time(value) -> float | None:
    """Метка снимка числом; None - нет/битая (старые базы, ручные вызовы)."""
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    return stamp if stamp > 0 else None


def catalog_apply(conn: sqlite3.Connection, origin: str,
                  entries: list, addr: str = "",
                  generated_at=None) -> dict:
    """Применить подписанный снапшот участника: LWW + чистка ушедших.

    origin - ключ автора (его подпись уже проверена в mesh.client).
    Версия строки - updated_at САМОГО узла: чужие шкалы времени не
    сравниваются (иначе перевод часов одного ПК «побеждал» бы записи
    другого). Снимок авторитетен для своего origin: строк, которых в нём
    больше нет, в зеркале не остаётся - отдельные тамбстоуны не нужны.

    generated_at - метка снимка (catalog.build): снимок СТАРЕЕ уже
    применённого не трогает зеркало и возвращает stale=True. Иначе
    потерянный/повторный пакет удалял бы строки, которых в нём «ещё
    нет». Без метки (ручной вызов/старый путь) поведение прежнее.
    """
    origin = _trust_key(origin)
    now = now_iso()
    stamp = _snapshot_time(generated_at)
    if stamp is not None:
        mark = conn.execute(
            "SELECT generated_at FROM mesh_catalog_snapshots WHERE origin=?",
            (origin,)).fetchone()
        previous = _snapshot_time(mark["generated_at"]) if mark else None
        if previous is not None and stamp < previous:
            return {"origin": origin, "added": 0, "updated": 0,
                    "unchanged": 0, "removed": 0, "stale": True}
    added = updated = unchanged = 0
    seen: set[str] = set()
    for entry in entries or []:
        remote_id = str(entry.get("remote_id") or "")
        if not remote_id or remote_id in seen:
            continue
        seen.add(remote_id)
        duration = entry.get("duration_s")
        title = str(entry.get("title") or "")[:500]
        row = conn.execute(
            "SELECT updated_at FROM mesh_catalog WHERE origin=? "
            "AND remote_id=?", (origin, remote_id)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO mesh_catalog (origin, remote_id, title, "
                "duration_s, sha256, synced_at, updated_at, addr, "
                "fetched_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (origin, remote_id, title,
                 int(duration) if isinstance(duration, int) else None,
                 str(entry.get("sha256") or ""),
                 str(entry.get("synced_at") or ""),
                 str(entry.get("updated_at") or ""), str(addr or ""), now))
            added += 1
        elif str(entry.get("updated_at") or "") > str(row["updated_at"] or ""):
            conn.execute(
                "UPDATE mesh_catalog SET title=?, duration_s=?, sha256=?, "
                "synced_at=?, updated_at=?, addr=?, fetched_at=? "
                "WHERE origin=? AND remote_id=?",
                (title,
                 int(duration) if isinstance(duration, int) else None,
                 str(entry.get("sha256") or ""),
                 str(entry.get("synced_at") or ""),
                 str(entry.get("updated_at") or ""), str(addr or ""), now,
                 origin, remote_id))
            updated += 1
        else:
            # его же более старая версия - не качаем назад, но факт
            # «видели недавно» обновляем
            unchanged += 1
            conn.execute(
                "UPDATE mesh_catalog SET addr=?, fetched_at=? "
                "WHERE origin=? AND remote_id=?",
                (str(addr or ""), now, origin, remote_id))
    removed = 0
    if seen:
        # Сначала ушедшие, потом DELETE пачками: каталог участника -
        # десятки тысяч записей, и один NOT IN со всеми id упирается в
        # лимит ?-параметров SQLite. Пачки NOT IN нельзя - строка из
        # второй пачки не входит в первую и удалялась бы ею же.
        stale = [row["remote_id"] for row in conn.execute(
            "SELECT remote_id FROM mesh_catalog WHERE origin=?",
            (origin,)) if row["remote_id"] not in seen]
        for chunk in chunked(stale):
            marks = ",".join("?" * len(chunk))
            cursor = conn.execute(
                f"DELETE FROM mesh_catalog WHERE origin=? "
                f"AND remote_id IN ({marks})", (origin, *chunk))
            removed += int(cursor.rowcount or 0)
    else:
        cursor = conn.execute("DELETE FROM mesh_catalog WHERE origin=?",
                              (origin,))
        removed = int(cursor.rowcount or 0)
    if stamp is not None:
        conn.execute(
            "INSERT INTO mesh_catalog_snapshots "
            "(origin, generated_at, addr, fetched_at) VALUES (?,?,?,?) "
            "ON CONFLICT(origin) DO UPDATE SET "
            "generated_at=excluded.generated_at, addr=excluded.addr, "
            "fetched_at=excluded.fetched_at",
            (origin, str(generated_at), str(addr or ""), now))
    return {"origin": origin, "added": added, "updated": updated,
            "unchanged": unchanged, "removed": removed,
            "stale": False}


def catalog_list(conn: sqlite3.Connection, query: str = "",
                 limit: int = 200) -> list[dict]:
    """Зеркало для UI: автор (устройство/статус) и признак «есть у меня».

    Поиск - подстрока без регистра через nlow (кириллица: встроенный
    LIKE NOCASE её не понимает).
    """
    needle = str(query or "").strip()
    rows = conn.execute(
        """SELECT c.origin, c.remote_id, c.title, c.duration_s, c.sha256,
                  c.synced_at, c.updated_at, c.addr, c.fetched_at,
                  t.label, t.verified_at, t.revoked_at,
                  (SELECT COUNT(*) FROM videos v
                    WHERE v.remote_id = c.remote_id
                      AND v.platform <> 'local') AS own
             FROM mesh_catalog c
             LEFT JOIN truststore t ON t.pubkey = c.origin
            WHERE ? = '' OR instr(nlow(c.title), nlow(?)) > 0
               OR instr(nlow(c.remote_id), nlow(?)) > 0
            ORDER BY c.fetched_at DESC, c.title
            LIMIT ?""",
        (needle, needle, needle, int(limit)))
    return [dict(row) for row in rows]


def catalog_own(conn: sqlite3.Connection, remote_id: str) -> dict | None:
    """Наша строка по remote_id - восстановление идёт только по ней."""
    row = conn.execute(
        "SELECT id, title, status FROM videos WHERE remote_id=? "
        "AND platform <> 'local' ORDER BY id LIMIT 1",
        (str(remote_id),)).fetchone()
    return dict(row) if row else None


def catalog_origins(conn: sqlite3.Connection) -> list[dict]:
    """Откуда есть зеркала: ключ, число строк, устройство и его статус."""
    return [dict(row) for row in conn.execute(
        "SELECT c.origin, COUNT(*) AS entries, "
        "MAX(c.fetched_at) AS fetched_at, "
        "t.label, t.verified_at, t.revoked_at "
        "FROM mesh_catalog c LEFT JOIN truststore t ON t.pubkey = c.origin "
        "GROUP BY c.origin ORDER BY MAX(c.fetched_at) DESC")]


def catalog_clear(conn: sqlite3.Connection, origin: str) -> int:
    """Забыть зеркало участника; возвращает число удалённых строк.

    Водяной знак снимков уходит вместе с зеркалом: после «Забыть» старый
    снимок снова полноправен - иначе устройство не смогло бы наполнить
    зеркало заново, пока его generated_at не перегонит забытый.
    """
    key = _trust_key(origin)
    cursor = conn.execute("DELETE FROM mesh_catalog WHERE origin=?", (key,))
    conn.execute("DELETE FROM mesh_catalog_snapshots WHERE origin=?", (key,))
    return int(cursor.rowcount or 0)


# --------------------------------------------------------------------------- #
#  1.3/1.4: адресная книга и здоровье устройств
# --------------------------------------------------------------------------- #

PEER_ADDR_KEEP = 20           # сколько адресов помним на устройство


def peer_addr_add(conn: sqlite3.Connection, pubkey, addr: str,
                  source: str = "probe") -> None:
    """Запомнить адрес устройства (источник + время); история растёт.

    Лимит PEER_ADDR_KEEP на устройство: старые адреса вытесняются -
    книга про «где_device_был недавно», не архив.
    """
    key = _trust_key(pubkey)
    addr = str(addr or "").strip()
    if not addr:
        return
    conn.execute(
        "INSERT INTO peer_addrs (pubkey, addr, source, last_seen) "
        "VALUES (?,?,?,?) ON CONFLICT(pubkey, addr) DO UPDATE SET "
        "last_seen=excluded.last_seen, source=excluded.source",
        (key, addr, str(source or "probe"), now_iso()))
    conn.execute(
        "DELETE FROM peer_addrs WHERE pubkey=? AND addr NOT IN "
        "(SELECT addr FROM peer_addrs WHERE pubkey=? "
        " ORDER BY last_seen DESC LIMIT ?)", (key, key, PEER_ADDR_KEEP))


def peer_addr_list(conn: sqlite3.Connection, pubkey,
                   limit: int = 5) -> list[dict]:
    """Свежие адреса устройства (последний первым) - кандидаты редиала."""
    return [dict(row) for row in conn.execute(
        "SELECT addr, source, last_seen FROM peer_addrs WHERE pubkey=? "
        "ORDER BY last_seen DESC, rowid DESC LIMIT ?",
        (_trust_key(pubkey), int(limit)))]


def peer_health_set(conn: sqlite3.Connection, pubkey, status: str,
                    detail: str = "") -> dict:
    """Сохранить статус тихого probe (alive|dead) и вернуть старый.

    Возвращает {"was": ...} - вызывающий логирует СМЕНУ статуса (не
    каждый проб:5 мин * N устройств = спам в журнал).
    """
    key = _trust_key(pubkey)
    row = conn.execute("SELECT status FROM peer_health WHERE pubkey=?",
                       (key,)).fetchone()
    conn.execute(
        "INSERT INTO peer_health (pubkey, status, detail, checked_at) "
        "VALUES (?,?,?,?) ON CONFLICT(pubkey) DO UPDATE SET "
        "status=excluded.status, detail=excluded.detail, "
        "checked_at=excluded.checked_at",
        (key, str(status), str(detail or ""), now_iso()))
    return {"was": row["status"] if row else None}


def peer_health(conn: sqlite3.Connection) -> dict:
    """Снимок здоровья: {pubkey: {status, detail, checked_at}}."""
    return {row["pubkey"]: {"status": row["status"],
                            "detail": row["detail"],
                            "checked_at": row["checked_at"]}
            for row in conn.execute(
                "SELECT pubkey, status, detail, checked_at FROM peer_health")}


def queue_rows(conn: sqlite3.Connection) -> list[dict]:
    """Очередь загрузки: ожидающие, качающиеся и упавшие - в порядке постановки.

    Возвращает и last_error: причина падения должна быть видна в списке,
    а не только в журнале - иначе «ошибка» ничего не объясняет.
    """
    rows = [dict(row) for row in conn.execute(
        """SELECT id, key, title, status, updated_at, last_error
             FROM videos
            WHERE status IN ('queued','downloading','failed')
            ORDER BY CASE status WHEN 'downloading' THEN 0 WHEN 'queued' THEN 1
                                 ELSE 2 END,
                     updated_at""")]
    for row in rows:
        row["status_label"] = STATUS_LABELS.get(row["status"], row["status"])
    return rows


def runs(conn: sqlite3.Connection, limit: int = 30) -> list[dict]:
    """Журнал запусков (последние N)."""
    out = []
    for row in conn.execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (int(limit),)):
        item = dict(row)
        try:
            item["stats"] = json.loads(item.get("stats_json") or "{}")
        except json.JSONDecodeError:
            item["stats"] = {}
        item.pop("stats_json", None)
        out.append(item)
    return out


def sources(conn: sqlite3.Connection) -> list[dict]:
    """Источники для вкладки «Синхронизация»: счётчики по каждому плейлисту.

    Плюс назначение (storage_id/storage_label): что выбрано «куда качать»,
    чтобы было видно, куда уйдёт режим «Полная». Пустое - честное
    «по умолчанию» (resolve_target допьёт глобальное хранилище).
    """
    rows = conn.execute(
        """SELECT p.id, p.title, p.kind, p.sync_mode, p.url, p.last_synced_at,
                  p.item_count, p.remote_id, p.storage_id, p.account_id,
                  s.label AS storage_label,
                  SUM(CASE WHEN pi.removed_at IS NULL THEN 1 ELSE 0 END) total,
                  SUM(CASE WHEN pi.removed_at IS NULL AND v.status='downloaded'
                           THEN 1 ELSE 0 END) downloaded,
                  SUM(CASE WHEN pi.removed_at IS NULL AND v.status IN ('known','queued')
                           THEN 1 ELSE 0 END) pending
             FROM playlists p
             LEFT JOIN storages s ON s.id = p.storage_id
             LEFT JOIN playlist_items pi ON pi.playlist_id=p.id
             LEFT JOIN videos v ON v.id=pi.video_id
            GROUP BY p.id
            ORDER BY p.last_synced_at DESC NULLS LAST""").fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["kind_label"] = KIND_LABELS.get(item["kind"], item["kind"])
        out.append(item)
    return out


def find_duplicates(conn, limit: int = 200) -> list[dict]:
    """Группы видео, у которых на диске больше одной живой копии.

    «Дубль» - производное состояние (у видео 2+ файлов kind='video'),
    поэтому отдельной колонки не нужно: вопрос решается на месте - какую
    копию оставить.
    """
    groups = []
    rows = conn.execute(
        """SELECT v.id AS video_id, v.key, v.title,
                  COUNT(*) AS copies, SUM(COALESCE(f.size,0)) AS bytes
             FROM videos v JOIN files f ON f.video_id = v.id
            WHERE f.kind='video' AND f.missing=0
            GROUP BY v.id HAVING COUNT(*) > 1
            ORDER BY bytes DESC LIMIT ?""", (int(limit),)).fetchall()
    for row in rows:
        files = [dict(item) for item in conn.execute(
            """SELECT f.id, f.path, f.size, f.mtime, s.label AS storage,
                      s.available, s.status AS storage_status
                 FROM files f LEFT JOIN storages s ON s.id = f.storage_id
                WHERE f.video_id=? AND f.kind='video' AND f.missing=0
                ORDER BY f.id""", (row["video_id"],))]
        groups.append({"video_id": row["video_id"], "key": row["key"],
                       "title": row["title"], "copies": row["copies"],
                       "bytes": row["bytes"], "files": files})
    return groups


def _aux_stem(path: str) -> str:
    """Стем файла с учётом составного суффикса сайдкара.

    `Path('x.post.json').with_suffix('')` даёт 'x.post' - а сайдкар лежит
    как 'x.post.json' рядом с 'x.mp4'. Сравнивать стемы надо по-настоящему,
    иначе сайдкар уцелевает и становится сиротой после удаления копии.
    """
    target = Path(path)
    name = target.name
    if name.lower().endswith(SIDECAR_SUFFIX):
        name = name[:-len(SIDECAR_SUFFIX)]
    else:
        name = target.stem
    return str(target.parent / name).lower()


def delete_file_cascade(conn, file_id: int) -> dict:
    """Удалить файл с диска вместе с его строкой (и сайдкаром рядом).

    Порядок намеренный: сначала диск, потом базу. Если файл снять не
    удалось (занят, нет прав) - строка остаётся, и индекс не рассказывает
    неправду о том, чего на диске больше нет.
    """
    row = conn.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    if not row:
        return {"error": "Файл не найден"}
    path = row["path"]

    siblings = []
    if row["kind"] == "video":
        # Сайдкар/субтитры/обложка лежат рядом с тем же stem: после
        # удаления копии они становятся сиротами.
        stem = _aux_stem(path)
        siblings = [dict(s) for s in conn.execute(
            """SELECT id, path FROM files
                WHERE video_id=? AND kind<>'video' AND missing=0""",
            (row["video_id"],))
            if _aux_stem(s["path"]) == stem]

    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as exc:
        return {"error": f"Не удалось удалить {path}: {exc}"}

    removed = [path]
    with conn:
        for sibling in siblings:
            try:
                if os.path.exists(sibling["path"]):
                    os.remove(sibling["path"])
                removed.append(sibling["path"])
            except OSError:
                continue  # файл занят - строку оставляем, её поймает скан
            conn.execute("DELETE FROM files WHERE id=?", (sibling["id"],))
        conn.execute("DELETE FROM files WHERE id=?", (file_id,))
        # Если это была последняя живая копия - честно отмечаем пропажу.
        left = conn.execute(
            "SELECT COUNT(*) n FROM files WHERE video_id=? AND kind='video' "
            "AND missing=0", (row["video_id"],)).fetchone()["n"]
        if not left:
            conn.execute(
                "UPDATE videos SET status='missing', updated_at=? WHERE id=?",
                (now_iso(), row["video_id"]))
    return {"ok": True, "removed": removed, "video_id": row["video_id"]}


def resolve_duplicates(conn, video_id: int, keep_file_id: int) -> dict:
    """Оставить одну копию: удалить с диска все остальные файлы видео.

    Работает и для «возможного переезда»: там оставляем новый файл, а
    строку старого (в недоступном хранилище) убираем - если старая копия
    однажды вернётся, скан найдёт её снова и снова предложит выбор.
    """
    keep = conn.execute(
        "SELECT * FROM files WHERE id=? AND video_id=? AND kind='video'",
        (keep_file_id, video_id)).fetchone()
    if not keep:
        return {"error": "Не выбран файл, который оставить"}

    others = conn.execute(
        "SELECT id, path FROM files WHERE video_id=? AND kind='video' "
        "AND id<>? AND missing=0", (video_id, keep_file_id)).fetchall()
    errors = []
    removed = []
    for other in others:
        result = delete_file_cascade(conn, other["id"])
        if result.get("error"):
            errors.append(result["error"])
        else:
            removed.extend(result.get("removed") or [])
    title = conn.execute("SELECT title FROM videos WHERE id=?",
                         (video_id,)).fetchone()
    return {"ok": not errors, "removed": removed, "errors": errors,
            "kept": keep["path"],
            "title": title["title"] if title else None}


def rebind_file(conn, file_id: int, video_id: int) -> dict:
    """Привязать файл к другой записи вручную (остаток, который не опознался).

    Локальное видео, оставшееся без файлов, удаляется: знать о нём больше
    нечего.
    """
    file_row = conn.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    if not file_row:
        return {"error": "Файл не найден"}
    target = conn.execute("SELECT id, title FROM videos WHERE id=?",
                          (video_id,)).fetchone()
    if not target:
        return {"error": "Видео не найдено"}
    old_video = file_row["video_id"]
    if old_video == video_id:
        return {"error": "Файл уже привязан к этому видео"}

    with conn:
        conn.execute("UPDATE files SET video_id=? WHERE id=?", (video_id, file_id))
        if file_row["kind"] == "video":
            conn.execute(
                """UPDATE videos SET status='downloaded', updated_at=?
                   WHERE id=? AND status IN ('known','queued','downloading',
                                             'failed','missing','detached')""",
                (now_iso(), video_id))
        left = conn.execute(
            "SELECT COUNT(*) n FROM files WHERE video_id=?", (old_video,)).fetchone()["n"]
        if not left:
            old = conn.execute("SELECT platform FROM videos WHERE id=?",
                               (old_video,)).fetchone()
            if old and old["platform"] == "local":
                conn.execute("DELETE FROM videos WHERE id=?", (old_video,))
    return {"ok": True, "title": target["title"]}


def next_queued(conn: sqlite3.Connection) -> dict | None:
    """Следующее к скачиванию - в порядке постановки в очередь.

    Возвращает только то, что нужно загрузчику, чтобы строка не тащила
    за собой мегабайты raw_json в каждый воркер.
    """
    row = conn.execute(
        """SELECT id, key, platform, remote_id, title, webpage_url, status,
                  target_storage_id, channel_id, last_error
             FROM videos WHERE status='queued'
            ORDER BY updated_at, id LIMIT 1""").fetchone()
    return dict(row) if row else None


def retry_failed(conn: sqlite3.Connection) -> int:
    """Упавшие -> в очередь (strayed-статусы не трогаем)."""
    cur = conn.execute(
        "UPDATE videos SET status='queued', updated_at=? WHERE status='failed'",
        (now_iso(),))
    return int(cur.rowcount)


def playlist_pending(conn: sqlite3.Connection, playlist_id: int,
                     limit: int = 300) -> tuple[int, list[dict]]:
    """Плейлист -> (сколько ждёт загрузки, первые N строк для пикера).

    Пикер (режим «Частичная») выбирает контент руками, поэтому ему нужны
    названия и длительность - по ним и принято выбирать.
    """
    where = ("""pi.playlist_id=? AND pi.removed_at IS NULL
                AND v.status IN ('known','failed')""")
    total = conn.execute(
        f"""SELECT COUNT(*) n FROM playlist_items pi
              JOIN videos v ON v.id=pi.video_id WHERE {where}""",
        (playlist_id,)).fetchone()["n"]
    rows = [dict(row) for row in conn.execute(
        f"""SELECT v.id, v.key, v.title, v.duration_s, v.uploaded_at, v.status
              FROM playlist_items pi JOIN videos v ON v.id=pi.video_id
             WHERE {where} ORDER BY pi.position LIMIT ?""",
        (playlist_id, int(limit)))]
    return int(total), rows


def enqueue_playlist(conn: sqlite3.Connection, playlist_id: int,
                     storage_id: str | None = None) -> int:
    """Поставить в очередь всё ожидающее в плейлисте (режим «Полная»)."""
    rows = conn.execute(
        """SELECT v.id FROM playlist_items pi JOIN videos v ON v.id=pi.video_id
            WHERE pi.playlist_id=? AND pi.removed_at IS NULL
              AND v.status IN ('known','failed')""",
        (playlist_id,)).fetchall()
    return enqueue(conn, [row["id"] for row in rows], storage_id=storage_id)


def video_id_by_key(conn: sqlite3.Connection, key: str) -> int | None:
    row = conn.execute("SELECT id FROM videos WHERE key=?", (key,)).fetchone()
    return int(row["id"]) if row else None


def video_account_id(conn: sqlite3.Connection, video_id: int) -> str | None:
    """Аккаунт Google видео - через его плейлист (как resolve_target).

    У видео может быть несколько плейлистов - берём первый привязанный
    аккаунт по порядку связей (честнее, чем «любой»).
    """
    row = conn.execute(
        """SELECT p.account_id FROM playlist_items pi
             JOIN playlists p ON p.id = pi.playlist_id
            WHERE pi.video_id=? AND p.account_id IS NOT NULL
            ORDER BY pi.id LIMIT 1""", (int(video_id),)).fetchone()
    return row["account_id"] if row else None


def insert_local_video(conn: sqlite3.Connection, *, title: str, path: str,
                       size: int | None, mtime: float | None,
                       digest: str | None,
                       storages_list: list[dict] | None = None,
                       media_kind: str = "video",
                       duration_s: int | None = None,
                       format_json: str | None = None) -> int:
    """Файл, у которого не нашлось площадочного ID: строка platform='local'.

    Такие записи - честный «импорт из проводника»: они участвуют в
    библиотеке, но не синхронизируются (место занято, автор неизвестен).
    Хеш содержимого - единственная связь, по которой скан later
    перепривяжет файл, если он той же самый встал под новый путь.

    media_kind (E0): 'audio' для аудио-файла (mp3/m4a/opus...); новые
    значения проверяются по MEDIA_KINDS, прочее - 'video'. Существующую
    строку (файл переехал под новый путь) функция НЕ правит: тип
    строки остаётся тем, что решил скан или человек.
    duration_s - длительность из probe аудио-файла (NULL без ffprobe);
    format_json - метки аудио в строке files.
    """
    if media_kind not in MEDIA_KINDS:
        media_kind = "video"
    key = local_key(path)
    now = now_iso()
    row = conn.execute("SELECT id FROM videos WHERE key=?", (key,)).fetchone()
    if row:
        vid = int(row["id"])
    else:
        cur = conn.execute(
            """INSERT INTO videos (key, platform, remote_id, title, uploaded_at,
                                   origin, status, first_seen_at, updated_at,
                                   webpage_url, duration_s, media_kind)
               VALUES (?,?,?,?,?,?,?,?,?,NULL,?,?)""",
            (key, "local", key.split(":", 1)[1], title, None,
             "path", "downloaded", now, now, duration_s, media_kind))
        vid = int(cur.lastrowid)
    record_file(conn, vid, path, "video", size=size, mtime=mtime, digest=digest,
                format_json=format_json, storages_list=storages_list)
    return vid


# --------------------------------------------------------------------------- #
#  E0 (аудио): тип дорожки строки. Блок добавлен этапом E0 - см. db.v12.
# --------------------------------------------------------------------------- #

def set_media_kind(conn: sqlite3.Connection, video_id: int,
                   kind: str) -> int:
    """Явно поставить тип строки: 'video'|'audio' (миграция v12, E0).

    Только явное действие: скан ставит 'audio' НОВой строке аудио-файла,
    человек - из карточки. Существующую видео-строку скан не переключает
    (у неё могла лежать и видекопия). updated_at НЕ трактуем: очередь
    сортируется по нему, смена типа не должна менять порядок загрузки.
    """
    if kind not in MEDIA_KINDS:
        raise ValueError(f"неизвестный тип дорожки {kind!r}")
    cur = conn.execute("UPDATE videos SET media_kind=? WHERE id=?",
                       (kind, int(video_id)))
    return int(cur.rowcount)


# --------------------------------------------------------------------------- #
#  Субтитры (S2): задания ASR/перевода и их кэш.
# --------------------------------------------------------------------------- #

# Активные и итоговые статусы задания: итог - всё, что не ждёт и не идёт.
JOB_ACTIVE = ("queued", "running")
JOB_FINISHED = tuple(status for status in JOB_STATUSES
                     if status not in JOB_ACTIVE)
# Итоги, при которых строку можно переиспользовать под новый запуск:
# done - это готовый кэш, его повторный запрос возвращает как есть.
JOB_RETRYABLE = ("failed", "cancelled", "skipped")


def _job_source_lang(value) -> str:
    """source_lang для UNIQUE-ключа: None -> ''.

    SQLite считает NULL-ы в UNIQUE разными, поэтому «язык не задан» надо
    хранить пустой строкой - иначе одно и то же ASR-задание вставилось бы
    дважды, и идемпотентность держалась бы только на предварительном чтении.
    """
    return str(value or "").strip()


def job_create(conn: sqlite3.Connection, video_id: int, *, kind: str,
               lang: str, engine: str, engine_version: str,
               settings_hash: str, source_hash: str,
               source_lang: str | None = None,
               source_file_id: int | None = None) -> dict:
    """Задание субтитров: вернуть готовое/идущее или поставить в очередь.

    Ключ идемпотентности - UNIQUE таблицы (исходник + вид + язык + движок
    с версией + настройки): повторный запрос той же работы не плодит строк
    и версий.

      * queued/running/done - возвращаются как есть: работа уже стоит,
        идёт или сделана;
      * failed/cancelled/skipped - строка переиспользуется: снова queued,
        error очищен, video_id и source_file_id освежены (запрос мог
        прийти от другой копии того же исходника);
      * строки нет - создаётся новая.

    Возвращает строку задания целиком; статус говорит вызывающему, надо
    ли запускать работу (queued), ждать (running) или брать кэш (done).
    """
    if kind not in JOB_KINDS:
        raise ValueError(f"неизвестный вид задания {kind!r}")
    source_lang = _job_source_lang(source_lang)
    key = (source_hash, kind, str(lang), source_lang, engine,
           engine_version, settings_hash)
    now = now_iso()
    row = conn.execute(
        """SELECT * FROM subtitle_jobs
            WHERE source_hash=? AND kind=? AND lang=? AND source_lang=?
              AND engine=? AND engine_version=? AND settings_hash=?""",
        key).fetchone()
    if row:
        if row["status"] not in JOB_RETRYABLE:
            return dict(row)
        conn.execute(
            """UPDATE subtitle_jobs
                  SET status='queued', error=NULL, video_id=?,
                      source_file_id=?, updated_at=?
                WHERE id=?""",
            (int(video_id), source_file_id, now, row["id"]))
        row = conn.execute("SELECT * FROM subtitle_jobs WHERE id=?",
                           (row["id"],)).fetchone()
        return dict(row)
    cur = conn.execute(
        """INSERT INTO subtitle_jobs
               (video_id, source_file_id, kind, lang, source_lang, engine,
                engine_version, settings_hash, source_hash, status,
                created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,'queued',?,?)""",
        (int(video_id), source_file_id, kind, str(lang), source_lang, engine,
         engine_version, settings_hash, source_hash, now, now))
    row = conn.execute("SELECT * FROM subtitle_jobs WHERE id=?",
                       (cur.lastrowid,)).fetchone()
    return dict(row)


def job_next(conn: sqlite3.Connection) -> dict | None:
    """Взять очередное задание: самое старое queued -> running.

    Захват условный: если между SELECT и UPDATE работу забрал другой
    поток, rowcount=0 и вернётся None - воркер просто попробует снова.
    Воркер субтитров один, так что это страховка, а не гонка на каждом шаге.
    """
    row = conn.execute(
        """SELECT * FROM subtitle_jobs WHERE status='queued'
            ORDER BY id LIMIT 1""").fetchone()
    if not row:
        return None
    cur = conn.execute(
        "UPDATE subtitle_jobs SET status='running', updated_at=? "
        "WHERE id=? AND status='queued'", (now_iso(), row["id"]))
    if not cur.rowcount:
        return None
    row = conn.execute("SELECT * FROM subtitle_jobs WHERE id=?",
                       (row["id"],)).fetchone()
    return dict(row)


def job_finish(conn: sqlite3.Connection, job_id: int, status: str, *,
               output_file_id: int | None = None,
               error: str | None = None) -> dict | None:
    """Завершить задание: done/failed/cancelled/skipped + файл/причина.

    output_file_id - готовый сайдкар (для done), error - причина отказа
    (обрезается, как videos.last_error: список заданий не должен раздуваться
    от трассировки на килобайты).
    """
    if status not in JOB_FINISHED:
        raise ValueError(f"неизвестный итог задания {status!r}")
    text = (str(error).strip()[:500] if error else None) or None
    conn.execute(
        """UPDATE subtitle_jobs
              SET status=?, output_file_id=?, error=?, updated_at=?
            WHERE id=?""",
        (status, output_file_id, text, now_iso(), int(job_id)))
    row = conn.execute("SELECT * FROM subtitle_jobs WHERE id=?",
                       (int(job_id),)).fetchone()
    return dict(row) if row else None


def job_find_cache(conn: sqlite3.Connection, *, kind: str, lang: str,
                   engine: str, engine_version: str,
                   settings_hash: str, source_hash: str,
                   source_lang: str | None = None) -> dict | None:
    """Готовая работа с живым результатом: done И выходной файл на месте.

    done в базе мало: выход могли удалить с диска руками или скан пометил
    его missing - тогда кэш не отдаём, работу надо повторить. Возвращает
    строку задания плюс output_path/output_size выходного файла.
    """
    row = conn.execute(
        """SELECT j.*, f.path AS output_path, f.size AS output_size
             FROM subtitle_jobs j
             JOIN files f ON f.id = j.output_file_id
            WHERE j.source_hash=? AND j.kind=? AND j.lang=?
              AND j.source_lang=? AND j.engine=? AND j.engine_version=?
              AND j.settings_hash=? AND j.status='done' AND f.missing=0
            ORDER BY j.id DESC LIMIT 1""",
        (source_hash, kind, str(lang), _job_source_lang(source_lang),
         engine, engine_version, settings_hash)).fetchone()
    if not row:
        return None
    # missing=0 - флаг скана; между сканами файл могли удалить руками.
    if not row["output_path"] or not os.path.exists(row["output_path"]):
        return None
    return dict(row)


def jobs_gc(conn: sqlite3.Connection, keep: int = 2) -> int:
    """Удалить старые версии заданий, оставив по `keep` новейших на дорожку.

    Настройку keep передаёт вызывающий: repo не читает схему настроек.
    Группа версий - (video_id, kind, lang, source_lang): новый исходник,
    движок или настройки создают новую строку, а старая уже никогда не
    станет попаданием кэша. queued/running не трогаются никогда: это
    запланированная или идущая работа. Выходные файлы не удаляются - их
    судьба решается правилами files, а не историей заданий.

    Возвращает число удалённых строк.
    """
    keep = max(0, int(keep))
    rows = conn.execute(
        """SELECT id, video_id, kind, lang, source_lang, status
             FROM subtitle_jobs ORDER BY id DESC""").fetchall()
    newest: dict[tuple, list[int]] = {}
    survivors: set[int] = set()
    for row in rows:
        if row["status"] in JOB_ACTIVE:
            survivors.add(row["id"])
            continue
        key = (row["video_id"], row["kind"], row["lang"],
               row["source_lang"] or "")
        bucket = newest.setdefault(key, [])
        if len(bucket) < keep:
            bucket.append(row["id"])
    for bucket in newest.values():
        survivors.update(bucket)
    stale = [row["id"] for row in rows if row["id"] not in survivors]
    for chunk in chunked(stale):
        marks = ",".join("?" * len(chunk))
        conn.execute(f"DELETE FROM subtitle_jobs WHERE id IN ({marks})", chunk)
    return len(stale)


def job_for_video(conn: sqlite3.Connection, video_id: int) -> list[dict]:
    """Задания видео от старых к новым, с путём готового результата."""
    return [dict(row) for row in conn.execute(
        """SELECT j.*, f.path AS output_path
             FROM subtitle_jobs j
             LEFT JOIN files f ON f.id = j.output_file_id
            WHERE j.video_id=? ORDER BY j.id""", (int(video_id),))]
