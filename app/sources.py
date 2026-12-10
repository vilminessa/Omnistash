"""Индексация источников: URL -> снапшот плейлиста или канала.

Здесь только чтение сети - ни одной записи в БД. Ровно так и устроен флоу
добавления: сначала снять снапшот, затем посчитать план (repo.plan_diff),
показать диалог со счётчиками и лишь после подтверждения писать в базу.

Почему чанки: yt-dlp при extract_flat не отдаёт поштучного прогресса
(progress_hooks молчат), поэтому список тяжёлых плейлистов собирается
запросами по CHUNK записей - это и честная полоса прогресса, и возможность
остановиться между чанками, не убивая получасовую загрузку.
"""

from __future__ import annotations

import contextlib
import json
import re
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import yt_dlp

from . import __version__
from . import bypass
from . import google_auth
from . import metadata
from .metadata import (KEMONO_PLATFORMS, PLATFORM, flat_entry,
                       kemono_channel_id, kemono_channel_url,
                       kemono_video_id, normalize_playlist,
                       split_kemono_channel_id, split_kemono_video_id)
from .util import QuietLogger, clean_text, iso_date, to_int, to_text

CHUNK = 100        # записей на запрос (быстрый плоский синк)
DEEP_CHUNK = 25    # записей на запрос в полном режиме: каждый чанк в десятки
                   # раз дороже (полный info на каждое видео) - и прогресс
                   # должен дышать чаще
MAX_CHUNKS = 500   # защита от зацикливания (50 000 записей)
SUPPORTED = ("playlist", "channel", "video")


class FetchError(Exception):
    """Площадка не ответила или вернула то, что мы не просили.

    kind - причина, чтобы интерфейс ветвил подсказки честно:
      unavailable - само видео недоступно на площадке (удалено, приватное,
        возрастное, geo-ограничение): это НЕ блокировка нашей сети, повтор
        с ней не поможет; файл может лежать у участников mesh (тогда
        помогает запрос у сети);
      blocked     - площадка недоступна из сети пользователя (Connection
        reset/timeout/403/410/429): лечится обходом/VPN или mesh;
      bot         - площадка требует подтверждение человека («не бот»,
        вход в аккаунт): лечится привязкой аккаунта, куки браузера/файла или
        подтверждением из профиля (app/bypass.py, M13);
      network     - прочий сетевой отказ;
      empty       - площадка ответила, но описания нет;
      quota       - квота API исчерпана или отказ по лимиту (G2:
        YouTube Data API): лечится скрейпом либо ожиданием суточного лимита
        (app/data_api.py).
    """

    def __init__(self, message: str, kind: str = "network") -> None:
        super().__init__(message)
        self.kind = kind


class Aborted(Exception):
    """Пользователь нажал «Отмена» между чанками - БД не тронута."""


def stop_requested(stop) -> bool:
    """Отмена человеком: безопасная проверка флага stop.

    Вызывающий мог передать объект без is_set (мок в тесте) или None: проверка
    не должна валить воркер — она отвечает только «отменено / не отменено».
    """
    if stop is None:
        return False
    try:
        return bool(stop.is_set())
    except AttributeError:
        return False


def classify_failure(text: str) -> str:
    """Причина отказа площадки по тексту ответа (один путь для всех мест).

    Порядок важен: «недоступно на площадке» важнее «недоступна из сети» -
    если площадка сама сказала «Offline/unavailable», повтор с VPN ничего
    не даст и подсказка про блокировку была бы ложью.
    """
    lowered = clean_text(text).lower()
    if ("confirm you're not a bot" in lowered or "sign in to confirm" in lowered
            or "age-restricted" in lowered and "sign in" in lowered
            or "bot check" in lowered):
        return "bot"
    if ("offline" in lowered or "video unavailable" in lowered
            or "unavailable" in lowered or "private video" in lowered
            or "removed" in lowered or "does not exist" in lowered
            or "no longer available" in lowered or "404" in lowered):
        return "unavailable"
    if ("timed out" in lowered or "connection" in lowered
            or "reset by peer" in lowered or " refused" in lowered
            or "403" in lowered or "410" in lowered or "429" in lowered
            or "network" in lowered or "unable to download webpage" in lowered):
        return "blocked"
    return "network"


def failure_message(kind: str, detail: str) -> str:
    """Человеческий текст отказа по его причине (detail - ответ площадки)."""
    if kind == "unavailable":
        return ("Видео недоступно на площадке: удалено, приватное, "
                "возрастное или geo-ограничение - повтор не поможет. Если "
                "файл есть у участников сети Omnistash, его можно запросить "
                "у них")
    if kind == "blocked":
        return (f"Площадка не ответила: {detail} (недоступна из вашей сети - "
                "возможно, региональная блокировка: поможет обход/VPN, либо "
                "запрос участникам mesh)")
    if kind == "bot":
        # Подтверждение человека - не блокировка сети: лечится куки/аккаунтом
        # или токеном подтверждения из профиля (M13), а не обходом DPI.
        return ("Площадка требует подтверждение, что вы человек («не бот»): "
                "привяжите аккаунт Google в настройках, включите куки из "
                "браузера/файла или сохраните подтверждение в профиле "
                "(настройка «Подтверждение „не бот“ из профиля»). Если это не "
                "помогло - откройте страницу на площадке вручную и подтвердите "
                "возраст/согласие там, либо запросите файл у участников сети "
                "Omnistash")
    if kind == "quota":
        # Лимит квоты API (G2): это не блокировка сети и не «не бот».
        return ("YouTube Data API не отдал метаданные по квоте (лимит на день): "
                "метаданные возьмём обычным скрейпом либо дождёмся суточного "
                "лимита")
    return f"Площадка не ответила: {detail}"


def _opts(settings: dict | None) -> dict:
    """Опции yt-dlp для извлечения списка: метаданные, без файлов.

    Глубина синка (настройка sync_depth):
      "full" (по умолчанию) - каждое видео извлекается полностью: лайки,
        комменты, дата публикации, описание, обложка. Медленно (запрос
        на видео) и ближе к анти-боту - зато база богаче;
      "fast" - плоский список: длительность/просмотры/обложка одним
        запросом на чанк (старое поведение).
    """
    settings = settings or {}
    opts = {
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,      # приватная запись не должна валить весь список
        "socket_timeout": 25,
        "retries": max(int(settings.get("retries") or 0), 1),
        # Куки аккаунта/браузера подключаются вызывающим (F2/browser_cookie_option),
        # отказ площадки проходится цепочкой дорог выкачки (app/bypass.py, M13).
        # Обход DPI сюда не входит: сеть пользователя не меняется (M4 - отдельный
        # механизм, который Omnistash не включает и не выключает).
    }
    if str(settings.get("sync_depth") or "full") == "fast":
        opts["extract_flat"] = "in_playlist"
    return opts


