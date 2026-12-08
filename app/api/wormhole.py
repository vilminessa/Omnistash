"""Домен wormhole: разовая передача по коду (B1).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует WormholeMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import legal as legal_mod
from .. import wormhole as wormhole_mod
from ..paths import profile_dir


class WormholeMixin:
    """Разовая передача по коду (B1)."""

    def wormhole_status(self, request=None) -> dict:
        """Установлен ли wormhole; busy - идёт установка/передача."""
        return {**wormhole_mod.status(), "busy": self._wormhole_busy}

    def _wormhole_run(self, name: str, work) -> dict:
        """Запустить wormhole-действие фоном (одно за раз)."""
        if self._wormhole_busy:
            return {"error": "Передача или установка уже идёт"}
        if not wormhole_mod.installed():
            return {"error": "wormhole не установлен - кнопка "
                             "«Установить» в разделе разовой передачи"}
        self._wormhole_busy = True

        def runner():
            try:
                work()
            finally:
                self._wormhole_busy = False

        threading.Thread(target=runner, name=f"omnistash-{name}",
                         daemon=True).start()
        return {"ok": True, "started": True}

    def wormhole_setup(self, request=None) -> dict:
        """Поставить wormhole в изолированный venv (фоном, один раз)."""
        if self._wormhole_busy:
            return {"error": "Передача или установка уже идёт"}
        if wormhole_mod.installed():
            return {"ok": True, "installed": True}
        self._wormhole_busy = True

        def runner():
            try:
                wormhole_mod.setup(log=self._log)
            finally:
                self._wormhole_busy = False

        threading.Thread(target=runner, name="omnistash-wormhole-setup",
                         daemon=True).start()
        return {"ok": True, "started": True}

    def wormhole_send(self, request=None) -> dict:
        """Отправить файл по коду: код и ход печатаются в журнал."""
        request = request or {}
        path = str(request.get("path") or "").strip()
        if not path:
            return {"error": "Укажите путь к файлу"}
        # LEG-3: первая передача файлу другому лицу - предупреждение
        # о правах (одноразово; фиксируется человеком через legal_accept).
        if not legal_mod.state()["first_send_accepted"]:
            return {"need_confirm": "Вы передаёте файл ДРУГОМУ ЛИЦУ - "
                    "убедитесь, что имеете права на этот файл. "
                    "Продолжить?"}

        def work():
            def on_code(code: str) -> None:
                self._log(f"wormhole: КОД ДЛЯ СОБЕСЕДНИКА: {code}")
            wormhole_mod.send(path, log=self._log, on_code=on_code)

        return self._wormhole_run("wormhole-send", work)

    def wormhole_receive(self, request=None) -> dict:
        """Принять файл по коду в папку загрузок (или указанную)."""
        request = request or {}
        code = str(request.get("code") or "").strip()
        if not code:
            return {"error": "Код не указан"}
        dest = str(request.get("dest") or "").strip() \
            or str(self._current_settings().get("dest_dir")
                   or profile_dir())
        return self._wormhole_run(
            "wormhole-receive",
            lambda: wormhole_mod.receive(code, dest, log=self._log))
