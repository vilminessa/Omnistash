"""Прямой HTTP-путь скачивания медиа Kemono-семейства (L3.2).

Сеть - локальный фикстурный HTTP-сервер в потоке: API поста отдаёт JSON,
медиахост - настоящие байты с Range (в том числе с обрывом на середине).
yt-dlp для Kemono-постов не вызывается вовсе - это проверяется подменой
YoutubeDL на падающий мок во всех тестах.
"""

import hashlib
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from app import downloader, sources

POST_URL = "https://kemono.cr/patreon/user/artist/post/101"
REMOTE_ID = "patreon:artist:101"


class Route:
    """Ответ фикстуры: тело/статус и управляемый обрыв соединения."""

    def __init__(self, body=b"", status=200, interrupt_after=None,
                 interrupts=0):
        self.body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.status = status
        self.interrupt_after = interrupt_after
        self.interrupts = interrupts
        self.hits = 0


class Handler(BaseHTTPRequestHandler):
    """GET фикстуры: Range-ответы для медиа и JSON/ошибки для API."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *args):    # тишина в выводе тестов
        pass

    def do_GET(self):              # noqa: N802 - имя требует http.server
        server = self.server
        path = self.path.split("?")[0]
        server.requests.append({
            "path": path, "raw": self.path,
            "range": self.headers.get("Range"),
            "ua": self.headers.get("User-Agent"),
            "time": time.monotonic(),
        })
        route = server.routes.get(path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        route.hits += 1
        if route.status != 200:
            self.send_response(route.status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = route.body
        start = 0
        header = self.headers.get("Range")
        if header and header.startswith("bytes="):
            try:
                start = int(header[len("bytes="):].split("-")[0])
            except ValueError:
                start = 0
        if start > len(body):
            # Range за пределами файла - честный 416, как у настоящего сервера.
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(body)}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        piece = body[start:]
        if start:
            self.send_response(206)
            self.send_header("Content-Range",
                             f"bytes {start}-{len(body) - 1}/{len(body)}")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(piece)))
        self.end_headers()
        try:
            if route.interrupt_after is not None and route.interrupts > 0:
                # Обрыв на середине: заявленная длина больше отправленного,
                # соединение закрывается - клиент обязан докачать Range'ом.
                route.interrupts -= 1
                self.wfile.write(piece[:route.interrupt_after])
                self.wfile.flush()
                self.close_connection = True
                return
            self.wfile.write(piece)
        except OSError:
            pass


class ServerCase(unittest.TestCase):
    """Временный каталог, локальный сервер и тихие лимиты/повторы."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dest = Path(self._tmp.name) / "downloads"
        self.dest.mkdir()
        self.routes: dict[str, Route] = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.routes = self.routes
        self.server.requests = []
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        # Паузы и повторы - не по-настоящему: тесты не ждут секунд.
        self.patch(downloader, "KEMONO_MEDIA_INTERVAL", 0)
        self.patch(downloader, "KEMONO_BACKOFF", 0)
        self.patch(downloader, "KEMONO_CHUNK", 1024)
        self.patch(sources, "KEMONO_INTERVAL", 0)
        # API Kemono - на локальный сервер; медиа URL и так локальные
        # (в фикстуре поста у каждого файла своё поле server).
        self.patch(sources, "_kemono_base",
                   lambda platform: f"http://127.0.0.1:{self.port}")
        # yt-dlp для Kemono-постов не вызывается: любой вызов - провал.
        self.ydl = mock.patch.object(
            downloader.yt_dlp, "YoutubeDL",
            side_effect=AssertionError("yt-dlp вызван для Kemono-поста"))
        self.ydl_mock = self.ydl.start()
        self.addCleanup(self.ydl.stop)
        # Профиль (аватары, кэш) - в temp, не в настоящий LOCALAPPDATA.
        from app import paths
        self.patch(paths, "profile_dir", lambda: Path(self._tmp.name))

    def patch(self, obj, name, value):
        patcher = mock.patch.object(obj, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)
        return patcher

    # ---------------------------------------------------------------- #

    def media_url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def serve_media(self, path: str, body, **kwargs) -> Route:
        route = Route(body, **kwargs)
        self.routes[path] = route
        return route

    def post_payload(self, *, file=None, attachments=(), title="Тестовый пост",
                     post_id="101"):
        """Пост в конверте kemono: {post, attachments, previews, videos}.

        file/attachments - пары (имя, путь); server каждого файла указывает
        на локальный фикстурный медиахост.
        """
        def item(name, path):
            return {"name": name, "path": path, "server": self.media_url("")}

        post = {"id": post_id, "user": "artist", "service": "patreon",
                "title": title, "content": "<p>Описание</p>",
                "published": "2024-02-03T04:05:06"}
        if file:
            post["file"] = item(*file)
        payload = {"post": post,
                   "attachments": [item(*pair) for pair in attachments],
                   "previews": [], "videos": []}
        self.routes[f"/api/v1/patreon/user/artist/post/{post_id}"] = Route(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        self.routes["/api/v1/patreon/user/artist/profile"] = Route(
            json.dumps({"name": "Artist", "post_count": 1}).encode("utf-8"))

    def download(self, settings=None, stop=None):
        settings = {"compute_hash": True, "keep_sidecar": True,
                    **(settings or {})}
        return downloader._download(
            {"webpage_url": POST_URL, "platform": "kemono",
             "remote_id": REMOTE_ID},
            settings, stop=stop or threading.Event(), dest=str(self.dest))

    def media_requests(self, path: str) -> list[dict]:
        return [item for item in self.server.requests if item["path"] == path]


class TestDirectDownload(ServerCase):
    def test_success_writes_file_sidecar_and_hash(self):
        body = b"main-media-bytes" * 100
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", body)

        result = self.download()

        self.assertIsNone(result["error"], result)
        self.assertFalse(result["cancelled"])
        self.assertEqual([kind for _path, kind in result["files"]],
                         ["video", "sidecar"])
        main = Path(result["files"][0][0])
        self.assertEqual(main.read_bytes(), body)
        expected = "sha256:" + hashlib.sha256(body).hexdigest()
        self.assertEqual(result["hash"], expected)
        sidecar = json.loads(main.with_suffix(".post.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(sidecar["hash"], expected)
        self.assertEqual(sidecar["platform"], "kemono")
        self.assertEqual(sidecar["remote_id"], REMOTE_ID)
        self.assertEqual(sidecar["info"]["file_count"], 1)
        # Заголовки адаптера: честный UA; первый запрос - без Range.
        media = self.media_requests("/data/clip.mp4")
        self.assertEqual(len(media), 1)
        self.assertTrue(media[0]["ua"].startswith("Omnistash/"))
        self.assertIsNone(media[0]["range"])
        self.ydl_mock.assert_not_called()

    def test_interrupted_download_resumes_with_range(self):
        body = bytes(range(256)) * 40          # 10 240 байт, несколько кусков
        half = len(body) // 2
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", body,
                         interrupt_after=half, interrupts=1)

        result = self.download()

        self.assertIsNone(result["error"], result)
        main = Path(result["files"][0][0])
        self.assertEqual(main.read_bytes(), body, "файл собран из двух кусков")
        self.assertFalse(main.with_name(main.name + ".part").exists())
        media = self.media_requests("/data/clip.mp4")
        self.assertEqual(len(media), 2, "первый обрыв - второй запрос")
        self.assertEqual(media[1]["range"], f"bytes={half}-", "докачка Range'ом")

    def test_403_is_blocked_with_hint(self):
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", b"x", status=403)

        result = self.download()

        self.assertIsNotNone(result["error"])
        self.assertEqual(result["kind"], "blocked")
        self.assertIn("403", result["error"])
        self.assertIn("сет", result["error"].lower(), "подсказка в тексте")
        self.assertEqual(result["files"], [])

    def test_404_is_unavailable(self):
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", b"", status=404)

        result = self.download()

        self.assertEqual(result["kind"], "unavailable")
        self.assertTrue(downloader.unavailable_error(result["error"]),
                        "очередь должна опознать удалённый файл")

    def test_deleted_post_is_unavailable(self):
        """404 самого поста: очередь тоже узнаёт «удалено», а не «упало»."""
        self.routes["/api/v1/patreon/user/artist/post/101"] = Route(status=404)

        result = self.download()

        self.assertEqual(result["kind"], "unavailable")
        self.assertTrue(downloader.unavailable_error(result["error"]))

    def test_attachments_downloaded_with_unique_names(self):
        self.post_payload(
            file=("clip.mp4", "/data/clip.mp4"),
            attachments=[("pic.jpg", "/data/pic.jpg"),
                         ("extra.zip", "/data/extra.zip"),
                         ("pic.jpg", "/data/pic2.jpg")])
        bodies = {"/data/clip.mp4": b"main", "/data/pic.jpg": b"pic1",
                  "/data/extra.zip": b"zip", "/data/pic2.jpg": b"pic2"}
        for path, body in bodies.items():
            self.serve_media(path, body)

        result = self.download()

        self.assertIsNone(result["error"], result)
        main = Path(result["files"][0][0])
        self.assertEqual(main.read_bytes(), b"main")
        extras = [Path(path) for path, kind in result["files"]
                  if kind == "sidecar" and not path.endswith(".post.json")]
        self.assertEqual(len(extras), 3, "каждое вложение скачано")
        self.assertEqual({item.read_bytes() for item in extras},
                         {b"pic1", b"zip", b"pic2"})
        self.assertEqual(len({item.name for item in extras}), 3,
                         "одинаковые имена вложений затёрли друг друга")
        for extra in extras:
            self.assertEqual(extra.parent.parent.name, ".attachments",
                             "вложения лежат в скрытой папке поста")

    def test_embed_mode_writes_folder_aggregate(self):
        body = b"main"
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", body)

        result = self.download(settings={"sidecar_mode": "embed"})

        self.assertIsNone(result["error"], result)
        main = Path(result["files"][0][0])
        self.assertFalse(main.with_suffix(".post.json").exists(),
                         "в режиме embed пофайловый сайдкар не пишется")
        data = json.loads((self.dest / ".omnistash.json")
                          .read_text(encoding="utf-8"))
        record = data["videos"][REMOTE_ID]
        self.assertEqual(record["hash"], result["hash"])
        self.assertEqual(record["platform"], "kemono")

    def test_many_files_with_rate_limit_all_downloaded(self):
        paths = [f"/data/f{i}.bin" for i in range(6)]
        self.post_payload(
            file=("f0.bin", paths[0]),
            attachments=[(f"f{i}.bin", path)
                         for i, path in enumerate(paths[1:], 1)])
        for path in paths:
            self.serve_media(path, b"x" * 100)

        with mock.patch.object(downloader, "KEMONO_MEDIA_INTERVAL", 0.01):
            result = self.download()

        self.assertIsNone(result["error"], result)
        saved = [Path(path) for path, kind in result["files"]
                 if kind in ("video", "sidecar")
                 and not path.endswith(".post.json")]
        self.assertEqual(len(saved), 6)
        self.assertTrue(all(item.read_bytes() == b"x" * 100 for item in saved))
        # Потолок параллельных скачиваний не нарушен: запросы идут по одному.
        times = [item["time"] for item in self.server.requests
                 if item["path"].startswith("/data/")]
        self.assertEqual(times, sorted(times), "запросы медиахоста последовательны")
        self.assertEqual(len(times), 6)

    def test_cancel_mid_file_leaves_part(self):
        body = b"y" * 8192
        stop = threading.Event()
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"))
        self.serve_media("/data/clip.mp4", body)

        def progress(delta):
            if delta.get("downloaded"):
                stop.set()            # человек нажал «Остановить» на первом куске

        result = downloader._download(
            {"webpage_url": POST_URL, "platform": "kemono",
             "remote_id": REMOTE_ID},
            {"compute_hash": True, "keep_sidecar": True},
            stop=stop, on_progress=progress, dest=str(self.dest))

        self.assertTrue(result["cancelled"])
        parts = list(self.dest.rglob("*.part"))
        self.assertEqual(len(parts), 1, "недокачанное остаётся в .part")
        self.assertEqual(parts[0].read_bytes(), body[:1024])


class TestNaming(unittest.TestCase):
    def test_token_stays_unique_when_id_is_truncated(self):
        """Хвост id в конце: обрезка не должна слить два поста в одно имя."""
        common = "patreon:" + "x" * 80
        first = downloader._kemono_token({"id": common + ":1"})
        second = downloader._kemono_token({"id": common + ":2"})
        self.assertNotEqual(first, second)
        self.assertLessEqual(len(first), 49)

    def test_scan_skips_hidden_attachments_folder(self):
        """Вложения в .attachments не заводят отдельных строк библиотеки."""
        from app import indexer
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".attachments" / "post"
            folder.mkdir(parents=True)
            (folder / "01-pic.jpg").write_bytes(b"x")
            (root / "video.mp4").write_bytes(b"y")
            found = [Path(path).name
                     for path, _size, _mtime in indexer._walk(root, True)]
        self.assertEqual(found, ["video.mp4"])


class TestPacing(unittest.TestCase):
    def test_pause_spaces_requests_one_per_second(self):
        """Лимит 1 rps: пауза перед каждым запросом, кроме первого."""
        clock = [1000.0]
        sleeps = []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        saved = downloader._media_last_request
        self.addCleanup(setattr, downloader, "_media_last_request", saved)
        with mock.patch.object(downloader, "KEMONO_MEDIA_INTERVAL", 0.5), \
                mock.patch.object(downloader.time, "monotonic",
                                  lambda: clock[0]), \
                mock.patch.object(downloader.time, "sleep", fake_sleep):
            downloader._media_last_request = 0.0
            downloader._media_pause()      # первый запрос - без паузы
            downloader._media_pause()
            downloader._media_pause()

        self.assertEqual(sleeps, [0.5, 0.5])


class TestQueueRow(ServerCase):
    """Настоящая очередь на настоящей качалке: строка становится downloaded."""

    def setUp(self):
        super().setUp()
        from app import repo, storages
        from app.db import Database
        from app.queue import DownloadWorker
        self.db = Database(Path(self._tmp.name) / "library.db")
        self.addCleanup(self.db.close)
        self.storage = storages.add(self.db.conn, str(self.dest))
        self.settings = {"retries": 3, "dest_dir": str(self.dest),
                         "default_storage_id": self.storage["id"],
                         "compute_hash": True, "keep_sidecar": True}
        self.logs = []
        self.worker = DownloadWorker(self.db, lambda: dict(self.settings),
                                     log=self.logs.append)
        self.vid, _created = repo.upsert_video(self.db.conn, {
            "platform": "kemono", "remote_id": REMOTE_ID,
            "key": f"kemono:{REMOTE_ID}", "title": "Пост 101",
            "webpage_url": POST_URL, "raw_json": "{}", "origin": "sidecar",
        })
        repo.enqueue(self.db.conn, [self.vid])

    def test_queue_marks_row_downloaded(self):
        self.post_payload(file=("clip.mp4", "/data/clip.mp4"),
                          attachments=[("a.jpg", "/data/a.jpg")])
        self.serve_media("/data/clip.mp4", b"main-bytes")
        self.serve_media("/data/a.jpg", b"att-bytes")

        self.assertTrue(self.worker.start()["ok"])
        self.assertTrue(self.worker.wait(timeout=15), "воркер не завершился")

        row = self.db.conn.execute(
            "SELECT status FROM videos WHERE id=?", (self.vid,)).fetchone()
        self.assertEqual(row["status"], "downloaded")
        files = [dict(item) for item in self.db.conn.execute(
            "SELECT kind, path, size, hash FROM files WHERE video_id=?",
            (self.vid,))]
        self.assertEqual(sorted(item["kind"] for item in files),
                         ["sidecar", "sidecar", "video"])
        video_file = next(item for item in files if item["kind"] == "video")
        self.assertTrue(str(video_file["hash"]).startswith("sha256:"))
        self.assertTrue(all(item["size"] for item in files))
        state = self.worker.state
        self.assertEqual((state["done"], state["failed"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
