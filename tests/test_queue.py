"""Очередь загрузки: статусы, отмена, повторы, запись файлов в индекс.

Сеть подменяется фикстурой (downloader.download), которая пишет настоящий
файл во временную папку: важно проверить конвейер «файл появился ->
строки files -> downloaded», а не сам YouTube.
"""

import pathlib
import threading
import time
from unittest import mock

from app import repo
from app.queue import DownloadWorker
from tests.test_gui import GuiCase


def make_video(api, remote_id="vid000000001", title="Видео"):
    """Строка videos со статусом queued - так её оставляет добавление."""
    vid, _created = repo.upsert_video(api.db.conn, {
        "platform": "youtube", "remote_id": remote_id, "key": f"youtube:{remote_id}",
        "title": title, "webpage_url": f"https://youtu.be/{remote_id}",
        "raw_json": "{}", "origin": "yt-dlp",
    })
    repo.enqueue(api.db.conn, [vid])
    return vid


def wait_until(predicate, timeout=10.0, message="условие не наступило"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    raise AssertionError(message)


class QueueCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.dest = self.dir / "downloads"
        self.dest.mkdir(parents=True, exist_ok=True)
        self.api = self.make_api()
        # Куда качать - выбирается вручную: здесь назначаем глобальное
        # хранилище (в приложении это делает диалог/панель выделения).
        storage = self.add_storage(self.api, self.dest)
        self.api.save_setting({"key": "default_storage_id",
                               "value": storage["id"]})

    def fake_download(self, behaviour=None):
        """Подмена downloader.download: пишет файл и сайдкар в хранилище."""

        def download(video, settings, *, stop, on_progress=None, dest=None,
                     overwrite=False, account_id=None, log=None,
                     attempt_chain=False):
            if behaviour:
                return behaviour(video, settings, stop=stop,
                                 on_progress=on_progress, dest=dest,
                                 overwrite=overwrite, log=log,
                                 attempt_chain=attempt_chain)
            # dest приходит из очереди - цель, которую выбрал человек.
            target = pathlib.Path(dest or ".")
            target.mkdir(parents=True, exist_ok=True)
            path = target / f"{video['remote_id']}.mp4"
            path.write_bytes(b"payload-" + video["remote_id"].encode())
            sidecar = path.with_suffix(".post.json")
            sidecar.write_text('{"omnistash": 1}', encoding="utf-8")
            if on_progress:
                on_progress({"stage": "файл", "percent": 100, "downloaded": 8,
                             "total": 8, "speed": 1024.0, "eta": 0})
            return {"cancelled": False,
                    "files": [(str(path), "video"), (str(sidecar), "sidecar")],
                    "info": {"id": video["remote_id"]}, "error": None,
                    "hash": "sha256:" + "ab" * 32}

        patcher = mock.patch("app.downloader.download", side_effect=download)
        patcher.start()
        self.addCleanup(patcher.stop)
        return download


class TestWorker(QueueCase):
    def test_downloads_and_records_files(self):
        vid = make_video(self.api, "vid000000001", "Первое")
        self.fake_download()
        result = self.api.queue_start()
        self.assertTrue(result["ok"], result)

        worker = self.api.dl
        self.assertTrue(worker.wait(timeout=15), "воркер не завершился")

        status = self.api.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()["status"]
        self.assertEqual(status, "downloaded")
        files = [dict(r) for r in self.api.db.conn.execute(
            "SELECT kind, path, size, hash FROM files WHERE video_id=?", (vid,))]
        kinds = sorted(f["kind"] for f in files)
        self.assertEqual(kinds, ["sidecar", "video"])
        self.assertTrue(all(f["size"] for f in files), "размер файла не записан")
        self.assertTrue(all(str(self.dest) in f["path"] for f in files))

        state = worker.state
        self.assertFalse(state["running"])
        self.assertEqual(state["done"], 1)
        self.assertEqual(state["failed"], 0)
        self.assertEqual(self.api.poll(0)["stats"]["downloaded"], 1)

    def test_failure_marks_failed_and_counts(self):
        vid = make_video(self.api, "vid000000002", "Плохое")

        def broken(video, settings, *, stop, on_progress=None, dest=None,
                   **kwargs):
            return {"cancelled": False, "files": [], "info": {},
                    "error": "площадка не отдала файл", "hash": None}

        self.fake_download(broken)
        self.api.queue_start()
        self.api.dl.wait(timeout=15)

        status = self.api.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()["status"]
        self.assertEqual(status, "failed")
        state = self.api.dl.state
        self.assertEqual(state["failed"], 1)
        self.assertEqual(state["done"], 0)

        # Повтор уводит упавшее обратно в очередь.
        retry = self.api.queue_retry()
        self.assertEqual(retry["retried"], 1)
        self.api.dl.stop()
        self.api.dl.wait(timeout=15)

    def test_unavailable_marks_archived_not_failed(self):
        """Удалённое с площадки - «архивное», а не «упавшее».

        Ничего не удаляется (строка и её данные целы), в «повторить
        упавшие» такое не попадает - качать больше нечего.
        """
        vid = make_video(self.api, "vid000000077", "Удалённое")

        def gone(video, settings, *, stop, on_progress=None, dest=None,
                 **kwargs):
            return {"cancelled": False, "files": [], "info": {},
                    "error": "видео недоступно (удалено или приватное)",
                    "hash": None}

        self.fake_download(gone)
        self.api.queue_start()
        self.api.dl.wait(timeout=15)

        row = self.api.db.conn.execute(
            "SELECT status, title, last_error FROM videos WHERE id=?",
            (vid,)).fetchone()
        self.assertEqual(row["status"], "unavailable")
        self.assertEqual(row["title"], "Удалённое", "строка не должна исчезнуть")
        self.assertIn("недоступно", row["last_error"] or "")
        state = self.api.dl.state
        self.assertEqual(state["failed"], 0,
                         "удалённое - не сбой качалки")

        # «Повторить упавшие» такое не трогает.
        retry = self.api.queue_retry()
        self.assertEqual(retry.get("retried"), 0, retry)
        status = self.api.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()["status"]
        self.assertEqual(status, "unavailable")

    def test_stop_returns_item_to_queue(self):
        make_video(self.api, "vid000000003", "Долгое")
        started = {"hit": False}

        def slow(video, settings, *, stop, on_progress=None, dest=None,
                 **kwargs):
            started["hit"] = True
            stop.wait(10)          # качаем, пока не нажмут Стоп
            return {"cancelled": stop.is_set(), "files": [], "info": {},
                    "error": None, "hash": None}

        self.fake_download(slow)
        self.api.queue_start()
        wait_until(lambda: started["hit"], message="загрузка не началась")

        self.assertTrue(self.api.queue_stop()["ok"])
        self.assertTrue(self.api.dl.wait(timeout=15), "воркер не остановился")

        row = self.api.db.conn.execute("SELECT status FROM videos").fetchone()
        # Остановка - не ошибка: возвращаемся в очередь для докачки.
        self.assertEqual(row["status"], "queued")
        self.assertEqual(self.api.dl.state["failed"], 0)

    def test_start_with_empty_queue_says_so(self):
        result = self.api.queue_start()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "Очередь пуста")
        self.assertFalse(self.api.dl.state["running"],
                         "пустая очередь не должна оставлять running=True")

    def test_parallel_starts_keep_single_worker(self):
        """Одновременные start не поднимают второй воркер.

        Старый код проверял поток под замком, а присваивал его уже после
        проверки очереди: оба вызова успевали пройти проверку. Здесь поток
        подменён заглушкой, а stats нарочно медленный - окно гонки
        гарантировано.
        """
        make_video(self.api, "vid000000020", "Гонка стартов")
        worker = self.api.dl
        created = []

        class FakeThread:
            def __init__(self, *args, **kwargs):
                created.append(self)

            def start(self):
                pass

            def is_alive(self):
                return False

            def join(self, timeout=None):
                pass

        gate = threading.Barrier(6)

        def call_start():
            gate.wait(5)
            worker.start()

        real_stats = repo.stats

        def slow_stats(conn):
            time.sleep(0.03)
            return real_stats(conn)

        callers = [threading.Thread(target=call_start) for _ in range(6)]
        # Подменяем threading только внутри app.queue: глобальный patch
        # задел бы и фоновые потоки Api (проверку доступности хранилищ).
        fake_threading = mock.Mock(Thread=FakeThread)
        with mock.patch("app.queue.threading", fake_threading), \
                mock.patch("app.queue.repo.stats", side_effect=slow_stats):
            for caller in callers:
                caller.start()
            for caller in callers:
                caller.join(10)

        self.assertEqual(len(created), 1,
                         "одновременные start должны дать один воркер")

    def test_record_file_error_marks_row_failed_and_queue_continues(self):
        """Сбой записи в индекс - упавшая строка, а не мёртвая очередь.

        Без этого строка навсегда оставалась в 'downloading' и не попадала
        даже в «Повторить упавшие», а воркер умирал целиком.
        """
        first = make_video(self.api, "vid000000021", "Сбойная")
        second = make_video(self.api, "vid000000022", "Следующая")
        self.fake_download()
        real_record = repo.record_file

        def flaky_record(conn, video_id, *args, **kwargs):
            if video_id == first:
                raise RuntimeError("диск отвалился")
            return real_record(conn, video_id, *args, **kwargs)

        with mock.patch("app.queue.repo.record_file", side_effect=flaky_record):
            self.api.queue_start()
            self.assertTrue(self.api.dl.wait(timeout=15), "воркер не завершился")

        statuses = {row["id"]: row["status"] for row in self.api.db.conn.execute(
            "SELECT id, status FROM videos")}
        self.assertEqual(statuses[first], "failed")
        self.assertEqual(statuses[second], "downloaded",
                         "очередь должна продолжиться со следующей строки")
        state = self.api.dl.state
        self.assertEqual(state["failed"], 1)
        self.assertEqual(state["done"], 1)
        error = self.api.db.conn.execute(
            "SELECT last_error FROM videos WHERE id=?", (first,)).fetchone()
        self.assertIn("диск отвалился", error["last_error"] or "")

    def test_settings_provider_failure_clears_running(self):
        """Исключение провайдера настроек - error в состоянии, а не вечный running."""
        make_video(self.api, "vid000000023", "Настройки")

        def broken_settings():
            raise RuntimeError("настройки недоступны")

        worker = DownloadWorker(self.api.db, broken_settings)
        result = worker.start()
        self.assertTrue(result["ok"], result)
        self.assertTrue(worker.wait(timeout=15), "воркер не завершился")
        state = worker.state
        self.assertFalse(state["running"], "running должен сброситься в finally")
        self.assertIn("настройки недоступны", state["error"] or "")

    def test_success_without_recorded_files_is_not_counted(self):
        """Отчёт «файлы есть», а в индекс не записан ни один - это не успех."""
        vid = make_video(self.api, "vid000000024", "Без файлов")

        def phantom(video, settings, *, stop, on_progress=None, dest=None,
                    **kwargs):
            return {"cancelled": False,
                    "files": [(str(self.dest / "нет-такого-файла.mp4"), "video")],
                    "info": {}, "error": None, "hash": None}

        self.fake_download(phantom)
        self.api.queue_start()
        self.assertTrue(self.api.dl.wait(timeout=15), "воркер не завершился")

        row = self.api.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()
        self.assertEqual(row["status"], "failed")
        state = self.api.dl.state
        self.assertEqual(state["done"], 0, "успех без записанных файлов не засчитывается")
        self.assertEqual(state["failed"], 1)


