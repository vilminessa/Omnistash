---
title: YouTube
tags: [area/adapters, kind/adapter, platform/youtube]
updated: 2026-12-13
aliases: [youtube, YouTube]
---

# YouTube

Статус: реализовано. Основной путь - yt-dlp (`app/sources.py`), карточка
одиночного видео может идти через Data API (`app/data_api.py`).

Реестр (`app/platforms.py`): `id: "youtube"`, домены `youtube.com`,
`youtu.be`, `youtube-nocookie.com`, `adult: false`, `account: true`,
`token_capability: "po"`.

## Классификация ссылок

`app/metadata.py::classify_url` (ветка YouTube - общая, исторический дефолт
`metadata.PLATFORM = "youtube"`).

| Форма ссылки | kind | Что заполняется |
| --- | --- | --- |
| `watch?v=<id>` | `video` | `video_id` |
| `watch?v=<id>&list=<id>` | `playlist` | `playlist_id` и `video_id` (список важнее: так вставляют ссылки) |
| `playlist?list=<id>` | `playlist` | `playlist_id` |
| `youtu.be/<id>` | `video` | `video_id` из пути |
| `/shorts/<id>`, `/embed/<id>`, `/live/<id>` | `video` | `video_id` регуляркой |
| `/channel/UC…` | `channel` | `channel_id` |
| `/@handle`, `/@handle/videos` | `channel` | `handle` |
| `/user/<name>`, `/c/<name>` | `channel` | `handle` |
| `playlist?list=UU…` + канал | `uploads` | `playlist_id` + `channel_id`/`handle` |

Правила id: видео - ровно 11 символов `[A-Za-z0-9_-]` (`_VIDEO_ID_RE`),
плейлист - 10-64 (`_PLAYLIST_ID_RE`), канал - `UC` + 22 символа
(`_CHANNEL_ID_RE`).

`metadata.playlist_kind`: id `RD…` - это микс (`kind = "mix"`), который
YouTube пересобирает каждый день; остальные - `remote`.

`metadata.video_url("youtube", id)` -> `https://www.youtube.com/watch?v=<id>`
(это же исторический дефолт для неизвестной площадки).

`metadata.channel_ref`: сначала канонический `channel_id` формы `UC…`, потом
`uploader_id` формы `UC…`; если их нет - канал по названию с
`remote_id = "title:<sha1 16>"` и `fallback: true`. Такой канал можно
перенести на настоящий, когда id найдётся позже; `fallback` это и помечает.

## Поддержанные цели

`playlist`, `channel`, `video`: всё, что классификатор отдаёт для YouTube
(`sources.SUPPORTED` шире - тег есть у каталогов других площадок). Канал
разворачивается в тот же плейлист загрузок - yt-dlp сам понимает `@handle`.

## Путь метаданных

- Список/канал: `sources._extract` -> yt-dlp (`_youtube`, `QuietLogger`),
  опции `_opts`: `skip_download`, `ignoreerrors`, `socket_timeout: 25`,
  `retries` из настройки (минимум 1), в быстром режиме `extract_flat`.
- Одиночное видео: `sources.fetch_video` с `noplaylist: true` - `&list=` в
  ссылке не развернёт весь плейлист.
- Карточка одиночного видео (кнопка «Обновить метаданные»):
  `app/data_api.py::meta` -> `video_meta` (официальный `videos.list`), при
  отказе/ненастроенности - `sources.fetch_video`. Ключ API или OAuth
  (настройки `data_api_enabled`, `data_api_key`); квота - 1 unit по ключу,
  2 по OAuth. `kind = "quota"` - только отсюда.
- «Новое от каналов»: RSS-ленты в `app/catalog.py` - только YouTube, адрес ленты строится по `UC…` id или по ссылке канала с таким id
  (`_rss_feed_url`, `_parse_rss`). Data API списки каналов не
  подменяет.

## Пагинация и лимиты

См. `README.md` («Чанки, глубина, лимиты»): `CHUNK = 100` (быстро),
`DEEP_CHUNK = 25` (полно), `MAX_CHUNKS = 500`, пауза `delay_ms`, отмена
между чанками. После первого чанка последующие запросы идут по
канонической ссылке `https://www.youtube.com/playlist?list=<id>` - мусор
из адреса пользователя (`si` и пр.) не мешает пагинации.

## Поля

Общие поля `normalize_video`/`flat_entry`: `title`, `description`,
`uploaded_at` (приоритет `release_date` над `upload_date`), `duration_s`,
`view_count`, `like_count`, `comment_count`, `category`, `webpage_url`,
`thumb_url`, `raw_json` (`slim_info`), `channel`, `platform_tags` (теги
площадки из `tags`), `media_kind` (аудио-hint yt-dlp).

## Отказы

`classify_failure` по тексту ответа: «не бот»/sign-in - `bot`;
Offline/unavailable/private/removed/404 - `unavailable`;
timeout/connection/403/410/429 - `blocked`; прочее - `network`.
`failure_message` превращает kind в подсказку (аккаунт/куки/профиль, VPN
или mesh). Цепочка дорог - `app/bypass.py`.

## Куки и аккаунт

`account: true`: `account_id` -> cookie-файл (`_account_cookiefile`),
иначе куки браузера (`browser_cookies`) или файл (`cookies_file`).
`token_capability: "po"` включает дороги visitor-info/PO-токена; имена
подтверждающих cookie и формат PO-токена - `app/bypass.py`.

## Что не поддержано

- Списки через Data API (`channels.list`) - только карточка одиночного
  видео; причина в docstring `app/data_api.py`: списки каналов дешевле и
  стабильнее через RSS/yt-dlp.
- Официальный API не подменяет yt-dlp-путь для списков и каналов.

## Открытые места

- `socket_timeout` у yt-dlp-пути захардкожен 25 с; у HTTP-адаптеров -
  общая константа `HTTP_TIMEOUT = 25` (`app/sources.py`).

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/vk]]
- [[adapters/adult-site]]
- [[adapters/x]]
