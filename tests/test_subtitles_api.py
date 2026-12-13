"""S3: API и воркер субтитров (app/api/subtitles.py) на настоящей схеме.

База - временный профиль (GuiCase), ffmpeg и извлечение аудио подменены:
конвейер (задание -> воркер -> сайдкар -> кэш) проверяется без внешних
инструментов и без моделей. Движки фейковые, поэтому проверяем поведение:
гейты, прогресс, отмену, идемпотентный повтор, запись sidecar и права.
"""

import json
import re
import threading
import unittest
import wave
from pathlib import Path
from unittest import mock

from app import legal as legal_mod
from app import subtitles as subs_mod
from app.api import subtitles as sub_api
from app.api.subtitles import FakeAsrEngine, SubtitlesMixin
from app.gui import Api
from app.http import scopes as serve_scopes
from tests.test_gui import GuiCase, wait_until

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "ui_src" / "app.js"

SCOPE_OF_SUBTITLES = {
    "subtitles_status": "read",
    "subtitle_generate_start": "sources",
    "subtitle_generate_stop": "sources",
    "subtitle_translate_start": "sources",
    "subtitle_translate_stop": "sources",
    "subtitle_delete": "sources",
    "subtitle_models_start": "server_config",
    "subtitle_models_stop": "server_config",
}