class TestEnqueueApi(QueueCase):
    def test_enqueue_starts_worker_and_downloads(self):
        vid = make_video(self.api, "vid000000004", "Из пикера")
        self.fake_download()
        result = self.api.enqueue({"ids": [vid]})
        self.assertEqual(result["queued"], 1)

        # enqueue запускает качалку сам - это смысл режима «Полная».
        self.assertTrue(self.api.dl.wait(timeout=15), "воркер не отработал")
        status = self.api.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (vid,)).fetchone()["status"]
        self.assertEqual(status, "downloaded")

    def test_enqueue_skips_already_downloaded(self):
        vid = make_video(self.api, "vid000000005", "Готовое")
        self.api.db.conn.execute(
            "UPDATE videos SET status='downloaded' WHERE id=?", (vid,))
        self.assertEqual(self.api.enqueue({"ids": [vid]})["queued"], 0)


class TestWorkerState(QueueCase):
    def test_state_is_a_copy(self):
        worker = DownloadWorker(self.api.db, self.api._current_settings)
        snap = worker.state
        snap["done"] = 99
        self.assertEqual(worker.state["done"], 0, "state отдаёт копию, не внутренность")


class TestQueueErrors(QueueCase):
    """Причина падения видна в списке очереди, а не только в журнале."""

    def setUp(self):
        super().setUp()
        self.fake_download()   # воркер не должен лезть в сеть

    def test_failed_row_carries_reason(self):
        vid = make_video(self.api, "vid000000007", "Плохое видео")
        repo.set_status(self.api.db.conn, [vid], "failed")
        repo.set_last_error(self.api.db.conn, vid,
                            "нет хранилища: Внешний 4ТБ не подключён")

        rows = repo.queue_rows(self.api.db.conn)
        self.assertEqual(rows[0]["last_error"],
                         "нет хранилища: Внешний 4ТБ не подключён")
        # И то же самое видит окно через опрос.
        snap = self.api.poll(0)
        self.assertEqual(snap["queue"][0]["last_error"],
                         "нет хранилища: Внешний 4ТБ не подключён")
        self.assertEqual(snap["queue"][0]["status"], "failed")

    def test_success_clears_previous_reason(self):
        vid = make_video(self.api, "vid000000008", "Было плохим")
        repo.set_last_error(self.api.db.conn, vid, "старая причина")
        repo.set_last_error(self.api.db.conn, vid, None)
        row = self.api.db.conn.execute(
            "SELECT last_error FROM videos WHERE id=?", (vid,)).fetchone()
        self.assertIsNone(row["last_error"])

    def test_retry_single_failed_row(self):
        vid = make_video(self.api, "vid000000009", "Повторить")
        repo.set_status(self.api.db.conn, [vid], "failed")
        repo.set_last_error(self.api.db.conn, vid, "временный сбой")

        # Повтор одной строки (кнопка в самой строке очереди) - без
        # storage_id: цель остаётся прежней (coalesce в enqueue).
        result = self.api.enqueue({"ids": [vid]})
        self.assertEqual(result["queued"], 1)
        self.assertTrue(self.api.dl.wait(timeout=15), "воркер не отработал")
        status = self.api.db.conn.execute(
            "SELECT status, last_error FROM videos WHERE id=?",
            (vid,)).fetchone()
        self.assertEqual(status["status"], "downloaded")
        self.assertIsNone(status["last_error"], "причина должна очиститься")
