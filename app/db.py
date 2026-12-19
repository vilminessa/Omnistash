"""База библиотеки: подключение, миграции, схема индекса.

Почему SQLite: индекс отвечает на вопросы «есть ли этот ID», «сколько
скачано в плейлисте», «покажи 50 000 строк с фильтром» - всё это требует
индексов и транзакций, чего не умеет журнал вида index.jsonl.

Режим работы:
  * WAL + busy_timeout - окно читает, пока воркер пишет (и наоборот);
  * одно соединение на поток (threading.local) - sqlite3 не любит, когда
    соединением пользуются из разных потоков;
  * схема меняется только миграциями по PRAGMA user_version, каждый
    коммит миграции атомарен вместе с номером версии.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from . import avatars
from .paths import db_path
from .util import now_iso

# Статусы видео (смысл каждого - см. repo.status_label).
STATUSES = (
    "known",         # в индексе, файла ещё нет
    "queued",        # ждёт в очереди загрузки
    "downloading",   # качается прямо сейчас
    "downloaded",    # файл на диске
    "failed",        # попытка загрузки провалилась
    "missing",       # файл был, но пропал (корень доступен, файла нет)
    "unavailable",   # на площадке удалено/приватно, локальная копия остаётся
    "detached",      # папку с файлом отвязали от библиотеки
)

# Режимы синхронизации источника.
SYNC_MODES = ("full", "partial", "manual")

# Тип строки индекса (миграции v12/v16): дорожка видео, аудиозапись или
# изображение. Отдельно от files.kind: тот описывает роль файла в записи
# (видео/субтитры/обложка/сайдкар), а media_kind - чем является сама дорожка.
MEDIA_KINDS = ("video", "audio", "image")

# Виды и статусы заданий субтитров (S2, таблица subtitle_jobs): asr -
# распознавание речи, mt - перевод; статусы - жизненный цикл задания.
JOB_KINDS = ("asr", "mt")
JOB_STATUSES = ("queued", "running", "done", "failed", "cancelled", "skipped")


def _migrate_v1(conn: sqlite3.Connection) -> None:
    """Первая схема: каналы, видео, файлы, плейлисты, связи, запуски, поиск."""
    conn.executescript(
        """
        -- Авторы. remote_id обязателен: «автор неизвестен» - это отсутствие
        -- строки на видео (channel_id NULL), а не строка-пустышка, иначе
        -- UNIQUE(platform, remote_id) превращается в дыру из-за NULL.
        CREATE TABLE IF NOT EXISTS channels (
            id          INTEGER PRIMARY KEY,
            platform    TEXT NOT NULL DEFAULT 'youtube',
            remote_id   TEXT NOT NULL,
            title       TEXT NOT NULL DEFAULT '',
            handle      TEXT,
            url         TEXT,
            avatar_path TEXT,
            raw_json    TEXT,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            UNIQUE (platform, remote_id)
        );

        -- Видео: тонкие колонки - под индекс, сортировку и поиск;
        -- raw_json - полный info-dict площадки, источник истины при
        -- расширении схемы (не нужно перекачивать метаданные).
        CREATE TABLE IF NOT EXISTS videos (
            id            INTEGER PRIMARY KEY,
            key           TEXT NOT NULL UNIQUE,   -- "<platform>:<remote_id>"
            platform      TEXT NOT NULL,
            remote_id     TEXT NOT NULL,
            channel_id    INTEGER REFERENCES channels(id) ON DELETE SET NULL,
            title         TEXT,
            description   TEXT,
            uploaded_at   TEXT,                   -- "YYYY-MM-DD" или NULL
            duration_s    INTEGER,
            view_count    INTEGER,
            category      TEXT,
            webpage_url   TEXT,
            thumb_url     TEXT,
            thumb_path    TEXT,
            raw_json      TEXT,
            -- откуда запись: yt-dlp | sidecar | id | title | path | local
            origin        TEXT NOT NULL DEFAULT 'yt-dlp',
            status        TEXT NOT NULL DEFAULT 'known'
                          CHECK (status IN ('known','queued','downloading',
                                            'downloaded','failed','missing',
                                            'unavailable')),
            first_seen_at TEXT NOT NULL,
            downloaded_at TEXT,
            updated_at    TEXT NOT NULL,
            -- ЛОКАЛЬНОЕ: синхронизация метаданных физически не может
            -- перезаписать эти колонки (см. repo.upsert_video).
            user_rating   INTEGER,
            user_tags     TEXT,
            watched_at    TEXT,
            notes         TEXT
        );
        CREATE INDEX IF NOT EXISTS videos_channel_idx ON videos(channel_id);
        CREATE INDEX IF NOT EXISTS videos_status_idx  ON videos(status);
        CREATE INDEX IF NOT EXISTS videos_title_idx   ON videos(title);
        CREATE INDEX IF NOT EXISTS videos_date_idx    ON videos(uploaded_at);

        -- Файлы на диске. Один путь принадлежит ровно одному видео:
        -- это и дедуп, и опора для скана (path -> запись).
        CREATE TABLE IF NOT EXISTS files (
            id          INTEGER PRIMARY KEY,
            video_id    INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
            kind        TEXT NOT NULL
                        CHECK (kind IN ('video','subtitle','thumbnail','sidecar')),
            path        TEXT NOT NULL UNIQUE,
            size        INTEGER,
            hash        TEXT,                     -- "sha256:<hex>"
            mtime       REAL,
            missing     INTEGER NOT NULL DEFAULT 0,
            format_json TEXT
        );
        CREATE INDEX IF NOT EXISTS files_video_idx ON files(video_id);
        CREATE INDEX IF NOT EXISTS files_hash_idx  ON files(hash);

        -- Плейлисты = источники. На YouTube всё - плейлист, поэтому
        -- загрузки канала живут здесь же (kind='uploads', remote_id UU...).
        CREATE TABLE IF NOT EXISTS playlists (
            id             INTEGER PRIMARY KEY,
            platform       TEXT NOT NULL,
            remote_id      TEXT NOT NULL,
            title          TEXT,
            description    TEXT,
            channel_id     INTEGER REFERENCES channels(id) ON DELETE SET NULL,
            kind           TEXT NOT NULL DEFAULT 'remote'
                           CHECK (kind IN ('uploads','remote','local','mix',
                                           'video')),
            url            TEXT,
            item_count     INTEGER,
            sync_mode      TEXT NOT NULL DEFAULT 'partial'
                           CHECK (sync_mode IN ('full','partial','manual')),
            raw_json       TEXT,
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            last_synced_at TEXT,
            UNIQUE (platform, remote_id)
        );
        CREATE INDEX IF NOT EXISTS playlists_channel_idx ON playlists(channel_id);

        -- Связи «видео в плейлисте» с порядком. removed_at не удаляет
        -- строку: пропавшая из плейлиста позиция должна остаться видимой
        -- в истории, а локальный файл - нетронутым.
        CREATE TABLE IF NOT EXISTS playlist_items (
            id             INTEGER PRIMARY KEY,
            playlist_id    INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
            video_id       INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
            position       INTEGER NOT NULL,
            added_at       TEXT NOT NULL,
            removed_at     TEXT,
            snapshot_title TEXT,
            UNIQUE (playlist_id, video_id)
        );
        CREATE INDEX IF NOT EXISTS playlist_items_pos_idx ON playlist_items(playlist_id, position);

        -- Журнал запусков: что делалось, когда и с каким результатом.
        CREATE TABLE IF NOT EXISTS runs (
            id          INTEGER PRIMARY KEY,
            kind        TEXT NOT NULL,            -- add | sync | scan | download
            source_id   INTEGER,
            started_at  TEXT NOT NULL,
            finished_at TEXT,
            stats_json  TEXT
        );

        -- Предложенные изменения до подтверждения (панель diff).
        CREATE TABLE IF NOT EXISTS pending_items (
            id       INTEGER PRIMARY KEY,
            run_id   INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
            video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
            action   TEXT NOT NULL,               -- add | remove | move
            position INTEGER,
            UNIQUE (run_id, video_id, action)
        );
        """
    )
    # Полнотекстовый поиск на внешнем контенте: FTS держит копию значений,
    # а триггеры поддерж её в синхроне - правка videos не требует ручных
    # вставок в индекс. Пустые значения приводим к '': FTS не любит NULL.
    conn.executescript(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS videos_fts USING fts5(
            title, description, user_tags,
            content='videos', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        );

        CREATE TRIGGER IF NOT EXISTS videos_fts_ai AFTER INSERT ON videos BEGIN
            INSERT INTO videos_fts(rowid, title, description, user_tags)
            VALUES (new.id, coalesce(new.title,''),
                    coalesce(new.description,''), coalesce(new.user_tags,''));
        END;

        CREATE TRIGGER IF NOT EXISTS videos_fts_ad AFTER DELETE ON videos BEGIN
            INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
            VALUES ('delete', old.id, coalesce(old.title,''),
                    coalesce(old.description,''), coalesce(old.user_tags,''));
        END;

        -- OF title, description, user_tags: FTS хранит только эти колонки.
        -- На любой другой UPDATE (статус очереди, счётчики, downloaded_at)
        -- переписывать строку индекса незачем - см. _migrate_v22.
        CREATE TRIGGER IF NOT EXISTS videos_fts_au
            AFTER UPDATE OF title, description, user_tags ON videos BEGIN
            INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
            VALUES ('delete', old.id, coalesce(old.title,''),
                    coalesce(old.description,''), coalesce(old.user_tags,''));
            INSERT INTO videos_fts(rowid, title, description, user_tags)
            VALUES (new.id, coalesce(new.title,''),
                    coalesce(new.description,''), coalesce(new.user_tags,''));
        END;
        """
    )


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone() is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_column(conn: sqlite3.Connection, table: str, declaration: str) -> None:
    """ALTER TABLE ADD COLUMN, безопасный при повторном прогоне.

    Миграция может оборваться на середине (питание, место на диске):
    повтор должен начаться с того места, а не упасть на «duplicate column».
    """
    name = declaration.split()[0]
    if name not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {declaration}")


