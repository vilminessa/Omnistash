"""Загрузка видео: обёртка над yt-dlp для очереди.

Что здесь решается за кадром:
  * ffmpeg ищется по цепочке: PATH -> `bin/` рядом с программой ->
    `%LOCALAPPDATA%\\Omnistash\\bin` -> `%LOCALAPPDATA%\\Synfronia\\bin`
    (тот же инструмент уже скачан соседним проектом, второй раз не тащим);
    без ffmpeg берём готовый (несклейный) поток и говорим об этом честно;
  * качество из настроек - это ограничение по высоте, а не «лучшее из
    доступного»: «Высокое» не должно тянуть 4К ради 1080p экрана;
  * отмена - исключение DownloadCancelled прямо из хука прогресса:
    yt-dlp останавливается, оставляет `.part` и докачка потом продолжится;
  * итоговый путь читается из requested_downloads[].filepath - поле
    info["filepath"] возвращается пустым, если не было постпроцессоров;
  * посты Kemono-семейства идут не через yt-dlp: адаптер app/sources.py уже
    отдал метаданные и URL файлов, а медиахост отдаёт обычные файлы - их
    качаем сами (Range-докачка в .part, повторы с backoff, <=1 rps).
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import yt_dlp
from yt_dlp.postprocessor.ffmpeg import (FFmpegMetadataPP, FFmpegPostProcessor,
                                         FFmpegPostProcessorError)
from yt_dlp.postprocessor.metadataparser import MetadataParserPP

try:
    # yt-dlp 2025+ вынес встроение обложки в отдельный модуль.
    from yt_dlp.postprocessor.embedthumbnail import EmbedThumbnailPP
except ImportError:  # старые версии прятали PP в ffmpeg.py
    from yt_dlp.postprocessor.ffmpeg import \
        FFmpegEmbedThumbnailPP as EmbedThumbnailPP

from . import aggregate, bypass, google_auth, metadata, sources
from .indexer import SIDECAR_SUFFIX, build_sidecar, file_hash
from .paths import base_dir
from .util import sanitize_name

# Ограничение по высоте: качество -> максимальная высота (None = без предела).
HEIGHT_LIMIT = {"best": None, "high": 1080, "mid": 720, "low": 480}
SUB_LANGS = {"none": [], "ru": ["ru.*"], "en": ["en.*"], "all": ["all"]}

# Query-мусор в строковых метаданных: generic-извлечение тянет хвост
# CDN-параметров («generic video #?srcIp=1.2.3.4&pr=40&expires=…»), путь из
# шаблона разрастается за MAX_PATH (260) и Windows отдаёт Errno 22 даже на
# валидных именах. Чистим на стадии pre_process - ДО подстановки в шаблон
# (работа эквивалентна --replace-in-metadata). Режем от «#?»/«?» с word=
# сразу после: легитимные «Почему так?» и «#теги» без «=» не затрагиваются.
_JUNK_TAIL_RE = r"(?s)(?:^|\s)#?[?#][\w.-]{1,40}=[\s\S]*$"
_JUNK_FIELDS = ("title", "channel", "uploader", "creator")
# id в ИМЕНИ файла ограничиваем (в БД уходит полный): мусорные id
# generic-извлечения - это query целиком, сотни символов. Настоящие id
# (yt - 11 знаков, vk - ~20, twitch - до 32) в лимит не попадают.
_ID_FIELD_LIMIT = 60

# Перекодировка в HEVC: кодировщик -> аргументы ffmpeg. Порядок ключей =
# порядок вариантов в настройке; GPU-кодировщики при неудаче падают на
# libx265 (см. TranscodePP), потому что отсутствие драйвера - не ошибка
# пользователя.
TRANSCODERS: dict[str, dict] = {
    "libx265": {
        "label": "HEVC (x265, программный)",
        "vcodec": "libx265",
        "tag": "hvc1",
        "args": ["-preset", "medium", "-crf", "23"],
    },
    "nvenc": {
        "label": "NVIDIA NVENC (H.265)",
        "vcodec": "hevc_nvenc",
        "tag": "hvc1",
        "args": ["-preset", "p5", "-cq", "23"],
    },
    "amf": {
        "label": "AMD AMF (H.265)",
        "vcodec": "hevc_amf",
        "tag": "hvc1",
        "args": ["-quality", "quality", "-rc", "cqp",
                 "-qp_i", "23", "-qp_p", "23"],
    },
    "qsv": {
        "label": "Intel Quick Sync (H.265)",
        "vcodec": "hevc_qsv",
        "tag": "hvc1",
        "args": ["-preset", "medium", "-global_quality", "23"],
    },
}

# Ключ настройки -> имя кодировщика в выводе `ffmpeg -encoders`.
ENCODER_NAMES = {"libx265": "libx265", "nvenc": "hevc_nvenc",
                 "amf": "hevc_amf", "qsv": "hevc_qsv"}


class DownloadCancelled(Exception):
    """Пользователь остановил очередь: не ошибка, файл остаётся к докачке."""


def find_ffmpeg() -> str | None:
    """Путь к ffmpeg: PATH, потом папка программы, потом профиль, потом сосед."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    # base_dir() в заморозке - папка самой exe: по __file__ здесь был бы
    # временный _MEIPASS, который живёт ровно один запуск.
    profile = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [
        base_dir() / "bin" / "ffmpeg.exe",
        profile / "Omnistash" / "bin" / "ffmpeg.exe",
        profile / "Synfronia" / "bin" / "ffmpeg.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


# Кэш пробы кодировщиков: ключ = путь + mtime (переустановили ffmpeg ->
# mtime другой -> проба заново). Свежий stat дешевле сабпроцесса на каждый
# тик опроса окна.
_ENCODER_CACHE: dict[str, list[str]] = {}


def available_transcoders(ffmpeg: str | None = None) -> list[str]:
    """Ключи кодировщиков, реально имеющихся в этой сборке ffmpeg.

    Нужно честно: сборка из PATH может быть старой или LGPL - без x265,
    а настройка обязана показать, что именно недоступно, вместо молчаливого
    пропуска. Пусто, если ffmpeg нет или не запустился.
    """
    ffmpeg = ffmpeg or find_ffmpeg()
    if not ffmpeg:
        return []
    try:
        key = f"{ffmpeg}|{os.path.getmtime(ffmpeg)}"
    except OSError:
        return []
    cached = _ENCODER_CACHE.get(key)
    if cached is not None:
        return list(cached)
    try:
        proc = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                               "-encoders"], capture_output=True, text=True,
                              timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    output = proc.stdout or ""
    result = [key_name for key_name, name in ENCODER_NAMES.items()
              if re.search(rf"\b{re.escape(name)}\b", output)]
    _ENCODER_CACHE[key] = result
    return list(result)


