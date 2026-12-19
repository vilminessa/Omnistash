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
import html
import http.cookiejar
import json
import re
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import (parse_qsl, quote, urlencode, urlsplit,
                          urlunsplit)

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
SUPPORTED = ("playlist", "channel", "video", "tag")
# Таймаут одного HTTP-запроса адаптеров (секунды). Тот же, что у yt-dlp-пути
# (opts socket_timeout = 25): отдельной настройки в схеме нет, а читать
# несуществующий ключ - ложь.
HTTP_TIMEOUT = 25.0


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
        (app/data_api.py);
      unsupported - ссылка/страница не поддержана адаптером: это не сетевой
        отказ, повтор не поможет; нужна другая ссылка или обновление
        адаптера.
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


def _http_timeout() -> float:
    """Таймаут HTTP-адаптеров: одна константа на все площадки."""
    return float(HTTP_TIMEOUT)


def _cookie_header(cookiefile, host: str) -> str | None:
    """Cookie-заголовок из Netscape-файла для хоста (None - кук нет).

    Куки аккаунта и файла - обычный Netscape txt; домен сверяется
    конечным сравнением, как у реестра площадок. Битый или чужой файл -
    честно без кук: чтение не должно падать из-за формата.
    """
    path = to_text(cookiefile)
    host = to_text(host) or ""
    if not path or not host:
        return None
    try:
        jar = http.cookiejar.MozillaCookieJar(path)
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, http.cookiejar.LoadError):
        return None
    pairs = []
    for cookie in jar:
        domain = (cookie.domain or "").lstrip(".").lower()
        if domain and (host == domain or host.endswith("." + domain)):
            pairs.append(f"{cookie.name}={cookie.value}")
    return "; ".join(pairs) if pairs else None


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
    if (classified.get("platform") == "hentaichan"
            and classified.get("kind") == "video"):
        # HentaiChan: свой HTTP-парсер HTML/RSC; /read/* не запрашивается.
        return _hentaichan_video_info(classified, settings,
                                      cookiefile=cookiefile)
    if (classified.get("platform") == "pixiv"
            and classified.get("kind") == "video"):
        # Pixiv: свой HTTP JSON адаптер AJAX API вместо yt-dlp.
        return _pixiv_video_info(classified, settings, cookiefile)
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
    return metadata.classify_url(url)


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


def _kemono_get(url: str, platform: str, settings: dict | None = None):
    """JSON с площадки; отказы - FetchError с честным kind."""
    _kemono_pause()
    try:
        with _kemono_open(url, kemono_headers(platform),
                          _http_timeout()) as got:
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
                 on_progress=None, stop=None, *, offset: int = 0,
                 limit: int = 0) -> list[dict]:
    """Посты offset-страницами по KEMONO_PAGE (оба конверта).

    offset/limit - окно одного листа каталога: читаются только страницы
    окна (limit=0 - весь список, как у снапшотов). Собирается не меньше
    limit постов (страница площадки крупнее окна) - обрезку делает
    вызывающий, чтобы видеть, осталось ли что-то за окном.

    short page = конец списка: итог площадки для этого не нужен (у
    pawchive его нет вовсе), а count у kemono урезан.
    """
    posts: list[dict] = []
    total = 0
    offset = max(int(offset or 0), 0)
    limit = max(int(limit or 0), 0)
    for _ in range(KEMONO_MAX_PAGES):
        if stop_requested(stop):
            raise Aborted()
        data = _kemono_get(url_of(offset), platform, settings)
        got, declared = _kemono_page_posts(data)
        if declared:
            total = declared
        posts.extend(got)
        offset += len(got)
        if on_progress:
            on_progress(len(posts), total)
        if len(got) < KEMONO_PAGE:
            break
        if limit and len(posts) >= limit:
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
                         stop=None, *, offset: int = 0,
                         limit: int = 0) -> list[dict]:
    """Все посты канала (offset-пагинация по 50; offset/limit - окно)."""
    return _kemono_list(
        lambda at: _kemono_user_api(platform, service, creator, offset=at),
        platform, settings, on_progress, stop, offset=offset, limit=limit)


def kemono_tag_posts(platform: str, tag: str, settings: dict | None = None,
                     on_progress=None, stop=None, *, offset: int = 0,
                     limit: int = 0) -> list[dict]:
    """Посты тега (offset-пагинация; offset/limit - окно одного листа)."""
    return _kemono_list(
        lambda at: _kemono_posts_api(platform, tag=tag, offset=at),
        platform, settings, on_progress, stop, offset=offset, limit=limit)


def kemono_search_posts(platform: str, query: str,
                        settings: dict | None = None,
                        on_progress=None, stop=None, *, offset: int = 0,
                        limit: int = 0) -> list[dict]:
    """Посты поиска (offset-пагинация; offset/limit - окно одного листа)."""
    return _kemono_list(
        lambda at: _kemono_posts_api(platform, query=query, offset=at),
        platform, settings, on_progress, stop, offset=offset, limit=limit)


def kemono_recent_posts(platform: str, settings: dict | None = None,
                        on_progress=None, stop=None, *, offset: int = 0,
                        limit: int = 0) -> list[dict]:
    """Свежие посты площадки без тега/запроса (общий листинг /posts)."""
    return _kemono_list(
        lambda at: _kemono_posts_api(platform, offset=at),
        platform, settings, on_progress, stop, offset=offset, limit=limit)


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
    # videos - отдельный массив конверта поста (kemono_post его сливает в
    # post): без этого видео-файл не попадал в files записи.
    videos = post.get("videos")
    if isinstance(videos, list):
        raw.extend(item for item in videos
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


def kemono_primary(files: list[dict]) -> dict | None:
    """Главный медиа-файл поста (публичная точка для качалки).

    Порядок тот же, что у карточки поста: video -> audio -> image -> text.
    """
    return _kemono_primary(files)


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
                         page: int = 1, limit: int = 0,
                         settings: dict | None = None, on_progress=None,
                         stop=None) -> dict:
    """Посты тега/поиска/свежие - снапшот в общем формате.

    page/limit - окно листа каталога (limit=0 - весь список): ответ несёт
    has_more («за окном что-то осталось») и саму страницу. Без тега и
    запроса - общий листинг /posts (свежие посты площадки).

    Тег add-flow принимает как обычный источник (fetch_snapshot ->
    _snapshot_tag); поиск остаётся точкой входа каталога.
    """
    platform = str(platform or "").lower()
    if platform not in KEMONO_PLATFORMS:
        raise FetchError(f"Не Kemono-площадка: {platform}",
                         kind="unsupported")
    tag = str(tag or "").strip()
    query = str(query or "").strip()
    page = max(int(page or 1), 1)
    limit = max(int(limit or 0), 0)
    offset = (page - 1) * limit if limit else 0
    window = limit + 1 if limit else 0      # +1: видно, есть ли продолжение
    if tag:
        posts = kemono_tag_posts(platform, tag, settings,
                                 on_progress=on_progress, stop=stop,
                                 offset=offset, limit=window)
        remote_id, title, kind = "tag:" + tag, "#" + tag, "tag"
        page_url = f"{_kemono_base(platform)}/posts?tag=" + quote(tag, safe="")
    elif query:
        posts = kemono_search_posts(platform, query, settings,
                                    on_progress=on_progress, stop=stop,
                                    offset=offset, limit=window)
        remote_id, title, kind = "q:" + query, query, "search"
        page_url = f"{_kemono_base(platform)}/posts?q=" + quote(query, safe="")
    else:
        posts = kemono_recent_posts(platform, settings,
                                    on_progress=on_progress, stop=stop,
                                    offset=offset, limit=window)
        remote_id, title, kind = "listing", "Свежие посты", "remote"
        page_url = f"{_kemono_base(platform)}/posts"
    has_more = bool(limit) and len(posts) > limit
    if limit:
        posts = posts[:limit]
    playlist = normalize_playlist(
        {"id": remote_id, "title": title, "webpage_url": page_url},
        kind=kind, platform=platform)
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
            "total": len(entries), "url": page_url,
            "has_more": has_more, "page": page}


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
HITOMI_INTERVAL = 1.0      # секунд между запросами: не чаще 1 rps
HITOMI_NOZOMI_CHUNK = 1000  # id за один Range-запрос nozomi (4 байта на id)
HITOMI_NOZOMI_MAX_CHUNKS = 10_000  # потолок кусков: защита от вечного цикла