# Новая схема videos: + 'detached' в CHECK и три локальных поля.
# SQLite не умеет менять CHECK через ALTER - только перестройка таблицы.
_VIDEOS_V2 = """
CREATE TABLE IF NOT EXISTS videos_v2 (
    id            INTEGER PRIMARY KEY,
    key           TEXT NOT NULL UNIQUE,
    platform      TEXT NOT NULL,
    remote_id     TEXT NOT NULL,
    channel_id    INTEGER REFERENCES channels(id) ON DELETE SET NULL,
    title         TEXT,
    description   TEXT,
    uploaded_at   TEXT,
    duration_s    INTEGER,
    view_count    INTEGER,
    category      TEXT,
    webpage_url   TEXT,
    thumb_url     TEXT,
    thumb_path    TEXT,
    raw_json      TEXT,
    origin        TEXT NOT NULL DEFAULT 'yt-dlp',
    status        TEXT NOT NULL DEFAULT 'known'
                  CHECK (status IN ('known','queued','downloading',
                                    'downloaded','failed','missing',
                                    'unavailable','detached')),
    first_seen_at TEXT NOT NULL,
    downloaded_at TEXT,
    updated_at    TEXT NOT NULL,
    user_rating   INTEGER,
    user_tags     TEXT,
    watched_at    TEXT,
    notes         TEXT,
    -- отвязка: «файл был в <папка>, папку отвязали»
    detached_from TEXT,
    -- куда качать (задаёт панель выделения, а не настройки)
    target_storage_id TEXT REFERENCES storages(id),
    -- почему упал в очереди (видно в списке, а не только в журнале)
    last_error    TEXT
);
"""

# Индексы и триггеры FTS переживают только явное воссоздание: они падают
# вместе с таблицей videos.
_VIDEOS_V2_RESTORE = """
CREATE INDEX IF NOT EXISTS videos_channel_idx ON videos(channel_id);
CREATE INDEX IF NOT EXISTS videos_status_idx  ON videos(status);
CREATE INDEX IF NOT EXISTS videos_title_idx   ON videos(title);
CREATE INDEX IF NOT EXISTS videos_date_idx    ON videos(uploaded_at);

CREATE TRIGGER IF NOT EXISTS videos_fts_ai AFTER INSERT ON videos BEGIN
    INSERT INTO videos_fts(rowid, title, description, user_tags)
    VALUES (new.id, coalesce(new.title,''),
            coalesce(new.description,''), coalesce(new.user_tags,''));
END;

CREATE TRIGGER IF NOT EXISTS videos_fts_ad AFTER DELETE ON videos BEGIN
    INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
    VALUES ('delete', old.id, coalesce(old.title,''),
            coalesce(old.description,''), coalesce(old.user_tags,''));
END;

CREATE TRIGGER IF NOT EXISTS videos_fts_au
    AFTER UPDATE OF title, description, user_tags ON videos BEGIN
    INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
    VALUES ('delete', old.id, coalesce(old.title,''),
            coalesce(old.description,''), coalesce(old.user_tags,''));
    INSERT INTO videos_fts(rowid, title, description, user_tags)
    VALUES (new.id, coalesce(new.title,''),
            coalesce(new.description,''), coalesce(new.user_tags,''));
END;
"""

# Колонки v1: их и переносим, новые (detached_from и пр.) берём из _VIDEOS_V2.
_VIDEOS_V1_COLUMNS = (
    "id", "key", "platform", "remote_id", "channel_id", "title", "description",
    "uploaded_at", "duration_s", "view_count", "category", "webpage_url",
    "thumb_url", "thumb_path", "raw_json", "origin", "status", "first_seen_at",
    "downloaded_at", "updated_at", "user_rating", "user_tags", "watched_at",
    "notes",
)


