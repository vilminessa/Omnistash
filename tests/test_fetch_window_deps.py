"""Бандл зависимостей окна: пин, сверка архива и безопасная распаковка.

Бандл libmpv публикуется отдельным артефактом: без сверки его с пином в
поставку уехал бы «какой-то» libmpv. Тест на синтетическом zip проверяет:

  * успешная распаковка: файлы бандла на месте, env-файл называет MPV_ROOT и
    MSYS2_CLANG64_BIN, уже сверенный архив не скачивается второй раз;
  * подмена байта и обрезанный архив называются (sha256 и размер);
  * zip-slip (.. и абсолютный путь) отказывает, не записав ни одного файла;
  * отсутствие пина и заглушка url - названный отказ, а не пустая попытка;
  * состав архива сверяется с пином: число runtime DLL и sha256 libmpv.
"""

import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "fetch_window_deps", ROOT / "tools" / "fetch_window_deps.py")
    assert spec and spec.loader, "tools/fetch_window_deps.py не загружается"
    module = importlib.util.module_from_spec(spec)
    # dataclass ищет модуль по имени в sys.modules: без регистрации загрузка
    # через importlib падает на AttributeError, а не на коде инструмента.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


FETCH = _load_tool()

BUNDLE = {
    "libmpv-2.dll": b"stripped mpv dll",
    "mpv.lib": b"import library",
    "include/mpv/client.h": b"#pragma once",
    "runtime/libass-9.dll": b"ass",
    "runtime/libz-1.dll": b"zlib",
    "LICENSES/mpv-LGPL-2.1-or-later.txt": b"LGPL text",
    "MANIFEST.sha256": b"manifest",
}
RUNTIME_DLLS = 2