_hitomi_last_request = 0.0


def _hitomi_pause() -> None:
    """Не чаще HITOMI_INTERVAL: вежливость к площадке и её CDN."""
    global _hitomi_last_request
    if HITOMI_INTERVAL > 0:
        wait = HITOMI_INTERVAL - (time.monotonic() - _hitomi_last_request)
        if wait > 0:
            time.sleep(wait)
    _hitomi_last_request = time.monotonic()


def hitomi_headers(range_header: str | None = None) -> dict:
    """Заголовки Hitomi: Referer обязателен для CDN, Range - для списков."""
    headers = {"User-Agent": HITOMI_USER_AGENT, "Referer": HITOMI_REFERER}
    if range_header:
        headers["Range"] = range_header
    return headers


def _hitomi_open(url: str, headers: dict, timeout: float):
    """Один HTTP-запрос (тесты подменяют сеть здесь, не трогая urllib)."""
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _hitomi_get(url: str, settings: dict | None = None,
                range_header: str | None = None) -> bytes:
    """Байты с Hitomi; 404 - галерея удалена, 403/429 - блокировка."""
    _hitomi_pause()
    try:
        with _hitomi_open(url, hitomi_headers(range_header),
                          _http_timeout()) as got:
            return got.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()       # тело ошибки не читаем: не держим ответ открытым
        if code == 416 and range_header:
            # Range за концом файла: сервер честно говорит «здесь пусто» -
            # это конец списка, а не блокировка.
            return b""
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


def fetch_hitomi_nozomi_all(area, name, language="all",
                            settings: dict | None = None, *,
                            stop=None) -> list[str]:
    """Весь nozomi Range-кусками: большой каталог не тянется одним ответом.

    Сервер может игнорировать Range и отдавать один и тот же кусок снова -
    тогда цикл останавливается по повтору первого id (или по куску длиннее
    запрошенного), а не крутится вечно на кратном чанку размере.
    """
    ids: list[str] = []
    start = 0
    first_id: str | None = None
    for _ in range(HITOMI_NOZOMI_MAX_CHUNKS):
        if stop_requested(stop):
            raise Aborted()
        chunk = fetch_hitomi_nozomi(area, name, language, settings,
                                    start=start, count=HITOMI_NOZOMI_CHUNK)
        if not chunk:
            break                    # конец списка (в т.ч. 416 за концом)
        if first_id is not None and chunk[0] == first_id:
            break                    # Range проигнорирован: кусок повторён
        first_id = chunk[0]
        ids.extend(chunk)
        if len(chunk) > HITOMI_NOZOMI_CHUNK:
            break                    # Range проигнорирован: отдан весь список
        if len(chunk) != HITOMI_NOZOMI_CHUNK:
            break                    # последний неполный кусок
        start += len(chunk)
    return ids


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
                     on_progress, stop, *, page: int = 1,
                     limit: int = 0) -> dict:
    """Канал/каталог Hitomi: nozomi-список id -> страницы галерей.

    page/limit - окно одного листа каталога: nozomi читается Range-запросом
    от начала (окно не зависит от того, уважает ли сервер Range), has_more
    честно говорит, осталось ли что-то за окном. limit=0 - весь список
    (снапшоты канала).
    """
    target = metadata.hitomi_list_target(url)
    if not target:
        raise FetchError("Ссылка не оказалась каталогом Hitomi",
                         kind="unsupported")
    area, name, language = target
    page = max(int(page or 1), 1)
    limit = max(int(limit or 0), 0)
    has_more = False
    if limit:
        start = (page - 1) * limit
        ids = fetch_hitomi_nozomi(area, name, language, settings, start=0,
                                  count=start + limit + 1, stop=stop)
        has_more = len(ids) > start + limit
        ids = ids[start:start + limit]
        total = 0                 # итог nozomi в окне не назван
    else:
        ids = fetch_hitomi_nozomi_all(area, name, language, settings,
                                      stop=stop)
        total = len(ids)
    if not ids:
        raise FetchError("Каталог Hitomi пуст", kind="empty")
    gg = fetch_hitomi_gg(settings)
    entries: list[dict] = []
    seen: set[str] = set()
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
                     "webpage_url": url, "playlist_count": total or None}
    if area == "artist":
        playlist_info.update({"channel_id": metadata.hitomi_channel_id(name),
                              "channel": name, "uploader": name})
    playlist = normalize_playlist(
        playlist_info, kind=("uploads" if kind == "channel" else "tag"),
        platform="hitomi")
    return {"playlist": playlist, "entries": entries,
            "total": total or len(entries), "url": url,
            "has_more": has_more, "page": page}


def fetch_hitomi_listing(url: str, *, settings: dict | None = None,
                         on_progress=None, stop=None, page: int = 1,
                         limit: int = 0) -> dict:
    """Каталог тега/серии/персонажа/... Hitomi - снапшот в общем формате.

    page/limit - окно листа каталога (limit=0 - весь список): карточки
    страницы собираются из окна nozomi, has_more говорит, есть ли дальше.
    add-flow принимает каталог как источник тега (fetch_snapshot ->
    _snapshot_tag).
    """
    return _snapshot_hitomi(url, "tag", settings, on_progress, stop,
                            page=page, limit=limit)


# ---------------------------------------------------------------------- #
#  HentaiChan (hentaichan.cc): HTTP-адаптер HTML/RSC (Next.js + Cloudflare)
# ---------------------------------------------------------------------- #
# Официального API у площадки нет: данные лежат в HTML и в RSC-payload
# Next.js (`self.__next_f.push([1,"..."])`; при запросе ?_rsc + RSC: 1 -
# text/x-component). Разбор - по КЛЮЧАМ ДАННЫХ (mangaId, publicVideoId,
# jpegUrl, translationId и т. п.), а не по хэшированным CSS-классам:
# классы пересобираются при каждом релизе фронта, ключи данных - контракт.
# Читалка /read/* запрещена robots.txt: адаптер её НЕ запрашивает.
#
# Медиа - на CDN cdn.hentaichan.cc: видео <uuid>.mp4 (Range 206,
# accept-ranges), картинки .avif + рендиции renditions/<uuid>/v1/gen-*.avif
# и gen-jpg.jpg, обложки манги cover-{xs,sm,md,lg,xl}.avif.

HENTAICHAN_FRONT = "https://hentaichan.cc"
HENTAICHAN_CDN = "https://cdn.hentaichan.cc"
HENTAICHAN_USER_AGENT = KEMONO_USER_AGENT
HENTAICHAN_INTERVAL = 1.0    # секунд между запросами: вежливость к площадке
HENTAICHAN_PAGE = 25         # карточек на странице каталога (наблюдено)
HENTAICHAN_MAX_PAGES = 200   # защита от зацикливания пагинации
HENTAICHAN_COVER_SIZES = ("xs", "sm", "md", "lg", "xl")
HENTAICHAN_GEN_SIZES = ("sm", "md", "lg")

_hentaichan_last_request = 0.0


def _hentaichan_pause() -> None:
    """Не чаще HENTAICHAN_INTERVAL: вежливость к площадке."""
    global _hentaichan_last_request
    if HENTAICHAN_INTERVAL > 0:
        wait = HENTAICHAN_INTERVAL - (time.monotonic()
                                      - _hentaichan_last_request)
        if wait > 0:
            time.sleep(wait)
    _hentaichan_last_request = time.monotonic()


