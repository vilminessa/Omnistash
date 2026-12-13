"""Миграция v1 -> v2: хранилища и перестройка таблицы videos.

Главная опасность этого шага - DROP TABLE videos при включённых внешних
ключах: SQLite делает неявный DELETE FROM, а files/playlist_items висят на
CASCADE - индекс мог бы исчезнуть целиком. Тесты ниже проверяют именно это,
плюс идемпотентность повторного прогона и работоспособность FTS после
перестройки.
"""

import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import avatars
from app import db as db_mod
from app import repo


class MigrationCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.conn = sqlite3.connect(Path(self._tmp.name) / "old.db")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        db_mod._migrate_v1(self.conn)          # база «старой» версии
        self._seed()

    def tearDown(self):
        self.conn.close()

    def _seed(self):
        conn = self.conn
        conn.execute(
            "INSERT INTO channels (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('youtube','UCseed','Автор','t','t')")
        conn.execute(
            """INSERT INTO videos (key, platform, remote_id, channel_id, title,
                                   status, first_seen_at, updated_at)
               VALUES ('youtube:vid000000001','youtube','vid000000001',1,
                       'Докачанное видео','downloaded','t','t')""")
        conn.execute(
            "INSERT INTO playlists (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('youtube','PLseed','Плейлист','t','t')")
        conn.execute(
            "INSERT INTO playlist_items (playlist_id, video_id, position, "
            "added_at) VALUES (1,1,1,'t')")
        # Файл лежит под корнем, которого в настройках ещё нет: бэкфилл
        # storage_id делает bootstrap, здесь важна сама строка.
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) "
            "VALUES (1,'video','D:\\\\lib\\\\video.mp4',1000)")
        conn.commit()

    def migrate(self):
        db_mod._migrate_v2(self.conn)

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) n FROM {table}").fetchone()["n"]