class FetchCase(unittest.TestCase):
    """Временный бандл: синтетический zip и файл пина."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="omnistash-mpv-bundle-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.target = self.tmp / "unpacked"
        self.pin_path = self.tmp / "mpv_bundle_pin.json"
        self.zip = self.make_zip()
        self.write_pin()

    def make_zip(self, entries: dict[str, bytes] | None = None) -> Path:
        path = self.tmp / "omnistash-mpv-bundle.zip"
        with zipfile.ZipFile(path, "w") as pack:
            for name, body in (entries or BUNDLE).items():
                pack.writestr(name, body)
        return path

    def write_pin(self, url: str = "https://example.invalid/omnistash-mpv-bundle.zip",
                  sha256: str | None = None, size: int | None = None,
                  runtime: int = RUNTIME_DLLS,
                  libmpv_sha256: str | None = None) -> None:
        data = {
            "schema": FETCH.SCHEMA,
            "url": url,
            "sha256": sha256 or FETCH.sha256_file(self.zip),
            "bytes": size if size is not None else self.zip.stat().st_size,
            "libmpv_sha256": libmpv_sha256 or hashlib.sha256(
                BUNDLE["libmpv-2.dll"]).hexdigest(),
            "runtime_dlls": runtime,
        }
        self.pin_path.write_text(json.dumps(data), encoding="utf-8")

    def fake_urlopen(self, _url):
        return open(self.zip, "rb")

    def fetch(self, env_file: Path | None = None):
        with mock.patch.object(FETCH, "urlopen", self.fake_urlopen):
            return FETCH.fetch(self.pin_path, self.target, env_file)

    def extracted(self) -> list[Path]:
        if not self.target.exists():
            return []
        return [path for path in self.target.rglob("*") if path.is_file()]


class TestFetch(FetchCase):
    """Скачивание по пину: сверка, распаковка, env-файл."""

    def test_pinned_bundle_is_unpacked(self):
        env = self.tmp / "env.txt"
        report = self.fetch(env)
        self.assertEqual(report.code, 0, report.errors)
        self.assertEqual(sorted(path.relative_to(self.target).as_posix()
                                for path in self.extracted()),
                         sorted(BUNDLE))
        self.assertEqual((self.target / "libmpv-2.dll").read_bytes(),
                         BUNDLE["libmpv-2.dll"])
        text = env.read_text(encoding="utf-8")
        self.assertIn(f"{FETCH.MPV_ENV}={self.target}", text)
        self.assertIn(f"{FETCH.MSYS2_ENV}={self.target / FETCH.RUNTIME_DIR}",
                      text)

    def test_verified_archive_is_not_downloaded_twice(self):
        calls: list[str] = []

        def opener(url):
            calls.append(url)
            return open(self.zip, "rb")

        with mock.patch.object(FETCH, "urlopen", opener):
            FETCH.fetch(self.pin_path, self.target)
            FETCH.fetch(self.pin_path, self.target)
        self.assertEqual(calls, ["https://example.invalid/omnistash-mpv-bundle.zip"])

    def test_swapped_byte_is_named(self):
        data = bytearray(self.zip.read_bytes())
        data[-1] ^= 0xFF
        self.zip.write_bytes(bytes(data))
        with self.assertRaises(FETCH.FetchError) as caught:
            self.fetch()
        self.assertIn("sha256", str(caught.exception))
        self.assertEqual(self.extracted(), [], "при подмене что-то распаковалось")

    def test_truncated_archive_is_named(self):
        self.zip.write_bytes(self.zip.read_bytes()[:-10])
        with self.assertRaises(FETCH.FetchError) as caught:
            self.fetch()
        self.assertIn("размер", str(caught.exception))
        self.assertEqual(self.extracted(), [], "обрезанный архив распакован")

    def test_zip_slip_is_refused(self):
        for hostile in ("../evil.txt", "runtime/../../evil.txt", "C:/evil.txt"):
            with self.subTest(name=hostile):
                entries = dict(BUNDLE)
                entries[hostile] = b"evil"
                self.zip = self.make_zip(entries)
                self.write_pin()
                with self.assertRaises(FETCH.FetchError) as caught:
                    self.fetch()
                self.assertIn("zip-slip", str(caught.exception))
                self.assertFalse((self.tmp / "evil.txt").exists())
                self.assertFalse((self.target.parent / "evil.txt").exists())
                self.assertEqual(self.extracted(), [],
                                 "zip-slip отказал, но что-то распаковал")

    def test_missing_pin_is_named(self):
        with self.assertRaises(FETCH.FetchError) as caught:
            FETCH.load_pin(self.tmp / "нет.json")
        self.assertIn("нет пина", str(caught.exception))

    def test_placeholder_url_is_a_named_refusal(self):
        self.write_pin(url=FETCH.PLACEHOLDER_URL)
        with self.assertRaises(FETCH.FetchError) as caught:
            self.fetch()
        self.assertIn("не опубликован", str(caught.exception))
        self.assertIn(FETCH.PLACEHOLDER_URL, str(caught.exception))

    def test_runtime_count_mismatch_is_named(self):
        self.write_pin(runtime=RUNTIME_DLLS + 1)
        with self.assertRaises(FETCH.FetchError) as caught:
            self.fetch()
        self.assertIn("runtime DLL", str(caught.exception))

    def test_libmpv_pin_mismatch_is_named(self):
        self.write_pin(libmpv_sha256="0" * 64)
        with self.assertRaises(FETCH.FetchError) as caught:
            self.fetch()
        self.assertIn("libmpv-2.dll", str(caught.exception))


class TestCheck(FetchCase):
    """--check: офлайн, только пин."""

    def test_check_reads_the_pin(self):
        report = FETCH.check(self.pin_path)
        self.assertEqual(report.code, 0)
        joined = "\n".join(report.lines)
        self.assertIn("https://example.invalid/omnistash-mpv-bundle.zip", joined)
        self.assertIn(f"runtime DLL: {RUNTIME_DLLS}", joined)

    def test_check_with_placeholder_url_is_refused(self):
        self.write_pin(url=FETCH.PLACEHOLDER_URL)
        with self.assertRaises(FETCH.FetchError) as caught:
            FETCH.check(self.pin_path)
        self.assertIn("не опубликован", str(caught.exception))

    def test_check_with_dir_is_refused(self):
        self.assertEqual(FETCH.main(["--check", "--dir", str(self.tmp)]), 1)


if __name__ == "__main__":
    unittest.main()