def _youtube(opts: dict):
    """YoutubeDL с молчаливым логгером (util.QuietLogger).

    quiet=True логгер не глушит: без params['logger'] «ERROR: [PornHub]
    … 410» печатается в консоль и лезет ANSI-кодами в журнал. Причина
    отказа и так идёт в FetchError -> в журнал, поэтому логгер молчит.
    """
    opts = dict(opts)
    opts["logger"] = QuietLogger()
    return yt_dlp.YoutubeDL(opts)


def _platform_of(url: str) -> str:
    """Площадка ссылки (по реестру доменов) - для дорог и кэша."""
    return str(metadata.classify_url(url).get("platform") or PLATFORM)


def _download_error(exc) -> bool:
    """Дороги пробуют только отказ площадки; прочий исключение - не повтор."""
    return isinstance(exc, yt_dlp.utils.DownloadError)


def _impersonate_probe():
    """Проба цели имитации: реализация лежит в downloader.

    Импорт ВНУТРИ функции: downloader импортирует sources, поэтому модульный
    импорт сюда замкнул бы цикл импортов.
    """
    from . import downloader
    return downloader.impersonate_target


def _context(url: str, opts: dict, settings: dict, *, cookiefile=None,
             attempt_chain: bool = False) -> dict:
    """Контекст дорог для запроса к площадке (списки/метаданные - без файлов)."""
    return bypass.make_context(
        settings, opts, url, platform=_platform_of(url), purpose="meta",
        has_cookies=bool(cookiefile or opts.get("cookiefile")),
        browsers=bypass.browser_order(settings),
        cookies_file=str(settings.get("cookies_file") or ""),
        target_of=_impersonate_probe(),
        attempt_chain=attempt_chain)


def _extract(request_url: str, items: str, settings: dict | None = None,
             cookiefile=None, *, log=None, stop=None,
             attempt_chain: bool = False) -> dict | None:
    """Один запрос к площадке: плоский список записей указанным диапазоном.

    Отдельная функция (а не замыкание), чтобы тесты могли подменить сеть
    и проверить сборку чанков без интернета. cookiefile - куки аккаунта
    источника на время запроса (если привязаны).

    При отказе площадки (403/410/«не бот») прогоняется цепочка дорог
    выкачки (app/bypass.py, M13): куки браузера/файла, имитация отпечатка,
    зеркало домена площадки, подтверждение «не бот». Обход DPI не используется.
    """
    settings = settings or {}
    opts = _opts(settings)
    opts["playlist_items"] = items
    if cookiefile:
        opts["cookiefile"] = str(cookiefile)
    else:
        browser_opt = google_auth.browser_cookie_option(settings)
        if browser_opt:
            # Режим «куки из браузера»: копий нет, читает сам yt-dlp.
            opts["cookiesfrombrowser"] = browser_opt

    ctx = _context(request_url, opts, settings, cookiefile=cookiefile,
                   attempt_chain=attempt_chain)

    def attempt(o: dict, u: str) -> dict | None:
        with _youtube(o) as ydl:
            return ydl.extract_info(u, download=False)

    try:
        outcome = bypass.run_chain(
            attempt, ctx, classify=classify_failure,
            humanize=lambda exc, kind: failure_message(kind or "network",
                                                       clean_text(exc)),
            log=log, stop=stop, retryable=_download_error)
    except yt_dlp.utils.DownloadError as exc:      # не-сетевые исключения
        if stop_requested(stop):
            # Отмена человеком в середине цепочки дорог: дорога могла успеть
            # упасть на 403/«не бот», но это НЕ отказ площадки - иначе окно
            # показало бы «подтвердите, что вы не бот» + mesh-подсказку
            # вместо честной отмены.
            raise Aborted() from exc
        detail = clean_text(exc)
        kind = classify_failure(detail)
        raise FetchError(failure_message(kind, detail), kind=kind) from exc
    finally:
        bypass.cleanup(ctx)

    if outcome["cancelled"]:
        raise Aborted()
    if not outcome["ok"]:
        raise FetchError(outcome["error"], kind=outcome["kind"] or "network")
    return outcome["info"]


def fetch_video(url: str, *, settings: dict | None = None, stop=None,
                cookiefile=None, log=None, attempt_chain: bool = False) -> dict:
    """Полные метаданные ОДНОГО видео (без файлов).

    Этим же конвейером пользуется кнопка «Обновить метаданные»: полный
    запрос несёт то, чего нет в плоском списке плейлиста - лайки,
    комменты, дату публикации, описание и обложка. Один запрос на видео,
    поэтому stop проверяется между видео (в воркере), а не здесь.

    cookiefile - куки привязанного аккаунта источника (F2): раньше для
    одиночного видео они не применялись, поэтому возрастное/приватное
    видео не добавлялось даже с входом в аккаунт.

    При отказе площадки прогоняется цепочка дорог выкачки (app/bypass.py,
    M13): куки, имитация отпечатка, зеркало домена, подтверждение «не бот».
    kind отказа сохраняется в FetchError - интерфейс ветвит подсказки честно.
    """
    settings = settings or {}
    classified = metadata.classify_url(url)
    if (classified.get("platform") in KEMONO_PLATFORMS
            and classified.get("kind") == "video"):
        # Kemono-семейство: свой HTTP JSON адаптер вместо yt-dlp.
        return _kemono_video_info(url, str(classified["platform"]),
                                  classified, settings)
    if (classified.get("platform") == "hitomi"
            and classified.get("kind") == "video"):
        # Hitomi: галерея читается из galleries/<id>.js, а не через yt-dlp.
        return _hitomi_video_info(classified, settings)
    opts = {
        "noplaylist": True,           # одиночное видео, даже если в ссылке list
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 25,
        "retries": max(int(settings.get("retries") or 0), 1),
    }
    if cookiefile:
        opts["cookiefile"] = str(cookiefile)
    else:
        browser_opt = google_auth.browser_cookie_option(settings)
        if browser_opt:
            # Режим «куки из браузера»: копий нет, читает сам yt-dlp.
            opts["cookiesfrombrowser"] = browser_opt

    ctx = _context(url, opts, settings, cookiefile=cookiefile,
                   attempt_chain=attempt_chain)

    def attempt(o: dict, u: str) -> dict | None:
        with _youtube(o) as ydl:
            return ydl.extract_info(u, download=False)

    try:
        outcome = bypass.run_chain(
            attempt, ctx, classify=classify_failure,
            humanize=lambda exc, kind: failure_message(kind or "network",
                                                       clean_text(exc)),
            log=log, stop=stop, retryable=_download_error)
    except Exception as exc:  # noqa: BLE001 - кривой ответ = честный отказ
        if stop_requested(stop):
            # Отмена в середине цепочки дорог - честная отмена, а не отказ
            # площадки (см. fetch_snapshot).
            raise Aborted() from exc
        text = clean_text(exc)
        kind = classify_failure(text)
        raise FetchError(failure_message(kind, text), kind=kind) from exc
    finally:
        bypass.cleanup(ctx)

    if outcome["cancelled"]:
        raise Aborted()
    if not outcome["ok"]:
        raise FetchError(outcome["error"], kind=outcome["kind"] or "network")
    info = outcome["info"]
    if not isinstance(info, dict) or not info.get("id"):
        raise FetchError("площадка не вернула описание видео", kind="empty")
    return info