def _rename_siblings(src: str, dst: str) -> None:
    """Переименовать файлы, лежащие под старым stem, вслед за видео.

    Обложка (video.webp), субтитры (video.ru.vtt) и сайдкар идут под тем же
    именем, что и исходник: после `video -> video [HEVC]` поиск обложки по
    новому stem их бы не нашёл, и индекс остался бы без картинки.
    """
    src_path, dst_path = Path(src), Path(dst)
    prefix = src_path.stem + "."
    try:
        entries = list(src_path.parent.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry == src_path or not entry.name.startswith(prefix):
            continue
        tail = entry.name[len(src_path.stem):]      # ".ru.vtt", ".webp", ...
        try:
            entry.rename(dst_path.with_name(dst_path.stem + tail))
        except OSError:
            pass                                     # занятый сосед - не критично


class TranscodePP(FFmpegPostProcessor):
    """Перекодирует скачанное в HEVC: `video.mp4` -> `video [HEVC].mp4`.

    Правила, ради которых написан отдельный класс:
      * оригинал удаляется ТОЛЬКО после успешной перекодировки - в папке
        не должно остаться двух копий, но и без файла не должно остаться;
      * временный файл чистится в любом исходе;
      * выбранный GPU-кодировщик при неудаче (нет драйвера/железа)
        откатывается на libx265 - это не ошибка пользователя;
      * пути в info (включая requested_downloads) переписываются на новый
        файл: очередь записывает в индекс именно то, что осталось на диске;
      * соседи по stem (обложка, субтитры, сайдкар) переименовываются
        следом - иначе индекс не найдёт обложку.
    """

    def __init__(self, downloader=None, encoder: str = "libx265"):
        super().__init__(downloader)
        self._encoder = encoder if encoder in TRANSCODERS else "libx265"

    @staticmethod
    def _output_name(filename: str) -> str:
        stem, ext = os.path.splitext(filename)
        if stem.endswith(" [HEVC]"):
            return filename
        return f"{stem} [HEVC]{ext or '.mp4'}"

    @FFmpegPostProcessor._restrict_to(images=False)
    def run(self, info):
        filename = info.get("filepath") or info.get("_filename")
        if not filename or str(info.get("ext") or "").lower() != "mp4":
            # Перекодируем только mp4: остальное (webm-обложки, субтитры)
            # сюда и не должно попадать.
            return [], info
        out_path = self._output_name(filename)
        if os.path.abspath(out_path) == os.path.abspath(filename):
            return [], info
        temp = f"{out_path}.tmp.mp4"

        order = ([self._encoder] if self._encoder == "libx265"
                 else [self._encoder, "libx265"])
        for enc in order:
            cfg = TRANSCODERS[enc]
            options = (["-map", "0:v:0", "-map", "0:a?", "-map", "0:s?",
                        "-c:v", cfg["vcodec"], "-tag:v", cfg["tag"],
                        *cfg["args"], "-c:a", "copy", "-c:s", "copy"])
            if os.path.exists(temp):
                try:
                    os.remove(temp)
                except OSError:
                    pass
            try:
                self.run_ffmpeg(filename, temp, options)
            except FFmpegPostProcessorError as exc:
                self.to_screen(f"перекодировка {cfg['vcodec']} не удалась: "
                               f"{str(exc)[:160]}")
                continue
            if not os.path.exists(temp):
                self.to_screen(f"{cfg['vcodec']}: ffmpeg не создал файл")
                continue
            os.replace(temp, out_path)
            _rename_siblings(filename, out_path)
            # yt-dlp смотрит обложку по info['thumbnails']: если путь не
            # переписать, встроение после перекодировки (стадия after_move)
            # файл не найдёт и оставит обложку отдельным файлом.
            old_stem = Path(filename).stem
            new_stem = Path(out_path).stem
            new_dir = os.path.dirname(out_path)
            for thumb in info.get("thumbnails") or []:
                if not isinstance(thumb, dict):
                    continue
                fp = thumb.get("filepath")
                base = os.path.basename(fp) if fp else ""
                if base.startswith(old_stem + "."):
                    thumb["filepath"] = os.path.join(
                        new_dir, new_stem + base[len(old_stem):])
            try:
                os.remove(filename)
            except OSError:
                pass
            info["filepath"] = out_path
            info["_filename"] = out_path
            for item in info.get("requested_downloads") or []:
                if isinstance(item, dict) and item.get("filepath") == filename:
                    item["filepath"] = out_path
                    item["_filename"] = out_path
            return [], info

        # Ни один кодировщик не поднялся: исходник не трогаем, мусор убираем.
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass
        return [], info


def embed_mode(settings: dict) -> bool:
    """Режим «всё в видео»: обложка и метаданные внутрь mp4, метаданные
    всех видео папки - в один .omnistash.json вместо пофайловых сайдкаров.

    Ключа нет в словаре - старое поведение («файлы рядом»): прямые вызовы
    качалки со словарём из тестов или скриптов не должны молча менять
    формат библиотеки; приложение всегда получает ключ из схемы настроек
    (там по умолчанию «embed»).
    """
    return str(settings.get("sidecar_mode") or "files") == "embed"


def format_selector(settings: dict) -> str:
    """Селектор формата под качество и наличие ffmpeg."""
    limit = HEIGHT_LIMIT.get(str(settings.get("quality") or "high"), 1080)
    has_ffmpeg = bool(find_ffmpeg())
    if has_ffmpeg:
        if limit is None:
            return "bv*+ba/b"
        return f"bv*[height<={limit}]+ba/b[height<={limit}]/b"
    # Без ffmpeg склейка видео+аудио невозможна: берём готовый файл,
    # даже если он ниже запрошенного качества.
    if limit is None:
        return "b"
    return f"b[height<={limit}]/b"


def build_opts(settings: dict, dest_dir: str | Path, *, stop: threading.Event,
               on_progress=None, overwrite: bool = False) -> dict:
    """Опции yt-dlp под текущие настройки.

    overwrite=True - принудительная перезапись: так качается файл, который
    проверка целостности признала битым (иначе yt-dlp счёл бы его уже
    скачанным и пропустил).
    """
    settings = settings or {}
    template = str(settings.get("output_template")
                   or "%(title)s [%(id)s].%(ext)s")
    # Часть [%(id)s] в имени обязательна (индекс узнаёт файлы по ID-токену),
    # но её длину ограничиваем: мусорный id площадки не должен рвать путь.
    template = re.sub(r"%\(id\)s",
                      f"%(id).{_ID_FIELD_LIMIT}B", template)
    # Шаблон целиком кладётся в подпапку назначения: он сам может содержать
    # папки («%(channel)s/%(upload_date)s - …»), их создаст yt-dlp.
    outtmpl = os.path.join(str(dest_dir), template)

    def hook(delta: dict) -> None:
        if stop is not None and stop.is_set():
            # Бросок из хука - единственный надёжный способ остановить yt-dlp
            # на середине: он всплывает как DownloadCancelled.
            raise DownloadCancelled("остановлено пользователем")
        if on_progress is None:
            return
        status = delta.get("status")
        if status == "downloading":
            total = delta.get("total_bytes") or delta.get("total_bytes_estimate") or 0
            done = delta.get("downloaded_bytes") or 0
            on_progress({
                "stage": "файл",
                "percent": int(done * 100 / total) if total else 0,
                "downloaded": done,
                "total": total,
                "speed": delta.get("speed"),
                "eta": delta.get("eta"),
            })
        elif status == "finished":
            on_progress({"stage": "готово", "percent": 100,
                         "downloaded": delta.get("total_bytes") or 0,
                         "total": delta.get("total_bytes") or 0,
                         "speed": None, "eta": None})

    opts = {
        "outtmpl": outtmpl,
        "format": format_selector(settings),
        "noplaylist": True,          # очередь качает по одному, без сюрпризов
        "continuedl": True,          # .part -> докачка, а не заново
        "retries": max(int(settings.get("retries") or 0), 1),
        "fragment_retries": 3,
        "socket_timeout": 25,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,          # свой прогресс через хук, не спам в консоль
        "windowsfilenames": True,
        "ignoreerrors": False,
        "progress_hooks": [hook],
        # Чистка query-мусора в метаданных (см. _JUNK_TAIL_RE): стадия
        # pre_process в yt-dlp выполняется ДО prepare_filename, т.е. до
        # подстановки полей в имя файла.
        "postprocessors": [{
            "key": "MetadataParser",
            "actions": [
                *((MetadataParserPP.Actions.REPLACE, field, _JUNK_TAIL_RE, "")
                  for field in _JUNK_FIELDS),
            ],
            "when": "pre_process",
        }],
    }
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
        opts["merge_output_format"] = "mp4"
    else:
        # Без ffmpeg HLS-склейка не удалась бы: просим yt-dlp отдавать
        # готовый MPEG-TS-поток (приём Synfronia) - качается без склейки.
        opts["hls_use_mpegts"] = True
    if overwrite:
        opts["force_overwrites"] = True

    langs = SUB_LANGS.get(str(settings.get("subtitles") or "none"), [])
    if langs:
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = langs
        if ffmpeg:
            opts["embedsubtitles"] = True   # субтитры в файл, а не рядом

    # Обложка нужна и для встраивания в mp4 (embed-режим): yt-dlp скачивает
    # её в файл, EmbedThumbnailPP вшивает и удаляет файл после успеха.
    if settings.get("save_thumb", True) or (embed_mode(settings) and ffmpeg):
        opts["writethumbnail"] = True

    # Имитация TLS-отпечатка браузера (анти-бот: 403/410 без неё). Только
    # при установленной curl_cffi и доступной цели; без них тихо пропускаем -
    # предупреждение печатает очередь ровно один раз (как для ffmpeg).
    impersonate = impersonate_target(settings)
    if impersonate is not None:
        opts["impersonate"] = impersonate

    return opts


def _paths_after_download(info: dict) -> list[tuple[str, str]]:
    """Что реально лежит на диске: [(путь, kind)].

    info["filepath"] бывает None - надёжнее requested_downloads[].filepath.
    Для субтитров и обложки дополнительно проверяем существование: при
    встроенных в файл субтитрах yt-dlp оставляет о них запись, но сам файл
    убирает.
    """
    found: list[tuple[str, str]] = []

    for item in info.get("requested_downloads") or []:
        path = item.get("filepath")
        if path:
            found.append((path, "video"))

    video = next((p for p, kind in found if kind == "video"), None)

    subs = info.get("requested_subtitles") or {}
    if isinstance(subs, dict):
        for item in subs.values():
            path = item.get("filepath") if isinstance(item, dict) else None
            if path and os.path.exists(path):
                found.append((path, "subtitle"))

    # Обложка лежит рядом с видео с тем же stem: ищем по расширению.
    if video and info.get("thumbnail"):
        stem = str(Path(video).with_suffix(""))
        parent = Path(video).parent
        for ext in (".webp", ".jpg", ".jpeg", ".png", ".avif"):
            candidate = Path(stem + ext)
            if candidate.is_file() and candidate != Path(video):
                found.append((str(candidate), "thumbnail"))
                break

    unique, seen = [], set()
    for path, kind in found:
        if (path, kind) in seen:
            continue
        seen.add((path, kind))
        unique.append((path, kind))
    return unique


@contextlib.contextmanager
def _account_cookies(account_id):
    """Куки аккаунта источника на время одной операции (загрузка/запрос).

    Расшифровываем копию во временный файл, отдаём качалке, убираем сразу
    после: сессия на диске живёт ровно столько, сколько идёт операция.
    Если копия не расшифровалась (чужая учётка/повреждение) - работаем
    без аккаунта, а площадка сама скажет, если без входа не обойтись.
    """
    path = None
    if account_id:
        try:
            path = google_auth.temporary_cookiefile(account_id)
        except OSError:
            path = None
    try:
        yield path
    finally:
        google_auth.release_temp(path)


def download(video: dict, settings: dict, *, stop: threading.Event,
             on_progress=None, dest: str | None = None,
             overwrite: bool = False, account_id: str | None = None,
             log=None, attempt_chain: bool = False) -> dict:
    """Скачать одно видео и подготовить всё для записи в индекс.

    video - строка videos (нужны key/title/webpage_url/remote_id);
    dest - хранилище, которое выбрал человек (null здесь быть не должно:
    очередь обязана разрешить цель ДО вызова); на случай прямых вызовов
    остаётся fallback в settings.dest_dir;
    overwrite=True - перезаписать существующий файл: так качается файл,
    который проверка целостности признала битым (иначе yt-dlp счёл бы его
    уже скачанным и пропустил);
    account_id - аккаунт Google источника: его куки уходят в качалку на
    время загрузки (см. _account_cookies);
    log - журнал приложения: ход каждой дороги выкачки виден в нём (M13);
    attempt_chain=True - «попробовать другую дорогу»: забываем выигравшую
    дорогу площадки и прогоняем цепочку заново (кнопка «Повторить упавшие»).
    возвращает {"cancelled": bool, "files": [(путь, kind)], "info": {...},
    "error": str|None, "kind": str|None, "routes": [...], "tally": {...}}.
    Ничего в БД не пишет - это делает очередь.
    """
    with _account_cookies(account_id) as cookiefile:
        return _download(video, settings, stop=stop, on_progress=on_progress,
                         dest=dest, overwrite=overwrite,
                         cookiefile=cookiefile, log=log,
                         attempt_chain=attempt_chain)


_CFFI_OK: bool | None = None


def curl_cffi_available() -> bool:
    """Имитация TLS-отпечатка доступна (curl_cffi установлена).

    Результат кэшируется: проверка при каждой загрузке очереди.
    """
    global _CFFI_OK
    if _CFFI_OK is None:
        try:
            import curl_cffi  # noqa: F401
            _CFFI_OK = True
        except ImportError:
            _CFFI_OK = False
    return _CFFI_OK


_IMPERSONATE_CACHE: dict = {}


def impersonate_target(settings: dict):
    """Цель имитации браузера для yt-dlp или None (выкл/недоступна).

    yt-dlp ждёт объект ImpersonateTarget, а не строку (строка в параметре
    падает ассертом). Наличие цели у обработчика проверяется через
    YoutubeDL - публичного API у yt-dlp для этого ещё нет. Кэш: цель
    вычисляется один раз за сессию на каждое имя.
    """
    name = str(settings.get("impersonate") or "off").strip().lower()
    if not name or name == "off":
        return None
    if name in _IMPERSONATE_CACHE:
        return _IMPERSONATE_CACHE[name]
    target = None
    if curl_cffi_available():
        try:
            from yt_dlp.networking.impersonate import ImpersonateTarget
            candidate = ImpersonateTarget.from_str(name)
            probe = yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True})
            if probe._impersonate_target_available(candidate):
                target = candidate
        except Exception:  # noqa: BLE001 - любая ошибка = цель недоступна
            target = None
    _IMPERSONATE_CACHE[name] = target
    return target


