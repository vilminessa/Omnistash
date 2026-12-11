# Оптимизации Omnistash - очередь

Сводка трёх независимых ревью 11.12.2026: бэкенд/SQLite, окно Flutter,
сборка/запуск. Числа - оценки по коду и `EXPLAIN QUERY PLAN`, не замеры:
реальные профили остаются открытым пунктом.

## Приоритет 1 - отзывчивость окна

1. **Агрегаты дерева на каждый poll.** `app/repo.py:1193-1210` (`tree`)
   делает `COUNT/SUM` по `videos` с GROUP BY на каждый тик (`app/gui.py`
   poll). План: полный скан `videos` + temp B-tree. Кэш снимка с
   инвалидацией по записи (`PRAGMA data_version`/счётчик) или
   инкрементальные счётчики.
2. **Декодирование обложек на каждый build.** `ui_flutter/lib/tiles.dart`,
   `video_card.dart`: data-URI -> base64 -> `Image.memory` заново. Нужен LRU
   декодированных байтов по `(video_id, path, mtime)`.
3. **Перестройка всего дерева/списка на poll.** `ui_flutter/lib/app.dart`,
   `library_view.dart`, `library_tree.dart`: корневой `setState` собирает
   дерево и таблицу целиком. Нужны селекторы снимка, стабильные ключи,
   `itemExtent` у строк.
4. **Скан/синк в autocommit.** `app/repo.py` (`upsert_video`),
   `app/indexer.py`: COMMIT на каждую строку. Обернуть пачку в одну
   транзакцию.

## Приоритет 2 - старт и сборка

5. **Ленивые импорты на старте exe.** `omnistash.py`, `app/gui.py`:
   `yt_dlp`, `curl_cffi`, `cryptography`, mesh-стек тянутся до окна.
   Мерить `python -X importtime omnistash.py`.
6. **Кэш в CI.** `.github/workflows/*.yml`: pub/pip-кэш и один общий шаг
   сборки окна вместо повторных `flutter pub get`.
7. **Размер exe.** `Omnistash.spec`: весь `licenses/**` и `ui_src` вшиты;
   проверить дубли и UPX-компромисс (размер против времени старта,
   условие исключения UPX).
8. **Кэш data-URI в `get_thumbs`/`get_thumb`.** `app/gui.py`: повторные
   батчи тех же id после poll заново читают файлы и кодируют base64.

## Приоритет 3 - крупные базы и устойчивость

9. Индексы по реальным планам запросов (`app/db.py`): составные фильтры
   status+platform, channel_id+status, updated_at - только если план
   докажет.
10. Не слать неизменившийся снимок poll (`app/gui.py`).
11. Очередь: держать замок только вокруг БД, сеть - вне (`app/queue.py`).
12. DHT-хранилище под одним замком (`app/mesh/dht.py`): ограниченный LRU
    или замок на ключ.
13. Пул потоков вместо потока на соединение (`app/http/server.py`,
    `app/mesh/server.py`).
14. Транзакция на снимок каталога (`app/api/mesh_catalog.py`,
    `repo.catalog_apply`).

## Воспроизводимость (риск, не только скорость)

- `requirements.txt` - диапазоны `>=`, не lock; `licenses/manifest.json`:
  Python `3.14.x`, UPX/libcurl/curl-impersonate без версий. Один тег может
  дать разный exe.
- `vendor/choreia` - path-зависимость; `VENDOR.md` фиксирует коммит-источник.
- CI ставит `python-version 3.14` без patch-пина.

## Дополнение: второй проход ревью окна

- **Один `HttpClient` на приложение** вместо нового TLS-соединения на каждый
  `call`/`access`/`pair` (`ui_flutter/lib/api_client.dart:134,181,265`) -
  keep-alive и закрытие при выходе.
- **`cacheWidth`/`cacheHeight`** у всех `Image.memory`: обложка 240×135
  декодирует источник 1280×720, аватар 24 px - полный кадр
  (`tiles.dart:186`, `library_tree.dart:513`, `video_card.dart:651`).
- **Poll дешевле:** курсор журнала вместо `since: 0` (до 2000 строк каждые
  500 мс), только нужные поля, `setState` только при изменении снимка и
  guard от наложения тиков (`library_view.dart:353,797-826`).
- **Дерево лениво:** все узлы строятся в `SingleChildScrollView` на каждый
  poll, и каждый канал с аватаром шлёт отдельный `get_channel_avatar`
  (`library_tree.dart:370-430,467-497`) - нужен ленивый sliver и аватары
  только видимых строк.
- **Hover/focus строки** делают `setState` всего экрана
  (`library_view.dart:1723-1729`) - перенести в состояние строки.
- **Каталог:** `ListView(children:)` строит все карточки, сортировка - на
  каждый build (`catalog_view.dart:847,1154-1156`) - builder и кэш сортировки.
- **Вкладки:** `TabBarView` снимает неактивные страницы, возврат заново
  грузит данные и обложки (`tabs.dart:389-419`) - KeepAlive с паузой таймеров.
- **`/whoami` десять раз на экран настроек** - один держатель прав
  (`app.dart:234` и др.).
- **Гонки загрузки списка:** нет номера запроса, старый `list_videos` может
  перезаписать новую область; `_loadMore` без guard
  (`library_view.dart:572-629`).

## Что не проверено

- Реальные CPU/GPU-профили, размеры кадра и время старта не замерялись.
- Потребление памяти окна и exe не измерялось.
- Время CI по последним прогонам не сверялось.
