---
title: HentaiChan (hentaichan.cc)
tags: [area/adapters, kind/adapter, platform/hentaichan]
updated: 2026-12-13
aliases: [hentaichan, HentaiChan, Хентай Чан]
---

# HentaiChan (hentaichan.cc)

Статус: реализовано своим HTTP-адаптером HTML/RSC в `app/sources.py`.
Официального API нет; площадка - SSR Next.js за Cloudflare.

Реестр (`app/platforms.py`): `id: "hentaichan"`, label «Хентай Чан»,
домен `hentaichan.cc`, `adult: true`, `account: true`,
`token_capability: null`. `from.hentaichan.cc` покрыт как поддомен;
`hentaichan.live` - ДРУГОЙ сайт, его в реестре нет.

## Классификация ссылок

`app/metadata.py::_classify_hentaichan` (вызывается из `classify_url`).

| Форма | kind | id |
| --- | --- | --- |
| `/videos/<uuid>` | `video` | `video_id = video:<uuid>` |
| `/images/<uuid>` | `video` | `video_id = image:<uuid>` |
| `/images/<tag>` | `tag` | `tag = <tag>` |
| `/manga/<slug>` | `playlist` | `playlist_id = <slug>` |
| `/read/<slug>` | `video` | `video_id = <slug>` (но адаптер её НЕ запрашивает) |
| `/catalog/tags/<slug>` | `tag` | `tag = <slug>` |
| `/catalog/authors/<slug>` | `channel` | `channel_id = author:<slug>` |
| `/catalog/translators/<slug>` | `channel` | `channel_id = translator:<slug>` |
| `/catalog?q=...`, `/catalog/series/...`, `/catalog/type/...`, `/profile/<uuid>` | `unknown` | - |

`hentaichan_uuid` проверяет форму UUID. UUID видео и картинок -
независимые пространства, поэтому тип в `remote_id` обязателен:
`hentaichan_media_id("video"|"image", uuid)` и обратный
`split_hentaichan_media_id`. Канал - `hentaichan_channel_id(role, slug)`,
роли `author`/`translator`; `hentaichan_channel_url` ->
`https://hentaichan.cc/catalog/<authors|translators>/<slug>`.
`metadata.video_url("hentaichan", id)` собирает `/videos/<uuid>` или
`/images/<uuid>` по типу и возвращает `None` без типа.

## Источник данных

Официального API нет: данные лежат в HTML и в RSC-payload Next.js
(`self.__next_f.push([1,...])`); при запросе с `RSC: 1` -
`text/x-component`. Разбор идёт по КЛЮЧАМ ДАННЫХ (`mangaId`,
`publicVideoId`, `jpegUrl`, `translationId` и т. п.), а не по хэшированным
CSS-классам.

`hentaichan_payload` склеивает push-чанки; `_hentaichan_rows` раскрывает
дважды закодированные JSON-строки; `_hentaichan_dicts` обходит все словари;
`_hentaichan_ld` читает JSON-LD; `_hentaichan_meta`/`_hentaichan_title_tag` -
запасные og/title.

## Парсеры

| Функция | Страница | Основные поля |
| --- | --- | --- |
| `parse_hentaichan_video` | `/videos/<uuid>` | `public_video_id` (recipient.publicVideoId), `title`, `description`, `upload_date`, `thumbnail_url`, `content_url`, `duration`, `width`/`height`, `quality`, `poster_url`, `preview_url`, `likes`/`dislikes`, `user_reaction`, `videos`, `recipient`, `neighbours_promise` |
| `parse_hentaichan_image` | `/images/<uuid>` | `public_image_id`, `file_id`, `slug`, `likes`/`dislikes`, `tags` ({name, slug}), `width`/`height`, `url`, `jpeg_url`, `srcset`, `renditions`, `backdrop_url`, `prompt`, `original_prompt`, `title`, `description`, `uploader` |
| `parse_hentaichan_manga` | `/manga/<slug>` | `manga_id`, `slug`, `pages`, `tags` ({name, slug, tip, is_sensitive}), `chapter` (`translationId`, `mangaTitle`, `chapterLabel`, `cover`), `read_href`, `translator` ({id, name}), `access`, `title`, `description`, `cover` |
| `parse_hentaichan_cards` | каталог/канал/тег | карточки `{slug, name, src, srcset, cover, cover_alt, likes, views, comments, early_access, exclusive}`; дубли схлопываются по `href` |

Неизвестное - `None`, а не догадка.

## Медиа

`HENTAICHAN_CDN = https://cdn.hentaichan.cc`.

- `hentaichan_media_url(value)`: абсолютный URL как есть, `//` -> `https:`,
  относительный - от CDN.
- `hentaichan_cover_url(file_id, size)`: обложка манги
  `renditions/<uuid>/v1/cover-<size>.avif`, размеры `xs..xl`
  (`HENTAICHAN_COVER_SIZES`).
