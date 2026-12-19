"""Ядро распознавания лиц: Ф2 - векторы, кластеры, привязка; Ф3 - модели.

Модуль не знает ни про UI, ни про сеть: Ф2 работает с эмбеддингами
(последовательности float) и отдаёт числа, метки и BLOB; Ф3 добавляет
локальные модели (OpenCV YuNet - детекция, SFace - эмбеддинг 128-d) и
кроп-кэш профиля. Веса здесь - файлы на диске: сеть в домене лиц разрешена
только в faces_models.py (установка моделей по кнопке - явное действие
человека), остальной домен ничего не скачивает.

numpy здесь не обязателен (в requirements его нет). Вся математика идёт
через маленькие внутренние примитивы `_normalized_rows`, `_dot` и
`_iter_blocks`: если numpy появится, заменяются только они, а публичный
API модуля остаётся прежним.

cv2 тоже не обязателен: он импортируется лениво, только в функциях,
которым нужны пиксели. Если его нет, отказ честный и названный
(`FaceModelError`), а не тихое «лиц не найдено».
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import sys
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from .paths import profile_dir

# Косинусная дистанция соседства DBSCAN: 1 - cos.
EPS = 0.5
# Минимум точек в eps-окрестности, включая саму точку (как в sklearn).
MIN_SAMPLES = 3
# Минимальный косинус, чтобы привязать лицо к существующему человеку.
MATCH_THRESHOLD = 0.5
# Сколько строк/столбцов матрицы косинусов считаем за один блок.
BLOCK_SIZE = 256
# Метка шума DBSCAN.
NOISE = -1
# Формат faces.embedding: float32 little-endian, без заголовка.
EMBEDDING_FORMAT = "<f"
EMBEDDING_ITEM_SIZE = struct.calcsize(EMBEDDING_FORMAT)

# ---------------------------------------------------------------------- #
#  Ф3: модели лиц, детекция, качество и кроп-кэш
# ---------------------------------------------------------------------- #

# Длинная сторона кадра перед детекцией: 4K модели целиком не нужен, а
# координаты найденного пересчитываются обратно к исходному размеру.
MAX_SIDE = 1280

# Папка профиля, куда человек кладёт веса (сеть не нужна):
# %LOCALAPPDATA%\Omnistash\face-models.
MODELS_DIR_NAME = "face-models"
# Кэш кропов лиц (112x112 JPEG) в профиле: %LOCALAPPDATA%\Omnistash\face-crops.
CROPS_DIR_NAME = "face-crops"
# Потолок кэша кропов: 112x112 JPEG - единицы-десятки КБ, 256 МиБ хватает
# на десятки тысяч лиц, а старые кропы вытесняет LRU (не диск без границ).
CROPS_LRU_BYTES = 256 * 1024 * 1024
# Веса моделей OpenCV: YuNet (детекция, MIT) и SFace (эмбеддинг, Apache-2.0).
DETECTOR_MODEL = "face_detection_yunet_2023mar.onnx"
EMBEDDER_MODEL = "face_recognition_sface_2021dec.onnx"

# Внутренние пороги детектора ниже наших: отбор делает фильтр качества,
# поэтому порог живёт в одном месте - MIN_FACE_SCORE.
DETECTOR_SCORE_THRESHOLD = 0.5
DETECTOR_NMS_THRESHOLD = 0.3
DETECTOR_TOP_K = 500

# Фильтр качества: все пороги КАЛИБРУЮТСЯ на реальных фото и видео -
# значения ниже - стартовая оценка, а не истина.
MIN_FACE_SCORE = 0.9        # уверенность детектора, 0..1
MIN_FACE_SIDE = 32         # px: короче сторона рамки - эмбеддинг шум
MIN_FACE_SHARPNESS = 25.0   # дисперсия Лапласиана: размытое лицо даёт мало
EDGE_MARGIN = 2           # px: рамка не должна касаться края кадра

# Кроп лица: 112x112 - это вход SFace (alignCrop отдаёт ровно столько).
CROP_SIDE = 112
CROP_JPEG_QUALITY = 92
# Индекс кэша: имя файла -> размер. Осиротевший файл - тот, которого в
# индексе нет (обрыв записи, ручная чистка), а не «старый по времени».
CROP_INDEX = "index.json"
CROP_SUFFIX = ".jpg"


def l2_normalize(vector: Sequence[float]) -> list[float]:
    """L2-нормировка: вектор той же длины с единичной нормой.

    Нулевой вектор остаётся нулевым: у него нет направления, а делить
    на ноль нельзя (его косинус с кем угодно считается 0.0). Пустой
    вектор - тоже пустой результат.
    """
    values = [float(value) for value in vector]
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0.0:
        return values
    return [value / norm for value in values]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Косинус между векторами в [-1, 1]; 0.0, если один из них нулевой.

    Разная длина - ValueError: это ошибка вызывающего, а не «похожесть
    0»: эмбеддинги одной модели всегда одной размерности.
    """
    first = [float(value) for value in left]
    second = [float(value) for value in right]
    if len(first) != len(second):
        raise ValueError(
            f"разная размерность эмбеддингов: {len(first)} != {len(second)}")
    first_norm = math.sqrt(sum(value * value for value in first))
    second_norm = math.sqrt(sum(value * value for value in second))
    if first_norm == 0.0 or second_norm == 0.0:
        return 0.0
    value = (sum(a * b for a, b in zip(first, second))
             / (first_norm * second_norm))
    # Округляем хвост float: косинус по определению не выходит за [-1, 1],
    # а ошибка суммирования может дать 1.0000000000000002.
    return max(-1.0, min(1.0, value))


