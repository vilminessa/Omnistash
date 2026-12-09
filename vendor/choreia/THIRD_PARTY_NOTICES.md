# Third-party notices

Choreia (собственный код - MIT, см. [LICENSE](LICENSE)) использует следующие
сторонние компоненты. Сильный copyleft в поставку не входит (LIC-2); это
проверяет `tool/check_licenses.dart` по объявлениям и текстам, а не по
обещаниям. SBOM генерируется `tool/bom.dart` из этого файла и `pubspec.lock`.

Формат записи: заголовок `## Компонент` и поля `- Лицензия:` (SPDX),
`- Поставщик:`, `- Источник:`, `- Использование:`, `- Пакеты:` (имена из
`pubspec.lock`), `- Текст лицензии:` (файл с текстом в `notices/`), для
поставленных бинарников - `- Бинарник: <имя> sha256 <hex>`.

## Flutter SDK

- Пакеты: flutter, flutter_test, sky_engine
- Лицензия: BSD-3-Clause
- Поставщик: Flutter
- Источник: <https://github.com/flutter/flutter>
- Использование: фреймворк, движок и тулчейн; runtime-библиотеки Flutter
  попадают в собранное приложение.
- Текст лицензии: notices/bsd-3-clause.txt

## Dart-пакеты из pub (BSD-3-Clause)

- Пакеты: async, boolean_selector, characters, collection, crypto, flutter_lints, leak_tracker, leak_tracker_flutter_testing, leak_tracker_testing, lints, matcher, meta, path, source_span, stack_trace, stream_channel, string_scanner, term_glyph, test_api, vector_math, vm_service
- Лицензия: BSD-3-Clause
- Поставщик: pub.dev
- Источник: <https://pub.dev>
- Использование: зависимости Flutter SDK, тестов (`flutter_test`) и
  статических проверок (`flutter_lints`, `lints`, `crypto` в тестовом
  HLS-сервере-фикстуре и проверках пина сертификата); в поставляемый
  артефакт входят только те, что нужны приложению хоста.
- Текст лицензии: notices/bsd-3-clause.txt

## Dart-пакеты из pub (Apache-2.0)

- Пакеты: clock, fake_async, material_color_utilities
- Лицензия: Apache-2.0
- Поставщик: pub.dev
- Источник: <https://pub.dev>
- Использование: транзитивные зависимости тестов Flutter
  (`flutter_test`); в поставляемый артефакт не входят.
- Текст лицензии: notices/apache-2.0.txt

## Windows-раннер примера (`example/windows/runner`)

- Лицензия: BSD-3-Clause
- Поставщик: Flutter
- Источник: шаблон Flutter `flutter create --platforms=windows`
  (<https://github.com/flutter/flutter>)
- Использование: файлы раннера примера - производные от Flutter-шаблона,
  они не перелицензированы под MIT и сохраняют лицензию шаблона.
- Текст лицензии: notices/bsd-3-clause.txt

## libmpv (опциональная LGPL-сборка, динамическая DLL)

- Лицензия: LGPL-2.1-or-later
- Поставщик: mpv project; сборка peschuster/libmpv-build
- Источник: <https://github.com/peschuster/libmpv-build>
- Использование: движок воспроизведения на Windows - только отдельной
  динамической `mpv-2.dll` рядом с приложением (LIC-3: DLL можно заменить).
  Сборка mpv с `-Dgpl=false`, FFmpeg без version3/nonfree; состав
  подтверждают `BUILD-INFO.txt` и `LICENSES/` в `.deps/libmpv`
  (или `MPV_ROOT`). Тексты компонентов DLL - в `LICENSES/` поставки.
- Текст лицензии: notices/lgpl-2.1.txt
- Бинарник: mpv-2.dll sha256 a11f502db414f81eb85c2a139ffa2dcd59841b782ea69ea5a71d64cc0eb69803
