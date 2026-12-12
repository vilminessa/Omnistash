"""Страж зависимостей окна: пины sha256, отказ без источника, --copy.

Окно собирается только при живых MPV_ROOT и MSYS2_CLANG64_BIN: молчаливое
«собралось без libmpv» недопустимо. Тест проверяет на синтетических файлах:

  * без источника - отказ с именем переменной (MPV_ROOT/MSYS2_CLANG64_BIN),
    а не пустая проверка;
  * каждый файл сверяется с пином sha256: подмена и пропажа называются;
  * --copy раскладывает ровно пиновые DLL, не перетирает чужие и при
    расхождении источника не копирует ничего;
  * --pin записывает имя/источник/sha256 для libmpv и замыкания.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "provision_window_deps", ROOT / "tools" / "provision_window_deps.py")
    assert spec and spec.loader, "tools/provision_window_deps.py не загружается"
    module = importlib.util.module_from_spec(spec)
    # dataclass ищет модуль по имени в sys.modules: без регистрации загрузка
    # через importlib падает на AttributeError, а не на коде инструмента.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


PROVISION = _load_tool()


class ProvisionCase(unittest.TestCase):
    """Временные источники: MPV_ROOT, MSYS2 и файл пина."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="omnistash-window-deps-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.mpv = self.tmp / "mpv"
        self.msys = self.tmp / "msys"
        self.target = self.tmp / "target"
        for directory in (self.mpv, self.msys):
            directory.mkdir()
        self.files = {
            "libmpv-2.dll": ("mpv", self.mpv / "libmpv-2.dll", b"MZ mpv"),
            "libass-9.dll": ("msys2", self.msys / "libass-9.dll", b"ass"),
            "libz-1.dll": ("msys2", self.msys / "libz-1.dll", b"zlib"),
        }
        for _name, (_source, path, body) in self.files.items():
            path.write_bytes(body)
        self.pin_path = self.tmp / "window_deps.json"
        self.write_pin()

    def write_pin(self) -> None:
        data = {
            "schema": PROVISION.SCHEMA,
            "files": [
                {"name": name, "source": source,
                 "sha256": PROVISION.sha256_file(path)}
                for name, (source, path, _body) in self.files.items()
            ],
        }
        self.pin_path.write_text(json.dumps(data), encoding="utf-8")

    def pins(self):
        return PROVISION.load_pins(self.pin_path)

    def check(self):
        return PROVISION.check(self.mpv, self.msys, self.pins())

    def copy(self):
        return PROVISION.copy(self.mpv, self.msys, self.target, self.pins())


class TestSources(ProvisionCase):
    """Источник не задан - отказ с именем переменной, а не тишина."""

    def test_missing_mpv_source_is_named(self):
        with mock.patch.dict(os.environ, {PROVISION.MPV_ENV: ""}), \
                mock.patch.object(PROVISION, "MPV_DEFAULT", self.tmp / "нет"):
            with self.assertRaises(PROVISION.ProvisionError) as caught:
                PROVISION.resolve_mpv_root()
        message = str(caught.exception)
        self.assertIn("нет источника libmpv", message)
        self.assertIn("MPV_ROOT", message)
        self.assertIn("--mpv-root", message)

    def test_missing_msys2_source_is_named(self):
        with mock.patch.dict(os.environ, {PROVISION.MSYS2_ENV: ""}), \
                mock.patch.object(PROVISION, "MSYS2_DEFAULT",
                                  self.tmp / "нет"):
            with self.assertRaises(PROVISION.ProvisionError) as caught:
                PROVISION.resolve_msys2_bin()
        message = str(caught.exception)
        self.assertIn("нет источника MSYS2", message)
        self.assertIn("MSYS2_CLANG64_BIN", message)
        self.assertIn("--msys2-bin", message)

    def test_named_but_missing_directory_is_refused(self):
        with self.assertRaises(PROVISION.ProvisionError) as caught:
            PROVISION.resolve_mpv_root(self.tmp / "нет")
        self.assertIn("--mpv-root=", str(caught.exception))
        self.assertIn("каталога нет", str(caught.exception))

    def test_environment_source_is_used(self):
        with mock.patch.dict(os.environ, {PROVISION.MPV_ENV: str(self.mpv),
                                         PROVISION.MSYS2_ENV: str(self.msys)}):
            self.assertEqual(PROVISION.resolve_mpv_root(), self.mpv)
            self.assertEqual(PROVISION.resolve_msys2_bin(), self.msys)


