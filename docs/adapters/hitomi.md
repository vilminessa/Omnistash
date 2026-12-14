---
title: Hitomi.la
tags: [area/adapters, kind/adapter, platform/hitomi]
updated: 2026-12-13
aliases: [hitomi, Hitomi.la, Hitomi]
---

# Hitomi.la

Статус: реализовано своим HTTP-адаптером в `app/sources.py` (галереи,
nozomi-каталоги, CDN). Своего публичного API у площадки нет - адаптер читает
те же JS/JSON и бинарные списки, что и веб-клиент.

Реестр (`app/platforms.py`): `id: "hitomi"`, label `Hitomi.la`, домен
`hitomi.la`, `adult: true`, `account: false`, `token_capability: null`.
CDN `*.gold-usergeneratedcontent.net` в реестре нет: это не страница
площадки (см. `tests/test_platforms.py::TestHitomiRegistry`).

## Хосты и константы

| Константа | Значение |
| --- | --- |
| `HITOMI_FRONT` | `https://hitomi.la` |
| `HITOMI_DATA_HOST` | `ltn.gold-usergeneratedcontent.net` |
| `HITOMI_CDN_DOMAIN` | `gold-usergeneratedcontent.net` |
| `HITOMI_REFERER` | `https://hitomi.la/` (CDN отдаёт 404 без Referer) |
| `HITOMI_USER_AGENT` | тот же честный UA, что у Kemono |
| `HITOMI_INTERVAL` | `1.0` с - не чаще 1 rps (`_hitomi_pause`) |
| `HITOMI_NOZOMI_CHUNK` | `1000` id на один Range-запрос nozomi |

## Классификация ссылок

`app/metadata.py::_classify_hitomi` (вызывается из `classify_url`).

| Форма | kind | id |
| --- | --- | --- |
| `/galleries/<id>.html`, `/reader/<id>.html#page-N` | `video` | `video_id = <id>` |
| `/<type>/<slug>-<язык>-<id>.html` | `video` | `video_id = <id>` |
| `/artist/<name>-all.html` | `channel` | `channel_id = artist:<name>` |
| `/tag/<name>-all.html` и то же для `series`, `character`, `group`, `type` | `tag` | `tag = <name>` |
| `/search.html?...` и прочее | `unknown` | - |

`metadata.HITOMI_TYPES`: `doujinshi`, `manga`, `artistcg`, `gamecg`,
`imageset`, `anime`. `metadata._HITOMI_LIST_AREAS`: `artist`, `tag`,
`series`, `character`, `group`, `type`.

`metadata.hitomi_gallery_id` нормализует id к строке из хвостовых цифр:
galleryinfo отдаёт id то числом, то строкой. `metadata.hitomi_channel_id`,
`metadata.split_hitomi_channel_id`, `metadata.hitomi_channel_url` -
составной id артиста и канонический
`https://hitomi.la/artist/<name>-all.html`.
`metadata.video_url("hitomi", id)` -> `https://hitomi.la/galleries/<id>.html`.

## Путь метаданных

### Галерея

`fetch_hitomi_galleryinfo(id)` -> GET `https://<HITOMI_DATA_HOST>/galleries/<id>.js`,
тело - `var galleryinfo = {...};`. `parse_galleryinfo` принимает и префикс, и
голый JSON; битый ответ - `ValueError` -> `FetchError(kind="empty")`.

`fetch_hitomi_gg` -> GET `https://<HITOMI_DATA_HOST>/gg.js`, разбор
`parse_gg` в `Gg`: `b` - каталог CDN, `s(hash)` - hex-перестановка хвоста,
`m(segment)` - switch, дающий 0/1. Поддомен - `("a" if avif else "w") + (1 + m)`.
`gg.js` кэшируется на процесс (`_hitomi_gg`), `refresh=True` -
перечитать. Неизвестная форма - `ValueError` -> `FetchError(kind="empty")`.

### Каталог/канал

