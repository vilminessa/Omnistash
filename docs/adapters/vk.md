---
title: VK Видео
tags: [area/adapters, kind/adapter, platform/vk]
updated: 2026-12-13
aliases: [vk, VK Видео, VK Video]
---

# VK Видео

Статус: реализовано через yt-dlp (отдельного API-адаптера нет).

Реестр (`app/platforms.py`): `id: "vk"`, label «VK Видео», домены `vk.com`,
`vkvideo.ru`, `my.mail.ru`, `adult: false`, `account: true`,
`token_capability: null`.

Замечание по доменам: `my.mail.ru` - видео-портал VK; голого `mail.ru` в
реестре нет, поэтому `cloud.mail.ru` и прочие поддомены почты не считаются
VK (конечное сравнение домена матчит только `my.mail.ru` и его поддомены).

## Классификация ссылок

`app/metadata.py::_classify_vk` (вызывается из `classify_url`).

| Форма ссылки | kind | id |
| --- | --- | --- |
| `video?z=video-101_5` (и `z=-101_5`) | `video` | `-101_5` |
| `/video-101_5` | `video` | `-101_5` |
| `/video/-101_5` | `video` | `-101_5` |
| `/@handle/clip99_1` | `video` | `99_1` |
| `/python`, `/club12345` | `channel` | `handle` |
| `/video`, `/clip`, `/wall`, `/feed`, `/search`, `/groups`, `/apps`, `/settings` | `unknown` | - |

Id видео - `owner_id_video_id` (ровно то, что yt-dlp кладёт в `id`).
Сложные адреса подборок не гадаются: честный `unknown` (в docstring:
«живые ссылки уточним пробой»).

`metadata.video_url("vk", remote_id)` -> `https://vk.com/video<remote_id>`.

## Поддержанные цели

`video` и `channel`. Плейлистов в классификаторе VK нет: ссылка на подборку
останется `unknown` и add-flow её отклонит.

## Путь метаданных

Общий yt-dlp-путь (`sources._extract`/`fetch_video`), никакой
VK-специфичной канонизации или пагинации в коде нет: снапшот идёт через
`sources._snapshot` с общими `CHUNK`/`DEEP_CHUNK`/`MAX_CHUNKS` (см.
`README.md`).

## Поля

Общие поля `normalize_video`/`flat_entry` (см. `README.md`). Отдельного
разбора VK-ответа нет.

Особенность общего `channel_ref`: канонический id принимается только формы
`UC…`. VK-идентификаторы в эту форму не входят, поэтому канал VK обычно
создаётся по названию с `fallback: true` (автоматически перенести его на
«настоящий» канал позже нечем). Это поведение общего кода, а не
VK-адаптера.

## Отказы

Общие `FetchError.kind` из `classify_failure` и `failure_message`
(`bot`/`unavailable`/`blocked`/`network`). Специальных кодов VK нет.

## Куки и аккаунт

`account: true` - часть клипов требует входа. `account_id` -> cookie-файл,
иначе куки браузера/файл. `token_capability: null` - PO-токена и
возрастного подтверждения у VK нет; в `bypass.CONFIRM_COOKIES` для VK
пустой список. Дороги выкачки - общие (`app/bypass.py`).

## Что не поддержано

- Плейлисты/подборки VK.
- Стена, поиск, прочие служебные страницы - `unknown`.
- Отдельный VK API не используется.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/youtube]]
- [[adapters/adult-site]]
