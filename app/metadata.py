"""Нормализация метаданных: сырой info-dict площадки -> строки таблиц.

Правила, которые держит этот модуль:
  * raw_json - источник истины, но «хвостов» в нём быть не должно:
    списки форматов и субтитров (десятки килобайт на видео) заменяются
    сводками, иначе библиотека из 10 000 видео раздула бы файл базы;
  * тонкие колонки - только то, что участвует в индексе, сортировке
    и поиске: они пишутся здесь один раз и не пересчитываются;
  * неизвестное -> None, а не "" и не 0: пустая дата и отсутствие даты
    в запросах различимы.
"""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import platforms as platforms_mod
from .util import iso_date, norm_title, to_int, to_text

PLATFORM = "youtube"

# Ключевые слова, из-за которых info-dict раздувается на десятки килобайт.
# Их ценность для индекса нулевая: форматы меняются от запроса к запросу.
_HEAVY_KEYS = ("formats", "requested_formats", "automatic_captions",
               "subtitles", "thumbnails", "comment_count")

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,64}$")

# Площадки, которые отдают АУДИО (E0): ссылки этих хостов классифицируются
# как audio-строки. Реестр площадок (platforms.py) эти хосты пока не
# знает - functional id здесь локальные: добавление в реестр - следующий
# этап, а классификация уже работает и не гадаеет о «видео» на audio-хосте.
_AUDIO_HOSTS = {"soundcloud.com": "soundcloud", "bandcamp.com": "bandcamp"}

# Extractors yt-dlp, запись которых - аудиодорожка (не видеопоток).
_AUDIO_EXTRACTORS = {"soundcloud", "bandcamp"}

# Kemono-семейство (kemono.cr / coomer.st / pawchive.pw): площадки с общей
# схемой URL и API. remote_id составной - "<service>:<creator>:<post>"
# (у канала "<service>:<creator>"): id поста уникален только в пределах
# сервиса, а creator в пути может percent-encoded.
KEMONO_PLATFORMS = ("kemono", "coomer", "pawchive")
_KEMONO_HOSTS = {"kemono": "kemono.cr", "coomer": "coomer.st",
                 "pawchive": "pawchive.pw"}
# Первый сегмент пути, который не может быть названием сервиса (patreon и
# пр.): служебные страницы площадки.
_KEMONO_RESERVED = {"posts", "post", "api", "data", "thumbnail", "static",
                    "assets", "account", "login", "signup", "logout",
                    "artists", "favicon.ico"}

# Hitomi.la: галерея = набор страниц-картинок, id - завершающее число.
# Типы галерей (первый сегмент канонического URL /<type>/<slug>-<id>.html).
HITOMI_TYPES = ("doujinshi", "manga", "artistcg", "gamecg", "imageset",
                "anime")
# Страницы-каталоги /<area>/<name>-<language>.html: канал - только artist,
# прочие - теги (серия, персонаж, группа, тип).
_HITOMI_LIST_AREAS = ("artist", "tag", "series", "character", "group", "type")
_HITOMI_ID_RE = re.compile(r"(\d+)$")


def audio_host_of(url: str) -> str | None:
    """Хост аудио-площадки (functional id) или None для прочих хостов."""
    host = (urlparse(url).netloc or "").lower().split(":")[0]
    if host in _AUDIO_HOSTS:
        return _AUDIO_HOSTS[host]
    for base, platform in _AUDIO_HOSTS.items():
        if host.endswith("." + base):
            return platform
    return None


def _audio_hint(info: dict) -> bool:
    """Что info-запись - аудиодорожка (честно: только признаки yt-dlp).

    type='audio' у записей аудио-экстракторов; vcodec=None при разрешённом
    acodec - audio-only поток; vcodec=None и acodec=None вместе - «не
    известно», а не аудио: битрейт и кодек нам тогда не принадлежат.
    Экстракторы soundcloud/bandcamp - их собственные признаки.
    """
    if not isinstance(info, dict):
        return False
    if str(info.get("type") or "").lower() == "audio":
        return True
    extractor = str(info.get("extractor") or "").split(":", 1)[0]
    if extractor in _AUDIO_EXTRACTORS:
        return True
    acodec = to_text(info.get("acodec"))
    vcodec = info.get("vcodec")
    return bool(acodec) and (vcodec is None or str(vcodec) == "NoneType")


def _media_hint(info: dict) -> str | None:
    """Тип дорожки записи: явный media_kind адаптера или честный hint yt-dlp.

    Явное значение приходит от адаптеров, которые сами разобрали файлы
    (Kemono: пост может быть картинкой или аудио). None - «не известно».
    """
    if not isinstance(info, dict):
        return None
    explicit = str(info.get("media_kind") or "").lower()
    if explicit in ("audio", "image"):
        return explicit
    return "audio" if _audio_hint(info) else None


def _classify_soundcloud(parsed, result: dict) -> dict:
    """Soundcloud (E0): /@handle/track - трек, /@handle - профиль автора.

    Идентичность решается на fetch: remote_id берём из info yt-dlp
    (numeric id трека), slug из пути - placeholder video_id, чтобы
    add-flow не падал на «unknown». Правила пути - известные формы
    ссылок площадки; сложное (search/плейлисты площадки) - unknown.
    """
    segments = [s for s in (parsed.path or "").split("/") if s]
    if not segments or segments[0] in ("people", "sounds", "discover"):
        return result
    handle = segments[0].lstrip("@")
    if len(segments) >= 2:
        result["video_id"] = segments[1]
        result["handle"] = handle
        result["kind"] = "video"
    else:
        result["handle"] = handle
        result["kind"] = "channel"
    return result


