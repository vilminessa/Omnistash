"""Чистое ядро лиц Ф2: векторы, блочные косинусы, DBSCAN, привязка, BLOB.

Синтетика, без моделей и без БД: детерминированные гауссовы облака вокруг
ортогональных центров плюс шум. Зависимостей сверх stdlib нет; если
scikit-learn случайно установлен, метки дополнительно сверяются с эталоном.
"""

import math
import random
import struct
import unittest

from app.faces import (
    NOISE,
    assign_embedding,
    auto_mergeable,
    canonical_labels,
    centroid,
    cosine_distance,
    cosine_similarity,
    dbscan,
    iter_cosine_blocks,
    iter_duplicate_pairs,
    l2_normalize,
    pack_embedding,
    unpack_embedding,
)

try:  # scikit-learn в requirements не входит: есть - сверяем, нет - skip
    from sklearn.cluster import DBSCAN as _SklearnDBSCAN
    HAVE_SKLEARN = True
except ImportError:
    HAVE_SKLEARN = False


def _cloud(center, spread, count, rng):
    """count точек вокруг center с гауссовым разбросом spread."""
    return [[value + rng.gauss(0.0, spread) for value in center]
            for _ in range(count)]


def _mixed_sample():
    """Два облака по 6 точек + 3 шумовые - детерминированно."""
    rng = random.Random(7)
    first = _cloud([1.0, 0.0, 0.0, 0.0], 0.05, 6, rng)
    second = _cloud([0.0, 1.0, 0.0, 0.0], 0.05, 6, rng)
    noise = [[0.0, 0.0, 1.0, 0.0],
             [0.0, 0.0, 0.0, 1.0],
             [-1.0, -1.0, -1.0, -1.0]]
    return first, second, noise


class TestVectors(unittest.TestCase):
    """Нормировка и косинус: float32/float64, нули, размерность."""

    def test_l2_normalize_unit_length_keeps_direction(self):
        rng = random.Random(1)
        for _ in range(5):
            vector = [rng.uniform(-2.0, 2.0) for _ in range(16)]
            unit = l2_normalize(vector)
            self.assertAlmostEqual(math.sqrt(sum(x * x for x in unit)), 1.0,
                                   places=12)
            self.assertAlmostEqual(cosine_similarity(vector, unit), 1.0,
                                   places=12)

    def test_l2_normalize_zero_and_empty(self):
        self.assertEqual(l2_normalize([0.0, 0.0, 0.0]), [0.0, 0.0, 0.0])
        self.assertEqual(l2_normalize([]), [])

    def test_cosine_similarity_and_distance_basics(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [-1, 0]), -1.0)
        self.assertAlmostEqual(cosine_distance([1, 0], [0, 1]), 1.0)
        self.assertAlmostEqual(cosine_distance([1, 0], [-1, 0]), 2.0)
        # Нулевой вектор без направления: косинус 0, дистанция 1.
        self.assertEqual(cosine_similarity([0, 0], [1, 0]), 0.0)
        self.assertEqual(cosine_distance([0, 0], [0, 0]), 1.0)

    def test_cosine_accepts_float32_and_float64(self):
        vector = [0.1, 0.2, -0.3, 0.4]
        # Так выглядели бы значения, пришедшие из numpy float32.
        as_float32 = [struct.unpack("<f", struct.pack("<f", x))[0]
                      for x in vector]
        self.assertAlmostEqual(cosine_similarity(vector, as_float32), 1.0,
                               places=6)
        self.assertLess(cosine_distance(vector, as_float32), 1e-7)

    def test_dimension_mismatch_is_an_error(self):
        with self.assertRaises(ValueError):
            cosine_similarity([1.0], [1.0, 2.0])
        with self.assertRaises(ValueError):
            cosine_distance([1.0, 2.0], [1.0])


