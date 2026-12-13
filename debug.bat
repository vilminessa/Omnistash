@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

rem ============================================================
rem  Omnistash - консоль управления проектом
rem  debug.bat          - меню
rem  debug.bat 9        - сразу выполнить пункт (для скриптов/CI)
rem  Подсказка: в текстах меню нет спецсимволов cmd (| & >),
rem  а метки только латиницей - так надёжнее с UTF-8.
rem
rem  Модель запуска от 09.11.2026 (решение человека): Omnistash - сервер
rem  (всё в одном: база, воркеры, HTTPS-фасад), окно программы - Flutter
rem  omnistash_ui.exe (пункт [I]), Stashroom - клиентский exe stashroom.exe
rem  (flavor-сборка того же пункта [I]: PRODUCT=stashroom и точка входа
rem  lib\main_stashroom.dart; пункты [3]-[6] запускают его через
rem  tools/launch_ui.py). Старое pywebview-окно больше не запускается.
rem
rem  Для [1]/[2]/[I] нужны: Flutter SDK в PATH, MPV_ROOT (или
rem  vendor\choreia\mpv), junction для плагинов (Developer Mode не нужен -
rem  [I] создаёт junction сам) и свободный serve_port. Порт 1001 на этой
rem  машине держит служба Canon EOS Webcam
rem  Utility: при [WinError 10013] смените serve_port в профиле или
rem  остановите службу. После неудачного [1] - пункт [B].
rem ============================================================

set "scripted="
set "sel="
if not "%~1"=="" (set "scripted=1" & set "sel=%~1")

set "branch=?"
for /f "delims=" %%b in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set "branch=%%b"
set "dirty=0"
rem find вызывается полным путём: в PATH из Git Bash первым стоит GNU find,
rem и тот висит, обходя весь диск C:.
for /f %%c in ('git status --porcelain 2^>nul ^| "%SystemRoot%\System32\find.exe" /c /v ""') do set "dirty=%%c"

if defined scripted goto dispatch

:menu
cls
echo.
echo  ===============================================================
echo    Omnistash - консоль управления проектом
echo  ===============================================================
echo    ветка: %branch%    не закоммичено файлов: %dirty%
echo  ---------------------------------------------------------------
echo    [1] Запустить Omnistash (сервер в фоне + Flutter-окно; журнал сервера в файл)
echo    [2] Запустить Omnistash с логами в консоль (Ctrl+C остановит сервер)
echo    [3] Запустить Omnistash и Stashroom
echo    [4] Запустить Omnistash и Stashroom с логами в консоль
echo    [5] Запустить Stashroom (клиент)
echo    [6] Запустить Stashroom с логами в консоль
echo    [7] Переиндексация без окна (--scan)
echo    [8] Синхронизация без окна (--sync)
echo    [9] Тесты: офлайн
echo    [10] Тесты: все, включая живые на YouTube
echo    [11] Проверка синтаксиса: python и node
echo    [12] Собрать превью интерфейса и открыть
echo    [13] Превью первого запуска (диалог выбора папки)
echo    [G] Flutter: сверка токенов, колонок и табов с источниками
echo    [H] Flutter: анализ и тесты экрана (нужен SDK на сборочное время; RAM под лимитом)
echo    [I] Flutter: собрать release exe окна (нужен SDK; RAM под лимитом)
echo    [J] Ассеты: иконки .ico, SVG, тема Бренд, токены Flutter
echo    [K] Бандл клиента и юр-пак: сверка и воркфлоу
echo    [L] link: супервизор канала (поднимает демон и будильник; параметры в LINK_ARGS)
echo    [F] Собрать exe и сверить состав по TOC
echo  ---------------------------------------------------------------
echo    [T] git: статус и последние коммиты
echo    [A] git: добавить всё, закоммитить, запушить
echo    [B] Остановить процессы Omnistash (сервер, Flutter-окно, сироты webview2)
echo    [C] Копия базы библиотеки (backup)
echo    [D] Открыть папку профиля
echo  ---------------------------------------------------------------
echo    [0] Выход
echo.
set "sel="
set /p "sel=Выбор: "
if not defined sel goto menu
if "%sel%"=="0" exit /b 0

