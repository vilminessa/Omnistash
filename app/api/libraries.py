"""Домен libraries: медиатеки - сохранённые фильтры над библиотекой (Б3/Б6).

Медиатека не копирует строки: она хранит спецификацию фильтра
(app/library_filters.py) и открывается как scope списка библиотеки
({"type": "library", "id": N}, app/repo.py:list_videos). Методы - тонкие
делегаты repo: отказы возвращаются текстом ({"error": ...}), как у
коллекций, а не исключением через HTTP.
"""

from __future__ import annotations

from .. import repo


class LibrariesMixin:
    """Медиатеки: список, превью фильтра и CRUD."""

    def libraries_list(self, request=None) -> dict:
        """Медиатеки со счётчиками - вкладки и узлы дерева."""
        return {"ok": True, "libraries": repo.libraries_list(self.db.conn)}

    def library_preview(self, request=None) -> dict:
        """Редактор фильтра: сводка и образцы до сохранения медиатеки."""
        request = request or {}
        try:
            preview = repo.library_preview(self.db.conn, request.get("filter"))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, **preview}

    def library_create(self, request=None) -> dict:
        """Создать медиатеку: {name, preset, filter}."""
        request = request or {}
        try:
            library_id = repo.library_create(
                self.db.conn, request.get("name"),
                request.get("preset"), request.get("filter"))
        except ValueError as exc:
            return {"error": str(exc)}
        self._log(f"Медиатека создана: {request.get('name')!r} "
                  f"(id {library_id})")
        self._touch()
        return {"ok": True, "id": library_id}

    def library_edit(self, request=None) -> dict:
        """Изменить медиатеку: {id, ...только присланные поля}.

        Поля: name, preset, filter, sort, position. Отсутствие поля значит
        «не менять»; явный sort=null очищает сохранённую сортировку.
        """
        request = request or {}
        fields = {key: request[key] for key in
                  ("name", "preset", "filter", "sort", "position")
                  if key in request}
        try:
            repo.library_edit(self.db.conn, request.get("id"), **fields)
        except ValueError as exc:
            return {"error": str(exc)}
        self._touch()
        return {"ok": True}

    def library_delete(self, request=None) -> dict:
        """Удалить медиатеку; confirm=true обязателен (строки видео целы)."""
        request = request or {}
        if not request.get("confirm"):
            return {"error": "Нужно явное подтверждение удаления медиатеки"}
        try:
            removed = repo.library_delete(self.db.conn, request.get("id"))
        except ValueError as exc:
            return {"error": str(exc)}
        if not removed:
            return {"error": "Медиатека не найдена"}
        self._log(f"Медиатека удалена: id {request.get('id')} "
                  "(строки видео нетронуты)")
        self._touch()
        return {"ok": True}
