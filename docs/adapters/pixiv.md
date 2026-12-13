---
title: Pixiv
tags: [area/adapters, kind/adapter, platform/pixiv]
updated: 2026-12-13
aliases: [pixiv, Pixiv]
---

# Pixiv

Статус: **реализовано** своим HTTP JSON адаптером в `app/sources.py`
(работа и страница автора). Официального открытого API у площадки нет -
читается AJAX API веб-клиента; живого прогона у адаптера нет, формы
разобраны по публичной документации (см. ниже).

Реестр (`app/platforms.py`): `id: "pixiv"`, label `Pixiv`, домен
`pixiv.net`, `adult: false`, `account: true`, `token_capability: null`.
`i.pximg.net` (CDN картинок) в реестре нет: это не страница площадки (как
CDN Hitomi). `adult` не включён: R-18 живёт за возрастной настройкой
аккаунта самой площадки, а не гейтится нами; это открытый продуктовый вопрос.

## Классификация ссылок

`app/metadata.py::_classify_pixiv` (вызывается из `classify_url`).

| Форма | kind | id |
| --- | --- | --- |
| `/artworks/<id>`, `/en/artworks/<id>` | `video` | `video_id = artwork:<id>` (локатор) |
| `/users/<id>`, `/en/users/<id>/...` | `channel` | `channel_id = user:<id>`, `handle = <id>` |
| прочие (`/novel/...`, `/tags/...`, поиск, рейтинги) | `unknown` | - |

Тип работы ссылка не несёт (иллюстрация/манга/угоира), а id-пространства
могут пересекаться. Поэтому в ссылке честный локатор `artwork:<id>`, а
составной `remote_id` появляется только после ответа API:
`metadata.pixiv_work_id(kind, id)` -> `<illust|manga|ugoira>:<id>`,
обратный разбор - `split_pixiv_work_id`. Канал автора -
`pixiv_channel_id`/`split_pixiv_channel_id` (`user:<id>`),
`pixiv_channel_url` -> `https://www.pixiv.net/users/<id>`.
`metadata.video_url("pixiv", id)` собирает `/artworks/<id>` для любого типа
работы и `None` для локатора/битого id.

## AJAX API

База: `https://www.pixiv.net/ajax` (`PIXIV_API`).

| Эндпоинт | Что даёт | Код |
| --- | --- | --- |
| `/illust/<id>` | работа: title, description, userId/userName, illustType, pageCount, urls, tags | `_pixiv_work` |
| `/illust/<id>/pages` | страницы работы (urls.original/regular, width/height) | `_pixiv_work` |
| `/user/<id>` | профиль автора (name) | `_snapshot_pixiv` |
| `/user/<id>/profile/all` | id всех иллюстраций и манги автора | `parse_pixiv_user_all` |

Конверт ответа - `{error, message, body}`; `_pixiv_body` принимает и его,
и голое тело. Романы (`novels`) в список работ не входят: это текст, а не
медиа-запись.

## Парсеры

| Функция | Вход | Выход |
| --- | --- | --- |
| `parse_pixiv_illust` | `/illust/<id>` | `{id, kind, title, description, user_id, user_name, upload_date, page_count, thumbnail, original, tags}` |
| `parse_pixiv_pages` | `/illust/<id>/pages` | `[{url, width, height}]` |
| `parse_pixiv_profile` | `/user/<id>` | `{user_id, name, comment}` |
| `parse_pixiv_user_all` | `/user/<id>/profile/all` | `[(kind, id)]` - illust/manga |

`illustType`: `0` - illust, `1` - manga, `2` - ugoira (`_PIXIV_TYPES`).
Неизвестное - `None`, и запись не собирается: тип не выдумывается.
Угоира разбирается как набор кадров-картинок; анимация не пересобирается.

## Info-dict и снапшоты

`_pixiv_info`: `id` (составной), `extractor: "pixiv"`, `title`,
`description`, `upload_date`, `thumbnail`, `webpage_url`,
`channel_id` (`user:<id>`), `channel`/`uploader`, `tags`, `files`
(страницы: `kind: image`, `ext`, `width`, `height`, `url`), `file_count`,
`playlist_count` (pageCount), `media_kind: "image"`, `url`/`ext` первого
файла. Без списка страниц берётся основная картинка `urls.original`.

- Работа: `fetch_snapshot` -> `_snapshot_video` -> `fetch_video` ->
  `_pixiv_video_info`; плейлист `kind = "video"`.
- Автор: `_snapshot_pixiv` - профиль, список работ, затем каждая работа
  (детали + страницы). 404 работы пропускается (каталог мог помнить
  удалённую), прочие отказы валят снапшот; пустой автор - `empty`.
  Плейлист `kind = "uploads"`, `remote_id = user:<id>`.

## Лимиты

- `PIXIV_INTERVAL = 1.0` - не чаще 1 запроса в секунду (`_pixiv_pause`).
- Timeout - общая константа `HTTP_TIMEOUT = 25` с.
- UA - браузерный по форме (`Mozilla/5.0`), но честный:
  `Mozilla/5.0 (compatible; Omnistash/<версия>; +ссылка)`; Referer -
  `https://www.pixiv.net/`.

## Отказы

`_pixiv_get_json`:

| Ответ | kind |
| --- | --- |
| 404 | `unavailable` |
| 401, 403 | `bot` (нужен вход/PHPSESSID) |
| 429 | `blocked` |
| 5xx | `network` |
| прочие 4xx | `blocked` |
| обрыв/таймаут | `blocked` |
| не-JSON | `empty` |
| конверт `error: true` | `unavailable` |

Ссылка не работа/не автор - `unsupported`; нет полей работы - `empty`.

## Куки и аккаунт

AJAX API требует cookie `PHPSESSID` (значение может быть фиктивным) и
браузерный User-Agent. `account: true`: куки аккаунта источника
(`google_auth.temporary_cookiefile` -> `_account_cookiefile`) или файл из
настройки `cookies_file` передаются в заголовок `Cookie` только для хостов
`pixiv.net` (`_cookie_header`). Без кук 403 честно становится `bot` с
подсказкой про PHPSESSID, а не «сеть». Куки браузера для этого адаптера не
читаются (нет разбора браузерных хранилищ).

## Что не поддержано / открытые места

- Романы, серии, поиск/рейтинги - `unknown`; романы как медиа не решены.
- Ugoira: кадры как картинки, сборка анимации не делается.
- R-18: возрастной флаг реестра не включён (открытый продуктовый вопрос);
  доступ решает аккаунт площадки.
- Формы живых ответов не сверены с реальным API (только фикстуры по
  публичной документации) - отсутствующие поля дают `None`/`empty`.
- Куки из браузера не читаются.

## Тесты

`tests/test_sources.py` (`TestPixivFormats`, `TestPixivFetch`),
`tests/test_platforms.py::TestPixivRegistry`,
`tests/test_metadata.py::TestClassifyPixiv`. Фикстуры - ответы AJAX API
без сети.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/hentaichan]]
- [[adapters/hitomi]]
- [[adapters/kemono-family]]