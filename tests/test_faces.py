"""Ядро лиц: Ф2 (векторы, блочные косинусы, DBSCAN, привязка, BLOB) и Ф3.

Ф2 - синтетика, без моделей и без БД: детерминированные гауссовы облака
вокруг ортогональных центров плюс шум. Ф3 - модели подменены фейками
(detector/embedder), поэтому фильтр качества, пересчёт координат,
L2-нормировка и кроп-кэш проверяются без cv2. Зависимостей сверх stdlib
нет; если scikit-learn или cv2 случайно установлены, добавляются
эталонная сверка DBSCAN и интеграция с настоящим OpenCV.
"""

import json
import math
import os
import random
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from app import faces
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

try:  # OpenCV в requirements не входит: есть - интеграция, нет - skip
    import cv2 as _cv2  # noqa: F401 - проверяется только наличие
    HAVE_CV2 = True
except ImportError:
    HAVE_CV2 = False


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


# ---------------------------------------------------------------------- #
#  Ф3: модели-подмены, детекция, качество, EXIF, кроп-кэш
# ---------------------------------------------------------------------- #

class _FakeImage:
    """Замена ndarray для тестов без cv2: нужна только форма кадра."""

    def __init__(self, width, height):
        self.shape = (height, width, 3)


class _FakeDetector:
    """Детектор-подмена: отдаёт заданные строки YuNet и помнит кадры."""

    def __init__(self, rows):
        self.rows = rows
        self.images = []

    def detect(self, image):
        self.images.append(image)
        return self.rows


class _FakeEmbedder:
    """Эмбеддер-подмена: отдаёт заданный вектор и помнит вызовы."""

    def __init__(self, vector):
        self.vector = vector
        self.calls = []

    def embed(self, image, row):
        self.calls.append((image, row))
        return list(self.vector)


def _row(x, y, w, h, score=0.95):
    """Строка в формате YuNet: x, y, w, h, 5 точек, score."""
    values = [x, y, w, h]
    for index in range(5):
        values += [x + index + 1, y + index + 1]
    values.append(score)
    return values


def _jpeg_with_exif(orientation, order="little"):
    """Минимальный JPEG: SOI + APP1(Exif TIFF IFD0 с Orientation) + EOI."""
    tiff = (b"II" if order == "little" else b"MM")
    tiff += (42).to_bytes(2, order)
    tiff += (8).to_bytes(4, order)              # IFD0 сразу за заголовком
    tiff += (1).to_bytes(2, order)              # одна запись
    tiff += (0x0112).to_bytes(2, order)         # тег Orientation
    tiff += (3).to_bytes(2, order)              # тип SHORT
    tiff += (1).to_bytes(4, order)              # count
    tiff += orientation.to_bytes(2, order) + b"\x00\x00"
    tiff += (0).to_bytes(4, order)              # следующего IFD нет
    app1 = b"Exif\x00\x00" + tiff
    return (b"\xff\xd8" + b"\xff\xe1"
            + (len(app1) + 2).to_bytes(2, "big") + app1 + b"\xff\xd9")


class _RecordingCv2:
    """cv2-подмена для _apply_orientation: записывает операции по порядку."""

    ROTATE_180 = "180"
    ROTATE_90_CLOCKWISE = "cw"
    ROTATE_90_COUNTERCLOCKWISE = "ccw"

    def __init__(self):
        self.ops = []

    def flip(self, image, axis):
        self.ops.append(("flip", axis))
        return image

    def rotate(self, image, code):
        self.ops.append(("rotate", code))
        return image

    def transpose(self, image):
        self.ops.append(("transpose",))
        return image