def _rebuild_videos(conn: sqlite3.Connection) -> None:
    """Перестроить videos: расширить CHECK статусов и добавить колонки.

    Внимание на FOREIGN KEYS: DROP TABLE родителя при включённых ключах
    делает неявный DELETE FROM - files и playlist_items ушли бы по CASCADE
    в мусор. Поэтому: сначала выходим из любой неявной транзакции (иначе
    PRAGMA молча не применяется!), потом выключаем ключи на всю операцию.
    """
    # Обрыв на середине: videos уже упала, копия осталась - просто доделать.
    if not _table_exists(conn, "videos") and _table_exists(conn, "videos_v2"):
        conn.execute("ALTER TABLE videos_v2 RENAME TO videos")
        conn.executescript(_VIDEOS_V2_RESTORE)
        return

    # commit() безопасен в autocommit (no-op) и вытаскивает из legacy-режима,
    # где драйвер сам открывает транзакцию перед INSERT/DDL.
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS videos_v2")
        conn.executescript(_VIDEOS_V2)
        marks = ", ".join(_VIDEOS_V1_COLUMNS)
        conn.execute(f"INSERT INTO videos_v2 ({marks}) SELECT {marks} FROM videos")
        conn.execute("DROP TABLE videos")
        conn.execute("ALTER TABLE videos_v2 RENAME TO videos")
        conn.executescript(_VIDEOS_V2_RESTORE)
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _migrate_v2(conn: sqlite3.Connection) -> None:
    """Хранилища, привязка файлов к ним, статус «откреплено».

    Файлы получают storage_id + rel_path (канон пути): переезд корня
    превращается в один UPDATE по storages, а не в переписывание тысяч
    абсолютных путей.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS storages (
            id             TEXT PRIMARY KEY,
            path           TEXT NOT NULL,
            label          TEXT NOT NULL,
            kind           TEXT NOT NULL DEFAULT 'local',
            status         TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active','detached')),
            enabled        INTEGER NOT NULL DEFAULT 1,
            read_only      INTEGER NOT NULL DEFAULT 0,
            recursive      INTEGER NOT NULL DEFAULT 1,
            min_free_bytes INTEGER NOT NULL DEFAULT 2147483648,
            root_key       TEXT,
            available      INTEGER NOT NULL DEFAULT 0,
            missing_since  TEXT,
            last_seen_at   TEXT,
            free_bytes     INTEGER,
            total_bytes    INTEGER,
            detached_at    TEXT,
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL
        );
        """
    )

    _add_column(conn, "files", "storage_id TEXT REFERENCES storages(id)")
    _add_column(conn, "files", "rel_path TEXT")
    _add_column(conn, "channels", "storage_id TEXT")
    _add_column(conn, "playlists", "storage_id TEXT")

    # CHECK(status) допускает 'detached'? Если нет - перестройка.
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='videos'"
    ).fetchone()
    if not (row and row["sql"] and "'detached'" in row["sql"]):
        _rebuild_videos(conn)
    else:
        for declaration in ("detached_from TEXT",
                            "target_storage_id TEXT REFERENCES storages(id)",
                            "last_error TEXT"):
            _add_column(conn, "videos", declaration)

    # Путь -> хранилище задаётся в bootstrap (там, где известны настройки),
    # здесь создаём только индекс для будущих сверок.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS files_storage_idx ON files(storage_id)")


def _migrate_v3(conn: sqlite3.Connection) -> None:
    """Аккаунт Google источника: куки этой учётки для синка и загрузки.

    Правка _migrate_v2 задним числом НЕ сработала бы: существующие базы
    уже имеют user_version=2 и старый шаг не выполняется - колонка
    добавляется только новым миграциям.
    """
    _add_column(conn, "playlists", "account_id TEXT")


def _migrate_v4(conn: sqlite3.Connection) -> None:
    """Счётчики площадки «на момент синхронизации» + время этого синка.

    synced_at отделён от updated_at намеренно: updated_at меняется от
    скачивания, правок и любых апсертов, а «когда данные приходили с
    площадки» - отдельный вопрос (у плейлистов такое уже есть:
    last_synced_at).
    """
    _add_column(conn, "videos", "like_count INTEGER")
    _add_column(conn, "videos", "comment_count INTEGER")
    _add_column(conn, "videos", "synced_at TEXT")


def _migrate_v5(conn: sqlite3.Connection) -> None:
    """Стоп-лист mesh: хеш, принесённый с узла и признанный негодным.

    В БД, а не в настройках: стоп-лист живёт рядом с индексом, переживает
    перенос базы и опрашивается при каждом обходе манифестов.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mesh_bans (
            hash       TEXT PRIMARY KEY,   -- "sha256:<hex>"
            peer       TEXT NOT NULL DEFAULT '',  -- pubkey-носитель
            note       TEXT,               -- что сказал человек
            created_at TEXT NOT NULL
        );
        """
    )


def _migrate_v6(conn: sqlite3.Connection) -> None:
    """Хранилище доверия устройствам mesh (B0).

    Одна таблица вместо трёх источников правды: TOFU-пинов адресов,
    плановой таблицы friends (B2+S: дружба = подтверждённый ключ) и
    разрозненных пометок в журнале. mesh_pins.json остаётся ТРАНСПОРТНЫМ
    кэшем «адрес -> ключ» (он про адрес, который может меняться); здесь -
    решение человека об УСТРОЙСТВЕ, а устройство = его Ed25519-ключ:

      * verified_at заполняется только человеком: сверка отпечатка
        (verified_via='manual') или «12 слов» (verified_via='sas') -
        без него ключ просто запомненный TOFU-контакт;
      * revoked_at - «не принимать от этого ключа манифесты и файлы»:
        барьер стоит в mesh.fetch, отзыв действует и на будущее.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS truststore (
            pubkey      TEXT PRIMARY KEY,   -- Ed25519 identity, hex
            label       TEXT NOT NULL DEFAULT '',  -- имя устройства (человека)
            verified_at TEXT,               -- NULL = TOFU-контакт
            verified_via TEXT NOT NULL DEFAULT 'tofu',  -- tofu|manual|sas
            revoked_at  TEXT,               -- не NULL = доверие отозвано
            created_at  TEXT NOT NULL,
            last_addr   TEXT NOT NULL DEFAULT ''  -- последний рабочий адрес
        );
        """
    )