def hentaichan_headers(rsc: bool = False, cookie: str | None = None) -> dict:
    """Заголовки запроса: честный UA; для RSC-payload - ещё RSC: 1.

    cookie - готовый Cookie-заголовок из кук аккаунта/файла (если есть).
    """
    headers = {"User-Agent": HENTAICHAN_USER_AGENT,
               "Accept": ("text/x-component" if rsc
                          else "text/html,application/xhtml+xml")}
    if rsc:
        headers["RSC"] = "1"
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _hentaichan_open(url: str, headers: dict, timeout: float):
    """Один HTTP-запрос (тесты подменяют сеть здесь, не трогая urllib)."""
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _hentaichan_get(url: str, settings: dict | None = None, *,
                    rsc: bool = False, cookiefile=None) -> str:
    """HTML/RSC с площадки; отказы - FetchError с честным kind.

    404 - страница удалена (unavailable); 403/429 - Cloudflare или лимит
    (blocked); 5xx - сеть (network); обрыв/таймаут - blocked. Битый ответ
    разбирается вызывающим и становится empty.

    cookiefile - куки аккаунта на время запроса (Netscape txt); если его
    нет - берётся настройка cookies_file. Куки чужих доменов не шлются.
    """
    _hentaichan_pause()
    cookie = _cookie_header(cookiefile or (settings or {}).get("cookies_file"),
                            "hentaichan.cc")
    try:
        with _hentaichan_open(url, hentaichan_headers(rsc, cookie),
                             _http_timeout()) as got:
            payload = got.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()       # тело ошибки не читаем: не держим ответ открытым
        if code == 404:
            raise FetchError(
                "Площадка не нашла страницу (404): удалена или ссылка "
                "неверна", kind="unavailable") from exc
        if code in (403, 429):
            raise FetchError(
                f"Площадка отклонила запрос ({code}) - Cloudflare или "
                "лимит: подождите или смените сеть", kind="blocked") from exc
        raise FetchError(f"Площадка ответила ошибкой {code}: {exc.reason}",
                         kind="network" if code >= 500 else "blocked") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        detail = clean_text(getattr(exc, "reason", exc))
        raise FetchError(f"Площадка не ответила: {detail}",
                         kind="blocked") from exc
    return payload.decode("utf-8", "replace")


# ---------------------------- разбор HTML/RSC --------------------------- #

_NEXT_PUSH_RE = re.compile(r"self\.__next_f\.push\((\[.*?\])\)\s*</script>",
                           re.S)
_LD_RE = re.compile(
    r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
    re.S | re.I)
_ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$")


def hentaichan_payload(text) -> str:
    """Next.js payload из HTML: склейка self.__next_f.push([1,"..."]).

    Голый RSC-ответ (text/x-component) возвращается как есть - разбор
    один и тот же, источник данных не важен.
    """
    text = str(text or "")
    chunks = _NEXT_PUSH_RE.findall(text)
    parts = []
    for chunk in chunks:
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        if len(data) >= 2 and isinstance(data[1], str):
            parts.append(data[1])
    return "".join(parts) if parts else text


def _hentaichan_rows(text: str) -> str:
    """Строки RSC с раскрытыми JSON-строками (Next.js кодирует данные дважды).

    Строка потока - "<id>:<payload>"; payload-строка - это JSON-текст
    (кавычка + экранированный JSON): декодируем её ещё раз, иначе вложенные
    объекты остаются с \\" и не разбираются. Прочие строки не трогаем.
    """
    out = []
    for line in text.splitlines():
        match = re.match(r"^[0-9a-f]+:(.*)$", line)
        content = match.group(1) if match else line
        if content.startswith('"'):
            try:
                content = json.loads(content)
            except json.JSONDecodeError:
                content = line
        out.append(content if isinstance(content, str) else line)
    return "\n".join(out)


def _json_objects(text: str) -> list:
    """JSON-объекты текста (RSC/HTML) по порядку; вложенное - обходом."""
    decoder = json.JSONDecoder()
    out = []
    index = 0
    while True:
        index = text.find("{", index)
        if index < 0:
            return out
        try:
            value, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            index += 1
            continue
        out.append(value)
        index = end


def _walk_dicts(value):
    """Все словари значения: родитель раньше детей (порядок документа)."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk_dicts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_dicts(item)


def _hentaichan_dicts(text: str) -> list[dict]:
    """Все словари страницы: HTML-payload, RSC-строки, вложенные объекты."""
    payload = _hentaichan_rows(hentaichan_payload(text))
    out: list[dict] = []
    for value in _json_objects(payload):
        out.extend(_walk_dicts(value))
    return out


def _hentaichan_ld(text: str) -> list[dict]:
    """JSON-LD блоки страницы (Book/VideoObject) - запасное описание."""
    out = []
    for match in _LD_RE.finditer(str(text or "")):
        try:
            data = json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            continue
        for item in (data if isinstance(data, list) else [data]):
            if isinstance(item, dict):
                out.append(item)
    return out


def _hentaichan_meta(text: str, key: str) -> str | None:
    """<meta property|name="key" content="..."> (og:title и т. п.)."""
    for tag in re.findall(r"<meta\b[^>]*>", str(text or ""), re.I):
        attrs = dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))
        if attrs.get("property") == key or attrs.get("name") == key:
            return html.unescape(attrs.get("content") or "") or None
    return None


def _hentaichan_title_tag(text: str) -> str | None:
    """<title> страницы (запасное название, если данных нет)."""
    match = re.search(r"<title[^>]*>(.*?)</title>", str(text or ""),
                      re.S | re.I)
    if not match:
        return None
    return html.unescape(match.group(1)).strip() or None


def _hentaichan_first(dicts: list[dict], *keys, where=None):
    """Первое непустое поле из keys по словарям (where - фильтр словаря)."""
    for item in dicts:
        if where is not None and not where(item):
            continue
        for key in keys:
            value = item.get(key)
            if value not in (None, "", [], {}):
                return value
    return None


def _iso_duration_seconds(value) -> int | None:
    """ISO-8601 длительность ("PT1M30S") -> секунды (LD площадки)."""
    text = to_text(value)
    if not text:
        return None
    match = _ISO_DURATION_RE.match(text)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (int(days or 0) * 86400 + int(hours or 0) * 3600
             + int(minutes or 0) * 60 + float(seconds or 0))
    return int(total) if total else None


def _hentaichan_srcset(value) -> list[str]:
    """URL'ы из srcSet "url 320w, url 640w" (порядок сохраняется)."""
    out: list[str] = []
    for part in str(value or "").split(","):
        url = part.strip().split(" ")[0]
        if url and url not in out:
            out.append(url)
    return out


# ------------------------------- медиа ---------------------------------- #

def hentaichan_media_url(value, *, cdn: bool = True) -> str | None:
    """URL медиа: абсолютный как есть, относительный - от CDN площадки."""
    value = to_text(value)
    if not value:
        return None
    if value.startswith("//"):
        return "https:" + value
    if value.startswith(("http://", "https://")):
        return value
    base = HENTAICHAN_CDN if cdn else HENTAICHAN_FRONT
    return base.rstrip("/") + "/" + value.lstrip("/")


def hentaichan_cover_url(file_id, size: str = "md") -> str | None:
    """Обложка манги: renditions/<uuid>/v1/cover-<size>.avif."""
    file_id = to_text(file_id)
    size = to_text(size) or "md"
    if not file_id or size not in HENTAICHAN_COVER_SIZES:
        return None
    return f"{HENTAICHAN_CDN}/renditions/{file_id}/v1/cover-{size}.avif"


def hentaichan_gen_url(file_id, size: str = "md",
                      fmt: str = "avif") -> str | None:
    """Рендиция картинки: renditions/<uuid>/v1/gen-<size>.avif / gen-jpg.jpg."""
    file_id = to_text(file_id)
    fmt = (to_text(fmt) or "avif").lower()
    if not file_id:
        return None
    if fmt == "jpg":
        return f"{HENTAICHAN_CDN}/renditions/{file_id}/v1/gen-jpg.jpg"
    size = to_text(size) or "md"
    if size not in HENTAICHAN_GEN_SIZES:
        return None
    return f"{HENTAICHAN_CDN}/renditions/{file_id}/v1/gen-{size}.avif"


def _hentaichan_cover_from_srcset(value) -> str | None:
    """Лучшая обложка из srcSet: cover-md, иначе первый URL."""
    urls = _hentaichan_srcset(value)
    for preferred in ("cover-md.avif", "cover-sm.avif", "cover-lg.avif"):
        for url in urls:
            if url.endswith(preferred):
                return url
    return urls[0] if urls else None


