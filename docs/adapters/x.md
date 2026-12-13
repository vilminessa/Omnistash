---
title: X (бывший Twitter)
tags: [area/adapters, kind/adapter, platform/x]
updated: 2026-12-14
aliases: [x, Twitter]
---

# X (бывший Twitter)

Статус: **не реализовано**.

> **14.12.2026.** Решение человека 13.12: адаптеры X и Instagram НЕ реализуются; документ остаётся справочным.

- В реестре площадок записи нет: `platforms.by_id("x")` -> `None`,
  `platforms.by_host("x.com")` -> `None`.
- `add_start` отклоняет ссылку по хосту (`kind: "unsupported"`).
- `classify_url` без записи в реестре подставил бы `platform = "youtube"`
  (`metadata.PLATFORM`) - поэтому проверка хоста в add-flow обязательна.
- В установленной версии yt-dlp (2026.08.19) extractor `twitter` есть
  (проверено 2026-12-11), но Omnistash его не подключает.

## Что это за площадка

Микроблог: короткие посты с текстом, картинками и видео. У пользователя
есть профиль и медиа-вкладки; отдельные посты имеют числовой id.

## Каким был бы адаптер (план)

- Запись `x` с доменами `x.com`, `twitter.com` (`t.co` - редиректор,
  в реестр его не класть); `account: true`, `token_capability: null`
  (или отдельное решение по анти-боту).
- `classify_url`:
  - `/<user>/status/<id>` - пост -> `video`;
  - `/<user>` - профиль -> `channel`;
  - `/<user>/media` - вкладка медиа -> `playlist` (если нужна).
- `remote_id` - id поста; тип не нужен, id постов одно пространство.
- `metadata.py`: свой info-dict и `video_url` (без youtube-шаблона).
- `sources.py`: либо yt-dlp-путь (extractor `twitter`), либо свой HTTP
  адаптер; в обоих случаях - разбор отказов в `FetchError.kind`,
  `media_kind` для GIF/аудио.
- Тесты - на фикстурах ответов API, без сети.

## Что известно из публичных источников

(проверено 2026-12-11)

- yt-dlp-экстрактор `twitter.py` покрывает `twitter.com` и `x.com`;
  базовые адреса API - `https://api.x.com/1.1/` (legacy) и
  `https://x.com/i/api/graphql/` (GraphQL). Он умеет guest-token,
  вызовы GraphQL и syndication; параметр `api` выбирает
  `graphql`/`legacy`/`syndication`. Источник: исходник
  `yt_dlp/extractor/twitter.py` и PR yt-dlp #6957 (2023).
- При наличии cookie входа (`auth_token`) экстрактор работает как
  залогиненный; без них - guest-token. Источник: тот же файл,
  обсуждение yt-dlp #11392 (2024-10-29, обновлено 2026-08-22).
- X менял API не раз и ломал извлечение - типичный риск площадки.
  Источник: issue yt-dlp #12571 (2025-03-10, решён).

## Что нужно исследовать до реализации

1. Какой путь стабильнее: yt-dlp extractor или свой HTTP; какие
   параметры `twitter` нужны.
2. Вход: какие куки обязательны, что делать без аккаунта, как это ляжет
   на `account_id` и `app/bypass.py`.
3. Лимиты и анти-бот: guest-token, 429, когда `blocked`, когда `bot`.
4. Что считать записью: видео в посте, несколько видео в одном посте,
   GIF, Spaces (аудио).
5. Медиа-хосты и форматы (m3u8/HLS, mp4).
6. Возрастной контент и `adult` флаг.
7. Terms of Service и robots.txt.
8. Фикстуры ответов и оффлайн-тесты.

## Что не делать

- Не документировать несуществующие эндпоинты.
- Не использовать youtube-шаблон для URL X.
- Не встраивать обход блокировок площадки вне существующих дорог
  `app/bypass.py`.

## Связано

- [[MOC-Adapters]]
- [[adapters/README]]
- [[adapters/instagram]]
- [[adapters/youtube]]
