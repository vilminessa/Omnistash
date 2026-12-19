# Третьи стороны

Этот файл — полный список сторонних компонентов Omnistash: что входит в
сборку, что ставится пользователем и что используется как внешняя
инфраструктура. Состав собран по фактическому содержимому `Omnistash.exe`
(сборка PyInstaller) — не по списку зависимостей, а по распаковке самого
exe.

Три группы:

1. **Входит в Omnistash.exe** — распространяется вместе с программой,
   уведомления здесь обязательны для каждого, кто распространяет сборку.
2. **Ставится пользователем отдельно** — проект не поставляет и не
   распространяет эти компоненты вместе с собой.
3. **Внешняя инфраструктура** — используется через сеть, на условиях
   её владельцев.

---

## 1. Входит в Omnistash.exe

Сборка создаётся PyInstaller (onefile): внутрь попадает интерпретатор,
сторонние библиотеки проекта и их данные.

Тексты лицензий этих компонентов лежат в `licenses/`, вшиваются в exe
(`Omnistash.spec`) и уезжают в релизный пакет рядом с exe: каждый файл
кладётся байт-в-байт (или дословным разделом из названного файла окружения)
и закреплён по sha256 в `licenses/manifest.json` — карта называет, откуда взят
текст (установленный дистрибутив, документация интерпретатора, pub-кэш или
upstream по URL), его имя лицензии и дату сбора. Вшивание нужно для того,
чтобы условия получили и те, кто получил копию exe мимо релиза: MIT, BSD,
Apache-2.0, MIT-0 и MPL требуют текст условий в каждой копии программы.
Абсолютные пути в `source.detail` карты - провенанс машины сборки (каталог
Choreia - `D:\projs\Choreia` по `vendor/choreia/VENDOR.md`, MSYS2 -
`C:\msys64`): для сборки из репозитория они не нужны.
Состав exe сверяется по TOC: `python tools/check_exe_contents.py` требует
каждый файл карты внутри exe, отказывает, если каталога текстов нет, и
отказывает записям сверх известного состава (нативный файл вне allow-list,
текст лицензии вне карты, клиентский файл вне списка раздачи, файл данных в
корне вне LEGAL_DATA).
Имя лицензии в этом перечне обязано совпадать с текстом файла:
`tools/build_legal_pack.py --check` сверяет текст, а не молчание по метадате.
У SQLite текста лицензии нет (Public Domain), а текст Apache-2.0 для
`hls.js` лежит рядом с файлом в `ui_src/vendor/`.

### Интерпретатор и рантайм

| Компонент | Лицензия | Что это |
|---|---|---|
| Python (python314.dll, стандартная библиотека) | PSF License Agreement | интерпретатор, внутри которого живёт программа |
| OpenSSL (libcrypto-3.dll, libssl-3.dll) | Apache-2.0 | криптография для TLS и хранения ключей |
| SQLite (_sqlite3.pyd) | Public Domain | индекс библиотеки (library.db) |

### Нативные библиотеки внутри exe

Интерпретатор, вшитые пакеты и `libcurl-impersonate` несут нативный код. Их
версии не объявлены в метаданных колеса — что известно, названо, остальное
честно помечено «не пинится» (см. «Версии и воспроизводимость»).

| Компонент | Лицензия | Что это |
|---|---|---|
| BoringSSL | ISC/OpenSSL-style | TLS внутри `libcurl-impersonate` (curl_cffi); текст в окружении не найден |
| brotli | MIT | HTTP-сжатие в `libcurl-impersonate`; Python-пакет 1.2.0 |
| zstd | BSD-3-Clause OR GPL-2.0 (двойная; для распространения выбрана BSD) | сжатие в `libcurl-impersonate` и `_zstd`; текст BSD — `licenses/zstd/LICENSE` |
| nghttp2 | MIT | HTTP/2 в `libcurl-impersonate` |
| ngtcp2 | MIT | QUIC в `libcurl-impersonate` |
| nghttp3 | MIT | HTTP/3 в `libcurl-impersonate` |
| libffi | MIT | `ctypes`/cffi (`libffi-8.dll`) |
| bzip2 | BSD (bzip2 license) | `_bz2` |
| liblzma | Public Domain | `_lzma` |
| expat | MIT | `pyexpat` |
| mpdecimal | BSD-2-Clause | `_decimal` |
| Unicode data | Unicode-3.0 | таблицы `unicodedata` |
| libuuid | BSD | `_uuid` |
| MSVC runtime | условия Microsoft (Microsoft Distributable Code) | `vcruntime140.dll`, `vcruntime140_1.dll` из рантайма Visual C++ |