# ------------------------------ парсеры --------------------------------- #
# Каждый парсер принимает HTML ИЛИ голый RSC-текст и возвращает поля по
# ключам данных; неизвестное - None, а не догадка.

def parse_hentaichan_video(text: str) -> dict:
    """Страница /videos/<uuid> -> поля видео.

    Основной объект - запись с videos[] (id, url, posterUrl, previewUrl,
    width, height, duration), рядом likes/dislikes/userReaction и
    originalPrompt; публичный id - в recipient.publicVideoId. JSON-LD
    VideoObject дополняет title/description/uploadDate/thumbnailUrl/contentUrl.
    """
    dicts = _hentaichan_dicts(text)
    ld_video = next((item for item in _hentaichan_ld(text)
                     if str(item.get("@type")) == "VideoObject"), {})
    main = next((item for item in dicts
                 if isinstance(item.get("videos"), list) and item["videos"]),
                None) or {}
    recipient = next((item for item in dicts
                      if to_text(item.get("publicVideoId"))), {})
    media = next((item for item in main.get("videos") or []
                  if isinstance(item, dict)), {})
    public_id = (to_text(recipient.get("publicVideoId"))
                 or to_text(main.get("id")))
    if not public_id:
        return {}
    content_url = (hentaichan_media_url(ld_video.get("contentUrl"))
                   or hentaichan_media_url(media.get("url")))
    duration = to_int(media.get("duration"))
    if duration is None:
        duration = _iso_duration_seconds(ld_video.get("duration"))
    return {
        "public_video_id": public_id,
        "title": (to_text(main.get("title"))
                  or to_text(ld_video.get("name"))
                  or _hentaichan_meta(text, "og:title")
                  or _hentaichan_title_tag(text)),
        "description": (to_text(main.get("description"))
                        or to_text(ld_video.get("description"))
                        or _hentaichan_meta(text, "og:description")
                        or to_text(main.get("originalPrompt"))),
        "upload_date": (to_text(ld_video.get("uploadDate"))
                        or to_text(_hentaichan_first(dicts, "uploadDate"))),
        "thumbnail_url": (hentaichan_media_url(ld_video.get("thumbnailUrl"))
                          or hentaichan_media_url(media.get("posterUrl"))
                          or _hentaichan_meta(text, "og:image")),
        "content_url": content_url,
        "duration": duration,
        "width": to_int(media.get("width")),
        "height": to_int(media.get("height")),
        "quality": to_text(media.get("quality")),
        "poster_url": hentaichan_media_url(media.get("posterUrl")),
        "preview_url": hentaichan_media_url(media.get("previewUrl")),
        "likes": to_int(main.get("likes")),
        "dislikes": to_int(main.get("dislikes")),
        "user_reaction": main.get("userReaction"),
        "videos": [item for item in main.get("videos") or []
                   if isinstance(item, dict)],
        "recipient": ({key: recipient.get(key)
                       for key in ("id", "kind", "name", "subtitle")}
                      if recipient else {}),
        "neighbours_promise": to_text(main.get("neighboursPromise")),
    }


def parse_hentaichan_image(text: str) -> dict:
    """Страница /images/<uuid> -> поля картинки.

    Обёртка записи: {id: <uuid>, images: [...], likes, dislikes,
    userReaction, originalPrompt}; картинка: {fileId, url, width, height,
    srcSet, backdropUrl, jpegUrl}. Теги - объекты {name, slug} в props.tags.
    """
    dicts = _hentaichan_dicts(text)
    wrapper = next((item for item in dicts
                    if isinstance(item.get("images"), list)
                    and item["images"]), None) or {}
    image = next((item for item in dicts
                  if to_text(item.get("jpegUrl"))
                  or (to_text(item.get("fileId"))
                      and to_text(item.get("srcSet")))), {})
    recipient = next((item for item in dicts
                      if to_text(item.get("publicImageId"))), {})
    public_id = (to_text(recipient.get("publicImageId"))
                 or to_text(wrapper.get("id")))
    if not public_id:
        return {}
    tags: list[str] = []
    for item in dicts:
        raw = item.get("tags")
        if not isinstance(raw, list):
            continue
        for tag in raw:
            if isinstance(tag, dict) and to_text(tag.get("name")):
                name = to_text(tag["name"])
                if name not in tags:
                    tags.append(name)
    file_id = to_text(image.get("fileId"))
    renditions = [url for size in HENTAICHAN_GEN_SIZES
                  if (url := hentaichan_gen_url(file_id, size))]
    return {
        "public_image_id": public_id,
        "file_id": file_id,
        "slug": to_text(image.get("slug")),
        "likes": to_int(wrapper.get("likes")),
        "dislikes": to_int(wrapper.get("dislikes")),
        "user_reaction": wrapper.get("userReaction"),
        "tags": tags,
        "width": to_int(image.get("width")),
        "height": to_int(image.get("height")),
        "url": hentaichan_media_url(image.get("url")),
        "jpeg_url": (hentaichan_media_url(image.get("jpegUrl"))
                     or hentaichan_gen_url(file_id, fmt="jpg")),
        "srcset": _hentaichan_srcset(image.get("srcSet")),
        "renditions": renditions,
        "backdrop_url": hentaichan_media_url(image.get("backdropUrl")),
        "prompt": to_text(wrapper.get("prompt")),
        "original_prompt": to_text(wrapper.get("originalPrompt")),
        "title": (_hentaichan_meta(text, "og:title")
                  or _hentaichan_title_tag(text)),
        "description": _hentaichan_meta(text, "og:description"),
        "uploader": to_text(recipient.get("name")),
    }


def parse_hentaichan_manga(text: str) -> dict:
    """Страница /manga/<slug> -> серия.

    Основной объект: {mangaId, pages, slug, viewer}; теги - отдельный
    объект {mangaId, tags:[{id,name,slug,tip,is_sensitive}]}; глава -
    {access, readHref, chapter:{translationId, mangaTitle, chapterLabel,
    cover}}; переводчик - {translator:{id,name}}. JSON-LD Book дополняет
    title/description.
    """
    dicts = _hentaichan_dicts(text)
    ld_book = next((item for item in _hentaichan_ld(text)
                    if str(item.get("@type")) == "Book"), {})
    base = next((item for item in dicts if "mangaId" in item
                 and to_text(item.get("slug"))), {})
    manga_id = base.get("mangaId")
    if manga_id in (None, ""):
        manga_id = _hentaichan_first(dicts, "mangaId")
    tagged = next((item for item in dicts if "mangaId" in item
                   and isinstance(item.get("tags"), list)), {})
    chapter_holder = next((item for item in dicts
                           if isinstance(item.get("chapter"), dict)), {})
    chapter = (chapter_holder.get("chapter")
               or next((item for item in dicts
                        if "translationId" in item), {}))
    translator = next((item["translator"] for item in dicts
                       if isinstance(item.get("translator"), dict)
                       and to_text(item["translator"].get("id"))), {})
    slug = to_text(base.get("slug"))
    if manga_id in (None, "") and not slug:
        return {}
    tags = []
    for tag in tagged.get("tags") or []:
        if isinstance(tag, dict) and to_text(tag.get("name")):
            tags.append({"name": to_text(tag["name"]),
                         "slug": to_text(tag.get("slug")),
                         "tip": to_text(tag.get("tip")),
                         "is_sensitive": bool(tag.get("is_sensitive"))})
    return {
        "manga_id": manga_id,
        "slug": slug,
        "pages": (to_int(base.get("pages"))
                  or to_int(_hentaichan_first(dicts, "pages"))),
        "tags": tags,
        "chapter": ({key: chapter.get(key)
                     for key in ("translationId", "mangaTitle",
                                 "chapterLabel", "cover")}
                    if isinstance(chapter, dict) and chapter else {}),
        "read_href": to_text(chapter_holder.get("readHref")),
        "translator": ({"id": to_text(translator.get("id")),
                        "name": to_text(translator.get("name"))}
                       if translator else {}),
        "access": chapter_holder.get("access"),
        "title": (to_text(ld_book.get("name"))
                  or _hentaichan_meta(text, "og:title")
                  or _hentaichan_title_tag(text)),
        "description": (to_text(ld_book.get("description"))
                        or _hentaichan_meta(text, "og:description")),
        "cover": (hentaichan_media_url((chapter or {}).get("cover"))
                  or _hentaichan_meta(text, "og:image")),
    }