def _classify_bandcamp(parsed, query: dict, result: dict) -> dict:
    """Bandcamp (E0): /album/<slug> - альбом (список треков),
    /album/<slug>/<track> - трек, поддомен художника - канал.

    Точная форма трека уточняется на fetch (info альбома отдаёт entries);
    здесь только конечные формы URL, без гадания о прочих местах площадки.
    """
    path = parsed.path or ""
    match = re.match(r"/album/([^/?#]+)/([^/?#]+)", path)
    if match:
        result["playlist_id"] = match.group(1)
        result["video_id"] = match.group(2)
        result["kind"] = "video"
        return result
    match = re.match(r"/album/([^/?#]+)", path)
    if match:
        result["playlist_id"] = match.group(1)
        result["kind"] = "playlist"
        return result
    track = (query.get("track") or [None])[0]
    if track:
        result["video_id"] = str(track)
        result["kind"] = "video"
        return result
    host = (parsed.netloc or "").lower()
    prefix = (host[: -len(".bandcamp.com")]
              if host.endswith(".bandcamp.com") else "")
    if prefix and prefix != "www":
        result["handle"] = prefix
        result["kind"] = "channel"
    return result


def kemono_host(platform: str) -> str:
    """Основной домен Kemono-семейства (у pawchive зеркало .st - не медиа)."""
    return _KEMONO_HOSTS.get(str(platform or ""), _KEMONO_HOSTS["kemono"])


def kemono_channel_id(service, creator) -> str | None:
    """Составной id канала: «<service>:<creator>» (None - части нет)."""
    service = str(service or "").strip().lower()
    creator = str(creator or "").strip()
    if not service or not creator:
        return None
    return f"{service}:{creator}"


def kemono_video_id(service, creator, post) -> str | None:
    """Составной id поста: «<service>:<creator>:<post>».

    id поста уникален только в пределах сервиса, поэтому без service и
    creator он не идентифицирует запись.
    """
    channel = kemono_channel_id(service, creator)
    post = str(post or "").strip()
    if not channel or not post:
        return None
    return f"{channel}:{post}"


def split_kemono_channel_id(remote_id) -> tuple[str, str] | None:
    """Обратный разбор «<service>:<creator>» -> (service, creator).

    creator берёт остаток строки: двоеточия в нём допустимы, схема от
    этого не ломается.
    """
    service, sep, creator = str(remote_id or "").partition(":")
    if not sep or not service or not creator:
        return None
    return service, creator


def split_kemono_video_id(remote_id) -> tuple[str, str, str] | None:
    """Обратный разбор «<service>:<creator>:<post>».

    Первая часть - service, последняя - post, всё между ними - creator
    (он может содержать двоеточия): смена схемы id разбирается здесь.
    """
    parts = str(remote_id or "").split(":")
    if len(parts) < 3 or not parts[0] or not parts[-1]:
        return None
    creator = ":".join(parts[1:-1])
    if not creator:
        return None
    return parts[0], creator, parts[-1]


def kemono_channel_url(platform: str, channel_id) -> str | None:
    """Канонический URL канала: https://<host>/<service>/user/<creator>."""
    parts = split_kemono_channel_id(channel_id)
    if not parts:
        return None
    service, creator = parts
    return (f"https://{kemono_host(platform)}/{quote(service, safe='')}"
            f"/user/{quote(creator, safe='')}")


def hitomi_gallery_id(value) -> str | None:
    """id галереи Hitomi строкой (None - числа в значении нет).

    galleryinfo отдаёт id то числом, то строкой, а из URL он приходит
    завершающим числом слага: одна нормализация на все источники.
    """
    text = to_text(value)
    if not text:
        return None
    match = _HITOMI_ID_RE.search(text)
    return match.group(1) if match else None


def hitomi_channel_id(name) -> str | None:
    """Составной id канала-артиста: «artist:<имя>»."""
    name = to_text(name)
    return f"artist:{name}" if name else None


def split_hitomi_channel_id(remote_id) -> str | None:
    """Обратный разбор «artist:<имя>» -> имя (None - не канал)."""
    prefix, sep, name = str(remote_id or "").partition(":")
    if not sep or prefix != "artist" or not name:
        return None
    return name


def hitomi_channel_url(name) -> str | None:
    """Канонический URL артиста: https://hitomi.la/artist/<имя>-all.html."""
    name = to_text(name)
    if not name:
        return None
    return f"https://hitomi.la/artist/{quote(name, safe='')}-all.html"


def _hitomi_list_path(path: str) -> tuple[str, str, str] | None:
    """(area, name, language) пути каталога Hitomi или None."""
    match = re.match(
        r"^/(%s)/(.+)-([a-z]+)\.html$" % "|".join(_HITOMI_LIST_AREAS),
        path or "")
    if not match:
        return None
    area, name, language = match.groups()
    return area, unquote(name), language


def hitomi_list_target(url) -> tuple[str, str, str] | None:
    """(area, name, language) страницы каталога Hitomi (None - не каталог)."""
    return _hitomi_list_path(urlparse(str(url or "")).path or "")


# HentaiChan (hentaichan.cc): SSR Next.js без своего API - адаптер читает
# HTML/RSC по ключам данных (app/sources.py). UUID-пространства видео и
# картинок не разделены, поэтому remote_id медиа-поста несёт тип:
# "video:<uuid>" / "image:<uuid>".
_HENTAICHAN_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE)
# Роль канала -> сегмент каталога площадки (/catalog/authors|translators).
_HENTAICHAN_CHANNEL_ROLES = {"author": "authors", "translator": "translators"}