class TestDetectAndEmbed(unittest.TestCase):
    """Конвейер на подменённых моделях: фильтр, масштаб, L2, отказы."""

    def _run(self, rows, *, size=(200, 200), max_side=1280,
             vector=(3.0, 4.0), sharpness=100.0):
        detector = _FakeDetector(rows)
        embedder = _FakeEmbedder(vector)
        models = faces.FaceModels(detector, embedder)
        sharpness_patch = (
            mock.patch.object(faces, "_sharpness", side_effect=sharpness)
            if callable(sharpness) else
            mock.patch.object(faces, "_sharpness", return_value=sharpness))
        with mock.patch.object(faces, "_decode_image",
                               return_value=_FakeImage(*size)), sharpness_patch:
            found = faces.detect_and_embed(b"jpeg-bytes", models,
                                          max_side=max_side)
        return found, detector, embedder

    def test_quality_filter_drops_score_side_and_edge(self):
        rows = [
            _row(50, 50, 40, 40),          # хорошее: центр, стороны 40 px
            _row(120, 50, 40, 40, 0.5),    # score ниже порога
            _row(50, 120, 5, 5),           # сторона 5 px < 32
            _row(0, 50, 40, 40),           # рамка у левого края
        ]
        found, _, embedder = self._run(rows)
        self.assertEqual([face["bbox"] for face in found],
                         [(50, 50, 40, 40)])
        self.assertEqual(len(embedder.calls), 1,
                         "эмбеддинг считается только для прошедших фильтр")

    def test_blurred_face_is_dropped(self):
        rows = [_row(50, 50, 40, 40), _row(120, 120, 40, 40)]
        found, _, _ = self._run(
            rows, sharpness=lambda image, bbox: 0.0 if bbox[0] == 120 else 100.0)
        self.assertEqual([face["bbox"] for face in found],
                         [(50, 50, 40, 40)])

    def test_bbox_and_landmarks_are_scaled_back(self):
        rows = [_row(10, 20, 40, 40)]
        with mock.patch.object(faces, "_resize_image",
                               return_value=_FakeImage(1000, 500)) as resize:
            found, detector, _ = self._run(rows, size=(2000, 1000),
                                           max_side=1000)
        resize.assert_called_once()
        self.assertEqual(detector.images[0].shape[:2], (500, 1000),
                         "детектор должен видеть уменьшенный кадр")
        face = found[0]
        # Исходный кадр вдвое больше рабочего - координаты обратно ×2.
        self.assertEqual(face["bbox"], (20, 40, 80, 80))
        self.assertEqual(face["landmarks"][0], (22.0, 42.0))

    def test_embedding_is_l2_normalized(self):
        found, _, embedder = self._run([_row(50, 50, 40, 40)],
                                       vector=(3.0, 4.0))
        self.assertEqual(len(embedder.calls), 1)
        self.assertAlmostEqual(found[0]["embedding"][0], 0.6, places=6)
        self.assertAlmostEqual(found[0]["embedding"][1], 0.8, places=6)
        norm = math.sqrt(sum(value * value
                             for value in found[0]["embedding"]))
        self.assertAlmostEqual(norm, 1.0, places=9)

    def test_no_detections_is_honest_empty_list(self):
        found, _, embedder = self._run([])
        self.assertEqual(found, [])
        self.assertEqual(embedder.calls, [])

    def test_short_detector_row_is_an_error(self):
        with self.assertRaises(faces.FaceError):
            self._run([[1.0, 2.0, 3.0]])

    def test_unloaded_models_are_a_named_refusal(self):
        with self.assertRaises(faces.FaceModelError) as caught:
            faces.detect_and_embed(b"junk", faces.FaceModels(None, None))
        self.assertIn("не загружены", str(caught.exception))

    def test_missing_cv2_is_named_not_silent(self):
        models = faces.FaceModels(_FakeDetector([]), _FakeEmbedder([]))
        with mock.patch.dict(sys.modules, {"cv2": None}):
            with self.assertRaises(faces.FaceModelError) as caught:
                faces.detect_and_embed(b"junk", models)
        message = str(caught.exception)
        self.assertIn("cv2", message)
        self.assertIn("не установлен", message)

    def test_bad_max_side_is_a_value_error(self):
        models = faces.FaceModels(_FakeDetector([]), _FakeEmbedder([]))
        with self.assertRaises(ValueError):
            faces.detect_and_embed(b"junk", models, max_side=0)