class TestSchema(MigrationCase):
    def test_storages_and_columns_appear(self):
        self.migrate()
        self.assertTrue(db_mod._table_exists(self.conn, "storages"))
        self.assertIn("storage_id", db_mod._columns(self.conn, "files"))
        self.assertIn("rel_path", db_mod._columns(self.conn, "files"))
        self.assertIn("detached_from", db_mod._columns(self.conn, "videos"))
        self.assertIn("target_storage_id", db_mod._columns(self.conn, "videos"))
        self.assertIn("last_error", db_mod._columns(self.conn, "videos"))
        self.assertIn("storage_id", db_mod._columns(self.conn, "channels"))
        self.assertIn("storage_id", db_mod._columns(self.conn, "playlists"))

    def test_data_survives_rebuild(self):
        self.migrate()
        video = self.conn.execute("SELECT * FROM videos").fetchone()
        self.assertEqual(video["title"], "Докачанное видео")
        self.assertEqual(video["status"], "downloaded")
        self.assertEqual(video["key"], "youtube:vid000000001")
        # Связи живы: главный страх - CASCADE при DROP TABLE.
        self.assertEqual(self.count("files"), 1, "files уничтожены при DROP")
        self.assertEqual(self.count("playlist_items"), 1)
        self.assertEqual(self.count("channels"), 1)
        self.assertEqual(self.count("playlists"), 1)

    def test_detached_status_accepted_after_rebuild(self):
        self.migrate()
        # Параметры вместо литералов: обратные слэши в SQL-строке - ловушка.
        self.conn.execute(
            "UPDATE videos SET status='detached', detached_from=? WHERE id=1",
            ("D:\\lib",))
        row = self.conn.execute(
            "SELECT status, detached_from FROM videos WHERE id=1").fetchone()
        self.assertEqual(row["status"], "detached")
        self.assertEqual(row["detached_from"], "D:\\lib")

    def test_unknown_status_still_rejected(self):
        self.migrate()
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE videos SET status='прочерк' WHERE id=1")

    def test_fts_works_after_rebuild(self):
        self.migrate()
        # Старая строка должна найтись в индексе (он пережил перестройку)...
        found = self.conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'докачанное'"
        ).fetchall()
        self.assertTrue(found, "FTS потерял существующие строки")
        # ...а новые триггеры должны работать: без них правка не попадёт в индекс.
        self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES ('youtube:vid000000002',"
            "'youtube','vid000000002','Свежая строка','known','t','t')")
        self.conn.execute(
            "UPDATE videos SET title='Совсем другое' WHERE remote_id='vid000000002'")
        fresh = self.conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'совсем'"
        ).fetchall()
        self.assertTrue(fresh, "триггер FTS после перестройки не работает")
        # И удаление из videos не должно оставлять призрака в FTS.
        self.conn.execute("DELETE FROM videos WHERE remote_id='vid000000002'")
        ghost = self.conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'совсем'"
        ).fetchall()
        self.assertFalse(ghost, "FTS не удалил строку")

    def test_indexes_recreated(self):
        self.migrate()
        names = {row["name"] for row in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        for index in ("videos_channel_idx", "videos_status_idx",
                      "videos_title_idx", "videos_date_idx"):
            self.assertIn(index, names)


class TestIdempotency(MigrationCase):
    def test_second_run_is_safe(self):
        self.migrate()
        db_mod._migrate_v2(self.conn)      # обрыв + повтор
        self.assertEqual(self.count("videos"), 1)
        self.assertEqual(self.count("files"), 1)

    def test_partial_rebuild_is_picked_up(self):
        """Обрыв между DROP videos и RENAME videos_v2 -> повтор доделывает."""
        # Воспроизводим ровно то промежуточное состояние: копия готова,
        # оригинала уже нет (FK выключены - иначе каскад бы всё снёс).
        self.conn.execute("PRAGMA foreign_keys=OFF")
        self.conn.execute("DROP TABLE IF EXISTS videos_v2")
        self.conn.executescript(db_mod._VIDEOS_V2)
        marks = ", ".join(db_mod._VIDEOS_V1_COLUMNS)
        self.conn.execute(
            f"INSERT INTO videos_v2 ({marks}) SELECT {marks} FROM videos")
        self.conn.execute("DROP TABLE videos")
        self.conn.execute("PRAGMA foreign_keys=ON")

        db_mod._migrate_v2(self.conn)
        self.assertTrue(db_mod._table_exists(self.conn, "videos"))
        self.assertFalse(db_mod._table_exists(self.conn, "videos_v2"))
        self.assertEqual(self.count("videos"), 1)
        self.assertEqual(self.conn.execute(
            "SELECT title FROM videos").fetchone()["title"],
            "Докачанное видео")
        # Файлы пережили и это испытание (были при DROP с выключенными FK).
        self.assertEqual(self.count("files"), 1)

    def test_add_column_twice_is_safe(self):
        # _add_column должна молча пропускать существующую колонку.
        self.migrate()
        db_mod._add_column(self.conn, "files", "storage_id TEXT")
        self.assertIn("storage_id", db_mod._columns(self.conn, "files"))


class TestAccountColumnV3(unittest.TestCase):
    """Миграция v3: playlists.account_id на базе, уже стоявшей на v2.

    Ловушка, которую ловим: правка _migrate_v2 задним числом НЕ сработала
    бы - существующие базы имеют user_version=2 и старый шаг не выполняют,
    а sources() уже читает колонку.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v2.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        db_mod._migrate_v1(conn)
        db_mod._migrate_v2(conn)
        conn.execute("PRAGMA user_version = 2")
        conn.execute(
            "INSERT INTO playlists (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('youtube','PLv2','Плейлист','t','t')")
        conn.commit()
        conn.close()

    def test_v3_adds_account_column_and_keeps_data(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        sql = database.conn.execute(
            "SELECT sql FROM sqlite_master WHERE name='playlists'"
        ).fetchone()["sql"]
        self.assertIn("account_id", sql, "колонка аккаунта должна появиться")
        # База поехала дальше: v4 (счётчики площадки), v5 (стоп-лист mesh),
        # v6 (доверие), v7 (каталоги), v8 (адреса), v9 (видео-источники),
        # v12 (тип дорожки) - итог считаем по списку миграций.
        self.assertEqual(
            int(database.conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))
        row = database.conn.execute("SELECT remote_id FROM playlists").fetchone()
        self.assertEqual(row["remote_id"], "PLv2", "данные должны пережить")

    def test_v4_adds_metric_columns(self):
        # Счётчики «на момент синка» и время самого синка - колонки v4.
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        sql = database.conn.execute(
            "SELECT sql FROM sqlite_master WHERE name='videos'"
        ).fetchone()["sql"]
        for column in ("like_count", "comment_count", "synced_at"):
            self.assertIn(column, sql, f"колонка {column} должна появиться")

    def test_second_run_is_idempotent(self):
        db_mod.Database(self.path).close()
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        self.assertEqual(
            int(database.conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))
        count = database.conn.execute(
            "SELECT COUNT(*) n FROM playlists").fetchone()["n"]
        self.assertEqual(count, 1, "повторный запуск не должен дублировать")


class TestAudioIndexV13(unittest.TestCase):
    """Миграция v13: частичный индекс аудио вместо индекса по колонке из двух значений.

    Проверка не про «индекс есть», а про то, что старый индекс по media_kind
    уходит: он почти размером с таблицу и планнером не выбирается, а частичный
    индекс содержит только строки audio.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v12.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        for step in db_mod.MIGRATIONS[:12]:       # база до шага v13
            step(conn)
        conn.execute("PRAGMA user_version = 12")
        for key, remote, title, kind in (("youtube:vid1", "vid1", "видео", "video"),
                                         ("youtube:aud1", "aud1", "трек", "audio"),
                                         ("youtube:aud2", "aud2", "трек 2", "audio")):
            conn.execute(
                """INSERT INTO videos (key, platform, remote_id, title,
                                       media_kind, first_seen_at, updated_at)
                   VALUES (?, 'youtube', ?, ?, ?, 't', 't')""",
                (key, remote, title, kind))
        conn.commit()
        conn.close()

    def index_sql(self, conn, name: str) -> str | None:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type='index' "
                           "AND name=?", (name,)).fetchone()
        return row["sql"] if row else None

    def test_old_media_index_dropped_and_partial_one_created(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        self.assertIsNone(self.index_sql(database.conn, "videos_media_idx"),
                          "старый индекс по колонке должен быть убран")
        sql = self.index_sql(database.conn, "videos_audio_idx")
        self.assertIsNotNone(sql, "частичный индекс аудио должен появиться")
        self.assertIn("WHERE media_kind='audio'", sql)
        self.assertEqual(
            int(database.conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))

    def test_audio_filter_still_returns_the_same_rows(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        ids = [row["id"] for row in database.conn.execute(
            "SELECT id FROM videos WHERE media_kind='audio' ORDER BY id")]
        self.assertEqual(len(ids), 2, "фильтр аудио работает как раньше")

    def test_partial_index_holds_only_audio_rows(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        # Частичный индекс не содержит строк video: сверяем по EXPLAIN QUERY PLAN,
        # что запрос по audio идёт через videos_audio_idx, а по video - нет.
        plan_audio = " ".join(row["detail"] for row in database.conn.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM videos WHERE media_kind='audio'"))
        self.assertIn("videos_audio_idx", plan_audio,
                      "запрос по аудио обязан использовать частичный индекс")
        plan_video = " ".join(row["detail"] for row in database.conn.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM videos WHERE media_kind='video'"))
        self.assertNotIn("videos_audio_idx", plan_video)

    def test_second_run_is_safe(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        db_mod._migrate_v13(database.conn)        # повтор не должен мешать
        self.assertIsNotNone(self.index_sql(database.conn, "videos_audio_idx"))
        self.assertIsNone(self.index_sql(database.conn, "videos_media_idx"))


class TestLibrariesV15(unittest.TestCase):
    """Миграция v15: таблица медиатек на старой базе.

    Шаг только добавляет таблицу - старая база после него обязана видеть
    всё как раньше: строки videos/files целы, FTS отвечает, список
    библиотеки читается тем же list_videos. Плюс ограничения самой
    libraries (preset CHECK, UNIQUE(name)) и идемпотентность повтора.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v14.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:14]:       # база до шага v15
            step(conn)
        conn.execute("PRAGMA user_version = 14")
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:old1','youtube','old1','Старое видео','downloaded',"
            "'t','t')")
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) VALUES "
            "(1,'video','D:\\\\lib\\\\old.mp4',10)")
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def test_libraries_table_appears(self):
        database = self.open_db()
        self.assertTrue(db_mod._table_exists(database.conn, "libraries"))
        self.assertEqual(
            {"id", "name", "preset", "filter_json", "sort_json", "position",
             "created_at", "updated_at"},
            db_mod._columns(database.conn, "libraries"))
        self.assertEqual(
            int(database.conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))

    def test_old_base_sees_everything_as_before(self):
        database = self.open_db()
        conn = database.conn
        row = conn.execute(
            "SELECT title, status FROM videos WHERE remote_id='old1'"
        ).fetchone()
        self.assertEqual(row["title"], "Старое видео")
        self.assertEqual(row["status"], "downloaded")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 1)
        # Прежний путь чтения списка работает, как до v15.
        got = repo.list_videos(conn)
        self.assertEqual(got["total"], 1)
        self.assertEqual(got["rows"][0]["title"], "Старое видео")
        # FTS пережил шаг.
        hits = conn.execute(
            "SELECT COUNT(*) n FROM videos_fts "
            "WHERE videos_fts MATCH 'Старое'").fetchone()["n"]
        self.assertEqual(hits, 1)

    def test_library_row_defaults_and_constraints(self):
        database = self.open_db()
        conn = database.conn
        conn.execute(
            "INSERT INTO libraries (name, filter_json, created_at, updated_at) "
            "VALUES ('Музыка', '{\"version\":1,\"rules\":[]}', 't', 't')")
        row = conn.execute(
            "SELECT preset, position, sort_json FROM libraries").fetchone()
        self.assertEqual(row["preset"], "mixed")     # DEFAULT
        self.assertEqual(row["position"], 0)
        self.assertIsNone(row["sort_json"])
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO libraries (name, filter_json, created_at, "
                "updated_at) VALUES ('Музыка', '{}', 't', 't')")  # UNIQUE(name)
        # Принятое решение, не случайность: 'movies' - канон пресета
        # (конвенция Jellyfin), 'films' CHECK отвергает осознанно.
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO libraries (name, preset, filter_json, created_at, "
                "updated_at) VALUES ('Кино', 'films', '{}', 't', 't')")  # CHECK
        conn.execute(
            "INSERT INTO libraries (name, preset, filter_json, created_at, "
            "updated_at) VALUES ('Кино', 'movies', '{}', 't', 't')")

    def test_second_run_is_safe(self):
        db_mod.Database(self.path).close()
        database = self.open_db()
        db_mod._migrate_v15(database.conn)        # повтор не должен мешать
        self.assertTrue(db_mod._table_exists(database.conn, "libraries"))
        self.assertEqual(database.conn.execute(
            "SELECT COUNT(*) n FROM libraries").fetchone()["n"], 0)


class TestImagesV16(unittest.TestCase):
    """Миграция v16: rebuild videos под media_kind='image' без потерь.

    Самый рискованный шаг: DROP TABLE videos при включённых внешних ключах
    делает неявный DELETE FROM, а перестройка легко теряет колонку или
    значение. Поэтому проверяем ВСЕ колонки строки (не только title),
    FTS-поиск и дочерние строки files/playlist_items/pending_items/
    video_tags/collection_items.
    """

    # Полная строка: каждая колонка со своим значением. media_kind='audio' -
    # не дефолт: забытая при копировании колонка выдала бы себя.
    VALUES = {
        "id": 7,
        "key": "youtube:full00000001",
        "platform": "youtube",
        "remote_id": "full00000001",
        "channel_id": 1,
        "title": "Полная строка",
        "description": "Описание для поиска",
        "uploaded_at": "2024-02-03",
        "duration_s": 123,
        "view_count": 456,
        "category": "Музыка",
        "webpage_url": "https://example.invalid/watch",
        "thumb_url": "https://example.invalid/thumb.jpg",
        "thumb_path": "D:/thumbs/thumb.jpg",
        "raw_json": '{"id": "full00000001"}',
        "origin": "sidecar",
        "status": "downloaded",
        "first_seen_at": "2024-01-01T00:00:00",
        "downloaded_at": "2024-01-02T00:00:00",
        "updated_at": "2024-02-03T04:05:06",
        "user_rating": 5,
        "user_tags": "рок, живой",
        "watched_at": "2024-03-01T00:00:00",
        "notes": "заметка человека",
        "detached_from": "D:/old-root",
        "target_storage_id": "S1",
        "last_error": "сеть отвалилась",
        "like_count": 10,
        "comment_count": 2,
        "synced_at": "2024-02-04T00:00:00",
        "media_kind": "audio",
    }

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v15.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:15]:       # база до шага v16
            step(conn)
        conn.execute("PRAGMA user_version = 15")
        self._seed(conn)
        conn.commit()
        conn.close()

    def _seed(self, conn):
        vid = self.VALUES["id"]
        conn.execute(
            "INSERT INTO storages (id, path, label, created_at, updated_at) "
            "VALUES ('S1','D:/lib','Библиотека','t','t')")
        conn.execute(
            "INSERT INTO channels (id, platform, remote_id, title, created_at, "
            "updated_at) VALUES (1,'youtube','UCfull','Автор','t','t')")
        conn.execute("INSERT INTO runs (id, kind, started_at) VALUES (1,'sync','t')")
        columns = ", ".join(self.VALUES)
        marks = ", ".join("?" * len(self.VALUES))
        conn.execute(f"INSERT INTO videos ({columns}) VALUES ({marks})",
                     list(self.VALUES.values()))
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) "
            "VALUES (?, 'video', 'D:/lib/photo.jpg', 42)", (vid,))
        conn.execute(
            "INSERT INTO playlists (id, platform, remote_id, title, created_at, "
            "updated_at) VALUES (1,'youtube','PLfull','Плейлист','t','t')")
        conn.execute(
            "INSERT INTO playlist_items (playlist_id, video_id, position, "
            "added_at) VALUES (1,?,1,'t')", (vid,))
        conn.execute(
            "INSERT INTO pending_items (run_id, video_id, action, position) "
            "VALUES (1,?,'add',1)", (vid,))
        conn.execute(
            "INSERT INTO tags (id, platform, slug, name) "
            "VALUES (1,'youtube','rock','Рок')")
        conn.execute("INSERT INTO video_tags (video_id, tag_id) VALUES (?,1)", (vid,))
        conn.execute(
            "INSERT INTO collections (id, name, created_at) "
            "VALUES (1,'Избранное','t')")
        conn.execute(
            "INSERT INTO collection_items (collection_id, video_id, position, "
            "added_at) VALUES (1,?,0,'t')", (vid,))

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def test_all_columns_and_values_survive(self):
        database = self.open_db()
        row = dict(database.conn.execute(
            "SELECT * FROM videos WHERE id=?", (self.VALUES["id"],)).fetchone())
        self.assertEqual(set(row), set(self.VALUES), "набор колонок изменился")
        self.assertEqual(row, self.VALUES, "значения колонок потерялись")
        # Строки дочерних таблиц не ушли каскадом при DROP TABLE.
        for table in ("files", "playlist_items", "pending_items",
                      "video_tags", "collection_items"):
            self.assertEqual(database.conn.execute(
                f"SELECT COUNT(*) n FROM {table}").fetchone()["n"], 1,
                f"{table} уничтожены при rebuild")

    def test_fts_search_and_triggers_survive(self):
        database = self.open_db()
        conn = database.conn
        for term in ("Полная", "поиска", "живой"):
            hits = conn.execute(
                "SELECT rowid FROM videos_fts WHERE videos_fts MATCH ?",
                (term,)).fetchall()
            self.assertTrue(hits, f"FTS не нашёл {term!r} после rebuild")
        # Триггеры восстановлены: insert/update/delete снова правят индекс.
        conn.execute("INSERT INTO videos (key, platform, remote_id, title, "
                     "first_seen_at, updated_at) VALUES "
                     "('youtube:fresh','youtube','fresh','Свежая','t','t')")
        conn.execute("UPDATE videos SET title='Совсем другое' "
                     "WHERE remote_id='fresh'")
        self.assertTrue(conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'совсем'").fetchall(),
            "триггер FTS после rebuild не работает")
        conn.execute("DELETE FROM videos WHERE remote_id='fresh'")
        self.assertFalse(conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'совсем'").fetchall(),
            "FTS не удалил строку")
        # Индекс согласован с внешним контентом (content='videos').
        conn.execute("INSERT INTO videos_fts(videos_fts) VALUES('integrity-check')")

    def test_image_kind_accepted_and_unknown_rejected(self):
        database = self.open_db()
        conn = database.conn
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name='videos'").fetchone()["sql"]
        self.assertIn("'image'", sql, "CHECK не знает image")
        conn.execute("UPDATE videos SET media_kind='image' WHERE id=?",
                     (self.VALUES["id"],))
        self.assertEqual(conn.execute(
            "SELECT media_kind FROM videos WHERE id=?",
            (self.VALUES["id"],)).fetchone()["media_kind"], "image")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("UPDATE videos SET media_kind='document' WHERE id=?",
                         (self.VALUES["id"],))

    def test_foreign_keys_still_work_after_rebuild(self):
        database = self.open_db()
        conn = database.conn
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1,
                         "миграция не вернула режим внешних ключей")
        conn.execute("DELETE FROM videos WHERE id=?", (self.VALUES["id"],))
        for table in ("files", "playlist_items", "pending_items",
                      "video_tags", "collection_items"):
            self.assertEqual(conn.execute(
                f"SELECT COUNT(*) n FROM {table}").fetchone()["n"], 0,
                f"{table}: каскад после rebuild не работает")

    def test_second_run_is_safe(self):
        database = self.open_db()
        db_mod._migrate_v16(database.conn)        # обрыв + повтор
        row = dict(database.conn.execute(
            "SELECT * FROM videos WHERE id=?", (self.VALUES["id"],)).fetchone())
        self.assertEqual(row, self.VALUES)
        self.assertEqual(database.conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 1)

    def test_partial_rebuild_is_picked_up(self):
        """Обрыв между DROP videos и RENAME: повтор доделывает копию."""
        database = self.open_db()
        conn = database.conn
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("DROP TABLE IF EXISTS videos_v16")
        conn.executescript(db_mod._VIDEOS_V16)
        columns = ", ".join(row[1] for row in
                            conn.execute("PRAGMA table_info(videos)"))
        conn.execute(
            f"INSERT INTO videos_v16 ({columns}) SELECT {columns} FROM videos")
        conn.execute("DROP TABLE videos")
        conn.execute("PRAGMA foreign_keys=ON")

        db_mod._migrate_v16(conn)
        self.assertTrue(db_mod._table_exists(conn, "videos"))
        self.assertFalse(db_mod._table_exists(conn, "videos_v16"))
        self.assertEqual(dict(conn.execute(
            "SELECT * FROM videos WHERE id=?", (self.VALUES["id"],)).fetchone()),
            self.VALUES)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 1)
        # FTS-триггеры восстановлены и после частичного состояния.
        conn.execute("UPDATE videos SET title='После обрыва' WHERE id=?",
                     (self.VALUES["id"],))
        self.assertTrue(conn.execute(
            "SELECT rowid FROM videos_fts WHERE videos_fts MATCH 'обрыва'").fetchall())


class TestFacesV17(unittest.TestCase):
    """Миграция v17: persons/faces/face_files на старой базе.

    Шаг только добавляет таблицы - старая база после него обязана видеть
    всё как раньше: строки videos/files целы, FTS отвечает, список
    библиотеки читается тем же list_videos. Плюс ограничения новой схемы:
    каскады FK (file/video -> face), SET NULL (person -> face.person_id),
    UNIQUE faces, DEFAULT assigned_by и идемпотентность повтора.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v16.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:16]:       # база до шага v17
            step(conn)
        conn.execute("PRAGMA user_version = 16")
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:old1','youtube','old1','Старое видео','downloaded',"
            "'t','t')")
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) VALUES "
            "(1,'video','D:\\\\lib\\\\old.mp4',10)")
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def add_person(self, conn, name="Человек"):
        conn.execute(
            "INSERT INTO persons (name, created_at, updated_at) "
            "VALUES (?, 't', 't')", (name,))

    def add_face(self, conn, **overrides):
        values = {
            "file_id": 1,
            "video_id": 1,
            "frame_ts": 1.5,
            "bbox_json": "[0,0,10,10]",
            "embedding": b"\x00\x01",
            "embedding_model": "test-model",
            "created_at": "t",
        }
        values.update(overrides)
        columns = ", ".join(values)
        marks = ", ".join("?" * len(values))
        conn.execute(f"INSERT INTO faces ({columns}) VALUES ({marks})",
                     list(values.values()))

    def test_tables_columns_and_indexes_appear(self):
        database = self.open_db()
        conn = database.conn
        for table in ("persons", "faces", "face_files"):
            self.assertTrue(db_mod._table_exists(conn, table), table)
        self.assertEqual(
            {"id", "name", "hidden", "cover_face_id", "created_at", "updated_at"},
            db_mod._columns(conn, "persons"))
        self.assertEqual(
            {"id", "file_id", "video_id", "frame_ts", "bbox_json", "det_score",
             "embedding", "embedding_model", "crop_path", "person_id",
             "assigned_by", "created_at"},
            db_mod._columns(conn, "faces"))
        self.assertEqual(
            {"file_id", "size", "mtime", "model", "frames", "faces",
             "scanned_at", "note"},
            db_mod._columns(conn, "face_files"))
        names = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        for index in ("faces_video_idx", "faces_person_idx", "faces_file_idx"):
            self.assertIn(index, names)
        self.assertEqual(
            int(conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))

    def test_old_base_sees_everything_as_before(self):
        database = self.open_db()
        conn = database.conn
        row = conn.execute(
            "SELECT title, status FROM videos WHERE remote_id='old1'"
        ).fetchone()
        self.assertEqual(row["title"], "Старое видео")
        self.assertEqual(row["status"], "downloaded")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 1)
        # Прежний путь чтения списка работает, как до v17.
        got = repo.list_videos(conn)
        self.assertEqual(got["total"], 1)
        self.assertEqual(got["rows"][0]["title"], "Старое видео")
        # FTS пережил шаг.
        hits = conn.execute(
            "SELECT COUNT(*) n FROM videos_fts "
            "WHERE videos_fts MATCH 'Старое'").fetchone()["n"]
        self.assertEqual(hits, 1)

    def test_defaults_and_unique_face(self):
        database = self.open_db()
        conn = database.conn
        self.add_person(conn)
        person = conn.execute("SELECT hidden FROM persons").fetchone()
        self.assertEqual(person["hidden"], 0)         # DEFAULT
        self.add_face(conn)
        face = conn.execute(
            "SELECT assigned_by, person_id, det_score, crop_path FROM faces"
        ).fetchone()
        self.assertEqual(face["assigned_by"], "cluster")   # DEFAULT
        self.assertIsNone(face["person_id"])
        self.assertIsNone(face["det_score"])
        self.assertIsNone(face["crop_path"])
        # Одно и то же лицо при повторе скана не сохраняется дважды...
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_face(conn)                      # UNIQUE(file,ts,bbox)
        # ...а другая рамка - уже другое лицо.
        self.add_face(conn, bbox_json="[10,10,20,20]")
        conn.execute(
            "INSERT INTO face_files (file_id, model, scanned_at) "
            "VALUES (1, 'test-model', 't')")
        cache = conn.execute("SELECT * FROM face_files").fetchone()
        self.assertEqual(cache["frames"], 0)          # DEFAULT
        self.assertEqual(cache["faces"], 0)
        self.assertIsNone(cache["size"])

    def test_foreign_key_cascades(self):
        database = self.open_db()
        conn = database.conn
        # Лицо без существующего файла не сохраняется.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_face(conn, file_id=999)
        self.add_person(conn)
        self.add_face(conn, person_id=1)
        conn.execute(
            "INSERT INTO face_files (file_id, model, scanned_at) "
            "VALUES (1, 'test-model', 't')")
        # Файл: его лица и запись кэша уходят каскадом.
        conn.execute("DELETE FROM files WHERE id=1")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM faces").fetchone()["n"], 0,
            "удаление файла должно уносить его лица (CASCADE)")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM face_files").fetchone()["n"], 0)
        # Персона: удаление не уносит лицо, а только отвязывает (SET NULL).
        conn.execute(
            "INSERT INTO files (id, video_id, kind, path, size) VALUES "
            "(1,1,'video','D:\\\\lib\\\\old.mp4',10)")
        self.add_face(conn, person_id=1)
        conn.execute("DELETE FROM persons WHERE id=1")
        face = conn.execute("SELECT person_id FROM faces").fetchone()
        self.assertIsNotNone(face, "SET NULL не должен удалять лицо")
        self.assertIsNone(face["person_id"])
        # Видео: files уходят каскадом, лица - за ними.
        conn.execute("DELETE FROM videos WHERE id=1")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM faces").fetchone()["n"], 0,
            "удаление видео должно уносить лица (CASCADE)")

    def test_second_run_is_safe(self):
        database = self.open_db()
        conn = database.conn
        self.add_person(conn)
        self.add_face(conn)
        db_mod._migrate_v17(conn)                    # повтор не должен мешать
        for table in ("persons", "faces", "face_files"):
            self.assertTrue(db_mod._table_exists(conn, table))
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM persons").fetchone()["n"], 1)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM faces").fetchone()["n"], 1)