def classify(url: str) -> dict:
    """Что за ссылка: плейлист, канал или не поддерживаемое.

    E0: media_kind из metadata.classify_url ('audio' у аудио-площадок)
    здесь сохраняется как есть - add-flow ветит диалог по типу дорожки,
    а качалка для аудио идёт по кнопке человека (enqueue include_audio).
    """
    info = metadata.classify_url(url)
    if info["kind"] == "channel":
        # Канал - это тот же плейлист загрузок: yt-dlp сам развернёт @handle.
        info["kind"] = "channel"
    return info


# ---------------------------------------------------------------------- #
#  Kemono-семейство: HTTP JSON адаптер (kemono.cr / coomer.st / pawchive)
# ---------------------------------------------------------------------- #
# API живёт на /api/v1: список постов канала - offset-пагинация по 50,
# одиночный пост, профиль и лента тега/поиска. У kemono/coomer конверты
# ({count, true_count, posts}; {post, attachments, previews, videos, props}),
# у pawchive - голые массив/объект. Это не yt-dlp-путь: разбор JSON и
# ошибки сервера свои, зато метаданные поста полные без капчи.

KEMONO_API = "/api/v1"
KEMONO_PAGE = 50           # шаг offset-пагинации площадки
KEMONO_MAX_PAGES = 1000     # защита от зацикливания (50 000 постов)
# Медиахост требует идентифицируемый User-Agent (≤1 rps, ≤5 скачиваний):
# честный UA с версией и контактом проекта - им же ходим и в API.
KEMONO_USER_AGENT = (f"Omnistash/{__version__} "
                     "(+https://github.com/vilminessa/Omnistash)")
KEMONO_INTERVAL = 1.0      # секунд между запросами: не чаще 1 rps
KEMONO_MEDIA_PARALLEL = 5  # одновременных скачиваний медиа - предел площадки

_KEMONO_VIDEO_EXT = {"mp4", "webm", "mkv", "mov", "m4v", "avi", "wmv", "ts"}
_KEMONO_AUDIO_EXT = {"mp3", "m4a", "ogg", "opus", "wav", "flac", "aac"}
_KEMONO_IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "avif"}

_kemono_last_request = 0.0


def _kemono_pause() -> None:
    """Не чаще KEMONO_INTERVAL: вежливость к площадке (≤1 rps)."""
    global _kemono_last_request
    if KEMONO_INTERVAL > 0:
        wait = KEMONO_INTERVAL - (time.monotonic() - _kemono_last_request)
        if wait > 0:
            time.sleep(wait)
    _kemono_last_request = time.monotonic()


def kemono_headers(platform: str) -> dict:
    """Заголовки запроса к API и медиахосту.

    kemono.cr/coomer.st без `Accept: text/css` отвечают 403 (так устроена
    их защита): при этом тело ответа - JSON с Content-Type text/css.
    pawchive этот заголовок не требует - просим обычный JSON.
    """
    return {"User-Agent": KEMONO_USER_AGENT,
            "Accept": ("text/css" if str(platform) in ("kemono", "coomer")
                       else "application/json")}


def kemono_media_headers() -> dict:
    """Заголовки скачивания медиа: только честный UA.

    Медиахост требует идентифицируемый User-Agent (≤1 rps, ≤5
    одновременно): Accept: text/css - хак API, файлам он не нужен.
    """
    return {"User-Agent": KEMONO_USER_AGENT}


def _kemono_open(url: str, headers: dict, timeout: float):
    """Один HTTP-запрос (тесты подменяют сеть здесь, не трогая urllib)."""
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _kemono_timeout(settings: dict | None) -> float:
    try:
        value = int((settings or {}).get("socket_timeout") or 0)
    except (TypeError, ValueError):
        value = 0
    return float(min(max(value, 10), 30))


def _kemono_get(url: str, platform: str, settings: dict | None = None):
    """JSON с площадки; отказы - FetchError с честным kind."""
    _kemono_pause()
    try:
        with _kemono_open(url, kemono_headers(platform),
                          _kemono_timeout(settings)) as got:
            payload = got.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()       # тело ошибки не читаем: не держим ответ открытым
        if code == 404:
            raise FetchError(
                "Площадка не нашла пост или канал (404): удалён или ссылка "
                "неверна", kind="unavailable") from exc
        if code in (403, 429):
            raise FetchError(
                f"Площадка отклонила запрос ({code}): подождите или смените "
                "сеть", kind="blocked") from exc
        raise FetchError(f"Площадка ответила ошибкой {code}: {exc.reason}",
                         kind="network" if code >= 500 else "blocked") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        detail = clean_text(getattr(exc, "reason", exc))
        raise FetchError(f"Площадка не ответила: {detail}",
                         kind="blocked") from exc
    try:
        return json.loads(payload.decode("utf-8", "replace"))
    except json.JSONDecodeError as exc:
        raise FetchError("Площадка вернула не JSON - изменился формат API?",
                         kind="empty") from exc


def _kemono_base(platform: str) -> str:
    return f"https://{metadata.kemono_host(platform)}"


def _kemono_user_api(platform: str, service: str, creator: str, *,
                     offset: int = 0, profile: bool = False) -> str:
    url = (f"{_kemono_base(platform)}{KEMONO_API}/{quote(service, safe='')}"
           f"/user/{quote(creator, safe='')}")
    if profile:
        return url + "/profile"
    return url + (f"?o={int(offset)}" if offset else "")


def _kemono_post_api(platform: str, service: str, creator: str,
                     post: str) -> str:
    return (f"{_kemono_base(platform)}{KEMONO_API}/{quote(service, safe='')}"
            f"/user/{quote(creator, safe='')}/post/{quote(post, safe='')}")


def _kemono_posts_api(platform: str, *, tag=None, query=None,
                      offset: int = 0) -> str:
    url = f"{_kemono_base(platform)}{KEMONO_API}/posts"
    params = []
    if tag:
        params.append("tag=" + quote(str(tag), safe=""))
    if query:
        params.append("q=" + quote(str(query), safe=""))
    if offset:
        params.append(f"o={int(offset)}")
    return url + (("?" + "&".join(params)) if params else "")


def _kemono_page_posts(data) -> tuple[list[dict], int]:
    """Посты и заявленный итог одной страницы (оба конверта).

    kemono/coomer: {count, true_count, posts}; count урезан 50 000,
    true_count полный - предпочитаем его. pawchive: голый массив,
    итог неизвестен (0 - «пока не назван»).
    """
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)], 0
    if isinstance(data, dict):
        raw = data.get("posts")
        posts = ([item for item in raw if isinstance(item, dict)]
                 if isinstance(raw, list) else [])
        total = (to_int(data.get("true_count"))
                 or to_int(data.get("count")) or 0)
        return posts, total
    return [], 0