class TestFitAndScale(unittest.TestCase):
    """Геометрия даунскейла: пропорции, округление, обратный пересчёт."""

    def test_fit_size_keeps_proportions(self):
        self.assertEqual(faces._fit_size(800, 600, 1280), (800, 600))
        self.assertEqual(faces._fit_size(2000, 1000, 1000), (1000, 500))
        self.assertEqual(faces._fit_size(1000, 2000, 1000), (500, 1000))
        # Узкая длинная картинка не вырождается в 0.
        self.assertEqual(faces._fit_size(1, 10000, 100), (1, 100))

    def test_rescale_bbox_and_points(self):
        self.assertEqual(faces._rescale_bbox((10, 20, 30, 40), 2.0, 2.0),
                         (20, 40, 60, 80))
        self.assertEqual(list(faces._rescale_points([(1, 2), (3, 4)], 2.0, 0.5)),
                         [(2.0, 1.0), (6.0, 2.0)])


class TestQualityThresholds(unittest.TestCase):
    """Границы фильтра - по самим константам (пороги калибруются)."""

    def setUp(self):
        self.good = (50, 50, 40, 40)

    def test_score_boundary(self):
        self.assertTrue(faces._quality_ok(self.good, faces.MIN_FACE_SCORE,
                                          100.0, 200, 200))
        self.assertFalse(faces._quality_ok(self.good,
                                           faces.MIN_FACE_SCORE - 0.01,
                                           100.0, 200, 200))

    def test_side_boundary(self):
        side = faces.MIN_FACE_SIDE
        self.assertTrue(faces._quality_ok(
            (50, 50, side, side), 1.0, 100.0, 200, 200))
        # Короткая сторона решает: широкая, но низкая рамка не годится.
        self.assertFalse(faces._quality_ok(
            (50, 50, side - 1, side), 1.0, 100.0, 200, 200))
        self.assertFalse(faces._quality_ok(
            (50, 50, side, side - 1), 1.0, 100.0, 200, 200))
        self.assertFalse(faces._quality_ok(
            (50, 50, 100, side - 1), 1.0, 100.0, 200, 200))

    def test_edge_boundary(self):
        margin = faces.EDGE_MARGIN
        self.assertTrue(faces._quality_ok(
            (margin, margin, 40, 40), 1.0, 100.0, 200, 200))
        self.assertFalse(faces._quality_ok(
            (margin - 1, margin, 40, 40), 1.0, 100.0, 200, 200))
        self.assertFalse(faces._quality_ok(
            (50, 50, 200, 40), 1.0, 100.0, 200, 200))

    def test_sharpness_boundary(self):
        self.assertTrue(faces._quality_ok(self.good, 1.0,
                                          faces.MIN_FACE_SHARPNESS, 200, 200))
        self.assertFalse(faces._quality_ok(self.good, 1.0,
                                           faces.MIN_FACE_SHARPNESS - 0.01,
                                           200, 200))


class TestExifOrientation(unittest.TestCase):
    """EXIF Orientation читается stdlib-парсером и применяется к кадру."""

    def test_reads_orientation_in_both_byte_orders(self):
        for orientation in (1, 3, 6, 8):
            for order in ("little", "big"):
                self.assertEqual(
                    faces._exif_orientation(_jpeg_with_exif(orientation,
                                                            order)),
                    orientation, f"{orientation} {order}")

    def test_missing_or_broken_is_one(self):
        self.assertEqual(faces._exif_orientation(b""), 1)
        self.assertEqual(faces._exif_orientation(b"not a jpeg"), 1)
        self.assertEqual(faces._exif_orientation(_jpeg_with_exif(6)[:20]), 1)

    def test_orientation_maps_to_cv2_operations(self):
        expected = {
            1: [], 2: [("flip", 1)], 3: [("rotate", "180")],
            4: [("flip", 0)], 5: [("transpose",)],
            6: [("rotate", "cw")], 7: [("transpose",), ("flip", -1)],
            8: [("rotate", "ccw")],
        }
        for orientation, ops in expected.items():
            fake = _RecordingCv2()
            faces._apply_orientation(fake, object(), orientation)
            self.assertEqual(fake.ops, ops, f"ориентация {orientation}")