:dispatch
if "%sel%"=="1" goto op_run
if "%sel%"=="2" goto op_run_logs
if "%sel%"=="3" goto op_both
if "%sel%"=="4" goto op_both_logs
if "%sel%"=="5" goto op_stashroom
if "%sel%"=="6" goto op_stashroom_logs
if "%sel%"=="7" goto op_scan
if "%sel%"=="8" goto op_sync
if "%sel%"=="9" goto op_tests
if "%sel%"=="10" goto op_tests_all
if "%sel%"=="11" goto op_syntax
if "%sel%"=="12" goto op_preview
if "%sel%"=="13" goto op_preview_first
if "%sel%"=="G" goto op_flutter_mirror
if "%sel%"=="g" goto op_flutter_mirror
if "%sel%"=="H" goto op_flutter_check
if "%sel%"=="h" goto op_flutter_check
if "%sel%"=="I" goto op_flutter_build
if "%sel%"=="i" goto op_flutter_build
if "%sel%"=="J" goto op_assets
if "%sel%"=="j" goto op_assets
if "%sel%"=="K" goto op_packs
if "%sel%"=="k" goto op_packs
if "%sel%"=="L" goto op_link_watch
if "%sel%"=="l" goto op_link_watch
if "%sel%"=="F" goto op_build_exe
if "%sel%"=="f" goto op_build_exe
if "%sel%"=="T" goto op_git_status
if "%sel%"=="t" goto op_git_status
if "%sel%"=="A" goto op_git_push
if "%sel%"=="a" goto op_git_push
if "%sel%"=="B" goto op_kill
if "%sel%"=="b" goto op_kill
if "%sel%"=="C" goto op_backup
if "%sel%"=="c" goto op_backup
if "%sel%"=="D" goto op_profile
if "%sel%"=="d" goto op_profile
if defined scripted (echo Неизвестный пункт: %~1 & exit /b 2)
goto menu

rem ---------------------------------------------------------------
rem  Запуск (модель: сервер + Flutter-окно; Stashroom - flavor-сборка [I])
rem ---------------------------------------------------------------

:op_run
call :pick_python
if not exist "ui_flutter\build\windows\x64\runner\Release\omnistash_ui.exe" (
  echo Окно не построено: сначала пункт [I] - flutter build windows --release.
  set "rc=2"
  goto after
)
echo Omnistash: сервер в фоне + Flutter-окно (окно получает адрес, ключ и пин из dev_client.env)...
rem Профиль может ещё не существовать (первый запуск): перенаправление в
rem несуществующую папку не создало бы её - сервер молча не стартовал бы.
if not exist "%LOCALAPPDATA%\Omnistash" mkdir "%LOCALAPPDATA%\Omnistash"
start "" cmd /c "%SERVER_PY% omnistash.py --dev-window > %LOCALAPPDATA%\Omnistash\server_console.log 2>&1"
echo Сервер запущен в фоне; журнал консоли: %LOCALAPPDATA%\Omnistash\server_console.log
rem Не притворяемся успехом: слушатель мог не подняться (порт занят) и окно
rem не стартовать. Ждём коротко и читаем журнал консоли.
set "LOG=%LOCALAPPDATA%\Omnistash\server_console.log"
ping -n 9 127.0.0.1 >nul
if not exist "%LOG%" (
  echo Сервер не оставил журнал: %LOG%
  set "rc=1"
  goto after
)
rem findstr не разбирает кириллицу в UTF-8-журнале (chcp 65001): строки
rem русских сообщений искали бы молчание. Читаем журнал тем же python.
%SERVER_PY% -c "import sys; d=open(sys.argv[1], encoding='utf-8', errors='replace').read(); sys.exit(0 if any(m in d for m in ('Flutter-окно не запущено', 'Сервер не поднялся', 'Traceback')) else 1)" "%LOG%"
if not errorlevel 1 (
  echo Сервер или окно не поднялись - журнал:
  type "%LOG%"
  set "rc=1"
  goto after
)
rem Успех окна подтверждает сервер: он пишет строку после spawn_window.
rem Иначе tasklist ниже нашёл бы ЧУЖОЕ окно и выдал его за наше.
%SERVER_PY% -c "import sys; d=open(sys.argv[1], encoding='utf-8', errors='replace').read(); sys.exit(0 if 'Dev-ключ выдан окну' in d else 1)" "%LOG%"
if errorlevel 1 (
  echo Сервер не подтвердил выдачу ключа окну - журнал:
  type "%LOG%"
  set "rc=1"
  goto after
)
tasklist /FI "IMAGENAME eq omnistash_ui.exe" 2>nul | "%SystemRoot%\System32\find.exe" /i "omnistash_ui.exe" >nul
if errorlevel 1 (
  echo Окно omnistash_ui.exe не запустилось - журнал:
  type "%LOG%"
  set "rc=1"
) else (
  set "rc=0"
)
echo Остановить процессы: пункт [B]
goto after

