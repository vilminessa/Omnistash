"""Домен queue_sync: очередь загрузки, синхронизация источников и расписание.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует QueueSyncMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import repo
from .. import sources


class QueueSyncMixin:
    """Очередь загрузки, синхронизация источников и расписание."""

    def _scheduled_scan(self) -> bool:
        """Задача таймера: переиндексация. False = «занято, повтор позже»."""
        with self._lock:
            if self._busy:
                return False
        return not (self.start_scan() or {}).get("error")

    def _scheduled_sync(self) -> bool:
        """Задача таймера: синхронизация источников."""
        with self._lock:
            if self._busy:
                return False
        return not (self.sync_start() or {}).get("error")

    def queue_start(self) -> dict:
        """Запустить качалку: берёт queued по порядку, ставит downloaded."""
        with self._lock:
            self._heavy_at = 0.0
        return self.dl.start()

    def queue_stop(self) -> dict:
        """Остановить: текущая закачка вернётся в очередь, файл останется."""
        result = self.dl.stop()
        with self._lock:
            self._heavy_at = 0.0
        return result

    def queue_retry(self, request=None) -> dict:
        """Упавшие снова в очередь (и сразу запускаем, если стояли).

        request.attempt_chain=True - «попробовать другую дорогу» (M13):
        для этого прогона забываем выигравшую дорогу площадки, поэтому
        цепочка дорог выкачки проходит список заново, а не повторяет прежний
        способ (ничего не меняет в сети пользователя - обход DPI не трогается).
        """
        attempt_chain = bool((request or {}).get("attempt_chain"))
        result = self.dl.retry_failed(attempt_chain=attempt_chain)
        with self._lock:
            self._heavy_at = 0.0
        if result.get("retried"):
            self.dl.start()
        return result

    def sync_start(self, request=None) -> dict:
        """Актуализация: снапшот источников -> diff -> запись, а по
        умолчанию сразу и второй этап - метаданные видео вне источников.

        request:
          source_id - синк одного источника (без второго этапа);
          meta_after - выполнять ли второй этап (по умолчанию True:
            любая «синхронизация всё» - полная актуализация; так же
            ведут себя таймер расписания и --sync под планировщик).
        """
        request = request or {}
        source_id = request.get("source_id")
        meta_after = bool(request.get("meta_after", True)) and not source_id
        with self._lock:
            if self._sync.get("running"):
                return {"error": "Синхронизация уже идёт"}
            if self._refresh.get("running"):
                return {"error": "Идёт обновление метаданных - дождитесь"}
            if self._add.get("phase") in ("fetching", "committing"):
                return {"error": "Сначала закончите добавление источника"}
            if self._scan and self._scan.get("running"):
                return {"error": "Дождитесь переиндексации"}
            sources_list = [s for s in repo.sources(self.db.conn)
                            if s.get("url") and s.get("kind") in
                            ("uploads", "remote", "mix", "tag")]
            if source_id:
                try:
                    wanted = int(source_id)
                except (TypeError, ValueError):
                    wanted = -1
                sources_list = [s for s in sources_list
                                if s.get("id") == wanted]
            if not sources_list:
                return {"error": "Источник не найден" if source_id
                        else "Нет источников для синхронизации"}
            config = dict(self._current_settings())
            self._sync_stop.clear()
            self._refresh_stop.clear()
            self._sync = {"running": True, "index": 0,
                          "total": len(sources_list), "current": None,
                          "fetch": None, "stage": None, "results": [],
                          "new_ids": [], "new_total": 0, "queued": 0,
                          "error": None,
                          # Этап 2 «метаданные»: виден на этой же вкладке.
                          "meta_active": False, "meta": None}
            self._claim_heavy("sync")
            self._status = f"Синхронизация 0/{len(sources_list)}"
        self._log(f"Синхронизация: источников {len(sources_list)}"
                  + ("" if meta_after else " (только наполнение)"))
        thread = threading.Thread(target=self._sync_worker,
                                  args=(sources_list, config, meta_after),
                                  name="omnistash-sync", daemon=True)
        self._sync_thread = thread
        thread.start()
        return {"ok": True, "sources": len(sources_list),
                "meta_after": meta_after}

    def sync_stop(self) -> dict:
        """Остановить между источниками, между чанками и на этапе 2
        (БД не пострадает): гасим и второй этап, если он уже идёт."""
        if self._sync.get("running"):
            self._sync_stop.set()
            if self._sync.get("meta_active"):
                self._refresh_stop.set()
            self._log("Синхронизация остановлена пользователем")
            return {"ok": True}
        return {"ok": False}

    def sync_queue_new(self, request=None) -> dict:
        """«Поставить новые в очередь» после синка в частичном/ручном режиме."""
        request = request or {}
        with self._lock:
            ids = list(self._sync.get("new_ids") or [])
        if not ids:
            return {"queued": 0, "error": "Новых для загрузки нет"}
        return self.enqueue({"ids": ids,
                             "storage_id": request.get("storage_id")})

    def _sync_worker(self, sources_list: list[dict], config: dict,
                     meta_after: bool = False) -> None:
        conn = self.db.conn
        stop = self._sync_stop
        new_ids: list[int] = []
        queued_total = 0
        try:
            for index, source in enumerate(sources_list, start=1):
                if stop.is_set():
                    break
                title = source.get("title") or source.get("remote_id") or "?"
                with self._lock:
                    self._sync.update(
                        index=index, current=title, fetch={"got": 0, "total": 0},
                        stage=None)
                    self._status = (f"Синхронизация {index}/{len(sources_list)}"
                                    f" · {title}")

                entry = {"title": title, "kind": source.get("kind_label"),
                         "mode": source.get("sync_mode"), "new": 0,
                         "known": 0, "removed": 0, "queued": 0, "error": None}
                try:
                    snapshot = sources.fetch_snapshot(
                        source["url"], settings=config, stop=stop,
                        # Куки аккаунта источника: «не бот» проходится
                        # от имени привязанной учётки.
                        account_id=source.get("account_id"),
                        on_progress=lambda got, want: self._sync_fetch(got, want))
                except sources.Aborted:
                    break
                except Exception as exc:  # noqa: BLE001 - сбой одной площадки не валит синк
                    entry["error"] = str(exc)
                    self._log(f"Синк {title}: {exc}")
                    with self._lock:
                        self._sync["results"].append(entry)
                    continue

                plan = repo.plan_diff(conn, snapshot)

                def on_stage(name, state, current, total):
                    if stop.is_set():
                        raise sources.Aborted()
                    with self._lock:
                        self._sync["stage"] = {"id": name, "state": state,
                                               "current": current, "total": total}

                try:
                    stats = repo.commit_plan(conn, snapshot, plan,
                                             on_stage=on_stage)
                except sources.Aborted:
                    break
                except Exception as exc:  # noqa: BLE001
                    entry["error"] = str(exc)
                    self._log(f"Синк {title}: запись не удалась - {exc}")
                    with self._lock:
                        self._sync["results"].append(entry)
                    continue

                # Новые строки: их id пригодятся для кнопки «в очередь».
                for item in plan["new_videos"]:
                    vid = repo.video_id_by_key(conn, item["key"])
                    if vid:
                        new_ids.append(vid)
                entry.update(new=stats["new_videos"],
                             known=stats["known_videos"],
                             removed=stats.get("removed") or 0)
                if source.get("sync_mode") == "full" and stats["playlist_id"]:
                    # «Полная»: в очередь встаёт выбранное источником
                    # хранилище (playlists.storage_id), а не глобальное -
                    # выбор делал пользователь при добавлении.
                    entry["queued"] = repo.enqueue_playlist(
                        conn, stats["playlist_id"],
                        storage_id=source.get("storage_id"))
                    queued_total += entry["queued"]

                with self._lock:
                    self._sync["results"].append(entry)
                    self._sync["new_total"] = len(new_ids)
                    self._heavy_at = 0.0
                if stats["new_videos"] or stats.get("removed"):
                    self._log(f"{title}: новых {stats['new_videos']}, "
                              f"убрано {stats.get('removed') or 0}")

            # Этап 2 «метаданные»: записи источников только что освежил
            # первый этап - дальше видео ВНЕ источников (единичные), чтобы
            # не дублировать сотни запросов по уже свежим записам.
            if meta_after and not stop.is_set():
                self._sync_meta_stage(conn)
        except Exception as exc:  # noqa: BLE001 - воркер не должен молча умереть
            self._log(f"Синхронизация упала: {exc}")
            with self._lock:
                self._sync["error"] = str(exc)
        finally:
            done = len(self._sync.get("results") or [])
            stopped = stop.is_set()
            with self._lock:
                self._sync.update(running=False, current=None, fetch=None,
                                  stage=None,
                                  new_ids=new_ids[:5000],
                                  new_total=len(new_ids),
                                  queued=queued_total)
                self._release_heavy("sync")
                self._status = "Синхронизация завершена" if not stopped \
                    else "Синхронизация остановлена"
                self._heavy_at = 0.0
            self._log(("Остановлено" if stopped else "Готово") +
                      f": источников {done}/{len(sources_list)}")
            if queued_total and not stopped:
                # «Полная» обязана доехать до качалки сама - и в окне, и в
                # --sync под планировщик, иначе режим ничего не качает.
                self._log(f"Очередь после синка: {queued_total}, запускаю")
                self.dl.start()

    def _sync_meta_stage(self, conn) -> None:
        """Этап 2 актуализации: метаданные видео вне источников.

        Идёт в том же потоке (sync.running остаётся True - этап виден на
        вкладке), но со своим состоянием refresh (кнопка «Остановить» в
        списке библиотеки тоже гасит его).
        """
        if self._sync_stop.is_set():
            return
        rows = [dict(r) for r in conn.execute(
            """SELECT id, remote_id, platform, webpage_url FROM videos
                WHERE platform <> 'local'
                  AND id NOT IN (SELECT video_id FROM playlist_items)
                ORDER BY id""")]
        if not rows:
            return
        with self._lock:
            if self._sync_stop.is_set():
                return          # остановили на границе этапов
            self._refresh = {"running": True, "done": 0, "total": len(rows),
                             "current": "", "errors": 0, "summary": None}
            self._sync["meta_active"] = True
            self._sync["meta"] = {"done": 0, "total": len(rows),
                                  "current": "", "errors": 0}
        self._log(f"Актуализация: этап 2 - метаданные {len(rows)} видео "
                  "вне источников")
        try:
            self._refresh_worker(rows, final=False)
        finally:
            with self._lock:
                self._sync["meta_active"] = False

    def _sync_fetch(self, got: int, total: int) -> None:
        with self._lock:
            self._sync["fetch"] = {"got": got, "total": total}