class _FakeCv2:
    """cv2-подмена для FaceModels.load: фабрики возвращают узнаваемые словари."""

    class error(Exception):
        pass

    class FaceDetectorYN:
        @staticmethod
        def create(path, config, size, score, nms, top_k):
            return {"kind": "detector", "path": path, "size": size,
                    "score": score}

    class FaceRecognizerSF:
        @staticmethod
        def create(path, config):
            return {"kind": "embedder", "path": path}


class TestFaceModelsLoad(unittest.TestCase):
    """Загрузка весов из папки: без сети, с названными отказами."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _touch_models(self):
        (self.dir / faces.DETECTOR_MODEL).write_bytes(b"det")
        (self.dir / faces.EMBEDDER_MODEL).write_bytes(b"emb")

    def test_load_builds_detector_and_embedder_from_files(self):
        self._touch_models()
        with mock.patch.object(faces, "_import_cv2", return_value=_FakeCv2):
            models = faces.FaceModels.load(self.dir)
        self.assertEqual(models.detector.net["kind"], "detector")
        self.assertEqual(models.detector.net["path"],
                         str(self.dir / faces.DETECTOR_MODEL))
        self.assertEqual(models.embedder.net["kind"], "embedder")
        self.assertEqual(models.embedder.net["path"],
                         str(self.dir / faces.EMBEDDER_MODEL))

    def test_missing_files_are_named(self):
        with mock.patch.object(faces, "_import_cv2", return_value=object()):
            with self.assertRaises(faces.FaceModelError) as caught:
                faces.FaceModels.load(self.dir)
        message = str(caught.exception)
        self.assertIn(faces.DETECTOR_MODEL, message)
        self.assertIn(faces.EMBEDDER_MODEL, message)
        self.assertIn(str(self.dir), message)

    def test_missing_cv2_is_named(self):
        with mock.patch.dict(sys.modules, {"cv2": None}):
            with self.assertRaises(faces.FaceModelError) as caught:
                faces.FaceModels.load(self.dir)
        self.assertIn("cv2", str(caught.exception))

    def test_broken_model_file_is_named(self):
        self._touch_models()

        class BrokenCv2(_FakeCv2):
            class FaceDetectorYN:
                @staticmethod
                def create(*args):
                    raise _FakeCv2.error("не onnx")

        with mock.patch.object(faces, "_import_cv2", return_value=BrokenCv2):
            with self.assertRaises(faces.FaceModelError) as caught:
                faces.FaceModels.load(self.dir)
        self.assertIn(str(self.dir), str(caught.exception))
        self.assertIn("не onnx", str(caught.exception))


class TestCropCache(unittest.TestCase):
    """Кроп-кэш профиля: запись, дедупликация, LRU, GC, названные ошибки."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cache = self.root / "crops"

    def tearDown(self):
        self._tmp.cleanup()

    def _crop(self, blob, *, cap=1024, bbox=(0, 0, 10, 10)):
        # cv2-часть подменена: кэш проверяется без OpenCV.
        with mock.patch.object(faces, "_crop_112", return_value=object()), \
                mock.patch.object(faces, "_encode_crop", return_value=blob):
            return faces.crop_to_cache(object(), bbox, self.cache, cap)

    def _files(self):
        return sorted(path.name for path in self.cache.glob("*.jpg"))

    def test_writes_crop_and_index(self):
        path = Path(self._crop(b"face-a"))
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), b"face-a")
        self.assertEqual(self._files(), [path.name])
        self.assertTrue((self.cache / faces.CROP_INDEX).is_file())

    def test_same_crop_is_not_written_twice(self):
        first = self._crop(b"face-a")
        second = self._crop(b"face-a")
        self.assertEqual(first, second)
        self.assertEqual(len(self._files()), 1)

    def test_lru_eviction_by_cap(self):
        oldest = Path(self._crop(b"a" * 100))
        os.utime(oldest, (1000, 1000))
        middle = Path(self._crop(b"b" * 100))
        os.utime(middle, (2000, 2000))
        newest = Path(self._crop(b"c" * 100, cap=250))
        os.utime(newest, (3000, 3000))
        self.assertFalse(oldest.exists(), "самый давний кроп не вытеснен")
        self.assertTrue(middle.exists())
        self.assertTrue(newest.exists())

    def test_orphans_are_collected(self):
        kept = Path(self._crop(b"face-a"))
        orphan = self.cache / "orphan.jpg"
        orphan.write_bytes(b"x")
        leftover = self.cache / "half.jpg.tmp"
        leftover.write_bytes(b"y")
        fresh = Path(self._crop(b"face-b"))
        self.assertFalse(orphan.exists())
        self.assertFalse(leftover.exists())
        self.assertTrue(kept.exists())
        self.assertTrue(fresh.exists())

    def test_broken_index_is_rebuilt_not_wiped(self):
        kept = Path(self._crop(b"face-a"))
        (self.cache / faces.CROP_INDEX).write_text("not json",
                                                  encoding="utf-8")
        fresh = Path(self._crop(b"face-b"))
        self.assertTrue(kept.exists(), "кэш удалён из-за битого индекса")
        self.assertTrue(fresh.exists())
        index = json.loads(
            (self.cache / faces.CROP_INDEX).read_text(encoding="utf-8"))
        self.assertEqual(set(index), {kept.name, fresh.name})

    def test_write_error_names_path(self):
        blocker = self.root / "crops"
        blocker.write_bytes(b"not a folder")
        with self.assertRaises(faces.CropCacheError) as caught:
            self._crop(b"face-a")
        self.assertIn(str(blocker), str(caught.exception))

    def test_bad_cap_is_a_value_error(self):
        with self.assertRaises(ValueError):
            self._crop(b"face-a", cap=0)

    def test_remove_cached_crops_stays_inside_the_cache(self):
        inside = self.cache / "inside.jpg"
        inside.parent.mkdir(parents=True, exist_ok=True)
        inside.write_bytes(b"crop")
        outside = self.root / "outside.jpg"
        outside.write_bytes(b"keep")
        index = self.cache / faces.CROP_INDEX
        index.write_text("{}", encoding="utf-8")
        removed = faces.remove_cached_crops(
            [str(inside), str(outside), str(self.cache / "missing.jpg")],
            self.cache)
        self.assertEqual(removed, 1)
        self.assertFalse(inside.exists())
        self.assertTrue(outside.exists(), "удалён файл вне папки кэша")
        self.assertTrue(index.exists(), "индекс кэша - не кроп")
        self.assertEqual(faces.remove_cached_crops([], self.cache), 0)