### Версии и воспроизводимость

`requirements.txt` — **не lock-файл**: в нём диапазоны `>=`, поэтому точные
версии Python-пакетов в exe определяет окружение сборки. Поэтому состав exe
сверяется не по списку зависимостей, а по TOC собранного артефакта:
`tools/check_exe_contents.py` отказывает записям сверх известного состава.

| Компонент | Версия | Почему так |
|---|---|---|
| Python | 3.14.x | patch не пинится: CI ставит `python-version: 3.14`, локально 3.14.0 |
| OpenSSL | 3.0.18 | версия рантайма (`ssl.OPENSSL_VERSION`), текст — с тега `openssl-3.0.18` |
| libcurl | 8.21.0-IMPERSONATE | строка версии в `libcurl-impersonate` DLL |
| curl-impersonate | не пинится | версия не объявлена в метаданных колеса curl_cffi 0.16.3; DLL закреплена только именем с хешем |
| UPX | не пинится | UPX не установлен в окружении, стаб ставится отдельно; текст с devel-ветки |
| brotli | 1.2.0 (Python-пакет) | версия статической библиотеки в DLL отдельно не объявлена |
| BoringSSL, nghttp2, ngtcp2, nghttp3, zstd, libffi, bzip2, expat, mpdecimal, libuuid, Unicode | не пинится | статически слинкованы в рантайм/DLL или входят данными; версии не объявлены в метаданных |
| MSVC runtime | не пинится | версия определяется окружением сборки; условия — Microsoft |

### Основные зависимости проекта

| Компонент | Лицензия | Что это |
|---|---|---|
| yt-dlp | Unlicense (общественное достояние) | загрузка видео и метаданных с площадок; входит в exe полностью, включая экстракторы |
| curl_cffi | MIT (в комплекте libcurl — «curl license») | имитация TLS-отпечатка браузера (настройка «Имитация браузера»), борьба с анти-бот 403/410 |
| cryptography | Apache-2.0 OR BSD-3-Clause | Ed25519/X25519, ChaCha20-Poly1305, TLS, DPAPI-обвязка |
| requests | Apache-2.0 | HTTP-клиент |
| urllib3 | MIT | транспорт для requests |
| certifi | MPL-2.0 | CA-бандл (файл `certifi/cacert.pem` в сборке); исходники MPL-части: https://github.com/certifi/python-certifi |
| charset-normalizer | MIT | определение кодировок |
| idna | BSD 3-Clause | IDN-имена |
| PySocks | BSD (Copyright © 2006 Dan-Haim) | SOCKS-прокси (работа через прокси, если задан) |
| cffi | MIT-0 (MIT No Attribution) | FFI (вызов нативной криптографии) |
| pycparser | BSD 3-Clause | парсер C-заголовков (часть cffi) |
| pywin32-ctypes | BSD 3-Clause | WinAPI-типы (часть PyInstaller) |
| packaging | Apache-2.0 OR BSD-2-Clause | версии и метаданные |
| altgraph | MIT | граф сборки (часть PyInstaller) |
| pefile | MIT | PE-анализ (часть PyInstaller) |
| setuptools | MIT | рантайм-хуки окружения |

### Компоненты сборки, вшитые в exe

