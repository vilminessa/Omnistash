"""Установка весов моделей лиц (app/faces_models.py) без настоящей сети.

Сеть подменяется швом `_open`: тест не ходит в интернет и не зависит от
него. Манифест подменяется маленькими файлами - проверяются правила
установки, а не размер настоящих весов (их пины сверяет
test_real_manifest_is_complete).

Что закрепляется:
  * успешная установка пишет оба файла, прогресс называет фазы, повтор -
    already без сети;
  * битый sha256/размер не ставится, старая папка остаётся целой;
  * отмена оставляет пусто, а не половину;
  * отсутствие сети, места и LFS-указатель вместо весов названы причиной;
  * модель не загружается без файлов (FaceModels.load отказывает).
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app import faces, faces_models


def body(name: str) -> bytes:
    return f"веса {name}".encode("utf-8")


def entry(name: str, data: bytes) -> dict:
    return {"name": name, "component": f"тест {name}", "license": "MIT",
            "url": f"https://example.invalid/{name}", "page": "",
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class _FakeResponse:
    """Ответ urllib: тело частями, Content-Length как у настоящего сервера."""

    def __init__(self, data: bytes, *, length: bool = True):
        self._data = data
        self._pos = 0
        self.headers = {"Content-Length": str(len(data))} if length else {}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self._data) - self._pos
        chunk = self._data[self._pos:self._pos + size]
        self._pos += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class InstallerCase(unittest.TestCase):
    """Временный профиль и подменённый манифест: настоящая сеть не нужна."""

    NAMES = (faces.DETECTOR_MODEL, faces.EMBEDDER_MODEL)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="omnistash-models-")
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.bodies = {f"https://example.invalid/{name}": body(name)
                       for name in self.NAMES}
        self.models = tuple(entry(name, self.bodies[f"https://example.invalid/{name}"])
                            for name in self.NAMES)
        for target, value in (
                ("app.faces_models.profile_dir", lambda: self.dir),
                ("app.faces_models.MODELS", self.models),
                ("app.faces_models.RETRY_DELAY", 0)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        faces_models.clear_hash_cache()
        self.addCleanup(faces_models.clear_hash_cache)
        self.calls: list[str] = []

    def serve(self, bodies: dict | None = None, fail: Exception | None = None,
              length: bool = True):
        """Подменить сетевой шов: тела по URL или один сбой на все запросы."""
        bodies = bodies if bodies is not None else self.bodies

        def fake_open(request, timeout=120):
            self.calls.append(request.full_url)
            if fail is not None:
                raise fail
            return _FakeResponse(bodies[request.full_url], length=length)

        patcher = mock.patch("app.faces_models._open", fake_open)
        patcher.start()
        self.addCleanup(patcher.stop)

    def installed_folder(self) -> Path:
        return faces_models.models_dir()


class TestManifest(InstallerCase):
    def test_real_manifest_is_complete(self):
        """Настоящий манифест (не подмена): URL, размер и 64 hex sha256."""
        faces_models.clear_hash_cache()
        for item in faces_models.MODELS:
            with self.subTest(name=item["name"]):
                self.assertTrue(item["url"].startswith("https://"),
                                "upstream URL не назван")
                self.assertGreater(int(item["size"]), 0)
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(item["license"])
                self.assertTrue(item["component"])

    def test_manifest_names_are_the_faces_module_names(self):
        self.assertEqual(tuple(item["name"] for item in faces_models.MODELS),
                         (faces.DETECTOR_MODEL, faces.EMBEDDER_MODEL),
                         "манифест установки и загрузчик говорят о разных файлах")


class TestInstall(InstallerCase):
    def test_install_writes_both_files_with_progress(self):
        self.serve()
        seen: list[tuple[str, float]] = []
        logs: list[str] = []
        folder = faces_models.install(
            progress=lambda phase, pct: seen.append((phase, pct)),
            log=logs.append)
        self.assertEqual(folder, self.installed_folder())
        for item in self.models:
            path = folder / item["name"]
            self.assertTrue(path.is_file(), item["name"])
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                             item["sha256"])
        self.assertTrue(faces_models.model_present(folder))
        self.assertEqual([phase for phase, _pct in seen][-1], "done")
        self.assertIn("verify", [phase for phase, _pct in seen])
        self.assertTrue(any("MIT" in line for line in logs),
                        "журнал не назвал лицензию источника")

    def test_repeat_is_already_without_network(self):
        self.serve()
        first = faces_models.install()
        calls = len(self.calls)
        again = faces_models.install()
        self.assertEqual(again, first)
        self.assertEqual(len(self.calls), calls,
                         "повторная установка пошла в сеть")

    def test_bad_sha256_is_not_installed(self):
        bad = dict(self.bodies)
        original = bad[f"https://example.invalid/{faces.EMBEDDER_MODEL}"]
        bad[f"https://example.invalid/{faces.EMBEDDER_MODEL}"] = b"y" * len(original)
        self.serve(bad)
        with self.assertRaises(faces_models.FaceModelsError) as caught:
            faces_models.install()
        self.assertIn("sha256", str(caught.exception))
        self.assertFalse(faces_models.model_present(),
                         "битый файл выглядит установленным")
        self.assertEqual(
            [path.name for path in self.dir.iterdir()
             if path.name.startswith("face-models-")], [],
            "staging не убран после отказа")

    def test_wrong_size_is_named(self):
        truncated = dict(self.bodies)
        truncated[f"https://example.invalid/{faces.DETECTOR_MODEL}"] = b"x"
        self.serve(truncated)
        with self.assertRaises(faces_models.FaceModelsError) as caught:
            faces_models.install()
        self.assertIn(faces.DETECTOR_MODEL, str(caught.exception))
        self.assertIn("байт", str(caught.exception))

    def test_lfs_pointer_instead_of_weights_is_named(self):
        pointer = (b"version https://git-lfs.github.com/spec/v1\n"
                   b"oid sha256:" + b"0" * 64 + b"\nsize 7\n")
        fake = dict(self.bodies)
        fake[f"https://example.invalid/{faces.DETECTOR_MODEL}"] = pointer
        self.serve(fake, length=False)
        with self.assertRaises(faces_models.FaceModelsError) as caught:
            faces_models.install()
        self.assertIn("Git LFS", str(caught.exception))

    def test_no_network_is_named_after_retries(self):
        self.serve(fail=urllib.error.URLError("нет соединения"))
        with self.assertRaises(faces_models.FaceModelsError) as caught:
            faces_models.install()
        self.assertIn("сеть", str(caught.exception).lower())
        self.assertIn("https://example.invalid/", str(caught.exception))
        self.assertEqual(len(self.calls), faces_models.ATTEMPTS,
                         "сбой сети не повторялся")

    def test_not_enough_space_is_named(self):
        self.serve()
        usage = type("Usage", (), {"total": 1, "used": 1, "free": 1})()
        with mock.patch("app.faces_models.shutil.disk_usage",
                        return_value=usage):
            with self.assertRaises(faces_models.FaceModelsError) as caught:
                faces_models.install()
        self.assertIn("места", str(caught.exception).lower())
        self.assertEqual(self.calls, [], "при нехватке места сеть всё же тронули")

    def test_cancel_leaves_nothing(self):
        stop = mock.Mock()
        stop.is_set.side_effect = [False, True]  # первый чанк - и отмена
        self.serve()
        with self.assertRaises(faces_models.InstallCancelled):
            faces_models.install(stop=stop)
        self.assertFalse(faces_models.model_present())
        self.assertEqual(
            [path.name for path in self.dir.iterdir()
             if path.name.startswith("face-models-")], [],
            "staging не убран после отмены")

    def test_failed_update_keeps_the_old_folder(self):
        self.serve()
        folder = faces_models.install()
        old = {path.name: path.read_bytes() for path in folder.iterdir()}
        changed = tuple(entry(name, f"новые веса {name}".encode("utf-8"))
                        for name in self.NAMES)
        with mock.patch("app.faces_models.MODELS", changed):
            self.serve({f"https://example.invalid/{name}": "плохие".encode("utf-8")
                        for name in self.NAMES})
            with self.assertRaises(faces_models.FaceModelsError):
                faces_models.install()
        self.assertEqual({path.name: path.read_bytes()
                          for path in folder.iterdir()}, old,
                         "неудачная установка испортила рабочие веса")
        self.assertFalse((folder.parent / (folder.name + ".old")).exists(),
                         "backup остался после установки")


class TestWeightsAreNotLoadedWithoutFiles(unittest.TestCase):
    def test_face_models_load_refuses_an_empty_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(faces, "_import_cv2", return_value=object()):
                with self.assertRaises(faces.FaceModelError) as caught:
                    faces.FaceModels.load(tmp)
        message = str(caught.exception)
        self.assertIn(faces.DETECTOR_MODEL, message)
        self.assertIn(faces.EMBEDDER_MODEL, message)


if __name__ == "__main__":
    unittest.main()