:op_run_logs
call :pick_python
echo Omnistash: сервер в этой консоли (строки журнала в stdout) + Flutter-окно... Ctrl+C остановит сервер.
set "OMNISTASH_LOG_STDOUT=1"
%SERVER_PY% omnistash.py --dev-window
set "rc=%errorlevel%"
set "OMNISTASH_LOG_STDOUT="
goto after

:op_both
call :pick_python
echo Omnistash + Stashroom: сервер в фоне, затем клиент...
if not exist "%LOCALAPPDATA%\Omnistash" mkdir "%LOCALAPPDATA%\Omnistash"
start "" cmd /c "%SERVER_PY% omnistash.py --dev-window > %LOCALAPPDATA%\Omnistash\server_console.log 2>&1"
python tools\launch_ui.py --flavor stashroom
set "rc=%errorlevel%"
goto after

:op_both_logs
call :pick_python
echo Omnistash + Stashroom с логами: сначала клиент, затем сервер в этой консоли... Ctrl+C остановит сервер.
python tools\launch_ui.py --flavor stashroom --logs
set "rc=%errorlevel%"
set "OMNISTASH_LOG_STDOUT=1"
%SERVER_PY% omnistash.py --dev-window
set "OMNISTASH_LOG_STDOUT="
goto after

:op_stashroom
echo Stashroom: клиентское окно к серверу Omnistash...
python tools\launch_ui.py --flavor stashroom
set "rc=%errorlevel%"
goto after

:op_stashroom_logs
echo Stashroom с логами в консоль...
python tools\launch_ui.py --flavor stashroom --logs
set "rc=%errorlevel%"
goto after

:op_scan
call :pick_python
echo Переиндексация без окна...
%SERVER_PY% omnistash.py --scan
set "rc=%errorlevel%"
goto after

:op_sync
call :pick_python
echo Синхронизация без окна (синк + очередь)...
%SERVER_PY% omnistash.py --sync
set "rc=%errorlevel%"
goto after

rem ---------------------------------------------------------------
rem  Проверки
rem ---------------------------------------------------------------

:op_tests
echo Тесты офлайн (сеть не нужна, параллельно по ядрам)...
python tools/run_tests.py
set "rc=%errorlevel%"
goto after

:op_tests_all
echo Тесты все: офлайн и живые на YouTube...
set "OMNISTASH_LIVE=1"
python -m unittest discover -t . -s tests
set "rc=%errorlevel%"
set "OMNISTASH_LIVE="
goto after

:op_syntax
echo Python...
python -m compileall -q app omnistash.py tests tools gateway
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
echo JavaScript...
node --check ui_src\app.js
set "rc=%errorlevel%"
if "%rc%"=="0" echo Синтаксис в порядке.
goto after

rem ---------------------------------------------------------------
rem  Интерфейс (браузерное превью канонного зеркала ui_src - до волны W6)
rem ---------------------------------------------------------------

:op_preview
echo Сборка превью и открытие в браузере...
python tools\build_preview.py --open
set "rc=%errorlevel%"
goto after

:op_preview_first
echo Сборка превью в режиме первого запуска...
python tools\build_preview.py --first --open
set "rc=%errorlevel%"
goto after

rem ---------------------------------------------------------------
rem  Flutter (волны W0-W2: стенд, экран, страж) - SDK нужен на сборочное
rem  время и пинится версией и sha256 архива (tools/flutter_pin.json);
rem  рантайм окна ничего не скачивает. Пункты G-K гоняются и без SDK: G
rem  читает ассет как текст (работает на GitHub-раннере), J и K сверяют
rem  ассеты и паки; H и I требуют локальный SDK.
rem ---------------------------------------------------------------

