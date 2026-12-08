"""Общие помощники util: JSON-файлы, атомарная запись и чанки."""

import json
import tempfile
import unittest
from pathlib import Path

from app.util import atomic_write, chunked, read_json, rotate_tail, write_json


class TestJsonFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_roundtrip(self):
        path = self.folder / "data.json"
        data = {"ключ": "значение", "список": [1, 2, 3]}
        write_json(path, data, indent=1)
        self.assertEqual(read_json(path), data)

    def test_roundtrip_keeps_default_indent(self):
        # Без indent - компактная запись, как у кэшей (dht_peers.json).
        path = self.folder / "compact.json"
        write_json(path, {"a": 1, "b": "текст"})
        self.assertEqual(path.read_text(encoding="utf-8"),
                         '{"a": 1, "b": "текст"}')

    def test_missing_file_gives_default(self):
        path = self.folder / "нет.json"
        self.assertIsNone(read_json(path))
        self.assertEqual(read_json(path, {}), {})

    def test_broken_json_gives_default(self):
        path = self.folder / "битый.json"
        path.write_text("{не json", encoding="utf-8")
        self.assertIsNone(read_json(path))
        self.assertEqual(read_json(path, []), [])

    def test_atomic_write_leaves_no_tmp(self):
        path = self.folder / "data.json"
        write_json(path, {"a": 1})
        # Временный файл не остаётся: в папке ровно один файл.
        self.assertEqual([p.name for p in self.folder.iterdir()],
                         ["data.json"])
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {"a": 1})

    def test_atomic_write_bytes(self):
        path = self.folder / "blob.bin"
        atomic_write(path, b"\x00\x01\x02")
        self.assertEqual(path.read_bytes(), b"\x00\x01\x02")
        self.assertEqual([p.name for p in self.folder.iterdir()],
                         ["blob.bin"])

    def test_atomic_write_cleans_tmp_on_any_failure(self):
        # Суррогат в строке: UnicodeEncodeError - не OSError, но tmp тоже
        # не должен остаться (обещание помощника, ревью 72f5683).
        path = self.folder / "data.json"
        with self.assertRaises(UnicodeEncodeError):
            atomic_write(path, "\ud800")
        self.assertEqual(list(self.folder.iterdir()), [],
                         "неудачная запись оставила tmp-файл")

    def test_atomic_write_names_a_busy_destination(self):
        """S-A14: файл занят другим процессом/потоком - отказ назван, не молчит.

        На Windows os.replace не проходит, пока у файла есть открытый дескриптор
        без FILE_SHARE_DELETE (второй экземпляр, антивирус): помощник обязан
        бросить OSError и не оставить tmp, а старое содержимое - целым.
        """
        path = self.folder / "data.json"
        path.write_text("старое", encoding="utf-8")
        holder = open(path, encoding="utf-8")
        try:
            with self.assertRaises(OSError):
                atomic_write(path, "новое")
        finally:
            holder.close()
        self.assertEqual(path.read_text(encoding="utf-8"), "старое",
                         "неудачная запись испортила старый файл")
        self.assertEqual([p.name for p in self.folder.iterdir()],
                         ["data.json"], "неудачная запись оставила tmp-файл")

    def test_non_utf8_is_not_swallowed(self):
        """Контракт read_json: «не наш» файл - исключение, а не дефолт.

        Молча вернуть default значило бы: настройки перезапишут чужой файл
        дефолтами при следующем сохранении.
        """
        path = self.folder / "чужой.bin"
        path.write_bytes(b"\xff\xfe\x00\x01")
        with self.assertRaises(UnicodeDecodeError):
            read_json(path)


class TestRotateTail(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "log.txt"

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_file_is_silent(self):
        rotate_tail(self.path, max_bytes=10, keep_bytes=5, marker=b"# ")
        self.assertFalse(self.path.exists())

    def test_exactly_max_is_not_rotated(self):
        self.path.write_bytes(b"x" * 10)
        rotate_tail(self.path, max_bytes=10, keep_bytes=5, marker=b"# ")
        self.assertEqual(self.path.read_bytes(), b"x" * 10)

    def test_tail_is_kept_with_marker(self):
        self.path.write_bytes(b"0123456789")
        rotate_tail(self.path, max_bytes=5, keep_bytes=4, marker=b"# ")
        self.assertEqual(self.path.read_bytes(), b"# 6789")

    def test_keep_larger_than_file_still_rotates(self):
        # max < size <= keep: раньше seek(-keep) падал и журнал не обрезался.
        self.path.write_bytes(b"0123456789")
        rotate_tail(self.path, max_bytes=5, keep_bytes=99, marker=b"# ")
        self.assertEqual(self.path.read_bytes(), b"# 0123456789")


class TestChunked(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(list(chunked([])), [])

    def test_exact_boundary(self):
        self.assertEqual(list(chunked([1, 2, 3, 4], size=2)),
                         [[1, 2], [3, 4]])

    def test_tail(self):
        self.assertEqual(list(chunked([1, 2, 3], size=2)),
                         [[1, 2], [3]])

    def test_default_size(self):
        parts = list(chunked(range(401)))
        self.assertEqual([len(part) for part in parts], [400, 1])


if __name__ == "__main__":
    unittest.main()
