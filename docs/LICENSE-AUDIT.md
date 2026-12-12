# Аудит лицензий Omnistash

> Аудит снят до перехода проекта на GPL-3.0-or-later (11.12.2026): упоминания
> PolyForm здесь описывают состояние на момент проверки. Текущая лицензия —
> `LICENSE`/`NOTICE`, решение и его последствия — `docs/GPL3-TRANSITION.md`.

Дата: 2026-12-11. Область: репозиторий, сборка `Omnistash.exe`, окно
`omnistash_ui.exe`, установщик и компоненты, которые ставит пользователь.

Аудит не менял лицензию проекта: на момент проверки `LICENSE` был
PolyForm Noncommercial 1.0.0 (позже проект перешёл на GPL-3.0-or-later).
Состав юр-пака сверяется командой `python tools/build_legal_pack.py --check`.

> **Обновление 12.12.2026:** таблицы ниже - снимок 11.12. С тех пор Choreia
> вендорена в `vendor/choreia` (пин - `ui_flutter/choreia_pin.json`), тексты
> libmpv/MSYS2-замыкания и source offer закрыты (`SOURCE-OFFER.md`,
> `licenses/libmpv/`, written offer), а текущий юр-пак - 76 файлов, 67 текстов
> лицензий (33 компонента) по выводу `--check`. Открытые вопросы №1-2 ниже
> закрыты по поставке; вопросы состава exe (№3-6) остаются.

## 0. Как проверялось и что не проверено

Источники истины:

- метаданные установленных Python-пакетов (`*.dist-info`: `METADATA`,
  `License-File`, каталог `licenses/`);
- `ui_flutter/pubspec.lock` и тексты пакетов в pub cache;
- `licenses/manifest.json` и файлы `licenses/**` (пины sha256);
- `LICENSE` Choreia (`B:\projs\Choreia\LICENSE`, MIT) и её
  `THIRD_PARTY_NOTICES.md`;
- версия рантайма: `ssl.OPENSSL_VERSION` = OpenSSL 3.0.18,
  `sqlite3.sqlite_version` = 3.50.4, Python 3.14.0;
- `ui_src/vendor/hls.js.meta.json` и `python tools/build_client.py --check`.

Чего в worktree нет и что поэтому не проверено:

- собранного `Omnistash.exe` и TOC (`build/Omnistash/*.toc`) - состав exe
  проверяется только заявлением notices и окружением сборки;
- UPX - не установлен, версия и текст не проверены;
- PySocks - не установлен, текст не проверен;
- Flutter SDK - не установлен, лицензия SDK не проверена;
- `libmpv-2.dll` в составе окна - зависит от сборки Choreia, здесь она
  не собиралась.

Статусы в таблицах:

- `OK` - текст лицензии есть, пин sha256 сходится;
- `OK*` - текст есть, но версия или источник уточнены этим аудитом;
- `РАСХОЖДЕНИЕ` - заявлено не то, что в источнике;
- `ПРОБЕЛ` - компонент поставляется, а текста/NOTICE нет;
- `НЕ ПРОВЕРЕНО` - нет источника (exe, SDK, пакет не установлен).

## 1. Итог

- `python tools/build_legal_pack.py --check` проходит и до, и после правок
  (см. §7).
- Исправлены устаревшие версии в `licenses/manifest.json`, устаревший текст
  PyInstaller и строка PyInstaller в notices.
- Состав exe по факту не подтверждён: exe в worktree нет. Часть компонентов,
  заявленных в notices как «входит в exe», в чистой CI-среде не
  устанавливается (`requests`, `urllib3`, `charset-normalizer`, `idna`,
  `PySocks`). Это открытый вопрос №6.
- Главный юридический пробел - окно Flutter: `libmpv-2.dll` (LGPL-2.1+)
  уезжает вместе с окном, если Choreia собрана с нативным плеером, а текста
  LGPL в `licenses/` нет. Это открытый вопрос №1.

## 2. Инвентаризация

### 2.1 `Omnistash.exe` (сервер, onefile PyInstaller)