def _kemono_list(url_of, platform: str, settings: dict | None = None,
                 on_progress=None, stop=None) -> list[dict]:
    """Все посты offset-страницами по KEMONO_PAGE (оба конверта).

    short page = конец списка: итог площадки для этого не нужен (у
    pawchive его нет вовсе), а count у kemono урезан.
    """
    posts: list[dict] = []
    total = 0
    for page in range(KEMONO_MAX_PAGES):
        if stop_requested(stop):
            raise Aborted()
        data = _kemono_get(url_of(page * KEMONO_PAGE), platform, settings)
        got, declared = _kemono_page_posts(data)
        if declared:
            total = declared
        posts.extend(got)
        if on_progress:
            on_progress(len(posts), total)
        if len(got) < KEMONO_PAGE:
            break
    return posts


def kemono_profile(platform: str, service: str, creator: str,
                   settings: dict | None = None) -> dict:
    """Профиль автора: post_count, name, public_id (не объект - пусто)."""
    data = _kemono_get(_kemono_user_api(platform, service, creator,
                                       profile=True), platform, settings)
    return data if isinstance(data, dict) else {}


def kemono_channel_posts(platform: str, service: str, creator: str,
                         settings: dict | None = None, on_progress=None,
                         stop=None) -> list[dict]:
    """Все посты канала (offset-пагинация по 50)."""
    return _kemono_list(
        lambda offset: _kemono_user_api(platform, service, creator,
                                        offset=offset),
        platform, settings, on_progress, stop)


def kemono_tag_posts(platform: str, tag: str, settings: dict | None = None,
                     on_progress=None, stop=None) -> list[dict]:
    return _kemono_list(
        lambda offset: _kemono_posts_api(platform, tag=tag, offset=offset),
        platform, settings, on_progress, stop)


def kemono_search_posts(platform: str, query: str,
                        settings: dict | None = None,
                        on_progress=None, stop=None) -> list[dict]:
    return _kemono_list(
        lambda offset: _kemono_posts_api(platform, query=query, offset=offset),
        platform, settings, on_progress, stop)


def kemono_post(platform: str, service: str, creator: str, post_id: str,
                settings: dict | None = None) -> dict:
    """Один пост целиком: post + attachments/previews/videos (оба конверта)."""
    data = _kemono_get(_kemono_post_api(platform, service, creator, post_id),
                       platform, settings)
    if not isinstance(data, dict):
        return {}
    if isinstance(data.get("post"), dict):
        post = dict(data["post"])
        for key in ("attachments", "previews", "videos", "props"):
            if data.get(key) is not None:
                post[key] = data[key]
        return post
    return dict(data)


def kemono_media_url(platform: str, path, *, server=None,
                     thumb: bool = False) -> str | None:
    """URL файла: server+path (pawchive) или /data<path> (302 на nN-хосты).

    Миниатюра - /thumbnail/data<path>. server - готовое поле медиахоста
    (pawchive); у остальных его нет, и путь строим от домена площадки.
    """
    path = to_text(path)
    if not path:
        return None
    if not path.startswith("/"):
        path = "/" + path
    server = to_text(server)
    if server:
        base = (server if server.startswith(("http://", "https://"))
                else "https://" + server)
        return base.rstrip("/") + path
    prefix = "/thumbnail/data" if thumb else "/data"
    return f"https://{metadata.kemono_host(platform)}{prefix}{path}"


def _kemono_ext(path: str) -> str:
    name = str(path or "").rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def kemono_files(post: dict, platform: str) -> list[dict]:
    """Файлы поста: file + attachments, с URL и типом по расширению.

    kind: video/audio/image/text - текстовый файл честно называется
    текстовым (не медиа), а не выдаётся за видео.
    """
    raw: list[dict] = []
    file = post.get("file")
    if isinstance(file, dict) and to_text(file.get("path")):
        raw.append(file)
    attachments = post.get("attachments")
    if isinstance(attachments, list):
        raw.extend(item for item in attachments
                   if isinstance(item, dict) and to_text(item.get("path")))
    out = []
    for item in raw:
        path = to_text(item.get("path"))
        ext = _kemono_ext(path)
        kind = ("video" if ext in _KEMONO_VIDEO_EXT
                else "audio" if ext in _KEMONO_AUDIO_EXT
                else "image" if ext in _KEMONO_IMAGE_EXT
                else "text")
        out.append({"name": to_text(item.get("name"))
                    or path.rsplit("/", 1)[-1],
                    "path": path, "ext": ext, "kind": kind,
                    "url": kemono_media_url(platform, path,
                                            server=item.get("server"))})
    return out


def _kemono_primary(files: list[dict]) -> dict | None:
    """Главный файл: первый видео по расширению, иначе аудио/картинка/текст."""
    for kind in ("video", "audio", "image"):
        for item in files:
            if item["kind"] == kind:
                return item
    return files[0] if files else None


def _kemono_thumb(post: dict, platform: str) -> str | None:
    """Миниатюра: previews[0].server+path, иначе /thumbnail/data<path>."""
    previews = post.get("previews")
    if (isinstance(previews, list) and previews
            and isinstance(previews[0], dict)):
        preview = previews[0]
        url = kemono_media_url(platform, preview.get("path"),
                               server=preview.get("server"), thumb=True)
        if url:
            return url
    file = post.get("file")
    if isinstance(file, dict):
        return kemono_media_url(platform, file.get("path"), thumb=True)
    return None


def _kemono_info(post: dict, platform: str,
                 profile: dict | None = None) -> dict:
    """Пост API -> info-dict общего конвейера (flat_entry/normalize_video).

    remote_id составной (service:creator:post), канал - тоже составной id;
    content, file, attachments, previews и tags остаются в raw_json
    через slim_info.
    """
    service = to_text(post.get("service")) or ""
    creator = to_text(post.get("user")) or ""
    post_id = to_text(post.get("id")) or ""
    remote_id = kemono_video_id(service, creator, post_id)
    if not remote_id:
        return {}
    files = kemono_files(post, platform)
    primary = _kemono_primary(files)
    channel_id = kemono_channel_id(service, creator)
    info = {
        "id": remote_id,
        "extractor": platform,
        "title": to_text(post.get("title")) or f"Пост {post_id}",
        "description": to_text(post.get("content")),
        "upload_date": iso_date(post.get("published")),
        "thumbnail": _kemono_thumb(post, platform),
        "webpage_url": metadata.video_url(platform, remote_id),
        "channel_id": channel_id,
        "channel": (to_text((profile or {}).get("name"))
                    or to_text(post.get("user"))),
        "uploader": creator,
        "files": files,
        "file_count": len(files),
    }
    tags = post.get("tags")
    if isinstance(tags, list):
        info["tags"] = [str(tag) for tag in tags]
    if primary:
        info["url"] = primary.get("url")
        info["ext"] = primary.get("ext")
        if primary["kind"] in ("audio", "image"):
            info["media_kind"] = primary["kind"]
        elif primary["kind"] == "text":
            info["format_note"] = "текстовый файл (не медиа)"
    return info