class TestCheck(ProvisionCase):
    """--check: каждый файл против пина, расхождение названо."""

    def test_matching_sources_pass(self):
        report = self.check()
        self.assertEqual(report.code, 0, report.errors)
        self.assertIn("совпало 3", "\n".join(report.lines))

    def test_tampered_file_is_named(self):
        (self.msys / "libass-9.dll").write_bytes(b"other build")
        report = self.check()
        self.assertEqual(report.code, 1)
        joined = "\n".join(report.errors)
        self.assertIn("libass-9.dll", joined)
        self.assertIn("sha256 не совпал", joined)
        self.assertIn(PROVISION.sha256_file(self.msys / "libass-9.dll"), joined)

    def test_missing_file_is_named(self):
        (self.mpv / "libmpv-2.dll").unlink()
        report = self.check()
        self.assertEqual(report.code, 1)
        joined = "\n".join(report.errors)
        self.assertIn("libmpv-2.dll", joined)
        self.assertIn("нет в", joined)

    def test_missing_pin_is_named_with_the_way_to_make_it(self):
        with self.assertRaises(PROVISION.ProvisionError) as caught:
            PROVISION.load_pins(self.tmp / "нет.json")
        self.assertIn("нет пина", str(caught.exception))
        self.assertIn("--pin", str(caught.exception))

    def test_duplicate_pin_entry_is_named(self):
        data = json.loads(self.pin_path.read_text(encoding="utf-8"))
        data["files"].append(dict(data["files"][1]))
        self.pin_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(PROVISION.ProvisionError) as caught:
            self.pins()
        self.assertIn("записан дважды", str(caught.exception))


class TestCopy(ProvisionCase):
    """--copy: ровно пиновые DLL, без перетирания и без половины замыкания."""

    def test_copies_pinned_files(self):
        report = self.copy()
        self.assertEqual(report.code, 0, report.errors)
        self.assertEqual({path.name for path in self.target.iterdir()},
                         set(self.files), "скопировано не ровно замыкание")
        for name, (_source, path, _body) in self.files.items():
            self.assertEqual((self.target / name).read_bytes(), path.read_bytes())

    def test_identical_file_is_kept(self):
        self.target.mkdir()
        (self.target / "libz-1.dll").write_bytes(b"zlib")
        report = self.copy()
        self.assertEqual(report.code, 0, report.errors)
        self.assertTrue(any("уже на месте: libz-1.dll" in line
                            for line in report.lines), report.lines)

    def test_source_mismatch_copies_nothing(self):
        (self.msys / "libass-9.dll").write_bytes(b"other build")
        report = self.copy()
        self.assertEqual(report.code, 1)
        self.assertFalse(self.target.exists(),
                         "при расхождении источника каталог всё равно создан")

    def test_foreign_file_is_not_overwritten(self):
        self.target.mkdir()
        (self.target / "libz-1.dll").write_bytes("чужая сборка".encode("utf-8"))
        report = self.copy()
        self.assertEqual(report.code, 1)
        self.assertIn("не перетираю", "\n".join(report.errors))
        self.assertEqual((self.target / "libz-1.dll").read_bytes(),
                         "чужая сборка".encode("utf-8"))
        self.assertTrue((self.target / "libass-9.dll").is_file(),
                        "отказ на одном файле остановил остальные")


class TestPin(ProvisionCase):
    """--pin: libmpv и несистемное замыкание записываются с sha256."""

    def fake_bundle(self, closure):
        return SimpleNamespace(
            MPV_DLL_NAME="libmpv-2.dll",
            resolve_closure=lambda root, directories, system32: closure,
            default_system32=lambda: Path("C:/Windows/System32"),
            missing_lines=lambda found: [f"{item.name}: не найдена"
                                         for item in found.missing],
        )

    def test_pin_writes_libmpv_and_the_closure(self):
        closure = SimpleNamespace(
            entries=[SimpleNamespace(name="libass-9.dll",
                                     source=self.msys / "libass-9.dll")],
            missing=[])
        with mock.patch.object(PROVISION, "_load_bundle",
                               return_value=self.fake_bundle(closure)):
            report = PROVISION.pin(self.mpv, self.msys, pin_path=self.pin_path)
        self.assertEqual(report.code, 0, report.errors)
        data = json.loads(self.pin_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], PROVISION.SCHEMA)
        names = [item["name"] for item in data["files"]]
        self.assertEqual(names, ["libmpv-2.dll", "libass-9.dll"])
        self.assertEqual(data["files"][0]["source"], "mpv")
        self.assertEqual(data["files"][1]["source"], "msys2")
        self.assertEqual(data["files"][1]["sha256"],
                         PROVISION.sha256_file(self.msys / "libass-9.dll"))

    def test_pin_without_libmpv_is_refused(self):
        (self.mpv / "libmpv-2.dll").unlink()
        with self.assertRaises(PROVISION.ProvisionError) as caught:
            PROVISION.pin(self.mpv, self.msys, pin_path=self.pin_path)
        self.assertIn("нечего считать", str(caught.exception))

    def test_pin_with_unresolved_import_is_refused(self):
        closure = SimpleNamespace(
            entries=[], missing=[SimpleNamespace(name="libmissing-1.dll")])
        with mock.patch.object(PROVISION, "_load_bundle",
                               return_value=self.fake_bundle(closure)):
            with self.assertRaises(PROVISION.ProvisionError) as caught:
                PROVISION.pin(self.mpv, self.msys, pin_path=self.pin_path)
        self.assertIn("пин был бы неполным", str(caught.exception))
        self.assertIn("libmissing-1.dll", str(caught.exception))


class TestMain(unittest.TestCase):
    def test_two_modes_are_refused(self):
        self.assertEqual(PROVISION.main(["--check", "--pin"]), 1)


if __name__ == "__main__":
    unittest.main()