| Компонент | Версия | Лицензия | Где в поставке | Текст/NOTICE | Обязательство | Статус |
|---|---|---|---|---|---|---|
| Python (python314.dll, stdlib) | 3.14.0 | PSF-2.0 | в exe | `licenses/python/LICENSE.txt`; совпадает с `C:\Python314\LICENSE.txt` по LF-байтам | указание при распространении бинарной сборки | OK |
| OpenSSL (libcrypto-3, libssl-3) | 3.0.18 | Apache-2.0 | в exe | `licenses/openssl/LICENSE.txt`; байт-в-байт совпадает с `LICENSE.txt` тега `openssl-3.0.18` | текст лицензии | OK* |
| SQLite (`_sqlite3.pyd`, `sqlite3.dll`) | 3.50.4 | Public Domain | в exe | не требуется | нет | OK |
| yt-dlp | 2026.8.19 | Unlicense | в exe (`collect_all`) | `licenses/yt-dlp/LICENSE` | нет (AS-IS в тексте) | OK |
| curl_cffi | 0.16.3 | MIT | в exe | `licenses/curl_cffi/LICENSE` | copyright + permission notice | OK* |
| libcurl | 8.21.0-IMPERSONATE | curl license | в exe (внутри нативной DLL) | `licenses/curl/COPYING` | copyright + permission notice | OK* |
| curl-impersonate | не проверено | MIT | в exe (внутри нативной DLL) | `licenses/curl-impersonate/LICENSE` | copyright + permission notice | НЕ ПРОВЕРЕНО (версия) |
| BoringSSL, zlib 1.3.1, brotli 1.2.0, zstd 1.5.7, nghttp2 1.63.0, ngtcp2 1.20.0, nghttp3 1.15.0 | по строке версии DLL | ISC/OpenSSL-style, zlib, MIT, BSD, MIT, MIT, MIT | в exe (статически в `libcurl-impersonate-...dll`) | нет | attribution | ПРОБЕЛ |
| cryptography | 50.0.1 | Apache-2.0 OR BSD-3-Clause | в exe | `licenses/cryptography/{LICENSE,LICENSE.APACHE,LICENSE.BSD}` | текст + notice | OK (NOTICE-файла в дистрибутиве нет) |
| cffi | 2.1.1 | MIT-0 | в exe | `licenses/cffi/LICENSE` | нет attribution, текст сохраняется | OK |
| pycparser | 3.0 | BSD-3-Clause | в exe | `licenses/pycparser/LICENSE` | notice | OK |
| requests | 2.34.2 | Apache-2.0 | заявлен в exe; в чистой CI-среде не устанавливается | `licenses/requests/{LICENSE,NOTICE}` | текст + NOTICE | РАСХОЖДЕНИЕ |
| urllib3 | 2.7.0 | MIT | заявлен в exe; в чистой CI-среде не устанавливается | `licenses/urllib3/LICENSE.txt` | notice | РАСХОЖДЕНИЕ |
| certifi | 2026.5.20 | MPL-2.0 | в exe (cacert.pem) | `licenses/certifi/LICENSE` | текст + доступность исходников | OK* |
| charset-normalizer | 3.4.7 | MIT | заявлен в exe; в чистой CI-среде не устанавливается | `licenses/charset-normalizer/LICENSE` | notice | РАСХОЖДЕНИЕ |
| idna | 3.18 | BSD-3-Clause | заявлен в exe; в чистой CI-среде не устанавливается | `licenses/idna/LICENSE.md` | notice | РАСХОЖДЕНИЕ |
| PySocks | 1.7.1 | BSD-2-Clause | заявлен в exe; не установлен | `licenses/PySocks/LICENSE` (не сверен) | notice | НЕ ПРОВЕРЕНО |
| packaging | 26.2 | Apache-2.0 OR BSD-2-Clause | в exe/сборке | `licenses/packaging/{LICENSE,LICENSE.APACHE,LICENSE.BSD}` | текст + notice | OK* |
| altgraph | 0.17.5 | MIT | в exe/сборке | `licenses/altgraph/LICENSE` | notice | OK |
| pefile | 2024.8.26 | MIT | в exe/сборке | `licenses/pefile/LICENSE` | notice | OK |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause | в exe/сборке | `licenses/pywin32-ctypes/LICENSE.txt` | notice | OK |
| setuptools | 84.0.0 | MIT | в exe/сборке | `licenses/setuptools/LICENSE` | notice | OK |
| PyInstaller (бутлоадер, рантайм) | 6.22.3 | GPL-2.0-or-later WITH Bootloader-exception; Apache-2.0 для части файлов | в exe | `licenses/PyInstaller/COPYING.txt` (обновлён) | exception + Apache notice | OK* |
| pyinstaller-hooks-contrib | 2026.8 | GPL-2.0-or-later (хуки); Apache-2.0 (runtime hooks) | сборка; runtime hooks в exe | нет | Apache notice | ПРОБЕЛ |
| UPX (стаб сжатия) | не проверено | GPL-2.0-or-later + special exception | в exe, если сжат | `licenses/upx/{COPYING,LICENSE}` (с devel-ветки) | exception | НЕ ПРОВЕРЕНО |
| libffi (`libffi-8.dll`) | не проверено | MIT | вероятно в exe (зависимость `_ctypes`/cffi) | нет | notice | ПРОБЕЛ (не проверено) |
| zlib (`zlib1.dll`) | не проверено | zlib license | вероятно в exe | нет | notice | ПРОБЕЛ (не проверено) |
| expat (`pyexpat.pyd`) | не проверено | MIT | вероятно в exe | нет | notice | ПРОБЕЛ (не проверено) |
| Microsoft VC++ Runtime (`vcruntime140.dll`, `vcruntime140_1.dll`) | не проверено | условия Microsoft | в exe | нет | условия Microsoft | ПРОБЕЛ (не OSS) |
| hls.js | 1.7.4 | Apache-2.0 | в exe (`ui_src`) и в клиентском бандле | `ui_src/vendor/hls.js.LICENSE.txt`, пин в `hls.js.meta.json` | текст + copyright | OK |