def parse_hentaichan_cards(text: str) -> list[dict]:
    """Карточки каталога/канала/тега: {href, name, srcSet, likes, views, ...}.

    Карточка - объект с href (slug манги), именем и обложкой; повторы
    (HTML и RSC повторяют одну карточку) схлопываются по href.
    """
    out: list[dict] = []
    seen: set[str] = set()
    for item in _hentaichan_dicts(text):
        href = to_text(item.get("href"))
        if not href or "/" in href or href in seen:
            continue
        if not to_text(item.get("name")):
            continue
        srcset = _hentaichan_srcset(item.get("srcSet"))
        src = hentaichan_media_url(item.get("src"))
        if not srcset and not src:
            continue
        seen.add(href)
        out.append({
            "slug": href,
            "name": to_text(item.get("name")),
            "src": src,
            "srcset": srcset,
            "cover": _hentaichan_cover_from_srcset(item.get("srcSet")),
            "cover_alt": to_text(item.get("coverAlt")),
            "likes": to_int(item.get("likes")),
            "views": to_int(item.get("views")),
            "comments": to_int(item.get("comments")),
            "early_access": item.get("earlyAccess"),
            "exclusive": bool(item.get("isExclusive")),
        })
    return out


# ------------------------- info-dict конвейера -------------------------- #

def _chapter_title(chapter: dict) -> str | None:
    """Подпись главы: «<манга> - глава <N>» (что есть из полей)."""
    title = to_text(chapter.get("mangaTitle"))
    label = to_text(chapter.get("chapterLabel"))
    if title and label:
        return f"{title} - глава {label}"
    return label or title


def _hentaichan_video_info(classified: dict, settings: dict | None,
                           cookiefile=None) -> dict:
    """Медиа-пост /videos|/images/<uuid> -> info-dict конвейера.

    /read/<slug> - читалка: robots.txt запрещает /read/*, поэтому сеть
    НЕ трогается, отказ честный (unsupported), а не «пустая страница».
    """
    parts = metadata.split_hentaichan_media_id(classified.get("video_id"))
    if not parts:
        raise FetchError(
            "Читалка hentaichan.cc (/read/) запрещена robots.txt: страницы "
            "не запрашиваются", kind="unsupported")
    kind, value = parts
    segment = "videos" if kind == "video" else "images"
    url = f"{HENTAICHAN_FRONT}/{segment}/{quote(value, safe='')}"
    text = _hentaichan_get(url, settings, cookiefile=cookiefile)
    if kind == "video":
        return _hentaichan_video_entry(parse_hentaichan_video(text), value)
    return _hentaichan_image_entry(parse_hentaichan_image(text), value)


def _hentaichan_video_entry(data: dict, public_id: str) -> dict:
    """Разобранное видео -> info-dict общего конвейера."""
    if not data:
        raise FetchError("Страница видео без данных - изменился фронт?",
                         kind="empty")
    source_url = data.get("content_url")
    files = []
    if source_url:
        files.append({"name": f"{public_id}.mp4", "url": source_url,
                      "ext": "mp4", "kind": "video"})
    recipient = data.get("recipient") or {}
    info = {
        "id": metadata.hentaichan_media_id("video", public_id),
        "extractor": "hentaichan",
        "title": data.get("title") or f"Видео {public_id}",
        "description": data.get("description"),
        "upload_date": iso_date(data.get("upload_date")),
        "duration": data.get("duration"),
        "thumbnail": data.get("thumbnail_url"),
        "webpage_url": metadata.video_url("hentaichan",
                                          f"video:{public_id}"),
        "like_count": data.get("likes"),
        "dislike_count": data.get("dislikes"),
        "user_reaction": data.get("user_reaction"),
        "uploader": recipient.get("name"),
        "channel": recipient.get("name"),
        "recipient": recipient,
        "neighbours_promise": data.get("neighbours_promise"),
        "width": data.get("width"),
        "height": data.get("height"),
        "quality": data.get("quality"),
        "preview_url": data.get("preview_url"),
        "poster_url": data.get("poster_url"),
        "files": files,
        "file_count": len(files),
    }
    if source_url:
        info["url"] = source_url
        info["ext"] = "mp4"
    return info


def _hentaichan_image_entry(data: dict, public_id: str) -> dict:
    """Разобранная картинка -> info-dict (media_kind image, файлы-рендиции)."""
    if not data:
        raise FetchError("Страница картинки без данных - изменился фронт?",
                         kind="empty")
    primary = data.get("jpeg_url") or data.get("url")
    files: list[dict] = []
    for url in ([data.get("url"), data.get("jpeg_url")]
                + list(data.get("renditions") or [])):
        url = to_text(url)
        if not url or any(item["url"] == url for item in files):
            continue
        ext = url.rsplit("?", 1)[0].rsplit(".", 1)[-1].lower()
        files.append({"name": url.rsplit("/", 1)[-1], "url": url,
                      "ext": ext, "kind": "image"})
    info = {
        "id": metadata.hentaichan_media_id("image", public_id),
        "extractor": "hentaichan",
        "title": data.get("title") or f"Картинка {public_id}",
        "description": data.get("description") or data.get("original_prompt"),
        "thumbnail": data.get("backdrop_url") or primary,
        "webpage_url": metadata.video_url("hentaichan",
                                          f"image:{public_id}"),
        "like_count": data.get("likes"),
        "dislike_count": data.get("dislikes"),
        "user_reaction": data.get("user_reaction"),
        "uploader": data.get("uploader"),
        "channel": data.get("uploader"),
        "tags": data.get("tags") or None,
        "width": data.get("width"),
        "height": data.get("height"),
        "media_kind": "image",
        "files": files,
        "file_count": len(files),
    }
    if primary:
        info["url"] = primary
        info["ext"] = ("jpg" if primary.lower().split("?")[0].endswith(".jpg")
                       else "avif")
    return info


def _hentaichan_card_entry(card: dict, position: int) -> dict:
    """Карточка каталога -> запись снапшота (серия = «книга» картинок)."""
    info = {
        "id": card["slug"],
        "extractor": "hentaichan",
        "title": card.get("name") or card["slug"],
        "thumbnail": card.get("cover"),
        "webpage_url": (f"{HENTAICHAN_FRONT}/manga/"
                        f"{quote(card['slug'], safe='')}"),
        "like_count": card.get("likes"),
        "view_count": card.get("views"),
        "comment_count": card.get("comments"),
        "media_kind": "image",
    }
    return flat_entry(info, position, platform="hentaichan")


# ----------------------------- снапшоты --------------------------------- #

def hentaichan_page_url(url: str, page: int) -> str:
    """URL страницы списка с page=N (q и прочие параметры сохраняются).

    sort/order выбрасываются: robots.txt их запрещает, а page - наш.
    """
    parts = urlsplit(str(url or ""))
    query = [(key, value)
             for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if key not in ("page", "sort", "order")]
    query.append(("page", str(max(int(page or 1), 1))))
    return urlunsplit((parts.scheme or "https",
                       parts.netloc or "hentaichan.cc",
                       parts.path or "/", urlencode(query), ""))


def hentaichan_catalog_url(query: str = "", page: int = 1) -> str:
    """URL каталога: /catalog?q=<q>&page=N (как у площадки)."""
    return (f"{HENTAICHAN_FRONT}/catalog"
            f"?q={quote(str(query or ''), safe='')}"
            f"&page={max(int(page or 1), 1)}")


