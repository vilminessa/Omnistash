"""ASR: faster-whisper (app/asr.py) - отказы, сборка cue, параметры движка.

Модель и пакет в тестах не нужны: сегменты проверяются фейками, отказ без
пакета - подменой проверки установки, проводка параметров - фейковым
модулем faster_whisper в sys.modules. Сеть не используется.
"""

import importlib.util
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app import asr
from app.subtitles import (SUBTITLE_MODELS_DIR_NAME, AsrEngine,
                           EngineUnavailable, SubtitleCancelled)


def _has(name):
    """Пакет установлен в это окружение (тесты с ним пропускаются иначе)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _segment(start, end, text):
    return SimpleNamespace(start=start, end=end, text=text)


class TestCuesFromSegments(unittest.TestCase):
    def test_segments_become_cues_and_tick_progress(self):
        seen = []
        cues = asr.cues_from_segments(
            [_segment(0.5, 1.25, " Привет "), _segment(2.0, 3.0, "мир")],
            on_segment=lambda index, cue: seen.append((index, cue["text"])))
        self.assertEqual(cues, [
            {"start": 0.5, "end": 1.25, "text": "Привет"},
            {"start": 2.0, "end": 3.0, "text": "мир"},
        ])
        self.assertEqual(seen, [(0, "Привет"), (1, "мир")])

    def test_empty_and_zero_duration_are_dropped(self):
        cues = asr.cues_from_segments([
            _segment(0, 1, "   "),
            _segment(1, 1, "нулевой"),
            _segment(2, 1, "обратный"),
            _segment(3, 4, "живой"),
        ])
        self.assertEqual([cue["text"] for cue in cues], ["живой"])

    def test_stop_cancels_between_segments(self):
        stop = threading.Event()
        seen = []

        def tick(_index, cue):
            seen.append(cue["text"])
            stop.set()

        with self.assertRaises(SubtitleCancelled):
            asr.cues_from_segments([_segment(0, 1, "раз"),
                                    _segment(1, 2, "два")],
                                   stop=stop, on_segment=tick)
        self.assertEqual(seen, ["раз"], "stop проверяется не между сегментами")

    def test_stop_before_the_first_segment(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(SubtitleCancelled):
            asr.cues_from_segments([_segment(0, 1, "раз")], stop=stop)


class TestRefusals(unittest.TestCase):
    def test_missing_package_is_named_with_license(self):
        with mock.patch.object(asr, "_installed", return_value=False):
            ready, reason = asr.FasterWhisperEngine.availability()
            self.assertFalse(ready)
            self.assertIn("faster-whisper", reason)
            self.assertIn("MIT", reason)
            with self.assertRaises(EngineUnavailable) as caught:
                asr.FasterWhisperEngine().transcribe("audio.wav")
        self.assertIn("faster-whisper", str(caught.exception))
        self.assertIn("MIT", str(caught.exception))

    def test_missing_model_is_named_by_folder(self):
        with mock.patch.object(asr, "_installed", return_value=True), \
                mock.patch.object(asr, "_model_path", return_value=None):
            ready, reason = asr.FasterWhisperEngine.availability()
            self.assertFalse(ready)
            self.assertIn(SUBTITLE_MODELS_DIR_NAME, reason)
            self.assertIn("model.bin", reason)
            with self.assertRaises(EngineUnavailable):
                asr.FasterWhisperEngine().transcribe("audio.wav")

    def test_interface_is_kept(self):
        self.assertTrue(issubclass(asr.FasterWhisperEngine, AsrEngine))
        self.assertEqual(asr.FasterWhisperEngine.name, "faster-whisper")
        self.assertTrue(asr.FasterWhisperEngine.version)


class TestModelPath(unittest.TestCase):
    """Модель опознаётся как whisper: одного model.bin мало (там же OPUS-MT)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / SUBTITLE_MODELS_DIR_NAME
        self.root.mkdir()
        patcher = mock.patch.object(asr, "_models_dir", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _model(self, folder, files):
        folder.mkdir(parents=True, exist_ok=True)
        for name in files:
            (folder / name).write_bytes(b"x")
        return folder

    def test_opus_translation_model_is_not_taken(self):
        self._model(self.root / "opus-mt-en-ru",
                    ("model.bin", "shared_vocabulary.json", "source.spm"))
        self.assertIsNone(asr._model_path(),
                          "модель перевода принята за распознавание")

    def test_whisper_subfolder_wins_over_opus_folder(self):
        self._model(self.root / "opus-mt-en-ru",
                    ("model.bin", "shared_vocabulary.json"))
        whisper = self._model(self.root / "whisper-large-v3",
                              ("model.bin", "vocabulary.json"))
        self.assertEqual(asr._model_path(), whisper)

    def test_model_right_in_the_root_with_tokenizer(self):
        self._model(self.root, ("model.bin", "tokenizer.json"))
        self.assertEqual(asr._model_path(), self.root)

    def test_refusal_names_the_foreign_folder(self):
        opus = self._model(self.root / "opus-mt-en-ru",
                           ("model.bin", "shared_vocabulary.json"))
        with mock.patch.object(asr, "_installed", return_value=True):
            ready, reason = asr.FasterWhisperEngine.availability()
        self.assertFalse(ready)
        self.assertIn(str(opus), reason,
                      "чужая папка не названа в отказе")
        self.assertIn("whisper", reason.lower())


class TestTranscribeWiring(unittest.TestCase):
    """Параметры движка без настоящего пакета: фейковый faster_whisper."""

    def _run(self, *, lang="ru"):
        calls = {}

        class FakeModel:
            def __init__(self, path, **kwargs):
                calls["init"] = (path, kwargs)

            def transcribe(self, path, **kwargs):
                calls["transcribe"] = (path, kwargs)
                return [_segment(0, 1, " раз "), _segment(1, 2, "два")], None

        module = types.ModuleType("faster_whisper")
        module.WhisperModel = FakeModel
        ticks = []
        with mock.patch.dict(sys.modules, {"faster_whisper": module}), \
                mock.patch.object(asr, "_installed", return_value=True), \
                mock.patch.object(asr, "_model_path",
                                  return_value=Path("C:/models/whisper")):
            cues = asr.FasterWhisperEngine().transcribe(
                "audio.wav", lang=lang,
                on_segment=lambda index, cue: ticks.append(index))
        return calls, cues, ticks

    def test_options_language_and_cues(self):
        calls, cues, ticks = self._run()
        self.assertEqual(calls["init"][0], str(Path("C:/models/whisper")))
        self.assertEqual(calls["init"][1]["compute_type"], "int8")
        self.assertEqual(calls["init"][1]["device"], "cpu")
        options = calls["transcribe"][1]
        self.assertEqual(options["language"], "ru")
        self.assertIs(options["word_timestamps"], True)
        self.assertIs(options["vad_filter"], True)
        self.assertEqual([cue["text"] for cue in cues], ["раз", "два"])
        self.assertEqual(ticks, [0, 1])

    def test_no_language_means_auto_detection(self):
        calls, _cues, _ticks = self._run(lang=None)
        self.assertIsNone(calls["transcribe"][1]["language"])


@unittest.skipUnless(_has(asr.PACKAGE), "faster-whisper не установлен")
class TestInstalledPackage(unittest.TestCase):
    """С настоящим пакетом: доступность говорит правду про модель."""

    def test_availability_matches_the_model_folder(self):
        ready, reason = asr.FasterWhisperEngine.availability()
        model = asr._model_path()
        self.assertEqual(ready, model is not None)
        if model is None:
            self.assertIn(SUBTITLE_MODELS_DIR_NAME, reason)


if __name__ == "__main__":
    unittest.main()
