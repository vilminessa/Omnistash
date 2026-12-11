"""Dev-запуск окна Flutter поверх сервера (решение человека от 09.11.2026).

Модель как в Jellyfin: `omnistash.py` - сервер (всё в одном: база, очереди,
HTTPS-фасад), окно программы - Flutter `omnistash_ui.exe`, Stashroom -
клиентский exe (волна W3, не построен: пункт консоли называет причину).
Старое pywebview-окно больше не запускается; `ui_src` остаётся каноническим
зеркалом для mirror-стража и страницей браузерного клиента (docs/SERVER-CLIENT.md).

docs/SERVER-CLIENT.md §5: якорь доверия клиента - одноразовый код привязки S6,
который показывает окно сервера. Окна нет, поэтому dev-запуск делает
begin/consume в одном процессе сервера: право человека названо явно
`--dev-window` (флаг печатает человек в консоли), слушатель поднимается
только на loopback (наружу ничего не уходит, `bind.resolve` loopback не
требует согласия наружу), ключ пишется с меткой `DEV_LABEL` и предыдущие
dev-ключи снимаются перед выдачей (лимит реестра не копится молча).

Значение токена не печатается в консоль: оно лежит в `dev_client.env` в
папке профиля (тот же класс защиты, что реестр ключей - профиль пользователя),
и лаунчер передаёт его окну через окружение.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from ..google_auth import decrypt, encrypt
from ..paths import profile_dir
from .pair import Pairing
from .tokens import TokenStore, TokenStoreError

DEV_LABEL = "omnistash-ui (dev console)"
# Права окна сервера: операторский пресет - всё, кроме нативного desktop
# (SCOPE_PRESETS в app/http/pair.py: «оператор: всё, кроме нативного окна»).
DEV_PRESET = "operator"
ENV_FILE = "dev_client.env"
UI_EXE = (Path(__file__).resolve().parents[2] / "ui_flutter" / "build" /
          "windows" / "x64" / "runner" / "Release" / "omnistash_ui.exe")

# Переменные, читает ui_flutter/lib/main.dart: _apiFromEnv.
ENV_KEYS = ("OMNISTASH_API_URL", "OMNISTASH_API_TOKEN",
            "OMNISTASH_API_CERT_SHA256")

# Сколько ждать после Popen, прежде чем считать окно живым. Загрузчик Windows
# отказывает (нет DLL) до входа в main - это видно сразу; живое окно за это
# время не успевает даже показаться, поэтому проверка ничего не задерживает.
SPAWN_SETTLE_SECONDS = 0.5

# Типовые коды отказа загрузчика/рантайма Windows. Код возврата приходит
# знаковым (Python на Windows) или беззнаковым - нормализуем маской 32 бита.
EXIT_REASONS = {
    0xC0000135: ("STATUS_DLL_NOT_FOUND",
                 "не найдена DLL: обычно нет Visual C++ Redistributable или "
                 "рядом с exe нет зависимостей сборки Flutter"),
    0xC0000142: ("STATUS_DLL_INIT_FAILED",
                 "DLL не инициализировалась: несовместимая версия "
                 "зависимостей (часто другой Visual C++ Redistributable)"),
    0xC000007B: ("STATUS_INVALID_IMAGE_FORMAT",
                 "не та разрядность (32/64) или битая DLL"),
    0xC0000139: ("STATUS_ENTRYPOINT_NOT_FOUND",
                 "точка входа не найдена: DLL старше/новее, чем ждёт exe"),
    0xC0000005: ("STATUS_ACCESS_VIOLATION",
                 "нарушение доступа: окно упало при старте"),
    0xC0000409: ("STATUS_STACK_BUFFER_OVERRUN",
                 "аварийное завершение (fail-fast) при старте"),
}


def exit_reason(code: int) -> str:
    """Код выхода процесса -> «0xC0000135 (STATUS_DLL_NOT_FOUND) - причина»."""
    unsigned = int(code) & 0xFFFFFFFF
    name, reason = EXIT_REASONS.get(
        unsigned, ("", "окно завершилось сразу после запуска"))
    label = f"0x{unsigned:08X}" + (f" ({name})" if name else "")
    return f"{label} - {reason}"


def env_path() -> Path:
    return profile_dir() / ENV_FILE


def revoke_dev_keys(tokens: TokenStore) -> int:
    """Снять предыдущие dev-ключи той же метки. Возвращает число снятых:
    «снято 0» называется вызывающим кодом, а не молчанием."""
    removed = 0
    for record in tokens.list():
        if record.get("label") == DEV_LABEL:
            if tokens.revoke(str(record.get("id") or "")):
                removed += 1
    return removed


def issue_key(tokens: TokenStore, pairing: Pairing, addr: str = "127.0.0.1") -> dict:
    """Показать и сразу consume одноразовый код в одном процессе.

    Тот же Pairing, что обслуживает клиентов наружу: код одноразовый,
    попытки перебора считаются, отказ называется подписью consume
    («лимит ключей», «код не принят») - здесь addr loopback: свой компьютер.
    """
    try:
        revoked = revoke_dev_keys(tokens)
        shown = pairing.begin(DEV_PRESET, 3.0, "digits")
        result = pairing.consume(shown["code"], addr, DEV_LABEL)
    except TokenStoreError as exc:
        # Битый реестр называется причиной и кодом, как отказ для клиента
        # наружу: «ключа нет» без причины - молчание о праве.
        return {"ok": False, "error": str(exc), "code": "tokens",
                "dev_revoked_prev": 0}
    result["dev_revoked_prev"] = revoked
    return result

def write_env(path: Path, url: str, token: str, pin: str) -> None:
    """dev_client.env: ключ=значение по строке, зашифровано DPAPI.

    Значение токена лежит на диске не открытым текстом (та же защита, что у
    реестра ключей: ключ - Windows-учётка). В консоль оно не идёт ни на
    одном шаге (факт: print его не печатает ни одной строкой).
    """
    values = dict(zip(ENV_KEYS, (url, token, pin)))
    text = "\n".join(f"{key}={value}" for key, value in values.items()) + "\n"
    path.write_bytes(encrypt(text.encode("utf-8")))


def read_env(path: Path) -> dict[str, str]:
    """Чтение env-файла лаунчером: пустое значение или отсутствие файла -
    названный отказ вызывающего кода («сервер не запущен: --dev-window»),
    молчания нет.

    Файл читается как DPAPI-блок; старый открытый текст (файл прежних
    версий) тоже принимается - иначе обновление программы оставило бы окно
    без ключа до ручного повторного --dev-window.
    """
    if not path.is_file():
        return {}
    data = path.read_bytes()
    try:
        text = decrypt(data).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        text = data.decode("utf-8", errors="replace")
    out: dict[str, str] = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() in ENV_KEYS and value.strip():
            out[key.strip()] = value.strip()
    return out


def spawn_window(env: dict[str, str], logs: bool = False,
                 exe: Path | None = None) -> dict:
    """Запуск Flutter-окна сервера с env-передачей (решение человека
    09.11.2026: окно программы - Flutter exe, не pywebview).

    Бинарь не построен -> причина названа (debug.bat [I]), окно не
    «запустилось пустым». `logs` - stdout/stderr окна видны в консоли
    лаунчера (режим «с логами»), иначе DEVNULL. `exe` - другой бинарь
    (Stashroom появится на волне W3; пока его нет - пункт называет причину).
    """
    target = Path(exe) if exe else UI_EXE
    if not target.is_file():
        return {"ok": False,
                "error": f"Flutter-окно не построено ({target.name}): собери "
                         "пункт [I] (debug.bat [I]: flutter build windows --release)"}
    child_env = dict(os.environ, **env)
    try:
        proc = subprocess.Popen([str(target)], env=child_env,
                                stdout=None if logs else subprocess.DEVNULL,
                                stderr=None if logs else subprocess.DEVNULL)
    except OSError as exc:
        # Сам запуск отказал (нет прав, битый exe): причина названа, а не
        # всплывает исключением в общий «сервер не поднялся».
        return {"ok": False,
                "error": f"Flutter-окно не запущено ({target.name}): {exc}"}
    # Popen успешен и при падении загрузчика: процесс уже создан, но выходит
    # с 0xC0000135 ещё до main. Короткая проверка отделяет «окно живёт» от
    # «процесс был и умер»; иначе dev-запуск рапортовал успех, а окна нет.
    time.sleep(SPAWN_SETTLE_SECONDS)
    code = proc.poll()
    if code is not None:
        return {"ok": False, "exe": str(target),
                "error": f"Flutter-окно ({target.name}) завершилось сразу "
                         f"после запуска: {exit_reason(code)}",
                "exit_code": int(code)}
    return {"ok": True, "exe": str(target),
            "pid": getattr(proc, "pid", None)}