def hentaichan_catalog(query: str = "", *, page: int = 1,
                       settings: dict | None = None, stop=None,
                       cookiefile=None) -> dict:
    """Одна страница каталога: карточки манги + «есть ли следующая».

    Карточек на странице HENTAICHAN_PAGE; короткая страница - конец.
    Итог площадка не заявляет, поэтому has_next считается по полноте.
    """
    if stop_requested(stop):
        raise Aborted()
    page = max(int(page or 1), 1)
    url = hentaichan_catalog_url(query, page)
    text = _hentaichan_get(url, settings, cookiefile=cookiefile)
    cards = parse_hentaichan_cards(text)
    return {"query": str(query or ""), "page": page, "items": cards,
            "has_next": len(cards) >= HENTAICHAN_PAGE, "url": url}


def fetch_hentaichan_catalog(query: str = "", *, page: int = 1,
                             pages: int = 1, settings: dict | None = None,
                             on_progress=None, stop=None,
                             cookiefile=None) -> dict:
    """Страницы каталога подряд: карточки манги, q и page как у площадки."""
    page = max(int(page or 1), 1)
    pages = max(int(pages or 1), 1)
    items: list[dict] = []
    seen: set[str] = set()
    fetched: list[int] = []
    has_next = False
    for offset in range(pages):
        data = hentaichan_catalog(query, page=page + offset,
                                  settings=settings, stop=stop,
                                  cookiefile=cookiefile)
        fetched.append(data["page"])
        for card in data["items"]:
            if card["slug"] not in seen:
                seen.add(card["slug"])
                items.append(card)
        has_next = data["has_next"]
        if on_progress:
            on_progress(len(items), 0)   # итог каталога площадка не называет
        if not has_next:
            break
    return {"query": str(query or ""), "items": items,
            "pages": fetched, "has_next": has_next,
            "url": hentaichan_catalog_url(query, page)}


def _hentaichan_manga_snapshot(url: str, text: str) -> dict:
    """Страница серии -> снапшот: глава одной записью (страницы - /read, нельзя).

    Читалка /read/* запрещена robots.txt, поэтому страницы главы не
    перечисляются и не скачиваются: запись честно несёт метаданные главы и
    ссылку на читалку (webpage_url), без медиа-файлов.
    """
    data = parse_hentaichan_manga(text)
    if not data:
        raise FetchError("Страница серии без данных - изменился фронт?",
                         kind="empty")
    slug = data.get("slug") or metadata.classify_url(url).get("playlist_id")
    if not slug:
        raise FetchError("Страница серии без slug - изменился фронт?",
                         kind="empty")
    translator = data.get("translator") or {}
    channel_id = metadata.hentaichan_channel_id("translator",
                                                translator.get("id"))
    title = data.get("title") or (data.get("chapter") or {}).get("mangaTitle")
    playlist_info = {
        "id": slug,
        "title": title or slug,
        "description": data.get("description"),
        "webpage_url": f"{HENTAICHAN_FRONT}/manga/{quote(slug, safe='')}",
        "playlist_count": data.get("pages"),
        "channel_id": channel_id,
        "channel": translator.get("name"),
        "uploader": translator.get("name"),
    }
    tags = [tag["name"] for tag in data.get("tags") or [] if tag.get("name")]
    if tags:
        playlist_info["tags"] = tags
    playlist = normalize_playlist(playlist_info, kind="remote",
                                  platform="hentaichan")
    chapter = data.get("chapter") or {}
    translation_id = to_text(chapter.get("translationId"))
    manga_id = to_text(data.get("manga_id"))
    remote_id = (f"chapter:{manga_id}:{translation_id}"
                 if manga_id and translation_id
                 else f"chapter:{translation_id or slug}")
    read_href = data.get("read_href") or f"/read/{slug}"
    entry_info = {
        "id": remote_id,
        "extractor": "hentaichan",
        "title": _chapter_title(chapter) or title or slug,
        "thumbnail": data.get("cover") or chapter.get("cover"),
        "webpage_url": (read_href if read_href.startswith("http")
                        else HENTAICHAN_FRONT + read_href),
        "channel_id": channel_id,
        "channel": translator.get("name"),
        "uploader": translator.get("name"),
        "media_kind": "image",
        "playlist_count": data.get("pages"),
    }
    entry = flat_entry(entry_info, 1, platform="hentaichan")
    return {"playlist": playlist, "entries": [entry],
            "total": 1, "url": url}


def _hentaichan_listing_snapshot(url: str, kind: str, classified: dict,
                                settings: dict | None, on_progress,
                                stop, cookiefile=None) -> dict:
    """Каталог автора/переводчика/тега: все страницы карточек до короткой."""
    cards: list[dict] = []
    seen: set[str] = set()
    total_pages = 0
    for page in range(1, HENTAICHAN_MAX_PAGES + 1):
        if stop_requested(stop):
            raise Aborted()
        text = _hentaichan_get(hentaichan_page_url(url, page), settings,
                               cookiefile=cookiefile)
        found = parse_hentaichan_cards(text)
        total_pages = page
        before = len(cards)
        for card in found:
            if card["slug"] in seen:
                continue
            seen.add(card["slug"])
            cards.append(card)
        if on_progress:
            on_progress(len(cards), len(cards))
        # Короткая страница - конец; полная, но без новых карточек - тоже
        # (защита от одинаковой страницы на любой page).
        if len(found) < HENTAICHAN_PAGE or len(cards) == before:
            break
    if not cards:
        raise FetchError("Каталог пуст или разметка изменилась", kind="empty")
    entries = [_hentaichan_card_entry(card, index)
               for index, card in enumerate(cards, start=1)]
    if kind == "channel":
        parts = metadata.split_hentaichan_channel_id(
            classified.get("channel_id"))
        role, slug = parts or ("author", "канал")
        name = slug
        channel_id = metadata.hentaichan_channel_id(role, slug)
        playlist = normalize_playlist(
            {"id": channel_id, "title": name, "webpage_url": url,
             "playlist_count": len(entries), "channel_id": channel_id,
             "channel": name, "uploader": name},
            kind="uploads", platform="hentaichan")
    else:
        slug = to_text(classified.get("tag")) or "тег"
        playlist = normalize_playlist(
            {"id": f"tag:{slug}", "title": slug, "webpage_url": url,
             "playlist_count": len(entries)},
            kind="tag", platform="hentaichan")
    return {"playlist": playlist, "entries": entries,
            "total": len(entries), "url": url,
            "pages": total_pages}


def _snapshot_hentaichan(url: str, kind: str, classified: dict,
                        settings: dict | None, on_progress, stop,
                        cookiefile=None) -> dict:
    """Снапшот hentaichan: серия (playlist) или каталог (channel/tag)."""
    if kind == "playlist":
        # Канонический адрес серии: sort/order в ссылке пользователя
        # robots.txt запрещает, а page у /manga не бывает.
        slug = to_text(classified.get("playlist_id"))
        page_url = (f"{HENTAICHAN_FRONT}/manga/{quote(slug, safe='')}"
                    if slug else url)
        text = _hentaichan_get(page_url, settings, cookiefile=cookiefile)
        return _hentaichan_manga_snapshot(page_url, text)
    if kind in ("channel", "tag"):
        return _hentaichan_listing_snapshot(url, kind, classified, settings,
                                           on_progress, stop,
                                           cookiefile=cookiefile)
    raise FetchError(f"Тип ссылки hentaichan не поддержан: {kind}",
                     kind="unsupported")


def fetch_hentaichan_listing(url: str, *, settings: dict | None = None,
                             on_progress=None, stop=None,
                             cookiefile=None) -> dict:
    """Каталог тега hentaichan - снапшот в общем формате.

    add-flow принимает каталог как источник тега (fetch_snapshot ->
    _snapshot_tag), куки аккаунта подключаются как у прочих запросов.
    """
    classified = metadata.classify_url(url)
    if classified.get("platform") != "hentaichan":
        raise FetchError("Ссылка не hentaichan.cc", kind="unsupported")
    return _snapshot_hentaichan(url, "tag", classified, settings,
                               on_progress, stop, cookiefile=cookiefile)