def cosine_distance(left: Sequence[float], right: Sequence[float]) -> float:
    """Косинусная дистанция 1 - cos в [0, 2] (0 - одинаковое направление)."""
    return 1.0 - cosine_similarity(left, right)


def _check_vectors(vectors: Iterable[Sequence[float]]) -> list[list[float]]:
    """Материализовать векторы во float и проверить общую размерность."""
    rows = [[float(value) for value in vector] for vector in vectors]
    if rows:
        dimension = len(rows[0])
        for row in rows[1:]:
            if len(row) != dimension:
                raise ValueError(
                    f"разная размерность эмбеддингов: "
                    f"{len(row)} != {dimension}")
    return rows


def _normalized_rows(vectors: Iterable[Sequence[float]]) -> list[list[float]]:
    """Все векторы сразу нормированы: косинус дальше - просто скалярное."""
    return [l2_normalize(row) for row in _check_vectors(vectors)]


def _dot(left: Sequence[float], right: Sequence[float]) -> float:
    """Скалярное произведение (для нормированных векторов - косинус)."""
    return sum(a * b for a, b in zip(left, right))


def _iter_blocks(rows: list[list[float]], block_size: int) -> Iterator[
        tuple[int, int, list[list[float]]]]:
    """Верхний треугольник матрицы скалярных произведений блоками.

    Отдаёт (row_start, col_start, block), где block[r][c] - произведение
    rows[row_start + r] и rows[col_start + c]. Обход только по
    col_start >= row_start: матрица симметрична, нижний треугольник не
    нужен. Целиком N×N никогда не живёт в памяти - только один блок.
    """
    count = len(rows)
    for row_start in range(0, count, block_size):
        row_end = min(row_start + block_size, count)
        for col_start in range(row_start, count, block_size):
            col_end = min(col_start + block_size, count)
            block = [[_dot(rows[i], rows[j])
                      for j in range(col_start, col_end)]
                     for i in range(row_start, row_end)]
            yield row_start, col_start, block


def iter_cosine_blocks(vectors: Sequence[Sequence[float]],
                       block_size: int = BLOCK_SIZE) -> Iterator[
        tuple[int, int, list[list[float]]]]:
    """Блочная матрица косинусов: (row_start, col_start, block).

    block[r][c] - косинус между vectors[row_start + r] и
    vectors[col_start + c]. Отдаются только блоки верхнего треугольника
    (включая диагональные): этого хватает и дедупликации, и DBSCAN, а
    память ограничена одним блоком block_size × block_size. Диагональный
    блок - полный квадрат, поэтому его ячейки ниже диагонали (row > col) -
    зеркало уже отданных и потребитель может их пропускать.
    """
    if block_size < 1:
        raise ValueError(f"block_size должен быть >= 1: {block_size}")
    yield from _iter_blocks(_normalized_rows(vectors), block_size)


def _iter_pairs(rows: list[list[float]], block_size: int) -> Iterator[
        tuple[int, int, float]]:
    """Пары i < j верхнего треугольника и их косинус (ряды нормированы)."""
    for row_start, col_start, block in _iter_blocks(rows, block_size):
        for offset_i, row in enumerate(block):
            i = row_start + offset_i
            for offset_j, similarity in enumerate(row):
                j = col_start + offset_j
                if j > i:
                    yield i, j, max(-1.0, min(1.0, similarity))


def iter_duplicate_pairs(vectors: Sequence[Sequence[float]],
                         threshold: float = MATCH_THRESHOLD,
                         block_size: int = BLOCK_SIZE) -> Iterator[
        tuple[int, int, float]]:
    """Пары похожих векторов (косинус >= threshold), i < j.

    Это дедупликация через ту же блочную матрицу: пара отдаётся сразу,
    как только посчитан её блок, поэтому список всех пар в памяти не
    держится. Порядок обхода блочный - детерминированный, но не по (i, j).
    """
    rows = _normalized_rows(vectors)
    for i, j, similarity in _iter_pairs(rows, block_size):
        if similarity >= threshold:
            yield i, j, similarity


def _find(parent: list[int], node: int) -> int:
    """Корень union-find без рекурсии (с сжатием пути)."""
    root = node
    while parent[root] != root:
        root = parent[root]
    while parent[node] != root:
        parent[node], node = root, parent[node]
    return root


