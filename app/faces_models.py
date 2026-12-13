"""Установка весов моделей лиц по кнопке (OpenCV Zoo: YuNet и SFace).

Почему кнопка, а не установщик: веса - крупные бинарные файлы (SFace около
37 МиБ), и проект их не поставляет. Человек скачивает их сам явным
действием, как ffmpeg: мы честно говорим, что и откуда качаем, и кладём
файлы в профиль (%LOCALAPPDATA%\\Omnistash\\face-models), где их читает
app/faces.py. Удаление папки удаляет модели.

Формат источника (проверен фактически 2026-12-13): файлы OpenCV Zoo лежат
в Git LFS. raw.githubusercontent.com отдаёт текстовый УКАЗАТЕЛЬ
(version/oid/size), а не веса, поэтому установщик качает media-URL
(media.githubusercontent.com) - он отдаёт настоящие байты. И то, и другое -
один upstream; указатель - не ошибка сети, а свойство хранения.

Пины (размер и sha256) получены фактическим скачиванием файлов
2026-12-13 и сверены с oid из LFS-указателя. Установка не верит источнику:
скачанное сверяется с пином по размеру и хешу, и только потом папка
подменяется целиком. Сеть в этом модуле - единственное место лицевого
домена, где она разрешена (страж tests/test_faces_api.py).
"""

from __future__ import annotations

import errno
import hashlib
import http.client
import os
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .faces import DETECTOR_MODEL, EMBEDDER_MODEL, MODELS_DIR_NAME
from .paths import profile_dir

USER_AGENT = "Omnistash (face-models installer)"
CHUNK = 1 << 16
ATTEMPTS = 3          # попыток на файл: сеть бывает нестабильной
RETRY_DELAY = 2.0     # пауза перед повтором, растёт: 2, 4 с
# Запас сверх суммы файлов: staging пишется рядом, старая папка живёт до
# подмены - проверяем место честно, а не ловим ENOSPC на середине.
DISK_MARGIN = 8 * 1024 * 1024

# Манифест моделей: имя файла, компонент, лицензия, upstream и ПИН.
# URL - media-адрес Git LFS (см. шапку): raw отдаёт указатель, а не веса.
MODELS: tuple[dict, ...] = (
    {
        "name": DETECTOR_MODEL,
        "component": "OpenCV Zoo YuNet",
        "license": "MIT",
        "url": ("https://media.githubusercontent.com/media/opencv/opencv_zoo/"
                "main/models/face_detection_yunet/"
                "face_detection_yunet_2023mar.onnx"),
        "page": ("https://github.com/opencv/opencv_zoo/tree/main/models/"
                 "face_detection_yunet"),
        "size": 232589,
        "sha256": ("8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f428"
                   "0604804ed2552fa4"),
    },
    {
        "name": EMBEDDER_MODEL,
        "component": "OpenCV Zoo SFace",
        "license": "Apache-2.0",
        "url": ("https://media.githubusercontent.com/media/opencv/opencv_zoo/"
                "main/models/face_recognition_sface/"
                "face_recognition_sface_2021dec.onnx"),
        "page": ("https://github.com/opencv/opencv_zoo/tree/main/models/"
                 "face_recognition_sface"),
        "size": 38696353,
        "sha256": ("0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829"
                   "e83484087c34e79"),
    },
)


class FaceModelsError(Exception):
    """Модели не установлены по названной причине (сеть, пин, место)."""


class InstallCancelled(Exception):
    """Пользователь нажал «Стоп»: не ошибка, просто отмена."""


def models_dir() -> Path:
    """%LOCALAPPDATA%\\Omnistash\\face-models - та же папка, что у app/faces.py."""
    return profile_dir() / MODELS_DIR_NAME


def total_bytes() -> int:
    """Сколько всего качается по манифесту (для прогресса и проверки места)."""
    return sum(int(item["size"]) for item in MODELS)


_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_HASH_CACHE_MAX = 64


