# vendor/choreia - копия пакета Choreia

Источник: `D:\projs\Choreia`, коммит **d3853aa** («tool: runtime DLL
bundling for Explorer launches; document it», 10.12.2026). Копия нужна,
чтобы Omnistash собирался без внешнего каталога: у Choreia нет git-remote,
а CI (W5) делает `flutter build windows` в чистом чекауте.

## Что скопировано

`lib/`, `windows/`, `notices/`, `pubspec.yaml`, `LICENSE` (MIT),
`THIRD_PARTY_NOTICES.md`, `README.md`.

Что НЕ скопировано: `example/`, `test/`, `tool/`, `docs/`, `.deps/`
(mpv/ffmpeg-артефакты), `build/`, `.dart_tool/`, `.github/`, `debug.bat`.

## Отличия от источника (патчи)

1. `windows/CMakeLists.txt` - `_SILENCE_EXPERIMENTAL_COROUTINE_DEPRECATION_WARNINGS`
   для MSVC 14.52: `<experimental/coroutine>` из C++/WinRT с `/W4 /WX` даёт
   C2338 без этого макроса.
2. `windows/CMakeLists.txt` - разрешение `MPV_ROOT` сделано переносимым:
   `MPV_ROOT` из окружения → `<vendor>/mpv` (если положите DLL туда) →
   легаси-путь `D:/projs/Choreia/.deps/...` → именованный `FATAL_ERROR`
   с причиной. В оригинале были только легаси-пути абсолютного каталога.

## Синхронизация

Обновление - заново скопировать источники поверх и перенести патчи:

```powershell
robocopy D:\projs\Choreia\lib vendor\choreia\lib /E
robocopy D:\projs\Choreia\notices vendor\choreia\notices /E
robocopy D:\projs\Choreia\windows vendor\choreia\windows /E
Copy-Item D:\projs\Choreia\{pubspec.yaml,LICENSE,THIRD_PARTY_NOTICES.md,README.md} vendor\choreia
```

и отметить новый коммит-источник здесь. Лицензия кода - MIT; сторонние
компоненты (libmpv LGPL и др.) - в `THIRD_PARTY_NOTICES.md` этого каталога.

## mpv (LGPL) в сборке Omnistash

DLL/libmpv и заголовки **не входят ни в этот каталог, ни в git**: только
динамическая линковка, артефакты лежат в `.deps` источника. Для сборки
задайте `MPV_ROOT` (каталог с `libmpv-2.dll`/`mpv-2.dll`, `mpv.lib`,
`include/mpv/`) либо используйте легаси-путь на машине разработчика.
В собранном окне DLL кладётся рядом с бинарём (`choreia_bundled_libraries`);
текст LGPL - в `notices/`.

Состав зависимостей окна закреплён sha256 в `tools/window_deps.json`
(`libmpv-2.dll` из `MPV_ROOT` и несистемное замыкание его импортов из
`MSYS2_CLANG64_BIN`). Проверка и подготовка - `tools/provision_window_deps.py`:

- `--check` - каждый файл против пина; в CI (`beta.yml`/`release.yml`) шаг
  идёт до `flutter build windows`, поэтому отсутствие источника названо
  переменной (`MPV_ROOT`/`MSYS2_CLANG64_BIN`), а не тонет в CMake;
- `--pin` - пересчитать пины по источникам (обход импортов через pefile);
- `--copy <dir>` - разложить пиновые DLL в каталог, не перетирая чужие.

## Runtime окна: шаг упаковки (не патч исходников)

`choreia_bundled_libraries` кладёт рядом с `omnistash_ui.exe` только
`libmpv-2.dll`. Его MinGW-зависимости (libass, libplacebo, zlib и транзитивы)
остаются в MSYS2, и на машине без MSYS2 в PATH окно падает с `0xC0000135`
(STATUS_DLL_NOT_FOUND). Поэтому после `flutter build windows --release`
выполняется `python tools/bundle_window_runtime.py` (в `debug.bat I` и в CI
`beta.yml`/`release.yml`, где следом идёт `--check`):

- скрипт обходит таблицы импорта и отложенного импорта `libmpv-2.dll` через
  pefile рекурсивно и отличает системные DLL (System32/API set) от
  поставляемых MSYS2 (по умолчанию `C:\msys64\clang64\bin`, или
  `MSYS2_CLANG64_BIN`, или `--search-dir`);
- копирует ровно замыкание в `ui_flutter\build\windows\x64\runner\Release`,
  не перетирая файлы: совпадающий по sha256 пропускается, отличающийся
  называется отказом, ненайденная DLL - тоже;
- `--check` только называет, что положить; `--list` печатает замыкание.

DLL в git не попадают (сборочный каталог gitignored). Установщик копирует
папку Release целиком (`tools/build_installer.py`), поэтому замыкание уезжает в
portable ZIP и Setup. Тексты лицензий этих DLL - в `licenses/libmpv/runtime/`
(карта `licenses/manifest.json`), список - в корневом `THIRD_PARTY_NOTICES.md`.