def _cookie_browsers(settings: dict) -> list[str]:
    """Браузеры для куки-дороги при 410/403 (битые ABE - мимо).

    Порядок держит app/bypass.browser_order (одна правда для выкачки файла и
    для снятия метаданных): если человек уже выбрал браузер - только его (его
    куки реально есть на диске), иначе пробем по порядку. Пусто = нечем
    пробовать (вернётся исходная ошибка с подсказкой).
    """
    return bypass.browser_order(settings or {})


# ---------------------------------------------------------------------- #
#  Kemono-семейство: прямое HTTP-скачивание медиа (без yt-dlp)
# ---------------------------------------------------------------------- #
# Адаптер (app/sources.py) уже отдал метаданные поста и готовые URL файлов
# (основной file, attachments и videos конверта): yt-dlp для этих постов не
# нужен - медиахост отдаёт обычные файлы по HTTP. Политика файлов:
#   * главный медиа-файл (порядок адаптера: video -> audio -> image -> text)
#     качается всегда и становится дорожкой записи (kind='video');
#   * вложения скачиваются все (без дублей по URL) тем же конвейером и
#     ложатся в скрытую папку .attachments/<id поста>: скан не трогает
#     скрытые каталоги, поэтому вложение не станет отдельной строкой
#     библиотеки, а роль файла в индексе - 'sidecar' (единственная из
#     четырёх ролей схемы без побочных эффектов: thumbnail уходит в архив
#     обложек, subtitle отдаётся плееру, video получил бы хеш главного).
# Вежливость площадки: <=1 запроса в секунду и <=KEMONO_MAX_PARALLEL
# одновременных скачиваний (очередь однопоточная - потолок соблюдается сам).