Про `requests`/`urllib3`/`charset-normalizer`/`idna`/`PySocks`: `requirements.txt`
их не просит, а `yt-dlp` объявляет их только в extra `default`
(`Requires-Dist: ...; extra == 'default'`). В локальном окружении они
установлены (поэтому могли попасть в локальную сборку), но чистый раннер CI
ставит только `requirements.txt` - в релизном exe их, вероятно, нет.
Обратная сторона не подтвердилась: в локальном окружении стоят `brotli`,
`mutagen`, `pycryptodomex`, `websockets`, `yt-dlp-ejs`, но `yt_dlp` 2026.8.19
не ссылается на эти имена - PyInstaller их не соберёт. Состав exe всё равно
зависит от среды сборки, пока она не пинована, но именно этот риск не
подтверждён.

### 2.2 Окно `omnistash_ui.exe` (Flutter)

Установщик (`installer/omnistash.iss`) кладёт окно рядом с сервером:
`ui_flutter/build/windows/x64/runner/Release/*`. Значит, окно и его
зависимости - часть поставки.

| Компонент | Версия | Лицензия | Где в поставке | Текст/NOTICE | Обязательство | Статус |
|---|---|---|---|---|---|---|
| Flutter SDK (framework, engine, Dart) | 3.47.9 (`tools/flutter_pin.json`) | не проверено (SDK не установлен) | в окне | собирается Flutter в `NOTICES` (не проверено) | notice | НЕ ПРОВЕРЕНО |
| Пакеты Dart из `pubspec.lock` | см. список ниже | BSD-3-Clause, Apache-2.0, MIT | в окне | собираются Flutter в `NOTICES` (не проверено) | notice | НЕ ПРОВЕРЕНО (тексты есть в pub cache) |
| Choreia | 0.1.0-dev (`ui_flutter/choreia_pin.json`) | MIT | в окне | `LICENSE` Choreia; в `licenses/` Omnistash нет | notice | ПРОБЕЛ (на момент аудита; теперь - `vendor/choreia`, в `ui_flutter/assets/licenses/choreia/`) |
| libmpv (`libmpv-2.dll`) | зависит от сборки | LGPL-2.1-or-later | в окне, если Choreia собрана с нативным плеером | `THIRD_PARTY_NOTICES.md` и `LICENSES/` Choreia; в Omnistash нет | текст + возможность замены | ПРОБЕЛ (высокий риск) |
| MSYS2 runtime DLL (зависимости libmpv) | зависит от сборки | по пакетам MSYS2 | если есть libmpv | нет | notice | ПРОБЕЛ |

Пакеты Dart (тексты сверены по pub cache):

- BSD-3-Clause: `async`, `boolean_selector`, `characters`, `collection`,
  `crypto`, `flutter_lints`, `intl`, `leak_tracker`,
  `leak_tracker_flutter_testing`, `leak_tracker_testing`, `lints`, `matcher`,
  `meta`, `path`, `source_span`, `stack_trace`, `stream_channel`,
  `string_scanner`, `term_glyph`, `test_api`, `vector_math`, `vm_service`;
- Apache-2.0: `clock`, `fake_async`, `material_color_utilities`;
- MIT: `cupertino_icons`, Choreia.

