"""Страж runtime окна: DLL-замыкание libmpv-2.dll рядом с omnistash_ui.exe.

Окно падало с 0xC0000135 (STATUS_DLL_NOT_FOUND), потому что CMake кладёт
только libmpv-2.dll, а его MinGW-зависимости (libass, libplacebo, zlib и их
транзитивы) оставались в MSYS2. Тест проверяет сам обход на синтетических
PE-файлах с моком pefile:

  * замыкание рекурсивное, повтор одного имени не размножается;
  * системная DLL (есть в System32 или API set) не копируется;
  * копируется ровно замыкание, совпадающий файл не перетирается, а
    отличающийся называется отказом;
  * ненайденная DLL называется именем и импортёром, а не пропадает молча;
  * --check только называет, что положить, и ничего не пишет;
  * поиск в Release не зависит от регистра имени (Windows).
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "bundle_window_runtime", ROOT / "tools" / "bundle_window_runtime.py")
    assert spec and spec.loader, "tools/bundle_window_runtime.py не загружается"
    module = importlib.util.module_from_spec(spec)
    # dataclass ищет модуль по имени в sys.modules: без регистрации загрузка
    # через importlib падает на AttributeError, а не на коде инструмента.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BUNDLE = _load_tool()


class RuntimeCase(unittest.TestCase):
    """Временное окружение: Release, MSYS2-каталог и System32."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="omnistash-runtime-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.release = self.tmp / "Release"
        self.msys = self.tmp / "msys"
        self.system32 = self.tmp / "System32"
        for directory in (self.release, self.msys, self.system32):
            directory.mkdir()
        # Имя DLL -> список её импортов; содержимое файлов не читается, потому
        # что pefile замокан, но sha256 сравнивает именно байты.
        self.imports: dict[str, list[str]] = {}

    def dll(self, directory: Path, name: str, body: bytes = b"MZ fake") -> Path:
        path = directory / name
        path.write_bytes(body)
        return path

    def importer(self, name: str, *imports: str) -> None:
        self.imports[name.lower()] = list(imports)

    def fake_pe_imports(self, path: Path) -> list[str]:
        return self.imports.get(Path(path).name.lower(), [])

    def resolve(self, root: Path) -> "BUNDLE.Closure":
        with mock.patch.object(BUNDLE, "pe_imports", self.fake_pe_imports):
            return BUNDLE.resolve_closure(
                root, [self.msys, self.release], self.system32)

    def run_bundle(self) -> "BUNDLE.Report":
        with mock.patch.object(BUNDLE, "pe_imports", self.fake_pe_imports):
            return BUNDLE.bundle(self.release, [self.msys], self.system32)

    def run_check(self) -> "BUNDLE.Report":
        with mock.patch.object(BUNDLE, "pe_imports", self.fake_pe_imports):
            return BUNDLE.check(self.release, [self.msys], self.system32)

    def run_list(self) -> "BUNDLE.Report":
        with mock.patch.object(BUNDLE, "pe_imports", self.fake_pe_imports):
            return BUNDLE.list_closure(self.release, [self.msys], self.system32)

    def release_names(self) -> set[str]:
        return {path.name for path in self.release.iterdir() if path.is_file()}