:op_flutter_mirror
echo Сверка Dart-ассета с реестром тем, CSS, LIST_COLS, ORDER_COLS, схемой и табами...
python tools\check_flutter_mirror.py
set "rc=%errorlevel%"
goto after

:op_flutter_check
echo Flutter: анализ и widget-тесты экрана (analyze; test по сьютам)...
where flutter >nul 2>nul
if errorlevel 1 (
  echo Flutter SDK не найден в PATH - добавьте ...\flutter\bin и повторите.
  set "rc=2"
  goto after
)
cd ui_flutter
call flutter analyze
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem Экран библиотеки разделён на группы (test/harness.dart + 6 файла): изолятор
rem живёт на весь файл и копится линейно по тестам - один файл 34 теста дал
rem 12708 MB commit (факт прогона при потолке 12288). Ряд рейтинга переложен на
rem SegmentedButton: факты probe'ов шага 4 - DropdownButton статично 8.1 GB и с
rem выбором 9.3 GB, DropdownMenu с выбором 9.0 GB, ToggleButtons с тапом 8.35 GB,
rem Radio-ряд 7.8-8.4 GB, SegmentedButton с тапами и setState 660 MB в том же
rem DialogScaffold. Наблюдённые пики групп после переложения: 306-791 MB
rem (мелкие сьюты 4096 MB, группы экрана 6144 MB) - жёсткий kill выше потолка
rem держится. Job-лимит не применился: вложенный CreateJobW отказан в песочнице
rem (факт smoke), toolhelp там же ERROR_MORE_DATA (факт dbg) - снимок читает WMI
rem через один живой воркер. Трим resident не включён - он гоняет подкачку и
rem грузит диск (сообщение человека).
python ..\tools\run_capped.py --cmd "flutter test test\widget_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\theme_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\tabs_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\video_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3 шаг 1: карточка настроек - зеркало 72 поля; choice на SegmentedButton
rem (DropdownButton дорог статикой - факт W0, здесь его нет), 15 сегментов и
rem 22 поля ввода под 4096 MB (пик прогона назван в ui_flutter/README).
python ..\tools\run_capped.py --cmd "flutter test test\settings_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3b шаг 2: карточка доступа по HTTPS - 15 проверок (14 widget + 1 pure по
rem serveCaption). Диалог согласия живёт в отдельном route: setState карточки
rem его не перестроит, поэтому галка держит своё состояние (StatefulBuilder) -
rem иначе «Принять» осталась бы disabled навсегда, согласие принялось бы молча.
rem Сводка отзыва и привязки печатается после перечитывания состояния: карточка
rem не зависает на старом списке ключей и не называет «отозван» без перечитывания.
python ..\tools\run_capped.py --cmd "flutter test test\serve_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3b шаг 3: карточка хранилищ - 16 проверок (15 widget + 1 pure по подписям
rem строки). Отвязка требует подсчёт потерь до разрушительной цели (два диалога
rem по §3.8: вход на «Отклонить»), путь пишется текстом (проводник удалён с
rem окном, §2 и §4), сводки записей печатаются после перечитывания списка -
rem карточка не зависает на старом состоянии и не молчит после записи.
python ..\tools\run_capped.py --cmd "flutter test test\storages_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3b шаг 4: карточка ffmpeg - 11 проверок (10 widget + 1 pure по подписям).
rem Скачивание идёт только по явному нажатию в оверлее (§3.7: GPL-инструмент
rem Omnistash не вшивает), ход читается из poll по канонному интервалу и
rem перечитывается таймером; вход оверлея - «Закрыть» (§3.8), остановка -
rem отдельная цель, ошибка и успех названы текстом бэкенка.
python ..\tools\run_capped.py --cmd "flutter test test\ffmpeg_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3b шаг 5: карточка аккаунтов Google и OAuth - 15 проверок (14 widget + 1 pure).
rem OAuth начинается только по явном нажатии в оверлея (не при открытии), ход
rem цикла читается oauth_status текстом сервера; куки приходят содержимым в
rem запросе (§2: окон входа нет), пустое содержимое и busy отказывают текстом
rem бэкенка; непрочитанный список назван с источником poll, сводки названы;
rem вход оверлея - «Закрыть» (§3.8).
python ..\tools\run_capped.py --cmd "flutter test test\account_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3b шаг 6: карточка метаданных с площадки - 9 проверок (8 widget + 1 pure).
rem Ход читается из poll полем refresh по канонному интервалу и перечитывается
rem таймером; право sources подписано до запроса (§4); «Остановить» видна
rem только у идущего обхода (канон hidden); отказ бэкенка (busy, синк,
rem «нечего») назван текстом ответа, сводка печатается текстом бэкенка (§8).
python ..\tools\run_capped.py --cmd "flutter test test\refresh_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem W3c шаг 1: карточка «Участники» - 16 проверок (15 widget + 1 pure).
rem Профиль читается peer_profile под правом mesh, до ответа назван канон
rem «Читаю профиль…»; статусная строка и подписи устройства - plain-текст
rem канона; подтверждение сверки, отзыва и забытия ведёт диалог с канонным
rem телом и входом на «Отклонить» (§3.8); ник пишет save_setting под
rem server_config; обе пустые ветки поиска названы отдельно (§8); остаточки
rem SAS, каталогов и wormhole названы капшонами с волной, их цели не
rem проводятся.
python ..\tools\run_capped.py --cmd "flutter test test\peers_card_test.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem Экран библиотеки разделён на группы (test/harness.dart + 6 файла): изолятор
rem живёт на весь файл и копится линейно по тестам - один файл 34 теста дал
rem 12708 MB commit (факт прогона при потолке 12288), а группа пометок с
rem dropdown рейтинга - 6265 MB при 6144 и 6496 MB в отдельном файле из трёх
rem тестов (факт прогона: spike не накопление, а стоимость диалога с
rem overlay). Поэтому группы гонятся отдельными процессами: 13 core, 7 grid,
rem 4 bulk под 6144 MB (наблюдённые пики 729-757 MB); после переложения ряда
rem рейтинга на SegmentedButton дешёвые и диалоговые группы - 3 marks, 3
rem dialogs и 4 danger тоже под 6144 (наблюдённые пики 745-756 MB), kill выше
rem потолка держится.
python ..\tools\run_capped.py --cmd "flutter test test\library_view_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\library_grid_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\library_bulk_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\library_marks_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\library_dialogs_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
python ..\tools\run_capped.py --cmd "flutter test test\library_danger_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem Шаг 4б: вид библиотеки и плитки с обложками - 21 тест (17 widget + 4 pure).
rem Первый прогон группы падал на RenderFlex overflow ряда переключателей вида
rem (Row с overflow печатает ошибку каждый кадр - факт probe'а: 8.45 GB commit,
rem тот же класс раздувания, что строка канона). Ряд переложен на Wrap (канон
rem toolbar не переносится при min-width 940 - расхождение формы названо), и
rem SegmentedButton дёшев с перестройкой: наблюдённый пик группы 768 MB под
rem 6144 (flutter_tester 214 MB).
python ..\tools\run_capped.py --cmd "flutter test test\library_tiles_test.dart" --max-mem-mb 6144
set "rc=%errorlevel%"
cd ..
goto after

