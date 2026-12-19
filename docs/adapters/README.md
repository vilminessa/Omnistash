---
title: Адаптеры площадок
tags: [area/adapters, kind/reference]
updated: 2026-12-13
aliases: [adapters/README, Адаптеры, Adapters]
---

# Адаптеры площадок

Внутренняя база знаний по API площадок и фактическому поведению адаптеров
Omnistash. Цель - чтобы знание о площадке не терялось между сессиями: что
поддержано, каким путём получены метаданные, какие лимиты и отказы, что не
сделано и почему.

## Принципы

- **Документ описывает код, а не задумку.** Каждое утверждение можно
  проверить по ссылке на модуль/функцию. Если поведение меняется, меняется
  и документ.
- **План помечается явно.** Слова «не реализовано», «план», «открытый
  вопрос» значат, что кода нет. Выдуманных эндпоинтов и полей в документах
  быть не должно.
- **Внешние сведения - с источником и датой.** Всё, чего нет в коде,
  помечается как публичное знание: «(источник, проверено ГГГГ-ММ-ДД)».
- **Взрослая площадка называется нейтрально** - «взрослая площадка». Её имя
  и домены в документы не пишутся; код и тесты остаются источником истины
  для точных URL.

## Индекс

| Документ | Площадка / семейство | Статус | Код |
| --- | --- | --- | --- |
| `youtube.md` | YouTube | реализовано (yt-dlp + Data API для карточки) | `app/sources.py`, `app/data_api.py` |
| `vk.md` | VK Видео | реализовано (yt-dlp) | `app/sources.py`, `app/metadata.py` |
| `adult-site.md` | взрослая площадка | реализовано (yt-dlp) | `app/sources.py`, `app/metadata.py` |
| `kemono-family.md` | Kemono / Coomer / Pawchive | реализовано (свой HTTP JSON) | `app/sources.py`, `app/metadata.py` |
| `hitomi.md` | Hitomi.la | реализовано (свой HTTP) | `app/sources.py`, `app/metadata.py` |
| `hentaichan.md` | HentaiChan | реализовано (свой HTTP HTML/RSC) | `app/sources.py`, `app/metadata.py` |
| `pixiv.md` | Pixiv | реализовано (свой HTTP JSON) | `app/sources.py`, `app/metadata.py` |
| `x.md` | X (бывший Twitter) | **не реализовано** | нет записи в реестре |
| `instagram.md` | Instagram | **не реализовано** | нет записи в реестре |

## Общие понятия

### Реестр площадок

`app/platforms.py::PLATFORMS` - одна запись на площадку: `id` (ключ в БД),
`label`, `domains`, `adult`, `account`, `token_capability`. Поиск по хосту -
`platforms.by_host` (конечное сравнение: `www.youtube.com` и `m.youtu.be`
находятся, `evilyoutube.com.example.org` - нет). Новые площадки добавляются
записью в реестр плюс правилами в `metadata.classify_url`.

`token_capability` говорит, что площадка принимает вместо «подтвердите,
что вы не бот»: `"po"` (visitor-info / PO-токен), `"age"` (подтверждение
возраста cookie-площадкой) или `None`. Механика дорог - `app/bypass.py`.

### Классификация ссылки

`app/metadata.py::classify_url(url)` возвращает dict:

```
kind        playlist | channel | video | tag | uploads | unknown
url         исходная ссылка
platform    id площадки; None у чужого хоста, youtube - только для
            текста без хоста (исторический дефолт)
video_id    id записи (у каждой площадки своя схема)
playlist_id id списка
channel_id  id канала (составной у Kemono/Hitomi/HentaiChan/Pixiv)
handle      @имя / slug автора
tag         имя тега
media_kind  "audio" у аудио-площадок, иначе None
```

`add-flow` (`app/api/add.py::add_start`) ДО сети сверяет хост с реестром через
`metadata.url_host` и отклоняет чужие адреса (`kind: "unsupported"`).
`classify_url` больше не подставляет youtube чужому хосту: без записи в
реестре платформа - `None`, и youtube-правила к ней не применяются.

### Снапшот и добавление

`app/sources.py::fetch_snapshot(url, ...)` снимает снапшот и ничего не пишет
в БД. Формат один для всех площадок:

```
{"playlist": {...}, "entries": [...], "total": N, "url": "..."}
```

`playlist` - строка таблицы `playlists` (`metadata.normalize_playlist`),
`entries` - записи снапшота (`metadata.flat_entry`), `total` - заявленный
размер или число собранных записей. Дальше `repo.plan_diff` считает план,
диалог показывает счётчики, и только после подтверждения план пишется в БД.

