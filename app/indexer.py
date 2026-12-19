"""Скан библиотеки: папки -> строки индекса.

Зачем вообще скан, если есть загрузка: пользователь приходит с уже
накопленными файлами (папки Synfronia, NAS, внешние диски), и индекс
должен знать про них сразу. Порядок опознавания одного файла выстроен
от дешёвого к дорогому:

    1. путь уже известен        -> просто освежить размер/время (без чтения)
    2. sidecar post.json        -> полная правда о файле, дороже всего читать
    3. ID площадки в имени      -> множество из 11 символов, сверяется с БД
    4. точное совпадение имени  -> «title» из файла = title из индекса
    5. хеш содержимого          -> файл переезжал: тот же хеш, новый путь
    6. ничего не подошло        -> честный импорт platform='local'

Шаги 2-4 не читают содержимое файла, поэтому опознание большинства
библиотеки укладывается в секунды; хеш считается только там, где без
него определить личность нечем.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import aggregate, audio as audio_mod, repo, storages as storages_mod
from .metadata import PLATFORM, normalize_video, video_key
from .util import (CHUNK_SIZE, SIDECAR_SUFFIX, chunked, norm_title, now_iso,
                   sanitize_name)

# Расширения, которые считаем видео (индексируются как kind='video').
MEDIA_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".wmv",
             ".ts", ".mpg", ".mpeg", ".ogv", ".3gp", ".vob"}
# Аудио (E0): тот же порядок опознания, но строка получает media_kind='audio'.
# Набор отдельный: видео-список остаётся прежним, а старые видео-строки
# скан не правит (см. _index_one).
AUDIO_EXT = audio_mod.AUDIO_EXT
# Изображения (фото): тоже отдельный набор (media_kind='image'), файл при
# этом пишется ролью kind='video' - `kind` это роль файла в записи, а тип
# дорожки живёт на строке (прецедент аудио, см. _register_media).
IMAGE_EXT = audio_mod.IMAGE_EXT
SUB_EXT = {".srt", ".vtt", ".ass", ".ssa", ".sub"}
THUMB_EXT = {".jpg", ".jpeg", ".png", ".webp", ".avif"}

# Токен из тех же символов, что и ID площадки (11 штук у YouTube).
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{11,}")
# Суффиксы, которыми площадки/парсеры дописывают имя: их надо снять,
# прежде чем сравнивать с названием из индекса.
_TITLE_SUFFIXES = (" - youtube", " (official)", " - официальный видео")

HASH_CHUNK = 1024 * 1024
# Файлов на одну транзакцию записи. 200 - это сотни строк индекса на один
# COMMIT (fsync), но ещё короткая пауза для чужого писателя: транзакция
# коммитится перед каждым чтением содержимого файла (см. _WriteBatch).
SCAN_BATCH = 200


class _WriteBatch:
    """Соединение скана: записи - одной транзакцией на пачку файлов.

    В autocommit каждая строка индекса - отдельный COMMIT: на пачке файлов
    это сотни fsync (замер: 3000 record_file - 544 мс). Здесь записи идут
    в общей транзакции, но она НЕ держится, пока скан читает содержимое
    файла (сайдкар, хеш, аудио-метки): flush() коммитит накопленное, а
    первая следующая запись снова открывает BEGIN IMMEDIATE. Так
    транзакция охватывает только записи, а не чтения.

    Обёртка, а не явные BEGIN/COMMIT в код-местах: _index_one и repo.*
    продолжают звать conn.execute и не знают о пачке. Читать через
    обёртку можно (она просто проходит в соединение): свои
    незакоммиченные записи видны тому же соединению.
    """

    _WRITE_HEADS = ("INSERT", "UPDATE", "DELETE", "REPLACE",
                    "CREATE", "DROP", "ALTER")

    def __init__(self, conn):
        self._conn = conn
        self._open = False

    def flush(self) -> None:
        """Закоммитить пачку (перед чтением файла или в конце)."""
        if self._open:
            self._conn.execute("COMMIT")
            self._open = False

    def execute(self, sql, parameters=()):
        head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        if head in self._WRITE_HEADS and not self._open:
            self._conn.execute("BEGIN IMMEDIATE")
            self._open = True
        return self._conn.execute(sql, parameters)


def _flush(conn) -> None:
    """COMMIT пачки перед чтением файла (у обычного соединения - no-op)."""
    flush = getattr(conn, "flush", None)
    if flush is not None:
        flush()


def file_hash(path: str | Path) -> str:
    """sha256 файла как "sha256:<hex>".

    Префикс - чтобы завтра появился другой алгоритм без миграции: в
    колонке всегда лежит «чем именно» посчитано.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _payload(data: dict) -> dict | None:
    """Payload сайдкара/записи агрегата -> {remote_id, info, hash, ...}.

    Формат терпим к чужим файлам: берём то, что нашли (remote_id сверху
    или внутри info), и не ругаемся на лишние ключи.
    """
    if not isinstance(data, dict):
        return None
    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    remote_id = data.get("remote_id") or info.get("id")
    if not remote_id:
        return None
    merged = dict(info)
    merged.setdefault("id", remote_id)
    for key in ("title", "channel", "channel_id", "uploader", "uploader_id",
                "upload_date", "duration", "view_count", "category",
                "description", "webpage_url", "thumbnail"):
        if key not in merged and key in data:
            merged[key] = data[key]
    # Площадка записи: сайдкар нового образца её несёт; старый - нет, тогда
    # дефолт (youtube) сохраняет прежнее поведение, но не выдумывает чужое.
    platform = str(data.get("platform") or merged.get("platform") or PLATFORM)
    merged.setdefault("platform", platform)
    return {"remote_id": str(remote_id), "platform": platform, "info": merged,
            "hash": data.get("hash"), "downloaded_at": data.get("downloaded_at")}