| Компонент | Лицензия | Что это |
|---|---|---|
| PyInstaller (бутлоадер и рантайм) | GPL-2.0-or-later **WITH Bootloader-exception**; часть файлов бутлоадера и рантайм-модули (`pyi_splash`, `_pyi_rth_utils`) — Apache-2.0 | сам упаковщик; исключение прямо разрешает встраивать бутлоадер и рантайм в любые программы и распространять их без ограничений GPL — поэтому exe не становится GPL. Текст `licenses/PyInstaller/COPYING.txt` называет и Apache-2.0 для этих файлов: их copyright и условия уезжают вместе с ним. PyInstaller проект не изменяет |
| UPX (стаб сжатия) | GPL-2.0-or-later + special exception for compressed executables | сжатие exe; исключение разрешает распространять сжатые программы на условии **неизменённого** официального UPX (стаб байт-в-байт). Сборка использует стандартный UPX и не изменяет стаб |
| hls.js v1.7.4 (`ui_src/vendor/hls.js`) | Apache-2.0 | воспроизведение HLS на странице клиента `/watch/<video_id>`; единственный сторонний код в исходниках проекта. Файл закреплён в репозитории по sha256 (`ui_src/vendor/hls.js.meta.json`), npm-провенанс — публикация через GitHub Actions; рантайм грузит только свой адрес (`/vendor/hls.js`), из сети ничего не скачивается |
| hls.js NOTICE и текст лицензии (`ui_src/vendor/hls.js.LICENSE.txt`) | Apache-2.0 | текст лицензии, который распространяется вместе с файлом (§4 Apache-2.0): copyright Dailymotion (2017) и части, производные от videojs-contrib-hls (copyright 2013-2015 Brightcove), тоже под Apache-2.0. Пин текста — sha256 в той же метадате; файл уезжает в бандл клиента (`tools/build_client.py`) |
| pyinstaller-hooks-contrib | Apache-2.0 (runtime hooks); остальные хуки GPL-2.0-or-later | runtime hooks, которые PyInstaller вшивает в exe; текст — `licenses/pyinstaller-hooks-contrib/LICENSE` |

### Окно на Flutter (`omnistash_ui.exe`)

Установщик кладёт окно рядом с сервером (`installer/omnistash.iss` →
`ui_flutter/build/windows/x64/runner/Release/*`), поэтому состав окна - часть
поставки.

| Компонент | Лицензия | Что это |
|---|---|---|
| Flutter SDK (framework, engine, Dart) | BSD-3-Clause (текст - upstream LICENSE; SDK в этом worktree не установлен) | окно и движок; версия закреплена в `tools/flutter_pin.json` (3.47.9) |
| Пакеты Dart из `ui_flutter/pubspec.lock` | BSD-3-Clause (большинство), Apache-2.0 (`clock`, `fake_async`, `material_color_utilities`), MIT (`cupertino_icons`) | зависимости окна из pub.dev; тексты сверены по pub cache |
| Choreia (`vendor/choreia`) | MIT | вендоренная копия плеера (коммит-источник и патчи - `vendor/choreia/VENDOR.md`); текст - `licenses/choreia/LICENSE` |

Тексты лицензий Dart-пакетов Flutter собирает в `NOTICES` внутри бандла окна.
`libmpv-2.dll` (LGPL-2.1+, его приносит Choreia) поставляется вместе с окном:
текст LGPL-2.1, copyright и лицензии mpv/FFmpeg лежат в `licenses/libmpv/`,
путь к исходнику и рецепту сборки - в [SOURCE-OFFER.md](SOURCE-OFFER.md), а
заменить DLL можно файлом рядом с окном.

### Что выведено из состава exe

pywebview и его транзитивные пакеты (bottle, proxy_tools, pythonnet,
clr_loader) выведены с переложением запуска (09.11.2026): окно программы
работает на Flutter, webview-окон больше нет. Бинари Microsoft WebView2
(`WebView2Loader.dll`, `Microsoft.Web.WebView2.Core.dll`) в сборку не
входят; сама среда выполнения WebView2 остаётся частью Windows и проектом
не поставляется. Тексты лицензий выведенных пакетов удалены из `licenses/`
и из карты - состав exe описан фактом удаления, а не молчанием.


### Проект и его файлы

Собственный код Omnistash (`app/`, `ui_src/`, `gateway/`, `tools/`) и
интерфейсные файлы — под [GPL-3.0-or-later](LICENSE),
Copyright (C) 2026 vilminessa (см. [NOTICE](NOTICE)). Сторонний код в исходниках один и он назван:
`ui_src/vendor/hls.js` (Apache-2.0, см. таблицу выше) с текстом лицензии рядом;
прочие файлы репозитория написаны для Omnistash.

Тексты условий, которые передаются вместе с копией, лежат в репозитории и
кладутся в релизный пакет: `LICENSE`, `NOTICE`, `SOURCE-OFFER.md`, `README.md`,
этот файл, `docs/ACCEPTABLE_USE.md`, `docs/LEGAL_FAQ.md` и
`ui_src/vendor/hls.js.LICENSE.txt`. Канонический текст
лицензии сохранён как якорь сверки — `docs/GPL-3.0.txt` (получен с
gnu.org и закреплён по sha256 в `tools/build_legal_pack.py`). Исторический текст
PolyForm Noncommercial для старых релизов остаётся в
`docs/POLYFORM-NONCOMMERCIAL-1.0.0.txt`. Это
текст лицензии, а не код: он не меняет состава программы и сверяется офлайн, а
правка в тексте LICENSE отказывается CI по несовпадению абзацев — лицензию
нельзя «улучшать», её сверяют по SPDX.