def _snapshot_kemono(url: str, platform: str, classified: dict, *,
                     settings: dict | None, on_progress, stop) -> dict:
    """Канал Kemono: профиль + все посты offset-страницами."""
    parts = split_kemono_channel_id(classified.get("channel_id"))
    if not parts:
        raise FetchError("Ссылка не оказалась каналом Kemono",
                         kind="unsupported")
    service, creator = parts
    profile = kemono_profile(platform, service, creator, settings)
    posts = kemono_channel_posts(platform, service, creator, settings,
                                 on_progress=on_progress, stop=stop)
    channel_id = kemono_channel_id(service, creator)
    name = to_text(profile.get("name")) or creator
    playlist = normalize_playlist(
        {"id": channel_id, "title": name,
         "webpage_url": kemono_channel_url(platform, channel_id),
         "playlist_count": to_int(profile.get("post_count")) or len(posts),
         "channel_id": channel_id, "channel": name, "uploader": creator},
        kind="uploads", platform=platform)
    entries: list[dict] = []
    seen: set[str] = set()
    for post in posts:
        info = _kemono_info(post, platform, profile)
        remote_id = info.get("id")
        if not remote_id or remote_id in seen:
            continue
        seen.add(remote_id)
        entries.append(flat_entry(info, len(entries) + 1, platform=platform))
    if not entries:
        raise FetchError("Канал пуст или все посты недоступны", kind="empty")
    total = to_int(profile.get("post_count")) or len(entries)
    return {"playlist": playlist, "entries": entries,
            "total": total, "url": url}


def _kemono_video_info(url: str, platform: str, classified: dict,
                       settings: dict | None) -> dict:
    """Один пост Kemono - info-dict для _snapshot_video и refresh метаданных."""
    parts = split_kemono_video_id(classified.get("video_id"))
    if not parts:
        raise FetchError("Ссылка не оказалась постом Kemono",
                         kind="unsupported")
    service, creator, post_id = parts
    post = kemono_post(platform, service, creator, post_id, settings)
    if not post:
        raise FetchError("Площадка не вернула описание поста", kind="empty")
    profile: dict = {}
    try:
        profile = kemono_profile(platform, service, creator, settings)
    except FetchError:
        # Имя автора - украшение карточки: сам пост уже получен.
        profile = {}
    info = _kemono_info(post, platform, profile)
    if not info:
        raise FetchError("Площадка не вернула описание поста", kind="empty")
    return info


def fetch_kemono_listing(platform: str, *, tag: str = "", query: str = "",
                         settings: dict | None = None, on_progress=None,
                         stop=None) -> dict:
    """Посты тега/поиска - снапшот в общем формате.

    add-flow тег/поиск пока не принимает (SUPPORTED - только playlist/
    channel/video), поэтому classify честно отдаёт unknown; адаптер же
    список умеет - это точка входа для будущих каталога/UI.
    """
    platform = str(platform or "").lower()
    if platform not in KEMONO_PLATFORMS:
        raise FetchError(f"Не Kemono-площадка: {platform}",
                         kind="unsupported")
    tag = str(tag or "").strip()
    query = str(query or "").strip()
    if not tag and not query:
        raise FetchError("Нужен тег или поисковый запрос", kind="unsupported")
    if tag:
        posts = kemono_tag_posts(platform, tag, settings,
                                 on_progress=on_progress, stop=stop)
    else:
        posts = kemono_search_posts(platform, query, settings,
                                    on_progress=on_progress, stop=stop)
    remote_id = ("tag:" + tag) if tag else ("q:" + query)
    page = f"{_kemono_base(platform)}/posts"
    page += ("?tag=" if tag else "?q=") + quote(tag or query, safe="")
    playlist = normalize_playlist(
        {"id": remote_id, "title": ("#" + tag) if tag else query,
         "webpage_url": page},
        kind=("tag" if tag else "search"), platform=platform)
    entries: list[dict] = []
    seen: set[str] = set()
    for post in posts:
        info = _kemono_info(post, platform)
        post_id = info.get("id")
        if not post_id or post_id in seen:
            continue
        seen.add(post_id)
        entries.append(flat_entry(info, len(entries) + 1, platform=platform))
    return {"playlist": playlist, "entries": entries,
            "total": len(entries), "url": page}


# ---------------------------------------------------------------------- #
#  Hitomi.la: HTTP-адаптер (галереи, nozomi-каталоги, CDN)
# ---------------------------------------------------------------------- #
# Страница площадки - hitomi.la, а метаданные/списки/медиа - на CDN
# *.gold-usergeneratedcontent.net (ltn - данные, w1/w2 - webp, a1/a2 - avif,
# tn - превью, streaming - mp4 аниме). gg.js меняется (каталог CDN в gg.b),
# поэтому он скачивается в рантайме и разбирается, а не зашит константой.

HITOMI_FRONT = "https://hitomi.la"
HITOMI_DATA_HOST = "ltn.gold-usergeneratedcontent.net"
HITOMI_CDN_DOMAIN = "gold-usergeneratedcontent.net"
# CDN и galleryblock отдают 404 без Referer'а (именно 404, не 403).
HITOMI_REFERER = HITOMI_FRONT + "/"
HITOMI_USER_AGENT = KEMONO_USER_AGENT


def hitomi_headers(range_header: str | None = None) -> dict:
    """Заголовки Hitomi: Referer обязателен для CDN, Range - для списков."""
    headers = {"User-Agent": HITOMI_USER_AGENT, "Referer": HITOMI_REFERER}
    if range_header:
        headers["Range"] = range_header
    return headers


def _hitomi_timeout(settings: dict | None) -> float:
    return _kemono_timeout(settings)     # тот же разбор socket_timeout


def _hitomi_open(url: str, headers: dict, timeout: float):
    """Один HTTP-запрос (тесты подменяют сеть здесь, не трогая urllib)."""
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _hitomi_get(url: str, settings: dict | None = None,
                range_header: str | None = None) -> bytes:
    """Байты с Hitomi; 404 - галерея удалена, 403/429 - блокировка."""
    try:
        with _hitomi_open(url, hitomi_headers(range_header),
                          _hitomi_timeout(settings)) as got:
            return got.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()       # тело ошибки не читаем: не держим ответ открытым
        if code == 404:
            raise FetchError(
                "Hitomi не нашёл галерею (404): удалена или ссылка неверна",
                kind="unavailable") from exc
        if code in (403, 429):
            raise FetchError(
                f"Hitomi отклонил запрос ({code}): подождите или смените "
                "сеть", kind="blocked") from exc
        raise FetchError(f"Hitomi ответил ошибкой {code}: {exc.reason}",
                         kind="network" if code >= 500 else "blocked") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        detail = clean_text(getattr(exc, "reason", exc))
        raise FetchError(f"Hitomi не ответил: {detail}",
                         kind="blocked") from exc


