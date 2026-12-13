"""Перевод: OPUS-MT на CTranslate2 (app/translate.py) - отказы и сборка cue.

Настоящие пакеты и модели в тестах не нужны: сборка cue проверяется
фейковым переводчиком, стек - фейковыми модулями ctranslate2/sentencepiece,
модель - временной папкой. Сеть не используется: кэш hub только читается
(local_files_only) и в тестах подменяется.
"""

import importlib.util
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app import translate
from app.subtitles import (SUBTITLE_MODELS_DIR_NAME, EngineUnavailable,
                           SubtitleCancelled, Translator)


def _has(name):
    """Пакет установлен в это окружение (тесты с ним пропускаются иначе)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


class _FakeCt2Translator:
    instances = []

    def __init__(self, path, **kwargs):
        self.path = path
        self.kwargs = kwargs
        self.calls = []
        _FakeCt2Translator.instances.append(self)

    def translate_batch(self, batch, beam_size=None):
        self.calls.append((batch, beam_size))
        return [SimpleNamespace(hypotheses=[
            [f"T:{token}" for token in batch[0]]])]


class _FakeSentencePiece:
    def __init__(self, model_file):
        self.model_file = model_file
        self.encoded = []

    def encode(self, text, out_type=str):
        self.encoded.append((text, out_type))
        return text.split()

    def decode(self, tokens):
        return " ".join(tokens)


def _fake_stack():
    return (SimpleNamespace(Translator=_FakeCt2Translator),
            SimpleNamespace(SentencePieceProcessor=_FakeSentencePiece))


class TestTranslatedCues(unittest.TestCase):
    def test_timings_are_kept_and_only_text_changes(self):
        seen = []
        cues = translate.translated_cues(
            [{"start": 1.0, "end": 2.5, "text": "hello\nworld"},
             {"start": 3.0, "end": 4.0, "text": "   "},
             {"start": 5.0, "end": 6.0, "text": "bye"}],
            lambda text: f"[ru] {text}",
            on_segment=lambda index, cue: seen.append((index, cue["text"])))
        self.assertEqual([(cue["start"], cue["end"]) for cue in cues],
                         [(1.0, 2.5), (5.0, 6.0)])
        self.assertEqual([cue["text"] for cue in cues],
                         ["[ru] hello world", "[ru] bye"])
        self.assertEqual(seen, [(0, "[ru] hello world"), (2, "[ru] bye")])

    def test_empty_translation_is_dropped(self):
        cues = translate.translated_cues(
            [{"start": 0, "end": 1, "text": "раз"},
             {"start": 1, "end": 2, "text": "два"}],
            lambda text: "" if text == "два" else "ok")
        self.assertEqual([cue["text"] for cue in cues], ["ok"])

    def test_stop_cancels_between_cues(self):
        stop = threading.Event()

        def tick(_index, _cue):
            stop.set()

        with self.assertRaises(SubtitleCancelled):
            translate.translated_cues(
                [{"start": 0, "end": 1, "text": "раз"},
                 {"start": 1, "end": 2, "text": "два"}],
                lambda text: text, stop=stop, on_segment=tick)


class TestPair(unittest.TestCase):
    def test_region_is_dropped(self):
        self.assertEqual(translate._pair("en-US", "RU"), ("en", "ru"))

    def test_garbage_is_none(self):
        for args in ((None, "ru"), ("en", ""), ("", None)):
            self.assertIsNone(translate._pair(*args), args)

    def test_repo_name(self):
        self.assertEqual(translate._repo("ru", "en"),
                         "Helsinki-NLP/opus-mt-ru-en")


class TestRefusals(unittest.TestCase):
    def test_missing_packages_are_named_with_licenses(self):
        with mock.patch.object(translate, "_installed", return_value=False):
            ready, reason = translate.OpusMtTranslator.availability()
            self.assertFalse(ready)
            for name in ("ctranslate2", "sentencepiece", "huggingface_hub"):
                self.assertIn(name, reason)
            self.assertIn("MIT", reason)
            with self.assertRaises(EngineUnavailable) as caught:
                translate.OpusMtTranslator().translate(
                    [{"start": 0, "end": 1, "text": "hi"}],
                    source_lang="en", target_lang="ru")
        for name in ("ctranslate2", "sentencepiece", "huggingface_hub"):
            self.assertIn(name, str(caught.exception))

    def test_missing_languages_are_named(self):
        with mock.patch.object(translate, "_stack",
                               return_value=_fake_stack()):
            with self.assertRaises(EngineUnavailable) as caught:
                translate.OpusMtTranslator().translate(
                    [{"start": 0, "end": 1, "text": "hi"}])
        self.assertIn("язык", str(caught.exception))

    def test_missing_model_is_named_by_pair_and_folder(self):
        with mock.patch.object(translate, "_stack",
                               return_value=_fake_stack()), \
                mock.patch.object(translate, "_model_dir", return_value=None):
            with self.assertRaises(EngineUnavailable) as caught:
                translate.OpusMtTranslator().translate(
                    [{"start": 0, "end": 1, "text": "hi"}],
                    source_lang="en", target_lang="ru")
        message = str(caught.exception)
        self.assertIn("opus-mt-en-ru", message)
        self.assertIn(SUBTITLE_MODELS_DIR_NAME, message)

    def test_interface_and_beam_are_kept(self):
        self.assertTrue(issubclass(translate.OpusMtTranslator, Translator))
        self.assertEqual(translate.OpusMtTranslator.name, "opus-mt")
        self.assertTrue(2 <= translate.BEAM_SIZE <= 4,
                        "beam вне исследованного диапазона 2..4")


class TestModelDir(unittest.TestCase):
    def test_profile_folder_wins_over_hub(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("app.paths.profile_dir", return_value=Path(tmp)), \
                mock.patch.object(translate, "_hub_snapshot",
                                  side_effect=AssertionError("hub не нужен")):
            model = Path(tmp) / SUBTITLE_MODELS_DIR_NAME / "opus-mt-en-ru"
            model.mkdir(parents=True)
            (model / "model.bin").write_bytes(b"x")
            self.assertEqual(translate._model_dir("en", "ru"), model)

    def test_short_name_and_hub_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("app.paths.profile_dir", return_value=Path(tmp)), \
                mock.patch.object(translate, "_hub_snapshot",
                                  return_value=Path("C:/hub/snapshot")) as hub:
            self.assertEqual(translate._model_dir("en", "ru"),
                             Path("C:/hub/snapshot"))
            hub.assert_called_once_with("en", "ru")
            model = Path(tmp) / SUBTITLE_MODELS_DIR_NAME / "en-ru"
            model.mkdir(parents=True)
            (model / "model.bin").write_bytes(b"x")
            self.assertEqual(translate._model_dir("en", "ru"), model)
            self.assertEqual(hub.call_count, 1, "профиль не главнее кэша hub")

    def test_no_model_anywhere_is_none(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("app.paths.profile_dir", return_value=Path(tmp)), \
                mock.patch.object(translate, "_hub_snapshot",
                                  return_value=None):
            self.assertIsNone(translate._model_dir("en", "ru"))


class TestTranslateWithFakeStack(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.model = Path(self._tmp.name)
        for name in ("model.bin", "source.spm", "target.spm"):
            (self.model / name).write_bytes(b"x")
        _FakeCt2Translator.instances.clear()

    def _translate(self, cues, **kwargs):
        with mock.patch.object(translate, "_stack",
                               return_value=_fake_stack()), \
                mock.patch.object(translate, "_model_dir",
                                  return_value=self.model):
            return translate.OpusMtTranslator().translate(cues, **kwargs)

    def test_ct2_options_threads_and_beam(self):
        out = self._translate(
            [{"start": 1.0, "end": 2.5, "text": "hello world"}],
            source_lang="en-US", target_lang="ru")
        self.assertEqual(out, [{"start": 1.0, "end": 2.5,
                                "text": "T:hello T:world"}])
        engine = _FakeCt2Translator.instances[0]
        self.assertEqual(engine.path, str(self.model))
        self.assertEqual(engine.kwargs["device"], "cpu")
        self.assertEqual(engine.kwargs["compute_type"], "int8")
        self.assertEqual(engine.kwargs["intra_threads"],
                         max(1, os.cpu_count() or 1))
        self.assertEqual(engine.calls[0][1], translate.BEAM_SIZE)

    def test_tokenizer_files_are_required(self):
        for name in ("source.spm", "target.spm"):
            path = self.model / name
            saved = path.read_bytes()
            path.unlink()
            with self.subTest(name=name):
                with self.assertRaises(EngineUnavailable) as caught:
                    self._translate(
                        [{"start": 0, "end": 1, "text": "hi"}],
                        source_lang="en", target_lang="ru")
                self.assertIn(name, str(caught.exception))
            path.write_bytes(saved)

    def test_stop_cancels_the_rest(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(SubtitleCancelled):
            self._translate([{"start": 0, "end": 1, "text": "hi"}],
                            source_lang="en", target_lang="ru", stop=stop)


_ALL_PACKAGES = all(_has(name) for name, _license in translate.PACKAGES)


@unittest.skipUnless(_ALL_PACKAGES,
                     "ctranslate2/sentencepiece/huggingface_hub "
                     "не установлены")
class TestInstalledPackages(unittest.TestCase):
    def test_availability_is_true(self):
        ready, reason = translate.OpusMtTranslator.availability()
        self.assertTrue(ready, reason)


if __name__ == "__main__":
    unittest.main()