def _migrate_v7(conn: sqlite3.Connection) -> None:
    """Зеркало каталогов участников (B3: синхронизация индекса).

    Не cr-sqlite, а своё зеркало с явными правилами: каждая запись
    живёт под своим автором (origin = ключ узла) и обновляется только
    версией с ТОГО же узла (videos.updated_at как LWW-счётчик - шкалы
    разных узлов не сравниваются). Снимок каталога авторитетен для
    своего origin: строк, которых в нём больше нет, в зеркале не
    остаётся (тамбстоун не нужен - снимок и есть полное состояние).
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mesh_catalog (
            origin     TEXT NOT NULL,      -- pubkey-автор каталога
            remote_id  TEXT NOT NULL,
            title      TEXT NOT NULL DEFAULT '',
            duration_s INTEGER,
            sha256     TEXT NOT NULL DEFAULT '',  -- его хеш файла
            synced_at  TEXT NOT NULL DEFAULT '',  -- его синк строки
            updated_at TEXT NOT NULL DEFAULT '',  -- его версия строки (LWW)
            addr       TEXT NOT NULL DEFAULT '',  -- откуда пришёл снапшот
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (origin, remote_id)
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS mesh_catalog_origin "
        "ON mesh_catalog(origin)"
    )


def _migrate_v8(conn: sqlite3.Connection) -> None:
    """Адресная книга и здоровье устройств (1.3/1.4).

    peer_addrs - история адресов устройства с источником (проба/SAS/
    каталог/перенос/health) и временем: смена IP не должна рвать дружбу.
    Редиал при обрыве: last_addr (truststore) -> свежая история -> DHT ->
    LAN-hello/mDNS (критерий приёмки этапа 1: «смена IP восстанавливается
    сама»). peer_health - последний статус тихого TLS-probe (alive/dead);
    «недоступен» информационно, барьер только по манифесту/отзыву.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS peer_addrs (
            pubkey    TEXT NOT NULL,
            addr      TEXT NOT NULL,
            -- источник: probe|sas|catalog|fetch|health
            source    TEXT NOT NULL DEFAULT 'probe',
            last_seen TEXT NOT NULL,
            PRIMARY KEY (pubkey, addr)
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS peer_addrs_pubkey "
        "ON peer_addrs(pubkey)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS peer_health (
            pubkey     TEXT PRIMARY KEY,
            status     TEXT NOT NULL,          -- alive|dead
            detail     TEXT NOT NULL DEFAULT '',
            checked_at TEXT NOT NULL
        );
        """
    )


def _migrate_v9(conn: sqlite3.Connection) -> None:
    """Тип источника 'video' - одиночное видео (добавление по ссылке).

    CHECK в SQLite меняется только пересозданием таблицы: копируем
    строки (id и связи playlist_items сохраняются - внешние ключи
    ссылаются на id). Живая таблица шире v1-определения: v2 добавила
    storage_id, v3 - account_id - переносим ВСЕ колонки явным списком.

    Порядок бережёт ссылки: новая таблица строится под временным
    именем, старая сбрасывается, имя возвращается через RENAME с
    legacy_alter_table=ON - так ссылки playlist_items остаются на имя
    «playlists» и после подмены попадают в новую таблицу.

    Идемпотентность: обрыв после DROP playlists доделывается повтором
    (готовая копия уже лежит в playlists_v9_new); полный повтор просто
    перестраивает заново.
    """
    if (not _table_exists(conn, "playlists")
            and _table_exists(conn, "playlists_v9_new")):
        # Обрыв между DROP playlists и RENAME: копия готова, а чинить
        # нечего - DROP ниже уничтожил бы её, а INSERT читал бы из
        # несуществующей playlists. Доделываем подмену, как v24.
        conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            conn.execute("ALTER TABLE playlists_v9_new RENAME TO playlists")
        finally:
            conn.execute("PRAGMA legacy_alter_table = OFF")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS playlists_channel_idx "
            "ON playlists(channel_id)")
        return
    # DROP TABLE при включённых FK делает неявный DELETE FROM, и
    # playlist_items уходит каскадом: состав плейлистов терялся бы молча.
    # Как в v2/v16: выключаем FK на время подмены и возвращаем режим.
    had_fk = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        # Идемпотентность: обрыв после CREATE оставил бы готовую копию, и
        # повтор v9 падал бы «table already exists» - база не стартует.
        conn.execute("DROP TABLE IF EXISTS playlists_v9_new")
        conn.execute(
            """
        CREATE TABLE playlists_v9_new (
            id             INTEGER PRIMARY KEY,
            platform       TEXT NOT NULL,
            remote_id      TEXT NOT NULL,
            title          TEXT,
            description    TEXT,
            channel_id     INTEGER REFERENCES channels(id) ON DELETE SET NULL,
            kind           TEXT NOT NULL DEFAULT 'remote'
                           CHECK (kind IN ('uploads','remote','local','mix',
                                           'video')),
            url            TEXT,
            item_count     INTEGER,
            sync_mode      TEXT NOT NULL DEFAULT 'partial'
                           CHECK (sync_mode IN ('full','partial','manual')),
            raw_json       TEXT,
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            last_synced_at TEXT,
            storage_id     TEXT,
            account_id     TEXT,
            UNIQUE (platform, remote_id)
        );
        """
        )
        conn.execute(
            "INSERT INTO playlists_v9_new (id, platform, remote_id, title, "
            "description, channel_id, kind, url, item_count, sync_mode, "
            "raw_json, created_at, updated_at, last_synced_at, storage_id, "
            "account_id) "
            "SELECT id, platform, remote_id, title, description, channel_id, "
            "kind, url, item_count, sync_mode, raw_json, created_at, "
            "updated_at, last_synced_at, storage_id, account_id "
            "FROM playlists"
        )
        conn.execute("DROP TABLE playlists")
        conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            conn.execute("ALTER TABLE playlists_v9_new RENAME TO playlists")
        finally:
            conn.execute("PRAGMA legacy_alter_table = OFF")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS playlists_channel_idx "
            "ON playlists(channel_id)"
        )
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if had_fk else 'OFF'}")


def _migrate_v10(conn: sqlite3.Connection) -> None:
    """Теги площадки (PH2): жанры/теги контента, а не пометки пользователя.

    tags - справочник площадки (platform+slug уникальны);
    video_tags - связи (много-ко-многим, каскадное удаление). Локальные
    пометки пользователя (videos.user_tags) остаются отдельными - это
    разные сущности и в UI, и в поиске.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS tags (
            id      INTEGER PRIMARY KEY,
            platform TEXT NOT NULL,
            slug    TEXT NOT NULL,
            name    TEXT NOT NULL,
            UNIQUE (platform, slug)
        );
        CREATE TABLE IF NOT EXISTS video_tags (
            video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
            tag_id   INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            PRIMARY KEY (video_id, tag_id)
        );
        CREATE INDEX IF NOT EXISTS video_tags_tag_idx
            ON video_tags(tag_id, video_id);
        """
    )


def _migrate_v11(conn: sqlite3.Connection) -> None:
    """Коллекции-папки (P4/M17): свои группы видео ЛЮБЫХ площадок.

    Локальная сущность пользователя: набор строк из разных платформ
    (YouTube+VK в одной папке); каскадные связи - удаление строки не
    оставляет битых позиций.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS collections (
            id         INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (name)
        );
        CREATE TABLE IF NOT EXISTS collection_items (
            collection_id INTEGER NOT NULL REFERENCES collections(id)
                                  ON DELETE CASCADE,
            video_id      INTEGER NOT NULL REFERENCES videos(id)
                                  ON DELETE CASCADE,
            position      INTEGER NOT NULL DEFAULT 0,
            added_at      TEXT NOT NULL,
            PRIMARY KEY (collection_id, video_id)
        );
        CREATE INDEX IF NOT EXISTS collection_items_video_idx
            ON collection_items(video_id);
        """
    )


def _migrate_v12(conn: sqlite3.Connection) -> None:
    """Тип строки: видео или аудио (E0 - платформенный адаптер аудио).

    Отдельная колонка, а НЕ новый вариант files.kind: `kind` описывает
    роль файла в записи (видео/субтитры/обложка/сайдкар) и на него
    опираются скан, перенос, сверка и очередь - «audio» там сломал бы
    подсчёт копий и поиск переездов. Контейнер дорожки (mp3/m4a/opus) -
    свойство САМОЙ строки, поэтому она и получает media_kind.

    ADD COLUMN с DEFAULT: существующие строки получают 'video' и остаются
    валидными (CHECK проверяет только новые записи). Идемпотентность -
    в _add_column: обрыв на середине лечится повтором той же миграции.
    """
    _add_column(conn, "videos",
                "media_kind TEXT NOT NULL DEFAULT 'video'"
                " CHECK (media_kind IN ('video','audio'))")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS videos_media_idx ON videos(media_kind)")


def _migrate_v13(conn: sqlite3.Connection) -> None:
    """Индекс аудио становится частичным (ревью #14).

    videos_media_idx по колонке с двумя значениями почти равен размеру
    таблицы, планнером не выбирается (селективность ~50%) и усиливает каждую
    запись видео. Нужен только фильтр «аудио» - поэтому частичный индекс:
    в него попадают строки audio, подавляющее большинство строк видео в
    индексе не лежит. Старый индекс убирается: он не используется и оставил
    бы лишние байты в профиле.
    """
    conn.execute("DROP INDEX IF EXISTS videos_media_idx")
    conn.execute("CREATE INDEX IF NOT EXISTS videos_audio_idx "
                 "ON videos(id) WHERE media_kind='audio'")


def _migrate_v14(conn: sqlite3.Connection) -> None:
    """Журнал relay (S-D4, docs/mesh-platform.md §7).

    Ретранслятор - посредник: он решает, отдать ли файл по чужой просьбе,
    и обязан уметь показать, что именно решил. Журнал - единственный
    источник и для квот (счётчики считаются по нему, а не по памяти:
    перезапуск их не обнуляет), и для ответа на обращения правообладателя.
    ts - UTC (ISO с Z): календарные сутки и месяц квот считаются по UTC,
    поэтому локальный часовой пояс машины не должен влиять на решение.
    decision: accepted (отдано), declined (отказ по правилу),
    quota (отказ по квоте).
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS relay_journal (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            ts         TEXT NOT NULL,
            requester  TEXT NOT NULL,
            remote_id  TEXT NOT NULL DEFAULT '',
            size       INTEGER NOT NULL DEFAULT 0,
            decision   TEXT NOT NULL
                       CHECK (decision IN ('accepted','declined','quota')),
            reason     TEXT NOT NULL DEFAULT ''
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS relay_journal_ts_idx "
                 "ON relay_journal(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS relay_journal_req_idx "
                 "ON relay_journal(requester, ts)")


def _migrate_v15(conn: sqlite3.Connection) -> None:
    """Медиатеки (Б3): сохранённые фильтры над videos.

    Медиатека - не копия строк, а именованный набор правил: пресет задаёт
    вид (фильмы/сериалы/музыка/фото/смешанная), filter_json - спецификация
    из app/library_filters.py (схема версионируется), sort_json - сортировка,
    position - порядок вкладок. UNIQUE(name): две вкладки с одним именем -
    это всегда ошибка, а не feature. Таблица только добавляется: старые
    данные и запросы видят базу как раньше.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS libraries (
            id          INTEGER PRIMARY KEY,
            name        TEXT NOT NULL,
            preset      TEXT NOT NULL DEFAULT 'mixed'
                        CHECK (preset IN ('movies','shows','music',
                                          'photos','mixed')),
            filter_json TEXT NOT NULL,
            sort_json   TEXT,
            position    INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            UNIQUE (name)
        );
        """
    )