KEMONO_MEDIA_INTERVAL = 1.0    # секунд между запросами к медиахосту (<=1 rps)
KEMONO_MAX_PARALLEL = 5        # потолок одновременных скачиваний площадки
KEMONO_CHUNK = 256 * 1024      # чтение ответа кусками
KEMONO_ATTEMPTS = 3           # попыток на файл: обрыв -> докачка с Range
KEMONO_BACKOFF = 1.0           # базовая пауза между попытками (удваивается)

_media_last_request = 0.0


def _media_pause() -> None:
    """Вежливая пауза перед запросом к медиахосту Kemono (<=1 rps)."""
    global _media_last_request
    if KEMONO_MEDIA_INTERVAL > 0:
        wait = KEMONO_MEDIA_INTERVAL - (time.monotonic() - _media_last_request)
        if wait > 0:
            time.sleep(wait)
    _media_last_request = time.monotonic()


class _MediaRetry(Exception):
    """Временный сбой файла: повтор с докачкой (обрыв, 429, 5xx)."""


class _MediaRestart(Exception):
    """Докачка невозможна (.part не тот диапазон): файл начинается заново."""


def _range_start(header) -> int | None:
    """Начало диапазона из Content-Range «bytes N-M/T»; None - нет/битый."""
    text = str(header or "")
    if not text.startswith("bytes "):
        return None
    first = text[len("bytes "):].partition("/")[0].partition("-")[0]
    try:
        return int(first)
    except ValueError:
        return None


