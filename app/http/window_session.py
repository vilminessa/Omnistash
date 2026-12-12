"""Продуктовый запуск окна: слушатель -> сессионный ключ -> файл -> окно.

Ярлык установленной копии запускает `Omnistash.exe --window`. Сервер
поднимает loopback-слушатель тем же профилем, что и обычный запуск, выдаёт
окну сессионный ключ из того же реестра токенов, что обслуживает клиентов,
пишет `%LOCALAPPDATA%\\Omnistash\\window_client.json` и запускает
`omnistash_ui.exe`. Окно читает файл при старте (ui_flutter/lib/main.dart):
токен не идёт ни в argv, ни в журнал.

Почему файл в профиле пользователя: установщик кладёт программу в
`%ProgramData%\\Omnistash` (нужен админ), а ярлык запускается от имени
вошедшего человека (`[Run] runasoriginaluser`). `%LOCALAPPDATA%` уже
принадлежит этой учётной записи Windows - файл с ключом живёт там, а не в
общем каталоге программы.

Ключ - сессионный: при выходе окна сервер отзывает его и удаляет файл.
Повторный запуск снимает прежние ключи окна перед выдачей нового, поэтому
реестр не копит записи молча.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from pathlib import Path

from .. import paths
from .devlaunch import ENV_KEYS as DEV_ENV_KEYS, exit_reason
from .pair import Pairing
from .tokens import TokenStore, TokenStoreError

# Метка ключа окна в реестре токенов: по ней снимаются прежние сессии.
WINDOW_LABEL = "omnistash-ui (window)"
# Права окна сервера: операторский пресет - всё, кроме нативного desktop
# (SCOPE_PRESETS в app/http/pair.py).
WINDOW_PRESET = "operator"
SESSION_FILE = paths.WINDOW_CLIENT_FILE
SESSION_KEYS = ("url", "token", "cert_sha256")
UI_NAME = "omnistash_ui.exe"

# Сколько ждать после Popen, прежде чем считать окно живым: загрузчик
# Windows отказывает (нет DLL) до входа в main - это видно сразу.
SPAWN_SETTLE_SECONDS = 0.5


def session_path() -> Path:
    """Файл подключения окна в профиле пользователя."""
    return paths.window_client_path()


def revoke_window_keys(tokens: TokenStore) -> int:
    """Снять ключи прежних сессий окна. Возвращает число снятых: вызывающий
    код называет «снято 0», а не молчит."""
    removed = 0
    for record in tokens.list():
        if record.get("label") == WINDOW_LABEL:
            if tokens.revoke(str(record.get("id") or "")):
                removed += 1
    return removed


def issue_key(tokens: TokenStore, pairing: Pairing,
              addr: str = "127.0.0.1") -> dict:
    """Выдать окну сессионный ключ: код привязки показывается и сразу
    принимается в одном процессе сервера (как dev-запуск, но метка
    продуктовая). Отказ реестра назван причиной."""
    try:
        revoked = revoke_window_keys(tokens)
        shown = pairing.begin(WINDOW_PRESET, 3.0, "digits")
        result = pairing.consume(shown["code"], addr, WINDOW_LABEL)
    except TokenStoreError as exc:
        return {"ok": False, "error": str(exc), "code": "tokens",
                "window_revoked_prev": 0}
    result["window_revoked_prev"] = revoked
    return result


def revoke_key(tokens: TokenStore, value: str) -> bool:
    """Отозвать выданный окну ключ по значению (id ищется в реестре)."""
    try:
        token = tokens.verify(value)
        return bool(token and tokens.revoke(token.id))
    except TokenStoreError:
        return False


def write_session(path: Path, url: str, token: str, pin: str) -> None:
    """window_client.json: адрес, ключ и пин окна.

    Токен лежит открытым текстом: Flutter-окно не умеет DPAPI. Защита -
    расположение (профиль учётной записи Windows), короткая жизнь и отзыв
    ключа при выходе. Запись атомарная: окно видит либо старый файл целиком,
    либо новый, никогда половину.
    """
    payload = {"url": str(url), "token": str(token),
               "cert_sha256": str(pin)}
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(
        f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        try:
            # На Windows chmod меняет только бит «только чтение»; права на
            # профиль даёт сама учётная запись %LOCALAPPDATA%. На POSIX это
            # 0600 - для тестов и не-Windows запуска.
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def read_session(path: Path) -> dict[str, str]:
    """Прочитать файл подключения. Нет файла, битый JSON или пустые поля -
    пустой результат: вызывающий код называет отказ сам, молчания нет."""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for key in SESSION_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    return out


def clear_session(path: Path) -> bool:
    """Удалить файл подключения. True - файла нет или он удалён; False -
    удалить не удалось (вызывающий код называет это в журнале)."""
    try:
        path.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def ui_exe() -> Path:
    """omnistash_ui.exe: рядом с сервером в установленной копии, иначе -
    собранное окно из репозитория (dev-запуск)."""
    installed = paths.base_dir() / UI_NAME
    if installed.is_file():
        return installed
    return (Path(__file__).resolve().parents[2] / "ui_flutter" / "build" /
            "windows" / "x64" / "runner" / "Release" / UI_NAME)


def spawn_window(exe: Path | None = None, logs: bool = False) -> dict:
    """Запустить окно без адреса и ключа в argv: оно само читает файл
    подключения из профиля. Возвращает живой процесс для ожидания выхода."""
    target = Path(exe) if exe else ui_exe()
    if not target.is_file():
        return {"ok": False,
                "error": f"Flutter-окно не построено ({target.name}): соберите "
                         "пункт [I] (debug.bat [I]: flutter build windows --release)"}
    # Dev-переменные окна не передаются: файл сессии - единственный источник
    # этого запуска, и старое окружение не перекроет только что выданный ключ
    # (main.dart читает env dev-пути первым - это его право).
    child_env = {key: value for key, value in os.environ.items()
                 if key not in DEV_ENV_KEYS}
    try:
        proc = subprocess.Popen(
            [str(target)], env=child_env,
            stdout=None if logs else subprocess.DEVNULL,
            stderr=None if logs else subprocess.DEVNULL)
    except OSError as exc:
        return {"ok": False,
                "error": f"Flutter-окно не запущено ({target.name}): {exc}"}
    # Popen успешен и при падении загрузчика: процесс создан, но выходит ещё
    # до main. Короткая проверка отделяет «окно живёт» от «процесс был и умер».
    time.sleep(SPAWN_SETTLE_SECONDS)
    code = proc.poll()
    if code is not None:
        return {"ok": False, "exe": str(target),
                "error": f"Flutter-окно ({target.name}) завершилось сразу "
                         f"после запуска: {exit_reason(code)}",
                "exit_code": int(code)}
    return {"ok": True, "exe": str(target),
            "pid": getattr(proc, "pid", None), "proc": proc}


def wait_window(proc) -> int:
    """Дождаться закрытия окна. Возвращает код выхода процесса."""
    return int(proc.wait())


def stop_window(proc, timeout: float = 5.0) -> None:
    """Остановить окно, если оно ещё живёт (Ctrl+C или сбой сервера):
    окно без сервера осталось бы висеть с мёртвым подключением."""
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
    except Exception:  # noqa: BLE001 - остановка уже после сбоя
        try:
            proc.kill()
        except Exception:  # noqa: BLE001 - процесс уже мог выйти
            pass


def _message_box(text: str) -> None:
    """Нативное окно с отказом (Windows): у ярлыка нет консоли, и print
    человек не увидит."""
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text, "Omnistash", 0x10)


def show_refusal(text: str, native: bool | None = None) -> bool:
    """Показать отказ человеку, когда консоли нет (ярлык).

    True - показано нативное окно. На не-Windows и при сбое нативного окна
    возвращает False: вызывающий код уже напечатал текст в stderr/журнал.
    """
    use_native = os.name == "nt" if native is None else native
    if not use_native:
        return False
    try:
        _message_box(text)
    except Exception:  # noqa: BLE001 - отказ уже назван в журнале
        return False
    return True


def listener_refusal(port, reason) -> str:
    """Отказ окну, когда слушатель не поднялся: порт назван, смена порта
    предложена - не молчание."""
    detail = str(reason or "").strip() or "причина не названа слушателем"
    lowered = detail.lower()
    occupied = any(mark in lowered for mark in (
        "10048", "10013", "address already in use", "errno 98", "занят"))
    head = (f"порт {port} занят другим процессом" if occupied
            else f"слушатель не поднялся на порту {port}")
    return (f"Окно не запущено: {head} ({detail}). Смените порт: настройка "
            "serve_port («Порт HTTP-сервера клиента») или остановите "
            "программу, которая его держит.")
