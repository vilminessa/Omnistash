---
title: Instagram
tags: [area/adapters, kind/adapter, platform/instagram]
updated: 2026-12-14
aliases: [instagram, Instagram]
---

# Instagram

Статус: **не реализовано**.

> **14.12.2026.** Решение человека 13.12: адаптеры X и Instagram НЕ реализуются; документ остаётся справочным.

- В реестре площадок записи нет: `platforms.by_id("instagram")` -> `None`,
  `platforms.by_host("instagram.com")` -> `None`.
- `add_start` отклоняет ссылку по хосту (`kind: "unsupported"`).
- `classify_url` без записи в реестре подставил бы `platform = "youtube"`
  (`metadata.PLATFORM`) - поэтому проверка хоста в add-flow обязательна.
- В установленной версии yt-dlp (2026.08.19) extractor `Instagram` и его
  подэкстракторы (`instagram:story`, `instagram:tag`, `instagram:user`)
  есть (проверено 2026-12-11), но Omnistash их не подключает.

## Что это за площадка

Соцсеть с фото/видео: посты, карусели, Reels, сторис, профили. У поста
короткий base64-подобный shortcode в URL, у медиа - числовой pk; медиа
отдаётся с CDN временными ссылками.

## Каким был бы адаптер (план)

- Запись `instagram` с доменом `instagram.com`; `account: true`,
  `token_capability: null` (анти-бот - отдельное решение).
- `classify_url`:
  - `/p/<shortcode>`, `/reel/<shortcode>`, `/tv/<shortcode>` - пост ->
    `video`;
  - `/<user>` - профиль -> `channel`;
  - `/stories/<user>/<id>` - сторис -> `video` (если вообще поддерживать).
- `remote_id` - shortcode (стабилен в URL) или числовой pk после проверки;
  карусель - несколько файлов у одной записи.
- `metadata.py`: свой info-dict и `video_url` без youtube-шаблона.
- `sources.py`: yt-dlp-путь (extractor `Instagram`) или свой HTTP;
  отказы - в `FetchError.kind`.
- Тесты - на фикстурах, без сети.

## Что известно из публичных источников

(проверено 2026-12-11)

- yt-dlp работает через веб-клиент Instagram:
  `https://www.instagram.com/api/v1` (или `i.instagram.com/api/v1` для
  app-id), cookie входа `sessionid`, заголовки `X-IG-App-ID` и др.
  Источник: исходник `yt_dlp/extractor/instagram.py`.
- Без входа площадка часто отдаёт пустой media response или требует
  логин/упирается в rate-limit. Источники: issue yt-dlp #17074
  (2026-06-28), #17278 (2026-07-21, фикс залогиненного извлечения),
  более старое #7165 (2023).

## Что нужно исследовать до реализации

1. Вход: `sessionid` cookie, app-id, что без аккаунта вообще доступно.
2. Лимиты и баны: какие ответы считать `blocked`/`bot`/`unavailable`.
3. Постоянство GraphQL doc_id и запросов веб-клиента - они меняются.
4. Что считать записью: пост, карусель (несколько файлов), Reel, сторис
   (временные), профиль как канал.
5. CDN: временные URL, форматы, видео/аудио дорожки.
6. Возрастной контент и `adult` флаг.
7. Terms of Service и robots.txt.
8. Фикстуры и оффлайн-тесты.

## Что не делать

- Не документировать несуществующие эндпоинты.
- Не использовать youtube-шаблон для URL Instagram.
- Не хранить сессию в открытом виде: секреты - только через
  существующий механизм секретов (`app/settings.py::SECRET_KEYS`,
  `app/paths.py`).

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/x]]
- [[adapters/youtube]]