# Схема videos на v16: та же таблица, но media_kind принимает ещё и 'image'
# (медиатека «Фотографии», лица на фото). SQLite не меняет CHECK через ALTER -
# только перестройка таблицы, см. _migrate_v16.
_VIDEOS_V16 = """
CREATE TABLE IF NOT EXISTS videos_v16 (
    id            INTEGER PRIMARY KEY,
    key           TEXT NOT NULL UNIQUE,
    platform      TEXT NOT NULL,
    remote_id     TEXT NOT NULL,
    channel_id    INTEGER REFERENCES channels(id) ON DELETE SET NULL,
    title         TEXT,
    description   TEXT,
    uploaded_at   TEXT,
    duration_s    INTEGER,
    view_count    INTEGER,
    category      TEXT,
    webpage_url   TEXT,
    thumb_url     TEXT,
    thumb_path    TEXT,
    raw_json      TEXT,
    origin        TEXT NOT NULL DEFAULT 'yt-dlp',
    status        TEXT NOT NULL DEFAULT 'known'
                  CHECK (status IN ('known','queued','downloading',
                                    'downloaded','failed','missing',
                                    'unavailable','detached')),
    first_seen_at TEXT NOT NULL,
    downloaded_at TEXT,
    updated_at    TEXT NOT NULL,
    user_rating   INTEGER,
    user_tags     TEXT,
    watched_at    TEXT,
    notes         TEXT,
    detached_from TEXT,
    target_storage_id TEXT REFERENCES storages(id),
    last_error    TEXT,
    like_count    INTEGER,
    comment_count INTEGER,
    synced_at     TEXT,
    media_kind    TEXT NOT NULL DEFAULT 'video'
                  CHECK (media_kind IN ('video','audio','image'))
);
"""

# Индексы и FTS-триггеры падают вместе с таблицей videos: их надо воссоздать
# явно. videos_audio_idx - частичный индекс v13, он обязан пережить v16.
_VIDEOS_V16_RESTORE = """
CREATE INDEX IF NOT EXISTS videos_channel_idx ON videos(channel_id);
CREATE INDEX IF NOT EXISTS videos_status_idx  ON videos(status);
CREATE INDEX IF NOT EXISTS videos_title_idx   ON videos(title);
CREATE INDEX IF NOT EXISTS videos_date_idx    ON videos(uploaded_at);
CREATE INDEX IF NOT EXISTS videos_audio_idx   ON videos(id)
    WHERE media_kind='audio';

CREATE TRIGGER IF NOT EXISTS videos_fts_ai AFTER INSERT ON videos BEGIN
    INSERT INTO videos_fts(rowid, title, description, user_tags)
    VALUES (new.id, coalesce(new.title,''),
            coalesce(new.description,''), coalesce(new.user_tags,''));
END;

CREATE TRIGGER IF NOT EXISTS videos_fts_ad AFTER DELETE ON videos BEGIN
    INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
    VALUES ('delete', old.id, coalesce(old.title,''),
            coalesce(old.description,''), coalesce(old.user_tags,''));
END;

CREATE TRIGGER IF NOT EXISTS videos_fts_au
    AFTER UPDATE OF title, description, user_tags ON videos BEGIN
    INSERT INTO videos_fts(videos_fts, rowid, title, description, user_tags)
    VALUES ('delete', old.id, coalesce(old.title,''),
            coalesce(old.description,''), coalesce(old.user_tags,''));
    INSERT INTO videos_fts(rowid, title, description, user_tags)
    VALUES (new.id, coalesce(new.title,''),
            coalesce(new.description,''), coalesce(new.user_tags,''));
END;
"""


def _migrate_v16(conn: sqlite3.Connection) -> None:
    """media_kind='image' в CHECK: перестройка videos (фото-медиатека, лица).

    SQLite не умеет менять CHECK через ALTER - только пересоздание таблицы.
    Опасность та же, что в v2 (_rebuild_videos): DROP TABLE родителя при
    включённых внешних ключах делает неявный DELETE FROM, и files,
    playlist_items, pending_items, video_tags, collection_items ушли бы по
    CASCADE. Поэтому сначала commit (PRAGMA внутри транзакции молча не
    применяется), потом ключи выключаются на всю операцию, и только потом
    старая таблица удаляется.

    Переносятся ВСЕ колонки и значения: список колонок берётся из
    PRAGMA table_info, а не пишется руками - забытая колонка была бы тихой
    потерей данных. После RENAME восстанавливаются индексы и FTS-триггеры.

    Идемпотентность: обрыв между DROP videos и RENAME доделывается повтором
    (копия уже лежит в videos_v16); полный повтор просто перестраивает заново.
    """
    if not _table_exists(conn, "videos") and _table_exists(conn, "videos_v16"):
        conn.execute("ALTER TABLE videos_v16 RENAME TO videos")
        conn.executescript(_VIDEOS_V16_RESTORE)
        return
    conn.commit()
    had_fk = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS videos_v16")
        conn.executescript(_VIDEOS_V16)
        columns = ", ".join(row[1] for row in
                            conn.execute("PRAGMA table_info(videos)"))
        conn.execute(
            f"INSERT INTO videos_v16 ({columns}) SELECT {columns} FROM videos")
        conn.execute("DROP TABLE videos")
        conn.execute("ALTER TABLE videos_v16 RENAME TO videos")
        conn.executescript(_VIDEOS_V16_RESTORE)
        conn.commit()
    finally:
        # Возвращаем то, что было: миграция не должна менять режим соединения.
        conn.execute(f"PRAGMA foreign_keys={'ON' if had_fk else 'OFF'}")