def parse_galleryinfo(text) -> dict:
    """`var galleryinfo = {...};` -> dict (префикс и `;` не обязательны)."""
    text = str(text or "").strip()
    match = re.search(r"galleryinfo\s*=\s*", text)
    if match:
        text = text[match.end():]
    text = text.strip().rstrip(";").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Hitomi вернул битый galleryinfo") from exc
    if not isinstance(data, dict):
        raise ValueError("Hitomi вернул galleryinfo не объектом")
    return data


def _js_function_body(source: str, name: str) -> tuple[str, str] | None:
    """(аргумент, тело) функции `name: function(arg) { ... }` из JS.

    Скобки считаются вложением: `switch { ... }` внутри m закрывается
    своей парой, а не первой встреченной `}`.
    """
    match = re.search(
        rf"\b{re.escape(name)}\s*:\s*function\s*\(\s*(\w+)\s*\)\s*\{{",
        source)
    if not match:
        return None
    start = match.end()
    depth = 1
    index = start
    while index < len(source) and depth:
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        index += 1
    if depth:
        return None
    return match.group(1), source[start:index - 1]


def _parse_gg_m(body: str):
    """gg.m: switch по числу из s(hash) -> значение (0/1) или default."""
    init = re.search(r"(?:var|let|const)\s+(\w+)\s*=\s*(\d+)", body)
    if not init:
        return None
    var, default = init.group(1), int(init.group(2))
    cases: dict[int, int] = {}
    pending: list[int] = []
    for token in re.finditer(
            rf"case\s+(\d+)\s*:|\b{re.escape(var)}\s*=\s*(\d+)\s*;\s*break",
            body):
        if token.group(1) is not None:
            pending.append(int(token.group(1)))
        else:
            value = int(token.group(2))
            cases.update({number: value for number in pending})
            pending = []

    def m(value) -> int:
        return cases.get(int(value), default)
    return m


def _parse_gg_s(body: str, arg: str):
    """gg.s: hex-перестановка хвоста hash через regex + parseInt(..., 16)."""
    exec_match = re.search(
        rf"(\w+)\s*=\s*/(.+?)/\.exec\(\s*{re.escape(arg)}\s*\)", body, re.S)
    if not exec_match:
        return None
    var, pattern = exec_match.group(1), exec_match.group(2)
    parse = re.search(
        rf"parseInt\(\s*{re.escape(var)}\[(\d+)\]\s*\+\s*{re.escape(var)}"
        rf"\[(\d+)\]\s*,\s*16\s*\)", body)
    if not parse:
        return None
    order = (int(parse.group(1)), int(parse.group(2)))
    compiled = re.compile(pattern)

    def s(hash_: str) -> str:
        match = compiled.search(hash_)
        if not match:
            raise ValueError(f"hash {hash_!r} не подошёл под gg.s")
        return str(int("".join(match.group(i) for i in order), 16))
    return s


class Gg:
    """Разобранный gg.js: префикс CDN b, каталог s(hash), поддомен m(segment).

    gg.b меняется (каталог CDN), поэтому файл скачивается в рантайме.
    gg.m в живом файле - switch по числу из s(hash) и возвращает 0/1:
    номер поддомена площадки - 1 + m (w1/w2, a1/a2 для avif).
    """

    def __init__(self, b: str, s, m) -> None:
        self.b = b if b.endswith("/") else b + "/"
        self._s = s
        self._m = m

    def s(self, hash_: str) -> str:
        return self._s(str(hash_))

    def m(self, segment) -> int:
        return int(self._m(int(segment)))

    def subdomain(self, segment, *, avif: bool = False) -> str:
        return ("a" if avif else "w") + str(1 + self.m(segment))

    def media_url(self, hash_: str, *, hasavif: bool = False) -> str:
        """URL страницы: w/a-поддомен + b + s(hash)/hash + расширение."""
        segment = self.s(hash_)
        ext = "avif" if hasavif else "webp"
        return (f"https://{self.subdomain(segment, avif=hasavif)}"
                f".{HITOMI_CDN_DOMAIN}/{self.b}{segment}/{hash_}.{ext}")

    def thumbnail_url(self, hash_: str, *, ext: str = "webp",
                      size: str = "big") -> str:
        """URL превью: tn-хост, каталог по хвосту hash."""
        return (f"https://tn.{HITOMI_CDN_DOMAIN}/{ext}{size}tn/"
                f"{hash_[-1:]}/{hash_[-3:-1]}/{hash_}.{ext}")


def parse_gg(source) -> Gg:
    """gg.js -> Gg; неизвестная форма - честный ValueError (а не догадка)."""
    source = str(source or "")
    b_match = re.search(r"\bb\s*:\s*['\"]([^'\"]+)['\"]", source)
    m_parts = _js_function_body(source, "m")
    s_parts = _js_function_body(source, "s")
    m_fn = _parse_gg_m(m_parts[1]) if m_parts else None
    s_fn = _parse_gg_s(s_parts[1], s_parts[0]) if s_parts else None
    if not (b_match and m_fn and s_fn):
        raise ValueError("gg.js изменился: не разобраны b/s/m")
    return Gg(b_match.group(1), s_fn, m_fn)


_hitomi_gg: Gg | None = None


def fetch_hitomi_gg(settings: dict | None = None, *,
                    refresh: bool = False) -> Gg:
    """gg.js в рантайме: b меняется, поэтому кэш на процесс + refresh."""
    global _hitomi_gg
    if _hitomi_gg is None or refresh:
        payload = _hitomi_get(f"https://{HITOMI_DATA_HOST}/gg.js", settings)
        try:
            _hitomi_gg = parse_gg(payload.decode("utf-8", "replace"))
        except ValueError as exc:
            raise FetchError(str(exc), kind="empty") from exc
    return _hitomi_gg


def parse_nozomi(data) -> list[str]:
    """nozomi -> id галерей строками (big-endian int32, хвост отбрасывается)."""
    data = bytes(data or b"")
    count = len(data) // 4
    if not count:
        return []
    return [str(number) for number in struct.unpack(f">{count}I",
                                                    data[:count * 4])]


def hitomi_nozomi_path(area, name, language="all") -> str:
    """Путь nozomi: /<area>/<name>-<language>.nozomi (area опционален)."""
    name = to_text(name)
    if not name:
        raise ValueError("nozomi без имени не адресуется")
    language = to_text(language) or "all"
    parts = [f"{name}-{language}.nozomi"]
    area = to_text(area)
    if area:
        parts.insert(0, area)
    return "/" + "/".join(quote(part, safe=":") for part in parts)


def fetch_hitomi_nozomi(area, name, language="all",
                        settings: dict | None = None, *, start: int = 0,
                        count: int | None = None, stop=None) -> list[str]:
    """id галерей из nozomi: Range читает только нужный кусок списка."""
    if stop_requested(stop):
        raise Aborted()
    start = max(int(start or 0), 0)
    range_header = None
    if count is not None:
        count = max(int(count), 1)
        range_header = f"bytes={start * 4}-{(start + count) * 4 - 1}"
    elif start:
        range_header = f"bytes={start * 4}-"
    path = hitomi_nozomi_path(area, name, language)
    url = f"https://{HITOMI_DATA_HOST}{path}"
    return parse_nozomi(_hitomi_get(url, settings, range_header))