Иконка exe — собственный asset проекта (`assets/omnistash.ico`),
собирается `tools/make_icon.py` из палитры тёмной темы программы; это
векторный рисунок на 32 бита с AND-маской, не чужий набор иконок и не
внешний логотип.

## 1b. Входит в окно Omnistash (omnistash_ui.exe)

Окно собирается Flutter'ом (debug.bat [I], CI): в папке релиза рядом с
`omnistash_ui.exe` лежат рантайм и плагины. Уведомления ниже касаются
именно этой папки; состав сверяет `tools/check_exe_contents.py` для
`Omnistash.exe` и этот раздел для окна.

### choreia (MIT) - встраиваемый медиаплеер

- **Что это**: пакет `choreia` (виджет плеера, контроллер, сетевой
  шлюз с пином TLS, парсеры субтитров) из
  `vendor/choreia` - копия проекта Choreia (коммит d3853aa, происхождение
  и патчи - `vendor/choreia/VENDOR.md`). Лицензия MIT:
  `vendor/choreia/LICENSE`.
- **Как используется**: встроенная страница воспроизведения
  (`ui_flutter/lib/embedded_player.dart`); открывает байты `/media/<id>`
  нашего сервера с заголовком Authorization и пином сертификата.

### libmpv (LGPL-2.1+) - движок choreia

- **Что это**: mpv, собранная с `-Dgpl=false` (LGPL-сборка, текст -
  `vendor/choreia/notices/`), линкуется **динамически**: `libmpv-2.dll`
  рядом с окном (`choreia_bundled_libraries` в CMake плагина).
- **Поставка**: DLL не входит в git (см. `vendor/choreia/VENDOR.md`);
  для сборки нужен `MPV_ROOT`. LGPL требует возможности замены библиотеки:
  положите свою совместимую `libmpv-2.dll` рядом с `omnistash_ui.exe` -
  она будет загружена вместо поставляемой.
- **Что именно из mpv**: сборка содержит компоненты FFmpeg и прочих
  библиотек под их собственными лицензиями - тексты mpv/FFmpeg лежат в
  `licenses/libmpv/` (`LICENSE.LGPL`, `Copyright`, `mpv-LGPL-2.1-or-later.txt`,
  `ffmpeg-LGPL-2.1-or-later.txt`); `vendor/choreia/notices/` держит общие
  тексты LGPL-2.1, BSD-3-Clause и Apache-2.0.

### Runtime libmpv: MinGW-замыкание (MSYS2 clang64)

`libmpv-2.dll` собран в MSYS2/clang64 и импортирует не только системные DLL
Windows: libass, libplacebo, zlib и их транзитивные библиотеки. CMake плагина
Choreia кладёт рядом с окном только сам `libmpv-2.dll`, поэтому на машине без
MSYS2 в PATH окно падало с `0xC0000135` (STATUS_DLL_NOT_FOUND).
`debug.bat I` после успешной сборки окна запускает
`tools/bundle_window_runtime.py`: он читает импорты через pefile рекурсивно,
отличает системные DLL (System32/API set) от MSYS2 и копирует ровно замыкание
в папку Release, не перетирая чужие файлы и отказывая на ненайденной DLL.
`--check` называет недостающее, ничего не копируя. Сами DLL в git не входят.

Системные DLL (KERNEL32, USER32, UCRT `api-ms-win-crt-*` и другие) - часть
Windows и не поставляются. `vulkan-1.dll` тоже системная (её ставит драйвер
GPU): в поставку не входит.