def hentaichan_uuid(value) -> str | None:
    """UUID hentaichan (видео/картинка) или None: форма проверяется."""
    text = to_text(value)
    return text if text and _HENTAICHAN_UUID_RE.match(text) else None


def hentaichan_media_id(kind, value) -> str | None:
    """Составной remote_id медиа-поста: "video:<uuid>" / "image:<uuid>".

    Тип обязателен: id видео и картинки - независимые UUID-пространства,
    и голый uuid не говорит, какую страницу открывать.
    """
    kind = to_text(kind)
    value = to_text(value)
    if kind not in ("video", "image") or not value:
        return None
    return f"{kind}:{value}"


def split_hentaichan_media_id(remote_id) -> tuple[str, str] | None:
    """Обратный разбор "<video|image>:<uuid>" (None - не медиа-пост)."""
    kind, sep, value = str(remote_id or "").partition(":")
    if not sep or kind not in ("video", "image") or not value:
        return None
    return kind, value


def hentaichan_channel_id(role, slug) -> str | None:
    """Составной id канала: "author:<slug>" / "translator:<slug>"."""
    role = to_text(role)
    slug = to_text(slug)
    if role not in _HENTAICHAN_CHANNEL_ROLES or not slug:
        return None
    return f"{role}:{slug}"


def split_hentaichan_channel_id(remote_id) -> tuple[str, str] | None:
    """Обратный разбор "<author|translator>:<slug>" -> (роль, slug)."""
    role, sep, slug = str(remote_id or "").partition(":")
    if not sep or role not in _HENTAICHAN_CHANNEL_ROLES or not slug:
        return None
    return role, slug


def hentaichan_channel_url(role, slug) -> str | None:
    """Канонический URL канала: /catalog/<authors|translators>/<slug>."""
    parts = split_hentaichan_channel_id(hentaichan_channel_id(role, slug))
    if not parts:
        return None
    role, slug = parts
    return (f"https://hentaichan.cc/catalog/"
            f"{_HENTAICHAN_CHANNEL_ROLES[role]}/{quote(slug, safe='')}")


# Pixiv (pixiv.net): работа = иллюстрация/манга/угоира, у автора - профиль.
# Ссылка /artworks/<id> не говорит тип, а id-пространства работ могут
# пересекаться - поэтому локатор ссылки "artwork:<id>", а составной
# remote_id "<illust|manga|ugoira>:<id>" появляется после ответа API.
# Канал - автор: "user:<id>".
_PIXIV_WORK_KINDS = ("illust", "manga", "ugoira")
_PIXIV_ID_RE = re.compile(r"^\d+$")


def pixiv_artwork_id(value) -> str | None:
    """Локатор работы из ссылки: "artwork:<id>" (None - не число)."""
    text = to_text(value)
    return f"artwork:{text}" if text and _PIXIV_ID_RE.match(text) else None


def split_pixiv_artwork_id(remote_id) -> str | None:
    """Обратный разбор "artwork:<id>" -> id (None - не локатор работы)."""
    prefix, sep, value = str(remote_id or "").partition(":")
    if not sep or prefix != "artwork" or not _PIXIV_ID_RE.match(value):
        return None
    return value


def pixiv_work_id(kind, value) -> str | None:
    """Составной remote_id работы: "<illust|manga|ugoira>:<id>"."""
    kind = to_text(kind)
    value = to_text(value)
    if kind not in _PIXIV_WORK_KINDS or not value \
            or not _PIXIV_ID_RE.match(value):
        return None
    return f"{kind}:{value}"


def split_pixiv_work_id(remote_id) -> tuple[str, str] | None:
    """Обратный разбор "<kind>:<id>" -> (kind, id) или None."""
    kind, sep, value = str(remote_id or "").partition(":")
    if not sep or kind not in _PIXIV_WORK_KINDS \
            or not _PIXIV_ID_RE.match(value):
        return None
    return kind, value


def pixiv_channel_id(user_id) -> str | None:
    """Составной id автора: "user:<id>" (None - не число)."""
    text = to_text(user_id)
    return f"user:{text}" if text and _PIXIV_ID_RE.match(text) else None


def split_pixiv_channel_id(remote_id) -> str | None:
    """Обратный разбор "user:<id>" -> id (None - не автор)."""
    prefix, sep, value = str(remote_id or "").partition(":")
    if not sep or prefix != "user" or not _PIXIV_ID_RE.match(value):
        return None
    return value


def pixiv_channel_url(user_id) -> str | None:
    """Канонический URL автора: https://www.pixiv.net/users/<id>."""
    value = split_pixiv_channel_id(pixiv_channel_id(user_id))
    if not value:
        return None
    return f"https://www.pixiv.net/users/{quote(value, safe='')}"


def video_key(platform: str, remote_id: str) -> str:
    """Стабильный ключ записи: «youtube:dQw4w9WgXcQ»."""
    return f"{platform}:{remote_id}"


def local_key(path: str) -> str:
    """Ключ для файла, у которого нет площадочного ID.

    Хеш пути (не содержимого): один и тот же файл в одной и той же папке
    всегда одна запись, а после переезда в другую папку скан найдёт его
    по хешу содержимого и перепривяжет, не плодя дубль.
    """
    digest = hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()
    return f"local:{digest}"