class TestClosure(RuntimeCase):
    """Обход импортов: рекурсия, система, отсутствующие DLL."""

    def test_closure_is_recursive_and_skips_system(self):
        self.dll(self.system32, "KERNEL32.dll")
        self.dll(self.msys, "libass-9.dll")
        self.dll(self.msys, "libz-1.dll")
        self.dll(self.msys, "libfreetype-6.dll")
        root = self.dll(self.release, "libmpv-2.dll")
        self.importer("libmpv-2.dll", "KERNEL32.dll", "libass-9.dll", "libz-1.dll")
        self.importer("libass-9.dll", "libfreetype-6.dll", "KERNEL32.dll")

        closure = self.resolve(root)

        self.assertEqual([item.name for item in closure.entries],
                         ["libass-9.dll", "libz-1.dll", "libfreetype-6.dll"],
                         "замыкание не рекурсивное или потеряло DLL")
        self.assertEqual(closure.system, ["KERNEL32.dll"],
                         "системная DLL попала в поставку или названа дважды")
        self.assertEqual(closure.missing, [])

    def test_api_set_is_system_even_without_a_file(self):
        root = self.dll(self.release, "libmpv-2.dll")
        self.importer("libmpv-2.dll", "api-ms-win-crt-runtime-l1-1-0.dll")

        closure = self.resolve(root)

        self.assertEqual(closure.entries, [])
        self.assertEqual(closure.system, ["api-ms-win-crt-runtime-l1-1-0.dll"])

    def test_missing_dll_names_the_importer(self):
        root = self.dll(self.release, "libmpv-2.dll")
        self.dll(self.msys, "libass-9.dll")
        self.importer("libmpv-2.dll", "libass-9.dll")
        self.importer("libass-9.dll", "libmissing-1.dll")

        closure = self.resolve(root)

        self.assertEqual([item.name for item in closure.missing], ["libmissing-1.dll"])
        self.assertEqual(closure.missing[0].imported_by, "libass-9.dll",
                         "отказ не называет, кто импортирует потерянную DLL")

    def test_same_dll_imported_twice_is_named_once(self):
        root = self.dll(self.release, "libmpv-2.dll")
        self.dll(self.msys, "libz-1.dll")
        self.dll(self.msys, "libass-9.dll")
        self.importer("libmpv-2.dll", "libz-1.dll", "libass-9.dll")
        self.importer("libass-9.dll", "libz-1.dll")

        closure = self.resolve(root)

        self.assertEqual([item.name for item in closure.entries],
                         ["libz-1.dll", "libass-9.dll"])


class TestBundle(RuntimeCase):
    """Копирование: ровно замыкание, без перетирания, с отказом на потере."""

    def setUp(self):
        super().setUp()
        self.dll(self.release, "libmpv-2.dll")
        self.dll(self.system32, "KERNEL32.dll")
        self.dll(self.msys, "libass-9.dll", b"ass")
        self.dll(self.msys, "libz-1.dll", b"zlib")
        self.importer("libmpv-2.dll", "KERNEL32.dll", "libass-9.dll", "libz-1.dll")

    def test_copies_exactly_the_closure(self):
        report = self.run_bundle()

        self.assertEqual(report.code, 0, report.errors)
        self.assertEqual(self.release_names(),
                         {"libmpv-2.dll", "libass-9.dll", "libz-1.dll"},
                         "в Release уехало не ровно замыкание")
        self.assertNotIn("KERNEL32.dll", self.release_names(),
                         "системная DLL скопирована в поставку")
        self.assertTrue(any("скопировано: libass-9.dll" in line
                            for line in report.lines), report.lines)

    def test_identical_existing_file_is_kept(self):
        self.dll(self.release, "libz-1.dll", b"zlib")

        report = self.run_bundle()

        self.assertEqual(report.code, 0, report.errors)
        self.assertTrue(any("уже на месте: libz-1.dll" in line
                            for line in report.lines), report.lines)
        self.assertEqual((self.release / "libz-1.dll").read_bytes(), b"zlib",
                         "совпадающий файл перезаписан без причины")

    def test_different_existing_file_is_not_overwritten(self):
        foreign = "чужая сборка".encode("utf-8")
        self.dll(self.release, "libz-1.dll", foreign)

        report = self.run_bundle()

        self.assertEqual(report.code, 1)
        joined = "\n".join(report.errors)
        self.assertIn("libz-1.dll", joined)
        self.assertIn("не перетираю", joined)
        self.assertEqual((self.release / "libz-1.dll").read_bytes(), foreign,
                         "чужой файл перетёрт")

    def test_missing_dependency_copies_nothing(self):
        self.importer("libass-9.dll", "libmissing-1.dll")

        report = self.run_bundle()

        self.assertEqual(report.code, 1)
        self.assertIn("libmissing-1.dll", "\n".join(report.errors))
        self.assertEqual(self.release_names(), {"libmpv-2.dll"},
                         "при отказе часть замыкания всё равно скопирована")

    def test_missing_release_dir_is_named(self):
        shutil.rmtree(self.release)

        report = self.run_bundle()

        self.assertEqual(report.code, 1)
        self.assertIn("нет папки окна", report.errors[0])

    def test_missing_libmpv_in_release_is_named(self):
        (self.release / "libmpv-2.dll").unlink()

        report = self.run_bundle()

        self.assertEqual(report.code, 1)
        self.assertIn("libmpv-2.dll", report.errors[0])


