"""tools/stamp_version: формат тега и байтовая замена версии.

Стампер вшивает версию из тега в рабочее дерево CI (коммиты с бампом
не нужны - как в Synfronia); здесь проверяем парсер и саму замену на
временных файлах (рабочий файл не трогаем).
"""

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import stamp_version  # noqa: E402 - путь добавлен выше
from app import __version__  # noqa: E402 - версия программы


class TestStamp(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(stamp_version.stamp("b0.1.4"), "0.1.4")
        self.assertEqual(stamp_version.stamp("v0.1.5"), "0.1.5")
        self.assertEqual(stamp_version.stamp("v1.2.3.4"), "1.2.3.4")
        for bad in ("0.1.4", "b1.2", "x0.1.1", "b0.1.4-beta", "", None):
            with self.assertRaises(ValueError):
                stamp_version.stamp(bad)

    def test_replace_keeps_file_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app_init.py"
            original = ('__version__ = "0.1.3"\n'
                        '# русский комментарий и перевод строк\n'
                        'OTHER = "не трогается"\r\n')   # CRLF тоже цел
            path.write_bytes(original.encode("utf-8"))
            ok = stamp_version._replace(
                path, rb'__version__\s*=\s*"[^"]*"',
                b'__version__ = "9.9.9"')
            self.assertTrue(ok)
            data = path.read_bytes()
            self.assertIn(b'__version__ = "9.9.9"', data)
            self.assertIn("не трогается".encode("utf-8"), data)
            self.assertIn(b"\r\n", data, "переводы строк не должны пострадать")

    def test_replace_missing_field_is_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.py"
            path.write_text("нет такого поля\n", encoding="utf-8")
            self.assertFalse(stamp_version._replace(
                path, rb'__version__\s*=\s*"[^"]*"', b'__version__ = "1.0.0"'))

    def test_pubspec_version_mapping(self):
        """pub принимает три числа: четвёртый компонент тега - build окна."""
        self.assertEqual(
            stamp_version.pubspec_version("0.1.13", "1.0.0+1"), "0.1.13+1")
        self.assertEqual(
            stamp_version.pubspec_version("0.1.13", "1.0.0"), "0.1.13")
        self.assertEqual(
            stamp_version.pubspec_version("1.2.3.4", "1.0.0+1"), "1.2.3+4")

    def test_apply_stamps_both_versions_and_nothing_else(self):
        """После стампа версии сервера и окна совпадают, изменены два файла.

        Копия дерева во временной папке: откат через git checkout не нужен,
        рабочие файлы не трогаются.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app").mkdir()
            (root / "ui_flutter").mkdir()
            shutil.copyfile(stamp_version.ROOT / "app" / "__init__.py",
                            root / "app" / "__init__.py")
            shutil.copyfile(stamp_version.ROOT / "ui_flutter" / "pubspec.yaml",
                            root / "ui_flutter" / "pubspec.yaml")
            (root / "ui_flutter" / "notes.txt").write_text(
                "не трогается\n", encoding="utf-8")
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

            lines = stamp_version.apply(root, "0.1.13")

            after = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            changed = sorted(p.relative_to(root).as_posix()
                             for p in before if before[p] != after[p])
            self.assertEqual(changed,
                             ["app/__init__.py", "ui_flutter/pubspec.yaml"])
            self.assertEqual(len(lines), 2)
            namespace: dict = {}
            exec((root / "app" / "__init__.py")
                 .read_text(encoding="utf-8"), namespace)
            self.assertEqual(namespace["__version__"], "0.1.13")
            pubspec = (root / "ui_flutter" / "pubspec.yaml").read_text(
                encoding="utf-8")
            match = re.search(r"(?m)^version:\s*(\d+\.\d+\.\d+)", pubspec)
            self.assertIsNotNone(match, "version: не найден в pubspec")
            self.assertEqual(match.group(1), namespace["__version__"],
                             "версия окна и сервера разошлись")

    def test_pubspec_keeps_build_and_line_endings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app").mkdir()
            (root / "ui_flutter").mkdir()
            (root / "app" / "__init__.py").write_bytes(
                b'__version__ = "0.1.11"\r\n')
            pubspec = root / "ui_flutter" / "pubspec.yaml"
            pubspec.write_bytes(
                'name: x\r\nversion: "1.0.0+7" # сборка\r\n'.encode("utf-8"))

            stamp_version.apply(root, "0.1.13")

            data = pubspec.read_bytes()
            self.assertIn(b"version: 0.1.13+7", data)
            self.assertIn("# сборка".encode("utf-8"), data)
            self.assertEqual(data.count(b"\r\n"), 2,
                             "переводы строк не должны пострадать")

    def test_apply_missing_pubspec_writes_nothing(self):
        """Одного поля нет - ни один файл не переписан (нет половины стампа)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app").mkdir()
            (root / "ui_flutter").mkdir()
            app_init = root / "app" / "__init__.py"
            app_init.write_bytes(b'__version__ = "0.1.11"\n')
            (root / "ui_flutter" / "pubspec.yaml").write_bytes(b"name: x\n")

            with self.assertRaises(ValueError):
                stamp_version.apply(root, "0.1.13")

            self.assertIn(b"0.1.11", app_init.read_bytes())

    def test_current_version_is_stampable(self):
        """Значение в исходнике - той же формы, что даёт стампер.

        Стампер меняет только строку __version__ и берёт версию из тега;
        значение в git - линия бета-сборок, оно должно парситься тем же
        регулярным выражением, иначе spec и CI получают нечитаемую версию.
        """
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(stamp_version.stamp(f"b{__version__}"), __version__)
        self.assertEqual(stamp_version.stamp(f"v{__version__}"), __version__)

    def test_version_has_one_source(self):
        """version.py переэкспортирует app.__version__ - второго числа нет."""
        sys.path.insert(0, str(stamp_version.ROOT))
        import version
        self.assertEqual(version.__version__, __version__)

    def test_spec_reads_version_from_version_py(self):
        spec = (stamp_version.ROOT / "Omnistash.spec").read_text(encoding="utf-8")
        self.assertIn("from version import __version__", spec,
                      "специка не читает версию из version.py")


if __name__ == "__main__":
    unittest.main()