class TestCosineBlocks(unittest.TestCase):
    """Блочный обход: верхний треугольник целиком и без дублей."""

    def test_blocks_cover_upper_triangle(self):
        vectors = [[1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [-1, 0.5, 0]]
        seen = {}
        for row_start, col_start, block in iter_cosine_blocks(vectors,
                                                              block_size=2):
            self.assertGreaterEqual(col_start, row_start,
                                    "нижний треугольник не должен считаться")
            for r, row in enumerate(block):
                for c, value in enumerate(row):
                    i, j = row_start + r, col_start + c
                    if i > j:
                        continue
                    self.assertNotIn((i, j), seen, "пара посчитана дважды")
                    seen[(i, j)] = value
        expected = {(i, j) for i in range(len(vectors))
                    for j in range(i, len(vectors))}
        self.assertEqual(set(seen), expected)
        for (i, j), value in seen.items():
            self.assertAlmostEqual(value, cosine_similarity(vectors[i],
                                                            vectors[j]),
                                   places=12)

    def test_block_size_does_not_change_block_contents(self):
        vectors = [[1, 0], [0, 1], [1, 1], [2, -1]]

        def cells(block_size):
            found = {}
            for row_start, col_start, block in iter_cosine_blocks(
                    vectors, block_size=block_size):
                for r, row in enumerate(block):
                    for c, value in enumerate(row):
                        i, j = row_start + r, col_start + c
                        if i <= j:  # диагональный блок - полный квадрат
                            found[(i, j)] = value
            return found

        # Нарезка на блоки разная, а ячейки матрицы - те же.
        small, big = cells(1), cells(64)
        self.assertEqual(set(small), set(big))
        for key, value in small.items():
            self.assertAlmostEqual(value, big[key], places=12)

    def test_empty_and_mismatched(self):
        self.assertEqual(list(iter_cosine_blocks([])), [])
        with self.assertRaises(ValueError):
            list(iter_cosine_blocks([[1.0, 0.0], [1.0]]))
        with self.assertRaises(ValueError):
            list(iter_cosine_blocks([[1.0, 0.0]], block_size=0))


class TestDuplicates(unittest.TestCase):
    """Дедупликация пар по порогу - на том же блочном обходе."""

    def _groups(self):
        rng = random.Random(5)
        return (_cloud([1.0, 0.0, 0.0], 0.01, 3, rng)
                + _cloud([0.0, 1.0, 0.0], 0.01, 2, rng))

    def test_pairs_grouped_by_similarity(self):
        pairs = list(iter_duplicate_pairs(self._groups(), threshold=0.9))
        indices = {(i, j) for i, j, _ in pairs}
        expected = {(i, j) for i in range(3) for j in range(i + 1, 3)}
        expected |= {(3, 4)}
        self.assertEqual(indices, expected)
        for _, _, similarity in pairs:
            self.assertGreaterEqual(similarity, 0.9)

    def test_threshold_and_empty(self):
        self.assertEqual(list(iter_duplicate_pairs(self._groups(),
                                                   threshold=1.1)), [])
        self.assertEqual(list(iter_duplicate_pairs([])), [])


class TestDbscan(unittest.TestCase):
    """DBSCAN по косинусной дистанции: облака, шум, стабильность, границы."""

    def test_two_clouds_and_noise(self):
        first, second, noise = _mixed_sample()
        labels = dbscan(first + second + noise)
        self.assertEqual(len(set(labels[:6])), 1, "первое облако разбито")
        self.assertEqual(len(set(labels[6:12])), 1, "второе облако разбито")
        self.assertNotEqual(labels[0], labels[6], "облака слились")
        self.assertTrue(all(label == NOISE for label in labels[12:]),
                        "шум не назван шумом")
        self.assertEqual(labels, canonical_labels(labels),
                         "метки должны идти от 0 в порядке появления")

    def test_min_samples_controls_density(self):
        first, second, noise = _mixed_sample()
        vectors = first + second + noise
        self.assertEqual(len(set(dbscan(vectors, min_samples=3)) - {NOISE}), 2)
        # В облаке 6 точек: при min_samples=8 оно уже не плотное.
        self.assertTrue(all(label == NOISE
                            for label in dbscan(vectors, min_samples=8)))

    def test_all_identical(self):
        vectors = [[0.3, 0.4, 0.5]] * 5
        self.assertEqual(dbscan(vectors), [0] * 5)
        self.assertEqual(dbscan(vectors, min_samples=6), [NOISE] * 5)
        self.assertEqual(dbscan(vectors, min_samples=1), [0] * 5)

    def test_empty_single_and_zero_vectors(self):
        self.assertEqual(dbscan([]), [])
        self.assertEqual(dbscan([[1.0, 0.0]]), [NOISE])
        self.assertEqual(dbscan([[1.0, 0.0]], min_samples=1), [0])
        # Нулевые векторы не соседи (косинус 0), но с min_samples=1
        # каждый - core.
        self.assertEqual(dbscan([[0.0, 0.0], [0.0, 0.0]]), [NOISE, NOISE])
        self.assertEqual(dbscan([[0.0, 0.0], [0.0, 0.0]], min_samples=1),
                         [0, 1])

    def test_labels_stable_under_shuffle(self):
        first, second, noise = _mixed_sample()
        vectors = first + second + noise
        labels = dbscan(vectors)
        order = list(range(len(vectors)))
        random.Random(3).shuffle(order)
        shuffled = dbscan([vectors[i] for i in order])
        restored = [NOISE] * len(order)
        for position, original in enumerate(order):
            restored[original] = shuffled[position]
        self.assertEqual(canonical_labels(restored), canonical_labels(labels))

    def test_block_size_does_not_change_labels(self):
        first, second, noise = _mixed_sample()
        vectors = first + second + noise
        self.assertEqual(dbscan(vectors, block_size=1),
                         dbscan(vectors, block_size=64))

    def test_long_chain_without_recursion(self):
        # 300 точек по кругу: сосед только рядом, но кластер один и длинный.
        vectors = [[math.cos(index * 0.1), math.sin(index * 0.1)]
                   for index in range(300)]
        labels = dbscan(vectors, eps=0.1, min_samples=2)
        self.assertEqual(set(labels), {0},
                         "цепочка оборвалась или ушла в рекурсию")

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            dbscan([[1.0, 0.0]], eps=-0.1)
        with self.assertRaises(ValueError):
            dbscan([[1.0, 0.0]], min_samples=0)
        with self.assertRaises(ValueError):
            dbscan([[1.0, 0.0]], block_size=0)
        with self.assertRaises(ValueError):
            dbscan([[1.0, 0.0], [1.0]])

    @unittest.skipUnless(
        HAVE_SKLEARN,
        "scikit-learn не установлен - эталонная сверка пропущена "
        "(зависимость не добавляем)")
    def test_matches_sklearn_reference(self):
        rng = random.Random(11)
        vectors = (
            _cloud([1.0, 0.0, 0.0, 0.0], 0.05, 5, rng)
            + _cloud([0.0, 1.0, 0.0, 0.0], 0.05, 5, rng)
            + _cloud([0.0, 0.0, 1.0, 0.0], 0.05, 5, rng)
            + [[0.0, 0.0, 0.0, 1.0], [-1.0, -1.0, -1.0, -1.0]]
        )
        expected = _SklearnDBSCAN(eps=0.5, min_samples=3,
                                  metric="cosine").fit_predict(vectors)
        actual = dbscan(vectors)
        for i in range(len(vectors)):
            for j in range(len(vectors)):
                # Номера кластеров у DBSCAN не значимы - сверяем разбиение.
                self.assertEqual(
                    actual[i] == actual[j], expected[i] == expected[j],
                    f"разбиение расходится на паре {i},{j}: "
                    f"{actual} vs {list(expected)}")


class TestAssign(unittest.TestCase):
    """Инкрементальная привязка: порог, лучший центроид, пустой список."""

    def test_matches_centroid(self):
        centroids = [[1.0, 0.0], [0.0, 1.0]]
        index, similarity = assign_embedding([0.9, 0.1], centroids)
        self.assertEqual(index, 0)
        self.assertAlmostEqual(
            similarity, cosine_similarity([0.9, 0.1], [1.0, 0.0]), places=12)
        self.assertGreaterEqual(similarity, 0.5)

    def test_best_of_many(self):
        centroids = [[1.0, 0.0], [0.0, 1.0], [0.7, 0.7]]
        index, _ = assign_embedding([0.8, 0.2], centroids)
        self.assertEqual(index, 0)

    def test_new_person_below_threshold(self):
        index, similarity = assign_embedding([-1.0, -1.0], [[1.0, 0.0],
                                                           [0.0, 1.0]])
        self.assertEqual(index, -1)
        self.assertLess(similarity, 0.5)

    def test_threshold_boundary_is_inclusive(self):
        # Косинус ровно 0: порог 0 - привязка, чуть выше - новый человек.
        self.assertEqual(assign_embedding([0.0, 1.0], [[1.0, 0.0]],
                                          threshold=0.0)[0], 0)
        self.assertEqual(assign_embedding([0.0, 1.0], [[1.0, 0.0]],
                                          threshold=1e-9)[0], -1)

    def test_empty_centroids(self):
        self.assertEqual(assign_embedding([1.0, 0.0], []), (-1, 0.0))


class TestManualInvariants(unittest.TestCase):
    """Ручные привязки закрепляют человека: авто-слияние их не двигает."""

    def test_manual_pins_person(self):
        assignments = [
            (1, "cluster"), (1, "cluster"),
            (2, "manual"), (2, "cluster"),
            (3, "cluster"),
            (None, "cluster"),
            (4, "other"),
        ]
        self.assertEqual(auto_mergeable(assignments), {1, 3})
        self.assertEqual(auto_mergeable([]), set())
        self.assertEqual(auto_mergeable([(5, "manual")]), set())


class TestUtilities(unittest.TestCase):
    """Центроид, канонические метки и BLOB float32 little-endian."""

    def test_centroid(self):
        self.assertEqual(centroid([[1.0, 0.0], [1.0, 0.0]]), [1.0, 0.0])
        mixed = centroid([[1.0, 0.0], [0.0, 1.0]])
        self.assertAlmostEqual(mixed[0], math.sqrt(0.5), places=12)
        self.assertAlmostEqual(mixed[1], math.sqrt(0.5), places=12)
        self.assertEqual(centroid([]), [])
        # Среднее нулевое - направления нет, остаётся нулевой вектор.
        self.assertEqual(centroid([[1.0, 0.0], [-1.0, 0.0]]), [0.0, 0.0])
        with self.assertRaises(ValueError):
            centroid([[1.0], [1.0, 2.0]])

    def test_canonical_labels(self):
        self.assertEqual(canonical_labels([5, 5, -1, 7, 5, 7]),
                         [0, 0, -1, 1, 0, 1])
        self.assertEqual(canonical_labels([]), [])
        labels = [2, -1, 2, 9]
        self.assertEqual(canonical_labels(canonical_labels(labels)),
                         canonical_labels(labels))

    def test_pack_unpack_roundtrip(self):
        vector = [0.1, -2.5, 3.25, 1e-8]
        blob = pack_embedding(vector)
        self.assertEqual(len(blob), 4 * len(vector))
        for expected, actual in zip(vector, unpack_embedding(blob)):
            self.assertAlmostEqual(expected, actual, places=6)
        # bytearray/memoryview - тоже валидный BLOB из sqlite3.
        self.assertEqual(unpack_embedding(bytearray(blob)),
                         unpack_embedding(memoryview(blob)))

    def test_pack_is_float32_little_endian(self):
        self.assertEqual(pack_embedding([1.0]), b"\x00\x00\x80\x3f")
        self.assertEqual(pack_embedding([0.5, -1.5]),
                         struct.pack("<2f", 0.5, -1.5))

    def test_pack_unpack_empty_and_broken(self):
        self.assertEqual(pack_embedding([]), b"")
        self.assertEqual(unpack_embedding(b""), [])
        with self.assertRaises(ValueError):
            unpack_embedding(b"\x00\x01\x02")


if __name__ == "__main__":
    unittest.main()