def _union(parent: list[int], sizes: list[int], left: int, right: int) -> None:
    """Слить два множества union-find по размеру."""
    left_root = _find(parent, left)
    right_root = _find(parent, right)
    if left_root == right_root:
        return
    if sizes[left_root] < sizes[right_root]:
        left_root, right_root = right_root, left_root
    parent[right_root] = left_root
    sizes[left_root] += sizes[right_root]


def dbscan(vectors: Sequence[Sequence[float]],
           eps: float = EPS,
           min_samples: int = MIN_SAMPLES,
           block_size: int = BLOCK_SIZE) -> list[int]:
    """DBSCAN по косинусной дистанции: метки кластеров и NOISE (-1).

    Сосед - точка с дистанцией 1 - cos <= eps; core - точка, у которой
    соседей (включая саму) >= min_samples. Core-точки сливаются
    union-find'ом (без рекурсии), пограничная точка достаётся кластеру
    core-соседа с наименьшим индексом, остальные - шум. Номера кластеров
    идут от 0 в порядке их первой точки, поэтому метки детерминированы
    порядком входа.

    Память O(N), а не O(N²): матрица косинусов считается блоками дважды
    (счёт соседей, затем слияние и границы), но не хранится.
    """
    if block_size < 1:
        raise ValueError(f"block_size должен быть >= 1: {block_size}")
    if min_samples < 1:
        raise ValueError(f"min_samples должен быть >= 1: {min_samples}")
    if eps < 0:
        raise ValueError(f"eps должен быть >= 0: {eps}")
    rows = _normalized_rows(vectors)
    count = len(rows)
    if count == 0:
        return []
    # Косинус, начиная с которого точки - соседи (дистанция <= eps).
    neighbor_threshold = 1.0 - eps

    # Проход 1: сколько у каждой точки соседей (саму точку считаем всегда).
    counts = [0] * count
    for i, j, similarity in _iter_pairs(rows, block_size):
        if similarity >= neighbor_threshold:
            counts[i] += 1
            counts[j] += 1
    core = [neighbors + 1 >= min_samples for neighbors in counts]

    # Проход 2: слияние core-точек и запоминание ближайшего core-соседа
    # для пограничных (минимальный индекс - чтобы выбор был детерминирован).
    parent = list(range(count))
    sizes = [1] * count
    border_owner = [NOISE] * count
    for i, j, similarity in _iter_pairs(rows, block_size):
        if similarity < neighbor_threshold:
            continue
        if core[i] and core[j]:
            _union(parent, sizes, i, j)
        elif core[i]:
            if border_owner[j] == NOISE or i < border_owner[j]:
                border_owner[j] = i
        elif core[j]:
            if border_owner[i] == NOISE or j < border_owner[i]:
                border_owner[i] = j

    labels = [NOISE] * count
    cluster_of_root: dict[int, int] = {}
    for index in range(count):
        if not core[index]:
            continue
        root = _find(parent, index)
        if root not in cluster_of_root:
            cluster_of_root[root] = len(cluster_of_root)
        labels[index] = cluster_of_root[root]
    for index in range(count):
        if core[index] or border_owner[index] == NOISE:
            continue
        labels[index] = labels[_find(parent, border_owner[index])]
    return labels


def assign_embedding(embedding: Sequence[float],
                     centroids: Sequence[Sequence[float]],
                     threshold: float = MATCH_THRESHOLD) -> tuple[int, float]:
    """Куда отнести новый эмбеддинг: (индекс человека | -1, лучший косинус).

    Сравниваем с центроидами людей (обе стороны нормируются). Лучший
    косинус >= threshold - лицо уходит человеку с этим индексом, иначе
    -1: нужен новый человек. Похожесть возвращается всегда, даже при
    отказе: по ней видно, насколько решение близко к порогу. Пустой
    список людей - (-1, 0.0).
    """
    best_index = -1
    best_similarity = 0.0
    for index, center in enumerate(centroids):
        similarity = cosine_similarity(embedding, center)
        if best_index == -1 or similarity > best_similarity:
            best_index = index
            best_similarity = similarity
    if best_index == -1:
        return -1, 0.0
    if best_similarity >= threshold:
        return best_index, best_similarity
    return -1, best_similarity


def centroid(vectors: Sequence[Sequence[float]]) -> list[float]:
    """Центроид кластера: среднее, нормированное к единице; пусто - [].

    Нормировка намеренная: все решения (привязка, слияние) косинусные,
    и центроид на единичной сфере сразу пригоден для сравнения.
    Нулевое среднее остаётся нулевым.
    """
    rows = _check_vectors(vectors)
    if not rows:
        return []
    total = [0.0] * len(rows[0])
    for row in rows:
        for index, value in enumerate(row):
            total[index] += value
    return l2_normalize([value / len(rows) for value in total])