# ---------------------------------------------------------------------- #
#  Pixiv (pixiv.net): HTTP JSON адаптер AJAX API веб-клиента
# ---------------------------------------------------------------------- #
# Официального открытого API у площадки нет: веб-клиент ходит в
# недокументированный /ajax/...; cookie PHPSESSID обязательна (значение может
# быть и фиктивным), User-Agent должен содержать Mozilla/5.0. Картинки
# отдаются с i.pximg.net и требуют Referer. Мобильный app API на OAuth не
# используем. Живого прогона адаптера нет: формы разобраны по публичной
# документации (docs/adapters/pixiv.md), отсутствующие поля - None, а не
# выдумка.

PIXIV_FRONT = "https://www.pixiv.net"
PIXIV_API = PIXIV_FRONT + "/ajax"
PIXIV_REFERER = PIXIV_FRONT + "/"
# UA обязан выглядеть браузерным (Mozilla/5.0), но не притворяется чужим
# браузером: после маркера честно назван Omnistash.
PIXIV_USER_AGENT = (f"Mozilla/5.0 (compatible; Omnistash/{__version__}; "
                    "+https://github.com/vilminessa/Omnistash)")
PIXIV_INTERVAL = 1.0        # секунд между запросами: не чаще 1 rps

# illustType AJAX-ответа -> тип работы (id-пространства могут пересекаться).
_PIXIV_TYPES = {0: "illust", 1: "manga", 2: "ugoira"}

_pixiv_last_request = 0.0


def _pixiv_pause() -> None:
    """Не чаще PIXIV_INTERVAL: вежливость к площадке."""
    global _pixiv_last_request
    if PIXIV_INTERVAL > 0:
        wait = PIXIV_INTERVAL - (time.monotonic() - _pixiv_last_request)
        if wait > 0:
            time.sleep(wait)
    _pixiv_last_request = time.monotonic()


def pixiv_headers(cookie: str | None = None) -> dict:
    """Заголовки AJAX-запроса: браузерный UA, Referer, JSON и куки."""
    headers = {"User-Agent": PIXIV_USER_AGENT, "Referer": PIXIV_REFERER,
               "Accept": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _pixiv_open(url: str, headers: dict, timeout: float):
    """Один HTTP-запрос (тесты подменяют сеть здесь, не трогая urllib)."""
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def _pixiv_get_json(url: str, settings: dict | None = None, *,
                    cookiefile=None):
    """JSON из AJAX API; отказы - FetchError с честным kind.

    403 у Pixiv - это Cloudflare/вход: без PHPSESSID API не отвечает,
    поэтому kind=bot с подсказкой про куки, а не «сеть».
    """
    _pixiv_pause()
    cookie = _cookie_header(
        cookiefile or (settings or {}).get("cookies_file"), "pixiv.net")
    try:
        with _pixiv_open(url, pixiv_headers(cookie),
                         _http_timeout()) as got:
            payload = got.read()
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()       # тело ошибки не читаем: не держим ответ открытым
        if code == 404:
            raise FetchError(
                "Pixiv не нашёл работу или автора (404): удалено или ссылка "
                "неверна", kind="unavailable") from exc
        if code in (401, 403):
            raise FetchError(
                "Pixiv требует вход/подтверждение (403): нужна cookie "
                "PHPSESSID аккаунта или браузера", kind="bot") from exc
        if code == 429:
            raise FetchError(
                "Pixiv ограничил запросы (429): подождите или смените сеть",
                kind="blocked") from exc
        raise FetchError(f"Pixiv ответил ошибкой {code}: {exc.reason}",
                         kind="network" if code >= 500 else "blocked") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        detail = clean_text(getattr(exc, "reason", exc))
        raise FetchError(f"Pixiv не ответил: {detail}",
                         kind="blocked") from exc
    try:
        data = json.loads(payload.decode("utf-8", "replace"))
    except json.JSONDecodeError as exc:
        raise FetchError("Pixiv вернул не JSON - изменился формат API?",
                         kind="empty") from exc
    if isinstance(data, dict) and data.get("error"):
        message = to_text(data.get("message")) or "Pixiv вернул ошибку"
        raise FetchError(message, kind="unavailable")
    return data


def _pixiv_body(data):
    """Тело AJAX-ответа: конверт {error, message, body} или сам body."""
    if (isinstance(data, dict) and "body" in data
            and ("error" in data or "message" in data)):
        return data["body"]
    return data


def parse_pixiv_illust(data) -> dict:
    """Ответ /ajax/illust/<id> -> поля работы (неизвестное - None)."""
    body = _pixiv_body(data)
    if not isinstance(body, dict):
        return {}
    work_id = to_text(body.get("id"))
    if not work_id or not work_id.isdigit():
        return {}
    urls = body.get("urls") if isinstance(body.get("urls"), dict) else {}
    raw_tags = body.get("tags")
    tag_items = raw_tags.get("tags") if isinstance(raw_tags, dict) else raw_tags
    tags = [to_text(item.get("tag")) if isinstance(item, dict)
            else to_text(item) for item in tag_items or []]
    return {
        "id": work_id,
        "kind": _PIXIV_TYPES.get(to_int(body.get("illustType"))),
        "title": to_text(body.get("title")),
        "description": to_text(body.get("description")),
        "user_id": to_text(body.get("userId")),
        "user_name": to_text(body.get("userName")),
        "upload_date": (to_text(body.get("uploadDate"))
                        or to_text(body.get("createDate"))),
        "page_count": to_int(body.get("pageCount")) or 0,
        "thumbnail": (to_text(urls.get("thumb"))
                      or to_text(urls.get("small"))
                      or to_text(urls.get("regular"))),
        "original": to_text(urls.get("original")),
        "tags": [tag for tag in tags if tag],
    }


def parse_pixiv_pages(data) -> list[dict]:
    """Ответ /ajax/illust/<id>/pages -> страницы (original, иначе regular)."""
    body = _pixiv_body(data)
    if not isinstance(body, list):
        return []
    pages = []
    for item in body:
        if not isinstance(item, dict):
            continue
        urls = item.get("urls") if isinstance(item.get("urls"), dict) else {}
        url = to_text(urls.get("original")) or to_text(urls.get("regular"))
        if not url:
            continue
        pages.append({"url": url, "width": to_int(item.get("width")),
                      "height": to_int(item.get("height"))})
    return pages


def parse_pixiv_profile(data) -> dict:
    """Ответ /ajax/user/<id> -> имя автора и id (неизвестное - None)."""
    body = _pixiv_body(data)
    if not isinstance(body, dict):
        return {}
    return {"user_id": to_text(body.get("userId")) or to_text(body.get("id")),
            "name": to_text(body.get("name")) or to_text(body.get("userName")),
            "comment": to_text(body.get("comment"))}


def parse_pixiv_user_all(data) -> list[tuple[str, str]]:
    """Ответ /ajax/user/<id>/profile/all -> [(тип, id)] иллюстраций и манги.

    Романы (novels) не берём: это текст, а не медиа-запись.
    """
    body = _pixiv_body(data)
    if not isinstance(body, dict):
        return []
    works: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for kind, key in (("illust", "illusts"), ("manga", "manga")):
        items = body.get(key)
        if isinstance(items, dict):
            values = list(items.keys())
        elif isinstance(items, list):
            values = [item.get("id") if isinstance(item, dict) else item
                      for item in items]
        else:
            continue
        for value in values:
            work_id = to_text(value)
            pair = (kind, work_id)
            if work_id and work_id.isdigit() and pair not in seen:
                seen.add(pair)
                works.append(pair)
    return works


def _pixiv_files(illust: dict, pages: list[dict]) -> list[dict]:
    """Страницы работы -> файлы записи (без списка - основная картинка)."""
    source = pages or ([{"url": illust["original"]}]
                       if illust.get("original") else [])
    files = []
    for index, page in enumerate(source, start=1):
        url = to_text(page.get("url"))
        if not url:
            continue
        ext = url.split("?", 1)[0].rsplit(".", 1)[-1].lower() or "jpg"
        files.append({"name": f"{index:03d}.{ext}", "url": url,
                      "ext": ext, "kind": "image",
                      "width": page.get("width"),
                      "height": page.get("height")})
    return files


def _pixiv_info(illust: dict, pages: list[dict],
                profile: dict | None = None) -> dict:
    """Разобранная работа -> info-dict конвейера (media_kind image)."""
    remote_id = metadata.pixiv_work_id(illust.get("kind"), illust.get("id"))
    if not remote_id:
        return {}
    files = _pixiv_files(illust, pages)
    user_id = illust.get("user_id") or (profile or {}).get("user_id")
    author = illust.get("user_name") or (profile or {}).get("name")
    info = {
        "id": remote_id,
        "extractor": "pixiv",
        "title": illust.get("title") or f"Работа {illust['id']}",
        "description": illust.get("description"),
        "upload_date": iso_date(illust.get("upload_date")),
        "thumbnail": illust.get("thumbnail"),
        "webpage_url": metadata.video_url("pixiv", remote_id),
        "channel_id": metadata.pixiv_channel_id(user_id),
        "channel": author,
        "uploader": author,
        "tags": illust.get("tags") or None,
        "files": files,
        "file_count": len(files),
        "playlist_count": illust.get("page_count") or len(files),
        "media_kind": "image",
    }
    if files:
        info["url"] = files[0]["url"]
        info["ext"] = files[0]["ext"]
    return info


def _pixiv_work(work_id: str, settings: dict | None,
                cookiefile=None) -> tuple[dict, list[dict]]:
    """Работа и её страницы: страницы необязательны для одно-страничной."""
    base = f"{PIXIV_API}/illust/{quote(str(work_id), safe='')}"
    illust = parse_pixiv_illust(
        _pixiv_get_json(base, settings, cookiefile=cookiefile))
    if not illust:
        raise FetchError("Pixiv не вернул описание работы", kind="empty")
    pages: list[dict] = []
    try:
        pages = parse_pixiv_pages(
            _pixiv_get_json(base + "/pages", settings, cookiefile=cookiefile))
    except FetchError as exc:
        if exc.kind != "unavailable" or (illust.get("page_count") or 0) > 1:
            raise
    return illust, pages


def _pixiv_video_info(classified: dict, settings: dict | None,
                      cookiefile=None) -> dict:
    """Одна работа - info-dict для _snapshot_video и refresh метаданных."""
    work_id = metadata.split_pixiv_artwork_id(classified.get("video_id"))
    if not work_id:
        raise FetchError("Ссылка не оказалась работой Pixiv",
                         kind="unsupported")
    illust, pages = _pixiv_work(work_id, settings, cookiefile)
    info = _pixiv_info(illust, pages)
    if not info:
        raise FetchError("Pixiv не вернул описание работы", kind="empty")
    return info


def _snapshot_pixiv(url: str, kind: str, classified: dict,
                    settings: dict | None, on_progress, stop,
                    cookiefile=None) -> dict:
    """Страница автора: профиль + все иллюстрации/манга по id."""
    if kind != "channel":
        raise FetchError("Pixiv: поддерживаются работа и страница автора",
                         kind="unsupported")
    user_id = metadata.split_pixiv_channel_id(classified.get("channel_id"))
    if not user_id:
        raise FetchError("Ссылка не оказалась автором Pixiv",
                         kind="unsupported")
    quoted = quote(user_id, safe="")
    profile = parse_pixiv_profile(
        _pixiv_get_json(f"{PIXIV_API}/user/{quoted}", settings,
                        cookiefile=cookiefile))
    works = parse_pixiv_user_all(
        _pixiv_get_json(f"{PIXIV_API}/user/{quoted}/profile/all", settings,
                        cookiefile=cookiefile))
    if not works:
        raise FetchError("У автора нет работ или профиль недоступен",
                         kind="empty")
    entries: list[dict] = []
    seen: set[str] = set()
    total = len(works)
    for index, (_hint, work_id) in enumerate(works, start=1):
        if stop_requested(stop):
            raise Aborted()
        try:
            illust, pages = _pixiv_work(work_id, settings, cookiefile)
        except FetchError as exc:
            if exc.kind != "unavailable":
                raise
            illust, pages = {}, []      # удалённую работу каталог помнит
        info = _pixiv_info(illust, pages, profile) if illust else {}
        if info and info["id"] not in seen:
            seen.add(info["id"])
            entries.append(flat_entry(info, len(entries) + 1,
                                      platform="pixiv"))
        if on_progress:
            on_progress(index, total)
    if not entries:
        raise FetchError("Автор пуст или все работы недоступны", kind="empty")
    channel_id = metadata.pixiv_channel_id(user_id)
    name = profile.get("name") or user_id
    playlist = normalize_playlist(
        {"id": channel_id, "title": name, "webpage_url": url,
         "playlist_count": total, "channel_id": channel_id,
         "channel": name, "uploader": name},
        kind="uploads", platform="pixiv")
    return {"playlist": playlist, "entries": entries,
            "total": total, "url": url}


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
            "Поддерживаются ссылки на плейлист, канал, тег и одиночное видео",
            kind="unsupported")
    if kind == "video":
        return _snapshot_video(url, platform=platform, settings=settings,
                               on_progress=on_progress, stop=stop,
                               account_id=account_id, log=log,
                               attempt_chain=attempt_chain)
    if kind == "tag":
        # Тег/каталог - не новый путь выкачки, а листинг площадки: у
        # Kemono/Hitomi/HentaiChan он уже умеет общий формат снапшота,
        # прогресс и отмену. Прочие площадки отклоняются до yt-dlp.
        return _snapshot_tag(url, info, settings=settings,
                             on_progress=on_progress, stop=stop,
                             account_id=account_id)
    if platform in KEMONO_PLATFORMS:
        # Kemono-канал: свой HTTP JSON адаптер; куки аккаунта не нужны
        # (account=False в реестре площадок).
        return _snapshot_kemono(url, platform, info, settings=settings,
                                on_progress=on_progress, stop=stop)
    if platform == "hitomi":
        # Hitomi-канал (артист): nozomi-список -> страницы галерей.
        return _snapshot_hitomi(url, kind, settings, on_progress, stop)
    if platform == "hentaichan":
        # HentaiChan: серия - страница /manga, канал - каталог автора/
        # переводчика; куки аккаунта подключаются, если они есть.
        with _account_cookiefile(account_id) as cookiefile:
            return _snapshot_hentaichan(url, kind, info, settings,
                                       on_progress, stop,
                                       cookiefile=cookiefile)
    if platform == "pixiv":
        # Pixiv: работа - один запрос, автор - профиль + все работы.
        with _account_cookiefile(account_id) as cookiefile:
            return _snapshot_pixiv(url, kind, info, settings,
                                   on_progress, stop, cookiefile=cookiefile)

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