- `hentaichan_gen_url(file_id, size, fmt)`: рендиция
  `gen-<size>.avif` (sm/md/lg) или `gen-jpg.jpg`.
- Видео - `<uuid>.mp4` (Range 206, accept-ranges), картинки -
  `.avif` + рендиции (по комментарию в `app/sources.py`).

## Info-dict и снапшоты

- `_hentaichan_video_info`: `id = video:<uuid>`, `title`, `description`,
  `upload_date`, `duration`, `thumbnail`, `webpage_url`, `like_count`,
  `dislike_count`, `user_reaction`, `uploader`/`channel`, `recipient`,
  `width`/`height`, `quality`, `preview_url`, `poster_url`, `files`,
  `file_count`, `url`/`ext` (mp4).
- `_hentaichan_image_entry`: `id = image:<uuid>`, `media_kind = "image"`,
  `files` - все рендиции с дедупом, `tags`, `thumbnail` (backdrop или
  primary), `url`/`ext` (jpg/avif).
- Серия `/manga/<slug>` (`_hentaichan_manga_snapshot`): плейлист
  `kind = "remote"`, `remote_id = <slug>`, `item_count = pages`, канал -
  переводчик; в `entries` ОДНА запись главы
  `chapter:<mangaId>:<translationId>` (без mangaId -
  `chapter:<translationId|slug>`) с `webpage_url` на `/read/...`,
  `media_kind = "image"`. Страницы главы - `/read/*`, а он запрещён
  robots.txt, поэтому медиа не перечисляется и не качается.
- Канал/тег (`_hentaichan_listing_snapshot`): все страницы карточек;
  `entries` - карточки (`media_kind = "image"`, `webpage_url` =
  `/manga/<slug>`), плейлист `kind = "uploads"` для канала и `"tag"` для
  тега. `fetch_snapshot` принимает канал и тег как обычные источники
  (`fetch_hentaichan_listing` - та же точка для тега из add-flow).
- `fetch_hentaichan_catalog(query, *, page, pages)` - отдельная точка
  входа для каталога `/catalog?q=&page=`, add-flow её не вызывает.

## Пагинация и лимиты

- `HENTAICHAN_INTERVAL = 1.0` - не чаще 1 запроса в секунду
  (`_hentaichan_pause`).
- `HENTAICHAN_PAGE = 25` карточек на страницу (наблюдено);
  `HENTAICHAN_MAX_PAGES = 200` - защита от зацикливания пагинации.
- Страница считается последней, если карточек меньше 25 ИЛИ новых нет вовсе
  (защита от одинаковой страницы на любом `page`).
- `hentaichan_page_url(url, page)` сохраняет `q`/`lang` и прочие параметры,
  выбрасывает `page`, `sort`, `order` (robots.txt запрещает sort/order).
- Timeout - общая константа адаптеров `HTTP_TIMEOUT = 25` с
  (`_http_timeout`).

## Отказы

`_hentaichan_get`:

| Ответ | kind |
| --- | --- |
| 404 | `unavailable` |
| 403, 429 | `blocked` (Cloudflare/лимит) |
| 5xx | `network` |
| прочие 4xx | `blocked` |
| обрыв/таймаут | `blocked` |
| страница без данных | `empty` |

`/read/<slug>` - `unsupported` без сети (robots.txt). Нет данных в
серии/картинке/видео - `empty` ("изменился фронт?").

## Куки и аккаунт

В реестре `account: true` (вход нужен для реакций и загрузки). Адаптер
подключает куки, когда они есть: `account_id` источника -> временный
cookie-файл (`_account_cookiefile`) либо настройка `cookies_file`.
`_cookie_header` выбирает из Netscape-файла только куки доменов
`hentaichan.cc` (и поддоменов) и кладёт их в заголовок `Cookie`. Без кук
анонимное чтение работает как раньше; куки браузера здесь не читаются
(нет разбора браузерных хранилищ).

## Что не поддержано / открытые места

- `/read/*` - запрещена robots.txt; страницы главы не запрашиваются.
- Загрузка/реакции/вход - адаптер только читает.
- `/catalog/series/...`, `/catalog/type/...`, `/catalog?q=`, `/profile/<uuid>` -
  `unknown` (не документированная цель добавления).
- Куки браузера в адаптере не читаются (только аккаунт/файл).

## Тесты

`tests/test_sources.py` (`TestHentaiChanFormats`, `TestHentaiChanFetch`,
`TestHentaiChanErrors`, `TestHentaiChanSnapshots`),
`tests/test_platforms.py::TestHentaiChanRegistry`,
`tests/test_metadata.py::TestClassifyHentaiChan`.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/hitomi]]
- [[adapters/pixiv]]
- [[adapters/kemono-family]]