Все перечисленные пакеты, кроме `choreia`, `cupertino_icons`, `crypto`,
`intl`, `flutter_lints`, - транзитивные. `flutter_test`, `flutter_localizations`
и `sky_engine` - из SDK, их лицензия - лицензия Flutter (не проверена).

### 2.3 Ставится пользователем отдельно

| Компонент | Версия | Лицензия | Где в поставке | Текст/NOTICE | Обязательство | Статус |
|---|---|---|---|---|---|---|
| ffmpeg/ffprobe | на машине 9.1 (gyan.dev); проект не поставляет | GPL-2.0-or-later (сборка) | качается пользователем в `%LOCALAPPDATA%\Omnistash\bin` | не у проекта | у того, кто распространяет ffmpeg | OK (не в exe; `check_exe_contents.py` запрещает его в TOC, но не запускался: exe нет) |
| zeroconf | 0.151.5 | LGPL-2.1-or-later | `pip install zeroconf` по команде пользователя | не у проекта | у того, кто распространяет zeroconf | OK + открытый вопрос №11 |
| magic-wormhole | не проверено (не установлен) | MIT | отдельный venv профиля | не у проекта | у того, кто распространяет wormhole | OK (не в exe) |

ffmpeg в этом окружении установлен глобально (WinGet, GPL-сборка), но проект его
не вшивает и не ставит: кнопка скачивания идёт на серверы билдеров. Это честно
описано в `THIRD_PARTY_NOTICES.md` и `docs/LEGAL_FAQ.md`.

### 2.4 Внешняя инфраструктура

Публичные bootstrap-роутеры BitTorrent DHT, транзит-релеи magic-wormhole,
UPnP-роутер и YouTube/Google API не поставляются и лицензионных текстов не
требуют: это чужие условия обслуживания, а не код в копии программы.

## 3. Сверка с `THIRD_PARTY_NOTICES.md` и `licenses/manifest.json`

### 3.1 Версии: было в карте / проверено / действие

| Компонент | Было | Проверено | Действие |
|---|---|---|---|
| PyInstaller | 6.22.2 | 6.22.3 (`pyinstaller-6.22.3.dist-info`) | версия и текст обновлены |
| certifi | 2026.7.22 | 2026.5.20 | версия обновлена; текст тот же |
| charset-normalizer | 3.5.2 | 3.4.7 | версия обновлена; текст тот же |
| idna | 3.19 | 3.18 | версия обновлена; текст тот же |
| packaging | 26.3 | 26.2 | версия обновлена; текст тот же |
| curl_cffi | пусто | 0.16.3 | версия заполнена |
| OpenSSL | пусто | 3.0.18 (`ssl.OPENSSL_VERSION`) | версия заполнена; текст сверен с тегом |
| Python | 3.14.2 | 3.14.0 локально; CI ставит `python-version: 3.14` | версия заменена на `3.14.x` с пояснением: patch не пинится |
| PySocks | 1.7.1 | не установлен | не менялось |
| UPX | пусто | UPX не установлен | не менялось |

### 3.2 Текст PyInstaller

`licenses/PyInstaller/COPYING.txt` был от 6.22.2 и не содержал раздел
«Additional Run-time Modules»: `pyi_splash` и `_pyi_rth_utils`
распространяются под Apache-2.0. Файл заменён байт-в-байт из
`pyinstaller-6.22.3.dist-info/licenses/COPYING.txt`:

| | bytes | sha256 |
|---|---|---|
| было | 32138 | `dcf75fdb959db1e3b41c0f8505069d2ece781b5ec6b3d0a4d30975cfc6580245` |
| стало | 32604 | `0598064c7d2718e38d7914a7d08343b2fa008e3bea9ebba2aa7a6ffa5900dd64` |

### 3.3 Кого нет в notices

- `pyinstaller-hooks-contrib` (runtime hooks, Apache-2.0) - есть в exe;
- нативные зависимости интерпретатора: `libffi`, `zlib`, `expat`, Microsoft
  VC++ Runtime (последние - не OSS, но состав exe они дополняют);
- Flutter SDK, Dart-пакеты, Choreia и `libmpv` - окно Flutter целиком
  (добавлен только обзорный подраздел, без текстов);
- статически слинкованные в `libcurl-impersonate` BoringSSL, zlib, brotli,
  zstd, nghttp2, ngtcp2, nghttp3.

### 3.4 Кто заявлен, но не поставляется