def _snapshot_tag(url: str, info: dict, *, settings: dict | None,
                  on_progress, stop, account_id: str | None) -> dict:
    """Тег/каталог площадки как обычный источник: её листинг целиком.

    Листинги уже отдают общий формат снапшота (playlist + entries) и умеют
    on_progress/stop между страницами, поэтому тег - это маршрутизация, а
    не новый путь выкачки:
      Kemono-семейство - лента тега (fetch_kemono_listing);
      Hitomi - nozomi-каталог (fetch_hitomi_listing);
      HentaiChan - страницы каталога (fetch_hentaichan_listing).
    Площадка без листинга (например, тег-страница PornHub) отклоняется
    честно: в общий yt-dlp путь такая ссылка не уходит.
    """
    platform = str(info.get("platform") or PLATFORM)
    if platform in KEMONO_PLATFORMS:
        tag = to_text(info.get("tag"))
        if not tag:
            raise FetchError("Ссылка не оказалась тегом Kemono",
                             kind="unsupported")
        return fetch_kemono_listing(platform, tag=tag, settings=settings,
                                    on_progress=on_progress, stop=stop)
    if platform == "hitomi":
        return fetch_hitomi_listing(url, settings=settings,
                                    on_progress=on_progress, stop=stop)
    if platform == "hentaichan":
        with _account_cookiefile(account_id) as cookiefile:
            return fetch_hentaichan_listing(url, settings=settings,
                                            on_progress=on_progress,
                                            stop=stop, cookiefile=cookiefile)
    raise FetchError(
        "Тег этой площадки добавляется через каталог, а не ссылкой: "
        f"{platform}", kind="unsupported")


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