def fetch_hitomi_galleryinfo(gallery_id, settings: dict | None = None) -> dict:
    """Метаданные галереи: GET galleries/<id>.js (404 - удалена)."""
    gallery_id = metadata.hitomi_gallery_id(gallery_id)
    if not gallery_id:
        raise FetchError("Не id галереи Hitomi", kind="unsupported")
    payload = _hitomi_get(
        f"https://{HITOMI_DATA_HOST}/galleries/{gallery_id}.js", settings)
    try:
        return parse_galleryinfo(payload.decode("utf-8", "replace"))
    except ValueError as exc:
        raise FetchError(str(exc), kind="empty") from exc


def _hitomi_info(gallery: dict, gg: Gg) -> dict:
    """galleryinfo -> info-dict конвейера: страницы - файлы-изображения."""
    gallery_id = metadata.hitomi_gallery_id(gallery.get("id"))
    if not gallery_id:
        return {}
    files: list[dict] = []
    for item in gallery.get("files") or []:
        if not isinstance(item, dict):
            continue
        hash_ = to_text(item.get("hash"))
        if not hash_:
            continue
        hasavif = bool(item.get("hasavif"))
        files.append({
            "name": to_text(item.get("name")) or hash_,
            "hash": hash_,
            "width": to_int(item.get("width")),
            "height": to_int(item.get("height")),
            "ext": "avif" if hasavif else "webp",
            "kind": "image",
            "url": gg.media_url(hash_, hasavif=hasavif),
        })
    artists = [to_text(item.get("artist"))
               for item in gallery.get("artists") or []
               if isinstance(item, dict)]
    artist = next((name for name in artists if name), None)
    tags = [to_text(item.get("tag"))
            for item in gallery.get("tags") or []
            if isinstance(item, dict)]
    gtype = to_text(gallery.get("type"))
    title = (to_text(gallery.get("japanese_title"))
             or to_text(gallery.get("title")))
    info = {
        "id": gallery_id,
        "extractor": "hitomi",
        # Приоритет японского названия: оно оригинал, romaji - перевод.
        "title": title,
        "upload_date": iso_date(gallery.get("date")),
        "thumbnail": (gg.thumbnail_url(files[0]["hash"]) if files else None),
        "webpage_url": metadata.video_url("hitomi", gallery_id),
        "channel_id": metadata.hitomi_channel_id(artist),
        "channel": artist,
        "uploader": artist,
        "category": gtype,
        "language": to_text(gallery.get("language")),
        "files": files,
        "file_count": len(files),
        # Размер галереи = число страниц: из него же item_count плейлиста.
        "playlist_count": len(files),
        "tags": [tag for tag in tags if tag],
    }
    video = to_text(gallery.get("video"))
    if not video:
        filename = to_text(gallery.get("videofilename"))
        if filename:
            # Аниме: video бывает не назван, но имя файла есть - mp4
            # лежит на streaming-хосте по /videos/<имя>.
            video = (f"https://streaming.{HITOMI_CDN_DOMAIN}/videos/"
                     f"{quote(filename, safe='')}")
    if video:
        info["url"] = video
    elif files:
        info["url"] = files[0]["url"]
        info["media_kind"] = "image"
    if video or gtype == "anime":
        info.pop("media_kind", None)     # аниме - видеодорожка
    return info


def _hitomi_video_info(classified: dict, settings: dict | None) -> dict:
    """Одна галерея - info-dict для _snapshot_video и refresh метаданных."""
    gallery = fetch_hitomi_galleryinfo(classified.get("video_id"), settings)
    info = _hitomi_info(gallery, fetch_hitomi_gg(settings))
    if not info:
        raise FetchError("Hitomi не вернул описание галереи", kind="empty")
    return info


def _snapshot_hitomi(url: str, kind: str, settings: dict | None,
                     on_progress, stop) -> dict:
    """Канал/каталог Hitomi: nozomi-список id -> страницы галерей."""
    target = metadata.hitomi_list_target(url)
    if not target:
        raise FetchError("Ссылка не оказалась каталогом Hitomi",
                         kind="unsupported")
    area, name, language = target
    ids = fetch_hitomi_nozomi(area, name, language, settings, stop=stop)
    if not ids:
        raise FetchError("Каталог Hitomi пуст", kind="empty")
    gg = fetch_hitomi_gg(settings)
    entries: list[dict] = []
    seen: set[str] = set()
    total = len(ids)
    for index, gallery_id in enumerate(ids, start=1):
        if stop_requested(stop):
            raise Aborted()
        if gallery_id not in seen:
            seen.add(gallery_id)
            try:
                gallery = fetch_hitomi_galleryinfo(gallery_id, settings)
            except FetchError as exc:
                if exc.kind != "unavailable":
                    raise
                gallery = None    # удалённую галерею каталог всё ещё помнит
            info = _hitomi_info(gallery, gg) if gallery else {}
            if info:
                entries.append(flat_entry(info, len(entries) + 1,
                                          platform="hitomi"))
        if on_progress:
            on_progress(index, total)
    if not entries:
        raise FetchError("Каталог пуст или все галереи недоступны",
                         kind="empty")
    playlist_info = {"id": f"{area}:{name}:{language}", "title": name,
                     "webpage_url": url, "playlist_count": total}
    if area == "artist":
        playlist_info.update({"channel_id": metadata.hitomi_channel_id(name),
                              "channel": name, "uploader": name})
    playlist = normalize_playlist(
        playlist_info, kind=("uploads" if kind == "channel" else "tag"),
        platform="hitomi")
    return {"playlist": playlist, "entries": entries,
            "total": total, "url": url}


def fetch_hitomi_listing(url: str, *, settings: dict | None = None,
                         on_progress=None, stop=None) -> dict:
    """Каталог тега/серии/персонажа/... Hitomi - снапшот в общем формате.

    add-flow каталоги пока не принимает (SUPPORTED - playlist/channel/
    video), поэтому classify честно отдаёт tag; адаптер же список умеет.
    """
    return _snapshot_hitomi(url, "tag", settings, on_progress, stop)


