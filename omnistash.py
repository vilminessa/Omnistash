"""Omnistash - загрузка, синхронизация и организация YouTube-архивов.

Точка входа сервера (модель как в Jellyfin - «всё в одном», решение человека
от 09.11.2026): поднимает профиль (%LOCALAPPDATA%\\Omnistash), открывает базу
библиотеки и фоновые воркеры. Программное окно - Flutter `omnistash_ui.exe`
(docs/FLUTTER-TRANSITION.md), старое pywebview-окно больше не запускается;
Stashroom - клиентское приложение к этому серверу (волна W3).

HTTPS-слушатель поднимается только при включённом serve_enabled
(доступ по HTTPS - согласие человека), права решает токен со скоупами
(docs/SERVER-CLIENT.md §2, §4).

Запуск из исходников:
    python omnistash.py                # сервер без окна (журнал - в файле)
    python omnistash.py --window       # продуктовый путь ярлыка: сервер +
                                       # Flutter-окно; адрес, ключ и пин окно
                                       # читает из профиля, сервер ждёт его
                                       # закрытия
    python omnistash.py --dev-window   # сервер + Flutter-окно на loopback
                                       # (debug.bat [1]; ключ окну выдаётся
                                       # в этом же процессе, токен в консоль
                                       # не печатается)
    python omnistash.py --serve        # тот же сервер: сводка состояния
                                       # доступа в терминал (для планировщика)
    python omnistash.py --scan         # переиндексация без окна (для watchdog)
    python omnistash.py --sync         # синхронизация + очередь, без окна
                                       # (для планировщика Windows)
"""

from __future__ import annotations

import sys


def main() -> int:
    if "--scan" in sys.argv:
        # Головной запуск для watchdog/планировщика: индекс без интерфейса.
        from app.indexer import headless_scan
        return headless_scan()

    if "--sync" in sys.argv:
        # Тот же сценарий, но для источников: синк и доедание очереди.
        from app.gui import headless_sync
        return headless_sync()

    if "--window" in sys.argv:
        # Ярлык установленной копии: слушатель на loopback, сессионный ключ
        # окну через файл профиля, ожидание закрытия окна (app/gui.py run).
        from app.gui import run
        return run(window=True)

    if "--dev-window" in sys.argv:
        # Согласие, которое человек печатает в консоли: слушатель на loopback
        # и dev-ключ Flutter-окну (app/http/devlaunch.py).
        from app.gui import run
        return run(dev_window=True)

    if "--serve" in sys.argv:
        # SV-C S1: тот же процесс сервера, слушатель поднимает serve_enabled
        # (согласие). Флаг добавляет сводку состояния в терминал: планировщик
        # видит «поднят/не поднят» с причиной, а не молчание.
        from app.gui import run
        return run(serve=True)

    # Головной сервер: база, воркеры, фоновый журнал; окно - Flutter отдельно.
    from app.gui import run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