:op_flutter_build
echo Flutter: сборка release exe окна (движок Skia по решению человека)...
where flutter >nul 2>nul
if errorlevel 1 (
  echo Flutter SDK не найден в PATH - добавьте ...\flutter\bin и повторите.
  set "rc=2"
  goto after
)
if not defined MPV_ROOT if not exist vendor\choreia\mpv (
  echo MPV_ROOT не задан и vendor\choreia\mpv нет: libmpv не найдётся, CMake остановится.
  set "rc=2"
  goto after
)
rem Developer Mode выключен - flutter pub get не создаёт symlink для
rem path-плагина и падает "requires symlink support". Junction делает то же
rem самое и работает без Developer Mode и без прав администратора.
set "CHOREIA_LINK=ui_flutter\windows\flutter\ephemeral\.plugin_symlinks\choreia"
rem Только reparse point (junction/symlink) снимается rmdir'ом; настоящий
rem каталог с кодом плагина не трогаем.
fsutil reparsepoint query "%CHOREIA_LINK%" >nul 2>nul
if not errorlevel 1 rmdir "%CHOREIA_LINK%" 2>nul
if not exist "%CHOREIA_LINK%" (
  if not exist "vendor\choreia" (
    echo vendor\choreia нет: плагин Choreia не связать, сборка остановится.
    set "rc=2"
    goto after
  )
  if not exist "ui_flutter\windows\flutter\ephemeral\.plugin_symlinks" mkdir "ui_flutter\windows\flutter\ephemeral\.plugin_symlinks"
  mklink /J "%CHOREIA_LINK%" "%CD%\vendor\choreia" >nul
  if errorlevel 1 (
    echo Плагин choreia не связан: junction не создан.
    echo Включите Developer Mode или создайте вручную:
    echo   mklink /J "%CHOREIA_LINK%" "%CD%\vendor\choreia"
    set "rc=2"
    goto after
  )
  echo Плагин choreia связан junction - Developer Mode не нужен.
)
cd ui_flutter
rem Сборка тоже под потолком commit: dart compile + clang на linking пикают
rem несколько ГБ; 4096 MB - наблюдённый запас на машине человека.
python ..\tools\run_capped.py --cmd "flutter build windows --release" --max-mem-mb 4096
set "rc=%errorlevel%"
if not "%rc%"=="0" (cd .. & goto after)
rem Второй продукт (W3d): Stashroom - клиентский exe в той же папке Release.
rem PRODUCT выбирает flavor CMake (stashroom.exe, иконка и ресурс версии
rem Stashroom, своя папка данных data_stashroom), -t - точку входа Dart.
set "PRODUCT=stashroom"
python ..\tools\run_capped.py --cmd "flutter build windows --release -t lib\main_stashroom.dart" --max-mem-mb 4096
set "rc=%errorlevel%"
set "PRODUCT="
cd ..
if not "%rc%"=="0" goto after
rem Окно собрано - доложить рядом с ним DLL-замыкание libmpv из MSYS2: без
rem него на машине без MSYS2 в PATH окно падает с 0xC0000135 (DLL not found).
rem pefile нужен разбору импортов; если первым в PATH стоит MSYS2 python,
rem он затеняет системный и pefile в нём нет - пробуем launcher py -3.
set "BUNDLE_PY=python"
python -c "import pefile" >nul 2>nul
if errorlevel 1 (
  py -3 -c "import pefile" >nul 2>nul
  if not errorlevel 1 set "BUNDLE_PY=py -3"
)
if "%BUNDLE_PY%"=="python" (
  python -c "import pefile" >nul 2>nul
  if errorlevel 1 echo pefile нет ни в python, ни в py -3: runtime не собрать; установите pefile в тот python, что первым в PATH.
)
%BUNDLE_PY% tools\bundle_window_runtime.py
if errorlevel 1 (
  echo Runtime окна не собран: причины названы выше.
  set "rc=2"
  goto after
)
echo Артефакты: ui_flutter\build\windows\x64\runner\Release\omnistash_ui.exe и stashroom.exe
goto after