@contextlib.contextmanager
def _account_cookiefile(account_id):
    """Куки аккаунта источника на время снапшота (см. google_auth).

    Копия на диске живёт ровно столько, сколько идёт запрос.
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


def fetch_snapshot(url: str, *, settings: dict | None = None,
                   on_progress=None, stop=None,
                   account_id: str | None = None, log=None,
                   attempt_chain: bool = False) -> dict:
    """Снять снапшот источника: метаданные + все записи. Ничего не пишет.

    on_progress(got, total) - сколько записей уже получено (total может быть
        0, пока площадка не назвала размер списка);
    stop - threading.Event: проверяется между чанками, при срабатывании
        бросает Aborted (частично собранный снапшот выбрасывается);
    account_id - аккаунт Google источника: «подтвердите, что не бот»
        проходится от имени привязанной учётки;
    log - журнал приложения: ход каждой дороги выкачки виден в нём (M13);
    attempt_chain - прогнать цепочку дорог заново, без кэша выигравшей
        дороги площадки (M13).
    """
    info = classify(url)
    kind = info.get("kind")
    platform = str(info.get("platform") or PLATFORM)
    if kind not in SUPPORTED:
        raise FetchError(
            "Поддерживаются ссылки на плейлист, канал и одиночное видео",
            kind="unsupported")
    if kind == "video":
        return _snapshot_video(url, platform=platform, settings=settings,
                               on_progress=on_progress, stop=stop,
                               account_id=account_id, log=log,
                               attempt_chain=attempt_chain)
    if platform in KEMONO_PLATFORMS:
        # Kemono-канал: свой HTTP JSON адаптер; куки аккаунта не нужны
        # (account=False в реестре площадок).
        return _snapshot_kemono(url, platform, info, settings=settings,
                                on_progress=on_progress, stop=stop)
    if platform == "hitomi":
        # Hitomi-канал (артист): nozomi-список -> страницы галерей.
        return _snapshot_hitomi(url, kind, settings, on_progress, stop)

    with _account_cookiefile(account_id) as cookiefile:
        return _snapshot(url, kind, platform=platform, settings=settings,
                         on_progress=on_progress, stop=stop,
                         cookiefile=cookiefile, log=log,
                         attempt_chain=attempt_chain)


def _snapshot_video(url: str, *, platform: str, settings: dict | None,
                    on_progress, stop, account_id: str | None,
                    log=None, attempt_chain: bool = False) -> dict:
    """Одиночное видео: снапшот ИЗ ОДНОЙ записи (тот же формат).

    Формат не меняется (playlist + entries) - весь дальнейший конвейер
    (plan_diff/commit_plan/синки) работает как для плейлиста, просто
    план содержит одно видео. Запрос - полный (fetch_video): карточка
    получает лайки/дату/описание сразу, а не после «Обновить
    метаданные». noplaylist гарантирует, что &list= в ссылке не
    развернёт весь плейлист.
    """
    # Куки аккаунта источника на время запроса: приватное/возрастное
    # видео добавляется только под входом, иначе площадка отказывает.
    with _account_cookiefile(account_id) as cookiefile:
        info = fetch_video(url, settings=settings, stop=stop,
                           cookiefile=cookiefile, log=log,
                           attempt_chain=attempt_chain)
    video_id = to_text(info.get("id") or "")
    if not video_id:
        raise FetchError("площадка не вернула описание видео", kind="empty")
    playlist = normalize_playlist(info, kind="video", platform=platform)
    entry = flat_entry(info, position=1, platform=platform)
    if on_progress:
        on_progress(1, 1)               # фиксированная форма: 1 из 1
    return {"playlist": playlist, "entries": [entry],
            "total": 1, "url": url}


def _snapshot(url: str, kind: str, *, platform: str,
              settings: dict | None,
              on_progress, stop, cookiefile, log=None,
              attempt_chain: bool = False) -> dict:
    delay = max(int((settings or {}).get("delay_ms") or 0), 0) / 1000.0
    # Размер чанка зависит от глубины: полный режим берёт по 25 записей
    # (каждая - отдельный тяжёлый запрос), быстрый - по 100.
    chunk_size = (CHUNK if str((settings or {}).get("sync_depth") or "full")
                  == "fast" else DEEP_CHUNK)

    # Первый чанк приносит и метаданные плейлиста, и первые записи.
    head = _extract(url, f"1-{chunk_size}", settings, cookiefile,
                    log=log, stop=stop, attempt_chain=attempt_chain)
    if not isinstance(head, dict) or head.get("_type") not in ("playlist", None):
        raise FetchError("Ссылка не оказалась плейлистом или каналом")

    playlist_id = str(head.get("id") or "")
    playlist = normalize_playlist(
        head, platform=platform,
        kind=("uploads" if kind == "channel"
              else ("remote" if platform != PLATFORM
                    else metadata.playlist_kind(playlist_id))))
    total = int(head.get("playlist_count") or 0)

    playlist_channel = playlist.get("channel")
    entries = _collect(head.get("entries"), playlist_channel, start=1,
                       platform=platform)
    got = len(entries)
    if on_progress:
        on_progress(got, total)

    # Последующие чанки идут по канонической ссылке: параметр si и прочий
    # мусор из адреса пользователя только мешает пагинации (канонизация
    # youtube-специфична: у других площадок своя механика пагинации).
    request_url = url
    if platform == PLATFORM and metadata.classify_url(url)["playlist_id"]:
        request_url = ("https://www.youtube.com/playlist?list="
                       + metadata.classify_url(url)["playlist_id"])

    start = got + 1
    chunks = 0
    while True:
        if stop is not None and stop.is_set():
            raise Aborted()
        if total and got >= total:
            break
        if chunks >= MAX_CHUNKS:
            break
        if delay:
            time.sleep(delay)
        chunk = _extract(request_url, f"{start}-{start + chunk_size - 1}",
                         settings, cookiefile)
        chunk_entries = _collect(chunk.get("entries") if isinstance(chunk, dict) else None,
                                 playlist_channel, start=start,
                                 platform=platform)
        chunks += 1
        if not chunk_entries:
            break
        entries.extend(chunk_entries)
        got = len(entries)
        if on_progress:
            on_progress(got, total)
        # Меньше, чем просили, - конец списка. Ровно chunk_size может значить
        # и конец, и просто границу: тогда решит следующий (пустой) запрос.
        if len(chunk_entries) < chunk_size:
            break
        start = got + 1

    if not entries:
        raise FetchError("Плейлист пуст или все записи недоступны")

    return {"playlist": playlist, "entries": entries,
            "total": total or len(entries), "url": request_url}


def _collect(raw_entries, playlist_channel: dict | None, start: int,
             platform: str = PLATFORM) -> list[dict]:
    """Записи из yt-dlp -> нормализованный вид, с наследованием автора.

    У канала записи приходят БЕЗ channel/channel_id (yt-dlp не повторяет
    автора для каждого видео загрузок) - без наследования такие видео
    оказывались бы «без автора» и не собирались в дерево «Каналы».
    """
    out: list[dict] = []
    seen: set[str] = set()
    position = start
    for raw in (raw_entries or []):
        item = flat_entry(raw, position, platform=platform)
        position += 1
        remote_id = item.get("remote_id")
        if remote_id:
            if remote_id in seen:
                continue        # дубль в списке: позиции сдвигаем, копию не берём
            seen.add(remote_id)
        elif item.get("unavailable"):
            # Приватное/удалённое остаётся «дыркой»: попадёт в счётчик
            # «пропущено» диалога и не создаст строку в БД.
            pass
        if not item.get("channel") and playlist_channel:
            item["channel"] = playlist_channel
        out.append(item)
    return out
