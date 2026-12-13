"""Лаунчер Flutter-окна из консоли (без подъёма сервера).

Модель от 09.11.2026: `omnistash.py` - сервер (всё в одном), окно программы -
Flutter `omnistash_ui.exe`, Stashroom - второй клиент `stashroom.exe`
(flavor-сборка, волна W3d; нет exe - пункт называет причину и код 2).

    python tools/launch_ui.py                    # окно к живому серверу
    python tools/launch_ui.py --logs             # stdout/stderr окна в консоль
    python tools/launch_ui.py --flavor stashroom # клиент Stashroom

Адрес, ключ и пин читаются из dev_client.env профиля, который пишет
`omnistash.py --dev-window` (debug.bat [1]). Файла нет - сервер не запущен:
отказ назван, окно не «запустилось пустым».
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.http import devlaunch  # noqa: E402

STASHROOM_EXE = (ROOT / "ui_flutter" / "build" / "windows" / "x64" / "runner"
                 / "Release" / "stashroom.exe")


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
    logs = "--logs" in argv
    flavor = "omni"
    if "--flavor" in argv:
        try:
            flavor = argv[argv.index("--flavor") + 1]
        except IndexError:
            print("--flavor без значения: право omni или stashroom",
                  file=sys.stderr)
            return 2
    if flavor == "stashroom":
        # Клиент Stashroom (W3d): тот же dev-профиль сервера, но свой exe -
        # flavor-сборка пункта [I] (PRODUCT=stashroom, -t main_stashroom.dart).
        if STASHROOM_EXE.is_file():
            env = devlaunch.read_env(devlaunch.env_path())
            if not env:
                print("Сервер не запущен: dev_client.env не найден - "
                      "сначала omnistash.py --dev-window (debug.bat [1])",
                      file=sys.stderr)
                return 2
            missing = [key for key in devlaunch.ENV_KEYS if key not in env]
            if missing:
                print("dev_client.env неполный: не прочитаны ключи "
                      + ", ".join(missing) + " - перепусти omnistash.py --dev-window",
                      file=sys.stderr)
                return 2
            result = devlaunch.spawn_window(env, logs=logs, exe=STASHROOM_EXE)
            if not result["ok"]:
                print(result["error"], file=sys.stderr)
                return 2
            print(f"Stashroom запущен: {result['exe']}")
            return 0
        print("Stashroom.exe не построен: собери пункт [I] (debug.bat [I]) - "
              "flavor-сборка с PRODUCT=stashroom и точкой входа "
              "lib/main_stashroom.dart", file=sys.stderr)
        return 2
    if flavor != "omni":
        print(f"неизвестный flavor окна: {flavor} (право omni или stashroom)",
              file=sys.stderr)
        return 2
    env = devlaunch.read_env(devlaunch.env_path())
    if not env:
        print("Сервер не запущен: dev_client.env не найден в папке профиля - "
              "сначала omnistash.py --dev-window (debug.bat [1])",
              file=sys.stderr)
        return 2
    missing = [key for key in devlaunch.ENV_KEYS if key not in env]
    if missing:
        print("dev_client.env неполный: не прочитаны ключи "
              + ", ".join(missing) + " - перепусти omnistash.py --dev-window",
              file=sys.stderr)
        return 2
    result = devlaunch.spawn_window(env, logs=logs)
    if not result["ok"]:
        print(result["error"], file=sys.stderr)
        return 2
    print(f"Omnistash-окно запущено: {result['exe']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