def _migrate_v17(conn: sqlite3.Connection) -> None:
    """Лица (Ф1): персоны, найденные лица и кэш скана файлов.

    Только новые таблицы - старая база после шага видит всё как раньше.

    persons - человек, к которому относят лица; hidden прячет персону из
    списков, cover_face_id - выбранная обложка (без FK: обложка может
    меняться независимо от лица).

    faces - одно найденное лицо: рамка (bbox_json), эмбеддинг и его модель.
    person_id NULL = лицо ещё не отнесено к персоне, assigned_by говорит,
    кто отнёс (cluster | manual). UNIQUE(file_id, frame_ts, bbox_json) не
    даёт сохранить одно и то же лицо дважды при повторе скана. Удаление
    файла или видео уносит лицо (CASCADE - лицо без источника бессмысленно),
    удаление персоны - только отвязывает (SET NULL: сами лица нужны).

    face_files - кэш «этот файл уже просканирован»: size/mtime/model
    отвечают, можно ли верить результату, frames/faces - его итоги.

    Идемпотентность: все объекты IF NOT EXISTS - обрыв на середине
    лечится повтором шага.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS persons (
            id            INTEGER PRIMARY KEY,
            name          TEXT,
            hidden        INTEGER NOT NULL DEFAULT 0,
            cover_face_id INTEGER,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS faces (
            id              INTEGER PRIMARY KEY,
            file_id         INTEGER NOT NULL REFERENCES files(id)
                                    ON DELETE CASCADE,
            video_id        INTEGER NOT NULL REFERENCES videos(id)
                                    ON DELETE CASCADE,
            frame_ts        REAL,
            bbox_json       TEXT NOT NULL,
            det_score       REAL,
            embedding       BLOB NOT NULL,
            embedding_model TEXT NOT NULL,
            crop_path       TEXT,
            person_id       INTEGER REFERENCES persons(id)
                                    ON DELETE SET NULL,
            assigned_by     TEXT NOT NULL DEFAULT 'cluster',
            created_at      TEXT NOT NULL,
            UNIQUE (file_id, frame_ts, bbox_json)
        );
        CREATE INDEX IF NOT EXISTS faces_video_idx  ON faces(video_id);
        CREATE INDEX IF NOT EXISTS faces_person_idx ON faces(person_id);
        CREATE INDEX IF NOT EXISTS faces_file_idx   ON faces(file_id);
        CREATE TABLE IF NOT EXISTS face_files (
            file_id   INTEGER PRIMARY KEY REFERENCES files(id)
                              ON DELETE CASCADE,
            size      INTEGER,
            mtime     REAL,
            model     TEXT NOT NULL,
            frames    INTEGER NOT NULL DEFAULT 0,
            faces     INTEGER NOT NULL DEFAULT 0,
            scanned_at TEXT NOT NULL,
            note      TEXT
        );
        """
    )


def _migrate_v18(conn: sqlite3.Connection) -> None:
    """Одноразовые nonce relay-запросов (анти-replay канала /request).

    Таблица раньше жила в app/mesh/relay.py и создавалась лениво при
    первом запросе: схема в двух местах, а «таблицы может не быть» -
    состояние, которое приходилось помнить каждому читателю. Теперь её
    создаёт миграция, как и остальные таблицы.

    Схема ровно та, что был у ленивого DDL, - существующие базы с уже
    созданной таблицей ничего не теряют: nonce - первичный ключ (повтор
    вставки = повтор запроса), ts - UTC-метка ISO с Z, по ней prune
    забывает nonce старше окна подписи. Индексов не было и не нужно:
    выборки идут по PK или полным сканом маленькой таблицы.

    Идемпотентность: IF NOT EXISTS - обрыв на середине лечится повтором.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS relay_nonces (
            nonce TEXT PRIMARY KEY,
            ts    TEXT NOT NULL)""")


def _migrate_v19(conn: sqlite3.Connection) -> None:
    """Водяной знак снимков каталогов: свежесть зеркала (B3).

    mesh_catalog хранит строки, но не помнит, какой снимок применён
    последним: без этого более старый подписанный снимок (потерянный
    пакет, повтор после перезапуска, откат часов участника) удалял бы
    строки, которых в нём «ещё нет». Одна строка на origin - метка
    generated_at последнего применённого снимка; addr/fetched_at - для
    разбора «откуда и когда».

    Идемпотентность: IF NOT EXISTS - обрыв на середине лечится повтором.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS mesh_catalog_snapshots (
            origin       TEXT PRIMARY KEY,
            generated_at TEXT NOT NULL,
            addr         TEXT NOT NULL DEFAULT '',
            fetched_at   TEXT NOT NULL)""")


def _migrate_v20(conn: sqlite3.Connection) -> None:
    """История аватарок видео и каналов: версии не перезаписываются.

    До этого шага текущая картинка жила одним указателем
    (videos.thumb_path / channels.avatar_path) и строкой files по пути:
    новая версия по тому же пути затирала старую. avatar_history хранит
    каждую версию отдельной строкой, is_current отмечает показываемую.
    Уникальность по sha256 не даёт плодить дубли одной картинки; индекс
    по (subject_kind, subject_id, captured_at) - порядок «от новых».

    Бэкфилл: текущая обложка каждого видео (первая строка files
    kind='thumbnail', missing=0 - та же, что отдаёт get_thumb) и текущий
    channels.avatar_path становятся первой версией is_current=1. Хеш
    берём готовый (files.hash) или считаем по файлу; файла нет - sha256
    остаётся NULL, версия всё равно видна в истории.

    Идемпотентность: IF NOT EXISTS и проверка дубля перед вставкой -
    обрыв на середине лечится повтором, не плодя версий.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS avatar_history (
            id           INTEGER PRIMARY KEY,
            subject_kind TEXT CHECK (subject_kind IN ('video','channel')),
            subject_id   INTEGER NOT NULL,
            path         TEXT NOT NULL,
            source_url   TEXT,
            sha256       TEXT,
            captured_at  TEXT NOT NULL,
            is_current   INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS avatar_history_sha_idx
            ON avatar_history(subject_kind, subject_id, sha256)""")
    conn.execute("""
        CREATE INDEX IF NOT EXISTS avatar_history_subject_idx
            ON avatar_history(subject_kind, subject_id, captured_at)""")
    _backfill_avatar_history(conn)