def _tiny_png(width=2, height=2):
    """Минимальный PNG без PIL/numpy: RGB-строки с фильтром 0."""
    def chunk(kind, body):
        return (len(body).to_bytes(4, "big") + kind + body
                + zlib.crc32(kind + body).to_bytes(4, "big"))

    raw = b"".join(b"\x00" + b"\x80\x40\x20" * width for _ in range(height))
    header = (width.to_bytes(4, "big") + height.to_bytes(4, "big")
              + b"\x08\x02\x00\x00\x00")  # 8 бит, RGB
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@unittest.skipUnless(HAVE_CV2, "cv2 не установлен - интеграция с OpenCV "
                               "пропущена (в requirements его нет)")
class TestCv2Integration(unittest.TestCase):
    """Настоящий cv2, если он появится: декодирование и модели из папки."""

    def test_decodes_png_bytes(self):
        image = faces._decode_image(_tiny_png(3, 2))
        self.assertEqual(image.shape[:2], (2, 3))

    def test_models_from_folder_if_present(self):
        folder = os.environ.get("OMNISTASH_FACE_MODELS")
        if not folder:
            self.skipTest("нет OMNISTASH_FACE_MODELS - папка весов не задана")
        expected = [Path(folder) / faces.DETECTOR_MODEL,
                    Path(folder) / faces.EMBEDDER_MODEL]
        if not all(path.is_file() for path in expected):
            self.skipTest(f"в {folder} нет весов YuNet/SFace")
        models = faces.FaceModels.load(folder)
        self.assertEqual(faces.detect_and_embed(_tiny_png(8, 8), models), [])


if __name__ == "__main__":
    unittest.main()
