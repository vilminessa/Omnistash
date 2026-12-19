"""Домен ffmpeg: установка ffmpeg по кнопке.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует FfmpegMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import downloader as downloader_mod
from .. import ffmpeg_installer as ffmpeg_mod


class FfmpegMixin:
    """Установка ffmpeg по кнопке."""

    def ffmpeg_start(self, request=None) -> dict:
        """Скачать ffmpeg. Только по явному нажатию пользователя."""
        found = downloader_mod.find_ffmpeg()
        if found:
            # Уже есть (наш, из PATH или у Synfronia) - качать незачем.
            with self._lock:
                self._ffmpeg.update(running=False, phase="found", error=None)
            return {"ok": True, "already": True, "path": found}
        with self._lock:
            if self._ffmpeg.get("running"):
                return {"error": "Установка ffmpeg уже идёт"}
            self._ffmpeg.update(running=True, phase="start", pct=0, error=None)
            self._ffmpeg_stop.clear()
            self._claim_heavy("ffmpeg")
            self._status = "Скачиваем ffmpeg…"
        thread = threading.Thread(target=self._ffmpeg_worker, daemon=True,
                                  name="omnistash-ffmpeg")
        self._ffmpeg_thread = thread
        thread.start()
        return {"ok": True}

    def ffmpeg_stop(self) -> dict:
        """Отменить идущую установку (частичные файлы убирает воркер)."""
        with self._lock:
            running = bool(self._ffmpeg.get("running"))
        if not running:
            return {"ok": False}
        self._ffmpeg_stop.set()
        self._log("Остановка установки ffmpeg запрошена")
        return {"ok": True}

    def _ffmpeg_worker(self) -> None:
        def progress(phase: str, pct: float) -> None:
            with self._lock:
                self._ffmpeg.update(phase=phase, pct=int(pct))

        # Итог применяется в finally: любой исход гасит running и отпускает
        # «занято» одним захватом (новый старт не вклинится между ними).
        patch: dict = {"phase": "error", "error": "установка прервана"}
        note = ""
        try:
            path = ffmpeg_mod.install(progress=progress, log=self._log,
                                      stop=self._ffmpeg_stop)
        except ffmpeg_mod.InstallCancelled:
            patch = {"phase": "cancelled", "pct": 0, "error": None}
            note = "Установка ffmpeg отменена"
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            patch = {"phase": "error", "error": str(exc)}
            note = f"ffmpeg не установлен: {exc}"
        else:
            patch = {"phase": "done", "pct": 100, "error": None}
            note = f"ffmpeg готов: {path}"
        finally:
            with self._lock:
                self._ffmpeg.update(running=False, **patch)
                self._release_heavy("ffmpeg")
                self._status = "Готово"
            self._log(note)
