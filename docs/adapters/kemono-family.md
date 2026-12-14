---
title: Kemono-семейство (Kemono / Coomer / Pawchive)
tags: [area/adapters, kind/adapter, platform/kemono]
updated: 2026-12-14
aliases: [kemono-family, Kemono, Coomer, Pawchive]
---

# Kemono-семейство (Kemono / Coomer / Pawchive)

Статус: реализовано своим HTTP JSON адаптером в `app/sources.py` (не yt-dlp).
Три площадки - одна схема URL и API, разные хосты и контент.

## Реестр и хосты

`app/platforms.py`:

| id | label | domains | adult | account | token |
| --- | --- | --- | --- | --- | --- |
| `kemono` | Kemono | `kemono.cr` | true | false | null |
| `coomer` | Coomer | `coomer.st` | true | false | null |
| `pawchive` | Pawchive | `pawchive.pw`, `pawchive.st` | true | false | null |

Основной хост API/медиа - `metadata._KEMONO_HOSTS` через
`metadata.kemono_host`: kemono.cr, coomer.st, pawchive.pw. У Pawchive `pawchive.st`
- зеркало страницы, а медиа отдаётся только с `.pw`; канонические URL
(`metadata.kemono_channel_url`, `metadata.video_url`) всегда строятся на
основном хосте.

Все три помечены взрослыми: площадки сами не гейтят контент (у Kemono он
смешанный, у Coomer - только взрослый), поэтому решение остаётся за
пользователем через гейт 18+.

## Классификация ссылок

`app/metadata.py::_classify_kemono` (вызывается из `classify_url`).

| Форма | kind | id |
| --- | --- | --- |
| `/<service>/user/<creator>/post/<post>` | `video` | `video_id = service:creator:post` |
| `/<service>/user/<creator>` | `channel` | `channel_id = service:creator`, `handle = creator` |
| `/posts?tag=<tag>` | `unknown` | `tag` |
| `/posts?q=<q>` | `unknown` | поле не кладётся |

Первый сегмент, который не может быть сервисом (`_KEMONO_RESERVED`:
`posts`, `api`, `data`, `thumbnail`, `account`, `artists`, …), не считается
каналом.

Составные id (`metadata.kemono_channel_id`/`kemono_video_id`): id поста
уникален только в пределах сервиса, поэтому `service` и `creator` обязательны.
Обратный разбор (`split_kemono_*`) терпит двоеточия в `creator`:
первая часть - service, последняя - post.

## API

База: `https://<host>/api/v1` (`KEMONO_API`).

| Эндпоинт | Что даёт | Код |
| --- | --- | --- |
| `/<service>/user/<creator>?o=<offset>` | посты канала | `_kemono_user_api` |
| `/<service>/user/<creator>/profile` | профиль автора (`name`, `public_id`, `post_count`) | `_kemono_user_api(profile=True)`, `kemono_profile` |
| `/<service>/user/<creator>/post/<post>` | один пост | `_kemono_post_api`, `kemono_post` |
| `/posts?tag=<tag>&o=<offset>` | лента тега | `_kemono_posts_api`, `kemono_tag_posts` |
| `/posts?q=<query>&o=<offset>` | поиск | `_kemono_posts_api`, `kemono_search_posts` |

### Конверты ответов

- kemono/coomer: `{count, true_count, posts}` для списков и
  `{post, attachments, previews, videos, props}` для поста.
  `count` урезан 50 000, `true_count` полный - `_kemono_page_posts`
  предпочитает `true_count`.
- pawchive: голый массив постов и голый объект поста; итог не заявлен
  (`total = 0`, «пока не назван»).

## Пагинация и лимиты

- `KEMONO_PAGE = 50` постов на страницу; смещение `?o=`.
- `KEMONO_MAX_PAGES = 1000` - защита от зацикливания (до 50 000 постов).
- Короткая страница (`len < 50`) - конец списка; `count` площадки для этого
  не нужен.
- `KEMONO_INTERVAL = 1.0` - не чаще 1 запроса в секунду (`_kemono_pause`,
  глобальная для процесса).
- Timeout - общая константа адаптеров `HTTP_TIMEOUT = 25` с (`_http_timeout`).

## Заголовки

`KEMONO_USER_AGENT` - честный UA `Omnistash/<версия> (+https://github.com/vilminessa/Omnistash)`
(медиахост требует идентифицируемый UA). `kemono_headers`: для kemono/coomer
обязателен `Accept: text/css` (без него 403; тело всё равно JSON), для
Pawchive - `application/json`. `kemono_media_headers` - только UA.

## Медиа и файлы

- `kemono_media_url(platform, path, server=..., thumb=...)`:
  `server + path` (Pawchive), иначе `https://<host>/data<path>` (редирект
  на `nN`-хосты) или `/thumbnail/data<path>` для миниатюры.
- `kemono_files`: файлы из `file`, `attachments` и `videos` (массив
  конверта поста); тип по расширению
  (`_KEMONO_VIDEO_EXT`, `_KEMONO_AUDIO_EXT`, `_KEMONO_IMAGE_EXT`, иначе
  `text`).
- `_kemono_primary`: первый `video`, иначе `audio`, `image`, иначе первый
  файл.
- `_kemono_thumb`: `previews[0]` (с его `server`), иначе миниатюра `file`.

