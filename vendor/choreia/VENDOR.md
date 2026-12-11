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