`fetch_hitomi_nozomi(area, name, language="all", start=0, count=None)` ->
GET `https://<HITOMI_DATA_HOST>/<area>/<name>-<language>.nozomi`.
`parse_nozomi`: big-endian uint32, хвост неполного 4-байтового слова
отбрасывается. При `count` шлётся `Range: bytes=<start*4>-<(start+count)*4-1>`;
при `start` без `count` - `bytes=<start*4>-`. `hitomi_nozomi_path`
кодирует имя с сохранением `:`.

`fetch_hitomi_nozomi_all` читает весь список кусками по
`HITOMI_NOZOMI_CHUNK` через Range; если сервер игнорирует Range и отдаёт
всё сразу, кусок длиннее лимита завершает цикл.

## Медиа

`Gg.media_url(hash, hasavif)`: поддомен `w<N>` для webp или `a<N>` для
avif, где `N = 1 + m(s(hash))`; путь
`https://<поддомен>.<CDN>/<b><s(hash)>/<hash>.<webp|avif>`.
`Gg.thumbnail_url(hash)`:
`https://tn.<CDN>/webpbigtn/<последняя цифра>/<две предпоследние>/<hash>.webp`.

`_hitomi_info(gallery, gg)` собирает файлы страниц (`name`, `hash`, `width`,
`height`, `ext` webp/avif, `kind: image`, `url`) и info-dict:

- `id`, `extractor: "hitomi"`, `title` (`japanese_title` или `title`),
  `upload_date` (`date`), `thumbnail`, `webpage_url`, `channel_id`,
  `channel`/`uploader` (первый артист), `category` (`type`), `language`,
  `files`, `file_count`, `playlist_count` (число страниц), `tags`.
- `url` - видео аниме: поле `video` или `videofilename` ->
  `https://streaming.<CDN>/videos/<имя>`; иначе первая страница и
  `media_kind = "image"`. Для аниме/видео `media_kind` убирается -
  это видеодорожка.

## Снапшоты

- Галерея: `fetch_snapshot` -> `_snapshot_video` -> `fetch_video` ->
  `_hitomi_video_info`; плейлист `kind = "video"`.
- Канал артиста: `_snapshot_hitomi` - nozomi-список id (Range-кусками,
  `fetch_hitomi_nozomi_all`) -> по очереди galleryinfo; 404 на галерею
  пропускается (каталог мог помнить удалённую), прочие отказы валят
  снапшот; `playlist.id = <area>:<name>:<language>`, `kind = "uploads"`,
  `playlist_count = len(ids)`; прогресс идёт по индексу списка (дубли id
  в nozomi считаются, но запись добавляется один раз).
- Тег/каталог: `fetch_hitomi_listing(url)` - тот же `_snapshot_hitomi` с
  `kind = "tag"`; add-flow принимает каталог как источник тега
  (`fetch_snapshot` -> `_snapshot_tag`).

## Отказы

`_hitomi_get`:

| Ответ | kind |
| --- | --- |
| 404 | `unavailable` |
| 403, 429 | `blocked` |
| 5xx | `network` |
| прочие 4xx | `blocked` |
| обрыв/таймаут | `blocked` |
| битый galleryinfo/gg.js | `empty` |

`fetch_hitomi_galleryinfo` без id - `unsupported`; пустой каталог -
`empty`; пустой/невалидный nozomi - `empty` в `_snapshot_hitomi`.

## Лимиты и куки

- `HITOMI_INTERVAL = 1.0` - не чаще 1 запроса в секунду (`_hitomi_pause`
  вызывается в `_hitomi_get`).
- Timeout - общая константа адаптеров `HTTP_TIMEOUT = 25` с (`_http_timeout`).
- `account: false`: куки аккаунта не используются; `account_id` в
  `_snapshot_hitomi` не передаётся.

## Что не поддержано / открытые места

- Поиск и прочие listings, не сводящиеся к nozomi-пути - `unknown`.
- Выбор языка: берётся язык из URL (`-all` или `-english` и т. п.).

## Тесты

`tests/test_sources.py` (`TestHitomiFormats`, `TestHitomiSnapshots`,
`TestHitomiErrors`), `tests/test_platforms.py::TestHitomiRegistry`,
`tests/test_metadata.py::TestClassifyHitomi`.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/hentaichan]]
- [[adapters/kemono-family]]
- [[adapters/pixiv]]