def _backfill_avatar_history(conn: sqlite3.Connection) -> None:
    """Текущие обложки и аватары -> первые версии истории (миграция v20)."""
    captured_at = now_iso()
    # Одна версия на видео: get_thumb показывает первую строку по id.
    for row in conn.execute(
            """SELECT f.video_id, f.path, f.hash, v.thumb_url
                 FROM files f JOIN videos v ON v.id = f.video_id
                WHERE f.kind='thumbnail' AND f.missing=0
                  AND f.id = (SELECT MIN(f2.id) FROM files f2
                               WHERE f2.video_id = f.video_id
                                 AND f2.kind='thumbnail' AND f2.missing=0)
             ORDER BY f.video_id"""):
        _backfill_avatar(
            conn, "video", row["video_id"], row["path"], row["thumb_url"],
            avatars.normalize_sha256(row["hash"])
            or avatars.sha256_file(row["path"]), captured_at)
    # channels.avatar_path - имя файла в профиле, не полный путь.
    for row in conn.execute(
            """SELECT id, avatar_path, raw_json FROM channels
                WHERE avatar_path IS NOT NULL AND avatar_path <> ''
             ORDER BY id"""):
        _backfill_avatar(
            conn, "channel", row["id"], row["avatar_path"],
            avatars.url_from_raw(row["raw_json"]),
            avatars.sha256_file(avatars.avatar_path(row["avatar_path"])),
            captured_at)


def _backfill_avatar(conn: sqlite3.Connection, kind: str, subject_id: int,
                     path: str, source_url: str | None,
                     digest: str | None, captured_at: str) -> None:
    """Одна версия бэкфилла, если такой ещё нет (повтор шага безопасен)."""
    if digest:
        exists = conn.execute(
            """SELECT 1 FROM avatar_history
                WHERE subject_kind=? AND subject_id=? AND sha256=?""",
            (kind, subject_id, digest)).fetchone()
    else:
        exists = conn.execute(
            """SELECT 1 FROM avatar_history
                WHERE subject_kind=? AND subject_id=? AND path=?
                  AND sha256 IS NULL""",
            (kind, subject_id, path)).fetchone()
    if exists:
        return
    conn.execute(
        """INSERT INTO avatar_history
               (subject_kind, subject_id, path, source_url, sha256,
                captured_at, is_current)
           VALUES (?,?,?,?,?,?,1)""",
        (kind, subject_id, path, source_url, digest, captured_at))


def _migrate_v21(conn: sqlite3.Connection) -> None:
    """Адрес источника в журнале relay: квота не обходится новым ключом.

    Ключ Ed25519 бесплатен - запросчик мог генерировать новый на каждый
    запрос, и квота «на запросчика» никогда бы не исчерпалась. Адрес
    источника - то, что менять дорого, поэтому счётчики считаются и по
    нему тоже (relay.usage), а журнал хранит его рядом с ключом.

    Идемпотентность: _add_column проверяет наличие колонки; индексы -
    IF NOT EXISTS (обрыв на середине лечится повтором).
    """
    _add_column(conn, "relay_journal", "source TEXT NOT NULL DEFAULT ''")
    conn.execute("CREATE INDEX IF NOT EXISTS relay_journal_src_idx "
                 "ON relay_journal(source, ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS relay_journal_dec_idx "
                 "ON relay_journal(decision, id)")


def _migrate_v22(conn: sqlite3.Connection) -> None:
    """Индекс каталога по remote_id и узкий FTS-триггер (замеры 11.12).

    catalog_list отвечает «есть ли это видео у меня» подзапросом
    COUNT(*) по videos(remote_id) на КАЖДУЮ строку зеркала каталога. Без
    индекса это полный скан videos на строку: на 100k строк и 200 строках
    каталога - 12-67 с; с индексом - точечный поиск, 3-4 мс.

    videos_fts_au переписывал строку FTS на ЛЮБОЙ UPDATE videos, включая
    смену статуса очередью и сканом (5000 смен статуса - 271 мс). В FTS
    лежат только title, description, user_tags - триггер сужен до них
    (45 мс). Старый триггер уже существует в базах пользователей, поэтому
    его надо пересоздать: IF NOT EXISTS в _migrate_v1 его не заменит.

    Идемпотентность: IF NOT EXISTS у индекса; DROP IF EXISTS + CREATE у
    триггера - обрыв на середине лечится повтором шага.
    """
    conn.execute("CREATE INDEX IF NOT EXISTS videos_remote_idx "
                 "ON videos(remote_id)")
    conn.execute("DROP TRIGGER IF EXISTS videos_fts_au")
    conn.execute(
        """CREATE TRIGGER videos_fts_au
               AFTER UPDATE OF title, description, user_tags ON videos BEGIN
               INSERT INTO videos_fts(videos_fts, rowid, title, description,
                                      user_tags)
               VALUES ('delete', old.id, coalesce(old.title,''),
                       coalesce(old.description,''), coalesce(old.user_tags,''));
               INSERT INTO videos_fts(rowid, title, description, user_tags)
               VALUES (new.id, coalesce(new.title,''),
                       coalesce(new.description,''), coalesce(new.user_tags,''));
           END""")


def _migrate_v23(conn: sqlite3.Connection) -> None:
    """Задания субтитров (S2): ASR/перевод с кэшем по хешу исходника.

    Задание - не очередь загрузки, а единица работы отдельного воркера
    субтитров: какой исходник, каким движком и с какими настройками уже
    обработан. UNIQUE-ключ и есть ключ кэша: одинаковый исходник, вид,
    язык, движок, версия и настройки дают ровно одну строку - повторный
    запрос возвращает готовый результат, а не плодит версии. source_hash -
    sha256 исходника (инкрементальность по содержимому), settings_hash -
    отпечаток настроек, engine_version - версия движка/модели.

    Внешние ключи: удаление видео уносит задания (CASCADE - задание без
    видео бессмысленно); удаление исходного или выходного файла только
    отвязывает (SET NULL - история задания нужна дольше строки files).

    source_lang у ASR может быть NULL (язык не задан). В UNIQUE SQLite
    NULL-ы считаются разными, поэтому помощники repo нормализуют его в '' -
    иначе идемпотентность держалась бы только на чтении.

    Идемпотентность: IF NOT EXISTS - обрыв на середине лечится повтором.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS subtitle_jobs (
            id             INTEGER PRIMARY KEY,
            video_id       INTEGER NOT NULL REFERENCES videos(id)
                                   ON DELETE CASCADE,
            source_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
            output_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
            kind           TEXT NOT NULL CHECK (kind IN ('asr','mt')),
            lang           TEXT NOT NULL,
            source_lang    TEXT,
            engine         TEXT NOT NULL,
            engine_version TEXT NOT NULL,
            settings_hash  TEXT NOT NULL,
            source_hash    TEXT NOT NULL,
            status         TEXT NOT NULL DEFAULT 'queued'
                           CHECK (status IN ('queued','running','done',
                                             'failed','cancelled','skipped')),
            error          TEXT,
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            UNIQUE (source_hash, kind, lang, source_lang, engine,
                    engine_version, settings_hash)
        );
        CREATE INDEX IF NOT EXISTS subtitle_jobs_video_idx
            ON subtitle_jobs(video_id);
        CREATE INDEX IF NOT EXISTS subtitle_jobs_output_idx
            ON subtitle_jobs(output_file_id);
        """
    )


