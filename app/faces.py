"""Чистое ядро распознавания лиц (Ф2): векторы, кластеры, привязка.

Модуль не знает ни про модели, ни про UI, ни про сеть: на вход идут
эмбеддинги (последовательности float), на выход - числа, метки и BLOB.
Поэтому его проверяют на синтетике, а используют из сканера, DBSCAN-
кластеризатора и сервиса персон.

numpy здесь не обязателен (в requirements его нет). Вся математика идёт
через маленькие внутренние примитивы `_normalized_rows`, `_dot` и
`_iter_blocks`: если numpy появится, заменяются только они, а публичный
API модуля остаётся прежним.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Iterable, Iterator, Sequence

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