def _sha256_file(path: Path) -> str:
    """sha256 файла с кэшем по (путь, размер, mtime).

    faces_status опрашивается часто, а хеширование 37 МиБ на каждый тик
    было бы расточительным: файл, не изменившийся по размеру и времени,
    переспрашивать незачем. Кэш сбрасывается clear_hash_cache().
    """
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    cached = _HASH_CACHE.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    if len(_HASH_CACHE) >= _HASH_CACHE_MAX:
        _HASH_CACHE.clear()
    _HASH_CACHE[key] = value
    return value


def clear_hash_cache() -> None:
    """Забыть посчитанные хеши (тесты; ручная подмена файлов мимо нас)."""
    _HASH_CACHE.clear()


def file_problems(folder: str | Path) -> list[str]:
    """Что не так с файлами манифеста в папке: нет, размер, sha256 - словами."""
    folder = Path(folder)
    problems: list[str] = []
    for item in MODELS:
        path = folder / str(item["name"])
        if not path.is_file():
            problems.append(f"{item['name']}: файла нет")
            continue
        size = path.stat().st_size
        if size != int(item["size"]):
            problems.append(
                f"{item['name']}: размер {size}, нужно {item['size']}")
            continue
        digest = _sha256_file(path)
        if digest != item["sha256"]:
            problems.append(
                f"{item['name']}: sha256 {digest}, нужно {item['sha256']}")
    return problems


def missing_files(folder: str | Path) -> list[Path]:
    """Пути файлов, которых нет или которые не сходятся с пином (пусто - все есть).

    Один источник правды для faces_status, faces_enable и faces_index_start:
    «файл лежит» - не то же, что «это нужные веса»; недокачанный файл с тем
    же именем не должен выглядеть установленным.
    """
    folder = Path(folder)
    missing: list[Path] = []
    for item in MODELS:
        path = folder / str(item["name"])
        if not path.is_file():
            missing.append(path)
        elif (path.stat().st_size != int(item["size"])
              or _sha256_file(path) != item["sha256"]):
            missing.append(path)
    return missing


def model_present(folder: str | Path | None = None) -> bool:
    """Все файлы манифеста на месте и с верными хешами.

    Папка по умолчанию - папка моделей профиля.
    """
    return not missing_files(models_dir() if folder is None else folder)


# Сетевой шов: тесты подменяют _open, не трогая сеть.
def _open(request, timeout=120):
    return urllib.request.urlopen(request, timeout=timeout)


def _check_space(dest: Path) -> None:
    """Места хватит на staging и подмену? Нет - отказ с числами."""
    free = shutil.disk_usage(dest).free
    need = total_bytes() + DISK_MARGIN
    if free < need:
        raise FaceModelsError(
            f"не хватает места для моделей лиц: нужно {need} байт, "
            f"свободно {free} в {dest}")


def _lfs_pointer(path: Path) -> bool:
    """Скачанное - Git LFS-указатель, а не веса (источник отдал текст)."""
    with open(path, "rb") as handle:
        head = handle.read(64)
    return head.startswith(b"version https://git-lfs.github.com/spec/v1")


def _download(item: dict, target: Path, progress, done_before: int,
              stop) -> None:
    """Скачать один файл манифеста в target, сверяя размер и sha256 на лету."""
    request = urllib.request.Request(str(item["url"]),
                                     headers={"User-Agent": USER_AGENT})
    expected = int(item["size"])
    total = total_bytes()
    with _open(request) as resp:
        declared = resp.headers.get("Content-Length")
        if declared is not None and int(declared) != expected:
            raise FaceModelsError(
                f"{item['name']}: источник отдал {declared} байт, пин "
                f"{expected} - файл на upstream изменился")
        digest = hashlib.sha256()
        received = 0
        try:
            with open(target, "wb") as handle:
                while True:
                    if stop is not None and stop.is_set():
                        raise InstallCancelled("остановлено пользователем")
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    if progress and total:
                        progress("download",
                                 (done_before + received) / total * 100.0)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise FaceModelsError(
                    f"места нет: диск заполнился при записи {target.name}") from exc
            raise
    if received != expected:
        hint = (" (источник отдал Git LFS-указатель, а не файл: качайте "
                "media-URL)" if _lfs_pointer(target) else "")
        raise FaceModelsError(
            f"{item['name']}: скачано {received} байт, пин {expected}{hint}")
    digest_value = digest.hexdigest()
    if digest_value != item["sha256"]:
        raise FaceModelsError(
            f"{item['name']}: sha256 не совпал (получен {digest_value}, пин "
            f"{item['sha256']}) - файл не установлен")