:op_assets
echo Иконки .ico из темы Бренд, SVG-ассеты, реестр темы и токены Flutter...
python tools\make_icon.py
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\make_icon.py --check
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\build_icon_svgs.py --check
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\build_brand_theme.py --check
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\build_flutter_theme.py --check
set "rc=%errorlevel%"
goto after

:op_packs
echo Бандл клиента и юр-пак: сверка без изменений, затем воркфлоу...
python tools\build_client.py --check
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\build_legal_pack.py --check
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\check_workflows.py
set "rc=%errorlevel%"
goto after

:op_link_watch
echo link: супервизор канала — поднимает демон и будильник, если они упали...
if not defined LINK_ARGS (
  echo Не задан LINK_ARGS — пример: --id pcA --token SECRET --peer 100.64.0.9:18571
  echo Супервизор пишет результат в link_data\watch.log; отказ назван причиной.
  set "rc=2"
  goto after
)
python tools\link_watch.py once %LINK_ARGS%
set "rc=%errorlevel%"
goto after

rem ---------------------------------------------------------------
rem  Сборка exe и сверка его состава
rem ---------------------------------------------------------------

:op_build_exe
echo Сборка exe (onefile) и сверка состава по TOC...
if not exist build mkdir build
python -m PyInstaller Omnistash.spec --distpath . --workpath build --noconfirm > build\build_log.txt 2>&1
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
python tools\check_exe_contents.py
set "rc=%errorlevel%"
goto after