def canonical_labels(labels: Sequence[int]) -> list[int]:
    """Перенумеровать кластеры в порядке первого появления (шум - NOISE).

    Нужна для сравнения прогонов: сами номера кластеров не значимы,
    значимо разбиение. После перенумерации метки двух прогонов совпадают,
    если совпадают разбиения.
    """
    mapping: dict[int, int] = {}
    result: list[int] = []
    for label in labels:
        if label == NOISE:
            result.append(NOISE)
            continue
        if label not in mapping:
            mapping[label] = len(mapping)
        result.append(mapping[label])
    return result


def auto_mergeable(assignments: Iterable[tuple[int | None, str]]) -> set[int]:
    """Какие персоны можно сливать автоматически: только «безымянные».

    assignments - пары (person_id, assigned_by), как в faces. Человек с
    хоть одной ручной привязкой ('manual') или неизвестным источником
    закреплён: авто-слияние его не двигает. Возвращаются те, у кого все
    привязки - 'cluster'. person_id None (лицо без персоны) пропускается.
    """
    pinned: set[int] = set()
    clustered: set[int] = set()
    for person_id, assigned_by in assignments:
        if person_id is None:
            continue
        if assigned_by == "cluster":
            clustered.add(person_id)
        else:
            pinned.add(person_id)
    return clustered - pinned


def pack_embedding(vector: Sequence[float]) -> bytes:
    """Эмбеддинг -> BLOB faces.embedding: float32 little-endian, без заголовка.

    Формат фиксирован явно ('<'): база, записанная на одной машине, должна
    читаться на любой другой. Обратная операция - unpack_embedding.
    """
    values = [float(value) for value in vector]
    if not values:
        return b""
    return struct.pack(f"<{len(values)}f", *values)


def unpack_embedding(blob: bytes | bytearray | memoryview) -> list[float]:
    """BLOB faces.embedding -> список float (обратное к pack_embedding).

    Длина не кратна 4 - ValueError: это битый BLOB, а не «пустой хвост»:
    молча дочитать его нельзя.
    """
    data = bytes(blob)
    if len(data) % EMBEDDING_ITEM_SIZE:
        raise ValueError(
            f"длина BLOB {len(data)} не кратна {EMBEDDING_ITEM_SIZE} байтам")
    if not data:
        return []
    return list(struct.unpack(f"<{len(data) // EMBEDDING_ITEM_SIZE}f", data))


# ---------------------------------------------------------------------- #
#  Ф3: модели, детекция, качество, кроп-кэш
# ---------------------------------------------------------------------- #

class FaceError(Exception):
    """Лицо не обработано по названной причине (битый кадр, пустая рамка)."""


class FaceModelError(FaceError):
    """OpenCV или веса моделей недоступны: честный отказ, а не «лиц нет»."""


class CropCacheError(FaceError):
    """Кроп не записан в кэш: путь и причина названы."""


def _import_cv2():
    """OpenCV как опция: без него - отказ с текстом, а не тихое «лиц нет»."""
    try:
        import cv2
    except ImportError as exc:
        raise FaceModelError(
            "OpenCV (cv2) не установлен: детекция и эмбеддинги лиц "
            "недоступны; нужна сборка opencv-python-headless с модулем face "
            "(веса моделей - локальные файлы, сеть не нужна)") from exc
    return cv2


def missing_model_files(model_dir: str | Path) -> list[Path]:
    """Каких весов моделей нет в папке: пути отсутствующих (пусто - все есть).

    Один источник правды для faces_status, faces_enable и FaceModels.load:
    включение распознавания без весов записало бы согласие, а индекс упал
    бы на первом видео. Проверяются только файлы - cv2 может не быть, но
    это отдельная причина отказа.
    """
    folder = Path(model_dir)
    return [path for path in (folder / DETECTOR_MODEL, folder / EMBEDDER_MODEL)
            if not path.is_file()]


class FaceModels:
    """Детектор и эмбеддер лиц: инъекция подмен или загрузка из папки.

    detector - объект с detect(image) -> строки YuNet
    [x, y, w, h, 10 координат 5 точек, score];
    embedder - объект с embed(image, row) -> вектор эмбеддинга.

    Тесты передают сюда подмены: detect_and_embed не знает, настоящие
    это модели или нет, и проверяется на фейках без cv2.
    """

    def __init__(self, detector, embedder) -> None:
        self.detector = detector
        self.embedder = embedder

    def __repr__(self) -> str:
        return (f"FaceModels(detector={type(self.detector).__name__}, "
                f"embedder={type(self.embedder).__name__})")

    @classmethod
    def load(cls, model_dir: str | Path | None = None) -> "FaceModels":
        """Загрузить YuNet+SFace из локальной папки (по умолчанию - профиль).

        Сеть не нужна и не трогается: веса читаются как файлы. Нет cv2,
        нет файла модели или сборка без модуля face - FaceModelError
        с названной причиной: вызывающий покажет «распознавание
        недоступно», а не пустой список лиц.
        """
        cv2 = _import_cv2()
        if model_dir is None:
            model_dir = profile_dir() / MODELS_DIR_NAME
        folder = Path(model_dir)
        detector_path = folder / DETECTOR_MODEL
        embedder_path = folder / EMBEDDER_MODEL
        missing = missing_model_files(folder)
        if missing:
            raise FaceModelError(
                "модели лиц не найдены: "
                + ", ".join(str(path) for path in missing)
                + f" - положите файлы моделей в {folder} (сеть не нужна)")
        for name in ("FaceDetectorYN", "FaceRecognizerSF"):
            if not hasattr(cv2, name):
                raise FaceModelError(
                    f"в установленном OpenCV нет {name}: нужна сборка "
                    "с модулем face (opencv-contrib), веса - локальные файлы")
        try:
            detector = cv2.FaceDetectorYN.create(
                str(detector_path), "", (320, 320),
                DETECTOR_SCORE_THRESHOLD, DETECTOR_NMS_THRESHOLD,
                DETECTOR_TOP_K)
            embedder = cv2.FaceRecognizerSF.create(str(embedder_path), "")
        except cv2.error as exc:
            raise FaceModelError(
                f"модели лиц не загрузились из {folder}: {exc}") from exc
        return cls(_YuNetDetector(detector), _SFaceEmbedder(embedder))


