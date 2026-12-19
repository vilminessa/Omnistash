"""План добавления и его принятие: счётчики, стадии, идемпотентность."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import repo
from app.db import Database


def entry(remote_id, title, position, channel_id=None, channel_title=None,
          unavailable=False):
    """Плоская запись плейлиста - ровно то, что отдаёт metadata.flat_entry."""
    channel = None
    if channel_id or channel_title:
        channel = {"platform": "youtube", "remote_id": channel_id,
                   "title": channel_title, "handle": None, "url": None,
                   "fallback": not channel_id}
    return {"position": position, "remote_id": remote_id, "title": title,
            "duration_s": 100 + position, "uploaded_at": None,
            "view_count": None, "unavailable": unavailable,
            "webpage_url": f"https://youtu.be/{remote_id}",
            "channel": channel}


def snapshot(entries, playlist_id="PLtest000000000000000000000001", kind="remote"):
    return {
        "playlist": {"platform": "youtube", "remote_id": playlist_id,
                     "title": "Тестовый плейлист", "description": None,
                     "kind": kind, "url": f"https://youtube.com/playlist?list={playlist_id}",
                     "item_count": len(entries), "raw_json": "{}", "channel": None},
        "entries": entries,
    }


class RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmp.name) / "library.db")
        self.conn = self.db.conn

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def counts(self, table):
        return self.conn.execute(f"SELECT COUNT(*) n FROM {table}").fetchone()["n"]


class TestPlanDiff(RepoCase):
    def test_new_playlist(self):
        snap = snapshot([
            entry("vid000000001", "Первое", 1, "UCaaaaaaaaaaaaaaaaaaaaaa", "Автор"),
            entry("vid000000002", "Второе", 2, "UCaaaaaaaaaaaaaaaaaaaaaa", "Автор"),
            entry("vid000000003", "Третье", 3, "UCbbbbbbbbbbbbbbbbbbbbbb", "Второй"),
        ])
        plan = repo.plan_diff(self.conn, snap)
        counts = plan["counts"]
        self.assertEqual(counts["new_videos"], 3)
        self.assertEqual(counts["new_channels"], 2)
        self.assertEqual(counts["links_to_create"], 3)
        self.assertEqual(counts["known_videos"], 0)
        self.assertFalse(plan["playlist"]["exists"])
        # Диалог обязан показывать счётчики, но не оставлять следов.
        self.assertEqual(self.counts("videos"), 0)
        self.assertEqual(self.counts("playlists"), 0)

    def test_unavailable_and_dupes_counted_separately(self):
        snap = snapshot([
            entry("vid000000001", "Ок", 1),
            entry("vid000000001", "Ок же", 2),          # дубль внутри снапшота
            entry(None, "Приватное", 3, unavailable=True),
        ])
        counts = repo.plan_diff(self.conn, snap)["counts"]
        self.assertEqual(counts["new_videos"], 1)
        self.assertEqual(counts["dupes"], 1)
        self.assertEqual(counts["skipped"], 1)

    def test_known_videos_are_only_linked(self):
        snap = snapshot([entry("vid000000001", "Один", 1)])
        repo.commit_plan(self.conn, snap, repo.plan_diff(self.conn, snap))
        plan = repo.plan_diff(self.conn, snap)
        self.assertEqual(plan["counts"]["new_videos"], 0)
        self.assertEqual(plan["counts"]["known_videos"], 1)
        self.assertEqual(plan["counts"]["links_existing"], 1)
        self.assertEqual(plan["counts"]["links_to_create"], 0)
        self.assertTrue(plan["playlist"]["exists"])


class TestCommit(RepoCase):
    def commit(self, snap):
        return repo.commit_plan(self.conn, snap, repo.plan_diff(self.conn, snap))

    def test_creates_in_stage_order(self):
        snap = snapshot([
            entry("vid000000001", "Первое", 1, "UCaaaaaaaaaaaaaaaaaaaaaa", "Автор"),
            entry("vid000000002", "Второе", 2, "UCaaaaaaaaaaaaaaaaaaaaaa", "Автор"),
        ])
        stages = []
        stats = repo.commit_plan(self.conn, snap, repo.plan_diff(self.conn, snap),
                                 on_stage=lambda *a: stages.append(a))
        self.assertEqual(self.counts("playlists"), 1)
        self.assertEqual(self.counts("channels"), 1)
        self.assertEqual(self.counts("videos"), 2)
        self.assertEqual(self.counts("playlist_items"), 2)
        self.assertEqual(stats["new_videos"], 2)
        # Чек-лист видел все четыре стадии и завершил их.
        names = [s[0] for s in stages]
        for stage in ("playlist", "channels", "videos", "links"):
            self.assertIn(stage, names)
        self.assertEqual(stages[-1][1], "done")

    def test_statuses_start_known(self):
        snap = snapshot([entry("vid000000001", "Одно", 1)])
        self.commit(snap)
        rows = repo.list_videos(self.conn)["rows"]
        self.assertEqual(rows[0]["status"], "known")
        self.assertEqual(rows[0]["status_label"], "в индексе")

    def test_positions_and_idempotency(self):
        snap = snapshot([entry(f"vid{i:09d}", f"V{i}", i) for i in range(1, 4)])
        self.commit(snap)
        self.commit(snap)   # повторный запуск после сбоя не плодит дубли
        self.assertEqual(self.counts("videos"), 3)
        self.assertEqual(self.counts("playlist_items"), 3)
        positions = [r["position"] for r in self.conn.execute(
            "SELECT position FROM playlist_items ORDER BY position")]
        self.assertEqual(positions, [1, 2, 3])

    def test_removed_entry_keeps_file_but_marks_item(self):
        self.commit(snapshot([
            entry("vid000000001", "Один", 1),
            entry("vid000000002", "Два", 2),
            entry("vid000000003", "Три", 3),
        ]))
        smaller = snapshot([
            entry("vid000000001", "Один", 1),
            entry("vid000000002", "Два", 2),
        ])
        repo.commit_plan(self.conn, smaller, repo.plan_diff(self.conn, smaller))
        # Пропавшее видео остаётся в библиотеке, связь помечена убывшей.
        self.assertEqual(self.counts("videos"), 3)
        removed = self.conn.execute(
            "SELECT COUNT(*) n FROM playlist_items WHERE removed_at IS NOT NULL"
        ).fetchone()["n"]
        self.assertEqual(removed, 1)

    def test_thin_metadata_does_not_clobber_rich(self):
        snap = snapshot([entry("vid000000001", "Название", 1)])
        self.commit(snap)
        rich = {"title": "Название", "description": "полное описание",
                "raw_json": '{"deep": "значение"}', "remote_id": "vid000000001"}
        repo.upsert_video(self.conn, rich, full=True)
        # Синк приносит тонкий набор из плоской записи - богатый не должен
        # пропасть.
        self.commit(snap)
        row = self.conn.execute(
            "SELECT raw_json, description FROM videos WHERE remote_id='vid000000001'"
        ).fetchone()
        self.assertEqual(row["raw_json"], '{"deep": "значение"}')
        self.assertEqual(row["description"], "полное описание")

    def test_holes_do_not_mark_removed(self):
        # Дырка (недоступное без remote_id) делает сверку «выпавших»
        # неопределённой: отличить «ролик выпал» от «его не смогли
        # прочитать» нельзя - не гадаем, removed не трогаем.
        self.commit(snapshot([
            entry("vid000000001", "Один", 1),
            entry("vid000000002", "Два", 2),
        ]))
        with_hole = snapshot([
            entry("vid000000001", "Один", 1),
            {"position": 2, "remote_id": None, "title": None,
             "duration_s": None, "view_count": None, "unavailable": True,
             "webpage_url": None, "channel": None},
        ])
        stats = repo.commit_plan(self.conn, with_hole,
                                 repo.plan_diff(self.conn, with_hole))
        self.assertEqual(stats["removed"], 0)
        self.assertEqual(stats["holes"], 1)
        alive = self.conn.execute(
            "SELECT COUNT(*) n FROM playlist_items WHERE removed_at IS NULL"
        ).fetchone()["n"]
        self.assertEqual(alive, 2, "связи не должны помечаться убывшими")

    def test_unavailable_marker_removed_on_sync(self):
        # Строка помечена «удалено», но синк снова принёс её данные:
        # метка снимается - скачанное остаётся «скачанным», без файла -
        # снова «в индексе». Файл и данные не трогаются.
        snap = snapshot([entry("vid000000001", "Вернулось", 1)])
        self.commit(snap)
        vid = self.conn.execute(
            "SELECT id FROM videos WHERE remote_id='vid000000001'"
        ).fetchone()["id"]
        repo.record_file(self.conn, vid, "D:/lib/x.mp4", "video",
                         size=10, mtime=1.0)

        self.conn.execute("UPDATE videos SET status='unavailable' WHERE id=?",
                          (vid,))
        self.commit(snap)
        row = self.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()
        self.assertEqual(row["status"], "downloaded",
                         "скачанное+вернувшееся снова скачано")

        self.conn.execute("UPDATE videos SET status='unavailable' WHERE id=?",
                          (vid,))
        self.conn.execute("DELETE FROM files WHERE video_id=?", (vid,))
        self.commit(snap)
        row = self.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()
        self.assertEqual(row["status"], "known",
                         "без файла - снова просто в индексе")

    def test_sync_stamps_synced_at_and_metrics(self):
        # Полная запись (новый синк) приносит счётчики, дату выхода и
        # обложку; synced_at честно помечает «данные пришли с площадки».
        rich = dict(entry("vid000000001", "Полное", 1))
        rich.update({"uploaded_at": "2021-06-04", "view_count": 100,
                     "like_count": 42, "comment_count": 7,
                     "thumb": "https://i.ytimg.com/x.jpg",
                     "description": "Описание",
                     "raw": json.dumps({"id": "vid000000001",
                                        "like_count": 42})})
        self.commit(snapshot([rich]))
        row = dict(self.conn.execute(
            "SELECT * FROM videos WHERE remote_id='vid000000001'").fetchone())
        self.assertEqual(row["like_count"], 42)
        self.assertEqual(row["comment_count"], 7)
        self.assertEqual(row["uploaded_at"], "2021-06-04")
        self.assertEqual(row["thumb_url"], "https://i.ytimg.com/x.jpg")
        self.assertEqual(row["description"], "Описание")
        self.assertTrue(row["synced_at"], "время синка должно записаться")
        self.assertIn('"like_count": 42', row["raw_json"])

    def test_sync_never_touches_local_fields(self):
        snap = snapshot([entry("vid000000001", "Одно", 1)])
        self.commit(snap)
        vid = repo.video_id_by_key(self.conn, "youtube:vid000000001")
        self.conn.execute(
            "UPDATE videos SET user_rating=5, user_tags='избранное', "
            "status='downloaded', notes='своё' WHERE id=?", (vid,))
        self.commit(snap)
        row = self.conn.execute(
            "SELECT user_rating, user_tags, status, notes FROM videos WHERE id=?",
            (vid,)).fetchone()
        self.assertEqual(dict(row), {"user_rating": 5, "user_tags": "избранное",
                                     "status": "downloaded", "notes": "своё"})


class TestRead(RepoCase):
    def setUp(self):
        super().setUp()
        snap = snapshot([
            entry("vid000000001", "Ночной дождик", 1, "UCaaaaaaaaaaaaaaaaaaaaaa", "Автор"),
            entry("vid000000002", "Утренний туман", 2, "UCbbbbbbbbbbbbbbbbbbbbbb", "Второй"),
        ])
        repo.commit_plan(self.conn, snap, repo.plan_diff(self.conn, snap))

    def test_stats_and_tree(self):
        stats = repo.stats(self.conn)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["playlists"], 1)
        self.assertEqual(stats["channels"], 2)
        tree = repo.tree(self.conn)
        self.assertEqual(len(tree["channels"]), 2)
        self.assertEqual(tree["playlists"][0]["total"], 2)

    def test_search_by_word(self):
        found = repo.list_videos(self.conn, query="дождик")
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["rows"][0]["title"], "Ночной дождик")

    def test_search_with_fts_syntax_chars(self):
        # Двоеточие и звёздочка в запросе - это синтаксис FTS: ломать не должен.
        self.assertEqual(repo.list_videos(self.conn, query="дождик:*")["total"], 1)

    def test_scope_playlist(self):
        playlist_id = self.conn.execute("SELECT id FROM playlists").fetchone()["id"]
        found = repo.list_videos(self.conn, scope={"type": "playlist", "id": playlist_id})
        self.assertEqual(found["total"], 2)

    def test_pagination(self):
        page = repo.list_videos(self.conn, offset=1, limit=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["rows"]), 1)

    def test_video_detail(self):
        vid = repo.video_id_by_key(self.conn, "youtube:vid000000001")
        detail = repo.video_detail(self.conn, vid)
        self.assertEqual(detail["title"], "Ночной дождик")
        self.assertEqual(detail["channel"], "Автор")
        self.assertEqual(len(detail["playlists"]), 1)

    def test_queue_guards(self):
        with self.assertRaises(ValueError):
            repo.set_status(self.conn, [1], "нет-такого")
        repo.enqueue(self.conn, [repo.video_id_by_key(self.conn, "youtube:vid000000001")])
        self.assertEqual(repo.stats(self.conn)["queued"], 1)
        # Скачанное в очередь не встаёт.
        vid = repo.video_id_by_key(self.conn, "youtube:vid000000002")
        self.conn.execute("UPDATE videos SET status='downloaded' WHERE id=?", (vid,))
        self.assertEqual(repo.enqueue(self.conn, [vid]), 0)


class TestAvatarHistory(RepoCase):
    """Обложка видео - версия картинки: перезапись пути не теряет старую."""

    PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    def setUp(self):
        super().setUp()
        patcher = mock.patch("app.paths.profile_dir",
                             return_value=Path(self._tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.vid, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "key": "youtube:vid000000001", "title": "Видео",
            "raw_json": "{}", "origin": "yt-dlp",
            "thumb_url": "https://i.ytimg.com/vi/x/hq.jpg"})

    def record_cover(self, path: Path, body: bytes) -> None:
        path.write_bytes(body)
        repo.record_file(self.conn, self.vid, str(path), "thumbnail",
                         size=len(body), mtime=1.0)

    def test_new_cover_version_keeps_old_content(self):
        cover = Path(self._tmp.name) / "cover.png"
        second = self.PNG + b"new"
        self.record_cover(cover, self.PNG)
        self.record_cover(cover, second)      # тот же путь перезаписан
        rows = repo.avatar_history(self.conn, "video", self.vid)
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual([row["is_current"] for row in rows], [True, False])
        self.assertEqual(rows[0]["source_url"],
                         "https://i.ytimg.com/vi/x/hq.jpg")
        self.assertNotEqual(rows[0]["path"], rows[1]["path"])
        self.assertEqual(Path(rows[1]["path"]).read_bytes(), self.PNG,
                         "старая обложка потеряна")
        self.assertEqual(Path(rows[0]["path"]).read_bytes(), second)

    def test_duplicate_sha_does_not_grow(self):
        first = Path(self._tmp.name) / "a.png"
        second = Path(self._tmp.name) / "b.png"
        self.record_cover(first, self.PNG)
        self.record_cover(second, self.PNG)   # та же картинка другим путём
        rows = repo.avatar_history(self.conn, "video", self.vid)
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["is_current"], 1)

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            repo.avatar_history(self.conn, "person", 1)


class TestListVideosSort(RepoCase):
    """Сортировка списка: белый список колонок и NULLS LAST."""

    def _seed(self):
        # Альфа: дата первая, счётчики средние; Бета: счётчики больше,
        # дата новее; Гамма: вообще без даты и счётчиков (проверка NULLS).
        def add(remote_id, title, date, views, likes, comments, channel,
                duration):
            repo.upsert_video(self.conn, {
                "platform": "youtube", "remote_id": remote_id,
                "key": f"youtube:{remote_id}", "title": title,
                "uploaded_at": date, "duration_s": duration,
                "view_count": views, "like_count": likes,
                "comment_count": comments, "origin": "yt-dlp",
                "webpage_url": f"https://youtu.be/{remote_id}",
                "channel": {"platform": "youtube",
                            "remote_id": "UC" + channel * 22,
                            "title": channel, "handle": None, "url": None},
            })
        add("vid000000001", "альфа", "2023-01-01", 100, 10, 1, "Автор Б", 100)
        add("vid000000002", "Бета", "2024-06-15", 300, 30, 3, "Автор А", 200)
        add("vid000000003", "Гамма", None, None, None, None, "Автор А", 300)

    def titles(self, **kwargs):
        return [row["title"] for row in
                repo.list_videos(self.conn, **kwargs)["rows"]]

    def test_default_is_date_desc(self):
        self._seed()
        self.assertEqual(self.titles(), ["Бета", "альфа", "Гамма"])

    def test_views_direction_and_nulls_last(self):
        self._seed()
        self.assertEqual(
            self.titles(order={"col": "views", "dir": "desc"}),
            ["Бета", "альфа", "Гамма"])
        # По возрастанию пустые всё равно в конце.
        self.assertEqual(
            self.titles(order={"col": "views", "dir": "asc"}),
            ["альфа", "Бета", "Гамма"])

    def test_metrics_columns_sort(self):
        self._seed()
        self.assertEqual(self.titles(order={"col": "likes", "dir": "desc"})[:2],
                         ["Бета", "альфа"])
        self.assertEqual(self.titles(order={"col": "comments", "dir": "asc"})[:2],
                         ["альфа", "Бета"])


    def test_media_label_names_image_not_video(self):
        """Колонка «Тип»: image - «изображение»; audio/video подписаны как были."""
        for index, kind in enumerate(("video", "audio", "image"), start=1):
            vid, _ = repo.upsert_video(self.conn, {
                "platform": "youtube", "remote_id": f"vid{index:09d}",
                "key": f"youtube:vid{index:09d}", "title": kind})
            if kind != "video":
                repo.set_media_kind(self.conn, vid, kind)
        labels = {row["title"]: row["media_label"]
                  for row in repo.list_videos(self.conn)["rows"]}
        self.assertEqual(labels, {"video": "видео", "audio": "аудио",
                                  "image": "изображение"})
        samples = {row["title"]: row["media_label"]
                   for row in repo.library_preview(self.conn)["samples"]}
        self.assertEqual(samples, labels, "превью медиатеки подписывает тип иначе")

    def test_title_is_case_insensitive(self):
        self._seed()
        # Русская локаль без учёта регистра: «альфа» < «Бета» < «Гамма».
        self.assertEqual(self.titles(order={"col": "title", "dir": "asc"}),
                         ["альфа", "Бета", "Гамма"])

    def test_channel_and_duration_and_status(self):
        self._seed()
        first = repo.list_videos(self.conn, order={"col": "channel", "dir": "asc"},
                                 limit=1)["rows"][0]
        self.assertEqual(first["channel"], "Автор А")   # А < Б, NULLS нет
        self.assertEqual(
            self.titles(order={"col": "duration", "dir": "asc"})[0], "альфа")
        self.assertEqual(
            self.titles(order={"col": "status", "dir": "asc"})[0] is not None, True)

    def test_size_uses_computed_column(self):
        self._seed()
        # Размер - подзапрос по files: даём «Бете» файл.
        vid = self.conn.execute(
            "SELECT id FROM videos WHERE title='Бета'").fetchone()["id"]
        repo.record_file(self.conn, vid, "D:/lib/Бета.mp4", "video",
                         size=500, mtime=1.0)
        rows = repo.list_videos(self.conn, order={"col": "size", "dir": "desc"})["rows"]
        self.assertEqual(rows[0]["title"], "Бета")
        self.assertEqual(rows[0]["size"], 500)

    def test_unknown_column_falls_back_to_default(self):
        self._seed()
        # Ключ из запроса окна не является SQL: мусор молча отвергается,
        # порядок остаётся дефолтным (дата ↓).
        hacked = self.titles(order={"col": "title; DROP TABLE videos", "dir": "asc"})
        self.assertEqual(hacked, ["Бета", "альфа", "Гамма"])
        self.assertEqual(self.counts("videos"), 3, "таблица должна выжить")

    def test_sync_column_sorts(self):
        self._seed()
        self.conn.execute(
            "UPDATE videos SET synced_at='2026-01-01T00:00:00' "
            "WHERE title='Гамма'")
        rows = repo.list_videos(self.conn, order={"col": "sync", "dir": "desc"})["rows"]
        self.assertEqual(rows[0]["title"], "Гамма")



class TestListVideosAudioTags(RepoCase):
    """Музыкальные метки строки для группировки медиатеки (AUDIO_TAG_KEYS)."""

    def _audio(self, name, format_json):
        vid, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": f"vid-{name}",
            "key": f"youtube:vid-{name}", "title": name})
        repo.set_media_kind(self.conn, vid, "audio")
        repo.record_file(self.conn, vid, f"D:/lib/{name}.mp3", "video",
                         size=10, mtime=1.0, format_json=format_json)
        return vid

    def test_tags_come_from_main_file(self):
        self._audio("Трек", json.dumps(
            {"media": "audio", "artist": "Меломан", "album": "Ромашка",
             "track": "3"}))
        row = repo.list_videos(self.conn)["rows"][0]
        self.assertEqual(row["artist"], "Меломан")
        self.assertEqual(row["album"], "Ромашка")
        self.assertEqual(row["track"], "3")

    def test_missing_tags_are_null_not_invented(self):
        self._audio("Без меток", json.dumps({"media": "audio"}))
        row = repo.list_videos(self.conn)["rows"][0]
        for key in repo.AUDIO_TAG_KEYS:
            self.assertIn(key, row, "поле метки обязано быть у каждой строки")
            self.assertIsNone(row[key], "отсутствие метки - null, не выдумано")

    def test_broken_json_does_not_break_list(self):
        self._audio("Битый", "{битый json")
        self._audio("Целый", json.dumps({"artist": "А"}))
        rows = {row["title"]: row for row in repo.list_videos(self.conn)["rows"]}
        self.assertIsNone(rows["Битый"]["artist"])
        self.assertEqual(rows["Целый"]["artist"], "А")

    def test_tags_merge_across_copies(self):
        vid = self._audio("Копия", json.dumps({"album": "Ромашка"}))
        repo.record_file(self.conn, vid, "E:/backup/Копия.mp3", "video",
                         size=10, mtime=1.0,
                         format_json=json.dumps({"artist": "Меломан"}))
        row = repo.list_videos(self.conn)["rows"][0]
        self.assertEqual(row["artist"], "Меломан")
        self.assertEqual(row["album"], "Ромашка")


class TestGroupIds(RepoCase):
    """L1.5: серверный резолв группы «артист/альбом» поверх list_videos.

    Группа может быть шире загруженной окном страницы: id читаются страницами
    до total, метки сверяются тем же правилом, что группировка окна
    (group_headers.dart), а взрослые строки не входят даже без флага.
    """

    def _track(self, name, artist=None, album=None, track=None,
               platform="youtube"):
        vid, _ = repo.upsert_video(self.conn, {
            "platform": platform, "remote_id": f"vid-{name}",
            "key": f"{platform}:vid-{name}", "title": name})
        meta = {"media": "audio"}
        if artist is not None:
            meta["artist"] = artist
        if album is not None:
            meta["album"] = album
        if track is not None:
            meta["track"] = track
        repo.record_file(self.conn, vid, f"D:/lib/{name}.mp3", "video",
                         size=10, mtime=1.0, format_json=json.dumps(meta))
        return vid

    def _links(self, cid):
        return self.conn.execute(
            "SELECT COUNT(*) n FROM collection_items WHERE collection_id=?",
            (cid,)).fetchone()["n"]

    def test_artist_group_reads_all_pages(self):
        ids = [self._track(f"Т{i}", artist="Меломан",
                           album="A" if i % 2 else "B") for i in range(5)]
        got = repo.group_ids(
            self.conn, group={"level": "artist", "artist": "Меломан"}, page=2)
        self.assertEqual(sorted(got["ids"]), sorted(ids),
                         "группа артиста потеряла строки между страницами")
        self.assertEqual(got["total"], 5)

    def test_album_group_is_narrower_than_artist(self):
        romashka = self._track("Р", artist="Меломан", album="Ромашка")
        oduvanchik = self._track("О", artist="Меломан", album="Одуванчик")
        self.assertEqual(
            repo.group_ids(self.conn,
                           group={"level": "album", "artist": "Меломан",
                                  "album": "Ромашка"})["ids"],
            [romashka])
        self.assertEqual(
            sorted(repo.group_ids(
                self.conn, group={"level": "artist", "artist": "Меломан"})["ids"]),
            sorted([romashka, oduvanchik]))

    def test_missing_tag_is_null_not_the_label(self):
        bare = self._track("Без меток")
        tagged = self._track("С меткой", artist="Меломан")
        got = repo.group_ids(self.conn,
                             group={"level": "artist", "artist": None})
        self.assertEqual(got["ids"], [bare],
                         "группа без метки смешалась с артистом")
        self.assertNotIn(tagged, got["ids"])

    def test_spaces_are_not_part_of_the_name(self):
        vid = self._track("Пробелы", artist="  Меломан ")
        self.assertEqual(
            repo.group_ids(self.conn,
                           group={"level": "artist", "artist": "Меломан"})["ids"],
            [vid])

    def test_adult_rows_stay_out_even_without_the_flag(self):
        ok = self._track("Обычное", artist="Меломан")
        self._track("Взрослое", artist="Меломан", platform="pornhub")
        got = repo.group_ids(self.conn,
                             group={"level": "artist", "artist": "Меломан"},
                             exclude_adult=False, platform="pornhub")
        self.assertEqual(got["ids"], [ok],
                         "группа обошла гейт 18+ параметром запроса")

    def test_bad_level_is_named(self):
        with self.assertRaises(ValueError):
            repo.group_ids(self.conn, group={"level": "track", "artist": "X"})

    def test_group_rows_become_exactly_n_links_and_repeat_is_idempotent(self):
        ids = [self._track(f"Т{i}", artist="Меломан", album="Ромашка")
               for i in range(4)]
        cid = repo.collection_create(self.conn, "Папка")
        resolved = repo.group_ids(
            self.conn, group={"level": "album", "artist": "Меломан",
                              "album": "Ромашка"})["ids"]
        self.assertEqual(repo.collection_add(self.conn, cid, resolved), 4)
        self.assertEqual(self._links(cid), len(ids),
                         "N строк группы != N связей collection_items")
        # Повтор идемпотентен: те же строки не дают новых связей.
        self.assertEqual(repo.collection_add(self.conn, cid, resolved), 0)
        self.assertEqual(self._links(cid), len(ids))


class TestAdultExclude(RepoCase):
    """P2: взрослые площадки скрыты из ОБЩЕГО списка (только своей вкладкой)."""

    def _seed(self):
        repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "title": "Обычное", "channel": None})
        repo.upsert_video(self.conn, {
            "platform": "pornhub", "remote_id": "ph00000001",
            "title": "Возрастное", "channel": None})
        repo.upsert_video(self.conn, {
            "platform": "pornhub", "remote_id": "ph00000002",
            "title": "Ещё возрастное", "channel": None})

    def titles(self, **kwargs):
        return [row["title"] for row in
                repo.list_videos(self.conn, **kwargs)["rows"]]

    def test_pool_hides_adult(self):
        self._seed()
        self.assertEqual(self.titles(exclude_adult=True), ["Обычное"])
        # без флага (старое поведение) - всё видно
        self.assertEqual(len(self.titles()), 3)

    def test_platform_view_shows_only_hers(self):
        self._seed()
        adult = self.titles(platform="pornhub")
        self.assertEqual(len(adult), 2)
        self.assertNotIn("Обычное", adult)
        # явный platform сильнее exclude (вкладка площадки работает)
        self.assertEqual(
            len(self.titles(platform="pornhub", exclude_adult=True)), 2)

    def test_tag_filter_stacks_with_exclude(self):
        """P3: теговый фильтр библиотеки стыкуется со скрытием взрослого."""
        self._seed()
        vid = self.conn.execute(
            "SELECT id FROM videos WHERE title='Обычное'").fetchone()["id"]
        repo.set_platform_tags(self.conn, vid, "youtube", ["Музыка"])
        got = repo.list_videos(self.conn, exclude_adult=True, tag="музыка")
        self.assertEqual([r["title"] for r in got["rows"]], ["Обычное"])
        # взрослого с тем же тегом в общем фильтре нет
        ph = self.conn.execute(
            "SELECT id FROM videos WHERE platform='pornhub' LIMIT 1"
        ).fetchone()["id"]
        repo.set_platform_tags(self.conn, ph, "pornhub", ["Музыка"])
        got = repo.list_videos(self.conn, exclude_adult=True, tag="музыка")
        self.assertEqual(got["total"], 1)

class TestCollections(RepoCase):
    """P4/M17: коллекции-папки - межсервисные группы и порядок."""

    def _seed(self):
        self.yt, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "title": "YT видео", "channel": None})
        self.ph, _ = repo.upsert_video(self.conn, {
            "platform": "pornhub", "remote_id": "ph00000001",
            "title": "PH видео", "channel": None})

    def test_create_add_scope_and_remove(self):
        self._seed()
        cid = repo.collection_create(self.conn, "Избранное")
        with self.assertRaises(ValueError):
            repo.collection_create(self.conn, "Избранное")   # дубль
        with self.assertRaises(ValueError):
            repo.collection_create(self.conn, "  ")
        # межсервисный набор: строки из разных площадок в одной папке
        added = repo.collection_add(self.conn, cid,
                                    [self.ph, self.yt, self.ph])
        self.assertEqual(added, 2, "дубль в добавлении игнорируется")
        got = repo.list_videos(self.conn,
                               scope={"type": "collection", "id": cid})
        self.assertEqual(got["total"], 2)
        # порядок добавления (PH первый)
        self.assertEqual(got["rows"][0]["title"], "PH видео")
        removed = repo.collection_remove(self.conn, cid, [self.yt])
        self.assertEqual(removed, 1)
        self.assertEqual(
            repo.list_videos(self.conn,
                             scope={"type": "collection", "id": cid}
                             )["total"], 1)
        # удаление папки не трогает строки видео
        repo.collection_delete(self.conn, cid)
        self.assertEqual(repo.collection_list(self.conn), [])
        rows = self.conn.execute("SELECT COUNT(*) n FROM videos").fetchone()
        self.assertEqual(rows["n"], 2, "строки видео нетронуты")

    def test_tree_carries_collections(self):
        self._seed()
        cid = repo.collection_create(self.conn, "Папка")
        repo.collection_add(self.conn, cid, [self.yt])
        tree = repo.tree(self.conn)
        self.assertEqual(tree["collections"][0]["name"], "Папка")
        self.assertEqual(tree["collections"][0]["total"], 1)


class TestLibraries(RepoCase):
    """Б3/Б6: медиатеки - сохранённые фильтры: CRUD, scope и пересечение."""

    def setUp(self):
        super().setUp()
        self.yt, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "title": "Рок-клип", "channel": None})
        self.ph, _ = repo.upsert_video(self.conn, {
            "platform": "pornhub", "remote_id": "ph00000001",
            "title": "Взрослое", "channel": None})
        self.audio, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000002",
            "title": "Трек", "channel": None, "media_kind": "audio"})
        self.conn.execute("UPDATE videos SET status='downloaded' WHERE id=?",
                          (self.yt,))

    @staticmethod
    def platform_filter(platform):
        return {"version": 1, "rules": [
            {"field": "platform", "op": "in", "values": [platform]}]}

    def test_create_list_get(self):
        lid = repo.library_create(self.conn, "Кино", "movies",
                                  self.platform_filter("youtube"))
        rows = repo.libraries_list(self.conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], lid)
        self.assertEqual(rows[0]["name"], "Кино")
        self.assertEqual(rows[0]["preset"], "movies")
        self.assertEqual(rows[0]["total"], 2, "счётчик - строки по фильтру")
        self.assertEqual(rows[0]["filter"]["rules"][0]["field"], "platform")
        got = repo.library_get(self.conn, lid)
        self.assertEqual(got["name"], "Кино")
        self.assertEqual(got["sort"], None)
        self.assertIsNone(repo.library_get(self.conn, 999))

    def test_create_refusals_are_named(self):
        with self.assertRaises(ValueError) as ctx:
            repo.library_create(self.conn, "  ", "mixed", None)
        self.assertIn("имя", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            repo.library_create(self.conn, "Кино", "podcasts", None)
        self.assertIn("пресет", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            repo.library_create(self.conn, "Кино", "movies",
                                {"rules": [{"field": "evil", "op": "in",
                                            "values": ["x"]}]})
        self.assertIn("evil", str(ctx.exception))
        repo.library_create(self.conn, "Кино", "movies", None)
        with self.assertRaises(ValueError) as ctx:
            repo.library_create(self.conn, "Кино", "movies", None)
        self.assertIn("уже есть", str(ctx.exception))

    def test_edit_only_sent_fields(self):
        lid = repo.library_create(self.conn, "Кино", "movies",
                                  self.platform_filter("youtube"))
        repo.library_edit(self.conn, lid, name="Фильмы", preset="shows",
                          sort={"col": "title", "dir": "asc"}, position=7)
        got = repo.library_get(self.conn, lid)
        self.assertEqual(got["name"], "Фильмы")
        self.assertEqual(got["preset"], "shows")
        self.assertEqual(got["sort"], {"col": "title", "dir": "asc"})
        self.assertEqual(got["position"], 7)
        self.assertEqual(got["filter"]["rules"][0]["values"], ["youtube"],
                         "фильтр не менялся - остался прежним")
        # явный sort=None очищает сортировку, filter={} - пустой фильтр
        repo.library_edit(self.conn, lid, sort=None, filter={})
        got = repo.library_get(self.conn, lid)
        self.assertIsNone(got["sort"])
        self.assertEqual(got["filter"], {})
        with self.assertRaises(ValueError) as ctx:
            repo.library_edit(self.conn, lid, preset="nope")
        self.assertIn("пресет", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            repo.library_edit(self.conn, 999, name="X")
        self.assertIn("не найдена", str(ctx.exception))

    def test_delete(self):
        lid = repo.library_create(self.conn, "Кино", "movies", None)
        self.assertTrue(repo.library_delete(self.conn, lid))
        self.assertFalse(repo.library_delete(self.conn, lid))
        self.assertEqual(repo.libraries_list(self.conn), [])
        # строки видео - не содержимое медиатеки: удаление их не трогает
        self.assertEqual(self.counts("videos"), 3)

    def test_scope_filters_list(self):
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        found = repo.list_videos(self.conn, scope={"type": "library", "id": lid})
        self.assertEqual(found["total"], 2)
        self.assertEqual({row["title"] for row in found["rows"]},
                         {"Рок-клип", "Трек"})
        self.assertEqual(repo.library_count(self.conn, lid), 2)
        # параметры фильтра не задвоены: страница и общий COUNT согласны
        page = repo.list_videos(self.conn, scope={"type": "library", "id": lid},
                                limit=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["rows"]), 1)

    def test_scope_unknown_library_is_named(self):
        with self.assertRaises(ValueError) as ctx:
            repo.list_videos(self.conn, scope={"type": "library", "id": 999})
        self.assertIn("не найдена", str(ctx.exception))
        with self.assertRaises(ValueError):
            repo.library_count(self.conn, 999)

    def test_two_libraries_intersect_by_one_row(self):
        yt = repo.library_create(self.conn, "YT", "mixed",
                                 self.platform_filter("youtube"))
        audio = repo.library_create(self.conn, "Аудио", "music", {
            "version": 1, "rules": [
                {"field": "media_type", "op": "in", "values": ["audio"]}]})
        first = repo.list_videos(self.conn, scope={"type": "library", "id": yt})
        second = repo.list_videos(self.conn, scope={"type": "library", "id": audio})
        self.assertEqual(first["total"], 2)
        self.assertEqual(second["total"], 1)
        common = ({row["id"] for row in first["rows"]}
                  & {row["id"] for row in second["rows"]})
        self.assertEqual(common, {self.audio},
                         "пересечение медиатек - ровно аудио-строка")

    def test_tree_carries_libraries(self):
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        node = repo.tree(self.conn)["libraries"][0]
        self.assertEqual(node, {"id": lid, "name": "YT", "preset": "mixed"},
                         "дерево - узлы навигации без COUNT на каждый poll")

    def test_chip_counter_matches_count_after_rows_change(self):
        """Счётчик полосы чипсов = COUNT после добавления/удаления строк."""
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        self.assertEqual(repo.libraries_list(self.conn)[0]["total"], 2)
        # кэш первого COUNT не должен пережить добавление строки
        extra, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000009",
            "title": "Ещё клип", "channel": None})
        self.assertEqual(repo.libraries_list(self.conn)[0]["total"], 3)
        self.conn.execute("DELETE FROM videos WHERE id=?", (extra,))
        self.assertEqual(repo.libraries_list(self.conn)[0]["total"], 2)
        self.conn.execute("DELETE FROM videos WHERE id=?", (self.yt,))
        self.assertEqual(repo.libraries_list(self.conn)[0]["total"], 1)

    def test_count_cache_invalidated_by_library_change(self):
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        self.assertEqual(repo.library_count(self.conn, lid), 2)
        # смена фильтра - новая выборка, а не старый счётчик
        repo.library_edit(self.conn, lid, filter=self.platform_filter("pornhub"))
        self.assertEqual(repo.library_count(self.conn, lid), 1)
        # создание/удаление медиатеки не оставляет чужого счётчика её id
        other = repo.library_create(self.conn, "PH", "mixed",
                                    self.platform_filter("pornhub"))
        self.assertEqual(repo.library_count(self.conn, other), 1)
        self.assertTrue(repo.library_delete(self.conn, other))
        with self.assertRaises(ValueError):
            repo.library_count(self.conn, other)

    def test_count_cache_sees_other_connection_commits(self):
        """Запись из другого соединения сбрасывает кэш (data_version)."""
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        self.assertEqual(repo.library_count(self.conn, lid), 2)
        other = sqlite3.connect(str(self.db.path))
        try:
            other.execute(
                "INSERT INTO videos (key, platform, remote_id, origin, status, "
                "first_seen_at, updated_at, media_kind) "
                "VALUES ('ext', 'youtube', 'ext1', 'yt-dlp', 'known', "
                "'2026-01-01', '2026-01-01', 'video')")
            other.commit()
            self.assertEqual(repo.library_count(self.conn, lid), 3,
                             "кэш не увидел коммит другого соединения")
        finally:
            other.close()

    def test_count_cache_does_not_leak_between_databases(self):
        """Кэш привязан к соединению: чужая база не отдаёт свой счётчик."""
        lid = repo.library_create(self.conn, "YT", "mixed",
                                  self.platform_filter("youtube"))
        self.assertEqual(repo.library_count(self.conn, lid), 2)
        with tempfile.TemporaryDirectory() as folder:
            other_db = Database(Path(folder) / "other.db")
            try:
                other_lid = repo.library_create(
                    other_db.conn, "YT", "mixed",
                    self.platform_filter("youtube"))
                self.assertEqual(repo.library_count(other_db.conn, other_lid),
                                 0, "пустая база получила чужой счётчик")
            finally:
                other_db.close()

    def test_order_is_by_position(self):
        first = repo.library_create(self.conn, "Первая", "mixed", None)
        second = repo.library_create(self.conn, "Вторая", "mixed", None)
        self.assertEqual([row["id"] for row in repo.libraries_list(self.conn)],
                         [first, second], "новая медиатека - в конец вкладок")
        repo.library_edit(self.conn, second, position=0)
        self.assertEqual([row["id"] for row in repo.libraries_list(self.conn)],
                         [second, first])

    def test_broken_stored_filter_is_named_not_fatal(self):
        lid = repo.library_create(self.conn, "Кино", "movies", None)
        self.conn.execute("UPDATE libraries SET filter_json='{' WHERE id=?",
                          (lid,))
        rows = repo.libraries_list(self.conn)
        self.assertEqual(rows[0]["total"], 0)
        self.assertIn("не JSON", rows[0]["error"])
        # дерево - узлы навигации: битый фильтр называет libraries_list,
        # а не каждый poll (дерево больше не считает COUNT)
        self.assertEqual(repo.tree(self.conn)["libraries"][0],
                         {"id": lid, "name": "Кино", "preset": "movies"})


class TestChannelsRecent(RepoCase):
    """Каналы человека для каталога «новое от каналов» (P3)."""

    def _channel_videos(self, remote_id, title, synced=None, videos=1):
        channel = {"platform": "youtube", "remote_id": remote_id,
                   "title": title, "handle": None,
                   "url": f"https://www.youtube.com/channel/{remote_id}",
                   "fallback": False}
        for index in range(videos):
            repo.upsert_video(self.conn, {
                "platform": "youtube", "remote_id": f"{remote_id}_{index}",
                "title": f"V{index}", "channel": channel}, full=False)
        if synced:
            self.conn.execute(
                "UPDATE videos SET synced_at=? WHERE channel_id IN "
                "(SELECT id FROM channels WHERE remote_id=?)",
                (synced, remote_id))

    def test_order_by_last_sync(self):
        self._channel_videos("UC" + "a" * 22, "Старый", "2026-10-01T00:00:00")
        self._channel_videos("UC" + "b" * 22, "Новый", "2026-10-20T00:00:00")
        rows = repo.channels_recent(self.conn, "youtube")
        self.assertEqual([row["remote_id"] for row in rows],
                         ["UC" + "b" * 22, "UC" + "a" * 22],
                         "свежий синк канала - первым")
        self.assertEqual(rows[0]["n"], 1)

    def test_equal_timestamp_order_is_stable(self):
        """Ничья по одинаковой метке recent разрешает стабильный ключ, а не план.

        Строки, сохранённые одной пачкой, имеют равный recent; без третьего
        ключа ORDER BY ничью решает план SQLite, и разные сборки (локальная и
        GitHub-раннер) показывают каналы в разном порядке. Измерено отказом
        CI run 42213175159: на раннере первым встал канал с недоступной
        лентой, и прогон каталога упал до чтения прочитанного канала
        (test_channels_partial_surfaces_in_status). Один порядок на любой
        машине задаёт c.remote_id.
        """
        same = "2026-10-10T00:00:00"
        self._channel_videos("UC" + "b" * 22, "Второй", same)
        self._channel_videos("UC" + "a" * 22, "Первый", same)
        self._channel_videos("UC" + "c" * 22, "Третий", same)
        first = [row["remote_id"] for row in repo.channels_recent(self.conn, "youtube")]
        again = [row["remote_id"] for row in repo.channels_recent(self.conn, "youtube")]
        self.assertEqual(first, again,
                         "порядок каналов при равной метке не детерминирован между вызовами")
        self.assertEqual(first, ["UC" + "a" * 22, "UC" + "b" * 22, "UC" + "c" * 22],
                         "при равной метке порядок обязан задавать стабильный ключ remote_id")

    def test_channel_without_videos_but_added_as_source(self):
        """Канал добавлен ссылкой (источник-загрузки), видео ещё нет."""
        repo.ensure_playlist(self.conn, {
            "platform": "youtube", "remote_id": "UU" + "c" * 22,
            "title": "Загрузки", "kind": "uploads", "url": "https://x",
            "channel": {"platform": "youtube", "remote_id": "UC" + "d" * 22,
                        "title": "Канал без строк", "handle": None,
                        "url": None, "fallback": False}})
        rows = repo.channels_recent(self.conn, "youtube")
        self.assertEqual([row["remote_id"] for row in rows],
                         ["UC" + "d" * 22])

    def test_platform_filter_and_limit(self):
        self._channel_videos("UC" + "e" * 22, "Y", "2026-10-05T00:00:00",
                             videos=3)
        self._channel_videos("UC" + "f" * 22, "Y2", "2026-10-06T00:00:00")
        rows = repo.channels_recent(self.conn, "youtube", limit=1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["remote_id"], "UC" + "f" * 22)
        self.assertEqual(repo.channels_recent(self.conn, "pornhub"), [])


class TestPersonFilter(RepoCase):
    """Ф6: person_ids/person_mode в list_videos (any/all).

    Раскладка: a - человек 1, b - 1 и 2, c - 2, d - без лиц. Фильтр - это
    EXISTS по faces, а не строка на каждое лицо: COUNT и страница согласны.
    """

    def setUp(self):
        super().setUp()
        self.people = {}
        for name in ("one", "two"):
            cursor = self.conn.execute(
                "INSERT INTO persons (name, hidden, cover_face_id, "
                "created_at, updated_at) VALUES (?,0,NULL,'t','t')", (name,))
            self.people[name] = int(cursor.lastrowid)
        self.videos = {}
        self.files = {}
        for key in ("a", "b", "c", "d"):
            cursor = self.conn.execute(
                "INSERT INTO videos (key, platform, remote_id, status, "
                "first_seen_at, updated_at) VALUES (?,?,?,?,?,?)",
                (f"youtube:{key}", "youtube", key, "downloaded", "t", "t"))
            video_id = int(cursor.lastrowid)
            path = Path(self._tmp.name) / f"{key}.mp4"
            path.write_bytes(b"x")
            stat = path.stat()
            cursor = self.conn.execute(
                "INSERT INTO files (video_id, kind, path, size, mtime) "
                "VALUES (?,?,?,?,?)",
                (video_id, "video", str(path), stat.st_size, stat.st_mtime))
            self.videos[key] = video_id
            self.files[key] = int(cursor.lastrowid)
        self.add_face("a", "one")
        self.add_face("b", "one")
        self.add_face("b", "two")
        self.add_face("c", "two")

    def add_face(self, key, person_name):
        # Уникальность (file_id, frame_ts, bbox_json) - у каждого лица своё.
        self.face_count = getattr(self, "face_count", 0) + 1
        self.conn.execute(
            "INSERT INTO faces (file_id, video_id, frame_ts, bbox_json, "
            "det_score, embedding, embedding_model, person_id, assigned_by, "
            "created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (self.files[key], self.videos[key], float(self.face_count),
             f"[0,0,{self.face_count},1]", 0.9, b"",
             "m", self.people[person_name], "cluster", "t"))

    def ids(self, **kwargs):
        return {row["id"] for row in
                repo.list_videos(self.conn, **kwargs)["rows"]}

    def test_any_is_default(self):
        one, two = self.people["one"], self.people["two"]
        self.assertEqual(self.ids(person_ids=[one]),
                         {self.videos["a"], self.videos["b"]})
        self.assertEqual(self.ids(person_ids=[one, two]),
                         {self.videos["a"], self.videos["b"],
                          self.videos["c"]})
        self.assertEqual(self.ids(person_ids=[one], person_mode="any"),
                         {self.videos["a"], self.videos["b"]})

    def test_all_requires_every_person(self):
        one, two = self.people["one"], self.people["two"]
        self.assertEqual(self.ids(person_ids=[one, two], person_mode="all"),
                         {self.videos["b"]})
        self.assertEqual(self.ids(person_ids=[one], person_mode="all"),
                         {self.videos["a"], self.videos["b"]},
                         "один человек - то же, что any")

    def test_empty_and_unknown_values_do_not_filter(self):
        one = self.people["one"]
        everything = set(self.videos.values())
        self.assertEqual(self.ids(person_ids=[]), everything)
        self.assertEqual(self.ids(person_ids=None), everything)
        self.assertEqual(self.ids(person_ids=["мусор", one]),
                         {self.videos["a"], self.videos["b"]},
                         "мусорный id не отменяет валидный")
        self.assertEqual(self.ids(person_ids=[0, -1]), everything)
        self.assertEqual(
            self.ids(person_ids=[one], person_mode="выдумка"),
            {self.videos["a"], self.videos["b"]},
            "неизвестный режим - any")

    def test_total_matches_the_page(self):
        one = self.people["one"]
        found = repo.list_videos(self.conn, person_ids=[one])
        self.assertEqual(found["total"], 2)
        page = repo.list_videos(self.conn, person_ids=[one], limit=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["rows"]), 1)


class TestCatalogList(RepoCase):
    """catalog_list: «есть у меня» - по нелокальным строкам videos."""

    def test_own_counts_only_non_local_matches(self):
        # Локальная копия с тем же remote_id не делает чужую запись «своей»:
        # подзапрос сравнивает ещё и platform.
        repo.upsert_video(self.conn, {"platform": "local",
                                      "remote_id": "aaa000000001",
                                      "title": "Локальное"})
        repo.upsert_video(self.conn, {"remote_id": "aaa000000001",
                                      "title": "Моё"})
        repo.upsert_video(self.conn, {"remote_id": "bbb000000002",
                                      "title": "Тоже моё"})
        repo.catalog_apply(self.conn, "a" * 64, [
            {"remote_id": "aaa000000001", "title": "А", "updated_at": "1"},
            {"remote_id": "bbb000000002", "title": "Б", "updated_at": "1"},
            {"remote_id": "ccc000000003", "title": "В", "updated_at": "1"},
        ])
        rows = {row["remote_id"]: row for row in repo.catalog_list(self.conn)}
        self.assertEqual(rows["aaa000000001"]["own"], 1)
        self.assertEqual(rows["bbb000000002"]["own"], 1)
        self.assertEqual(rows["ccc000000003"]["own"], 0)


class TestCatalogApplyLarge(RepoCase):
    """catalog_apply: уход строк каталога чистится пачками, не одним NOT IN."""

    def test_many_ids_do_not_hit_sql_limit(self):
        # 33 000 id: один DELETE ... NOT IN (...) с ними - больше лимита
        # SQLITE_MAX_VARIABLE_NUMBER (32 766) штатной сборки SQLite.
        origin = "a" * 64
        total = 33000
        entries = [{"remote_id": f"vid{i:011d}", "title": "t",
                    "updated_at": "1"} for i in range(total)]
        self.conn.execute(
            "INSERT INTO mesh_catalog (origin, remote_id, fetched_at) "
            "VALUES (?, 'stale', 'now')", (origin,))
        # Одна транзакция: иначе 33k отдельных коммитов на диск - минуты.
        self.conn.execute("BEGIN")
        try:
            result = repo.catalog_apply(self.conn, origin, entries)
        finally:
            self.conn.execute("COMMIT")
        self.assertEqual(result["added"], total)
        self.assertEqual(result["removed"], 1,
                         "ушедшая строка не удалена (или удалена дважды)")
        self.assertEqual(self.counts("mesh_catalog"), total)
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM mesh_catalog WHERE remote_id='stale'").fetchone())


class TestSubtitleJobs(RepoCase):
    """S2: задания субтитров - идемпотентность, кэш, GC и каскады."""

    def setUp(self):
        super().setUp()
        folder = Path(self._tmp.name)
        self.video_id, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "title": "С субтитрами"})
        self.source = folder / "video.mp4"
        self.source.write_bytes(b"video")
        self.output = folder / "video.ru.asr.v1.vtt"
        self.output.write_text("WEBVTT\n", encoding="utf-8")
        repo.record_file(self.conn, self.video_id, str(self.source), "video",
                         size=5, mtime=1.0)
        repo.record_file(self.conn, self.video_id, str(self.output),
                         "subtitle", size=6, mtime=1.0)
        ids = {row["path"]: row["id"] for row in self.conn.execute(
            "SELECT id, path FROM files")}
        self.source_id = ids[str(self.source)]
        self.output_id = ids[str(self.output)]

    def key(self, **overrides):
        values = dict(kind="asr", lang="ru", engine="faster-whisper",
                      engine_version="1.0", settings_hash="s1",
                      source_hash="h1", source_lang=None)
        values.update(overrides)
        return values

    def create(self, **overrides):
        return repo.job_create(self.conn, self.video_id,
                               source_file_id=self.source_id,
                               **self.key(**overrides))

    def count(self):
        return self.conn.execute(
            "SELECT COUNT(*) n FROM subtitle_jobs").fetchone()["n"]

    def test_create_is_idempotent(self):
        first = self.create()
        self.assertEqual(first["status"], "queued")
        self.assertEqual(first["source_lang"], "",
                         "None нормализуется в '': NULL в UNIQUE не равен NULL")
        second = self.create()
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(self.count(), 1)

    def test_key_parts_separate_jobs(self):
        ids = {self.create()["id"], self.create(lang="en")["id"],
               self.create(source_lang="ru")["id"],
               self.create(source_hash="h2")["id"],
               self.create(settings_hash="s2")["id"]}
        self.assertEqual(len(ids), 5)
        self.assertEqual(self.count(), 5)

    def test_create_returns_done_and_running_as_is(self):
        job = self.create()
        repo.job_finish(self.conn, job["id"], "done",
                        output_file_id=self.output_id)
        again = self.create()
        self.assertEqual((again["id"], again["status"]),
                         (job["id"], "done"))
        # running - тоже как есть: работа уже идёт, второй раз не ставим.
        second = self.create(source_hash="h2")
        claimed = repo.job_next(self.conn)
        self.assertEqual(claimed["id"], second["id"])
        self.assertEqual(self.create(source_hash="h2")["status"], "running")

    def test_create_requeues_failed(self):
        job = self.create()
        repo.job_finish(self.conn, job["id"], "failed", error="движок упал")
        again = self.create()
        self.assertEqual(again["id"], job["id"])
        self.assertEqual(again["status"], "queued")
        self.assertIsNone(again["error"])
        self.assertEqual(self.count(), 1)

    def test_next_claims_oldest(self):
        first = self.create(source_hash="h1")
        second = self.create(source_hash="h2")
        got = repo.job_next(self.conn)
        self.assertEqual(got["id"], first["id"])
        self.assertEqual(got["status"], "running")
        self.assertEqual(repo.job_next(self.conn)["id"], second["id"])
        self.assertIsNone(repo.job_next(self.conn))

    def test_finish(self):
        job = self.create()
        done = repo.job_finish(self.conn, job["id"], "done",
                              output_file_id=self.output_id)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["output_file_id"], self.output_id)
        with self.assertRaises(ValueError):
            repo.job_finish(self.conn, job["id"], "running")
        failed = repo.job_finish(self.conn, job["id"], "failed",
                                error="x" * 1000)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(len(failed["error"]), 500, "причина обрезается")
        self.assertIsNone(repo.job_finish(self.conn, 999, "skipped"))

    def test_find_cache(self):
        job = self.create()
        self.assertIsNone(repo.job_find_cache(self.conn, **self.key()),
                          "queued - не кэш")
        repo.job_finish(self.conn, job["id"], "done",
                        output_file_id=self.output_id)
        hit = repo.job_find_cache(self.conn, **self.key())
        self.assertEqual(hit["id"], job["id"])
        self.assertEqual(hit["output_path"], str(self.output))
        self.assertEqual(hit["output_size"], 6)
        # Скан пометил файл missing - результата больше нет.
        self.conn.execute("UPDATE files SET missing=1 WHERE id=?",
                          (self.output_id,))
        self.assertIsNone(repo.job_find_cache(self.conn, **self.key()))
        # missing=0, но файл удалили руками между сканами.
        self.conn.execute("UPDATE files SET missing=0 WHERE id=?",
                          (self.output_id,))
        self.output.unlink()
        self.assertIsNone(repo.job_find_cache(self.conn, **self.key()))
        self.output.write_text("WEBVTT\n", encoding="utf-8")
        # failed - тоже не кэш.
        repo.job_finish(self.conn, job["id"], "failed")
        self.assertIsNone(repo.job_find_cache(self.conn, **self.key()))
        # Другой ключ не находит чужую работу.
        repo.job_finish(self.conn, job["id"], "done",
                        output_file_id=self.output_id)
        self.assertIsNone(repo.job_find_cache(
            self.conn, **self.key(source_hash="h2")))

    def test_gc_keeps_newest_versions(self):
        jobs = []
        for index in range(4):
            job = self.create(source_hash=f"h{index}")
            repo.job_finish(self.conn, job["id"], "done")
            jobs.append(job)
        running = self.create(source_hash="h-running")
        self.assertEqual(repo.job_next(self.conn)["id"], running["id"])
        # keep=2: две новейшие версии, а running не трогается никогда.
        self.assertEqual(repo.jobs_gc(self.conn, keep=2), 2)
        left = {row["id"] for row in self.conn.execute(
            "SELECT id FROM subtitle_jobs")}
        self.assertEqual(left, {jobs[2]["id"], jobs[3]["id"], running["id"]})
        # keep=0: вся история уходит, активная работа остаётся.
        self.assertEqual(repo.jobs_gc(self.conn, keep=0), 2)
        self.assertEqual({row["id"] for row in self.conn.execute(
            "SELECT id FROM subtitle_jobs")}, {running["id"]})

    def test_foreign_key_cascades(self):
        with self.assertRaises(sqlite3.IntegrityError):
            repo.job_create(self.conn, 999, source_file_id=None,
                            **self.key())
        job = self.create()
        repo.job_finish(self.conn, job["id"], "done",
                        output_file_id=self.output_id)
        # Файлы только отвязываются: история задания остаётся.
        self.conn.execute("DELETE FROM files WHERE id=?", (self.output_id,))
        row = self.conn.execute(
            "SELECT output_file_id FROM subtitle_jobs WHERE id=?",
            (job["id"],)).fetchone()
        self.assertIsNone(row["output_file_id"])
        self.conn.execute("DELETE FROM files WHERE id=?", (self.source_id,))
        row = self.conn.execute(
            "SELECT source_file_id FROM subtitle_jobs WHERE id=?",
            (job["id"],)).fetchone()
        self.assertIsNone(row["source_file_id"])
        # Видео уносит своё задание каскадом.
        self.conn.execute("DELETE FROM videos WHERE id=?", (self.video_id,))
        self.assertEqual(self.count(), 0)

    def test_for_video(self):
        first = self.create(source_hash="h1")
        second = self.create(source_hash="h2")
        repo.job_finish(self.conn, second["id"], "done",
                        output_file_id=self.output_id)
        rows = repo.job_for_video(self.conn, self.video_id)
        self.assertEqual([row["id"] for row in rows],
                         [first["id"], second["id"]])
        self.assertIsNone(rows[0]["output_path"])
        self.assertEqual(rows[1]["output_path"], str(self.output))
        self.assertEqual(repo.job_for_video(self.conn, 999), [])


if __name__ == "__main__":
    unittest.main()