Поддерживаемые цели добавления: `sources.SUPPORTED = ("playlist", "channel", "video", "tag")`.
Ссылка вида `tag` - обычный источник: `fetch_snapshot` маршрутизирует её на
листинг площадки (`fetch_kemono_listing`, `fetch_hitomi_listing`,
`fetch_hentaichan_listing`), поэтому тег синкается как плейлист. Площадка без
листинга (тег-страница взрослой площадки) отклоняется честным `unsupported`, в yt-dlp
такая ссылка не уходит. Поиск площадки остаётся точкой входа каталога.

### Чанки, глубина, лимиты

Для yt-dlp-пути (`app/sources.py::_snapshot`):

- `CHUNK = 100` записей на запрос в быстром режиме (`sync_depth = "fast"`,
  `extract_flat = "in_playlist"`);
- `DEEP_CHUNK = 25` в полном режиме (каждый чанк - полный info на видео);
- `MAX_CHUNKS = 500` - защита от зацикливания (до 50 000 записей);
- `delay_ms` - пауза между чанками; `stop` проверяется между чанками;
- первый чанк даёт метаданные плейлиста и первые записи, дальше идут
  диапазоны `playlist_items`.

У каждого HTTP-адаптера свои константы - они перечислены в его документе.

### Метаданные

Общие поля записи (`metadata.flat_entry` / `metadata.normalize_video`):
`remote_id`, `title`, `duration_s`, `uploaded_at`, `view_count`, `like_count`,
`comment_count`, `description`, `category`, `thumb`, `raw`, `unavailable`,
`webpage_url`, `channel`, `platform_tags`, `media_kind`.

`metadata.slim_info` кладёт в `raw_json` сырой ответ без тяжёлых ключей
(`formats`, `subtitles`, `thumbnails` и т. п.). `metadata.channel_ref`
собирает канал: у Kemono/Hitomi/HentaiChan - только по составному id (иначе
`None`, чтобы не плодить «канал-призрак» из заголовка); у остальных -
канонический id формы `UC…`, иначе `title:<sha1>` с `fallback: true`.

### Отказы

`app/sources.py::FetchError` несёт `kind`, по которому UI ветвит подсказки:

| kind | Значение |
| --- | --- |
| `unavailable` | запись недоступна на площадке (удалена, приватная, возрастная, geo) - повтор не поможет |
| `blocked` | площадка недоступна из сети/по IP (403, 410, 429, обрыв) - обход/VPN или mesh |
| `bot` | площадка требует подтверждение человека - аккаунт, куки, токен |
| `network` | прочий сетевой отказ |
| `empty` | площадка ответила, но описания/данных нет |
| `quota` | исчерпана квота официального API (YouTube Data API) |
| `unsupported` | ссылка/страница не поддержана адаптером (не сетевой отказ, повтор не поможет) |

`Aborted` - отмена человеком между чанками; БД не тронута.

### Куки, аккаунт, «не бот»

- `account_id` источника -> временный cookie-файл
  (`google_auth.temporary_cookiefile`, `sources._account_cookiefile`);
  файл живёт только на время запроса.
- Без аккаунта можно взять куки браузера (`google_auth.browser_cookie_option`,
  настройка `browser_cookies`) или файл кук (`cookies_file`).
- При отказе площадки `app/bypass.py` прогоняет конечную цепочку дорог:
  обычный запрос, куки браузера, куки файла, имитация TLS, зеркало домена,
  visitor-info, PO-токен, куки подтверждения, ascii-имена, HLS, качество
  ниже. Дороги подтверждения (visitor-info, PO-токен, куки подтверждения)
  включаются только если `token_capability` площадки - `"po"` или `"age"`.
  Обхода DPI здесь нет.
- Куки аккаунта подключаются на yt-dlp-пути и в HTTP-адаптерах HentaiChan и
  Pixiv: `account_id` источника передаётся в `_hentaichan_get` и
  `_pixiv_work`/`_pixiv_get_json` через `_account_cookiefile`. У Kemono/Hitomi
  `account_id` не передаётся (у HentaiChan запись реестра при этом
  `account: true` - см. `hentaichan.md`).

### Чего нет

X и Instagram в реестре отсутствуют; их документы - план и вопросы
для исследования, а не описание кода.

## Связано

- [[MOC-Adapters]]
- [[adapters/youtube]]
- [[adapters/vk]]
- [[adapters/adult-site]]
- [[adapters/kemono-family]]
- [[adapters/hitomi]]
