"""Фаззинг с фиксированными сидами.

Случайность здесь - генератор входа, а не источник нестабильности: каждый
тест строит данные `random.Random(SEED)`, поэтому провал воспроизводится
одним запуском. Проверяются инварианты, а не конкретные значения:

  * кодек возвращает ровно то, что получил (после нормализации типов);
  * битый вход даёт НАЗВАННЫЙ отказ (BencodeError), а не чужое исключение;
  * форматы SAS симметричны по паре идентичностей и всегда в границах;
  * нарезка на чанки собирается обратно в исходное;
  * очистка текста убирает ANSI-последовательности при любом мусоре.
"""

import random
import unittest

from app.mesh import bencode, sas
from app.util import chunked, clean_text

SEED = 20261208
ITERATIONS = 100


def random_value(rnd: random.Random, depth: int = 0):
    """Случайное bencode-значение (dict только до глубины 2)."""
    kinds = ["int", "bytes", "str", "list"]
    if depth <= 2:
        kinds.append("dict")
    kind = rnd.choice(kinds)
    if kind == "int":
        return rnd.randint(-10 ** 6, 10 ** 6)
    if kind == "bytes":
        return bytes(rnd.randrange(256) for _ in range(rnd.randrange(12)))
    if kind == "str":
        return "".join(rnd.choice("абвAB 019_-")
                       for _ in range(rnd.randrange(10)))
    if kind == "list":
        return [random_value(rnd, depth + 1)
                for _ in range(rnd.randrange(5))]
    return {f"k{i}": random_value(rnd, depth + 1)
            for i in range(rnd.randrange(4))}


def normalized(value):
    """Как bencode вернёт значение: str -> bytes, ключи словаря -> bytes."""
    if isinstance(value, dict):
        return {str(key).encode("utf-8"): normalized(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [normalized(item) for item in value]
    if isinstance(value, str):
        return value.encode("utf-8")
    return value


class TestBencodeFuzz(unittest.TestCase):
    def test_roundtrip(self):
        rnd = random.Random(SEED)
        for _ in range(ITERATIONS):
            value = random_value(rnd)
            self.assertEqual(bencode.decode(bencode.encode(value)),
                             normalized(value))

    def test_bitflip_is_a_named_refusal_or_a_value(self):
        """Любая порча байта: либо валидное значение, либо BencodeError."""
        rnd = random.Random(SEED)
        for _ in range(ITERATIONS):
            raw = bytearray(bencode.encode(random_value(rnd)))
            if not raw:
                continue
            index = rnd.randrange(len(raw))
            raw[index] ^= 1 << rnd.randrange(8)
            try:
                bencode.decode(bytes(raw))
            except bencode.BencodeError:
                pass          # названный отказ - правильно
            except Exception as exc:  # noqa: BLE001 - ловим именно чужие
                self.fail(f"битый bencode дал {type(exc).__name__}: {exc} "
                          f"вместо BencodeError")


class TestSasFuzz(unittest.TestCase):
    def test_formats_are_symmetric_and_bounded(self):
        rnd = random.Random(SEED)
        for _ in range(ITERATIONS):
            shared = bytes(rnd.randrange(256) for _ in range(32))
            id_a = bytes(rnd.randrange(256) for _ in range(32)).hex()
            id_b = bytes(rnd.randrange(256) for _ in range(32)).hex()
            digest = sas.sas_bytes(shared, id_a, id_b)
            self.assertEqual(digest,
                             sas.sas_bytes(shared, id_b, id_a),
                             "SAS зависит от порядка идентичностей")
            words = sas.words(digest)
            self.assertEqual(len(words), 12)
            self.assertTrue(all(word in sas.SAS_WORDS for word in words))
            emoji = sas.emoji(digest)
            self.assertEqual(len(emoji), 8)
            self.assertTrue(all(item in sas.EMOJI for item in emoji))
            icons = sas.icons(digest)
            self.assertEqual(len(icons), 8)
            self.assertTrue(all(0 <= index < 64 for index in icons))
            self.assertTrue(all(sas.svg_icon(index).startswith("<svg")
                                for index in icons))
            digits = sas.digits(digest)
            self.assertEqual(len(digits), 8)
            self.assertTrue(digits.isdigit())


class TestUtilFuzz(unittest.TestCase):
    def test_chunked_reassembles(self):
        rnd = random.Random(SEED)
        for _ in range(ITERATIONS):
            data = [rnd.randrange(100) for _ in range(rnd.randrange(50))]
            size = rnd.randrange(1, 12)
            parts = list(chunked(data, size=size))
            self.assertEqual([item for part in parts for item in part], data)
            self.assertTrue(all(len(part) <= size for part in parts))

    def test_clean_text_strips_ansi_whatever_the_noise(self):
        rnd = random.Random(SEED)
        for _ in range(ITERATIONS):
            body = "".join(rnd.choice("абвABC 019_")
                           for _ in range(rnd.randrange(20)))
            noise = "\x1b[" + str(rnd.randrange(90)) + "m"
            text = noise.join(body[i:i + 3] for i in range(0, len(body), 3))
            self.assertNotIn("\x1b", clean_text(text))


if __name__ == "__main__":
    unittest.main()