- `requests`, `urllib3`, `charset-normalizer`, `idna`, `PySocks` - заявлены в
  exe, но в чистой CI-среде не устанавливаются. Это не нарушение лицензии
  (лишний текст допустим), но заявление «полный список по факту» неверно;
- `pywebview`, `bottle`, `proxy_tools`, `pythonnet`, `clr_loader` - выведены,
  их тексты удалены из `licenses/`; проверено, что файлов нет и карта их не
  называет.

### 3.5 Кто с текстом, но без компонента

В `licenses/` есть тексты `requests`, `urllib3`, `charset-normalizer`,
`idna`, `PySocks`, `curl-impersonate` и `UPX` - если компонент не попадёт в
релизную сборку, текст всё равно безвреден (условие стороны выполнено с
запасом), но карта перестаёт быть описанием факта.

## 4. Обязательства по типам лицензий

- **MIT / BSD-2 / BSD-3 / MIT-0 / ISC**: сохранить copyright и текст
  разрешения в каждой копии. Тексты 22 компонентов вшиты в exe
  (`Omnistash.spec`) и лежат в юр-паке; пробелы - только у нативных
  библиотек и Flutter (§2). MIT-0 `cffi` разрешает не указывать автора,
  но текст сохранён.
- **Apache-2.0**: текст, NOTICE (если он есть в работе) и отметка об
  изменениях. `requests` несёт `NOTICE` (38 байт) в `licenses/requests/`;
  у `hls.js` copyright входит в `hls.js.LICENSE.txt`; у `cryptography` и
  `packaging` отдельного NOTICE в дистрибутиве нет; у OpenSSL текст
  сверен с 3.0.18; Apache-части PyInstaller теперь названы в COPYING и в
  notices. `pyinstaller-hooks-contrib` и части `libcurl-impersonate` -
  пробел.
- **MPL-2.0** (`certifi`): текст в `licenses/certifi/LICENSE`; §3.2 требует
  сообщить, где взять исходники MPL-части - добавлен адрес
  `https://github.com/certifi/python-certifi`.
- **LGPL-2.1+**: динамическая линковка, текст, уведомление и возможность
  заменить библиотеку. `zeroconf` проектом не поставляется - обязательство
  не возникает. `libmpv-2.dll` в окне - обязательство возникает, если DLL
  попадает в сборку; сейчас текста в `licenses/` Omnistash нет.
- **GPL**: `ffmpeg` не поставляется (честно сказано в notices и FAQ);
  `PyInstaller` и `UPX` - под своими исключениями. Модификаций PyInstaller и
  UPX проект не делает; `upx=True` в `Omnistash.spec`, но UPX в этом
  окружении не установлен.
- **Python (PSF-2.0)**: текст и указание авторства - в `licenses/python/`.
- **Unlicense / Public Domain** (`yt-dlp`, SQLite): текста не требуется;
  AS-IS-отказ уже в тексте.

## 5. Открытые вопросы

1. **libmpv (LGPL-2.1+) в окне.** **Закрыто 12.12 по поставке:** DLL поставляется, текст LGPL и copyright лежат в `licenses/libmpv/`, источник назван в `SOURCE-OFFER.md`, там же written offer и описание замены DLL. Исторический разбор: Choreia (`windows/CMakeLists.txt`) бандлит
   `libmpv-2.dll`, если он есть в `.deps/libmpv-native` или `MPV_ROOT`; на
   этой машине DLL есть. Если релизное окно собирается с ним, Omnistash
   обязан передать текст LGPL-2.1, уведомление и возможность заменить DLL
   (и, при запросе, исходники). Решение: либо собирать окно без нативного
   плеера, либо добавить LGPL-текст в `licenses/` и в notices. Инструмент
   `build_legal_pack.py` пока не знает компонента `libmpv`, поэтому одной
   правки карты мало.
2. **Flutter/Dart/Choreia.** Нужно подтвердить, что `flutter build` кладёт
   `NOTICES` со всеми текстами в бандл окна, и добавить Choreia в notices
   Omnistash. Лицензия Flutter SDK здесь не проверена: SDK не установлен.
3. **Нативные библиотеки Python.** `libffi`, `zlib`, `expat` и Microsoft
   VC++ Runtime попадают в exe вместе с интерпретатором; их текстов в
   `licenses/` нет. Нужно расширить `LICENSES_OF`/`TEXT_TOKENS` в
   `tools/build_legal_pack.py` и собрать тексты (у VC++ Runtime - условия
   Microsoft, не OSS).