def _migrate_v24(conn: sqlite3.Connection) -> None:
    """Тип источника 'tag' - лента тега/каталога как обычный источник (L3.3).

    CHECK в SQLite меняется только пересозданием таблицы (как v9 для
    'video'): копируем ВСЕ колонки по PRAGMA table_info, id сохраняется -
    playlist_items ссылаются на него. DROP старой таблицы при выключенных
    внешних ключах (иначе playlist_items ушёл бы каскадом), имя возвращается
    RENAME'ом с legacy_alter_table=ON - так ссылки playlist_items остаются
    на имя «playlists».

    Идемпотентность: обрыв после DROP playlists доделывается повтором
    (готовая копия уже лежит в playlists_v24_new); полный повтор просто
    перестраивает заново.
    """
    if (not _table_exists(conn, "playlists")
            and _table_exists(conn, "playlists_v24_new")):
        conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            conn.execute("ALTER TABLE playlists_v24_new RENAME TO playlists")
        finally:
            conn.execute("PRAGMA legacy_alter_table = OFF")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS playlists_channel_idx "
            "ON playlists(channel_id)")
        return
    had_fk = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS playlists_v24_new")
        conn.execute(
            """
        CREATE TABLE playlists_v24_new (
            id             INTEGER PRIMARY KEY,
            platform       TEXT NOT NULL,
            remote_id      TEXT NOT NULL,
            title          TEXT,
            description    TEXT,
            channel_id     INTEGER REFERENCES channels(id) ON DELETE SET NULL,
            kind           TEXT NOT NULL DEFAULT 'remote'
                           CHECK (kind IN ('uploads','remote','local','mix',
                                           'video','tag')),
            url            TEXT,
            item_count     INTEGER,
            sync_mode      TEXT NOT NULL DEFAULT 'partial'
                           CHECK (sync_mode IN ('full','partial','manual')),
            raw_json       TEXT,
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            last_synced_at TEXT,
            storage_id     TEXT,
            account_id     TEXT,
            UNIQUE (platform, remote_id)
        );
        """
        )
        # Колонки берутся из живой таблицы: забытая колонка была бы тихой
        # потерей данных (v16 сделал так же для videos).
        columns = ", ".join(row[1] for row in
                            conn.execute("PRAGMA table_info(playlists)"))
        conn.execute(
            f"INSERT INTO playlists_v24_new ({columns}) "
            f"SELECT {columns} FROM playlists")
        conn.execute("DROP TABLE playlists")
        conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            conn.execute("ALTER TABLE playlists_v24_new RENAME TO playlists")
        finally:
            conn.execute("PRAGMA legacy_alter_table = OFF")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS playlists_channel_idx "
            "ON playlists(channel_id)")
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if had_fk else 'OFF'}")


# Порядок важен: номер версии = индекс + 1.
MIGRATIONS = (_migrate_v1, _migrate_v2, _migrate_v3, _migrate_v4,
               _migrate_v5, _migrate_v6, _migrate_v7, _migrate_v8,
              _migrate_v9, _migrate_v10, _migrate_v11, _migrate_v12,
              _migrate_v13, _migrate_v14, _migrate_v15, _migrate_v16,
              _migrate_v17, _migrate_v18, _migrate_v19, _migrate_v20,
              _migrate_v21, _migrate_v22, _migrate_v23, _migrate_v24)


class Database:
    """Соединения на поток + миграции на старте."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        # (поток, соединение): поток умер - соединение закрывается (см. conn).
        self._all: list[tuple[threading.Thread, sqlite3.Connection]] = []
        self._registry_lock = threading.Lock()
        self._migrate_lock = threading.Lock()
        self.migrate()

    @property
    def conn(self) -> sqlite3.Connection:
        """Соединение текущего потока (создаётся лениво, свои настройки).

        isolation_level=None (autocommit): каждая запись сразу на диске.
        Это принципиально - в неявной транзакции запись воркера висела бы
        незакоммиченной и держала RESERVED-лок на файле, блокируя запись из
        другого потока (симптом: «database is locked» спустя busy_timeout).

        Многооперационная атомарность - через transaction(), а не через
        неявную транзакцию драйвера.

        check_same_thread=False: соединения всё равно используются строго
        в своём потоке (threading.local), но close() в конце работы должен
        уметь закрыть и те, что открыл фоновый воркер.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(str(self.path), timeout=30.0,
                                   isolation_level=None,
                                   check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
            # Юникод-регистронезависимость для сортировки: встроенные
            # COLLATE NOCASE и lower() SQLite понимают только ASCII, а
            # названия в основном кириллические (casefold решает весь
            # юникод, включая «а» vs «А»).
            conn.create_function(
                "nlow", 1,
                lambda value: value.casefold() if isinstance(value, str)
                else value)
            with self._registry_lock:
                # Потоки слушателей и воркеров умирают после обработки, но
                # соединение, положенное в реестр «навсегда», держало бы файл
                # базы открытым до конца процесса. Чужие соединения мёртвых
                # потоков закрываются здесь, своё - в close_thread() в конце
                # обработки (сервер делает это в _Handler.finish).
                self._prune_dead_locked()
                self._all.append((threading.current_thread(), conn))
            self._local.conn = conn
        return conn

    def _prune_dead_locked(self) -> None:
        """Закрыть соединения потоков, которых уже нет (замок уже взят)."""
        alive: list[tuple[threading.Thread, sqlite3.Connection]] = []
        for thread, conn in self._all:
            if thread.is_alive():
                alive.append((thread, conn))
                continue
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - закрытие не должно падать
                pass
        self._all = alive

    def close_thread(self) -> None:
        """Закрыть соединение текущего потока: обработка закончена.

        Вызывается в конце работы потока (HTTP-обработчик соединения,
        фоновый воркер): соединение не остаётся в реестре до конца процесса.
        Идемпотентно: повторный вызов ничего не делает.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            return
        self._local.conn = None
        with self._registry_lock:
            self._all = [entry for entry in self._all if entry[1] is not conn]
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - закрытие не должно падать
            pass

    @contextmanager
    def transaction(self):
        """Явная транзакция: COMMIT в конце, ROLLBACK при исключении.

        Нужна фазе C добавления плейлиста: стадии отдаются в UI по ходу,
        но падение или «Отмена» на любой из них обязаны откатить всё.

        BEGIN IMMEDIATE, а не BEGIN: отложенная транзакция сначала читает,
        а при первой записи апгрейдится до пишущей - и если между чтением и
        записью другой поток успел закоммитить, SQLite в WAL отдаёт
        SQLITE_BUSY ("database is locked") МГНОВЕННО, не дожидаясь
        busy_timeout: busy-обработчик для этого конфликта снимков не
        вызывается. С IMMEDIATE пишущий лок берётся сразу, и ожидание идёт
        честно по busy_timeout. Воспроизведено гонкой «проверка хранилищ на
        старте + синк сразу после запуска».
        """
        conn = self.conn
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:  # закрытый/битый коннект и так уже мёртв
                pass
            raise
        else:
            conn.execute("COMMIT")

    def migrate(self) -> None:
        """Применить недостающие миграции.

        Атомарность между схемой и user_version не гарантируется
        (executescript коммитит сам), поэтому все объекты в миграциях
        создаются с IF NOT EXISTS: обрыв на середине лечится повторным
        прогоном той же миграции, а не откатом.
        """
        with self._migrate_lock:
            conn = self.conn
            current = int(conn.execute("PRAGMA user_version").fetchone()[0])
            for version, step in enumerate(MIGRATIONS, start=1):
                if version > current:
                    step(conn)
                    conn.execute(f"PRAGMA user_version = {version}")

    def close(self) -> None:
        """Закрыть все соединения, включая те, что открыл фоновый воркер.

        Иначе файл базы остаётся занятым (на Windows это молча ломает
        удаление профиля и «зависшие» бэкапы).
        """
        with self._registry_lock:
            conns, self._all = [conn for _thread, conn in self._all], []
        for conn in conns:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - закрытие не должно падать
                pass
        self._local.conn = None