class _YuNetDetector:
    """Тонкая обёртка YuNet: размер входа ставится по кадру перед detect."""

    def __init__(self, net) -> None:
        self.net = net

    def detect(self, image) -> list[list[float]]:
        height, width = image.shape[:2]
        self.net.setInputSize((int(width), int(height)))
        _, faces = self.net.detect(image)
        if faces is None:
            return []
        return [list(row) for row in faces]


class _SFaceEmbedder:
    """Тонкая обёртка SFace: alignCrop 112x112 -> feature -> плоский список."""

    def __init__(self, net) -> None:
        self.net = net

    def embed(self, image, row) -> list[float]:
        aligned = self.net.alignCrop(image, row)
        return list(_flatten(self.net.feature(aligned)))


def _flatten(values) -> Iterator[float]:
    """Вложенные последовательности (feature 1x128) -> плоский поток float."""
    for value in values:
        if hasattr(value, "__iter__") and not isinstance(value, (str, bytes)):
            yield from _flatten(value)
        else:
            yield float(value)


def detect_and_embed(image_bytes: bytes, models: FaceModels,
                     max_side: int = MAX_SIDE) -> list[dict]:
    """Лица кадра, прошедшие фильтр качества: рамка, точки, score, эмбеддинг.

    image_bytes - уже прочитанные байты файла (JPEG/PNG), декодируются
    через cv2.imdecode: imread не открывает не-ASCII пути на Windows.
    EXIF-ориентация применяется до детекции, длинная сторона больше
    max_side даунскейлится, а bbox и 5 точек пересчитываются ОБРАТНО
    к пикселям исходного изображения.

    Каждая запись: {"bbox": (x, y, w, h), "landmarks": [(x, y) x5],
    "score": float, "sharpness": float, "embedding": [...]}; эмбеддинг
    L2-нормирован (косинус из Ф2 сравнивает именно такие), а резкость
    возвращается наружу: по ней (вместе с score и площадью) индексатор
    выбирает лучшее лицо трека, не считая её заново. Отказ (нет cv2, битые
    байты, модели не загружены) - исключение с причиной; пустой список -
    только «модели отработали и лиц, прошедших фильтр, нет».
    """
    if max_side < 1:
        raise ValueError(f"max_side должен быть >= 1: {max_side}")
    if models is None or getattr(models, "detector", None) is None \
            or getattr(models, "embedder", None) is None:
        raise FaceModelError("модели лиц не загружены: сначала FaceModels.load()")
    image = _decode_image(image_bytes)
    height, width = image.shape[:2]
    if width < 1 or height < 1:
        raise FaceError("пустое изображение: детектировать нечего")
    new_width, new_height = _fit_size(width, height, max_side)
    if (new_width, new_height) == (width, height):
        work = image
    else:
        work = _resize_image(image, new_width, new_height)
    # Обратный масштаб - по фактическим (округлённым) размерам, иначе bbox
    # уезжал бы на доли пикселя от округления.
    back_x = width / new_width
    back_y = height / new_height
    found: list[dict] = []
    for row in models.detector.detect(work):
        detection = _parse_detection(row)
        bbox = detection["bbox"]
        # Резкость считается один раз: она и фильтр, и множитель качества
        # при выборе лучшего лица трека (см. faces_index.face_quality).
        sharpness = _sharpness(work, bbox)
        if not _quality_ok(bbox, detection["score"],
                           sharpness, new_width, new_height):
            continue
        embedding = l2_normalize(models.embedder.embed(work, row))
        found.append({
            "bbox": _rescale_bbox(bbox, back_x, back_y),
            "landmarks": _rescale_points(detection["landmarks"],
                                         back_x, back_y),
            "score": detection["score"],
            "sharpness": sharpness,
            "embedding": embedding,
        })
    return found