def _fetch_once(url: str, part: Path, *, stop, on_progress) -> int:
    """Один HTTP-запрос файла с докачкой. Возвращает записанные байты.

    Докачка - Range от размера .part: сервер либо продолжает (206 и верный
    Content-Range), либо отдаёт файл целиком (200) - тогда .part начинается
    заново, чтобы не смешать чужие байты.
    """
    existing = part.stat().st_size if part.exists() else 0
    headers = dict(sources.kemono_media_headers())
    if existing:
        headers["Range"] = f"bytes={existing}-"
    request = urllib.request.Request(url, headers=headers)
    try:
        response = urllib.request.urlopen(request,
                                          timeout=sources.HTTP_TIMEOUT)
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()          # тело ошибки не читаем: не держим ответ открытым
        if code == 403:
            raise sources.FetchError(
                "Медиахост отклонил запрос (403): подождите или смените сеть "
                "- файл может быть доступен только из другой сети/страны",
                kind="blocked") from exc
        if code in (404, 410):
            raise sources.FetchError(
                "Недоступно на площадке (404): файл удалён с медиахоста",
                kind="unavailable") from exc
        if code == 416:
            # Range за пределами файла: .part не от этого файла - заново.
            raise _MediaRestart(f"медиахост не принял Range ({code})") from exc
        raise _MediaRetry(f"медиахост ответил {code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        detail = getattr(exc, "reason", exc)
        raise _MediaRetry(f"нет ответа: {detail}") from exc

    with response:
        status = int(getattr(response, "status", 200) or 200)
        if existing and status == 206:
            start = _range_start(response.headers.get("Content-Range"))
            if start != existing:
                raise _MediaRestart("медиахост отдал не тот диапазон")
        elif existing:
            existing = 0     # Range проигнорирован: пишем файл с нуля
        length = response.headers.get("Content-Length")
        total = existing + int(length) if length else None
        written = existing
        try:
            with open(part, "ab" if existing else "wb") as out:
                while True:
                    if stop is not None and stop.is_set():
                        raise DownloadCancelled("остановлено пользователем")
                    chunk = response.read(KEMONO_CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    written += len(chunk)
                    if on_progress and total:
                        on_progress({
                            "stage": "файл",
                            "percent": int(written * 100 / total),
                            "downloaded": written, "total": total,
                            "speed": None, "eta": None})
        except (http.client.HTTPException, OSError) as exc:
            raise _MediaRetry(f"обрыв: {exc}") from exc
    if total is not None and written < total:
        raise _MediaRetry("обрыв: файл не докачан")
    return written


def _download_file(url: str, final_path: Path, *, stop, on_progress,
                   overwrite: bool = False) -> dict:
    """Файл Kemono: .part + Range-докачка, повторы, атомарная замена.

    Возвращает {path, skipped, size}. skipped - файл уже лежал на диске
    (перекачивать нечего, если это не overwrite после проверки целостности).
    """
    part = final_path.with_name(final_path.name + ".part")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    if final_path.exists() and not overwrite:
        return {"path": str(final_path), "skipped": True,
                "size": final_path.stat().st_size}
    if overwrite:
        for stale in (final_path, part):
            try:
                stale.unlink()
            except OSError:
                pass
    last = "не начато"
    for attempt in range(KEMONO_ATTEMPTS):
        _media_pause()
        try:
            written = _fetch_once(url, part, stop=stop,
                                  on_progress=on_progress)
            os.replace(part, final_path)
            return {"path": str(final_path), "skipped": False,
                    "size": written}
        except _MediaRestart as exc:
            last = str(exc)
            try:
                part.unlink()       # чужой диапазон: хвост не дописываем
            except OSError:
                pass
        except _MediaRetry as exc:
            last = str(exc)
            if attempt + 1 < KEMONO_ATTEMPTS:
                time.sleep(KEMONO_BACKOFF * (2 ** attempt))
    raise sources.FetchError(
        f"Файл не скачался за {KEMONO_ATTEMPTS} попытки: {last}", kind="network")


def _kemono_targets(info: dict) -> list[tuple[dict, bool]]:
    """Файлы поста к скачиванию: [(файл, главный?)].

    Главный - по политике адаптера (video -> audio -> image -> text);
    остальные - вложения и videos конверта, без дублей по URL.
    """
    files = [item for item in (info.get("files") or [])
             if isinstance(item, dict) and item.get("url")]
    if not files:
        return []
    primary = sources.kemono_primary(files)
    out: list[tuple[dict, bool]] = []
    seen: set[str] = set()
    if primary is not None:
        out.append((primary, True))
        seen.add(str(primary["url"]))
    for item in files:
        url = str(item.get("url"))
        if url in seen:
            continue
        seen.add(url)
        out.append((item, False))
    return out


def _safe_ext(value) -> str:
    """Расширение файла: только буквы/цифры (из пути площадки)."""
    return re.sub(r"[^A-Za-z0-9]+", "", str(value or ""))[:10].lower()


def _kemono_token(info: dict, limit: int = 40) -> str:
    """Короткий уникальный токен поста для имён файлов и папок.

    id составной («service:creator:post») и может быть длиннее лимита:
    простая обрезка потеряла бы номер поста (он в конце) и два поста
    слились бы в одно имя. Хвост хеша полного id это исключает.
    """
    remote = str(info.get("id") or "post")
    base = sanitize_name(remote, limit=limit)
    tail = hashlib.sha1(remote.encode("utf-8", "surrogatepass")).hexdigest()[:8]
    return f"{base}-{tail}"


def _kemono_main_path(info: dict, item: dict, dest_dir: Path) -> Path:
    """Имя главного файла: «Название [id поста].ext» (id - токен индекса)."""
    title = sanitize_name(str(info.get("title") or "Пост"), limit=90)
    token = _kemono_token(info)
    ext = _safe_ext(item.get("ext"))
    return dest_dir / (f"{title} [{token}]" + (f".{ext}" if ext else ""))


def _kemono_attachment_path(info: dict, item: dict, index: int,
                            dest_dir: Path) -> Path:
    """Вложение: скрытая папка поста, имя с порядковым номером.

    Скрытый каталог скан не обходит (он пропускает папки с точкой), поэтому
    вложение не заводит отдельную строку библиотеки; номер впереди не даёт
    одинаковым именам вложений затереть друг друга.
    """
    name = sanitize_name(str(item.get("name") or ""), limit=100)
    ext = _safe_ext(item.get("ext"))
    if ext and not name.lower().endswith("." + ext):
        name = f"{name}.{ext}"
    if name == "_":
        name = f"file{index}"
    return (dest_dir / ".attachments" / _kemono_token(info)
            / f"{index:02d}-{name}")


def _download_kemono(settings: dict, *, url: str, platform: str,
                     dest_dir: Path, stop, on_progress=None,
                     overwrite: bool = False, log=None) -> dict:
    """Прямой HTTP-путь: пост Kemono-семейства без yt-dlp."""
    def failed(exc: Exception) -> dict:
        message = str(exc)
        if getattr(exc, "kind", None) == "unavailable":
            # Очередь узнаёт «удалено на площадке» по тексту (маркеры ниже):
            # пост мог быть удалён ещё до скачивания файлов (404 API).
            message = f"Недоступно на площадке: {message}"
        return {"cancelled": False, "files": [], "info": {},
                "error": message, "kind": getattr(exc, "kind", None)}

    if stop is not None and stop.is_set():
        return {"cancelled": True, "files": [], "info": {}, "error": None}
    try:
        info = sources.fetch_video(url, settings=settings, stop=stop)
    except sources.Aborted:
        return {"cancelled": True, "files": [], "info": {}, "error": None}
    except sources.FetchError as exc:
        return failed(exc)

    targets = _kemono_targets(info)
    if not targets:
        return {"cancelled": False, "files": [], "info": info,
                "error": "Пост не содержит файлов для скачивания",
                "kind": "empty"}
    if log:
        log(f"Kemono: прямой HTTP-путь, файлов {len(targets)} ({platform})")

    main_path = _kemono_main_path(info, targets[0][0], dest_dir)
    downloaded: list[tuple[str, str]] = []
    try:
        for index, (item, is_main) in enumerate(targets):
            if stop is not None and stop.is_set():
                return {"cancelled": True, "files": [], "info": info,
                        "error": None}
            path = (main_path if is_main
                    else _kemono_attachment_path(info, item, index, dest_dir))
            got = _download_file(str(item["url"]), path, stop=stop,
                                 on_progress=on_progress,
                                 overwrite=overwrite)
            downloaded.append((got["path"],
                               "video" if is_main else "sidecar"))
    except DownloadCancelled:
        return {"cancelled": True, "files": [], "info": info, "error": None}
    except sources.FetchError as exc:
        return failed(exc)
    except OSError as exc:
        return {"cancelled": False, "files": [], "info": info,
                "error": f"Не удалось записать файл: {exc}",
                "kind": "network"}

    if on_progress:
        on_progress({"stage": "индексация", "percent": 100, "downloaded": 0,
                     "total": 0, "speed": None, "eta": None})

    main = Path(downloaded[0][0])
    digest = None
    if settings.get("compute_hash", True):
        try:
            digest = file_hash(main)
        except OSError:
            digest = None

    # Сайдкар/агрегат - тот же конвейер, что у yt-dlp-пути: в режиме embed
    # запись папки (и уборка устаревшего post.json), иначе пофайловый json.
    if embed_mode(settings):
        try:
            aggregate.write_record(
                main.parent, str(info.get("id") or ""),
                aggregate.build_record(info, main, digest,
                                       platform=platform))
            stale = main.with_suffix(SIDECAR_SUFFIX)
            if stale.exists():
                stale.unlink()
        except OSError:
            pass
    elif settings.get("keep_sidecar", True):
        sidecar = main.with_suffix(SIDECAR_SUFFIX)
        try:
            sidecar.write_text(build_sidecar(info, main, digest,
                                             platform=platform),
                               encoding="utf-8")
            downloaded.append((str(sidecar), "sidecar"))
        except OSError:
            pass

    if on_progress:
        on_progress({"stage": "готово", "percent": 100, "downloaded": 0,
                     "total": 0, "speed": None, "eta": None})
    return {"cancelled": False, "files": downloaded, "info": info,
            "error": None, "hash": digest}


def _download(video: dict, settings: dict, *, stop: threading.Event,
              on_progress=None, dest: str | None = None,
              overwrite: bool = False, cookiefile: "Path | None" = None,
              log=None, attempt_chain: bool = False) -> dict:
    dest_dir = Path(dest or settings.get("dest_dir") or ".").expanduser()
    dest_dir.mkdir(parents=True, exist_ok=True)
    url = video.get("webpage_url") or (
        "https://www.youtube.com/watch?v=" + str(video.get("remote_id") or ""))
    # Площадка: из строки videos (реестр P1), иначе по домену ссылки - кэш
    # выигравшей дороги и бот-дороги привязаны к площадке, а не к ссылке.
    classified = metadata.classify_url(url)
    platform = str(video.get("platform") or classified["platform"])
    if (classified.get("platform") in metadata.KEMONO_PLATFORMS
            and classified.get("kind") == "video"):
        # Kemono-семейство: пост и файлы уже умеет адаптер sources, медиахост
        # отдаёт обычные файлы - yt-dlp здесь не нужен вовсе.
        return _download_kemono(settings, url=url,
                                platform=str(classified["platform"]),
                                dest_dir=dest_dir, stop=stop,
                                on_progress=on_progress,
                                overwrite=overwrite, log=log)

    opts = build_opts(settings, dest_dir, stop=stop, on_progress=on_progress,
                      overwrite=overwrite)
    if cookiefile:
        # Копия привязанного аккаунта важнее браузерного режима.
        opts["cookiefile"] = str(cookiefile)
    else:
        # Куки из файла (cookies.txt): приоритетный путь для браузеров с
        # шифрованием куки (Chrome 127+ ABE) - файл экспортируется вручную.
        file_pref = str(settings.get("cookies_file") or "").strip()
        if file_pref:
            opts["cookiefile"] = os.path.expandvars(
                os.path.expanduser(file_pref))
        else:
            browser_opt = google_auth.browser_cookie_option(settings)
            if browser_opt:
                opts["cookiesfrombrowser"] = browser_opt
    encoder = str(settings.get("transcode") or "none")
    ffmpeg = find_ffmpeg()
    embed = embed_mode(settings) and bool(ffmpeg)

    def attempt(o: dict, u: str) -> dict | None:
        """Одна дорога выкачки: yt-dlp с постпроцессорами по настройкам."""
        with yt_dlp.YoutubeDL(o) as ydl:
            if encoder in TRANSCODERS and ffmpeg:
                # Перекодировка включается настройкой «Загрузка/Перекодировка».
                # Без ffmpeg пропускаем её (очередь предупреждает) - качать
                # без ffmpeg умеем, а вот тормозить очередь из-за настройки
                # нельзя.
                ydl.add_post_processor(TranscodePP(ydl, encoder=encoder))
            if embed:
                # Метаданные и обложка вшиваются стадией after_move - ПОСЛЕ
                # перекодировки: встроенный в исходник HEVC-перекодчик взял
                # бы только видеопоток и обложку потерял. Порядок важен:
                # метаданные первыми (их remux не должен тронуть обложку),
                # встраивание обложки - последним.
                ydl.add_post_processor(FFmpegMetadataPP(ydl), when="after_move")
                # already_have_thumbnail=False: после успеха PP сам удаляет
                # файл обложки - в папке остаётся один mp4.
                ydl.add_post_processor(EmbedThumbnailPP(ydl), when="after_move")
            return ydl.extract_info(u, download=True)

    limit = HEIGHT_LIMIT.get(str(settings.get("quality") or "high"), 1080)
    # Лестница качества для дороги «качество ниже» (перенос порядка кодеров
    # GPU -> CPU из Synfronia downloader.py:253-258).
    ladder = [level for level in (1080, 720, 480, 240)
              if limit is None or level < limit]
    ctx = bypass.make_context(
        settings, opts, url, platform=platform, purpose="file",
        # Куки уже подключены (аккаунт или cookies_file) - подменять их
        # браузерными нечего и не нужно.
        has_cookies=bool(cookiefile or opts.get("cookiefile")),
        browsers=bypass.browser_order(settings),
        cookies_file=str(settings.get("cookies_file") or ""),
        target_of=impersonate_target, height_limit=limit, ladder=ladder,
        no_ffmpeg=not ffmpeg, attempt_chain=attempt_chain)
    if attempt_chain:
        # Явное «попробовать другую дорогу»: выигравшая (или провалившая)
        # дорога не должна повторить прежний отказ тем же способом.
        bypass.forget_winning(platform)
    try:
        # Цепочка дорог выкачки (app/bypass.py, M13): имя ascii, куки
        # браузера/файла, имитация отпечатка, зеркало домена площадки,
        # подтверждение «не бот», HLS-вариант формата, качество ниже. Первая
        # вышедшая дорога побеждает, иначе - последняя честная причина
        # (kind сохраняется). Обход DPI не используется: сеть пользователя
        # не меняется.
        outcome = bypass.run_chain(
            attempt, ctx, classify=sources.classify_failure,
            humanize=lambda exc, kind: _human_error(exc, kind=kind),
            log=log, stop=stop,
            retryable=lambda exc: isinstance(exc, yt_dlp.utils.DownloadError))
    except DownloadCancelled:
        return {"cancelled": True, "files": [], "info": {}, "error": None}
    finally:
        bypass.cleanup(ctx)                 # временные куки подтверждения - мимо диска

    if outcome["cancelled"]:
        return {"cancelled": True, "files": [], "info": {}, "error": None}
    if not outcome["ok"]:
        return {"cancelled": False, "files": [], "info": {},
                "error": outcome["error"], "kind": outcome["kind"],
                "routes": outcome["routes"], "tally": outcome["tally"]}

    info = outcome["info"]
    if not isinstance(info, dict):
        return {"cancelled": False, "files": [], "info": {},
                "error": "площадка не вернула описание видео", "kind": "empty"}

    files = _paths_after_download(info)
    if on_progress:
        on_progress({"stage": "индексация", "percent": 100, "downloaded": 0,
                     "total": 0, "speed": None, "eta": None})

    # Хеш считаем независимо от сайдкара: он нужен индексу для дедупликации
    # и для опознания переезжающих файлов.
    video_files = [p for p, kind in files if kind == "video"]
    digest = None
    if video_files and settings.get("compute_hash", True):
        try:
            digest = file_hash(video_files[0])
        except OSError:
            digest = None

    # Метаданные рядом с видео: в режиме embed - одна запись в агрегат
    # папки, в режиме files - как раньше, пофайловый post.json. digest
    # здесь уже финальный: обложка (если встраивалась) вшита до этого.
    if video_files:
        main = Path(video_files[0])
        if embed_mode(settings):
            try:
                aggregate.write_record(
                    main.parent, str(info.get("id") or ""),
                    aggregate.build_record(info, main, digest,
                                           platform=platform))
                # Сайдкар от прежнего режима остался бы врать (старый хеш
                # не про этот файл) - убираем только после успеха записи.
                stale = main.with_suffix(SIDECAR_SUFFIX)
                if stale.exists():
                    stale.unlink()
            except OSError:
                pass  # диск забит/нет прав: библиотека и без агрегата работает
        elif settings.get("keep_sidecar", True):
            # "video.mp4" -> "video.post.json" (тот же конвейер у сканера).
            sidecar = main.with_suffix(SIDECAR_SUFFIX)
            try:
                sidecar.write_text(build_sidecar(info, main, digest),
                                   encoding="utf-8")
                files.append((str(sidecar), "sidecar"))
            except OSError:
                pass  # диск забит/нет прав: библиотека и без сайдкара работает

    return {"cancelled": False, "files": files, "info": info, "error": None,
            "hash": digest}


def _human_error(exc: Exception, kind: str | None = None) -> str:
    """Причина сбоя человеческим языком (короткая, без стека).

    kind - причина от классификации отказа (sources.classify_failure): она
    указывает подсказку точнее, чем поиск подстроки в ответе площадки (бот-
    требование и блокировка сети выглядят похожими строками).
    """
    text = str(exc)
    low = text.lower()
    if "ffmpeg" in low:
        return "нужен ffmpeg для склейки потоков - установите его или снизьте качество"
    if "video unavailable" in low or "private video" in low:
        return "видео недоступно (удалено или приватное)"
    if kind == "bot" or "not a bot" in low or "bot check" in low:
        # Требование подтверждения человека - не блокировка нашей сети.
        return ("площадка требует подтверждение, что вы человек: сохраните "
                "подтверждение в профиле («Загрузка» -> «Подтверждение „не бот“ "
                "из профиля»), привяжите аккаунт или включите куки; если это не "
                "помогло - откройте страницу на площадке и подтвердите возраст "
                "там, либо запросите файл у участников сети Omnistash")
    if "sign in" in low or "confirm your age" in low:
        return "площадка требует вход в аккаунт"
    if "requested format is not available" in low:
        return "формат недоступен - попробуйте другое качество"
    if "http error 410" in low:
        # 410 = страницу убрали ИЛИ площадка отдаёт её только «своим»
        # (куки браузера, включая возрастной cookie площадки).
        return ("страница недоступна (410): откройте её в браузере и "
                "экспортируйте куки - путь к файлу укажите в настройках, "
                "«Загрузка», поле «Куки из файла»")
    if "http error 403" in low or "forbidden" in low:
        return ("площадка отклонила запрос (403): включите имитацию "
                "браузера и/или куки в настройках, «Загрузка»")
    if "unable to download" in low or "http error 4" in low:
        return "площадка не отдала файл (временный сбой?)"
    return text.strip()[:300]


# «Видео удалено/приватно» - не временный сбой: строку помечаем архивной
# (unavailable), а не «упавшей». Сюда сознательно НЕ входят «требует вход» и
# «подтвердите, что вы не бот» - они проходится аккаунтом, куки браузера/файла
# и подтверждением из профиля (цепочка дорог, app/bypass.py M13), а не
# повтором «в лоб».
_UNAVAILABLE_MARKERS = (
    "video unavailable", "private video", "has been removed",
    "no longer available", "been terminated", "copyright",
    # человеческий текст из _human_error (очередь классифицирует его)
    "видео недоступно",
    # прямой HTTP-путь Kemono: файл или пост удалены с площадки (404)
    "недоступно на площадке",
)


def unavailable_error(exc) -> bool:
    """Площадка ответила «удалено/приватно» (а не временным сбоем)?"""
    text = str(exc).lower()
    return any(marker in text for marker in _UNAVAILABLE_MARKERS)