rem ---------------------------------------------------------------
rem  Git
rem ---------------------------------------------------------------

:op_git_status
git status -sb
echo ---------------------------------------------------------------
git log --oneline -6
set "rc=%errorlevel%"
goto after

:op_git_push
echo Текущие изменения:
git status -sb
echo.
set "msg="
set /p "msg=Сообщение коммита (пусто = отмена): "
if not defined msg goto menu
echo.
git add -A
git commit -m "%msg%"
set "rc=%errorlevel%"
if not "%rc%"=="0" goto after
git push origin main
set "rc=%errorlevel%"
goto after

rem ---------------------------------------------------------------
rem  Процессы и данные
rem ---------------------------------------------------------------

:op_kill
if not defined scripted (
  echo Останавливаются ВСЕ процессы Omnistash на машине - любой профиль и любая копия.
  set /p "ok=Остановить? [y/N] "
  if /i not "%ok%"=="y" (echo Отменено. & set "rc=1" & goto after)
)
echo Ищу процессы сервера (python с omnistash.py)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -like '*omnistash.py*' } | ForEach-Object { Write-Host ('kill сервер ' + $_.ProcessId); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo Ищу Flutter-окно (omnistash_ui.exe)...
powershell -NoProfile -Command "Get-Process -Name omnistash_ui -ErrorAction SilentlyContinue | ForEach-Object { Write-Host ('kill окно ' + $_.Id); Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }"
echo Ищу клиент Stashroom (stashroom.exe)...
powershell -NoProfile -Command "Get-Process -Name stashroom -ErrorAction SilentlyContinue | ForEach-Object { Write-Host ('kill клиент ' + $_.Id); Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }"
echo Ищу сироты webview2 (старые окна pywebview: кластер выживает после kill сервера - факт прогона, снимаем по отсутствующему родителю)...
powershell -NoProfile -Command "$ids = @(Get-CimInstance Win32_Process -Filter \"name='msedgewebview2.exe'\"); $all = @(Get-Process | ForEach-Object { $_.Id }); foreach ($w in $ids) { if ($all -notcontains $w.ParentProcessId) { Write-Host ('kill сирота webview2 ' + $w.ProcessId); Stop-Process -Id $w.ProcessId -Force -ErrorAction SilentlyContinue } }"
echo Готово.
set "rc=0"
goto after

:op_backup
echo Копия базы библиотеки...
powershell -NoProfile -Command "$s = Join-Path $env:LOCALAPPDATA 'Omnistash'; $b = Join-Path $s 'backup'; New-Item -ItemType Directory -Force -Path $b | Out-Null; $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'; $d = Join-Path $b $stamp; New-Item -ItemType Directory -Force -Path $d | Out-Null; Copy-Item (Join-Path $s 'library.db*') $d -Force; Copy-Item (Join-Path $s 'settings.json') $d -Force -ErrorAction SilentlyContinue; Write-Host ('Копия: ' + $d)"
set "rc=%errorlevel%"
goto after

:op_profile
echo Папка профиля: %LOCALAPPDATA%\Omnistash
if exist "%LOCALAPPDATA%\Omnistash" (explorer "%LOCALAPPDATA%\Omnistash") else (echo Профиля ещё нет - запустите приложение)
set "rc=0"
goto after

rem ---------------------------------------------------------------
rem  Возврат в меню
rem ---------------------------------------------------------------

:pick_python
rem python из MSYS2 (clang64\bin) затеняет системный: у него нет зависимостей
rem проекта, и сервер падает на import yt_dlp. Предпочитаем тот python, что
rem видит зависимости; если это launcher py -3 - называем замену вслух.
set "SERVER_PY=python"
python -c "import yt_dlp" >nul 2>nul
if not errorlevel 1 goto :eof
py -3 -c "import yt_dlp" >nul 2>nul
if not errorlevel 1 (
  set "SERVER_PY=py -3"
  echo python в PATH не видит зависимости проекта - запускаю через py -3.
)
goto :eof

:after
if defined scripted exit /b %rc%
echo.
echo Код возврата: %rc%
pause
goto menu