def _parse_detection(row) -> dict:
    """Строка YuNet -> рамка, 5 точек и score (формат модели, не наш)."""
    values = [float(value) for value in row]
    if len(values) < 15:
        raise FaceError(
            f"детектор вернул {len(values)} чисел вместо >= 15 "
            "(x, y, w, h + 5 точек + score)")
    return {
        "bbox": (values[0], values[1], values[2], values[3]),
        "landmarks": [(values[4 + index * 2], values[5 + index * 2])
                      for index in range(5)],
        "score": values[14],
    }


def _quality_ok(bbox: Sequence[float], score: float, sharpness: float,
                width: int, height: int) -> bool:
    """Годится ли лицо для эмбеддинга: score, сторона, резкость, край кадра.

    Проверки идут в координатах рабочего (возможно, уменьшенного) кадра -
    того, что реально видела модель. Все пороги - константы модуля.
    """
    x, y, w, h = bbox
    if w <= 0 or h <= 0:
        return False
    if score < MIN_FACE_SCORE:
        return False
    if min(w, h) < MIN_FACE_SIDE:
        return False
    if sharpness < MIN_FACE_SHARPNESS:
        return False
    return (x >= EDGE_MARGIN and y >= EDGE_MARGIN
            and x + w <= width - EDGE_MARGIN
            and y + h <= height - EDGE_MARGIN)


def _fit_size(width: int, height: int, max_side: int) -> tuple[int, int]:
    """Размер для детекции: длинная сторона <= max_side, пропорции те же."""
    longest = max(width, height)
    if longest <= max_side:
        return width, height
    scale = max_side / longest
    return max(1, round(width * scale)), max(1, round(height * scale))


def _rescale_bbox(bbox: Sequence[float], scale_x: float,
                  scale_y: float) -> tuple[int, int, int, int]:
    """Рамка рабочего кадра -> пиксели исходного (целые: это bbox для БД)."""
    x, y, w, h = bbox
    return (round(x * scale_x), round(y * scale_y),
            round(w * scale_x), round(h * scale_y))


def _rescale_points(points: Iterable[Sequence[float]], scale_x: float,
                    scale_y: float) -> list[tuple[float, float]]:
    """5 точек рабочего кадра -> исходный, с десятыми (точность важна)."""
    return [(round(px * scale_x, 1), round(py * scale_y, 1))
            for px, py in points]


# ---------------------------------------------------------------------- #
#  Декодирование: imdecode, EXIF-ориентация, даунскейл
# ---------------------------------------------------------------------- #

def _decode_image(data: bytes):
    """Байты файла -> BGR-кадр, повёрнутый по EXIF-ориентации.

    cv2.imdecode, а не imread: вызывающий уже прочитал файл, а путь на
    Windows бывает не-ASCII (imread его молча не открывает).
    """
    cv2 = _import_cv2()
    flags = cv2.IMREAD_COLOR | getattr(cv2, "IMREAD_IGNORE_ORIENTATION", 0)
    try:
        image = cv2.imdecode(data, flags)
    except TypeError as exc:
        # Старые сборки OpenCV хотят ndarray. numpy уже загружен вместе
        # с cv2, поэтому берём его из sys.modules, а не импортируем:
        # модуль не тянет лишних зависимостей.
        numpy = sys.modules.get("numpy")
        if numpy is None:
            raise FaceError(
                "cv2.imdecode не принял байты, а numpy нет: обновите OpenCV"
            ) from exc
        image = cv2.imdecode(numpy.frombuffer(data, numpy.uint8), flags)
    if image is None:
        raise FaceError(
            "изображение не декодировано: это не JPEG/PNG или байты битые")
    return _apply_orientation(cv2, image, _exif_orientation(data))


def _resize_image(image, width: int, height: int):
    """Даунскейл кадра (INTER_AREA: для уменьшения он даёт меньше муара)."""
    cv2 = _import_cv2()
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)


def _sharpness(image, bbox: Sequence[float]) -> float:
    """Дисперсия Лапласиана по серой рамке: размытое лицо даёт мало."""
    cv2 = _import_cv2()
    height, width = image.shape[:2]
    x, y, w, h = (int(round(value)) for value in bbox)
    x, y = max(0, x), max(0, y)
    w, h = min(w, width - x), min(h, height - y)
    if w < 3 or h < 3:
        return 0.0
    crop = image[y:y + h, x:x + w]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


_EXIF_ORIENTATION_TAG = 0x0112