class TestCheck(RuntimeCase):
    """--check: назвать недостающее, ничего не копируя."""

    def setUp(self):
        super().setUp()
        self.dll(self.release, "libmpv-2.dll")
        self.dll(self.system32, "KERNEL32.dll")
        self.dll(self.msys, "libass-9.dll")
        self.dll(self.msys, "libz-1.dll")
        self.importer("libmpv-2.dll", "KERNEL32.dll", "libass-9.dll", "libz-1.dll")

    def test_names_what_to_put_and_writes_nothing(self):
        before = self.release_names()

        report = self.run_check()

        self.assertEqual(report.code, 1)
        joined = "\n".join(report.errors)
        self.assertIn("положить: libass-9.dll", joined)
        self.assertIn("положить: libz-1.dll", joined)
        self.assertNotIn("KERNEL32.dll", joined,
                         "системная DLL названа тем, что надо положить")
        self.assertEqual(self.release_names(), before, "--check что-то записал")

    def test_passes_when_release_has_the_closure(self):
        for name in ("libass-9.dll", "libz-1.dll"):
            self.dll(self.release, name)

        report = self.run_check()

        self.assertEqual(report.code, 0, report.errors)
        self.assertTrue(any("разрешаются" in line for line in report.lines))

    def test_system_dll_is_not_required_in_release(self):
        for name in ("libass-9.dll", "libz-1.dll"):
            self.dll(self.release, name)

        report = self.run_check()

        self.assertEqual(report.code, 0, report.errors)
        self.assertNotIn("KERNEL32.dll", self.release_names())
        self.assertNotIn("KERNEL32.dll", "\n".join(report.errors))

    def test_release_lookup_is_case_insensitive(self):
        for name in ("LIBASS-9.DLL", "LIBZ-1.DLL"):
            self.dll(self.release, name)

        report = self.run_check()

        self.assertEqual(report.code, 0, report.errors)
        self.assertIn("разобрано: 2 несистемных", "\n".join(report.lines))

    def test_without_libmpv_names_the_searched_paths(self):
        (self.release / "libmpv-2.dll").unlink()

        with mock.patch.object(BUNDLE, "ROOT", self.tmp), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MPV_ROOT", None)
            report = self.run_check()

        self.assertEqual(report.code, 1)
        self.assertIn("libmpv-2.dll", report.errors[0])
        self.assertIn(str(self.release), report.errors[0],
                      "поиск не называет, где искал")

    def test_explicit_mpv_dll_is_used_when_release_is_empty(self):
        (self.release / "libmpv-2.dll").unlink()
        source = self.dll(self.msys, "libmpv-2.dll")

        with mock.patch.object(BUNDLE, "pe_imports", self.fake_pe_imports):
            report = BUNDLE.check(self.release, [self.msys], self.system32,
                                  mpv_dll=source)

        self.assertEqual(report.code, 1)
        self.assertIn("положить: libmpv-2.dll", "\n".join(report.errors))
        self.assertIn("положить: libass-9.dll", "\n".join(report.errors))


class TestList(RuntimeCase):
    """--list: печать замыкания с импортёрами, без записи."""

    def test_prints_closure_and_system_dlls(self):
        self.dll(self.release, "libmpv-2.dll")
        self.dll(self.system32, "KERNEL32.dll")
        self.dll(self.msys, "libass-9.dll")
        self.importer("libmpv-2.dll", "KERNEL32.dll", "libass-9.dll")

        report = self.run_list()

        self.assertEqual(report.code, 0, report.errors)
        joined = "\n".join(report.lines)
        self.assertIn("libass-9.dll <- libmpv-2.dll", joined)
        self.assertIn("KERNEL32.dll - системная", joined)


class TestSearchDirs(unittest.TestCase):
    """Каталог MSYS2: по умолчанию clang64, переопределяется окружением."""

    def test_default_is_clang64(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(BUNDLE.MSYS2_ENV, None)
            self.assertEqual(BUNDLE.default_search_dirs(), [BUNDLE.MSYS2_DEFAULT])

    def test_environment_override(self):
        with mock.patch.dict(os.environ, {BUNDLE.MSYS2_ENV: r"D:\msys64\clang64\bin"}):
            self.assertEqual(BUNDLE.default_search_dirs(),
                             [Path(r"D:\msys64\clang64\bin")])


if __name__ == "__main__":
    unittest.main()