4. **Нативная DLL curl_cffi.** В ней статически слинкованы BoringSSL, zlib,
   brotli, zstd, nghttp2, ngtcp2, nghttp3; в колесе есть только MIT-текст
   curl_cffi. Нужно добавить их notices.
5. **pyinstaller-hooks-contrib.** Runtime hooks (Apache-2.0) вшиваются в exe;
   компонент не назван ни в notices, ни в карте.
6. **Состав exe зависит от среды сборки.** `requirements.txt` не ставит
   `requests`/`urllib3`/`charset-normalizer`/`idna`/`PySocks`, поэтому в
   чистой среде их в exe нет, хотя notices их заявляет. Нужно либо пиновать
   сборку, либо собирать notices из фактического TOC, а не из окружения.
7. **UPX.** Версия неизвестна, тексты взяты с devel-ветки. Нужно зафиксировать
   релиз UPX и сверить стаб.
8. **PySocks.** Пакет не установлен; текст в карте не с чем сверить.
9. **Python patch-версия.** `requirements.txt` не пинит Python, CI ставит
   `python-version: 3.14`; `licenses/python/LICENSE.txt` одинаков для patch-версий,
   но версия в карте теперь честно `3.14.x`.
10. **OpenSSL.** Версия рантайма 3.0.18 подтверждена, текст совпал с тегом;
    отдельных NOTICE-файлов OpenSSL в этом окружении нет.
11. **zeroconf в замороженном exe.** `pip install zeroconf` ставит пакет в
    пользовательский Python, а onefile exe ищет модули в `_MEIPASS`;
    `app/mesh/mdns.py` не добавляет внешний `site-packages` в `sys.path`.
    То есть в установленной программе mDNS, вероятно, не включится - надо
    либо вшивать zeroconf (нельзя: LGPL), либо грузить его из отдельного
    каталога. Это функциональный вопрос, но он делает фразу «ставится
    pip'ом» в notices неточной.

## 6. Что исправлено

- `licenses/manifest.json`: версии PyInstaller, certifi, charset-normalizer,
  idna, packaging, curl_cffi, OpenSSL; Python - `3.14.x` с пояснением;
  источник OpenSSL переписан на тег `openssl-3.0.18` (текст тот же).
- `licenses/PyInstaller/COPYING.txt`: заменён байт-в-байт текстом из
  `pyinstaller-6.22.3.dist-info` (добавлен Apache-2.0 для runtime-модулей).
- `THIRD_PARTY_NOTICES.md`: строка PyInstaller называет Apache-2.0 для
  части файлов и runtime-модулей; строка certifi - адрес исходников
  MPL-части; добавлен подраздел «Окно на Flutter» с составом и указанием
  на открытые вопросы (libmpv, NOTICES).
- Не менялись: `LICENSE`, `README.md`, `CONTRIBUTING.md`, `docs/LEGAL-*.md`,
  код приложения, `ui_flutter/**`.

## 7. Проверки

`python tools/build_legal_pack.py --check` до правок (до перехода на GPL):

```
юр-пак проверен: файлов 35, из них текстов лицензий бандла 28 (22 компонентов, 153628 байт, без текста названо 5 с причиной), текст лицензии совпадает с каноническим (PolyForm-Noncommercial-1.0.0), уведомления покрывают 22 компонентов и прямые зависимости, публичные тексты нейтральны
```

После правок (до перехода на GPL):

```
юр-пак проверен: файлов 35, из них текстов лицензий бандла 28 (22 компонентов, 154094 байт, без текста названо 5 с причиной), текст лицензии совпадает с каноническим (PolyForm-Noncommercial-1.0.0), уведомления покрывают 22 компонентов и прямые зависимости, публичные тексты нейтральны
```

`python tools/build_client.py --check`:

```
бандл проверен: страниц 2, файлов раздачи 3, вендор hls.js 1.7.4 (Apache-2.0), пин a56a4f0328b16adf... и пин текста лицензии ca8773cf798c7ed9... - совпадают
```

Дополнительно сверено: все 28 файлов `licenses/**` совпадают с картой по
sha256 и размеру; лишних файлов в каталоге нет; `C:\Python314\LICENSE.txt`
совпадает с `licenses/python/LICENSE.txt` по LF-байтам; текст OpenSSL из тега
`openssl-3.0.18` совпадает с пином `licenses/openssl/LICENSE.txt`
(sha256 `7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a`).