def _exif_orientation(data: bytes) -> int:
    """EXIF Orientation JPEG-байтов (1, если тега нет или он битый).

    Разбирается только APP1-заголовок до начала сжатых данных: полный
    EXIF-парсер не нужен, а PIL в проекте нет.
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return 1
    offset = 2
    while offset + 1 < len(data):
        if data[offset] != 0xFF:
            return 1
        while offset + 1 < len(data) and data[offset + 1] == 0xFF:
            offset += 1  # заполнители 0xFF перед маркером
        if offset + 1 >= len(data):
            return 1
        marker = data[offset + 1]
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:  # маркеры без длины
            offset += 2
            continue
        if marker in (0xDA, 0xD9):  # начало сжатых данных / конец JPEG
            return 1
        if offset + 4 > len(data):
            return 1
        length = int.from_bytes(data[offset + 2:offset + 4], "big")
        if length < 2 or offset + 2 + length > len(data):
            return 1
        if marker == 0xE1 and data[offset + 4:offset + 10] == b"Exif\x00\x00":
            value = _tiff_orientation(data[offset + 10:offset + 2 + length])
            return value if value in range(1, 9) else 1
        offset += 2 + length
    return 1


def _tiff_orientation(tiff: bytes) -> int | None:
    """Orientation из TIFF-блока EXIF (II/MM, IFD0); None - тега нет/битый."""
    if len(tiff) < 8:
        return None
    if tiff[:2] == b"II":
        order = "little"
    elif tiff[:2] == b"MM":
        order = "big"
    else:
        return None
    if int.from_bytes(tiff[2:4], order) != 42:
        return None
    offset = int.from_bytes(tiff[4:8], order)
    if offset + 2 > len(tiff):
        return None
    count = int.from_bytes(tiff[offset:offset + 2], order)
    position = offset + 2
    for _ in range(count):
        if position + 12 > len(tiff):
            return None
        tag = int.from_bytes(tiff[position:position + 2], order)
        kind = int.from_bytes(tiff[position + 2:position + 4], order)
        number = int.from_bytes(tiff[position + 4:position + 8], order)
        if tag == _EXIF_ORIENTATION_TAG and kind == 3 and number >= 1:
            return int.from_bytes(tiff[position + 8:position + 10], order)
        position += 12
    return None


def _apply_orientation(cv2, image, orientation: int):
    """Повернуть/отразить кадр так, как его должен видеть человек (EXIF 1-8)."""
    if orientation == 2:
        return cv2.flip(image, 1)
    if orientation == 3:
        return cv2.rotate(image, cv2.ROTATE_180)
    if orientation == 4:
        return cv2.flip(image, 0)
    if orientation == 5:
        return cv2.transpose(image)
    if orientation == 6:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if orientation == 7:
        return cv2.flip(cv2.transpose(image), -1)
    if orientation == 8:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


# ---------------------------------------------------------------------- #
#  Кроп-кэш профиля: 112x112, LRU-потолок, GC осиротевших
# ---------------------------------------------------------------------- #

def crops_dir() -> Path:
    """Папка кэша кропов лиц в профиле (%LOCALAPPDATA%\\Omnistash\\face-crops)."""
    return profile_dir() / CROPS_DIR_NAME


def crop_to_cache(image, bbox: Sequence[float], cache_dir: str | Path,
                  lru_bytes: int) -> str:
    """112x112-кроп лица -> файл кэша профиля; возвращает путь.

    Кэш адресуется содержимым (sha1 кропа): повтор того же лица не пишет
    второй файл. Потолок lru_bytes вытесняет давно не использованные
    кропы, а осиротевшие файлы (не из индекса: обрыв записи, ручная
    чистка) убираются при каждом обращении. Сеть не нужна: только чтение
    локального кадра и запись в папку профиля.

    Ошибки записи/индекса - CropCacheError с путём и причиной; чужой
    сбой не выдаётся за «закэшировано».
    """
    if lru_bytes < 1:
        raise ValueError(f"lru_bytes должен быть >= 1: {lru_bytes}")
    crop = _crop_112(image, bbox)
    blob = _encode_crop(crop)
    return _store_crop(Path(cache_dir), blob, lru_bytes)


def crop_frame_to_cache(image_bytes: bytes, bbox: Sequence[float],
                        cache_dir: str | Path, lru_bytes: int) -> str:
    """Кадр (байты) -> кроп лица в кэше: декодирование и запись.

    Мост индексатора к кэшу: кадр уже прочитан как байты, а кэш кропов
    работает с пикселями. Ошибки декодирования и записи - FaceError.
    """
    return crop_to_cache(_decode_image(image_bytes), bbox, cache_dir,
                         lru_bytes)


def remove_cached_crops(paths: Iterable[str | Path],
                        cache_dir: str | Path) -> int:
    """Удалить кропы, лежащие ТОЛЬКО внутри папки кэша; вернуть число.

    Путь из базы - не приглашение удалить что угодно: файл вне папки
    кэша (чужая папка, профиль, медиатека) остаётся нетронутым. Ошибка
    удаления одного файла не валит остальные: вернувшееся число - факт.
    """
    root = Path(cache_dir).resolve()
    removed = 0
    for value in paths:
        try:
            path = Path(value).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            path.unlink()
        except OSError:
            continue
        removed += 1
    return removed


def _crop_112(image, bbox: Sequence[float]):
    """Рамка -> квадрат 112x112 (вход SFace); cv2 нужен только здесь."""
    cv2 = _import_cv2()
    height, width = image.shape[:2]
    if width < 1 or height < 1:
        raise FaceError("пустое изображение: кропа нет")
    x, y, w, h = (int(round(value)) for value in bbox)
    x = max(0, min(x, width - 1))
    y = max(0, min(y, height - 1))
    w = max(1, min(w, width - x))
    h = max(1, min(h, height - y))
    return cv2.resize(image[y:y + h, x:x + w], (CROP_SIDE, CROP_SIDE),
                      interpolation=cv2.INTER_AREA)


def _encode_crop(crop) -> bytes:
    """112x112-кроп -> JPEG-байты (компактно: в профиле тысячи лиц)."""
    cv2 = _import_cv2()
    ok, buffer = cv2.imencode(
        ".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), CROP_JPEG_QUALITY])
    if not ok:
        raise FaceError("кроп лица не закодирован в JPEG")
    return buffer.tobytes()


def _store_crop(folder: Path, blob: bytes, lru_bytes: int) -> str:
    """Записать кроп, обновить LRU и индекс, убрать осиротевшие файлы."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CropCacheError(
            f"папка кэша кропов не создана: {folder}: {exc}") from exc
    name = hashlib.sha1(blob).hexdigest()[:20] + CROP_SUFFIX
    target = folder / name
    index = _load_crop_index(folder)
    if not target.is_file():
        _write_crop(target, blob)
    try:
        os.utime(target, None)  # свежесть для LRU; сбой не валит запись
    except OSError:
        pass
    index[name] = len(blob)
    _evict_crops(folder, index, lru_bytes, keep=name)
    _collect_orphan_crops(folder, index)
    _save_crop_index(folder, index)
    return str(target)


