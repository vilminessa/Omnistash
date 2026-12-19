"""Домен transfer: перенос между хранилищами и переупаковка.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует TransferMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import migrate as migrate_mod
from .. import repack as repack_mod
from ..util import human_size


class TransferMixin:
    """Перенос между хранилищами и переупаковка."""

    def migrate_preview(self, request=None) -> dict:
        """Превью: сколько пойдёт, что конфликтует, чего уже нет."""
        ids, error = self._video_ids(request)
        if error:
            return {"error": error}
        target, error = self._storage_or_error(
            (request or {}).get("target_storage_id"))
        if error:
            return {"error": error}
        plan = migrate_mod.plan_move(self.db.conn, ids, target)
        if plan.get("error"):
            return plan
        return {"ok": True, "count": plan["count"], "bytes": plan["bytes"],
                "conflicts": plan["conflicts"][:50],
                "conflict_total": len(plan["conflicts"]),
                "already": len(plan["already"]),
                "missing": plan["missing"][:50],
                "missing_total": len(plan["missing"]),
                "same_storage": plan["same_storage"],
                "target": plan["target"]}

    def migrate_start(self, request=None) -> dict:
        """Начать перенос: план пересчитывается на месте старта."""
        request = request or {}
        ids, error = self._video_ids(request)
        if error:
            return {"error": error}
        target, error = self._storage_or_error(request.get("target_storage_id"))
        if error:
            return {"error": error}
        # Атомарный захват: проверка «идёт?» и флаг - под одним замком,
        # иначе два одновременных старта оба проходят проверку и запускают
        # два воркера на одних файлах. План считается уже под захватом
        # (running=True - резерв), при отказе резерв снимается.
        with self._lock:
            if self._migrate.get("running"):
                return {"error": "Перенос уже идёт"}
            self._migrate_stop.clear()
            self._migrate["running"] = True
        try:
            plan = migrate_mod.plan_move(self.db.conn, ids, target)
        except BaseException:
            with self._lock:
                self._migrate["running"] = False
            raise
        if plan.get("error"):
            with self._lock:
                self._migrate["running"] = False
            return plan
        if not plan["files"]:
            with self._lock:
                self._migrate["running"] = False
            hint = "всё уже лежит в целевом хранилище"
            if plan["conflicts"]:
                hint = f"конфликтов имён: {len(plan['conflicts'])}"
            elif plan["missing"]:
                hint = f"файлов не найдено: {len(plan['missing'])}"
            return {"error": "Нечего переносить: " + hint}

        with self._lock:
            self._migrate.update(
                running=True, done=0, total=plan["count"], bytes_done=0,
                bytes_total=plan["bytes"], current="", summary=None, errors=[])
            self._claim_heavy("migrate")
            self._status = f"Перенос {plan['count']} файл(ов)"
            thread = threading.Thread(target=self._migrate_worker,
                                      args=(plan, target), daemon=True,
                                      name="omnistash-migrate")
            self._migrate_thread = thread
        self._log(f"Перенос в «{target['label']}»: {plan['count']} файл(ов), "
                  f"{human_size(plan['bytes'])}, конфликтов {len(plan['conflicts'])}")
        thread.start()
        return {"ok": True, "count": plan["count"], "bytes": plan["bytes"],
                "conflict_total": len(plan["conflicts"])}

    def migrate_stop(self) -> dict:
        """Прервать перенос: скопированное остаётся, источник цел."""
        with self._lock:
            running = self._migrate.get("running")
        if not running:
            return {"ok": False}
        self._migrate_stop.set()
        self._log("Перенос прерван пользователем")
        return {"ok": True}

    @staticmethod
    def _repack_selection(request) -> dict:
        """Что переупаковываем: явные строки, иначе текущую область."""
        request = request or {}
        try:
            ids = [int(v) for v in request.get("ids") or []]
        except (TypeError, ValueError):
            ids = []
        if ids:
            return {"ids": ids}
        scope = request.get("scope")
        if isinstance(scope, dict) and scope.get("type"):
            return {"scope": scope}
        return {"scope": {"type": "pool"}}

    def repack_preview(self, request=None) -> dict:
        """Превью: сколько переименуется, что конфликтует, что нельзя."""
        template = self._current_settings().get("output_template") or ""
        plan = repack_mod.plan_repack(self.db.conn,
                                      self._repack_selection(request), template)
        if plan.get("error"):
            return plan
        limit = repack_mod.DISPLAY_LIMIT
        return {"ok": True, "template": plan["template"],
                "selected": plan["selected"], "count": plan["count"],
                "rename": plan["rename"][:limit],
                "rename_total": plan["rename_total"],
                "unchanged": plan["unchanged"],
                "conflicts": plan["conflicts"][:limit],
                "conflict_total": len(plan["conflicts"]),
                "no_meta": plan["no_meta"][:limit],
                "no_meta_total": len(plan["no_meta"]),
                "bytes": plan["bytes"]}

    def repack_start(self, request=None) -> dict:
        """Начать переупаковку: план пересчитывается на старте."""
        template = self._current_settings().get("output_template") or ""
        # Атомарный захват (как у переноса): проверка «идёт?» и флаг под
        # одним замком; план - уже под резервом running=True.
        with self._lock:
            if self._repack.get("running"):
                return {"error": "Переупаковка уже идёт"}
            self._repack_stop.clear()
            self._repack["running"] = True
        try:
            plan = repack_mod.plan_repack(self.db.conn,
                                          self._repack_selection(request),
                                          template)
        except BaseException:
            with self._lock:
                self._repack["running"] = False
            raise
        if plan.get("error"):
            with self._lock:
                self._repack["running"] = False
            return plan
        if not plan["count"]:
            with self._lock:
                self._repack["running"] = False
            return {"error": "Нечего переупаковывать: всё уже по шаблону "
                             f"(без изменений: {plan['unchanged']})"}

        with self._lock:
            self._repack.update(
                running=True, done=0,
                total=sum(1 + len(i["aux"]) for i in plan["items"]),
                current="", summary=None, error=None, errors=[])
            self._claim_heavy("repack")
            self._status = f"Переупаковка {plan['count']} файл(ов)"
            thread = threading.Thread(target=self._repack_worker,
                                      args=(plan,), daemon=True,
                                      name="omnistash-repack")
            self._repack_thread = thread
        self._log(f"Переупаковка: {plan['count']} к переименованию, "
                  f"конфликтов {len(plan['conflicts'])}, "
                  f"без метаданных {len(plan['no_meta'])}")
        thread.start()
        return {"ok": True, "count": plan["count"],
                "conflict_total": len(plan["conflicts"]),
                "no_meta_total": len(plan["no_meta"])}

    def repack_stop(self) -> dict:
        """Прервать: уже переименованное остаётся, строки везде валидны."""
        with self._lock:
            running = self._repack.get("running")
        if not running:
            return {"ok": False}
        self._repack_stop.set()
        self._log("Переупаковка остановлена пользователем")
        return {"ok": True}

    def _finish_repack(self, summary: str, errors: list[str]) -> None:
        with self._lock:
            self._repack.update(running=False, summary=summary,
                                current="", errors=errors)
            self._release_heavy("repack")
            self._status = "Готово"
            self._heavy_at = 0.0