def _download_with_retries(item: dict, target: Path, progress, done_before: int,
                           stop, log) -> None:
    """Повторить сетевой сбой с растущей паузой; отмена ждёт в паузе."""
    last: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        if stop is not None and stop.is_set():
            raise InstallCancelled("остановлено пользователем")
        try:
            _download(item, target, progress, done_before, stop)
            return
        except InstallCancelled:
            raise
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException,
                ConnectionError) as exc:
            last = exc
            if log:
                log(f"{item['name']}: попытка {attempt} из {ATTEMPTS} "
                    f"не удалась: {exc}")
            if attempt < ATTEMPTS:
                delay = RETRY_DELAY * (2 ** (attempt - 1))
                if stop is not None:
                    if stop.wait(delay):
                        raise InstallCancelled(
                            "остановлено пользователем") from exc
                else:
                    time.sleep(delay)
    raise FaceModelsError(
        f"сеть недоступна: не удалось скачать {item['name']} "
        f"({item['url']}): {last}") from last


def _swap_in(staging: Path, dest: Path) -> None:
    """Подменить папку моделей целиком, не оставляя половины набора.

    Windows не заменяет непустую папку одним вызовом, поэтому старая уходит
    в backup, новая встаёт на её место, backup удаляется. В любой момент на
    диске либо полный старый набор, либо полный новый (staging уже сверен с
    пинами); при сбое второго шага старая папка возвращается.
    """
    backup = dest.with_name(dest.name + ".old")
    shutil.rmtree(backup, ignore_errors=True)
    if dest.exists():
        os.replace(dest, backup)
    try:
        os.replace(staging, dest)
    except OSError:
        if backup.exists() and not dest.exists():
            os.replace(backup, dest)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def install(*, progress=None, log=None, stop=None) -> Path:
    """Скачать и поставить веса в models_dir(). Возвращает папку моделей.

    progress(phase, pct) - фазы: download / verify / done;
    log(msg)            - строки в журнал окна;
    stop                - threading.Event: установлен -> InstallCancelled.

    Идемпотентно: уже стоят с верными хешами - сразу возвращаем папку, в
    сеть не ходим. Сбой (сеть, пин, место) оставляет прежнее состояние:
    недокачанное живёт в staging и удаляется в finally.
    """
    dest = models_dir()
    if model_present(dest):
        if progress:
            progress("done", 100.0)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    _check_space(dest.parent)
    staging = Path(tempfile.mkdtemp(prefix="face-models-", dir=dest.parent))
    try:
        done_before = 0
        for item in MODELS:
            if stop is not None and stop.is_set():
                raise InstallCancelled("остановлено пользователем")
            if log:
                log(f"Скачиваю {item['name']}: {item['component']} "
                    f"({item['license']})…")
            if progress:
                progress("download", done_before / total_bytes() * 100.0)
            target = staging / str(item["name"])
            _download_with_retries(item, target, progress, done_before,
                                   stop, log)
            done_before += int(item["size"])
        if progress:
            progress("verify", 100.0)
        problems = file_problems(staging)
        if problems:
            raise FaceModelsError(
                "скачанное не сходится с манифестом: " + "; ".join(problems))
        _swap_in(staging, dest)
        clear_hash_cache()
        if log:
            log(f"Модели лиц установлены: {dest}")
        if progress:
            progress("done", 100.0)
        return dest
    finally:
        shutil.rmtree(staging, ignore_errors=True)
