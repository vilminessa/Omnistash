"""Домен scan: переиндексация хранилищ.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует ScanMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading
import time
import traceback

from .. import indexer
from .. import repo
from .. import storages as storages_mod


class ScanMixin:
    """Переиндексация хранилищ."""

    def start_scan(self) -> dict:
        """Запустить скан всех хранилищ в фоне (кнопка «Переиндексировать»)."""
        roots = [row for row in storages_mod.all_storages(self.db.conn)
                 if row.get("enabled", 1)]
        if not roots:
            return {"error": "Сначала добавьте папку-хранилище в настройках"}
        config = self._current_settings()
        with self._lock:
            if self._scan and self._scan.get("running"):
                return {"error": "Переиндексация уже идёт"}
            self._stop_scan.clear()
            self._scan = {"running": True, "done": 0, "total": 0, "path": ""}
            self._claim_heavy("scan")
            self._status = "Переиндексация…"
        self._log(f"Переиндексация: хранилищ {len(roots)}")
        thread = threading.Thread(target=self._scan_worker,
                                  args=(roots, bool(config.get("compute_hash", True))),
                                  name="omnistash-scan", daemon=True)
        self._scan_thread = thread
        thread.start()
        return {"ok": True}

    def stop_scan(self) -> dict:
        """Попросить скан остановиться: закончит текущий файл и выйдет."""
        if self._scan_thread and self._scan_thread.is_alive():
            self._stop_scan.set()
            self._log("Переиндексация остановлена пользователем")
            return {"ok": True}
        return {"ok": False}

    def _scan_worker(self, roots: list[dict], compute_hash: bool) -> None:
        try:
            run_id = repo.start_run(self.db.conn, "scan")
            current = self._current_settings()
            keep_sidecar = bool(current.get("keep_sidecar", True))
            sidecar_mode = str(current.get("sidecar_mode") or "files")
            # Сначала доступность: недоступный носитель не должен получить
            # отметки «пропало» за все свои файлы.
            try:
                storages_mod.refresh_availability(
                    self.db.conn, [r["id"] for r in roots if r.get("id")])
            except Exception as exc:  # noqa: BLE001
                self._log(f"Проверка хранилищ не удалась: {exc}")
            started = time.time()

            def progress(done: int, total: int, path: str) -> None:
                with self._lock:
                    self._scan = {"running": True, "done": done, "total": total,
                                  "path": path}
                    self._status = f"Переиндексация {done}/{total}"

            try:
                report = indexer.scan(roots, self.db, progress=progress,
                                      stop=self._stop_scan,
                                      compute_hash=compute_hash,
                                      keep_sidecar=keep_sidecar,
                                      sidecar_mode=sidecar_mode)
            except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
                self._log("Переиндексация упала: " + str(exc))
                self._log(traceback.format_exc(limit=3))
                with self._lock:
                    self._scan = {"running": False, "summary": f"Ошибка: {exc}"}
                    self._status = "Ошибка переиндексации"
                    self._release_heavy("scan")
                try:
                    repo.finish_run(self.db.conn, run_id, {"error": str(exc)})
                except Exception:  # noqa: BLE001
                    pass
                return

            stats = {k: v for k, v in report.items()
                     if k not in ("roots", "errors", "stopped",
                                  "dup_details", "move_details")}
            stats["duration_s"] = report["duration_s"]
            repo.finish_run(self.db.conn, run_id, stats)
            for line in report["roots"]:
                if line.get("state") == "unavailable":
                    self._log(f"Корень недоступен: {line['path']}")
            for err in report["errors"][:5]:
                self._log("Скан: " + err)
            if len(report["errors"]) > 5:
                self._log(f"…и ещё ошибок: {len(report['errors']) - 5}")

            parts = [f"скан {report['scanned']} файлов"]
            if report["bound_sidecar"] or report["bound_id"] or report["bound_title"]:
                parts.append("опознано "
                             f"{report['bound_sidecar'] + report['bound_id'] + report['bound_title']}")
            if report["added"]:
                parts.append(f"новых {report['added']}")
            if report["rebound"]:
                parts.append(f"переехало {report['rebound']}")
            if report.get("sidecars"):
                parts.append(f"дописано сайдкаров {report['sidecars']}")
            if report.get("duplicates"):
                parts.append(f"копий найдено {report['duplicates']}")
            if report.get("possible_moves"):
                parts.append(f"похоже на переезд {report['possible_moves']}")
            if report["missing"]:
                parts.append(f"пропало {report['missing']}")
            if report["errors"]:
                parts.append(f"ошибок {len(report['errors'])}")
            if report["stopped"]:
                summary = "Остановлено: " + ", ".join(parts)
            else:
                summary = "Готово: " + ", ".join(parts)

            with self._lock:
                self._scan = {
                    "running": False, "done": report["scanned"],
                    "total": report["scanned"], "summary": summary,
                    # Детали для раздела «Дубликаты»: копии и вероятные переезды,
                    # найденные только что (список групп дублей тянется отдельно).
                    "duplicates": report.get("dup_details") or [],
                    "possible_moves": report.get("move_details") or [],
                    "dup_count": report.get("duplicates") or 0,
                    "move_count": report.get("possible_moves") or 0,
                }
                self._release_heavy("scan")
                self._status = "Готово" if not report["stopped"] else "Остановлено"
                self._heavy_at = 0.0
            self._log(summary + f" ({report['duration_s']} c)")
        except Exception as exc:  # noqa: BLE001 - хвост не должен молча умереть
            self._log("Переиндексация упала: " + str(exc))
            with self._lock:
                # Резерв снимается, только если он ещё наш: новый скан не
                # мог стартовать, пока running=True.
                if self._scan is not None and self._scan.get("running"):
                    self._scan.update(running=False, summary=f"Ошибка: {exc}")
                    self._status = "Ошибка переиндексации"
                    self._release_heavy("scan")
