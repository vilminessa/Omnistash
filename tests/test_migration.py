"""Миграция v1 -> v2: хранилища и перестройка таблицы videos.

Главная опасность этого шага - DROP TABLE videos при включённых внешних
ключах: SQLite делает неявный DELETE FROM, а files/playlist_items висят на
CASCADE - индекс мог бы исчезнуть целиком. Тесты ниже проверяют именно это,
плюс идемпотентность повторного прогона и работоспособность FTS после
перестройки.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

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
        for step in db_mod.MIGRATIONS[:-1]:       # до v12 включительно
            step(conn)
        conn.execute(f"PRAGMA user_version = {len(db_mod.MIGRATIONS) - 1}")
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
        for step in db_mod.MIGRATIONS[:-1]:       # всё до v15
            step(conn)
        conn.execute(f"PRAGMA user_version = {len(db_mod.MIGRATIONS) - 1}")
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


if __name__ == "__main__":
    unittest.main()