| Компонент (DLL, версия пакета MSYS2) | Лицензия | Текст |
|---|---|---|
| libmpv-2.dll (mpv/FFmpeg) | LGPL-2.1-or-later | `licenses/libmpv/LICENSE.LGPL`, `Copyright`, `mpv-LGPL-2.1-or-later.txt`, `ffmpeg-LGPL-2.1-or-later.txt` |
| libass-9.dll (libass 0.17.5) | ISC | `licenses/libmpv/runtime/libass/COPYING` |
| libplacebo-387.dll (libplacebo 7.387.0) | LGPL-2.1-or-later | `licenses/libmpv/runtime/libplacebo/LICENSE` |
| libz-1.dll, zlib1.dll (zlib 1.4) | zlib | `licenses/libmpv/runtime/zlib/LICENSE` |
| libiconv-2.dll (libiconv 1.19.1) | LGPL-2.1-or-later | `licenses/libmpv/runtime/libiconv/COPYING.LIB` |
| liblcms2-2.dll (lcms2 2.20) | MIT | `licenses/libmpv/runtime/lcms2/LICENSE` |
| libjpeg-8.dll (libjpeg-turbo 3.2.1) | BSD-3-Clause и IJG | `licenses/libmpv/runtime/libjpeg-turbo/LICENSE.md`, `README.ijg` |
| libshaderc_shared.dll (shaderc 2026.5) | Apache-2.0 | `licenses/libmpv/runtime/shaderc/LICENSE` |
| libspirv-cross-c-shared.dll (SPIRV-Cross 1.4.363.0) | Apache-2.0 | `licenses/libmpv/runtime/spirv-cross/LICENSE` |
| libbz2-1.dll (bzip2 1.0.8) | bzip2 license (BSD-подобная) | `licenses/libmpv/runtime/bzip2/LICENSE` |
| liblzma-5.dll (xz 5.8.5) | Public Domain | не требуется - карта называет причину (`liblzma`) |
| libfontconfig-1.dll (fontconfig 2.18.4) | MIT-подобная (fontconfig) | `licenses/libmpv/runtime/fontconfig/COPYING` |
| libfreetype-6.dll (freetype 2.15.0) | FTL | `licenses/libmpv/runtime/freetype/FTL.TXT` |
| libharfbuzz-0.dll (harfbuzz 15.2.0) | MIT | `licenses/libmpv/runtime/harfbuzz/COPYING` |
| libfribidi-0.dll (fribidi 1.0.18) | LGPL-2.1-or-later | `licenses/libmpv/runtime/fribidi/COPYING` |
| libunibreak-7.dll (libunibreak 7.0) | zlib | `licenses/libmpv/runtime/libunibreak/LICENCE` |
| libglib-2.0-0.dll (glib2 2.90.2) | LGPL-2.1-or-later | `licenses/libmpv/runtime/glib2/COPYING` |
| libpcre2-8-0.dll (pcre2 10.49) | BSD-3-Clause WITH PCRE2-exception | `licenses/libmpv/runtime/pcre2/LICENCE.md` |
| libgraphite2.dll (graphite2 1.3.15) | LGPL-2.1+, MPL-2.0, GPL-2.0+ или MIT (на выбор) | `licenses/libmpv/runtime/graphite2/COPYING`, `LICENSE` |
| libexpat-1.dll (expat 2.11.0) | MIT | `licenses/libmpv/runtime/expat/COPYING` |
| libintl-8.dll (gettext-runtime 1.0) | LGPL-2.1-or-later | `licenses/libmpv/runtime/gettext-runtime/COPYING.LIB` |
| libpng16-16.dll (libpng 1.6.59) | libpng license | `licenses/libmpv/runtime/libpng/LICENSE` |
| libbrotlidec.dll, libbrotlicommon.dll (brotli 1.2.1) | MIT | `licenses/libmpv/runtime/brotli/LICENSE` |
| libc++.dll (libc++ 23.1.7) | Apache-2.0 WITH LLVM-exception | `licenses/libmpv/runtime/libc++/LICENSE` |
| libdovi.dll (libdovi 3.4.0) | MIT | `licenses/libmpv/runtime/libdovi/LICENSE` |

Версии - пакеты MSYS2 clang64 (`pacman -Qo` по файлу). Тексты лежат в
`licenses/libmpv/runtime/` и закреплены по sha256 в `licenses/manifest.json`
(запись libmpv); один и тот же текст из MSYS2 закреплён байт-в-байт по LF.

Source offer для этого замыкания: upstream-исходники поставляемых DLL и
письменное предложение для LGPL-компонентов (действует не менее трёх лет)
названы в `SOURCE-OFFER.md`, раздел «Window native runtime»; таблица выше не
дублируется.

### Flutter engine и Dart SDK (BSD 3-Clause)

- Стандартная сборка Flutter (flutter_windows.dll, Dart-рантайм): текст
  лицензии - https://github.com/flutter/flutter/blob/master/LICENSE
  (BSD-3-Clause), Dart SDK - BSD-3-Clause. Пин версии Flutter:
  `tools/flutter_pin.json`.