## Скачивание медиа в Omnistash

Очередь качает пост Kemono-семейства **прямым HTTP-путём, без yt-dlp**
(`app/downloader.py::_download_kemono`): адаптер уже отдал метаданные поста и
готовые URL файлов, а медиахост отдаёт обычные файлы. Путь включается, когда
`classify_url` узнал площадку семейства и `kind = video`.

- **Главный файл** - по политике адаптера `kemono_primary`
  (`video -> audio -> image -> text`); он становится дорожкой записи (роль
  `video`), имя - «Название [токен поста].ext».
- **Вложения** (`attachments` и `videos` конверта) скачиваются все, без дублей
  по URL, и ложатся в скрытую папку `<хранилище>/.attachments/<id поста>/`
  с ролью `sidecar`: скан не обходит скрытые каталоги, поэтому вложение не
  заводит отдельную строку библиотеки.
- **Докачка**: `.part` + `Range: bytes=<размер>-`. Сервер либо продолжает
  (206 с верным `Content-Range`), либо отдаёт файл целиком (200 - `.part`
  начинается заново); 416 - `.part` не от этого файла, файл качается заново.
- **Повторы**: `KEMONO_ATTEMPTS = 3` попытки на файл, пауза 1 с с удвоением
  (`KEMONO_BACKOFF`); успех - атомарная замена `.part` на файл.
- **Вежливость**: `KEMONO_MEDIA_INTERVAL = 1.0` - не чаще 1 запроса в секунду к
  медиахосту; потолок 5 одновременных скачиваний задан `KEMONO_MAX_PARALLEL`,
  но очередь однопоточная - параллельных скачиваний нет.
- **UA** - `kemono_media_headers`: тот же честный UA адаптера
  `Omnistash/<версия> (+https://github.com/vilminessa/Omnistash)`.
- **Отказы честно**: 403 - `blocked` («медиахост отклонил запрос…»),
  404/410 - `unavailable` («недоступно на площадке…»); 429, 5xx и обрыв -
  повтор, после трёх попыток - `network`.
- Сайдкар и агрегат пишутся тем же конвейером, что у yt-dlp-пути (`post.json`
  в режиме «файлы рядом» или запись `.omnistash.json`).

## Поля info-dict

`_kemono_info(post, platform, profile)`:

`id` (составной), `extractor`, `title` (`title` или `Пост <id>`),
`description` (`content`), `upload_date` (`published`), `thumbnail`,
`webpage_url`, `channel_id`, `channel` (имя профиля или `user`), `uploader`,
`files`, `file_count`, `tags` (если есть). Если есть основной файл -
`url`, `ext`, `media_kind` ("audio"/"image") или `format_note` для текста.
В `raw_json` через `slim_info` остаются `content`, `file`, `attachments`,
`previews`, `tags` и пр.

`metadata.channel_ref` для Kemono принимает только составной
`channel_id`; иначе `None` (без title-фолбэка).

## Точки входа

- `fetch_snapshot` для канала: `_snapshot_kemono` - профиль + все посты,
  `playlist.kind = "uploads"`, `item_count = post_count` профиля (или
  число постов), дедуп по `remote_id`; пустой канал - `FetchError("empty")`.
- `fetch_snapshot` для поста: `_kemono_video_info` - один пост; профиль
  добирается ради имени, его отказ не валит карточку.
- `fetch_kemono_listing(platform, tag=..., query=...)` - снапшот ленты
  тега/поиска в общем формате (`playlist.kind = "tag"`/`"search"`,
  `remote_id = tag:<tag>`/`q:<query>`). Тег add-flow принимает как
  источник (`fetch_snapshot` -> `_snapshot_tag`); поиск остаётся точкой
  входа каталога.

## Отказы

`_kemono_get`:

| Ответ | kind |
| --- | --- |
| 404 | `unavailable` |
| 403, 429 | `blocked` |
| 5xx | `network` |
| прочие 4xx | `blocked` |
| обрыв/таймаут | `blocked` |
| не-JSON | `empty` |

Плюс `unsupported` для не-Kemono платформы или пустого тега/запроса в
`fetch_kemono_listing`.

## Куки и аккаунт

`account: false`, `_snapshot_kemono`/`_kemono_video_info` не принимают
`account_id`: куки аккаунта к API не подключаются. Площадка работает
анонимно, лимит - вежливый интервал 1 rps.

## Что не поддержано / открытые места

- Тег и поиск через add-flow (адаптер умеет, очередь добавления - нет).
- Отдельного UI для ленты тега/поиска нет.
- Потолок 5 одновременных скачиваний медиа площадки (`KEMONO_MAX_PARALLEL`)
  задан, но очередь однопоточная - параллельные скачивания не ведутся, потолок
  не проверяется нагрузкой.

## Тесты

`tests/test_sources.py` (`KemonoCase` и классы `TestHeaders`,
`TestChannelPagination`, `TestPostAndProfile`, `TestErrors`, `TestMedia`,
`TestSnapshots`), `tests/test_download_kemono.py` (прямой HTTP-путь: докачка,
повторы, вложения в `.attachments`), `tests/test_platforms.py::TestKemonoFamilyRegistry`,
`tests/test_metadata.py::TestClassifyKemono`.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/hitomi]]
- [[adapters/hentaichan]]
- [[adapters/pixiv]]
