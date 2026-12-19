"""Домен storage: хранилища: реестр, перенос корней и доступность.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует StorageMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import os
import threading

from .. import settings
from .. import storages as storages_mod


class StorageMixin:
    """Хранилища: реестр, перенос корней и доступность."""

    def storages_list(self) -> dict:
        """Список хранилищ + выбранное по умолчанию."""
        return {
            "storages": storages_mod.all_storages(self.db.conn,
                                                  include_detached=True),
            "default_storage_id": self._current_settings().get(
                "default_storage_id") or "",
        }

    def storage_add(self, request=None) -> dict:
        """Добавить папку-хранилище (путь приходит из системного диалога)."""
        request = request or {}
        path = str(request.get("path") or "").strip()
        if not path:
            return {"error": "Не выбрана папка"}
        label = str(request.get("label") or "").strip() or None
        result = storages_mod.add(self.db.conn, path, label=label)
        if isinstance(result, dict) and (result.get("error") or result.get("hint")):
            # error - «папка не найдена»; hint - «уже есть»/«я эту папку
            # знаю»: плодить дубль нельзя, решение за окном.
            return result
        storage = result
        try:
            storages_mod.refresh_availability(self.db.conn, [storage["id"]])
        except Exception:  # noqa: BLE001 - не смог проверить не мешает добавлению
            pass
        self._make_default_if_unset(storage["id"])
        self._touch()
        self._log(f"Хранилище добавлено: {storage['label']} ({storage['path']})")
        return {"ok": True, "storage": storages_mod.get(self.db.conn, storage["id"]),
                "default_storage_id": self._current_settings().get(
                    "default_storage_id")}

    def storage_set_path(self, request=None) -> dict:
        """Переезд корня: новый путь вместо старого, файлы перепривязываются."""
        request = request or {}
        result = storages_mod.set_path(self.db.conn, str(request.get("id") or ""),
                                       str(request.get("path") or ""))
        if isinstance(result, dict) and result.get("error"):
            return result
        self._touch()
        self._log(f"Хранилище переехало: {result['old_path']} -> "
                  f"{result['new_path']} (файлов {result['files']}, "
                  f"найдено на месте {result['present']})")
        return result

    def storage_preview_detach(self, request=None) -> dict:
        """Сколько будет забыто - для диалога подтверждения."""
        return storages_mod.preview_detach(self.db.conn,
                                           str((request or {}).get("id") or ""))

    def storage_detach(self, request=None) -> dict:
        """Отвязать папку: keep_trace=1 оставить след для быстрого возврата."""
        request = request or {}
        keep = bool(request.get("keep_trace", True))
        result = storages_mod.detach(self.db.conn,
                                     str(request.get("id") or ""),
                                     keep_trace=keep)
        if isinstance(result, dict) and result.get("error"):
            return result
        self._touch()
        self._log("Хранилище отвязано: {} (забыто файлов {}, удалено локальных {}, "
                  "отмечено detached {}, след {})".format(
                      result["label"], result["files_removed"],
                      result["local_deleted"], result["detached"],
                      "остался" if result["kept_trace"] else "нет"))
        return result

    def storage_forget(self, request=None) -> dict:
        """Убрать след отвязанной папки совсем."""
        result = storages_mod.forget(self.db.conn,
                                     str((request or {}).get("id") or ""))
        if isinstance(result, dict) and result.get("error"):
            return result
        self._touch()
        self._log(f"След хранилища удалён: {result['label']}")
        return result

    def storage_restore(self, request=None) -> dict:
        """Вернуть отвязанную папку (файлы вернёт следующий скан)."""
        result = storages_mod.restore(self.db.conn,
                                      str((request or {}).get("id") or ""))
        if isinstance(result, dict) and result.get("error"):
            return result
        self._touch()
        self._log(f"Хранилище возвращено: {result['storage']['label']} - "
                  "запустите переиндексацию, чтобы вернуть файлы")
        return result

    def storage_enable(self, request=None) -> dict:
        """Временно выключить/включить сканирование хранилища."""
        request = request or {}
        result = storages_mod.set_enabled(self.db.conn,
                                          str(request.get("id") or ""),
                                          bool(request.get("enabled", True)))
        if isinstance(result, dict) and result.get("error"):
            return result
        self._touch()
        return result

    def storage_set_default(self, request=None) -> dict:
        """Глобальное хранилище, предвыбранное при загрузке."""
        storage_id = str((request or {}).get("id") or "")
        if storage_id:
            storage = storages_mod.get(self.db.conn, storage_id)
            if not storage or storage["status"] != "active":
                return {"error": "Хранилище не найдено или отвязано"}
        settings.set_value("default_storage_id", storage_id)
        with self._lock:
            self._settings_rev += 1
            self._settings_cache.clear()
        settings.reload_if_changed(self._settings_cache)
        self._log("Хранилище по умолчанию: "
                  + (storage["label"] if storage_id else "снято"))
        return {"ok": True, "default_storage_id": storage_id}

    def storage_check(self) -> dict:
        """Перепроверить доступность всех хранилищ (в фоне: сеть виснет)."""
        with self._lock:
            if getattr(self, "_storage_checking", False):
                return {"ok": True, "busy": True}
            self._storage_checking = True

        def work():
            try:
                state = storages_mod.refresh_availability(self.db.conn)
                self._log("Проверка хранилищ: доступно {available} из "
                          "{checked}".format(**state))
            except Exception as exc:  # noqa: BLE001
                self._log(f"Проверка хранилищ не удалась: {exc}")
            finally:
                with self._lock:
                    self._storage_checking = False
                self._touch()

        thread = threading.Thread(target=work, name="omnistash-probe",
                                  daemon=True)
        self._check_thread = thread
        thread.start()
        return {"ok": True}

    def _make_default_if_unset(self, storage_id: str) -> None:
        """Первое хранилище само становится выбранным по умолчанию."""
        config = self._current_settings()
        if config.get("default_storage_id"):
            return
        settings.set_value("default_storage_id", storage_id)
        with self._lock:
            self._settings_rev += 1
            self._settings_cache.clear()
        settings.reload_if_changed(self._settings_cache)

    def _touch(self) -> None:
        """Сразу пересчитать агрегаты: состояние изменилось руками."""
        with self._lock:
            self._heavy_at = 0.0

    def _video_ids(self, request) -> tuple[list[int] | None, str | None]:
        """(id-шники, ошибка). Отдельно, а не «dict = ошибка»: успешный
        результат здесь тоже dict, и путать их нельзя."""
        try:
            ids = [int(v) for v in (request or {}).get("video_ids") or []]
        except (TypeError, ValueError):
            return None, "Не выбраны видео для переноса"
        if not ids:
            return None, "Не выбраны видео для переноса"
        return ids, None

    def _storage_or_error(self, storage_id) -> tuple[dict | None, str | None]:
        storage = storages_mod.get(self.db.conn, str(storage_id or ""))
        if not storage:
            return None, "Хранилище-получатель не найдено"
        if storage["status"] != "active":
            return None, "Хранилище-получатель отвязано"
        if not os.path.isdir(storage["path"]):
            return None, f"Носитель не подключён: {storage['label']}"
        return storage, None
