"""Скан библиотеки: опознание файлов, переезды, пропажи, отчёт."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import aggregate, repo
from app import audio as audio_mod
from app.db import Database
from app.indexer import (_MISSING_CHUNK, _mark_missing, SCAN_BATCH,
                         SIDECAR_SUFFIX, file_hash, scan)
from app.metadata import normalize_video


class ScanCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "library"
        self.root.mkdir(parents=True)
        self.db = Database(Path(self._tmp.name) / "library.db")
        self.conn = self.db.conn
        self.roots = [{"path": str(self.root), "recursive": True, "enabled": True}]

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def write(self, name, payload=b"video-bytes"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    def run_scan(self, **kwargs):
        kwargs.setdefault("compute_hash", True)
        return scan(self.roots, self.db, **kwargs)

    def rows(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT id, platform, remote_id, title, status FROM videos")]


class TestRecognize(ScanCase):
    def test_bound_by_id_in_filename(self):
        # Формат Synfronia не содержит ID, но если ID есть - он главный признак.
        repo.upsert_video(self.conn, normalize_video(
            {"id": "dQw4w9WgXcQ", "title": "Клип", "channel": "Автор"}))
        self.write("Клип [dQw4w9WgXcQ].mp4")
        report = self.run_scan()
        self.assertEqual(report["bound_id"], 1)
        self.assertEqual(report["added"], 0)
        row = self.rows()[0]
        self.assertEqual(row["remote_id"], "dQw4w9WgXcQ")
        self.assertEqual(row["status"], "downloaded")

    def test_bound_by_id_of_other_platform(self):
        # Ключ строится по площадке строки, а не всегда youtube: иначе
        # vk-файл со своим ID в имени не находился бы никогда.
        repo.upsert_video(self.conn, normalize_video(
            {"id": "-101_123456", "title": "Чужое название"}, platform="vk"))
        self.write("Файл [-101_123456].mp4")
        report = self.run_scan()
        self.assertEqual(report["bound_id"], 1)
        self.assertEqual(report["added"], 0)
        row = self.rows()[0]
        self.assertEqual((row["platform"], row["remote_id"]),
                         ("vk", "-101_123456"))
        self.assertEqual(row["status"], "downloaded")

    def test_same_id_on_two_platforms_is_not_guessed(self):
        # Один remote_id у youtube и vk - совпадение не доказательство:
        # привязка к youtube была бы догадкой (и подменой чужой строки).
        repo.upsert_video(self.conn, normalize_video(
            {"id": "same00000001", "title": "YouTube-строка"}))
        repo.upsert_video(self.conn, normalize_video(
            {"id": "same00000001", "title": "VK-строка"}, platform="vk"))
        self.write("Файл [same00000001].mp4")
        report = self.run_scan()
        self.assertEqual(report["bound_id"], 0)
        # Файл остался ничей: стал локальной строкой, чужие не тронуты.
        owners = [dict(r) for r in self.conn.execute(
            "SELECT v.platform, v.remote_id FROM files f "
            "JOIN videos v ON v.id=f.video_id WHERE f.kind='video'")]
        self.assertEqual(len(owners), 1)
        self.assertEqual(owners[0]["platform"], "local")
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM videos WHERE platform <> 'local'"
            ).fetchone()[0], 2)

    def test_bound_by_sidecar(self):
        self.write("Пост.mp4", b"payload-a")
        sidecar = {"omnistash": 1, "platform": "youtube", "remote_id": "abc000000001",
                   "info": {"id": "abc000000001", "title": "Название поста",
                            "channel": "Автор", "upload_date": "20250304"}}
        (self.root / ("Пост" + SIDECAR_SUFFIX)).write_text(
            json.dumps(sidecar, ensure_ascii=False), encoding="utf-8")
        report = self.run_scan()
        self.assertEqual(report["bound_sidecar"], 1)
        row = self.rows()[0]
        self.assertEqual(row["remote_id"], "abc000000001")
        self.assertEqual(row["title"], "Название поста")
        detail = repo.video_detail(self.conn, row["id"])
        kinds = {f["kind"] for f in detail["files"]}
        self.assertIn("video", kinds)
        self.assertIn("sidecar", kinds)

    def test_bound_by_title(self):
        repo.upsert_video(self.conn, normalize_video(
            {"id": "zzz000000001", "title": "Моё видео"}), full=True)
        self.write("Моё видео.mp4")
        report = self.run_scan()
        self.assertEqual(report["bound_title"], 1)
        self.assertEqual(self.rows()[0]["remote_id"], "zzz000000001")

    def test_unknown_file_becomes_local(self):
        self.write("Ни с чем не совпало.mp4")
        report = self.run_scan()
        self.assertEqual(report["added"], 1)
        row = self.rows()[0]
        self.assertEqual(row["platform"], "local")
        self.assertEqual(row["status"], "downloaded")

    def test_non_media_is_skipped(self):
        self.write("readme.txt", b"text")
        report = self.run_scan()
        self.assertEqual(report["scanned"], 1)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(len(self.rows()), 0)


class TestRescan(ScanCase):
    def test_second_scan_changes_nothing(self):
        repo.upsert_video(self.conn, normalize_video(
            {"id": "dQw4w9WgXcQ", "title": "Клип"}))
        self.write("Клип [dQw4w9WgXcQ].mp4")
        self.run_scan()
        again = self.run_scan()
        self.assertEqual(again["unchanged"], 1)
        self.assertEqual(again["added"], 0)
        self.assertEqual(len(self.rows()), 1)
        # Файлов теперь два: видео и дописанный самоусилением сайдкар.
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM files WHERE missing=0 AND kind='video'"
        ).fetchone()["n"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM files WHERE kind='sidecar'"
        ).fetchone()["n"], 1)
        self.assertGreaterEqual(again["sidecars"], 0)

    def test_moved_file_is_rebound_not_duplicated(self):
        self.write("Без имени.mp4", b"unique-payload-1")
        self.run_scan()
        (self.root / "Без имени.mp4").rename(self.root / "Переименовано.mp4")
        report = self.run_scan()
        self.assertEqual(report["rebound"], 1)
        self.assertEqual(len(self.rows()), 1)          # дубля нет
        path = self.conn.execute("SELECT path FROM files").fetchone()["path"]
        self.assertTrue(path.endswith("Переименовано.mp4"))

    def test_deleted_file_marks_missing(self):
        path = self.write("Пропадёт.mp4", b"unique-payload-2")
        self.run_scan()
        path.unlink()
        report = self.run_scan()
        self.assertEqual(report["missing"], 1)
        self.assertEqual(self.rows()[0]["status"], "missing")
        # Запись не удаляется: индекс помнит, что файл был.
        self.assertEqual(len(self.rows()), 1)

    def test_returned_file_is_alive_again(self):
        path = self.write("Возвращается.mp4", b"unique-payload-3")
        self.run_scan()
        path.unlink()
        self.run_scan()
        path.write_bytes(b"unique-payload-3")
        self.run_scan()
        self.assertEqual(self.rows()[0]["status"], "downloaded")

    def test_disabled_and_missing_roots(self):
        self.roots = [
            {"path": str(self.root / "нет-такой"), "recursive": True, "enabled": True},
            {"path": str(self.root), "recursive": True, "enabled": False},
        ]
        report = self.run_scan()
        self.assertEqual(report["roots"][0]["state"], "unavailable")
        self.assertEqual(len(report["roots"]), 1)  # выключенный корень не считаем
        self.assertEqual(report["scanned"], 0)


class TestStop(ScanCase):
    def test_stop_event_halts_scan(self):
        import threading
        stop = threading.Event()
        stop.set()   # «нажали Отмена» до старта
        report = self.run_scan(stop=stop)
        self.assertTrue(report["stopped"])


class TestSelfHeal(ScanCase):
    """Самоусиление: опознанный файл без post.json получает его.

    В этом стоит вся идея повторной переинициализации: чем больше
    сайдкаров в папке, тем дешевле её восстановить после отвязки.
    """

    def test_scan_writes_missing_sidecar(self):
        repo.upsert_video(self.conn, normalize_video(
            {"id": "dQw4w9WgXcQ", "title": "Клип", "channel": "Автор",
             "upload_date": "20091025", "duration": 213}), full=True)
        self.write("Клип [dQw4w9WgXcQ].mp4", b"content")

        report = self.run_scan()
        self.assertEqual(report["bound_id"], 1)
        self.assertEqual(report["sidecars"], 1)

        sidecar = self.root / ("Клип [dQw4w9WgXcQ]" + SIDECAR_SUFFIX)
        self.assertTrue(sidecar.exists(), "сайдкар не дописан")
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(data["remote_id"], "dQw4w9WgXcQ")
        self.assertEqual(data["info"]["title"], "Клип")
        self.assertTrue(data["hash"].startswith("sha256:"))
        # И он же теперь основной источник при опознании: строка files есть.
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM files WHERE kind='sidecar'"
        ).fetchone()["n"], 1)

        # Повторный скан ничего не переписывает: видео уже известно по
        # пути (fast-path), а сам сайдкар - не медиа, он просто пропущен.
        again = self.run_scan()
        self.assertEqual(again["sidecars"], 0)
        self.assertEqual(again["unchanged"], 1)
        self.assertEqual(again["added"], 0)

    def test_local_video_gets_no_sidecar(self):
        # У локального файла нет площадочной личности: сайдкар с его
        # «remote_id» read_sidecar не поймёт, поэтому не пишем.
        self.write("Ни с чем не совпало.mp4", b"content")
        report = self.run_scan()
        self.assertEqual(report["added"], 1)
        self.assertEqual(report["sidecars"], 0)

    def test_sidecar_can_be_switched_off(self):
        repo.upsert_video(self.conn, normalize_video(
            {"id": "dQw4w9WgXcQ", "title": "Клип"}), full=True)
        self.write("Клип [dQw4w9WgXcQ].mp4", b"content")
        report = scan([{"path": str(self.root), "recursive": True,
                        "enabled": True}], self.db,
                      compute_hash=True, keep_sidecar=False)
        self.assertEqual(report["sidecars"], 0)
        self.assertFalse((self.root / ("Клип [dQw4w9WgXcQ]" +
                                       SIDECAR_SUFFIX)).exists())


class TestAggregateBinding(ScanCase):
    """Опознание по агрегату папки (.omnistash.json, режим «всё в видео»).

    Файл без пофайлового сайдкара, но с записью в общем json папки -
    полная правда о нём: скан понимает оба формата независимо от
    настройки, поэтому переключение режима библиотеку не ломает.
    """

    def _record(self, vid, title, digest="sha256:aa"):
        return {"omnistash": 1, "platform": "youtube", "remote_id": vid,
                "path": f"Пост [{vid}].mp4", "hash": digest,
                "info": {"id": vid, "title": title, "channel": "Автор",
                         "upload_date": "20250304"}}

    def test_bound_by_aggregate_record(self):
        self.write("Пост [abc000000001].mp4", b"payload-a")
        aggregate.write_record(self.root, "abc000000001",
                               self._record("abc000000001",
                                            "Название из агрегата"))
        report = self.run_scan()
        self.assertEqual(report["bound_sidecar"], 1)
        row = self.rows()[0]
        self.assertEqual(row["remote_id"], "abc000000001")
        self.assertEqual(row["title"], "Название из агрегата")
        # Агрегат - не файл видео: строка ровно одна, на сам mp4.
        detail = repo.video_detail(self.conn, row["id"])
        kinds = {f["kind"] for f in detail["files"]}
        self.assertEqual(kinds, {"video"})

    def test_perfile_sidecar_wins_over_aggregate(self):
        # Оба формата легальны одновременно (библиотека на разных
        # режимах): пофайловый сайдкар - старший по приоритету.
        self.write("Пост [abc000000001].mp4", b"payload-a")
        (self.root / ("Пост [abc000000001]" + SIDECAR_SUFFIX)).write_text(
            json.dumps({"omnistash": 1, "remote_id": "abc000000001",
                        "info": {"id": "abc000000001",
                                 "title": "Из сайдкара"}}), encoding="utf-8")
        aggregate.write_record(self.root, "abc000000001",
                               self._record("abc000000001", "Из агрегата"))
        report = self.run_scan()
        self.assertEqual(report["bound_sidecar"], 1)
        self.assertEqual(self.rows()[0]["title"], "Из сайдкара")

    def test_record_for_other_video_is_not_used(self):
        # ID в имени не совпал ни с одной записью - шаги идут дальше,
        # и файл честно становится локальным, а не получает чужие данные.
        self.write("Ни с чем не совпало [zzz999999999].mp4")
        aggregate.write_record(self.root, "aaaaaaaaaaa",
                               self._record("aaaaaaaaaaa", "Чужой"))
        report = self.run_scan()
        self.assertEqual(report["added"], 1)
        self.assertEqual(report["bound_sidecar"], 0)
        self.assertEqual(self.rows()[0]["platform"], "local")


class TestSelfHealEmbed(ScanCase):
    """Самоусиление в режиме «всё в видео»: агрегат вместо post.json."""

    def _video(self):
        repo.upsert_video(self.conn, normalize_video(
            {"id": "dQw4w9WgXcQ", "title": "Клип", "channel": "Автор",
             "upload_date": "20091025", "duration": 213}), full=True)

    def test_scan_writes_aggregate_not_sidecar(self):
        self._video()
        self.write("Клип [dQw4w9WgXcQ].mp4", b"content")
        report = self.run_scan(sidecar_mode="embed")
        self.assertEqual(report["bound_id"], 1)
        self.assertEqual(report["sidecars"], 1)
        self.assertFalse(
            (self.root / ("Клип [dQw4w9WgXcQ]" + SIDECAR_SUFFIX)).exists(),
            "в режиме embed пофайловый сайдкар не появляется")
        record = aggregate.find(self.root, "dQw4w9WgXcQ")
        self.assertIsNotNone(record, "запись агрегата не дописана")
        self.assertEqual(record["info"]["title"], "Клип")
        self.assertEqual(record["path"], "Клип [dQw4w9WgXcQ].mp4")
        self.assertTrue(record["hash"].startswith("sha256:"))

        # Повторный скан: запись уже есть - ничего не переписывается.
        again = self.run_scan(sidecar_mode="embed")
        self.assertEqual(again["sidecars"], 0)
        self.assertEqual(again["unchanged"], 1)

    def test_wrong_hash_in_record_is_corrected(self):
        # Запись с неверным хешем (ручная правка/последствия перезаписи):
        # когда скан считает настоящий хеш, запись освежается.
        self._video()
        self.write("Клип.mp4", b"content")          # без ID в имени -> шаг 4
        aggregate.write_record(self.root, "dQw4w9WgXcQ", {
            "omnistash": 1, "platform": "youtube", "remote_id": "dQw4w9WgXcQ",
            "path": "Клип.mp4", "hash": "sha256:wrong",
            "info": {"id": "dQw4w9WgXcQ", "title": "Клип"}})
        report = self.run_scan(sidecar_mode="embed")
        self.assertEqual(report["bound_title"], 1)
        self.assertEqual(report["sidecars"], 1)
        record = aggregate.find(self.root, "dQw4w9WgXcQ")
        self.assertEqual(record["hash"],
                         file_hash(self.root / "Клип.mp4"),
                         "хеш в записи должен стать настоящим")

    def test_files_mode_leaves_no_aggregate(self):
        self._video()
        self.write("Клип [dQw4w9WgXcQ].mp4", b"content")
        self.run_scan()                            # режим files по умолчанию
        self.assertFalse((self.root / aggregate.FILENAME).exists())
        self.assertTrue((self.root / ("Клип [dQw4w9WgXcQ]"
                                      + SIDECAR_SUFFIX)).exists())


class TestMissingMarking(ScanCase):
    """Пропажи помечаются пачками: один UPDATE на чанк, а не запрос на файл.

    Строки файлов создаются напрямую (без скана) - важно проверить ровно то,
    что «пропало» ставится только там, где у видео не осталось целых копий,
    и что библиотека больше одного чанка обрабатывается частями.
    """

    def video(self, remote_id: str) -> int:
        vid, _created = repo.upsert_video(self.conn, normalize_video(
            {"id": remote_id, "title": "Клип " + remote_id}))
        repo.set_status(self.conn, [vid], "downloaded")
        return vid

    def file(self, video_id: int, name: str) -> Path:
        path = self.root / name
        path.write_bytes(b"payload")
        repo.record_file(self.conn, video_id, str(path), "video",
                         size=path.stat().st_size, mtime=path.stat().st_mtime)
        return path

    def status(self, video_id: int) -> str:
        return self.conn.execute("SELECT status FROM videos WHERE id=?",
                                 (video_id,)).fetchone()["status"]

    def missing_count(self) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) n FROM files WHERE missing=1").fetchone()["n"]

    def test_partial_copies_keep_the_row_alive(self):
        """У видео две копии: пропала одна - запись остаётся «скачана»."""
        one = self.video("aaa000000001")
        two = self.video("bbb000000002")
        keep = self.file(one, "копия цела.mp4")
        self.file(one, "копия пропала.mp4")
        self.file(two, "единственная.mp4")

        self.assertEqual(_mark_missing(self.conn, self.root, {str(keep)}), 2)
        self.assertEqual(self.missing_count(), 2)
        self.assertEqual(self.status(one), "downloaded")
        self.assertEqual(self.status(two), "missing")

    def test_only_download_rows_switch_status(self):
        """«В очереди» не превращается в «пропало»: статус меняется только у «скачанных»."""
        queued = self.video("ccc000000003")
        self.file(queued, "из очереди.mp4")        # копия на диске есть
        repo.set_status(self.conn, [queued], "queued")   # после постановки в очередь
        self.assertEqual(_mark_missing(self.conn, self.root, set()), 1)
        self.assertEqual(self.status(queued), "queued",
                         "пропажа не меняет статус строки, которая не «скачана»")

    def test_more_than_one_chunk_is_handled(self):
        """Библиотека больше чанка: пути и строки обрабатываются частями."""
        count = _MISSING_CHUNK + 40
        vids = [self.video(f"v{i:06d}") for i in range(count)]
        for vid, i in zip(vids, range(count)):
            self.file(vid, f"пропало {i}.mp4")
        self.assertEqual(_mark_missing(self.conn, self.root, set()), count)
        self.assertEqual(self.missing_count(), count)
        self.assertTrue(all(self.status(vid) == "missing" for vid in vids),
                        "все строки выше лимита чанка помечены")

    def test_nothing_lost_changes_nothing(self):
        vid = self.video("ddd000000004")
        path = self.file(vid, "живой.mp4")
        self.assertEqual(_mark_missing(self.conn, self.root, {str(path)}), 0)
        self.assertEqual(self.missing_count(), 0)
        self.assertEqual(self.status(vid), "downloaded")

    def test_scan_marks_many_losses_in_one_pass(self):
        """Скан над несколькими пропавшими файлами - честный отчёт по всем."""
        paths = [self.write(f"пропало {i}.mp4", f"п-{i}".encode())
                 for i in range(6)]
        self.run_scan()
        for path in paths:
            path.unlink()
        report = self.run_scan()
        self.assertEqual(report["missing"], 6)
        self.assertTrue(all(row["status"] == "missing" for row in self.rows()),
                        "все шесть строк помечены пропавшими")


class TestMediaKindOf(unittest.TestCase):
    """Классификация расширений: изображения добавлены, аудио не сломано."""

    def test_image_extensions(self):
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif", ".bmp"):
            self.assertEqual(audio_mod.media_kind_of("photo" + ext), "image",
                             f"{ext} должен быть изображением")
        self.assertTrue(audio_mod.is_image("СНИМОК.JPG"),
                        "расширение сравнивается без регистра")

    def test_existing_kinds_unchanged(self):
        self.assertEqual(audio_mod.media_kind_of("track.MP3"), "audio")
        self.assertEqual(audio_mod.media_kind_of("voice.opus"), "audio")
        self.assertIsNone(audio_mod.media_kind_of("clip.mp4"))
        self.assertIsNone(audio_mod.media_kind_of("readme.txt"))
        self.assertIsNone(audio_mod.media_kind_of("без-расширения"))


class TestImageScan(ScanCase):
    """Изображения (фото): строка media_kind='image', файл - роль kind='video'.

    Прецедент аудио: `files.kind` описывает роль файла в записи (у фото это
    тоже его дорожка), а тип дорожки - на самой строке. Пиксели скан не
    читает: метки изображения в этом шаге честно «не получены».
    """

    def videos(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT id, title, platform, status, media_kind, duration_s "
            "FROM videos ORDER BY id")]

    def test_image_extensions_become_image_rows(self):
        names = ("фото1.jpg", "фото2.jpeg", "фото3.png", "фото4.webp",
                 "фото5.avif", "фото6.gif", "фото7.bmp")
        for name in names:
            self.write(name, b"not-really-an-image")
        report = self.run_scan(compute_hash=False)
        self.assertEqual(report["images"], len(names))
        self.assertEqual(report["skipped"], 0)
        rows = self.videos()
        self.assertEqual(len(rows), len(names))
        self.assertEqual({row["media_kind"] for row in rows}, {"image"})
        # Основной файл пишется той же ролью kind='video', что и у видео:
        # kind - роль файла, тип дорожки - на строке (как у аудио).
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM files WHERE kind='video'").fetchone()["n"],
            len(names))

    def test_image_is_not_decoded(self):
        """Пиксели не читаются: скан не открывает файл изображения вовсе."""
        photo = self.write("снимок.png", b"\x89PNG\r\n\x1a\nbroken")
        real_open = open

        def guarded(target, *args, **kwargs):
            if str(target) == str(photo):
                raise AssertionError("индексатор читал пиксели изображения")
            return real_open(target, *args, **kwargs)

        with mock.patch("builtins.open", guarded):
            report = self.run_scan(compute_hash=False)
        self.assertEqual(report["images"], 1)
        row = self.conn.execute(
            "SELECT format_json FROM files WHERE path=?",
            (str(photo),)).fetchone()
        self.assertIsNone(row["format_json"], "метки изображения не выдуманы")
        self.assertIsNone(self.videos()[0]["duration_s"])

    def test_rescan_does_not_count_images_again(self):
        self.write("фото.jpg", b"jpeg")
        first = self.run_scan(compute_hash=False)
        again = self.run_scan(compute_hash=False)
        self.assertEqual(first["images"], 1)
        self.assertEqual(again["images"], 0)      # fast-path: файл уже в индексе
        self.assertEqual(again["unchanged"], 1)
        self.assertEqual(len(self.videos()), 1)

    def test_mixed_library_counts_each_kind(self):
        self.write("клип.mp4")
        self.write("трек.mp3", b"ID3")
        self.write("фото.jpg", b"jpeg")
        self.write("readme.txt", b"text")
        with mock.patch("app.audio.find_ffprobe", return_value=None):
            report = self.run_scan(compute_hash=False)
        self.assertEqual(report["audio"], 1)
        self.assertEqual(report["images"], 1)
        self.assertEqual(report["skipped"], 1)    # только readme.txt
        self.assertEqual({row["media_kind"] for row in self.videos()},
                         {"video", "audio", "image"})


class TestScanBatch(ScanCase):
    """Записи скана идут пачкой: транзакция на много файлов, не на строку.

    Считаем COMMIT'ы через trace-колбэк соединения (видит и триггеры, и
    служебные записи) - без замеров времени, которые плавают на машинах.
    """

    def commits_during(self, action) -> tuple[int, object]:
        seen: list[str] = []
        self.conn.set_trace_callback(seen.append)
        try:
            result = action()
        finally:
            self.conn.set_trace_callback(None)
        commits = sum(1 for sql in seen if sql.strip().upper() == "COMMIT")
        return commits, result

    def test_files_of_one_scan_share_a_transaction(self):
        files = 30
        for i in range(files):
            self.write(f"file{i:02}.mp4", f"payload-{i}".encode())
        commits, report = self.commits_during(
            lambda: self.run_scan(compute_hash=False))
        self.assertEqual(report["added"], files)
        # Один COMMIT на корень/пачку, а не на каждый файл (было бы >= files).
        self.assertLessEqual(commits, max(1, files // SCAN_BATCH + 1),
                             f"{commits} COMMIT на {files} файлов - пачка не работает")

    def test_hashing_happens_outside_the_batch_transaction(self):
        """Хеш читает содержимое файла - и не должен считаться под транзакцией.

        Два файла: первый успевает записаться (транзакция открыта), хеш
        второго обязан пройти уже после COMMIT - иначе весь скан держал
        бы пишущий замок на время чтения больших файлов.
        """
        self.write("a.mp4", b"first-payload")
        self.write("b.mp4", b"second-payload")
        real = file_hash
        in_transaction: list[bool] = []

        def probe(path):
            in_transaction.append(self.conn.in_transaction)
            return real(path)

        with mock.patch("app.indexer.file_hash", side_effect=probe):
            report = self.run_scan()
        self.assertEqual(report["added"], 2)
        self.assertEqual(len(in_transaction), 2, "хеш считался не на каждый файл")
        self.assertFalse(any(in_transaction),
                         "хеш считался внутри транзакции пачки")


if __name__ == "__main__":
    unittest.main()