class _BlockingAsr(FakeAsrEngine):
    """Фейковый ASR, который стоит на входе: прогресс/отмена видны извне."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()

    def transcribe(self, audio_path, *, lang=None, stop=None,
                   on_segment=None):
        cue = {"start": 0.0, "end": 1.0, "text": "сегмент"}
        if on_segment is not None:
            on_segment(0, cue)
        self.entered.set()
        self.release.wait(5)
        if stop is not None and stop.is_set():
            raise sub_api.SubtitleCancelled("остановлено")
        return [cue]


class SubtitlesApiCase(GuiCase):
    """Временная база профиля + строки видео/файлов для субтитров."""

    def setUp(self):
        super().setUp()
        self.api = self.make_api()
        self.conn = self.api.db.conn
        self.media = self.dir / "media"
        self.media.mkdir()
        self._n = 0

    def add_video(self, platform="youtube", media_kind="video"):
        """Строка видео и её главный медиафайл: (video_id, file_id, path)."""
        self._n += 1
        cursor = self.conn.execute(
            "INSERT INTO videos (key, platform, remote_id, status, media_kind, "
            "first_seen_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (f"{platform}:v{self._n}", platform, f"v{self._n}", "downloaded",
             media_kind, "t", "t"))
        video_id = int(cursor.lastrowid)
        path = self.media / f"video-{video_id}.mp4"
        path.write_bytes(b"placeholder media")
        stat = path.stat()
        cursor = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime) "
            "VALUES (?,?,?,?,?)",
            (video_id, "video", str(path), stat.st_size, stat.st_mtime))
        return video_id, int(cursor.lastrowid), path

    def add_subtitle(self, video_id, text=None, *, name=None, meta=None):
        """Строка files kind='subtitle' и файл на диске: (file_id, path)."""
        self._n += 1
        path = self.media / (name or f"track-{self._n}.en.asr.v1.vtt")
        text = (text if text is not None else
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.500\nHello\n\n"
                "00:00:03.000 --> 00:00:04.000\nWorld\n")
        path.write_text(text, encoding="utf-8")
        stat = path.stat()
        meta = meta if meta is not None else {"origin": "asr", "lang": "en",
                                             "version": 1}
        cursor = self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, mtime, "
            "format_json) VALUES (?,?,?,?,?,?)",
            (video_id, "subtitle", str(path), stat.st_size, stat.st_mtime,
             json.dumps(meta, ensure_ascii=False)))
        return int(cursor.lastrowid), path

    def patch_ffmpeg(self, path="ffmpeg"):
        patcher = mock.patch("app.api.subtitles._find_ffmpeg",
                             return_value=path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def patch_extract(self, seconds=1.0):
        """Извлечение аудио без ffmpeg: пишет валидный WAV нужной длины."""

        def extract(_ffmpeg, _source, target, _stop):
            with wave.open(str(target), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b"\x00\x00" * int(16000 * seconds))

        patcher = mock.patch("app.api.subtitles._extract_audio",
                             side_effect=extract)
        patcher.start()
        self.addCleanup(patcher.stop)

    def patch_engine(self, engine):
        """Подменить реестр ASR: фабрика отдаёт готовый движок."""
        patcher = mock.patch.dict(sub_api.ASR_ENGINES,
                                  {"fake": lambda: engine})
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait_subs(self, timeout=15.0):
        """Дождаться конца прогона субтитров и вернуть честный статус."""
        wait_until(lambda: not self.api.subtitles_status()["running"],
                   timeout=timeout, message="воркер субтитров не завершился")
        return self.api.subtitles_status()

    def count(self, table, where="1=1", args=()):
        return int(self.conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", args
        ).fetchone()["n"])

    def tracks(self):
        return self.conn.execute(
            "SELECT * FROM files WHERE kind='subtitle' ORDER BY id").fetchall()

    def jobs(self):
        return self.conn.execute(
            "SELECT * FROM subtitle_jobs ORDER BY id").fetchall()


class TestSubtitlesStatus(SubtitlesApiCase):
    def test_defaults_are_real_facts(self):
        self.patch_ffmpeg(None)
        got = self.api.subtitles_status({})
        self.assertTrue(got["ok"], got)
        self.assertIs(got["ffmpeg"], False)
        self.assertEqual(got["models"], {"present": False, "count": 0})
        self.assertIs(got["running"], False)
        self.assertEqual(got["progress"]["done"], 0)
        self.assertEqual(got["counts"]["jobs"], 0)
        self.assertEqual(got["counts"]["tracks"], 0)
        self.assertIsNone(got["summary"])

    def test_ffmpeg_and_models_are_the_folder_fact(self):
        self.patch_ffmpeg("C:/bin/ffmpeg.exe")
        models = self.dir / sub_api.SUBTITLE_MODELS_DIR_NAME
        models.mkdir()
        (models / "asr.bin").write_bytes(b"x")
        got = self.api.subtitles_status({})
        self.assertIs(got["ffmpeg"], True)
        self.assertEqual(got["models"], {"present": True, "count": 1})

    def test_counts_come_from_the_database(self):
        video_id, _file_id, _path = self.add_video()
        self.add_subtitle(video_id)
        self.add_subtitle(video_id, name="second.en.asr.v2.vtt")
        sub_api.repo.job_create(
            self.conn, video_id, kind="asr", lang="ru", engine="fake",
            engine_version="0", settings_hash="s", source_hash="h1")
        sub_api.repo.job_create(
            self.conn, video_id, kind="asr", lang="en", engine="fake",
            engine_version="0", settings_hash="s", source_hash="h2")
        got = self.api.subtitles_status({})["counts"]
        self.assertEqual(got["jobs"], 2)
        self.assertEqual(got["queued"], 2)
        self.assertEqual(got["tracks"], 2)


class TestGates(SubtitlesApiCase):
    def test_generate_without_ffmpeg_is_refused_by_name(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg(None)
        got = self.api.subtitle_generate_start({"ids": [video_id],
                                                "lang": "ru"})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("ffmpeg"), False)
        self.assertIn("ffmpeg", got["error"].lower())
        self.assertIs(self.api.poll(0)["busy"], False)

    def test_generate_without_language_is_named(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        got = self.api.subtitle_generate_start({"ids": [video_id]})
        self.assertIs(got["ok"], False)
        self.assertIn("язык", got["error"].lower())

    def test_unknown_asr_engine_is_refused_by_name(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        got = self.api.subtitle_generate_start(
            {"ids": [video_id], "lang": "ru", "engine": "nope"})
        self.assertIs(got["ok"], False)
        self.assertIn("неизвестный движок", got["error"])
        self.assertIn("nope", got["error"])

    def test_online_translation_is_not_configured(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _track = self.add_subtitle(video_id)
        got = self.api.subtitle_translate_start(
            {"file_ids": [file_id], "lang": "ru", "engine": "online"})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("online"), True)
        self.assertIn("не настроен", got["error"])

    def test_unknown_translator_is_refused_by_name(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _track = self.add_subtitle(video_id)
        got = self.api.subtitle_translate_start(
            {"file_ids": [file_id], "lang": "ru", "engine": "nope"})
        self.assertIs(got["ok"], False)
        self.assertIn("неизвестный движок перевода", got["error"])

    def test_models_are_honestly_not_built(self):
        for got in (self.api.subtitle_models_start({}),
                    self.api.subtitle_models_stop({})):
            self.assertIs(got["ok"], False)
            self.assertIn("не построено: модели", got["error"])

    def test_adult_rows_need_confirmation(self):
        video_id, _file_id, _path = self.add_video(platform="pornhub")
        self.patch_ffmpeg()
        self.patch_extract()
        got = self.api.subtitle_generate_start({"ids": [video_id],
                                                "lang": "ru"})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("adult_confirm"), True)
        self.assertEqual(self.count("subtitle_jobs"), 0)
        legal_mod.accept(adult=True)
        got = self.api.subtitle_generate_start({"ids": [video_id],
                                                "lang": "ru"})
        self.assertIs(got["ok"], True, got)
        self.wait_subs()


class TestEngineSelection(SubtitlesApiCase):
    """Реальные движки - опция: реестр знает имена, дефолт остаётся fake."""

    def test_registry_has_real_engines_and_fake_stays_default(self):
        self.assertIn("faster-whisper", sub_api.ASR_ENGINES)
        self.assertIn("opus-mt", sub_api.TRANSLATORS)
        self.assertIs(sub_api.ASR_ENGINES["fake"], sub_api.FakeAsrEngine)
        self.assertEqual(sub_api.DEFAULT_ASR_ENGINE, "fake")
        self.assertEqual(sub_api.DEFAULT_MT_ENGINE, "fake")

    def test_asr_engine_without_package_is_refused_by_name(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        with mock.patch("app.asr._installed", return_value=False):
            got = self.api.subtitle_generate_start(
                {"ids": [video_id], "lang": "ru", "engine": "faster-whisper"})
        self.assertIs(got["ok"], False, got)
        self.assertEqual(got["engine"], "faster-whisper")
        self.assertIn("faster-whisper", got["error"])
        self.assertIn("MIT", got["error"])
        self.assertEqual(self.count("subtitle_jobs"), 0,
                         "недоступный движок всё равно поставил задание")

    def test_mt_engine_without_packages_is_refused_by_name(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _track = self.add_subtitle(video_id,
                                           name="movie.en.asr.v1.vtt")
        with mock.patch("app.translate._installed", return_value=False):
            got = self.api.subtitle_translate_start(
                {"file_ids": [file_id], "lang": "ru", "engine": "opus-mt"})
        self.assertIs(got["ok"], False, got)
        self.assertEqual(got["engine"], "opus-mt")
        for name in ("ctranslate2", "sentencepiece", "huggingface_hub"):
            self.assertIn(name, got["error"])
        self.assertEqual(self.count("subtitle_jobs"), 0,
                         "недоступный движок всё равно поставил задание")


class TestGenerateWorker(SubtitlesApiCase):
    def test_sidecar_is_written_and_the_job_is_done(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        self.patch_extract(seconds=1.0)
        got = self.api.subtitle_generate_start({"ids": [video_id],
                                                "lang": "ru"})
        self.assertIs(got["ok"], True, got)
        self.assertEqual(got["queued"], 1)
        status = self.wait_subs()
        self.assertIn("Готово", status["summary"])
        self.assertIs(self.api.poll(0)["busy"], False)
        self.assertIs(self.api.poll(0)["subtitles"]["running"], False)

        tracks = self.tracks()
        self.assertEqual(len(tracks), 1)
        track = tracks[0]
        self.assertTrue(track["path"].endswith(".ru.asr.v1.vtt"))
        path = Path(track["path"])
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("WEBVTT"))
        meta = json.loads(track["format_json"])
        self.assertEqual(meta["origin"], "asr")
        self.assertEqual(meta["lang"], "ru")
        self.assertEqual(meta["version"], 1)

        job = self.jobs()[0]
        self.assertEqual(job["status"], "done")
        self.assertEqual(int(job["output_file_id"]), int(track["id"]))
        run = self.conn.execute(
            "SELECT * FROM runs WHERE kind='subtitles' "
            "ORDER BY id DESC LIMIT 1").fetchone()
        self.assertIsNotNone(run)
        self.assertIsNotNone(run["finished_at"])
        self.assertEqual(json.loads(run["stats_json"])["done"], 1)
        self.assertEqual(list(path.parent.glob("*.part")), [])

    def test_repeat_run_is_skipped_by_cache(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        self.patch_extract()
        self.assertTrue(self.api.subtitle_generate_start(
            {"ids": [video_id], "lang": "ru"})["ok"])
        self.wait_subs()
        before = self.count("files", "kind='subtitle'")
        again = self.api.subtitle_generate_start({"ids": [video_id],
                                                  "lang": "ru"})
        self.assertIs(again["ok"], True, again)
        self.assertEqual(again["queued"], 0)
        self.assertEqual(again["cached"], 1)
        self.assertEqual(self.count("files", "kind='subtitle'"), before)
        self.assertEqual(self.count("subtitle_jobs"), 1,
                         "повтор создал второе задание")
        self.assertIs(self.api.subtitles_status()["running"], False)

    def test_progress_is_visible_and_second_start_is_refused(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        self.patch_extract()
        blocking = _BlockingAsr()
        self.patch_engine(blocking)
        self.addCleanup(blocking.release.set)
        self.assertTrue(self.api.subtitle_generate_start(
            {"ids": [video_id], "lang": "ru"})["ok"])
        self.assertTrue(blocking.entered.wait(5), "воркер не дошёл до сегмента")
        status = self.api.subtitles_status()
        self.assertIs(status["running"], True)
        self.assertEqual(status["progress"]["total"], 1)
        self.assertEqual(status["progress"]["done"], 0)
        self.assertEqual(status["progress"]["segments"], 1)
        self.assertIs(self.api.poll(0)["busy"], True)
        self.assertEqual(self.api.poll(0)["subtitles"]["segments"], 1)
        second = self.api.subtitle_generate_start({"ids": [video_id],
                                                   "lang": "ru"})
        self.assertIs(second["ok"], False)
        self.assertIn("уже идёт", second["error"])
        self.assertEqual(self.count("subtitle_jobs"), 1,
                         "второй запуск создал задание поверх идущего")
        blocking.release.set()
        status = self.wait_subs()
        self.assertIn("Готово", status["summary"])

    def test_stop_cancels_between_segments_without_a_partial_file(self):
        video_id, _file_id, _path = self.add_video()
        self.patch_ffmpeg()
        self.patch_extract()
        blocking = _BlockingAsr()
        self.patch_engine(blocking)
        self.addCleanup(blocking.release.set)
        self.assertTrue(self.api.subtitle_generate_start(
            {"ids": [video_id], "lang": "ru"})["ok"])
        self.assertTrue(blocking.entered.wait(5), "воркер не дошёл до сегмента")
        self.assertTrue(self.api.subtitle_generate_stop({})["ok"])
        blocking.release.set()
        status = self.wait_subs()
        self.assertIn("Остановлено", status["summary"])
        self.assertIs(self.api.poll(0)["busy"], False)
        job = self.jobs()[0]
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(self.count("files", "kind='subtitle'"), 0,
                         "отмена записала сайдкар")
        self.assertEqual(list(self.media.glob("*.part")), [])

    def test_stop_when_idle_is_named(self):
        got = self.api.subtitle_generate_stop({})
        self.assertIs(got["ok"], False)
        self.assertIn("не идёт", got["error"])


class TestTranslateWorker(SubtitlesApiCase):
    def test_translation_keeps_timings_and_writes_the_sidecar(self):
        video_id, _file_id, _path = self.add_video()
        file_id, source = self.add_subtitle(
            video_id, name="movie.en.asr.v1.vtt",
            meta={"origin": "asr", "lang": "en", "version": 1})
        original = subs_mod.parse_vtt(source.read_text(encoding="utf-8"))
        got = self.api.subtitle_translate_start({"file_ids": [file_id],
                                                 "lang": "ru"})
        self.assertIs(got["ok"], True, got)
        self.assertEqual(got["queued"], 1)
        status = self.wait_subs()
        self.assertIn("Готово", status["summary"])

        tracks = self.tracks()
        self.assertEqual(len(tracks), 2)
        translated_row = [row for row in tracks
                          if row["id"] != file_id][0]
        self.assertTrue(translated_row["path"].endswith(
            "movie.en-ru.mt.v1.vtt"))
        translated = subs_mod.parse_vtt(
            Path(translated_row["path"]).read_text(encoding="utf-8"))
        self.assertEqual(len(translated), len(original))
        for before, after in zip(original, translated):
            self.assertEqual(before["start"], after["start"])
            self.assertEqual(before["end"], after["end"])
            self.assertTrue(after["text"].startswith("[ru] "))
        job = self.jobs()[0]
        self.assertEqual(job["status"], "done")
        self.assertEqual(int(job["output_file_id"]),
                         int(translated_row["id"]))

    def test_repeat_translation_is_skipped_by_cache(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _source = self.add_subtitle(video_id)
        self.assertTrue(self.api.subtitle_translate_start(
            {"file_ids": [file_id], "lang": "ru"})["ok"])
        self.wait_subs()
        again = self.api.subtitle_translate_start({"file_ids": [file_id],
                                                   "lang": "ru"})
        self.assertIs(again["ok"], True, again)
        self.assertEqual(again["cached"], 1)
        self.assertEqual(again["queued"], 0)
        self.assertEqual(self.count("subtitle_jobs"), 1)
        self.assertEqual(self.count("files", "kind='subtitle'"), 2)

    def test_non_subtitle_id_is_not_a_track(self):
        _video_id, media_id, _path = self.add_video()
        got = self.api.subtitle_translate_start({"file_ids": [media_id],
                                                 "lang": "ru"})
        self.assertIs(got["ok"], False)
        self.assertIn("не найдены", got["error"])

    def test_same_language_is_skipped_with_a_reason(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _source = self.add_subtitle(video_id)  # язык en
        got = self.api.subtitle_translate_start({"file_ids": [file_id],
                                                 "lang": "en"})
        self.assertIs(got["ok"], False)
        self.assertIn("совпадает", got["error"])


class TestDelete(SubtitlesApiCase):
    def test_track_row_and_file_are_removed(self):
        video_id, _file_id, _path = self.add_video()
        file_id, path = self.add_subtitle(video_id)
        got = self.api.subtitle_delete({"file_ids": [file_id]})
        self.assertIs(got["ok"], True, got)
        self.assertEqual(got["removed"], 1)
        self.assertFalse(path.exists())
        self.assertEqual(self.count("files", "id=?", (file_id,)), 0)

    def test_non_subtitle_id_is_skipped_not_deleted(self):
        _video_id, media_id, path = self.add_video()
        got = self.api.subtitle_delete({"file_ids": [media_id]})
        self.assertIs(got["ok"], True, got)
        self.assertEqual(got["removed"], 0)
        self.assertEqual(got["skipped"], 1)
        self.assertTrue(path.exists())

    def test_delete_needs_adult_confirmation(self):
        video_id, _file_id, _path = self.add_video(platform="pornhub")
        file_id, path = self.add_subtitle(video_id)
        got = self.api.subtitle_delete({"file_ids": [file_id]})
        self.assertIs(got["ok"], False)
        self.assertIs(got.get("adult_confirm"), True)
        self.assertTrue(path.exists())
        legal_mod.accept(adult=True)
        got = self.api.subtitle_delete({"file_ids": [file_id]})
        self.assertIs(got["ok"], True, got)
        self.assertFalse(path.exists())

    def test_job_output_is_detached_not_deleted(self):
        video_id, _file_id, _path = self.add_video()
        file_id, _path = self.add_subtitle(video_id)
        job = sub_api.repo.job_create(
            self.conn, video_id, kind="asr", lang="ru", engine="fake",
            engine_version="0", settings_hash="s", source_hash="h",
            source_file_id=file_id)
        sub_api.repo.job_finish(self.conn, int(job["id"]), "done",
                                output_file_id=file_id)
        self.assertTrue(self.api.subtitle_delete(
            {"file_ids": [file_id]})["ok"])
        row = self.conn.execute(
            "SELECT * FROM subtitle_jobs WHERE id=?",
            (int(job["id"]),)).fetchone()
        self.assertIsNotNone(row, "история задания удалена вместе с файлом")
        self.assertIsNone(row["output_file_id"])


def _clean(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE)
    return text


def _js_list(js: str, name: str) -> list:
    match = re.search(rf"var {name} = \[(.*?)\];", js, re.DOTALL)
    assert match, f"{name} пропал из ui_src/app.js"
    return re.findall(r'"([A-Za-z0-9_]+)"', match.group(1))


def _js_scope_map(js: str) -> dict:
    match = re.search(r"var HTTP_SCOPE_OF = \{(.*?)\};", js, re.DOTALL)
    assert match, "HTTP_SCOPE_OF пропал из ui_src/app.js"
    return dict(re.findall(r'"([A-Za-z0-9_]+)": "([a-z_]+)"', match.group(1)))


class TestScopesAndMirror(unittest.TestCase):
    def test_scopes_are_declared(self):
        for name, scope in SCOPE_OF_SUBTITLES.items():
            with self.subTest(name=name):
                self.assertEqual(serve_scopes.scope_for(name), scope)

    def test_client_mirror_matches_the_server(self):
        js = _clean(JS.read_text(encoding="utf-8"))
        mapping = _js_scope_map(js)
        methods = _js_list(js, "HTTP_METHODS")
        for name, scope in SCOPE_OF_SUBTITLES.items():
            with self.subTest(name=name):
                self.assertEqual(mapping.get(name), scope,
                                 f"{name} пропал из зеркала клиента")
                self.assertIn(name, methods,
                              f"{name} пропал из HTTP-целей клиента")

    def test_targets_resolve_to_the_mixin(self):
        self.assertIn(SubtitlesMixin, Api.__mro__,
                      "миксин субтитров не подключён к Api")
        for name in SCOPE_OF_SUBTITLES:
            with self.subTest(name=name):
                owners = [cls for cls in Api.__mro__ if name in vars(cls)]
                self.assertIs(owners[-1], SubtitlesMixin,
                              f"{name}: реализация не в SubtitlesMixin")

    def test_poll_carries_the_worker_progress(self):
        api = Api.__new__(Api)  # форма снимка без базы
        api._lock = threading.RLock()
        api._subs = {"running": False, "done": 2, "total": 3, "job": 7,
                     "kind": "asr", "file": "9", "segments": 4,
                     "summary": "Готово", "error": None}
        snapshot = api._subtitles_poll()
        self.assertEqual(snapshot["done"], 2)
        self.assertEqual(snapshot["total"], 3)
        self.assertEqual(snapshot["job"], 7)
        self.assertEqual(snapshot["segments"], 4)


if __name__ == "__main__":
    unittest.main()