def read_sidecar(path: str | Path) -> dict | None:
    """post.json рядом с файлом: наше собственное описание загрузки."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return _payload(data)


def rewrite_sidecar(video_path: str | Path, sidecar_path: str | Path) -> None:
    """Поправить путь до видео внутри post.json.

    Сайдкар хранит, к какому файлу он относится: переименование без этой
    правки оставило бы запись, указывающую на несуществующий путь.
    """
    target = str(video_path or "")
    if not target:
        return
    path = Path(sidecar_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return
    if not isinstance(data, dict) or data.get("path") == target:
        return
    data["path"] = target
    try:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # не смог переписать - не беда, скан восстановит сайдкар


def build_sidecar(info: dict, path: str | Path, digest: str | None = None,
                  platform: str | None = None) -> str:
    """post.json для свежескачанного файла (пишет загрузчик в режиме files)."""
    payload = aggregate.build_record(info, path, digest, platform=platform)
    # У пофайлового сайдкара путь полный (исторически): rewrite_sidecar
    # держит его в курсе переименований.
    payload["path"] = str(path)
    return json.dumps(payload, ensure_ascii=False, indent=1)


def _aggregate_sidecar(folder, stem: str, lookups) -> dict | None:
    """Запись из .omnistash.json папки: метаданные без пофайлового сайдкара.

    Файл опознаётся по ID-токену в имени (часть [%(id)s] в шаблоне имени
    обязательна - на неё рассчитано и шаг 3). Кэш папки живёт на весь
    прогон: json перечитывается один раз на каталог, а не на файл.
    """
    videos = aggregate.read(folder, cache=lookups.aggregates)
    if not videos:
        return None
    for token in _TOKEN_RE.findall(stem):
        record = videos.get(token)
        if record is not None:
            return _payload(record)
    return None


def _title_variants(stem: str) -> list[str]:
    """Варианты имени файла для сверки с названием из индекса."""
    base = norm_title(stem)
    variants = [base]
    for suffix in _TITLE_SUFFIXES:
        if base.endswith(suffix):
            variants.append(base[: -len(suffix)].strip())
    # «Название [dQw4w9WgXcQ]»: скобки уже отработал шаг 3, но и без них
    # лишнее в конце мешает - пробуем отрезать хвост в скобках.
    cut = re.sub(r"\s*\[[^\]]{11}\]\s*$", "", base).strip()
    if cut and cut != base:
        variants.append(cut)
    return [v for v in variants if v]


class _Lookups:
    """Индекса памяти, по которым файлы опознаются без чтения содержимого."""

    def __init__(self, conn, compute_hash: bool = True):
        self.by_path: dict[str, dict] = {}
        self.by_hash: dict[str, tuple[int, str]] = {}
        # remote_id -> [(platform, key)]: один и тот же id может быть у
        # разных площадок - привязка только при единственном кандидате.
        self.ids: dict[str, list[tuple[str, str]]] = {}
        self.titles: dict[str, list[int]] = {}
        self.by_key: dict[str, int] = {}
        self.compute_hash = compute_hash
        # Кэш хранилищ на весь прогон: без него record_file на каждом файле
        # читал бы таблицу заново (десятки тысяч лишних запросов).
        self.storages = storages_mod.all_storages(conn, include_detached=True)
        # Кэш агрегатов папок (.omnistash.json): файл читается один раз
        # на папку, а не на каждый найденный в ней файл.
        self.aggregates: dict[str, dict] = {}
        # Папки, чей агрегат уже прочитан (первое чтение - файл, см. _index_one).
        self.aggregate_dirs: set[str] = set()

        for row in conn.execute(
                """SELECT f.path, f.video_id, f.hash, f.size, f.mtime, f.missing,
                          v.key AS vkey, v.remote_id, v.title, v.platform
                     FROM files f JOIN videos v ON v.id=f.video_id
                    WHERE f.kind='video'"""):
            self.by_path[row["path"]] = {"video_id": row["video_id"],
                                         "hash": row["hash"], "size": row["size"],
                                         "mtime": row["mtime"],
                                         "missing": row["missing"]}
            if row["hash"]:
                self.by_hash[row["hash"]] = (row["video_id"], row["path"])

        for row in conn.execute(
                "SELECT id, key, remote_id, title, platform FROM videos"):
            self.by_key[row["key"]] = row["id"]
            if row["platform"] != "local":
                self.ids.setdefault(row["remote_id"], []).append(
                    (row["platform"], row["key"]))
                title = norm_title(row["title"])
                if title:
                    # Две записи с одинаковым названием - совпадение больше
                    # не доказательство: такие имена пропускаем.
                    bucket = self.titles.setdefault(title, [])
                    if row["id"] not in bucket:
                        bucket.append(row["id"])


def _walk(root: Path, recursive: bool, with_stat: bool = True):
    """Обход корня: (путь[, размер, mtime]) по файлам, без симлинков-петель.

    with_stat=False - только подсчёт (первый проход для полосы прогресса):
    stat на 100 000 файлов стоит секунды, а общий итог он не меняет.
    """
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            # скрытые и служебные папки не трогаем (Thumbs.db, $RECYCLE.BIN)
            dirnames[:] = [d for d in dirnames
                           if not d.startswith((".", "$"))]
            for name in filenames:
                path = os.path.join(dirpath, name)
                if not with_stat:
                    yield path, 0, 0.0
                    continue
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                yield path, stat.st_size, stat.st_mtime
    else:
        try:
            entries = list(os.scandir(root))
        except OSError:
            return
        for entry in entries:
            if not entry.is_file():
                continue
            if not with_stat:
                yield entry.path, 0, 0.0
                continue
            try:
                stat = entry.stat()
            except OSError:
                continue
            yield entry.path, stat.st_size, stat.st_mtime


def _attach_aux(conn, video_id: int, media_path: Path, size, mtime, digest,
                storages_list: list[dict] | None = None,
                cover_path: str | None = None) -> None:
    """Сайдкар, субтитры и обложка рядом с видео -> строки files того же видео.

    Обход - os.listdir, а не glob: имена вида «Title [dQw4w9WgXcQ].mp4»
    glob читает как символный класс и молча ничего не находит.

    cover_path - обложка, извлечённая из ТЕГА аудио-файла (кэш в профиле):
    она становится той же строкой kind='thumbnail', что и соседний jpg -
    плитка и карточка показывают её без отдельного пути.
    """
    stem = media_path.stem
    parent = media_path.parent
    sidecar = parent / (stem + SIDECAR_SUFFIX)
    if sidecar.exists():
        try:
            stat = sidecar.stat()
        except OSError:
            stat = None
        if stat:
            repo.record_file(conn, video_id, str(sidecar), "sidecar",
                             size=stat.st_size, mtime=stat.st_mtime,
                             storages_list=storages_list)
    if cover_path:
        _record_cover(conn, video_id, cover_path, storages_list)
    try:
        names = os.listdir(parent)
    except OSError:
        return
    prefix = stem + "."
    for name in names:
        if not name.startswith(prefix) or name == media_path.name:
            continue
        candidate = parent / name
        ext = candidate.suffix.lower()
        if ext in SUB_EXT:
            kind = "subtitle"
        elif ext in THUMB_EXT:
            kind = "thumbnail"
        else:
            continue
        try:
            stat = candidate.stat()
        except OSError:
            continue
        repo.record_file(conn, video_id, str(candidate), kind,
                         size=stat.st_size, mtime=stat.st_mtime,
                         storages_list=storages_list)


def scan(roots, db, *, progress=None, stop=None, compute_hash: bool = True,
         keep_sidecar: bool = True, sidecar_mode: str = "files") -> dict:
    """Переиндексировать корни. Возвращает отчёт (см. ScanReport-словарь).

    progress(done, total, path) - для полосы прогресса; stop - событие,
        по которому скан вежливо останавливается (кнопка «Отмена»);
    keep_sidecar - дописывать ли post.json файлам, у которых его нет
        (самоусиление в режиме files: дешёвая переинициализация при
        следующем переезде);
    sidecar_mode - куда дописывать метаданные при самоусилении: «files» -
        пофайловый post.json, «embed» - запись в .omnistash.json папки.
        Чтение НЕ зависит от режима: скан понимает оба формата всегда,
        поэтому переключение настройки библиотеку не ломает.
    """
    started = time.time()
    report = {"roots": [], "scanned": 0, "added": 0, "bound_sidecar": 0,
              "bound_id": 0, "bound_title": 0, "updated": 0, "unchanged": 0,
              "rebound": 0, "missing": 0, "skipped": 0, "sidecars": 0,
              "duplicates": 0, "possible_moves": 0, "audio": 0, "images": 0,
              "dup_details": [], "move_details": [],
              "errors": [], "stopped": False}

    conn = db.conn
    lookups = _Lookups(conn, compute_hash=compute_hash)
    multi_title = {t for t, ids in lookups.titles.items() if len(ids) > 1}

    active = []
    for root in roots:
        path = str(root.get("path") or "")
        if not root.get("enabled", True) or not path:
            continue
        if not os.path.isdir(path):
            # Недоступный корень НЕ помечает свои файлы пропавшими:
            # отключённый диск - не потеря (см. _mark_missing).
            report["roots"].append({"path": path, "state": "unavailable"})
            continue
        active.append((Path(path), bool(root.get("recursive", True)),
                       root.get("id")))

    # Общий счётчик для полосы: только подсчёт имён, без stat.
    total = 0
    for path, recursive, _sid in active:
        for _file in _walk(path, recursive, with_stat=False):
            total += 1
    if progress:
        progress(0, total, "")

    done = 0
    seen_paths: set[str] = set()
    # Записи скана - пачкой: одна транзакция на SCAN_BATCH файлов вместо
    # COMMIT на строку. Чтения файлов коммитят пачку до себя (_flush).
    batch = _WriteBatch(conn)

    try:
        for root_path, recursive, storage_id in active:
            if stop is not None and stop.is_set():
                report["stopped"] = True
                break
            root_state = {"path": str(root_path), "state": "ok", "files": 0,
                          "missing": 0}
            report["roots"].append(root_state)
            for file_path, size, mtime in _walk(root_path, recursive):
                if stop is not None and stop.is_set():
                    report["stopped"] = True
                    break
                done += 1
                report["scanned"] += 1
                root_state["files"] += 1
                if progress and (done % 20 == 0 or done == total):
                    progress(done, total, file_path)
                seen_paths.add(file_path)

                ext = Path(file_path).suffix.lower()
                kind = audio_mod.media_kind_of(file_path)   # 'audio'/'image' or None
                if ext not in MEDIA_EXT and kind is None:
                    report["skipped"] += 1
                    continue

                try:
                    _index_one(batch, lookups, file_path, size, mtime,
                               compute_hash, multi_title, report, keep_sidecar,
                               sidecar_mode, media_kind=kind or "video")
                except OSError as exc:
                    report["errors"].append(f"{file_path}: {exc}")
                    continue
                if done % SCAN_BATCH == 0:
                    batch.flush()
            if report["stopped"]:
                break
            # Корень пройден: файлы этого корня, которых не было в прогоне,
            # отсутствуют на диске. «Недоступный диск» сюда не попадает -
            # недоступность не должна помечать всю библиотеку потерянной.
            # Пачку коммитим: дальше _mark_missing читает files и пишет свои
            # UPDATE - на границе корня это дёшево и честно (прогресс виден).
            batch.flush()
            missing = _mark_missing(batch, root_path, seen_paths,
                                    storage_id=storage_id)
            report["missing"] += missing
            root_state["missing"] = missing
    finally:
        # В том числе на исключении: незакоммиченная транзакция не должна
        # остаться на соединении, которое переживёт этот вызов.
        batch.flush()

    report["duration_s"] = round(time.time() - started, 2)
    return report


def _selfheal_sidecar(conn, lookups, video_id: int, file_path: str,
                      digest: str | None, *, enabled: bool,
                      compute_hash: bool, report: dict,
                      sidecar_mode: str = "files") -> bool:
    """Дописать метаданные файлу, у которого их нет (самоусиление).

    Переинициализация отвязанной папки стоит ровно столько, сколько в ней
    сайдкаров и записей агрегата: каждая дописанная делает следующий раз
    дешевле и снимает зависимость от имён файлов. Поэтому скан не только
    читает, но и лечит то, что умеет восстановить из индекса.

    sidecar_mode решает, КУДА дописывать: «files» - пофайловый post.json
    (как раньше, его и гасит флаг enabled), «embed» - запись в общий
    .omnistash.json папки. Embed-режим - осознанный выбор настройкой,
    поэтому настройка «не дописывать post.json» его не касается.

    Локальные файлы (platform='local') не получают ни того, ни другого:
    их «личность» - это хеш пути, а не площадочный ID, и read_sidecar
    такое не поймёт.
    """
    row = conn.execute(
        """SELECT v.platform, v.remote_id, v.title, v.description,
                  v.uploaded_at, v.duration_s, v.view_count, v.category,
                  v.webpage_url, v.thumb_url, v.channel_id,
                  c.title AS channel_title, c.remote_id AS channel_remote_id
             FROM videos v LEFT JOIN channels c ON c.id = v.channel_id
            WHERE v.id=?""", (video_id,)).fetchone()
    if not row or row["platform"] == "local":
        return False

    # Дальше - файловые операции (чтение/запись сайдкара, агрегат): пачку
    # записей коммитим до них.
    _flush(conn)
    media = Path(file_path)
    folder = media.parent
    sidecar = media.with_suffix(SIDECAR_SUFFIX)   # "x.mp4" -> "x.post.json"
    embed = sidecar_mode == "embed"
    if not embed:
        if not enabled or sidecar.exists():
            return False

    if digest is None and compute_hash:
        try:
            digest = file_hash(file_path)
        except OSError:
            digest = None

    channel_id = row["channel_remote_id"] or ""
    info = {
        "id": row["remote_id"], "title": row["title"],
        "description": row["description"],
        "upload_date": (row["uploaded_at"] or "").replace("-", "") or None,
        "duration": row["duration_s"], "view_count": row["view_count"],
        "category": row["category"], "webpage_url": row["webpage_url"],
        "thumbnail": row["thumb_url"],
        "channel": row["channel_title"],
        "channel_id": channel_id if channel_id.startswith("UC") else None,
    }

    if embed:
        # Запись уже есть - лечить нечего, если только её хеш не устарел
        # (файл перекодили/перезаписали руками: тогда освежаем запись).
        current = aggregate.find(folder, row["remote_id"],
                                 cache=lookups.aggregates)
        if current is not None and (
                not compute_hash or current.get("hash") == digest):
            return False
        try:
            aggregate.write_record(
                folder, row["remote_id"],
                aggregate.build_record(info, file_path, digest),
                cache=lookups.aggregates)
        except OSError:
            return False
        report["sidecars"] += 1
        return True

    try:
        sidecar.write_text(build_sidecar(info, file_path, digest),
                           encoding="utf-8")
        stat = sidecar.stat()
    except OSError:
        return False
    # Регистрируем сразу: _attach_aux ниже (или следующий скан) найдёт его.
    repo.record_file(conn, video_id, str(sidecar), "sidecar",
                     size=stat.st_size, mtime=stat.st_mtime,
                     storages_list=lookups.storages)
    report["sidecars"] += 1
    return True


DETAIL_LIMIT = 100          # сколько деталей дублей/переездов отдаём в отчёт


def _storage_label(lookups, path: str) -> str:
    """Метка хранилища, в котором лежал (или лежит) указанный путь."""
    storage, _rel = storages_mod.split_path(lookups.storages, path)
    return storage.get("label") if storage else ""


def _video_title(conn, video_id: int) -> str | None:
    """Название для отчёта (спрашиваем только когда деталь реально пишем)."""
    row = conn.execute("SELECT title FROM videos WHERE id=?", (video_id,)).fetchone()
    return row["title"] if row else None


def _ensure_hash(conn, lookups, file_path: str, video_id: int,
                 compute_hash: bool) -> str | None:
    """Гарантировать хеш файла в индексе: без него не работает ни поиск
    копий в другой папке, ни определение переезда.

    Файлы, привязанные по ID или названию, иначе оставались бы без хеша
    (он считается только при локальном импорте) - и копия лежала бы себе
    спокойно в двух хранилищах, никому не мешая.
    """
    if not compute_hash:
        return None
    row = conn.execute("SELECT hash FROM files WHERE path=? AND kind='video'",
                       (file_path,)).fetchone()
    if row and row["hash"]:
        return row["hash"]
    _flush(conn)                      # хеш читает файл - вне транзакции пачки
    try:
        digest = file_hash(file_path)
    except OSError:
        return None
    conn.execute("UPDATE files SET hash=? WHERE path=? AND kind='video'",
                 (digest, file_path))
    lookups.by_hash[digest] = (video_id, file_path)
    return digest


def _hash_case(lookups, old_path: str) -> str:
    """Как понимать совпадение хеша: "moved" / "copy" / "maybe".

    "maybe" - старое хранилище недоступно, выключено или отвязано: глазами
    проверить нечем, поэтому НЕ гадаем и не двигаем записи молча - файл
    получает свою строку, а вопрос уходит в отчёт («похоже на переезд»).
    Догадка здесь хуже честной неопределённости: неверный переезд
    оставляет бы в индексе путь, которого на диске уже нет.
    """
    storage, _rel = storages_mod.split_path(lookups.storages, old_path)
    if storage is not None:
        # Известное хранилище обязано быть живым, иначе проверить нечем.
        if storage.get("status") != "active" or not storage.get("enabled", 1):
            return "maybe"
        if not storage.get("available"):
            return "maybe"
    # Путь вне хранилищ (или живое хранилище): решает сам файл.
    try:
        return "copy" if os.path.exists(old_path) else "moved"
    except OSError:
        return "maybe"


def _index_one(conn, lookups: _Lookups, file_path: str, size: int, mtime: float,
               compute_hash: bool, multi_title: set[str], report: dict,
               keep_sidecar: bool = True, sidecar_mode: str = "files",
               media_kind: str = "video") -> str:
    """Опознать один файл и записать его в индекс. Возвращает исход."""
    audio = media_kind == "audio"
    image = media_kind == "image"
    known = lookups.by_path.get(file_path)
    if known is not None and known["size"] == size and known["mtime"] == mtime:
        # Ничего не поменялось: пишем только если файл «пропал» и вернулся -
        # лишний UPDATE на каждом файле писал бы WAL впустую.
        if known.get("missing"):
            conn.execute("UPDATE files SET missing=0 WHERE path=?", (file_path,))
            conn.execute(
                """UPDATE videos SET status='downloaded', updated_at=?
                   WHERE id=? AND status='missing'""",
                (now_iso(), known["video_id"]))
            report["updated"] += 1
        else:
            report["unchanged"] += 1
        return "same"

    # Метки аудио-файла читаем только здесь: для файлов «как есть» они уже
    # лежат в своей строке files (fast-path выше возвращает "same"), поэтому
    # лишнего чтения на весь скан не появляется. Длительность и обложка -
    # из самого файла (см. app/audio.py), честные NULL без ffprobe.
    meta = None
    meta_json = None
    cover_path = None
    if audio:
        _flush(conn)                  # метки читаются из файла
        meta = audio_mod.audio_meta(file_path)
        meta_json = audio_mod.dumps(meta)
        cover_path = meta.get("cover_path")
        report["audio"] += 1
    elif image:
        # Пиксели и EXIF не читаем: размеры/дата съёмки в этом шаге честно
        # «не получены» (format_json пуст, duration_s NULL) - тяжёлая
        # работа с изображением будет отдельным шагом, не сканом.
        report["images"] += 1

    media_path = Path(file_path)
    stem = media_path.stem

    def heal(video_id: int, path: str, digest: str | None) -> None:
        """Самоусиление: дописать метаданные опознанному файлу (см. выше)."""
        _selfheal_sidecar(conn, lookups, video_id, path, digest,
                          enabled=keep_sidecar, compute_hash=compute_hash,
                          report=report, sidecar_mode=sidecar_mode)

    # 2. sidecar - полная правда о файле: post.json рядом или запись
    #    из агрегата папки (.omnistash.json, режим «всё в видео»).
    sidecar_path = media_path.parent / (stem + SIDECAR_SUFFIX)
    sidecar = None
    if sidecar_path.is_file():        # проверка - stat, чтение - файл
        _flush(conn)
        sidecar = read_sidecar(sidecar_path)
    origin = "sidecar"
    if sidecar is None:
        folder = str(media_path.parent)
        if folder not in lookups.aggregate_dirs:
            # Первое чтение агрегата папки - тоже файл; дальше он в кэше.
            # Нет файла - и коммитить не перед чем (проверка - stat).
            lookups.aggregate_dirs.add(folder)
            if (media_path.parent / aggregate.FILENAME).is_file():
                _flush(conn)
        sidecar = _aggregate_sidecar(media_path.parent, stem, lookups)
        origin = "aggregate"
    if sidecar:
        platform = str(sidecar.get("platform") or PLATFORM)
        data = normalize_video(sidecar["info"], platform=platform,
                               origin=origin)
        if not data.get("remote_id"):
            data["remote_id"] = sidecar["remote_id"]
            data["key"] = video_key(platform, sidecar["remote_id"])
        vid, created = repo.upsert_video(conn, data, full=True)
        if vid:
            _register_media(conn, vid, file_path, size, mtime, None,
                            lookups.storages, format_json=meta_json)
            # Тип строки ставим ТОЛЬКО новой строке: существующую видео-
            # строку скан не меняет - у неё могла лежать и видекопия.
            if created and media_kind != "video":
                repo.set_media_kind(conn, vid, media_kind)
            if audio:
                _apply_audio_duration(conn, vid, meta)
            _attach_aux(conn, vid, media_path, size, mtime, None,
                       lookups.storages, cover_path=cover_path)
            report["bound_sidecar"] += 1
            lookups.by_path[file_path] = {"video_id": vid, "hash": sidecar.get("hash"),
                                          "size": size, "mtime": mtime}
            return "sidecar"

    # 3. ID площадки токеном в имени файла
    for token in _TOKEN_RE.findall(stem):
        candidates = lookups.ids.get(token)
        if not candidates or len(candidates) > 1:
            # Тот же id у нескольких строк (разные площадки) - чья это
            # копия, не угадываем: прежний код слепо строил youtube-ключ
            # и мог привязать файл к чужой строке.
            continue
        vid = lookups.by_key.get(candidates[0][1])
        if vid:
            _register_media(conn, vid, file_path, size, mtime, None,
                            lookups.storages, format_json=meta_json)
            digest_for_sidecar = _ensure_hash(conn, lookups, file_path, vid,
                                              compute_hash)
            heal(vid, file_path, digest_for_sidecar)
            if audio:
                _apply_audio_duration(conn, vid, meta)
            _attach_aux(conn, vid, media_path, size, mtime, None,
                        lookups.storages, cover_path=cover_path)
            report["bound_id"] += 1
            lookups.by_path[file_path] = {"video_id": vid, "hash": None,
                                          "size": size, "mtime": mtime}
            return "id"

    # 4. точное совпадение с названием из индекса
    for variant in _title_variants(stem):
        ids = lookups.titles.get(variant)
        if not ids or variant in multi_title:
            continue
        vid = ids[0]
        _register_media(conn, vid, file_path, size, mtime, None,
                        lookups.storages, format_json=meta_json)
        heal(vid, file_path, _ensure_hash(conn, lookups, file_path, vid,
                                          compute_hash))
        if audio:
            _apply_audio_duration(conn, vid, meta)
        _attach_aux(conn, vid, media_path, size, mtime, None,
                    lookups.storages, cover_path=cover_path)
        report["bound_title"] += 1
        lookups.by_path[file_path] = {"video_id": vid, "hash": None,
                                      "size": size, "mtime": mtime}
        return "title"

    # Путь был известен, но размер/время разошлись: содержимое изменил
    # кто-то другой - привязываем новый файл к той же записи.
    if known is not None:
        vid = known["video_id"]
        _register_media(conn, vid, file_path, size, mtime, None,
                        lookups.storages, format_json=meta_json)
        heal(vid, file_path, _ensure_hash(conn, lookups, file_path, vid,
                                          compute_hash))
        if audio:
            _apply_audio_duration(conn, vid, meta)
        if cover_path:
            _record_cover(conn, vid, cover_path, lookups.storages)
        report["updated"] += 1
        lookups.by_path[file_path] = {"video_id": vid, "hash": known["hash"],
                                      "size": size, "mtime": mtime}
        return "changed"

    # 5. хеш: файл мог переезжать - а мог стать просто копией.
    #    Три исхода, и путать их нельзя: строка «уехала» за файлом (переезд),
    #    файл получил СВОЮ строку (честная копия) или старое хранилище
    #    недоступно и решать может только человек (вероятный переезд).
    digest = None
    if compute_hash:
        _flush(conn)                  # хеш читает содержимое файла
        try:
            digest = file_hash(file_path)
        except OSError as exc:
            report["errors"].append(f"{file_path}: {exc}")
        if digest and digest in lookups.by_hash:
            vid, old_path = lookups.by_hash[digest]
            case = _hash_case(lookups, old_path)
            storage, rel = storages_mod.split_path(lookups.storages, file_path)
            if case == "moved":
                # Старый путь пропал, хранилище живо: это переезд.
                # Строка едет за файлом, дубль не появляется.
                conn.execute(
                    "UPDATE files SET path=?, storage_id=?, rel_path=?, size=?, "
                    "mtime=?, missing=0 WHERE video_id=? AND hash=? AND path=?",
                    (file_path, storage["id"] if storage else None,
                     rel if storage else None, size, mtime, vid, digest, old_path))
                report["rebound"] += 1
            else:
                # Строка остаётся на старом месте, файл получает свою: так
                # индекс честен в обоих случаях («лежит где лежал» + «есть
                # ещё и тут»), а разбор - в отчёте.
                repo.record_file(conn, vid, file_path, "video", size=size,
                                 mtime=mtime, digest=digest,
                                 format_json=meta_json,
                                 storages_list=lookups.storages)
                if case == "copy":
                    report["duplicates"] += 1
                    if len(report["dup_details"]) < DETAIL_LIMIT:
                        report["dup_details"].append(
                            {"video_id": vid, "path": file_path,
                             "other": old_path,
                             "title": _video_title(conn, vid)})
                else:
                    report["possible_moves"] += 1
                    if len(report["move_details"]) < DETAIL_LIMIT:
                        report["move_details"].append(
                            {"video_id": vid, "path": file_path,
                             "other": old_path, "title": _video_title(conn, vid),
                             "from": _storage_label(lookups, old_path)})
            lookups.by_path[file_path] = {"video_id": vid, "hash": digest,
                                          "size": size, "mtime": mtime}
            heal(vid, file_path, digest)
            if audio:
                _apply_audio_duration(conn, vid, meta)
            _attach_aux(conn, vid, media_path, size, mtime, digest,
                       lookups.storages, cover_path=cover_path)
            return "hash"

    # 6. ничего не подошло - честный импорт без площадочной личности
    vid = repo.insert_local_video(
        conn, title=sanitize_name(stem), path=file_path,
        size=size, mtime=mtime, digest=digest,
        storages_list=lookups.storages, media_kind=media_kind,
        duration_s=(meta or {}).get("duration_s"), format_json=meta_json)
    _attach_aux(conn, vid, media_path, size, mtime, digest,
                lookups.storages, cover_path=cover_path)
    if digest:
        lookups.by_hash[digest] = (vid, file_path)
    lookups.by_path[file_path] = {"video_id": vid, "hash": digest,
                                  "size": size, "mtime": mtime}
    report["added"] += 1
    return "local"


def _register_media(conn, video_id: int, file_path: str, size: int,
                    mtime: float, digest: str | None,
                    storages_list: list[dict] | None = None,
                    format_json: str | None = None) -> None:
    """Привязать медиафайл к записи (и снять с неё флаг «пропало»).

    Вся логика - в repo.record_file: туда же сводится привязка к хранилищу
    (storage_id/rel_path) и перевод статуса в downloaded. Аудио- и
    изображение-файлы лежат той же строкой kind='video': `kind` описывает
    роль файла в записи (это её дорожка), а тип дорожки - на самой строке
    (videos.media_kind: video/audio/image).
    """
    repo.record_file(conn, video_id, file_path, "video", size=size,
                     mtime=mtime, digest=digest, format_json=format_json,
                     storages_list=storages_list)


def _record_cover(conn, video_id: int, cover_path: str,
                  storages_list: list[dict] | None = None) -> None:
    """Обложку из тега аудио -> строка files(kind='thumbnail').

    Картинка лежит в кэше профиля (app.audio.cover_dir), а не рядом с
    файлом пользователя: библиотека человека не обрастает файлами, которых
    он не просил. Без обложки вызывающий ничего не пишет.
    """
    # record_file для обложки архивирует картинку (копия в профиль) -
    # это файловые операции, не только INSERT: коммитим пачку до них.
    _flush(conn)
    try:
        stat = os.stat(cover_path)
    except OSError:
        return
    repo.record_file(conn, video_id, cover_path, "thumbnail",
                     size=stat.st_size, mtime=stat.st_mtime,
                     storages_list=storages_list)


def _apply_audio_duration(conn, video_id: int, meta: dict | None) -> None:
    """Длительность из probe аудио - строке audio-типа, если она пуста.

    Строка-видео остаётся нетронутой (у неё свои метки площадки), строка
    audio получает честную длительность файла: без ffprobe meta=None и
    duration_s=None - колонка stays NULL, карточка скажет «не получена».
    """
    duration = (meta or {}).get("duration_s")
    if duration is None:
        return
    conn.execute(
        "UPDATE videos SET duration_s=? WHERE id=? AND media_kind='audio'"
        " AND duration_s IS NULL", (int(duration), video_id))


# Размер пачки для IN (...); имя _MISSING_CHUNK читают тесты.
_MISSING_CHUNK = CHUNK_SIZE


def _mark_missing(conn, root_path: Path, seen: set[str],
                  storage_id: str | None = None) -> int:
    """Файлы этого корня, не встреченные в прогоне, пометить пропавшими.

    Предпочтительен storage_id (индекс, без LIKE); префикс остаётся
    запасным путём для вызовов, где хранилище неизвестно. Вызывается только
    для доступных и включённых корней - недоступный носитель не должен
    разом пометить тысячи файлов потерянными.

    Пачками: UPDATE на каждый пропавший файл и COUNT на каждое видео -
    это тысячи отдельных запросов на большой библиотеке. Вместо них один
    UPDATE на чанк путей и одно условие для строк видео: запись уходит в
    «пропало» только когда у неё не осталось ни одного целого видео-файла.
    """
    if storage_id:
        rows = conn.execute(
            """SELECT f.path, f.video_id FROM files f
                WHERE f.kind='video' AND f.missing=0 AND f.storage_id=?""",
            (storage_id,)).fetchall()
    else:
        prefix = str(root_path).rstrip(os.sep) + os.sep
        rows = conn.execute(
            """SELECT f.path, f.video_id FROM files f
                WHERE f.kind='video' AND f.missing=0 AND f.path LIKE ?""",
            (prefix + "%",)).fetchall()
    lost = [row["path"] for row in rows if row["path"] not in seen]
    if not lost:
        return 0
    lost_paths = set(lost)
    touched = sorted({row["video_id"] for row in rows
                      if row["path"] in lost_paths})

    for chunk in chunked(lost):
        marks = ",".join("?" * len(chunk))
        conn.execute(f"UPDATE files SET missing=1 WHERE path IN ({marks})", chunk)

    # Одно условие на чанк videos вместо COUNT+UPDATE на каждое видео.
    gone: list[int] = []
    for chunk in chunked(touched):
        marks = ",".join("?" * len(chunk))
        gone += [row["video_id"] for row in conn.execute(
            f"""SELECT video_id FROM files
                WHERE kind='video' AND video_id IN ({marks})
                GROUP BY video_id
                HAVING SUM(CASE WHEN missing=0 THEN 1 ELSE 0 END) = 0""", chunk)]
    stamp = now_iso()
    for chunk in chunked(gone):
        marks = ",".join("?" * len(chunk))
        conn.execute(
            f"UPDATE videos SET status='missing', updated_at=? "
            f"WHERE status='downloaded' AND id IN ({marks})",
            [stamp, *chunk])
    return len(lost)


def headless_scan() -> int:
    """`python omnistash.py --scan`: переиндексация без окна (для watchdog)."""
    from . import settings
    from .db import Database

    db = Database()
    roots = [row for row in storages_mod.all_storages(db.conn)
             if row.get("enabled", 1)]
    if not roots:
        print("Нет хранилищ: добавьте папку в настройках.")
        return 1
    config = settings.load()

    def progress(done, total, path):
        if done % 200 == 0 or done == total:
            print(f"[{done}/{total}] {path}", flush=True)

    report = scan(roots, db, progress=progress,
                  compute_hash=bool(config.get("compute_hash", True)),
                  keep_sidecar=bool(config.get("keep_sidecar", True)),
                  sidecar_mode=str(config.get("sidecar_mode") or "files"))
    print(json.dumps({k: v for k, v in report.items() if k != "roots"},
                     ensure_ascii=False, indent=2))
    return 0 if not report["errors"] else 2
