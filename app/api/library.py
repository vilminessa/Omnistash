"""Домен library: библиотека: список, карточка, метки и папки.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует LibraryMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import os

from .. import repo
from ..util import chunked


class LibraryMixin:
    """Библиотека: список, карточка, метки и папки."""

    def _list_kwargs(self, request: dict) -> dict:
        """Аргументы repo.list_videos из запроса окна - один разбор на список
        и серверный резолв группы (collection_edit add_group): группа видит
        ровно те строки, что нарисованы в окне."""
        config = self._current_settings()
        return {
            "scope": request.get("scope") or {"type": "pool"},
            "status": request.get("status") or None,
            "query": request.get("query") or "",
            "rating_min": request.get("rating_min") or None,
            "order": request.get("order") or None,
            "tag": request.get("tag") or "",
            "platform": request.get("platform") or "",
            "exclude_adult": bool(request.get("exclude_adult")),
            # E0: настройка «Показывать аудио» выключена - общий список только
            # для видео; явный фильтр окна «только аудио/видео» важнее настройки
            # (ветвление в repo.list_videos).
            "media_kind": (str(request.get("media_kind") or "") or None),
            "exclude_audio": not bool(config.get("show_audio", True)),
            "person_ids": request.get("person_ids") or None,
            "person_mode": str(request.get("person_mode") or "any"),
            "offset": int(request.get("offset") or 0),
            "limit": min(int(request.get("limit") or 200), 500),
        }

    def list_videos(self, request=None) -> dict:
        """Страница таблицы библиотеки (виртуализация на стороне окна)."""
        request = request or {}
        try:
            return repo.list_videos(self.db.conn, **self._list_kwargs(request))
        except Exception as exc:  # noqa: BLE001 - окно должно увидеть ошибку
            self._log(f"Ошибка списка: {exc}")
            return {"total": 0, "rows": [], "error": str(exc)}

    def get_video(self, video_id) -> dict | None:
        """Карточка видео: колонки + файлы + плейлисты + raw_json."""
        try:
            return repo.video_detail(self.db.conn, int(video_id))
        except (TypeError, ValueError):
            return None

    def tags_popular(self, request=None) -> dict:
        """Теги площадки счётчиками - чипсы фильтра (PH3, вкладка 18+)."""
        request = request or {}
        try:
            limit = min(int(request.get("limit") or 40), 200)
            platform = str(request.get("platform") or "").strip()
            tags = repo.tags_popular(self.db.conn, platform or None,
                                     limit=limit)
        except Exception as exc:  # noqa: BLE001 - окно должно увидеть ошибку
            return {"ok": False, "error": str(exc), "tags": []}
        return {"ok": True, "tags": tags}

    def duplicates(self) -> dict:
        """Группы видео с несколькими живыми копиями (полный список)."""
        groups = repo.find_duplicates(self.db.conn)
        return {"groups": groups, "count": len(groups),
                "files": sum(g["copies"] for g in groups)}

    def collection_create(self, request=None) -> dict:
        """Создать папку; имя - из запроса окна."""
        request = request or {}
        try:
            cid = repo.collection_create(self.db.conn,
                                         request.get("name"))
        except ValueError as exc:
            return {"error": str(exc)}
        self._log(f"Коллекция создана: {request.get('name')!r}")
        return {"ok": True, "id": cid}

    def collection_rename(self, request=None) -> dict:
        request = request or {}
        try:
            cid = int(request.get("id") or 0)
        except (TypeError, ValueError):
            return {"error": "Некорректный id коллекции: нужно целое число"}
        try:
            repo.collection_rename(self.db.conn, cid, request.get("name"))
        except ValueError as exc:
            return {"error": str(exc)}
        return {"ok": True}

    def collection_delete(self, request=None) -> dict:
        """Удалить папку: строки видео остаются, уходят только связи."""
        request = request or {}
        try:
            cid = int(request.get("id") or 0)
        except (TypeError, ValueError):
            return {"error": "Некорректный id коллекции: нужно целое число"}
        if not cid:
            return {"error": "Не указана коллекция"}
        row = self.db.conn.execute("SELECT name FROM collections WHERE id=?",
                                   (cid,)).fetchone()
        repo.collection_delete(self.db.conn, cid)
        self._log(f"Коллекция удалена: {(row['name'] if row else cid)!r} "
                  "(строки видео нетронуты)")
        return {"ok": True}

    def _existing_video_ids(self, ids: list[int]) -> list[int]:
        """Только строки, которые ещё в индексе, в исходном порядке.

        Группа могла устареть между разрешением и записью связи: удалённая
        строка не должна ни ронять вставку (FK collection_items.video_id ->
        videos.id), ни считаться связью в сводке.
        """
        ordered: list[int] = []
        seen: set[int] = set()
        for value in ids:
            if value not in seen:
                seen.add(value)
                ordered.append(value)
        present: list[int] = []
        for chunk in chunked(ordered):
            marks = ",".join("?" * len(chunk))
            found = {int(row["id"]) for row in self.db.conn.execute(
                f"SELECT id FROM videos WHERE id IN ({marks})", chunk)}
            present.extend(value for value in chunk if value in found)
        return present

    def collection_edit(self, request=None) -> dict:
        """Добавить/убрать строки: {id, add: [видео], remove: [видео]}.

        add_group: {level: artist|album, artist, album} - группа вместо
        списка: её id разрешает СЕРВЕР (repo.group_ids) по контексту списка
        `list` (scope и фильтры окна), потому что загруженная страница может
        быть уже группы. Ответ называет group_total - сколько строк было в
        группе на момент разрешения; повтор идемпотентен (added=0 - связи
        уже стоят). Пропавшие строки не считаются (_existing_video_ids).
        """
        request = request or {}
        try:
            cid = int(request.get("id") or 0)
            add = [int(i) for i in (request.get("add") or [])]
            remove = [int(i) for i in (request.get("remove") or [])]
        except (TypeError, ValueError):
            return {"error": "Некорректный id коллекции или список видео: "
                             "нужны целые числа"}
        if not cid:
            return {"error": "Не указана коллекция"}
        group = request.get("add_group")
        group_total = None
        if group is not None:
            if not isinstance(group, dict):
                return {"error": "add_group: нужна группа "
                                 "{level, artist, album}"}
            list_request = request.get("list")
            if not isinstance(list_request, dict):
                return {"error": "add_group: нужен контекст списка list "
                                 "(scope и фильтры окна)"}
            try:
                resolved = repo.group_ids(self.db.conn, group=group,
                                          **self._list_kwargs(list_request))
            except (TypeError, ValueError) as exc:
                return {"error": f"Группа не разрешена: {exc}"}
            add.extend(resolved["ids"])
            group_total = resolved["total"]
        add = self._existing_video_ids(add)
        added = repo.collection_add(self.db.conn, cid, add) if add else 0
        removed = repo.collection_remove(self.db.conn, cid, remove) \
            if remove else 0
        result = {"ok": True, "added": added, "removed": removed}
        if group_total is not None:
            result["group_total"] = group_total
        return result

    def _video_file(self, video_id: int) -> tuple:
        """(путь к файлу дорожки, причина отказа). Путь - строго из индекса.

        E0: аудио-строка открывается тем же путём - её файл записан той же
        строкой files(kind='video'): `kind` описывает роль файла, а тип
        дорожки - на videos.media_kind. Подсказки читаются по типу строки:
        «аудио не скачано» честнее для аудио-строки, чем «видео не скачано».
        """
        kind_row = self.db.conn.execute(
            "SELECT media_kind FROM videos WHERE id=?", (video_id,)).fetchone()
        media = repo.media_label(kind_row["media_kind"] if kind_row else None)
        row = self.db.conn.execute(
            """SELECT path FROM files
                WHERE video_id=? AND kind='video' AND missing=0
                ORDER BY id LIMIT 1""", (video_id,)).fetchone()
        if not row:
            known = self.db.conn.execute(
                "SELECT COUNT(*) n FROM files WHERE video_id=? AND kind='video'",
                (video_id,)).fetchone()["n"]
            return None, ("файл пропал с диска - переиндексируйте"
                          if known else f"{media} не скачано")
        if not os.path.exists(row["path"]):
            return None, "файл пропал с диска - переиндексируйте"
        return row["path"], None