class TestRelayNoncesV18(unittest.TestCase):
    """Миграция v18: relay_nonces на старой базе.

    Таблица раньше создавалась лениво из relay.py при первом nonce -
    шаг переносит её в миграции. Старая база после него обязана видеть
    всё как раньше (videos/files целы, FTS отвечает, list_videos
    работает), схема - ровно та, что был у ленивого DDL (nonce - PK,
    ts NOT NULL), а повтор шага не теряет уже накопленные nonce.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v17.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:17]:       # база до шага v18
            step(conn)
        conn.execute("PRAGMA user_version = 17")
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:old1','youtube','old1','Старое видео','downloaded',"
            "'t','t')")
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) VALUES "
            "(1,'video','D:\\\\lib\\\\old.mp4',10)")
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def test_table_appears_with_expected_schema(self):
        database = self.open_db()
        conn = database.conn
        self.assertTrue(db_mod._table_exists(conn, "relay_nonces"))
        self.assertEqual({"nonce", "ts"}, db_mod._columns(conn, "relay_nonces"))
        info = {row["name"]: row
                for row in conn.execute("PRAGMA table_info(relay_nonces)")}
        self.assertEqual(info["nonce"]["pk"], 1, "nonce - первичный ключ")
        self.assertEqual(info["ts"]["notnull"], 1, "ts обязателен")
        self.assertEqual(
            int(conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))

    def test_old_base_sees_everything_as_before(self):
        database = self.open_db()
        conn = database.conn
        row = conn.execute(
            "SELECT title, status FROM videos WHERE remote_id='old1'"
        ).fetchone()
        self.assertEqual(row["title"], "Старое видео")
        self.assertEqual(row["status"], "downloaded")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 1)
        # Прежний путь чтения списка работает, как до v18.
        got = repo.list_videos(conn)
        self.assertEqual(got["total"], 1)
        self.assertEqual(got["rows"][0]["title"], "Старое видео")
        # FTS пережил шаг.
        hits = conn.execute(
            "SELECT COUNT(*) n FROM videos_fts "
            "WHERE videos_fts MATCH 'Старое'").fetchone()["n"]
        self.assertEqual(hits, 1)

    def test_nonce_is_primary_key_and_ts_required(self):
        database = self.open_db()
        conn = database.conn
        conn.execute("INSERT INTO relay_nonces (nonce, ts) VALUES ('ab', 't')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO relay_nonces (nonce, ts) VALUES ('ab', 't')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO relay_nonces (nonce) VALUES ('cd')")

    def test_second_run_is_safe(self):
        database = self.open_db()
        conn = database.conn
        conn.execute("INSERT INTO relay_nonces (nonce, ts) VALUES ('ab', 't')")
        db_mod._migrate_v18(conn)                    # повтор не должен мешать
        self.assertTrue(db_mod._table_exists(conn, "relay_nonces"))
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM relay_nonces").fetchone()["n"], 1,
            "повтор шага не должен терять накопленные nonce")


class TestAvatarHistoryV20(unittest.TestCase):
    """Миграция v20: история аватарок и бэкфилл текущих версий из v19."""

    PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        patcher = mock.patch("app.paths.profile_dir", return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = self.dir / "v19.db"
        self.cover = self.dir / "cover.png"
        self.cover.write_bytes(self.PNG)
        self.cover2 = self.dir / "cover2.png"
        self.cover2.write_bytes(self.PNG)
        self.avatar = self.dir / "avatars" / "channel_1.png"
        self.avatar.parent.mkdir(parents=True)
        self.avatar.write_bytes(self.PNG + b"avatar")
        self.cover_hash = hashlib.sha256(self.PNG).hexdigest()
        self.avatar_hash = hashlib.sha256(self.PNG + b"avatar").hexdigest()
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:19]:          # база до шага v20
            step(conn)
        conn.execute("PRAGMA user_version = 19")
        conn.execute(
            "INSERT INTO channels (platform, remote_id, title, avatar_path, "
            "raw_json, created_at, updated_at) VALUES "
            "('youtube','UCold','Автор','channel_1.png',?, 't','t')",
            (avatars.raw_with_avatar("https://example.invalid/a.png"),))
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, channel_id, title, "
            "thumb_url, first_seen_at, updated_at) VALUES "
            "('youtube:v1','youtube','v1',1,'С хешем',"
            "'https://i.ytimg.com/1.jpg','t','t')")
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, channel_id, title, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:v2','youtube','v2',1,'Без хеша','t','t')")
        # v1: готовый files.hash (с префиксом); v2: хеша нет - считаем файл.
        conn.execute(
            "INSERT INTO files (video_id, kind, path, hash) VALUES "
            "(1,'thumbnail',?,?)",
            (str(self.cover), "sha256:" + self.cover_hash))
        conn.execute(
            "INSERT INTO files (video_id, kind, path) VALUES "
            "(2,'thumbnail',?)", (str(self.cover2),))
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def test_backfills_current_versions(self):
        conn = self.open_db().conn
        self.assertEqual(
            int(conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))
        self.assertTrue(db_mod._table_exists(conn, "avatar_history"))
        self.assertEqual(
            db_mod._columns(conn, "avatar_history"),
            {"id", "subject_kind", "subject_id", "path", "source_url",
             "sha256", "captured_at", "is_current"})
        video = conn.execute(
            """SELECT * FROM avatar_history
                WHERE subject_kind='video' AND subject_id=1""").fetchall()
        self.assertEqual(len(video), 1)
        self.assertEqual(video[0]["sha256"], self.cover_hash)
        self.assertEqual(video[0]["path"], str(self.cover))
        self.assertEqual(video[0]["source_url"],
                         "https://i.ytimg.com/1.jpg")
        self.assertEqual(video[0]["is_current"], 1)
        # Второе видео без files.hash: sha256 посчитан по файлу.
        computed = conn.execute(
            """SELECT sha256, is_current FROM avatar_history
                WHERE subject_kind='video' AND subject_id=2""").fetchone()
        self.assertEqual(computed["sha256"], self.cover_hash)
        self.assertEqual(computed["is_current"], 1)
        channel = conn.execute(
            """SELECT * FROM avatar_history
                WHERE subject_kind='channel' AND subject_id=1""").fetchone()
        self.assertEqual(channel["path"], "channel_1.png")
        self.assertEqual(channel["sha256"], self.avatar_hash)
        self.assertEqual(channel["is_current"], 1)
        self.assertEqual(channel["source_url"],
                         "https://example.invalid/a.png")
        self.assertEqual(conn.execute(
            "PRAGMA integrity_check").fetchone()[0], "ok")

    def test_second_run_does_not_duplicate(self):
        database = self.open_db()
        conn = database.conn
        before = conn.execute(
            "SELECT COUNT(*) n FROM avatar_history").fetchone()["n"]
        db_mod._migrate_v20(conn)                 # обрыв + повтор
        after = conn.execute(
            "SELECT COUNT(*) n FROM avatar_history").fetchone()["n"]
        self.assertEqual(after, before)
        self.assertEqual(before, 3)

    def test_sha_uniqueness_and_subject_index(self):
        conn = self.open_db().conn
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO avatar_history (subject_kind, subject_id, "
                "path, sha256, captured_at, is_current) VALUES "
                "('video', 1, 'x', ?, 't', 0)", (self.cover_hash,))
        indexes = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='avatar_history'")}
        self.assertIn("avatar_history_sha_idx", indexes)
        self.assertIn("avatar_history_subject_idx", indexes)


class TestMigrationV22(unittest.TestCase):
    """Миграция v22: индекс videos(remote_id) и узкий FTS-триггер.

    База строится до v21 и получает СТАРЫЙ триггер AFTER UPDATE (как у
    пользователей до обновления): новый шаг обязан пересоздать его сам -
    IF NOT EXISTS в _migrate_v1 уже существующий триггер не заменит.
    """

    OLD_TRIGGER = """
        CREATE TRIGGER videos_fts_au AFTER UPDATE ON videos BEGIN
            INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
            VALUES ('delete', old.id, coalesce(old.title,''),
                    coalesce(old.description,''), coalesce(old.user_tags,''));
            INSERT INTO videos_fts(rowid, title, description, user_tags)
            VALUES (new.id, coalesce(new.title,''),
                    coalesce(new.description,''), coalesce(new.user_tags,''));
        END
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v21.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:21]:          # база до шага v22
            step(conn)
        conn.execute("PRAGMA user_version = 21")
        # 200 строк: планировщик видит реальный размер таблицы и выбирает
        # индекс, а не скан.
        for i in range(200):
            conn.execute(
                "INSERT INTO videos (key, platform, remote_id, title, "
                "first_seen_at, updated_at) VALUES (?, 'youtube', ?, ?, 't','t')",
                (f"youtube:x{i:011d}", f"x{i:011d}", f"Видео {i}"))
        conn.execute("DROP TRIGGER videos_fts_au")
        conn.execute(self.OLD_TRIGGER)
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def test_index_created_and_used(self):
        conn = self.open_db().conn
        self.assertEqual(
            int(conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))
        indexes = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='index' AND tbl_name='videos'")}
        self.assertIn("videos_remote_idx", indexes)
        plan = " ".join(row["detail"] for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM videos v "
            "WHERE v.remote_id = ? AND v.platform <> 'local'",
            ("x00000000001",)))
        self.assertIn("videos_remote_idx", plan,
                      "индекс есть, но подзапрос каталога идёт сканом")

    def test_status_update_does_not_rewrite_fts(self):
        conn = self.open_db().conn
        seen: list[str] = []
        conn.set_trace_callback(seen.append)
        try:
            conn.execute("UPDATE videos SET status='downloaded' WHERE id=1")
        finally:
            conn.set_trace_callback(None)
        self.assertEqual([sql for sql in seen if "videos_fts" in sql], [],
                         "смена статуса переписала строку FTS")

    def test_title_update_still_reindexes(self):
        conn = self.open_db().conn
        conn.execute("UPDATE videos SET title='Новое имя' WHERE id=1")
        hits = conn.execute(
            "SELECT COUNT(*) n FROM videos_fts "
            "WHERE videos_fts MATCH 'Новое'").fetchone()["n"]
        self.assertEqual(hits, 1, "сужение триггера сломало поиск по названию")

    def test_second_run_is_idempotent(self):
        database = self.open_db()
        conn = database.conn
        db_mod._migrate_v22(conn)                  # обрыв + повтор
        indexes = [row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND name='videos_remote_idx'")]
        self.assertEqual(indexes, ["videos_remote_idx"])
        self.assertEqual(conn.execute(
            "PRAGMA integrity_check").fetchone()[0], "ok")


class TestSubtitleJobsV23(unittest.TestCase):
    """Миграция v23: таблица заданий субтитров на базе v22.

    Шаг только добавляет таблицу - старая база после него обязана видеть
    всё как раньше (строки videos/files целы, FTS отвечает, list_videos
    работает). Плюс ограничения новой схемы: CHECK вида и статуса, UNIQUE
    ключа кэша, FK-каскад видео и SET NULL файлов, индексы и безопасность
    повтора шага.
    """

    COLUMNS = {"id", "video_id", "source_file_id", "output_file_id", "kind",
               "lang", "source_lang", "engine", "engine_version",
               "settings_hash", "source_hash", "status", "error",
               "created_at", "updated_at"}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "v22.db"
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        for step in db_mod.MIGRATIONS[:22]:       # база до шага v23
            step(conn)
        conn.execute("PRAGMA user_version = 22")
        conn.execute(
            "INSERT INTO videos (key, platform, remote_id, title, status, "
            "first_seen_at, updated_at) VALUES "
            "('youtube:old1','youtube','old1','Старое видео','downloaded',"
            "'t','t')")
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) VALUES "
            "(1,'video','D:\\\\lib\\\\old.mp4',10)")
        conn.execute(
            "INSERT INTO files (video_id, kind, path, size) VALUES "
            "(1,'subtitle','D:\\\\lib\\\\old.ru.vtt',5)")
        conn.commit()
        conn.close()

    def open_db(self):
        database = db_mod.Database(self.path)
        self.addCleanup(database.close)
        return database

    def add_job(self, conn, **overrides):
        values = {
            "video_id": 1,
            "kind": "asr",
            "lang": "ru",
            "source_lang": "ru",
            "engine": "faster-whisper",
            "engine_version": "1.0",
            "settings_hash": "settings",
            "source_hash": "source",
            "created_at": "t",
            "updated_at": "t",
        }
        values.update(overrides)
        columns = ", ".join(values)
        marks = ", ".join("?" * len(values))
        return conn.execute(
            f"INSERT INTO subtitle_jobs ({columns}) VALUES ({marks})",
            list(values.values()))

    def test_table_columns_and_indexes_appear(self):
        conn = self.open_db().conn
        self.assertTrue(db_mod._table_exists(conn, "subtitle_jobs"))
        self.assertEqual(db_mod._columns(conn, "subtitle_jobs"), self.COLUMNS)
        names = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='subtitle_jobs'")}
        for index in ("subtitle_jobs_video_idx", "subtitle_jobs_output_idx"):
            self.assertIn(index, names)
        self.assertEqual(
            int(conn.execute("PRAGMA user_version").fetchone()[0]),
            len(db_mod.MIGRATIONS))

    def test_old_base_sees_everything_as_before(self):
        conn = self.open_db().conn
        row = conn.execute(
            "SELECT title, status FROM videos WHERE remote_id='old1'"
        ).fetchone()
        self.assertEqual(row["title"], "Старое видео")
        self.assertEqual(row["status"], "downloaded")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM files").fetchone()["n"], 2)
        # Прежний путь чтения списка работает, как до v23.
        got = repo.list_videos(conn)
        self.assertEqual(got["total"], 1)
        self.assertEqual(got["rows"][0]["title"], "Старое видео")
        # FTS пережил шаг.
        hits = conn.execute(
            "SELECT COUNT(*) n FROM videos_fts "
            "WHERE videos_fts MATCH 'Старое'").fetchone()["n"]
        self.assertEqual(hits, 1)

    def test_defaults_and_checks(self):
        conn = self.open_db().conn
        self.add_job(conn)                       # source/output file не заданы
        row = conn.execute("SELECT * FROM subtitle_jobs").fetchone()
        self.assertEqual(row["status"], "queued")     # DEFAULT
        self.assertIsNone(row["error"])
        self.assertIsNone(row["source_file_id"])
        self.assertIsNone(row["output_file_id"])
        # CHECK вида задания: tts - не asr и не mt.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn, kind="tts", lang="en")
        # CHECK статуса: промежуточного 'paused' в жизненном цикле нет.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn, status="paused", lang="en")
        # NOT NULL: без языка задание бессмысленно.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn, lang=None)
        # UNIQUE ключа кэша: та же работа второй строкой не заводится.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn)
        # Другой язык - другая работа.
        self.add_job(conn, lang="en")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM subtitle_jobs").fetchone()["n"], 2)

    def test_foreign_keys(self):
        conn = self.open_db().conn
        # Задание без существующего видео не сохраняется.
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn, video_id=999)
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_job(conn, source_file_id=999)
        self.add_job(conn, source_file_id=1, output_file_id=2)
        # Удаление выходного файла только отвязывает результат (SET NULL).
        conn.execute("DELETE FROM files WHERE id=2")
        row = conn.execute(
            "SELECT source_file_id, output_file_id FROM subtitle_jobs"
        ).fetchone()
        self.assertEqual(row["source_file_id"], 1)
        self.assertIsNone(row["output_file_id"])
        # Удаление исходника - то же самое для него.
        conn.execute("DELETE FROM files WHERE id=1")
        self.assertIsNone(conn.execute(
            "SELECT source_file_id FROM subtitle_jobs").fetchone()[
                "source_file_id"])
        # Удаление видео уносит задание целиком (CASCADE).
        conn.execute("DELETE FROM videos WHERE id=1")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM subtitle_jobs").fetchone()["n"], 0)

    def test_second_run_is_safe(self):
        database = self.open_db()
        conn = database.conn
        self.add_job(conn)
        db_mod._migrate_v23(conn)                # обрыв + повтор
        self.assertTrue(db_mod._table_exists(conn, "subtitle_jobs"))
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) n FROM subtitle_jobs").fetchone()["n"], 1,
            "повтор шага не должен терять задания")


if __name__ == "__main__":
    unittest.main()
