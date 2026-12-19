"""Каталог площадок: просмотр в духе оригинальной страницы сайта.

Только чтение и метаданные: ни скачивания, ни записей в БД. Добавление
видео идёт обычным флоу (gui.add_start), здесь лишь карточки со ссылками.

Правила модуля:
  * YouTube - yt-dlp в плоском режиме (extract_flat): один запрос на
    страницу карточек, без download;
  * PornHub - карточки читаем с самой страницы площадки (HTML): yt-dlp
    разбирает только видео PH, списки страниц ему не знакомы; разбор
    ограничивается границами video-wrapper и не выдумывает записей;
  * VK - каталога нет (списки площадок не разбираются): вкладка остаётся
    «Библиотекой», переключатель не показывается;
  * Kemono/Coomer/Pawchive, Hitomi, HentaiChan - листинги HTTP-адаптеров
    app/sources.py (тег/поиск/каталог): адаптер отдаёт окно страницы, а
    его записи (flat_entry) приводятся к общему формату карточки;
  * кэш в профиле (catalog_cache/) с TTL: тренды 10 мин, поиск 5 мин;
    «Обновить» (force) игнорирует кэш;
  * пагинация: youtube - диапазоном записей (playlist_items), PH -
    страницей ?page=N, HTTP-адаптеры - окном своего листинга; has_more
    решается по длине;
  * ссылки канонизированы (PH-зеркала сводим к www.pornhub.com), карточки
    дедуплицируются по video_id;
  * отказ площадки классифицирован по kind: blocked (недоступна из сети),
    empty (площадка ответила, но список пуст), unsupported (не умеем) -
    UI по kind решает, что предлагать (VPN/повтор/mesh).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from urllib.parse import quote, urlparse, urlunparse

import yt_dlp

from . import metadata
from . import sources
from .paths import profile_dir
from .util import QuietLogger, clean_text, iso_date, to_int, to_text

PAGE_SIZE = 30          # карточек на страницу каталога
MAX_PAGES = 8           # страниц в одном прогоне каталога (лимит листа)
CACHE_TTL = {"trending": 600, "home": 600, "search": 300, "channels": 600}


class CatalogError(Exception):
    """Каталог не загружен. kind: blocked | empty | unsupported."""

    def __init__(self, message: str, kind: str = "empty") -> None:
        super().__init__(message)
        self.kind = kind


def _report(on_progress, done: int, total: int, items: list, stage: str) -> None:
    """Ход загрузки для интерфейса (карточки приходят частями).

    done/total - шаг прогона (канал из списка - total известен, страница
    площадки - total 0, итог не назван); items - накопленные карточки на
    этот момент. Ход не должен ронять загрузку: отказ приёмника игнорируем.
    """
    if not on_progress:
        return
    try:
        on_progress(done, total, list(items), stage)
    except Exception:  # noqa: BLE001 - прогресс второстепенен для списка
        pass


def cache_dir() -> str:
    """Кэш карточек каталога в профиле (не в системных временных)."""
    path = os.path.join(str(profile_dir()), "catalog_cache")
    os.makedirs(path, exist_ok=True)
    return path


def _cache_file(platform: str, mode: str, query: str, page: int,
                scope: str = "") -> str:
    raw = f"{mode}|{query or ''}|{page}|{scope or ''}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return os.path.join(cache_dir(), f"{platform}.{digest}.json")


def _cache_get(platform: str, mode: str, query: str, page: int,
               scope: str = "") -> dict | None:
    try:
        with open(_cache_file(platform, mode, query, page, scope), "r",
                  encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if time.time() - float(data.get("_ts") or 0) > CACHE_TTL.get(mode, 600):
        return None
    return data


def _cache_set(platform: str, mode: str, query: str, page: int,
               data: dict, scope: str = "") -> None:
    payload = dict(data)
    payload["_ts"] = time.time()
    try:
        with open(_cache_file(platform, mode, query, page, scope), "w",
                  encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
    except OSError:
        pass                      # кэш - не барьер для показа карточек


def clear_cache(platform: str | None = None) -> int:
    """Удалить кэш карточек (все площадки или одну)."""
    removed = 0
    prefix = f"{platform}." if platform else ""
    try:
        for name in os.listdir(cache_dir()):
            if not name.endswith(".json"):
                continue
            if prefix and not name.startswith(prefix):
                continue
            try:
                os.remove(os.path.join(cache_dir(), name))
                removed += 1
            except OSError:
                pass
    except OSError:
        pass
    return removed


def _canonical(url: str, platform: str, remote_id: str) -> str:
    """Ссылка карточки: каноническая и разборная нашим classify_url."""
    text = to_text(url) or ""
    if platform == "pornhub":
        # Зеркала (rt./pornhub.org/.net) сводим к www.pornhub.com: тот же
        # viewkey, но единый ключ строки в библиотеке.
        host = urlparse(text).netloc.lower()
        if host.endswith(("pornhub.org", "pornhub.net")):
            text = urlunparse(urlparse(text)._replace(netloc="www.pornhub.com"))
        if not text and remote_id:
            text = metadata.video_url("pornhub", remote_id) or ""
    elif platform == "vk":
        if not text and remote_id:
            text = metadata.video_url("vk", remote_id) or ""
    elif platform == "youtube":
        if not text and remote_id:
            text = metadata.video_url("youtube", remote_id) or ""
    return text


def _thumbnail(raw: dict) -> str | None:
    thumb = to_text(raw.get("thumbnail"))
    if not thumb and isinstance(raw.get("thumbnails"), list):
        for item in raw["thumbnails"]:        # последняя - самая крупная
            if isinstance(item, dict) and to_text(item.get("url")):
                thumb = to_text(item.get("url"))
    return thumb


def _normalize(raw, platform: str) -> dict | None:
    """Запись источника (yt-dlp или карточка страницы) -> общий формат."""
    if not isinstance(raw, dict):
        return None                 # приватное/удалённое: дырка в списке
    remote_id = to_text(raw.get("id"))
    if not remote_id:
        return None
    tags = raw.get("tags")
    people = raw.get("people")
    return {
        "url": _canonical(to_text(raw.get("url")) or to_text(raw.get("webpage_url")),
                          platform, remote_id),
        "video_id": remote_id,
        "platform": platform,
        "title": to_text(raw.get("title")) or remote_id,
        "thumb": _thumbnail(raw),
        "duration_s": to_int(raw.get("duration")),
        "views": to_int(raw.get("view_count")),
        # Дата выхода (RSS канала даёт точную; flat-списки страниц - нет).
        "uploaded_at": iso_date(raw.get("upload_date")
                                or raw.get("release_date")),
        "author": (to_text(raw.get("channel")) or to_text(raw.get("uploader"))
                   or to_text(raw.get("artist"))),
        "author_id": to_text(raw.get("channel_id")) or to_text(raw.get("uploader_id")),
        # Теги площадки со страницы карточек (PH): фильтр каталога по тегу.
        "tags": [str(tag)[:40] for tag in tags][:6]
                if isinstance(tags, list) else [],
        # Исполнители карточки (PH): чипсы фильтра - клик делает поиск по имени.
        "people": [str(person)[:40] for person in people][:4]
                  if isinstance(people, list) else [],
        "added": False,             # обогащается в gui по ключу строки
    }


def _clean(text) -> str:
    """Текст без ANSI-кодов (см. util.clean_text): журнал и диалоги
    должны быть читаемыми, логгер yt-dlp добавляет коды цвета."""
    return clean_text(text)


def _blocked(exc: BaseException) -> bool:
    """Сетевой отказ (блокировка/таймаут) против «площадка ответила пусто»."""
    text = _clean(exc).lower()
    return ("timed out" in text or "connection" in text or "reset" in text
            or " refused" in text or "403" in text or "410" in text
            or "429" in text or "network" in text)


def _supported(url: str) -> bool:
    """Есть ли у yt-dlp экстрактор для этого адреса страницы.

    ignoreerrors=True в плоском режиме молча съедает «Unsupported URL»,
    поэтому страницу без листинга отличаем здесь: иначе каталог площадки,
    для которой yt-dlp не умеет списки, выглядел бы как «пусто».
    """
    try:
        from yt_dlp.extractor import gen_extractors
    except Exception:  # noqa: BLE001
        return True
    for extractor in gen_extractors():
        try:
            if extractor.suitable(url) and extractor.IE_NAME != "generic":
                return True
        except Exception:  # noqa: BLE001 - кривой экстрактор не решает
            continue
    return False


def _probe(url: str, settings: dict | None) -> str:
    """Лёгкая проверка доступности страницы: ok | blocked | error.

    Площадка отвечает 403/410 при блокировке из сети пользователя; в
    плоском режиме с ignoreerrors это выглядит как «пустой список»,
    поэтому статус решаем отдельным коротким запросом.
    """
    import urllib.request
    timeout = max(int((settings or {}).get("socket_timeout") or 0), 10)
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; Omnistash)"})
    try:
        with urllib.request.urlopen(request, timeout=min(timeout, 15)) as got:
            status = got.status
    except Exception as exc:  # noqa: BLE001 - код ответа тоже отказ
        text = _clean(exc)
        if _blocked(exc) or "403" in text or "410" in text or "429" in text:
            return "blocked"
        return "error"
    if status in (403, 410, 429, 503):
        return "blocked"
    return "ok"


def _opts(settings: dict | None) -> dict:
    """Плоский режим без download: карточки одним запросом, без файлов."""
    settings = settings or {}
    opts = {
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,       # битая запись в списке не валит страницу
        "extract_flat": "in_playlist",
        "socket_timeout": 25,
        "retries": max(int(settings.get("retries") or 0), 1),
    }
    try:
        from . import google_auth
        browser_opt = google_auth.browser_cookie_option(settings)
        if browser_opt:
            opts["cookiesfrombrowser"] = browser_opt
    except Exception:  # noqa: BLE001 - куки не должны валить каталог
        pass
    return opts


def _youtube(opts: dict, start: int, end: int, log=None):
    """YoutubeDL с молчаливым логгером и диапазоном записей страницы.

    quiet=True не глушит ERROR логгера: логгер молчит отдельно, иначе
    консоль и журнал забиваются строками «ERROR: [youtube:tab] …».
    """
    opts = dict(opts)
    opts["playlist_items"] = f"{start}-{end}"
    opts["logger"] = QuietLogger(log)     # молчит в консоли, ошибки - в журнал
    return yt_dlp.YoutubeDL(opts)


def _entries(info) -> list:
    if not isinstance(info, dict):
        return []
    entries = info.get("entries")
    if isinstance(entries, list):
        return [item for item in entries if item]
    if info.get("id") and info.get("title"):
        return [info]               # одна карточка вместо списка
    return []


def _extract_candidates(urls: list[str], opts: dict, start: int, end: int,
                        settings: dict | None, log=None) -> tuple[list, bool]:
    """Первый успешный ответ: пробой нескольких адресов одной площадки.

    Страница выдаётся диапазоном записей (playlist_items): YouTube
    догружает continuation сам, поэтому страницы 2..N дают новые id.
    Пустой список различаем честно: unsupported (yt-dlp не умеет такие
    страницы), blocked (403/410 на блокировку из сети пользователя) и
    «пусто на этой странице». Логгер молчит (см. _youtube), отказ -
    только в журнале приложения.
    """
    known = [url for url in urls if _supported(url)]
    if not known:
        raise CatalogError(
            "Каталог этой площадки yt-dlp не разбирает (списки страниц не "
            "поддерживаются) - добавляйте контент ссылкой", kind="unsupported")
    for url in known:
        try:
            with _youtube(opts, start, end, log) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            if _blocked(exc):
                message = _clean(exc)
                if log:
                    log(f"Каталог: {url} -> {message}")
                raise CatalogError(
                    "Площадка не ответила (недоступна из вашей сети - "
                    "поможет VPN/прокси или запрос участникам mesh)",
                    kind="blocked") from exc
            if log:
                log(f"Каталог: {url} -> {_clean(exc)} (пробуем следующий адрес)")
            continue                # не сетевой отказ: пробуем следующий адрес
        except Exception as exc:  # noqa: BLE001 - extractor-глюк не фатален
            if _blocked(exc):
                raise CatalogError("Площадка не ответила", kind="blocked") from exc
            continue
        entries = _entries(info)
        if entries:
            # Полный диапазон = страница ещё есть; меньше запроса = конец.
            return entries, len(entries) >= PAGE_SIZE
    if _probe(known[0], settings) == "blocked":
        raise CatalogError(
            "Площадка недоступна из вашей сети (403/410 на страницу) - "
            "поможет VPN/прокси; если контент есть у участников mesh, его "
            "можно запросить из карточки или по ссылке", kind="blocked")
    return [], False


def _fetch_youtube(mode: str, query: str, page: int,
                   settings: dict | None, log=None,
                   channels: list[dict] | None = None,
                   on_progress=None, stop=None) -> tuple[list, bool]:
    if mode == "channels":
        if not channels:
            raise CatalogError(
                "Нет каналов: добавьте плейлист или канал ссылкой — каталог "
                "«новое от каналов» соберётся по ним", kind="empty")
        return _fetch_youtube_channels(channels, settings, log,
                                       on_progress=on_progress, stop=stop)
    opts = _opts(settings)
    start = (page - 1) * PAGE_SIZE + 1
    end = page * PAGE_SIZE
    if mode == "channel" and query:
        # Страница загрузок канала: newest-first, диапазоном записей.
        urls = [query if query.startswith("http")
                else f"https://www.youtube.com/channel/{query}/videos"]
    elif mode == "search" and query:
        # Запрос - одним параметром URL: & и # в нём режут строку, пробел
        # делает адрес невалидным (экранируются, а не теряются).
        urls = ["https://www.youtube.com/results?search_query="
                + quote(query, safe="")]
    else:
        # feed/trending мёртв (редирект на главную) - тренды через
        # страницу результатов по «trending».
        urls = ["https://www.youtube.com/results?search_query=trending",
                "https://www.youtube.com/feed/topics-music"]
    entries, full = _extract_candidates(urls, opts, start, end, settings, log)
    if mode == "channel":
        # Страница загрузок канала конечна: короткая или пустая страница
        # означает конец истории.
        return entries, full
    # Тренды и поиск открыты: YouTube не отдаёт «конец списка» - конец
    # решает UI (пустая или полностью дублированная страница).
    return entries, True


def _http_get(url: str, settings: dict | None) -> str:
    """HTML страницы площадки (только чтение, без download).

    yt-dlp не умеет списки страниц PornHub (он разбирает сами видео),
    поэтому карточки читаем с страницы напрямую: тот же адрес, что видит
    человек в браузере. Сетевой отказ и 403/410 трактуем как блокировку.
    """
    import urllib.request
    timeout = max(int((settings or {}).get("socket_timeout") or 0), 10)
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                      "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(request, timeout=min(timeout, 20)) as got:
            return got.read().decode("utf-8", "ignore")
    except Exception as exc:  # noqa: BLE001 - честный отказ в kind
        text = _clean(exc)
        raise CatalogError(
            "Площадка не ответила (недоступна из вашей сети - поможет "
            "VPN/прокси или запрос участникам mesh)",
            kind="blocked" if (_blocked(exc) or "403" in text or "410" in text
                               or "429" in text) else "empty") from exc


_PH_ANCHOR_RE = re.compile(
    r'<a\s[^>]*href="/view_video\.php\?viewkey=([A-Za-z0-9]+)"[^>]*'
    r'title="([^"]{2,200})"', re.S)
_PH_IMG_RE = re.compile(r'<img[^>]*?(?:src|data-src)="([^"]+)"', re.S)
_PH_TAG_RE = re.compile(r'<a\s[^>]*href="/video/tag/([^"?/]+)"', re.S)
_PH_PERSON_RE = re.compile(
    r'<a\s[^>]*href="/(?:pornstar|model|channels|users)/([^"?/]+)"[^>]*>'
    r'([^<]{2,40})<', re.S)


_PH_BLOCK_RE = re.compile(r'class="phimage"')


def _parse_ph_cards(html: str) -> list[dict]:
    """Карточки со страницы PornHub.

    Актуальная разметка площадки (2026): карточка начинается с обёртки
    phimage, внутри - ссылка «href=view_video.php?viewkey=… title=Название»,
    <img> превью, исполнительница/исполнитель (usernameWrap) и теги, если
    страница их отдаёт. Границы карточки берём по обёрткам phimage: окно
    фиксированной длины не ловит блок исполнителя ( он в нескольких
    килобайтах после заголовка из-за отступов разметки).
    Длительность и просмотры в HTML страницы не лежат (их подгружает JS) -
    карточка честно показывается без них. Дубли одной ссылки схлопываются
    по viewkey.
    """
    import html as html_mod
    marks = [match.start() for match in _PH_BLOCK_RE.finditer(html)]
    out: list[dict] = []
    seen: set[str] = set()
    for index, start in enumerate(marks):
        end = marks[index + 1] if index + 1 < len(marks) else len(html)
        segment = html[start:end]
        title = _PH_ANCHOR_RE.search(segment)
        if not title:
            continue
        remote_id = title.group(1)
        if remote_id in seen:
            continue
        seen.add(remote_id)
        thumb = _PH_IMG_RE.search(segment)
        tags: list[str] = []
        for tag in _PH_TAG_RE.finditer(segment):
            slug = to_text(tag.group(1))
            if slug and slug not in tags:
                tags.append(slug)
        people: list[str] = []
        for person in _PH_PERSON_RE.finditer(segment):
            name = to_text(html_mod.unescape(person.group(2)))
            if name and name not in people:
                people.append(name)
        out.append({
            "id": remote_id,
            "title": to_text(html_mod.unescape(title.group(2))) or remote_id,
            "url": "https://www.pornhub.com/view_video.php?viewkey=" + remote_id,
            "duration": None,
            "thumbnail": to_text(thumb.group(1)) if thumb else None,
            "view_count": None,
            "tags": tags[:6],
            "people": people[:4],
        })
    return out


def _fetch_pornhub(mode: str, query: str, page: int,
                   settings: dict | None, log=None,
                   channels: list[dict] | None = None,
                   on_progress=None, stop=None) -> tuple[list, bool]:
    """Карточки страницы PH. Страница площадки - параметром ?page=N.

    Площадка отдаёт ~44 карточки на страницу; has_more решаем по длине
    (не по нашему PAGE_SIZE), иначе «Загрузить ещё» зависало бы на
    первой странице. Ход прогона считает fetch_all (итог страницы не назван),
    здесь - одна страница.
    """
    if mode == "tag" and query:
        url = ("https://www.pornhub.com/video/tag/"
               + quote(query, safe="")
               + (f"?page={page}" if page > 1 else ""))
    elif mode == "search" and query:
        url = ("https://www.pornhub.com/video/search?search="
               + quote(query, safe="")
               + (f"&page={page}" if page > 1 else ""))
    else:
        url = ("https://www.pornhub.com/video"
               + (f"?page={page}" if page > 1 else ""))
    html = _http_get(url, settings)
    cards = _parse_ph_cards(html)
    if log:
        log(f"Каталог PornHub: {len(cards)} карточек со страницы {url}")
    return cards, len(cards) >= PAGE_SIZE


# ------------------- HTTP-адаптеры источников (L3.1) ------------------- #
# Kemono/Coomer/Pawchive, Hitomi и HentaiChan уже умеют листинги в
# app/sources.py: здесь они приводятся к механизму каталога (FETCHERS) -
# одна страница карточек, has_more и честный kind отказа. Запись адаптера
# (flat_entry) переводится в форму _normalize, чтобы формат карточки
# остался один для всех площадок.


def _entry_raw(entry: dict, platform: str) -> dict:
    """Запись снапшота HTTP-адаптера -> вход общего _normalize.

    У адаптеров запись уже нормализована под БД (remote_id/thumb/…), а
    карточка каталога собирается общим _normalize: приводим имена полей
    (id/title/thumbnail/upload_date/...), не меняя сами данные.
    """
    entry = entry if isinstance(entry, dict) else {}
    channel = (entry.get("channel")
               if isinstance(entry.get("channel"), dict) else {})
    return {
        "id": entry.get("remote_id"),
        "title": entry.get("title"),
        "url": entry.get("webpage_url"),
        "webpage_url": entry.get("webpage_url"),
        "thumbnail": entry.get("thumb"),
        "duration": entry.get("duration_s"),
        "view_count": entry.get("view_count"),
        "upload_date": entry.get("uploaded_at"),
        "channel": channel.get("title"),
        "channel_id": channel.get("remote_id"),
        "tags": entry.get("platform_tags") or [],
    }


def _listing_kind(kind: str) -> str:
    """kind FetchError -> kind CatalogError (одна причина отказа).

    blocked/bot/network - сеть или подтверждение: каталог называет это
    blocked (VPN/повтор/mesh). unsupported остаётся собой, остальное -
    empty («площадка ответила, но данных нет»).
    """
    kind = str(kind or "empty")
    if kind in ("blocked", "bot", "network"):
        return "blocked"
    if kind == "unsupported":
        return "unsupported"
    return "empty"


def _listing(fn, *args, fail_page: int = 1, **kwargs):
    """Вызов листинга адаптера: отмена и отказы -> язык каталога.

    None - прогон остановлен (отмена) или страница за концом списка:
    каталог трактует это как конец листа, а не как ошибку площадки.
    """
    try:
        return fn(*args, **kwargs)
    except sources.Aborted:
        return None
    except sources.FetchError as exc:
        if fail_page > 1 and getattr(exc, "kind", "") == "empty":
            return None          # пусто за первой страницей = конец списка
        raise CatalogError(str(exc), kind=_listing_kind(
            getattr(exc, "kind", ""))) from exc


def _kemono_fetcher(platform: str):
    """Листинг Kemono-семейства: тег / поиск / свежие посты."""

    def fetch(mode: str, query: str, page: int, settings: dict | None,
              log=None, channels: list[dict] | None = None,
              on_progress=None, stop=None) -> tuple[list, bool]:
        if mode == "channel":
            raise CatalogError(
                "Канал Kemono открывается ссылкой в «Добавить», а каталог "
                "листает теги, поиск и свежие посты", kind="unsupported")
        snapshot = _listing(
            sources.fetch_kemono_listing, platform,
            tag=(query if mode == "tag" else ""),
            query=(query if mode == "search" else ""),
            page=page, limit=PAGE_SIZE, settings=settings, stop=stop,
            fail_page=page)
        if snapshot is None:
            return [], False
        raw = [_entry_raw(entry, platform)
               for entry in snapshot.get("entries") or []]
        if log:
            log(f"Каталог {platform}: {len(raw)} карточек, стр. {page}")
        return raw, bool(snapshot.get("has_more"))

    return fetch


def _hitomi_catalog_url(mode: str, query: str) -> str:
    """Адрес каталога Hitomi: готовая ссылка, канал-артист или тег."""
    text = str(query or "").strip()
    if text.startswith(("http://", "https://")):
        return text           # каталог артиста/серии/персонажа - как есть
    if mode == "channel":
        name = metadata.split_hitomi_channel_id(text) or text
        return metadata.hitomi_channel_url(name) or ""
    if text:
        return f"https://hitomi.la/tag/{quote(text, safe='')}-all.html"
    return ""


def _fetch_hitomi(mode: str, query: str, page: int, settings: dict | None,
                  log=None, channels: list[dict] | None = None,
                  on_progress=None, stop=None) -> tuple[list, bool]:
    url = _hitomi_catalog_url(mode, query)
    if not url:
        raise CatalogError(
            "Hitomi: каталог открывается тегом или ссылкой на каталог - "
            "введите тег в поиск", kind="unsupported")
    snapshot = _listing(sources.fetch_hitomi_listing, url,
                        settings=settings, stop=stop, page=page,
                        limit=PAGE_SIZE, fail_page=page)
    if snapshot is None:
        return [], False
    raw = [_entry_raw(entry, "hitomi")
           for entry in snapshot.get("entries") or []]
    if log:
        log(f"Каталог Hitomi: {len(raw)} карточек, стр. {page}")
    return raw, bool(snapshot.get("has_more"))


def _fetch_hentaichan(mode: str, query: str, page: int,
                      settings: dict | None, log=None,
                      channels: list[dict] | None = None,
                      on_progress=None, stop=None) -> tuple[list, bool]:
    if mode == "channel":
        raise CatalogError(
            "Канал HentaiChan открывается ссылкой в «Добавить», а каталог "
            "листает поиск и общий список", kind="unsupported")
    text = query if mode in ("search", "tag") else ""
    data = _listing(sources.fetch_hentaichan_catalog, text, page=page,
                    pages=1, settings=settings, stop=stop, fail_page=page)
    if data is None:
        return [], False
    raw: list[dict] = []
    for card in data.get("items") or []:
        card = card if isinstance(card, dict) else {}
        slug = str(card.get("slug") or "")
        if not slug:
            continue
        raw.append({
            "id": slug,
            "title": card.get("name") or slug,
            "url": f"{sources.HENTAICHAN_FRONT}/manga/{quote(slug, safe='')}",
            "thumbnail": card.get("cover") or card.get("src"),
            "view_count": card.get("views"),
            "like_count": card.get("likes"),
        })
    if log:
        log(f"Каталог HentaiChan: {len(raw)} карточек, стр. {page}")
    return raw, bool(data.get("has_next"))


FETCHERS = {
    "youtube": _fetch_youtube,
    "pornhub": _fetch_pornhub,
    "hitomi": _fetch_hitomi,
    "hentaichan": _fetch_hentaichan,
    "kemono": _kemono_fetcher("kemono"),
    "coomer": _kemono_fetcher("coomer"),
    "pawchive": _kemono_fetcher("pawchive"),
}


def catalog_supported(platform: str) -> bool:
    """Площадка отдаёт списки карточек страниц (тренды/поиск/тег)."""
    return str(platform or "").lower() in FETCHERS


def channels_supported(platform: str) -> bool:
    """Площадка отдаёт «новое от каналов» (ленты RSS по UC-id).

    Только YouTube: списки загрузок остальных площадок дат не несут и
    каналов в привычном смысле там нет (PornHub - исполнители/теги),
    поэтому режим «каналы» там превращается в тренды.
    """
    return str(platform or "").lower() == "youtube"


# ---------------------------- RSS каналов ---------------------------- #
# YouTube отдаёт ленту канала (последние ~15 загрузок) с точной датой
# публикации - единственный дешёвый способ получить «свежее от каналов»
# с сортировкой по дате: flat-список страницы канала дат не несёт.

_RSS_ENTRY_RE = re.compile(r"<entry>(.*?)</entry>", re.S)
_RSS_ID_RE = re.compile(r"<yt:videoId>([^<]+)")
_RSS_TITLE_RE = re.compile(r"<title>([^<]+)")
_RSS_PUB_RE = re.compile(r"<published>([^<]+)")
_RSS_THUMB_RE = re.compile(r'<media:thumbnail url="([^"]+)"')
_RSS_VIEWS_RE = re.compile(r'<media:statistics views="([^"]+)"')
_RSS_UPDATED_RE = re.compile(r"<updated>([^<]+)")

CHANNELS_MAX = 12         # каналов в merge одной страницы каталога


def _rss_feed_url(channel: dict) -> str | None:
    """Адрес ленты канала: по UC-id или по ссылке канала."""
    remote_id = to_text(channel.get("remote_id")) or ""
    if remote_id.startswith("UC"):
        return ("https://www.youtube.com/feeds/videos.xml"
                f"?channel_id={remote_id}")
    url = to_text(channel.get("url")) or ""
    match = re.search(r"/channel/(UC[A-Za-z0-9_-]{22})", url)
    if match:
        return ("https://www.youtube.com/feeds/videos.xml"
                f"?channel_id={match.group(1)}")
    return None


def _parse_rss(xml: str, channel_title: str | None) -> list[dict]:
    """Лента канала -> записи карточек (id, title, дата, превью, просмотры)."""
    out: list[dict] = []
    for chunk in _RSS_ENTRY_RE.finditer(xml):
        entry = chunk.group(1)
        video_id = _RSS_ID_RE.search(entry)
        if not video_id:
            continue
        title = _RSS_TITLE_RE.search(entry)
        published = _RSS_PUB_RE.search(entry) or _RSS_UPDATED_RE.search(entry)
        thumb = _RSS_THUMB_RE.search(entry)
        views = _RSS_VIEWS_RE.search(entry)
        out.append({
            "id": video_id.group(1),
            "title": to_text(title.group(1)) if title else video_id.group(1),
            "url": f"https://www.youtube.com/watch?v={video_id.group(1)}",
            "upload_date": published.group(1) if published else None,
            "thumbnail": to_text(thumb.group(1)) if thumb else None,
            "view_count": to_int(views.group(1)) if views else None,
            "channel": channel_title,
        })
    return out


def _fetch_youtube_channels(channels: list[dict], settings: dict | None,
                            log=None, on_progress=None,
                            stop=None) -> tuple[list, bool]:
    """Последние загрузки каналов человека (RSS), сортировка по дате.

    Один GET на канал (дешеве, чем разворачивать страницы каналов),
    датировано - поэтому сортировка «новые» работает честно. Лента
    отдаёт ~15 последних загрузок: глубокая история канала - режим
    «канал» (страница загрузок), где дат нет.

    Ход (on_progress) идёт по каналам: их количество известно заранее,
    поэтому интерфейс показывает «канал 3 из 10» вместо анимированной
    полосы. Карточки приходят частями - человек видит уже собранные
    каналы, пока лента остальных ещё читается.
    """
    records: list[dict] = []
    failed = 0
    read = 0                  # каналов, лента которых реально прочитана
    total = min(len(channels), CHANNELS_MAX)
    done = 0
    for channel in channels[:CHANNELS_MAX]:
        if stop is not None and stop.is_set():
            break                    # отмена: собранное остаётся, итог partial
        title = to_text(channel.get("title")) or to_text(channel.get("remote_id"))
        done += 1
        feed = _rss_feed_url(channel)
        if not feed:
            _report(on_progress, done, total, records,
                    f"канал {title}: нет ленты RSS")
            continue
        try:
            xml = _http_get(feed, settings)
        except CatalogError as exc:
            if getattr(exc, "kind", "") == "blocked":
                if records:
                    # Часть каналов уже прочитана: показываем собранное и
                    # объясняем, что лента остальных не ответила (сеть),
                    # а не роняем прогон без карточек.
                    failed += 1
                    _report(on_progress, done, total, records,
                            f"канал {title}: площадка не ответила")
                    break
                raise
            failed += 1
            _report(on_progress, done, total, records,
                    f"канал {title}: лента не ответила")
            continue
        got = _parse_rss(xml, title)
        records += got
        read += 1                # лента этого канала прочитана
        _report(on_progress, done, total, records,
                f"канал {title}: {len(got)} загрузок")
    # Итог: прочитаны не все ленты (stop, блок площадки, канал без RSS) -
    # список частичный, UI объясняет недостающее, карточки остаются.
    truncated = read < total
    if log:
        log(f"Каталог каналов: {len(records)} записей с {read} из {total} каналов"
            + (f", {failed} недоступно" if failed else "")
            + (", список оборван" if truncated else ""))
    # Новые сверху; без даты - в конец (не выдумываем порядок).
    records.sort(key=lambda item: str(item.get("upload_date") or ""),
                 reverse=True)
    return records, truncated


def _args(platform: str, mode: str, query: str, page) -> tuple[str, str, str, int]:
    """Нормализация запроса каталога (один порядок для fetch и peek)."""
    platform = str(platform or "").lower()
    mode = str(mode or "trending").lower()
    if mode == "home":
        mode = "trending"
    query = str(query or "").strip()
    page = max(to_int(page, 1) or 1, 1)
    if mode == "search" and not query:
        mode = "trending"
    return platform, mode, query, page


def peek_all(platform: str, mode: str = "trending", query: str = "",
             channels: list[dict] | None = None, max_pages: int = MAX_PAGES,
             start_page: int = 1) -> dict | None:
    """Кэш всего прогона без сети: страницы листаются по кэшу.

    None - первой страницы нет вообще. Результат с end=True - список
    полный, воркер не нужен; с end=False (partial) - кэш оборван на
    середине, остальные страницы догружает fetch_all (они тоже проходят
    через кэш, поэтому догрузка дешёвая).
    """
    platform, mode, query, page = _args(platform, mode, query, start_page)
    scope = _scope(channels)
    seen: set[str] = set()
    items: list = []
    pages = 0
    ended = False
    cached: dict | None = None
    while pages < max_pages:
        cached = _cache_get(platform, mode, query, page, scope)
        if not cached:
            break
        cached.pop("_ts", None)
        pages += 1
        _dedup_items(cached.get("items") or [], seen, items)
        if cached.get("end") or not cached.get("has_more"):
            ended = True
            break
        page += 1
    if not items and not ended:
        return None
    steps_done = cached.get("steps_done") if cached else None
    steps_total = cached.get("steps_total") if cached else None
    return {"ok": True, "items": items, "has_more": not ended, "end": ended,
            "partial": not ended, "pages": pages, "max_pages": max_pages,
            # Продолжение - от первой прочитанной страницы, а не от 1:
            # иначе «Загрузить ещё» после start_page=9 снова читал бы 1-2.
            "next_page": max(int(start_page or 1), 1) + pages,
            "steps_done": steps_done or pages, "steps_total": steps_total or pages,
            "source": "cache",
            "platform": platform, "mode": mode, "query": query}


def peek(platform: str, mode: str = "trending", query: str = "",
         page: int = 1, channels: list[dict] | None = None) -> dict | None:
    """Кэш карточек без обращения к сети.

    Повторное открытие вкладки отдаётся мгновенно (и без воркера): кэш
    свежий - сетевой запрос не нужен вообще.
    """
    platform, mode, query, page = _args(platform, mode, query, page)
    cached = _cache_get(platform, mode, query, page, _scope(channels))
    if not cached:
        return None
    cached.pop("_ts", None)
    cached["source"] = "cache"
    return cached


def _scope(channels: list[dict] | None) -> str:
    """Кэш-ключ режима «каналы»: список каналов (их id) часть запроса."""
    if not channels:
        return ""
    return ",".join(str(item.get("remote_id") or item.get("url") or "")
                    for item in channels[:CHANNELS_MAX])


def fetch(platform: str, mode: str = "trending", query: str = "", page: int = 1,
          settings: dict | None = None, force: bool = False, log=None,
          channels: list[dict] | None = None, on_progress=None,
          stop=None) -> dict:
    """Страница карточек площадки: метаданные без скачивания.
    Одна страница; прогон всего листа - fetch_all.
    """
    platform, mode, query, page = _args(platform, mode, query, page)
    scope = _scope(channels)
    if not force:
        cached = _cache_get(platform, mode, query, page, scope)
        if cached:
            cached.pop("_ts", None)
            cached["source"] = "cache"
            return cached
    fetcher = FETCHERS.get(platform)
    if not fetcher:
        raise CatalogError("Каталог этой площадки не поддерживается",
                           kind="unsupported")
    raw, has_more = fetcher(mode, query, page, settings, log,
                            channels=channels, on_progress=on_progress,
                            stop=stop)
    # Дедуп по video_id: разные адреса одной площадки дают одни и те же
    # записи, а «Загрузить ещё» не должен плодить копии.
    items: list = []
    seen: set[str] = set()
    for entry in raw:
        item = _normalize(entry, platform)
        if not item:
            continue
        if item["video_id"] in seen:
            continue
        seen.add(item["video_id"])
        items.append(item)
    if not items:
        if page > 1:
            # Пустая (или дублированная) следующая страница = конец списка,
            # а не ошибка: интерфейс должен остановиться, не показывать
            # «повторить» на пустом месте.
            result = {"ok": True, "items": [], "has_more": False,
                      "source": "site", "platform": platform, "mode": mode,
                      "query": query, "page": page, "end": True}
            _cache_set(platform, mode, query, page, result, scope)
            return result
        raise CatalogError(
            "Площадка ответила, но карточек на этой странице нет "
            "(попробуйте поиск или «Обновить»)", kind="empty")
    result = {"ok": True, "items": items, "has_more": has_more,
              "source": "site", "platform": platform, "mode": mode,
              "query": query, "page": page}
    _cache_set(platform, mode, query, page, result, scope)
    return result


def _dedup_raw(raw: list, platform: str, seen: set, items: list) -> int:
    """Нормализация и дедуп накопленных ЗАПИСЕЙ площадки (RSS/HTML страницы).

    Идемпотентно: список накопленных записей передаётся целиком на каждом
    шаге хода, поэтому повторные вызовы добавляют только новые video_id.
    Возвращает количество добавленных карточек.
    """
    added = 0
    for entry in raw:
        item = _normalize(entry, platform)
        if not item or item["video_id"] in seen:
            continue
        seen.add(item["video_id"])
        items.append(item)
        added += 1
    return added


def _dedup_items(res_items: list, seen: set, items: list) -> int:
    """Дедуп уже нормализованных карточек страницы (то, что отдаёт fetch())."""
    added = 0
    for item in res_items:
        video_id = str(item.get("video_id") or "")
        if not video_id or video_id in seen:
            continue
        seen.add(video_id)
        items.append(item)
        added += 1
    return added


def fetch_all(platform: str, mode: str = "trending", query: str = "",
              settings: dict | None = None, force: bool = False, log=None,
              channels: list[dict] | None = None, on_progress=None,
              stop=None, max_pages: int = MAX_PAGES,
              start_page: int = 1) -> dict:
    """Весь список карточек одним прогоном: страницы листаются внутри,
    карточки приходят частями (on_progress).

    Смысл: сортировка и прокрутка работают по полному списку, а не по
    первой странице, и человек видит карточки, пока остальной лист ещё
    читается.

    * режим «channels» - итог известен заранее (количество каналов), ход
      идёт по каналам: done/total это «канал 3 из 10»;
    * страницы площадки (тренды/поиск/тег/загрузки канала) - площадка итог
      не называет: total=0, done = прочитанные страницы; конец решаем по
      has_more/end или по полностью дублированной странице;
    * stop - отмена: собранное остаётся, partial=True (UI объясняет, что
      лист остановлен, а не «площадка не ответила»);
    * кэш каждой страницы работает внутри fetch(): повторный прогон после
      «Обновить» не ходит на площадку заново.
    """
    platform, mode, query, _page = _args(platform, mode, query, start_page)
    fetcher = FETCHERS.get(platform)
    if not fetcher:
        raise CatalogError("Каталог этой площадки не поддерживается",
                           kind="unsupported")
    seen: set[str] = set()
    items: list = []
    sources: set[str] = set()
    pages = 0
    ended = False
    truncated = False           # каналы прочитаны не все (stop или блок ленты)
    steps: dict = {"done": 0, "total": 0}

    if mode == "channels":
        scope = _scope(channels)
        if not force:
            cached = _cache_get(platform, mode, query, 1, scope)
            if cached:
                cached.pop("_ts", None)
                cached["source"] = "cache"
                cached.setdefault("pages", 1)
                cached.setdefault("max_pages", max_pages)
                cached.setdefault("next_page", 1)
                cached.setdefault("end", not cached.get("has_more"))
                cached.setdefault("partial", False)
                _report(on_progress, 1, 1, cached.get("items") or [],
                        "каналы: кэш профиля")
                return cached

        def channel_report(done: int, total: int, raw: list, stage: str) -> None:
            steps["done"], steps["total"] = done, total
            _dedup_raw(raw, platform, seen, items)
            _report(on_progress, done, total, items, stage)

        raw, truncated = fetcher(mode, query, 1, settings, log, channels=channels,
                                 on_progress=channel_report, stop=stop)
        # Итог листа - по дате ленты (fetcher сортирует records), поэтому
        # накопленный список пересобирается из отсортированных записей:
        # ход по каналам приходит в порядке чтения, финальный порядок - date.
        seen.clear()
        items.clear()
        _dedup_raw(raw, platform, seen, items)
        pages = 1
        # Каналы - один проход: сколько прочитали, столько и показали.
        # Оборванный прогон (stop или лента не ответила) остаётся частичным:
        # карточки прочитанных каналов видны, UI объясняет недостающее.
        ended = True
        sources.add("site")
        _report(on_progress, steps["done"], steps["total"], items,
                "каналы прочитаны" if not truncated else "каналы: список оборван")
    else:
        page = max(int(start_page or 1), 1)
        while pages < max_pages:
            if stop is not None and stop.is_set():
                break
            res = fetch(platform, mode=mode, query=query, page=page,
                        settings=settings, force=force, log=log,
                        channels=channels, stop=stop)
            sources.add(str(res.get("source") or "site"))
            added = _dedup_items(res.get("items") or [], seen, items)
            pages += 1
            ended = (not res.get("has_more") or res.get("end")
                     or (page > int(start_page or 1) and not added))
            _report(on_progress, pages, 0, items, f"страница {page}")
            if ended:
                break
            page += 1

    # Частичный список: остановлен человеком (stop) или оборван на середине
    # (каналы: часть лент не ответила). Карточки, которые пришли, остаются.
    partial = (stop is not None and stop.is_set()) or truncated
    if not items and not partial:
        if mode == "channels":
            raise CatalogError(
                "Каналы не отдали последних загрузок (лента недоступна "
                "или у каналов нет RSS)", kind="empty")
        raise CatalogError(
            "Площадка ответила, но карточек нет "
            "(попробуйте поиск или «Обновить»)", kind="empty")
    result = {"ok": True, "items": items, "has_more": not ended,
              "end": ended, "partial": partial, "pages": pages,
              "max_pages": max_pages,
              # Продолжение - от первой прочитанной страницы, а не от 1:
              # иначе «Загрузить ещё» после start_page=9 снова читал бы 1-2.
              "next_page": max(int(start_page or 1), 1) + pages,
              "steps_done": steps["done"], "steps_total": steps["total"],
              "source": "+".join(sorted(sources)) or "site",
              "platform": platform, "mode": mode, "query": query}
    if mode == "channels":
        # Проход по каналам - одна «страница»: её и кэшируем (лист глубже
        # не листается, а повторный прогон должен быть мгновенным).
        _cache_set(platform, mode, query, 1, result, _scope(channels))
    return result
