---
title: Взрослая площадка (id в реестре)
tags: [area/adapters, kind/adapter, platform/adult-site]
updated: 2026-12-13
aliases: [adult-site, Взрослая площадка]
---

# Взрослая площадка (id в реестре)

Статус: реализовано через yt-dlp (отдельного API-адаптера нет).

Этот документ намеренно не называет площадку и её домены: в публичных
текстах она называется «взрослая площадка». Точные URL, регулярки и имя
ветки классификации живут в коде (`app/metadata.py`) и тестах.

Реестр (`app/platforms.py`): запись с `adult: true`, `account: false`,
`token_capability: "age"`. `adult: true` включает гейт 18+ и скрытие из
общих вкладок (`platforms.is_adult`, `platforms.adult_ids`).

## Классификация ссылок

Своя ветка в `app/metadata.py::classify_url` (не общие YouTube-правила).

| Что за страница | kind | Что заполняется |
| --- | --- | --- |
| страница видео (id из query или embed-пути) | `video` | `video_id` |
| тег-страница | `tag` | `tag` |
| плейлист по id | `playlist` | `playlist_id` |
| профиль загрузчика / модели / канала | `channel` | `handle` |
| всё прочее (поиск и др.) | `unknown` | - |

Длина id видео ограничена своей регуляркой (6-64 символа).
`metadata.video_url` для этой площадки собирает канонический адрес
страницы видео из `remote_id` (ветка в функции).

## Поддержанные цели

`video`, `playlist`, `channel`, `tag` классифицируются; add-flow принимает
`playlist`/`channel`/`video`, а также `tag` у площадок с листингом
(`sources.SUPPORTED`). У PornHub листинга в add-flow нет: тег-страница
отклоняется честным `unsupported` («добавляется через каталог»), а не
уходит в общий yt-dlp путь.

## Путь метаданных

Общий yt-dlp-путь (`sources._extract`/`fetch_video`), снапшот -
`sources._snapshot` с общими чанками и лимитами (см. `README.md`).
Специального API или парсера в репозитории нет.

## Поля

Общие поля `normalize_video`/`flat_entry` (см. `README.md`). Отдельного
разбора ответа площадки нет.

## Отказы

Общие `FetchError.kind` из `classify_failure`: возрастное/недоступное -
`unavailable`, анти-бот/вход - `bot`, блокировка сети - `blocked`,
прочее - `network`.

## Куки и возраст

- `account: false` - в реестре нет подсказки «нужен аккаунт», но куки
  браузера/файла и дороги `app/bypass.py` работают как у всех yt-dlp-путей.
- `token_capability: "age"` - площадка принимает подтверждение возраста
  cookie-подтверждением; дорога `confirm_cookie` берёт сохранённые куки
  подтверждения из профиля. Реестр объявляет только `age`, не PO-токен.
- Первый URL взрослой площадки требует явного «мне 18+»: `add_start`
  возвращает `adult_confirm`, пока в `legal.state()` нет `adult_ok`.

## Что не поддержано

- Поиск и прочие страницы, не сводящиеся к видео/тегу/плейлисту/каналу -
  `unknown`.
- Отдельный API площадки не используется.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[ACCEPTABLE_USE]]
- [[adapters/youtube]]