## 2. Ставится пользователем отдельно (проект не поставляет)

### ffmpeg (GPL v2+)

- **Что это**: ffmpeg (https://ffmpeg.org) — консольный инструмент для
  склейки, метаданных, субтитров и перекодировки. Лицензия сборки —
  GPL v2+; проект под GPL-3.0-or-later её не вшивает: ffmpeg не входит
  ни в исходники, ни в exe, ни в один релиз (чужая сборка, её размер и
  варианты конфигурации).
- **Как попадает к пользователю**: только по его инициативе — кнопка
  «Скачать ffmpeg» в настройках (раздел «Загрузка»), после явного
  согласия в диалоге. Скачивание идёт напрямую с серверов билдера, мимо
  нас:
  - основной источник — gyan.dev, `ffmpeg-release-essentials.zip`;
  - зеркало — BtbN/FFmpeg-Builds на GitHub, `ffmpeg-master-latest-win64-gpl.zip`.
- **Что именно ставится**: из архива берутся только `ffmpeg.exe` и
  `ffprobe.exe` — в `%LOCALAPPDATA%\Omnistash\bin`. Удаление этой папки
  полностью удаляет ffmpeg.
- **Проверка перед подменой**: свежий бинарник пробуется запустить
  (`ffmpeg -version`); не запустился — файл не подменяется.

Проект не аффилирован с ffmpeg и с билдерами gyan.dev/BtbN. За саму
программу и соблюдение её лицензии отвечает тот, кто её скачал: если
вы распространяете ffmpeg — распространяйте с его лицензией.

### Модели лиц OpenCV Zoo (YuNet - MIT, SFace - Apache-2.0)

- **Что это**: веса распознавания лиц из [OpenCV Zoo](https://github.com/opencv/opencv_zoo):
  YuNet (`face_detection_yunet_2023mar.onnx`, детекция лиц, MIT, copyright
  Shiqi Yu) и SFace (`face_recognition_sface_2021dec.onnx`, эмбеддинги лиц,
  Apache-2.0). Проект их **не поставляет**: ни в исходниках, ни в exe, ни в
  установщике.
- **Как попадает к пользователю**: только по его инициативе — кнопка
  установки моделей в настройках распознавания лиц. Скачивание идёт
  напрямую с серверов GitHub, мимо нас, в
  `%LOCALAPPDATA%\Omnistash\face-models`; удаление этой папки удаляет
  модели.
- **Формат источника**: файлы OpenCV Zoo лежат в Git LFS:
  `raw.githubusercontent.com` отдаёт текстовый указатель, а веса отдаёт
  `media.githubusercontent.com` (его и качает установщик). Размер и sha256
  каждого файла закреплены в `app/faces_models.py` (получены фактическим
  скачиванием 2026-12-13), и скачанное сверяется с пином до подмены
  папки — битый файл не станет «установленной моделью».
- **Тексты лицензий**: `licenses/opencv-yunet/LICENSE`,
  `licenses/opencv-sface/LICENSE` — закреплены по sha256 в
  `licenses/manifest.json`.

| Компонент | Лицензия | Что это |
|---|---|---|
| OpenCV YuNet (`face_detection_yunet_2023mar.onnx`) | MIT | детекция лиц; текст — `licenses/opencv-yunet/LICENSE` |
| OpenCV SFace (`face_recognition_sface_2021dec.onnx`) | Apache-2.0 | эмбеддинги лиц; текст — `licenses/opencv-sface/LICENSE` |

Проект не аффилирован с OpenCV и OpenCV Zoo. За использование моделей и
соблюдение их лицензий отвечает тот, кто их скачал.

### zeroconf (LGPL-2.1+, опционально)

- **Что это**: python-zeroconf (https://github.com/python-zeroconf/
  python-zeroconf) — реализация mDNS/DNS-SD для обнаружения участников
  в локальной сети (этап B4). Лицензия — LGPL-2.1+. Библиотека
  опциональна и **не входит ни в зависимости проекта, ни в сборку**:
  без неё mDNS просто выключен, а остальное обнаружение работает.
- **Как попадает к пользователю**: только по его инициативе —
  `pip install zeroconf`. Без неё программа работает полностью:
  обнаружение идёт старыми способами (LAN-приветствие, DHT, ручные
  адреса), а строка в журнале честно пишет, почему mDNS выключен.
- **Что именно используется**: объявление сервиса `_omnistash._tcp`
  (адрес, порт, ник в TXT) и поиск таких сервисов; модуль
  `app/mesh/mdns.py` подключает библиотеку лениво (импорт в try).

### magic-wormhole (MIT, опционально)

- **Что это**: magic-wormhole (https://github.com/magic-wormhole/
  magic-wormhole) — разовая передача по короткому коду (PAKE → E2E),
  этап B1. Лицензия — MIT.
- **Как попадает к пользователю**: только по его команде — функции
  `python -m app.wormhole setup` или кнопка в диалоге «Участники»;
  библиотека ставится pip'ом в **изолированный venv внутри профиля**
  (`%LOCALAPPDATA%\Omnistash\wormhole-venv`), в зависимости проекта не
  входит и в exe не входит. Удаление папки venv удаляет всё.
- Ставятся и транзитивные зависимости wormhole (Twisted, PyNaCl и
  другие) — они остаются в venv и не покидают его.

## 3. Внешняя инфраструктура (на условиях владельцев)

- **Публичные bootstrap-роутеры BitTorrent DHT** (`router.bittorrent.com`
  и компания) — используются как открытая инфраструктура для
  самопоиска участников (BEP5). Проект не аффилирован с владельцами
  этих роутеров; свой IP и хеш ника при включённом участии видят все,
  кто слушает эту сеть (см. раздел «Приватность» в README).
- **Транзит-релеи magic-wormhole** — используются, только если вы
  запустили wormhole; на условиях их владельцев.
- **UPnP-роутер** — проброс порта делается вашим собственным роутером,
  на условиях его производителя.
- **YouTube / Google** — работа с площадкой идёт на условиях самой
  площадки; проект не аффилирован с Google и YouTube. Отдельные
  каналы обращения к Google:
  - OAuth 2.0 (настройка «OAuth client_id»): клиент **ваш** —
    installed-app flow с PKCE, `client_secret` в программе отсутствует;
    вход идёт по условиям использования Google (Conditions of Use
    Google), квота и права клиента — на вашей стороне;
  - YouTube Data API v3 (настройка «Ключ Data API»): запросы идут на
    условиях API Terms Google и под вашей квотой; когда ключа нет или
    API отказал, метаданные берутся обычным путём площадки.

---

## Условия для тех, кто распространяет Omnistash

GPL-3.0 требует, чтобы каждый, кто передаёт копию программы (exe,
исходники или свою модификацию), передавал вместе с ней:

- копию [LICENSE](LICENSE) и [NOTICE](NOTICE) (copyright и контакты) —
  это условие самой лицензии;
- доступ к Corresponding Source: [SOURCE-OFFER.md](SOURCE-OFFER.md);
- этот файл (THIRD_PARTY_NOTICES.md) — уведомления о сторонах;
- рядом с exe в релизе этот набор уезжает автоматическим пакетом:
  `tools/build_legal_pack.py` → `release_pack/omnistash-notices.zip`
  (`LICENSE`, `NOTICE`, `SOURCE-OFFER.md`, `README.md`, этот файл,
  `docs/ACCEPTABLE_USE.md`, `docs/LEGAL_FAQ.md` и текст лицензии вендора). Пакет не заменяет условие
  лицензии — он исполняет его в CI; тот, кто распространяет свою сборку сам,
  передаёт те же файлы рядом с ней;
- тексты лицензий бандла (`licenses/` с картой `licenses/manifest.json`) —
  MIT, BSD, Apache, MIT-0 и MPL требуют, чтобы их тексты получил каждый, кто
  передаёт копию программы: в пакете они лежат как есть, байт-в-байт, и те
  же тексты вшиты внутрь exe (`Omnistash.spec`) — копия exe, переданная
  мимо релиза, несёт их с собой;
- если передаётся бандл клиента (`tools/build_client.py` →
  `client_dist/omnistash-client.zip`), вместе с ним передаётся
  `vendor/hls.js` и `vendor/hls.js.LICENSE.txt` — текст лицензии Apache-2.0
  входит в бандл, а не лежит отдельно от файла.

Коммерческое распространение разрешено GPL-3.0-or-later при соблюдении её
условий. Если нужны условия, отличные от GPL (закрытый продукт, гарантия,
поддержка), есть отдельная коммерческая лицензия от автора:
vilminessa@gmail.com.