def slim_info(info: dict) -> str:
    """info-dict для raw_json: полезное целиком, громоздкое - сводкой."""
    if not isinstance(info, dict):
        return ""
    slim = {}
    for key, value in info.items():
        if key in _HEAVY_KEYS:
            continue
        if key == "entries" and isinstance(value, (list, tuple)):
            # Записи плейлиста живут в playlist_items, а не в JSON.
            slim["entries_count"] = len(value)
            continue
        slim[key] = value
    if isinstance(info.get("subtitles"), dict):
        slim["subtitles_available"] = sorted(info["subtitles"])
    if isinstance(info.get("automatic_captions"), dict):
        slim["captions_available"] = sorted(info["automatic_captions"])
    if isinstance(info.get("thumbnails"), list) and info["thumbnails"]:
        slim["thumbnail_last"] = info["thumbnails"][-1].get("url")
    if isinstance(info.get("formats"), list):
        slim["formats_count"] = len(info["formats"])
    try:
        return json.dumps(slim, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return ""


def _avatar_url(info: dict) -> str | None:
    """URL аватара автора из info-dict: явные поля или лучший thumbnail."""
    if not isinstance(info, dict):
        return None
    for key in ("channel_thumbnail", "uploader_avatar", "avatar"):
        value = info.get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value
    best = None
    for item in info.get("thumbnails") or []:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue
        width = item.get("width") or 0
        if best is None or width > best[0]:
            best = (width, url)
    return best[1] if best else None


def _with_avatar(ref, info: dict):
    """Добавить avatar_url к ссылке канала: repo сохранит URL в raw_json."""
    if isinstance(ref, dict):
        url = _avatar_url(info)
        if url:
            return {**ref, "avatar_url": url}
    return ref


def channel_ref(info: dict, platform: str = PLATFORM) -> dict | None:
    """Автор из info-dict: предпочитаем канонический UC-id, иначе заголовок.

    youtube даёт channel_id (UC...), но в плоских записях плейлиста его
    может не быть - остаётся title. Ключ из заголовка помечен префиксом
    «title:», чтобы реальный id, найденный позже, не сошёлся с ним сам:
    repo умеет переносить такие записи на настоящий канал.
    """
    if not isinstance(info, dict):
        return None
    if platform in KEMONO_PLATFORMS:
        # Kemono: канал адресуется составным id «service:creator»; без него
        # title-фолбэк создал бы канал-призрак - честно None.
        channel_id = to_text(info.get("channel_id"))
        if channel_id and split_kemono_channel_id(channel_id):
            return {"platform": platform, "remote_id": channel_id,
                    "title": (to_text(info.get("channel"))
                              or to_text(info.get("uploader"))),
                    "handle": to_text(info.get("uploader")),
                    "url": kemono_channel_url(platform, channel_id),
                    "fallback": False}
        return None
    if platform == "hitomi":
        # Hitomi: канал - артист, id составной «artist:<имя>» (тот же
        # принцип, что у Kemono: без id title-фолбэк плодил бы призраков).
        name = split_hitomi_channel_id(info.get("channel_id"))
        if not name:
            return None
        return {"platform": platform, "remote_id": hitomi_channel_id(name),
                "title": to_text(info.get("channel")) or name,
                "handle": name, "url": hitomi_channel_url(name),
                "fallback": False}
    if platform == "hentaichan":
        # HentaiChan: канал - автор/переводчик, id составной
        # "author:<slug>"/"translator:<slug>"; без него title-фолбэк
        # создавал бы канал-призрак - честно None.
        parts = split_hentaichan_channel_id(info.get("channel_id"))
        if not parts:
            return None
        role, slug = parts
        return {"platform": platform,
                "remote_id": hentaichan_channel_id(role, slug),
                "title": to_text(info.get("channel")) or slug,
                "handle": slug,
                "url": hentaichan_channel_url(role, slug),
                "fallback": False}
    if platform == "pixiv":
        # Pixiv: канал - автор, id составной "user:<id>"; без него
        # title-фолбэк плодил бы канал-призрак - честно None.
        user_id = split_pixiv_channel_id(info.get("channel_id"))
        if not user_id:
            return None
        return {"platform": platform,
                "remote_id": pixiv_channel_id(user_id),
                "title": to_text(info.get("channel")) or user_id,
                "handle": user_id, "url": pixiv_channel_url(user_id),
                "fallback": False}
    channel_id = to_text(info.get("channel_id"))
    if channel_id and _CHANNEL_ID_RE.match(channel_id):
        return {"platform": platform, "remote_id": channel_id,
                "title": to_text(info.get("channel")) or to_text(info.get("uploader")),
                "handle": to_text(info.get("uploader")) if str(info.get("uploader") or "").startswith("@") else None,
                "url": _channel_url(channel_id), "fallback": False}
    uploader_id = to_text(info.get("uploader_id"))
    if uploader_id and _CHANNEL_ID_RE.match(uploader_id):
        return {"platform": platform, "remote_id": uploader_id,
                "title": to_text(info.get("channel")) or to_text(info.get("uploader")),
                "handle": None, "url": _channel_url(uploader_id), "fallback": False}
    title = to_text(info.get("channel")) or to_text(info.get("uploader"))
    if not title:
        return None
    digest = hashlib.sha1(norm_title(title).encode("utf-8")).hexdigest()[:16]
    return {"platform": platform, "remote_id": f"title:{digest}", "title": title,
            "handle": None, "url": None, "fallback": True}


def _channel_url(remote_id: str) -> str | None:
    return f"https://www.youtube.com/channel/{remote_id}" if remote_id.startswith("UC") else None


def _platform_tags(info: dict) -> list | None:
    """Теги площадки из info (None = «в ответе не было»).

    Отличие важно: None не трогает связи строки (быстрый синк без
    tags), пустой список означает «площадка вернула пусто».
    """
    tags = info.get("tags")
    return ([str(t)[:80] for t in tags[:50]]
            if isinstance(tags, list) else None)


def normalize_video(info: dict, platform: str = PLATFORM, origin: str = "yt-dlp") -> dict:
    """Строка таблицы videos (+ вложенный «channel» для repo.upsert_video)."""
    info = info if isinstance(info, dict) else {}
    remote_id = to_text(info.get("id")) or ""
    thumb = to_text(info.get("thumbnail"))
    if not thumb and isinstance(info.get("thumbnails"), list) and info["thumbnails"]:
        thumb = to_text(info["thumbnails"][-1].get("url"))
    description = to_text(info.get("description"))
    return {
        "platform": platform,
        "remote_id": remote_id,
        "key": video_key(platform, remote_id) if remote_id else None,
        "title": to_text(info.get("title")),
        "description": description,
        # Дата ВЫХОДА: release_date (публикация; у премьер - назначенная)
        # важнее upload_date (когда файл загрузили).
        "uploaded_at": iso_date(info.get("release_date") or info.get("upload_date")),
        "duration_s": to_int(info.get("duration")),
        "view_count": to_int(info.get("view_count")),
        "like_count": to_int(info.get("like_count")),
        "comment_count": to_int(info.get("comment_count")),
        "category": to_text(info.get("category")),
        "webpage_url": to_text(info.get("webpage_url")) or to_text(info.get("url")),
        "thumb_url": thumb,
        "raw_json": slim_info(info),
        "origin": origin,
        "channel": _with_avatar(channel_ref(info, platform), info),
        "platform_tags": _platform_tags(info),
        # Тип дорожки (E0): 'audio' по честным признакам info (см. _audio_hint),
        # None - «не известно» (площадка про тип молчит, coalesce не трогает).
        "media_kind": _media_hint(info),
    }


def _classify_vk(parsed, query: dict, result: dict) -> dict:
    """VK-правила классификации (P5).

    Форматы видео: `video?z=video-101_5` (современный адрес), классика
    `/video-101_5` и `/video/-101_5` (owner_id_video_id - ровно то, что
    yt-dlp кладёт в id), клипы `/@handle/clip123_5`. Владелец с одним
    сегментом пути (`/python`, `/club123`) - канал. Сложные адреса
    подборок не гадаем: честный unknown, живые ссылки уточним пробой.
    """
    path = parsed.path or ""
    z = str((query.get("z") or [""])[0])
    match = re.search(r"(-?\d+_\d+)", z)
    if match:
        result["video_id"] = match.group(1)
        result["kind"] = "video"
        return result
    match = re.match(r"/video/(-?\d+_\d+)", path)
    if not match:
        match = re.match(r"/video(-?\d+_\d+)", path)
    if not match:
        match = re.search(r"/clip(-?\d+_\d+)", path)
    if match:
        result["video_id"] = match.group(1)
        result["kind"] = "video"
        return result
    match = re.match(r"/([^/]+?)/?$", path)
    if match and match.group(1) not in ("video", "clip", "wall",
                                        "feed", "search", "groups",
                                        "apps", "settings"):
        result["handle"] = match.group(1)
        result["kind"] = "channel"
    return result


def video_url(platform: str, remote_id: str) -> str | None:
    """Канонический URL видео по платформе (фолбэки и «открыть на
    площадке»): youtube-шаблон ломал бы PH-строки."""
    remote_id = to_text(remote_id) or ""
    if not remote_id:
        return None
    # E0: аудио-площадки (soundcloud/bandcamp) адрес трека не собирают из
    # id - гадать не будем; живой URL строки лежит в webpage_url (raw_json
    # и поле строки), фолбэк youtube-шаблон для них был бы ложью.
    if platform in _AUDIO_HOSTS.values():
        return None
    if platform == "pornhub":
        return ("https://www.pornhub.com/view_video.php?viewkey="
                + remote_id)
    if platform == "vk":
        # remote_id = owner_id_video_id (напр. -101_12345)
        return f"https://vk.com/video{remote_id}"
    if platform in KEMONO_PLATFORMS:
        # remote_id = service:creator:post - канонический адрес поста.
        parts = split_kemono_video_id(remote_id)
        if not parts:
            return None
        service, creator, post = parts
        return (f"https://{kemono_host(platform)}/{quote(service, safe='')}"
                f"/user/{quote(creator, safe='')}/post/{quote(post, safe='')}")
    if platform == "hitomi":
        # id -> каноническая короткая форма /galleries/<id>.html.
        gallery_id = hitomi_gallery_id(remote_id)
        if not gallery_id:
            return None
        return f"https://hitomi.la/galleries/{gallery_id}.html"
    if platform == "hentaichan":
        # remote_id медиа-поста несёт тип: video:<uuid> / image:<uuid>.
        parts = split_hentaichan_media_id(remote_id)
        if not parts:
            return None
        kind, value = parts
        segment = "videos" if kind == "video" else "images"
        return f"https://hentaichan.cc/{segment}/{quote(value, safe='')}"
    if platform == "pixiv":
        # remote_id работы несёт тип: illust|manga|ugoira:<id>. Страница у
        # всех типов одна (/artworks/<id>).
        parts = split_pixiv_work_id(remote_id)
        if not parts:
            return None
        _kind, value = parts
        return f"https://www.pixiv.net/artworks/{quote(value, safe='')}"
    # Чужая площадка без своего шаблона - честно None, а не youtube-адрес:
    # подставлять его VK/составным id было бы ложной ссылкой.
    if platform == PLATFORM:
        return f"https://www.youtube.com/watch?v={remote_id}"
    return None


def normalize_playlist(info: dict, kind: str = "remote", platform: str = PLATFORM) -> dict:
    """Строка таблицы playlists."""
    info = info if isinstance(info, dict) else {}
    remote_id = to_text(info.get("id")) or ""
    return {
        "platform": platform,
        "remote_id": remote_id,
        "title": to_text(info.get("title")),
        "description": to_text(info.get("description")),
        "kind": kind,
        "url": to_text(info.get("webpage_url")) or to_text(info.get("url")),
        "item_count": to_int(info.get("playlist_count") or info.get("n_entries")),
        "raw_json": slim_info(info),
        "channel": _with_avatar(channel_ref(info, platform), info),
    }


def flat_entry(entry, position: int, platform: str = PLATFORM) -> dict:
    """Запись снапшота -> то, что писать в строки videos.

    entry может быть None (приватное/удалённое видео в списке) - тогда
    получаем «дырку» с флагом unavailable: она попадёт в счётчик
    «пропущено» диалога и не создаст строку в БД.

    Режим извлечения бывает разным (см. настройку «Глубина синка»):
    быстрый плоский список даёт длительность/просмотры/обложку, полный -
    и лайки, и комменты, и даты. Поэтому поля собираем «если есть»:
    медленный синк молча дополняет то, что быстрый не смог.
    """
    if not isinstance(entry, dict):
        return {"position": position, "remote_id": None, "title": None,
                "unavailable": True, "channel": None}
    remote_id = to_text(entry.get("id"))
    thumb = to_text(entry.get("thumbnail"))
    if not thumb and isinstance(entry.get("thumbnails"), list) and entry["thumbnails"]:
        last = entry["thumbnails"][-1]
        if isinstance(last, dict):
            thumb = to_text(last.get("url"))
    return {
        "position": position,
        "remote_id": remote_id,
        "title": to_text(entry.get("title")),
        "duration_s": to_int(entry.get("duration")),
        "uploaded_at": iso_date(entry.get("release_date")
                                or entry.get("upload_date")),
        "view_count": to_int(entry.get("view_count")),
        "like_count": to_int(entry.get("like_count")),
        "comment_count": to_int(entry.get("comment_count")),
        "description": to_text(entry.get("description")),
        "category": to_text(entry.get("category")),
        "thumb": thumb,
        # Сырой info-dict записи: в быстром режиме тонкий (upsert с
        # full=False всё равно не затрёт им богатую карточку), в полном -
        # полный.
        "raw": slim_info(entry),
        "unavailable": not bool(remote_id),
        # webpage_url важнее url: у адаптеров url - прямая ссылка на медиа,
        # а identity записи - страница поста (Kemono; у yt-dlp-записей
        # webpage_url обычно нет, поведение не меняется).
        "webpage_url": (to_text(entry.get("webpage_url"))
                        or to_text(entry.get("url"))
                        or video_url(platform, remote_id)),
        "channel": _with_avatar(channel_ref(entry, platform), entry),
        # Теги площадки (PH2): строки площадки; None = в источнике их не
        # было (не трогаем связи), [] = площадка явно вернула пусто.
        "platform_tags": _platform_tags(entry),
        # Тип дорожки (E0): тот же честный hint, что в normalize_video.
        # None - «не известно» (площадка про тип молчит), и coalesce
        # в upsert_video оставляет прежнее значение строки.
        "media_kind": _media_hint(entry),
    }


def playlist_kind(playlist_id: str) -> str:
    """RD.../RDMM... - микс, который YouTube пересобирает каждый день."""
    return "mix" if str(playlist_id or "").startswith("RD") else "remote"


def url_host(url: str) -> str:
    """Хост ссылки для сверки с реестром площадок ("" - хост не назван).

    Ссылки приходят и без схемы ("youtube.com/watch?v=..."): тогда хостом
    считается первый сегмент, если он похож на домен (точка, без пробелов
    и userinfo) - "просто текст" хостом не притворяется.
    """
    text = str(url or "")
    try:
        # hostname (а не netloc): без userinfo/порта, IPv6 - без скобок.
        host = (urlparse(text).hostname or "").lower()
    except ValueError:
        # Кривой URL ("http://[::1") - хост не назван, разбор ниже честно
        # откажет, а не роняет HTTP-метод исключением.
        host = ""
    if host:
        return host
    segment = text.split("/", 1)[0].strip().lower()
    if "." in segment and " " not in segment and "@" not in segment:
        return segment.split(":")[0]
    return ""


# PH (PornHub): viewkey короче/длиннее youtube-стиля - свой шаблон.
_PH_VIEWKEY_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def classify_url(url: str) -> dict:
    """Что перед нами: playlist / channel / video / tag / unknown.

    Платформа определяется доменом (PH1): youtube - дефолт для текста БЕЗ
    хоста и классика (youtu.be/shorts/@handle), pornhub.com - свои правила
    (_classify_ph); чужой хост без записи в реестре - platform None.

    Для youtube порядок важен: `watch?v=ID&list=PL...` - это плейлист
    (именно так пользователь и вставляет ссылки), одиночное видео -
    только когда параметра list нет.
    """
    text = to_text(url) or ""
    parsed = urlparse(text)
    host = (parsed.netloc or "").lower().split(":")[0]
    query = parse_qs(parsed.query)
    # Хост без схемы ("youtube.com/watch?...") urlparse не видит - берём его
    # у url_host. Площадка по реестру (P1).
    registry_host = host or url_host(text)
    matched = platforms_mod.by_host(registry_host) if registry_host else None
    # Исторический youtube-дефолт остаётся только для текста БЕЗ хоста
    # ("просто текст"); чужой хост не должен становиться youtube: иначе
    # аудио/HTTP-адаптеры получали бы youtube-правила и youtube-шаблон адреса.
    platform = (str(matched["id"]) if matched
                else (None if registry_host else PLATFORM))
    result = {"kind": "unknown", "url": text, "platform": platform,
              "video_id": None, "playlist_id": None, "channel_id": None,
              "handle": None, "tag": None,
              # Тип дорожки (E0): 'audio' у аудио-площадок, None у прочих.
              # Площадка про «видео» ничего не говорит: None для youtube и
              # прочих хостов и есть «не известно» (coalesce не трогает).
              "media_kind": None}
    audio = audio_host_of(text)
    if audio and not matched:
        # Аудио-площадка (E0): её ссылки - аудио; functional id пока живёт
        # здесь (реестр площадок её не знает - правку реестра делает
        # следующий этап), правила классификации - свои.
        result["platform"] = audio
        result["media_kind"] = "audio"
        if audio == "soundcloud":
            return _classify_soundcloud(parsed, result)
        if audio == "bandcamp":
            return _classify_bandcamp(parsed, query, result)

    if platform is None:
        # Чужой хост без адаптера: unknown, без youtube-правил.
        return result

    if platform == "pornhub":
        return _classify_ph(parsed, query, result)
    if platform == "vk":
        return _classify_vk(parsed, query, result)
    if platform in KEMONO_PLATFORMS:
        return _classify_kemono(parsed, query, result)
    if platform == "hitomi":
        return _classify_hitomi(parsed, query, result)
    if platform == "hentaichan":
        return _classify_hentaichan(parsed, query, result)
    if platform == "pixiv":
        return _classify_pixiv(parsed, query, result)

    playlist_id = (query.get("list") or [None])[0]
    if playlist_id and _PLAYLIST_ID_RE.match(str(playlist_id)):
        result["playlist_id"] = str(playlist_id)

    video_id = (query.get("v") or [None])[0]
    if not video_id and parsed.netloc.endswith("youtu.be"):
        video_id = parsed.path.lstrip("/").split("/")[0] or None
    if not video_id:
        match = re.search(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{11})", text)
        video_id = match.group(1) if match else None
    if video_id and _VIDEO_ID_RE.match(video_id):
        result["video_id"] = video_id

    # /channel/UC... и /@handle - канал; список UL... (загруженные) - тоже канал
    match = re.search(r"/channel/(UC[A-Za-z0-9_-]{22})", text)
    if match:
        result["channel_id"] = match.group(1)
    match = re.search(r"/@([A-Za-z0-9._-]+)", text)
    if match:
        result["handle"] = match.group(1)
    if not result["handle"] and re.search(r"/(?:user|c)/([^/?#]+)", text):
        result["handle"] = re.search(r"/(?:user|c)/([^/?#]+)", text).group(1)

    if result["playlist_id"]:
        # Загрузки канала - это playlist UU...: подпись канала сохраняем.
        if result["channel_id"] or result["handle"]:
            result["kind"] = "uploads" if str(result["playlist_id"]).startswith("UU") else "playlist"
        else:
            result["kind"] = "playlist"
    elif result["channel_id"] or result["handle"]:
        result["kind"] = "channel"
    elif result["video_id"]:
        result["kind"] = "video"
    return result


def _classify_ph(parsed, query: dict, result: dict) -> dict:
    """PornHub-правила классификации (PH1).

    Форматы: /video/tag/<slug> - тег-страница; /playlist?id=... -
    плейлист; профили (/pornstar/, /model/, /channels/, /users/ и
    /video/uploaded?user=) - канал-загрузчик; viewkey=... - видео.
    Нет video_id - не поддерживаемое место (поиск площадки и пр.), что
    честно вернёт «unknown» в add-flow.
    """
    path = parsed.path or ""
    match = re.match(r"/video/tag/([^/?#]+)", path)
    if match:
        result["tag"] = match.group(1)
        result["kind"] = "tag"
        return result
    if path.startswith("/playlist"):
        pid = (query.get("id") or query.get("playlist") or [None])[0]
        # id у PH числовой и короче youtube-ового - свой шаблон.
        if pid and re.match(r"^[A-Za-z0-9_-]{4,64}$", str(pid)):
            result["playlist_id"] = str(pid)
            result["kind"] = "playlist"
        return result
    if path.startswith("/video/uploaded"):
        user = (query.get("user") or [None])[0]
        if user:
            result["handle"] = str(user)
            result["kind"] = "channel"
        return result
    match = re.match(r"/(?:pornstar|model|channels|users)/([^/?#]+)", path)
    if match:
        result["handle"] = match.group(1)
        result["kind"] = "channel"
        return result
    viewkey = (query.get("viewkey") or [None])[0]
    if not viewkey:
        # Формат «поделиться → embed»: id прямо в пути.
        match = re.match(r"/embed/([A-Za-z0-9_-]{6,64})", path)
        if match:
            viewkey = match.group(1)
    if viewkey and _PH_VIEWKEY_RE.match(str(viewkey)):
        result["video_id"] = str(viewkey)
        result["kind"] = "video"
    return result


def _classify_kemono(parsed, query: dict, result: dict) -> dict:
    """Kemono-правила классификации (kemono.cr / coomer.st / pawchive).

    Формы: `/<service>/user/<creator>/post/<post>` - пост (video,
    video_id = service:creator:post); `/<service>/user/<creator>` - канал
    (channel_id = service:creator); `/posts?tag=<tag>` и `/posts?q=<q>` -
    тег/поиск. Тег и поиск add-flow пока не принимает (sources.SUPPORTED -
    только playlist/channel/video), поэтому они честно unknown: сам
    адаптер список тега умеет, но очередь добавления - нет.
    """
    path = parsed.path or ""
    match = re.match(r"^/([^/]+)/user/([^/?#]+)/post/([^/?#]+)/?$", path)
    if match:
        service, creator, post = (unquote(part) for part in match.groups())
        result["video_id"] = kemono_video_id(service, creator, post)
        result["kind"] = "video"
        return result
    match = re.match(r"^/([^/]+)/user/([^/?#]+)/?$", path)
    if match and match.group(1).lower() not in _KEMONO_RESERVED:
        service, creator = (unquote(part) for part in match.groups())
        result["channel_id"] = kemono_channel_id(service, creator)
        result["handle"] = creator
        result["kind"] = "channel"
        return result
    if path.rstrip("/") == "/posts":
        tag = (query.get("tag") or [None])[0]
        if tag:
            result["tag"] = unquote(str(tag))
        # q (поиск) в result не кладётся: поля для него нет, а kind всё
        # равно unknown - очередь добавления тег/поиск не умеет.
    return result


def _classify_hitomi(parsed, query: dict, result: dict) -> dict:
    """Hitomi-правила классификации.

    Формы URL: `/<type>/<slug>-<язык>-<id>.html` и `/galleries/<id>.html` -
    галерея; `/reader/<id>.html#page` - читалка (обе - video, id строкой:
    в galleryinfo он бывает числом); `/artist/<name>-all.html` - канал
    артиста; `/tag|series|character|group|type/<name>-all.html` - каталог
    (tag). Поиск и прочие listings не поддерживаются - честный unknown.
    """
    path = parsed.path or ""
    match = (re.match(r"^/reader/(\d+)\.html", path)
             or re.match(r"^/galleries/(\d+)\.html", path))
    if match:
        result["video_id"] = match.group(1)
        result["kind"] = "video"
        return result
    match = re.match(r"^/([^/]+)/.+?-(\d+)\.html$", path)
    if match and match.group(1).lower() in HITOMI_TYPES:
        result["video_id"] = match.group(2)
        result["kind"] = "video"
        return result
    target = _hitomi_list_path(path)
    if target:
        area, name, _language = target
        if area == "artist":
            result["handle"] = name
            result["channel_id"] = hitomi_channel_id(name)
            result["kind"] = "channel"
        else:
            result["tag"] = name
            result["kind"] = "tag"
    return result


def _classify_hentaichan(parsed, query: dict, result: dict) -> dict:
    """HentaiChan-правила классификации (HTML/RSC, своего API нет).

    Формы URL:
      /videos/<uuid>  - видео-пост (video_id "video:<uuid>");
      /images/<uuid>  - картинка-пост (video_id "image:<uuid>": те же UUID,
                        что у видео, поэтому тип обязателен), /images/<tag> -
                        каталог тега;
      /manga/<slug>   - серия (playlist);
      /read/<slug>    - читалка: classify знает её как видео, но адаптер её
                        НЕ запрашивает (robots.txt запрещает /read/*);
      /catalog/tags/<slug> - тег, /catalog/authors|translators/<slug> -
                        каналы, /catalog/series|type/... и /catalog?q= -
                        честный unknown (не документированная цель добавления).
    """
    path = parsed.path or ""
    match = re.match(r"^/videos/([^/?#]+)", path)
    if match:
        value = hentaichan_uuid(match.group(1))
        if value:
            result["video_id"] = hentaichan_media_id("video", value)
            result["kind"] = "video"
        return result
    match = re.match(r"^/images/([^/?#]+)", path)
    if match:
        segment = unquote(match.group(1))
        value = hentaichan_uuid(segment)
        if value:
            result["video_id"] = hentaichan_media_id("image", value)
            result["kind"] = "video"
        else:
            result["tag"] = segment
            result["kind"] = "tag"
        return result
    match = re.match(r"^/manga/([^/?#]+)", path)
    if match:
        result["playlist_id"] = unquote(match.group(1))
        result["kind"] = "playlist"
        return result
    match = re.match(r"^/read/([^/?#]+)", path)
    if match:
        result["video_id"] = unquote(match.group(1))
        result["kind"] = "video"
        return result
    match = re.match(r"^/catalog/(tags|authors|translators)/([^/?#]+)", path)
    if match:
        section, slug = match.group(1), unquote(match.group(2))
        if section == "tags":
            result["tag"] = slug
            result["kind"] = "tag"
        else:
            role = "author" if section == "authors" else "translator"
            result["handle"] = slug
            result["channel_id"] = hentaichan_channel_id(role, slug)
            result["kind"] = "channel"
        return result
    return result


def _classify_pixiv(parsed, query: dict, result: dict) -> dict:
    """Pixiv: /artworks/<id> - работа, /users/<id> - автор.

    Языковой префикс (/en/artworks/...) допускается: это тот же путь.
    Тип работы ссылка не несёт (иллюстрация/манга/угоира) - локатор
    "artwork:<id>" честен, а составной id появляется в info после ответа
    API. Серия, романы, поиск и рейтинги - честный unknown: их формы
    без живого API не проверены.
    """
    path = parsed.path or ""
    match = re.match(r"^/(?:[a-z]{2}/)?artworks/(\d+)", path)
    if match:
        result["video_id"] = pixiv_artwork_id(match.group(1))
        result["kind"] = "video"
        return result
    match = re.match(r"^/(?:[a-z]{2}/)?users/(\d+)", path)
    if match:
        result["channel_id"] = pixiv_channel_id(match.group(1))
        result["handle"] = match.group(1)
        result["kind"] = "channel"
    return result