def _write_crop(target: Path, blob: bytes) -> None:
    """Кроп на диск атомарно: tmp рядом -> replace (читатель не увидит половину)."""
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_bytes(blob)
        os.replace(tmp, target)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise CropCacheError(f"кроп не записан: {target}: {exc}") from exc


def _load_crop_index(folder: Path) -> dict[str, int]:
    """Индекс кэша; битый индекс не повод удалять кэш - пересобираем по диску."""
    path = folder / CROP_INDEX
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return _rebuild_crop_index(folder)
    if not isinstance(raw, dict):
        return _rebuild_crop_index(folder)
    index: dict[str, int] = {}
    for name, size in raw.items():
        # Только имена наших кропов: запись с разделителем пути из битого
        # индекса не должна указывать за пределы папки кэша.
        if (isinstance(name, str) and name.endswith(CROP_SUFFIX)
                and "/" not in name and "\\" not in name
                and isinstance(size, int) and size >= 0):
            index[name] = size
    return index


def _rebuild_crop_index(folder: Path) -> dict[str, int]:
    """Индекс из самих файлов (после битого index.json ничего не теряем)."""
    index: dict[str, int] = {}
    for path in folder.glob(f"*{CROP_SUFFIX}"):
        try:
            index[path.name] = path.stat().st_size
        except OSError:
            continue
    return index


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _evict_crops(folder: Path, index: dict[str, int], lru_bytes: int,
                 keep: str) -> None:
    """Вытеснить самые давние кропы, пока сумма не влезет в потолок.

    keep (только что записанный) не вытесняется никогда: иначе один кроп
    больше потолка исчезал бы сразу после записи и кэш не работал бы.
    Удаление best-effort: занятый файл останется, но из индекса уйдёт и
    следующим GC будет назван осиротевшим.
    """
    total = sum(index.values())
    if total <= lru_bytes:
        return
    for name in sorted(index, key=lambda item: _mtime(folder / item)):
        if total <= lru_bytes:
            break
        if name == keep:
            continue
        total -= index.pop(name)
        try:
            (folder / name).unlink()
        except OSError:
            pass


def _collect_orphan_crops(folder: Path, index: dict[str, int]) -> None:
    """Убрать файлы не из индекса и записи индекса без файлов.

    Осиротевший файл - обрыв записи (остался .tmp), кроп, чью строку уже
    удалили, или мусор после ручной чистки. Обратное тоже чинится: запись
    индекса, у которой файла нет, только раздувала бы LRU.
    """
    for name in list(index):
        if not (folder / name).is_file():
            del index[name]
    # Список материализован: удалять файлы во время обхода каталога
    # на Windows небезопасно.
    for path in list(folder.iterdir()):
        if path.name == CROP_INDEX or path.name in index:
            continue
        if path.is_dir():
            continue  # чужие папки не трогаем
        try:
            path.unlink()
        except OSError:
            pass


def _save_crop_index(folder: Path, index: dict[str, int]) -> None:
    """Индекс атомарно; сбой записи назван, а не проглочен."""
    path = folder / CROP_INDEX
    tmp = folder / (CROP_INDEX + ".tmp")
    try:
        tmp.write_text(json.dumps(index, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise CropCacheError(
            f"индекс кэша кропов не записан: {path}: {exc}") from exc
