"""Домен add: добавление источника: фазы A-D и очередь загрузки.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует AddMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import google_auth
from .. import legal as legal_mod
from .. import metadata
from .. import platforms as platforms_mod
from .. import repo
from .. import sources
from .. import storages as storages_mod
from ..db import SYNC_MODES


class AddMixin:
    """Добавление источника: фазы A-D и очередь загрузки."""

    def _stages(self, state: str = "wait") -> list[dict]:
        return [{"id": sid, "title": title, "state": state,
                 "current": 0, "total": 0} for sid, title in self.STAGES]

    def add_start(self, request=None) -> dict:
        """Фаза A: снять снапшот с площадки и посчитать план (БД не трогаем).

        auto=True - карточка каталога: одиночное видео добавляется без
        диалога «Добавить источник» (план из одной записи ничего не решает),
        поэтому фаза confirm не показывается и запись идёт сразу. Для
        плейлиста/канала auto игнорируется: там план надо показать.
        Одиночное видео в режиме «Частичная» трактуется как «Полная» -
        пикер на один элемент это просто лишний экран.
        """
        request = request or {}
        url = str(request.get("url") or "").strip()
        if not url:
            return {"error": "Вставьте ссылку на плейлист, канал, тег или видео"}
        # Хост сверяется с реестром площадок ДО сети: classify_url без
        # совпадения исторически считает ссылку YouTube, и чужой адрес
        # уходил бы в yt-dlp «как youtube». Аудио-площадки (soundcloud/
        # bandcamp) в реестре ещё не значится - их хост знает metadata.
        host = metadata.url_host(url)
        if host and not platforms_mod.by_host(host) \
                and not metadata.audio_host_of(url):
            return {"error": f"Площадка ссылки не поддерживается: {host}",
                    "kind": "unsupported"}
        auto = bool(request.get("auto"))
        config = self._current_settings()
        mode = request.get("mode") or config.get("default_sync_mode") or "partial"
        if mode not in SYNC_MODES:
            mode = "partial"
        # Куда качать этот источник: выбор пользователя, а не фоновое
        # решение - валидируем сразу, чтобы не узнать об ошибке при загрузке.
        storage_id = str(request.get("storage_id") or "").strip() or None
        if storage_id:
            _storage, error = self._storage_or_error(storage_id)
            if error:
                return {"error": error}
        # Чьи куки использовать: аккаунт привязывается к источнику.
        account_id = str(request.get("account_id") or "").strip() or None
        if account_id and not any(item["id"] == account_id
                                  for item in google_auth.load_registry()):
            return {"error": "Аккаунт не найден - войдите заново"}
        try:
            info = sources.classify(url)
        except Exception as exc:  # noqa: BLE001 - кривая ссылка не должна ронять окно
            return {"error": f"Ссылка не разобрана: {exc}"}
        kind = info.get("kind")
        # Возрастная площадка (PH5/P1): первый URL ВЗРОСЛОЙ площадки по
        # флагу реестра требует явного «мне18+» - окно вернёт
        # adult_confirm, UI спросит и повторит add_start.
        if (platforms_mod.is_adult(info.get("platform"))
                and not legal_mod.state().get("adult_ok")):
            return {"adult_confirm": True,
                    "error": "Возрастной контент: подтвердите, что вам "
                             "есть 18 лет и вы несёте ответственность за "
                             "скачиваемое"}
        if kind not in sources.SUPPORTED:
            return {"error": "Поддерживаются ссылки на плейлист, канал, "
                             "тег и одиночное видео", "kind": "unsupported"}
        if auto and kind == "video" and mode == "partial":
            # «Частичная» для одного видео = пикер из одного элемента:
            # вместо него видео встаёт в очередь («Полная»), а «Ручная»
            # остаётся «только метаданные».
            mode = "full"

        with self._lock:
            if self._add.get("phase") in ("fetching", "committing"):
                return {"error": "Добавление уже идёт"}
            self._add = {"phase": "fetching", "mode": mode,
                         "storage_id": storage_id, "account_id": account_id,
                         "url": url, "auto": auto,
                         "fetch": {"got": 0, "total": 0}, "plan": None,
                         "stages": self._stages(), "result": None, "error": None,
                         "error_kind": None}
            self._add_snapshot = None
            self._add_plan = None
            self._add_stop.clear()
            self._add_cancel.clear()
            self._claim_heavy("add")
            self._status = "Индексация источника…"
        self._log(f"Индексация: {url}")
        thread = threading.Thread(target=self._add_fetch_worker,
                                  args=(url, config),
                                  name="omnistash-add", daemon=True)
        self._add_thread = thread
        thread.start()
        return {"ok": True}

    def add_confirm(self, request=None) -> dict:
        """Фаза C: пользователь подтвердил план - пишем в БД одной транзакцией."""
        request = request or {}
        with self._lock:
            if self._add.get("phase") != "confirm":
                return {"error": "План не готов - нажмите «Индексировать»"}
            if request.get("mode") in SYNC_MODES:
                self._add["mode"] = request["mode"]
            if "storage_id" in request:
                # Выбор «куда качать» можно поменять прямо в диалоге
                # подтверждения - фиксируем его к моменту записи.
                storage_id = str(request.get("storage_id") or "").strip() or None
                if storage_id:
                    _storage, error = self._storage_or_error(storage_id)
                    if error:
                        return {"error": error}
                self._add["storage_id"] = storage_id
            if "account_id" in request:
                account_id = str(request.get("account_id") or "").strip() or None
                if account_id and not any(item["id"] == account_id
                                          for item in google_auth.load_registry()):
                    return {"error": "Аккаунт не найден - войдите заново"}
                self._add["account_id"] = account_id
            # Старт записи - под тем же захватом (RLock): проверка фазы и
            # установка «committing» не разъезжаются на два захвата, второе
            # подтверждение видит уже занятую фазу.
            return self._start_commit()

    def _start_commit(self) -> dict:
        """Запустить стадию записи (фаза C).

        Общий вход для подтверждения плана в диалоге и для карточки
        каталога (auto): одиночное видео пишется тем же конвейером, просто
        без экрана «Проверьте план».
        """
        with self._lock:
            self._add["phase"] = "committing"
            self._add["stages"] = self._stages()
            self._add["error"] = None
            self._add["error_kind"] = None
            self._add_cancel.clear()
            self._claim_heavy("add")
            self._status = "Создание записей…"
        thread = threading.Thread(target=self._add_commit_worker, daemon=True)
        self._add_thread = thread
        thread.start()
        return {"ok": True}

    def add_close(self) -> dict:
        """Отмена/закрытие по текущей фазе.

        Фаза A - сетевая: поднимаем флаг, воркер уйдёт между чанками.
        Фаза C - транзакционная: флаг роняет исключение внутри стадии,
        with conn откатывает всё до последней строки.
        """
        with self._lock:
            phase = self._add.get("phase", "idle")
        if phase == "fetching":
            self._add_stop.set()
            self._log("Индексация остановлена")
            return {"ok": True, "phase": phase}
        if phase == "committing":
            self._add_cancel.set()
            self._log("Создание прервано пользователем")
            return {"ok": True, "phase": phase}
        with self._lock:
            self._add = {"phase": "idle", "mode": self._add.get("mode", "partial"),
                         "url": "", "fetch": None, "plan": None,
                         "stages": self._stages(), "result": None, "error": None}
            self._add_snapshot = None
            self._add_plan = None
            self._release_heavy("add")
            self._status = "Готов."
        return {"ok": True, "phase": "idle"}

    def enqueue(self, request=None) -> dict:
        """«Загрузить выбранные»: id строк (+куда) -> статус queued."""
        request = request or {}
        ids = request.get("ids") or []
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            return {"error": "Некорректный список"}
        if not ids:
            return {"queued": 0}
        storage_id = str(request.get("storage_id") or "") or None
        if storage_id:
            storage = storages_mod.get(self.db.conn, storage_id)
            if not storage or storage["status"] != "active":
                return {"error": "Хранилище не найдено или отвязано"}
        # E0: «Скачать» - явное действие человека, поэтому аудио-строки
        # здесь проходят (include_audio): очередь НЕ собирает аудио сама
        # (режимы синка и repair его не ставят), а кнопка пользователя -
        # ставит. Аудио со стоящим файлом и так 'downloaded' - enqueue
        # его не трогает («не требует перекачки»).
        queued = repo.enqueue(self.db.conn, ids, storage_id=storage_id,
                              include_audio=True)
        with self._lock:
            self._heavy_at = 0.0
        self._log(f"В очередь поставлено: {queued}"
                  + (f" -> {storage['label']}" if storage_id else ""))
        if queued:
            # Пользователь явно попросил качать - стартуем сразу.
            self.dl.start()
        return {"queued": queued, "storage_id": storage_id}

    def _add_fetch_worker(self, url: str, config: dict) -> None:
        def progress(got: int, total: int) -> None:
            with self._lock:
                self._add["fetch"] = {"got": got, "total": total}
                self._status = (f"Получаем записи {got}/{total}" if total
                                else f"Получаем записи {got}")

        try:
            with self._lock:
                account_id = self._add.get("account_id")
            snapshot = sources.fetch_snapshot(url, settings=config,
                                              on_progress=progress,
                                              stop=self._add_stop,
                                              account_id=account_id)
        except sources.Aborted:
            self._finish_fetch(None, None, error=None, aborted=True)
            return
        except sources.FetchError as exc:
            self._finish_fetch(None, None, error=str(exc),
                               kind=getattr(exc, "kind", "network"))
            return
        except Exception as exc:  # noqa: BLE001 - сбой площадки не должен молчать
            self._log("Индексация упала: " + str(exc))
            self._finish_fetch(None, None,
                               error=f"Не удалось получить источник: {exc}",
                               kind="network")
            return

        try:
            plan = repo.plan_diff(self.db.conn, snapshot)
            self._finish_fetch(snapshot, plan)
        except Exception as exc:  # noqa: BLE001 - поток не должен умереть молча
            # plan_diff (чтение БД) раньше стоял вне try: исключение убивало
            # поток, а фаза fetching и «занято» оставались навсегда.
            self._log("Индексация: план не посчитан: " + str(exc))
            self._finish_fetch(None, None,
                               error=f"Не удалось сверить источник: {exc}",
                               kind="db")

    def _finish_fetch(self, snapshot, plan, *, error=None, aborted=False,
                      kind=None) -> None:
        # Пользователь мог нажать «Отмена», пока запрос ещё шёл: маленький
        # плейлист успевает прийти целиком, но снимать план в этом случае
        # уже поздно - он просил остановиться.
        if aborted or self._add_stop.is_set():
            aborted, error, snapshot, plan = True, None, None, None
        auto = bool(self._add.get("auto"))
        counts = plan["counts"] if plan else None
        # auto + одиночное видео = карточка каталога: экран плана не
        # показывается, запись идёт сразу (пикер из одной записи ничего не
        # выбирает). Плейлист/канал под auto остаётся с подтверждением.
        direct = (snapshot is not None and auto
                  and str((snapshot.get("playlist") or {}).get("kind") or "")
                  == "video")
        already = (direct and plan["playlist"]["exists"]
                   and counts["new_videos"] == 0)
        commit_direct = direct and not already
        with self._lock:
            if aborted:
                self._add.update(phase="idle", fetch=None, plan=None,
                                 error=None, error_kind=None)
                self._status = "Готов."
            elif error:
                # kind - причина отказа (unavailable/blocked/bot/network):
                # UI по ней предлагает обход/VPN, запрос у участников сети
                # или вход в аккаунт, а не единый «попробовать снова».
                self._add.update(phase="error", fetch=None, plan=None,
                                 error=error, error_kind=kind or "network")
                self._status = "Ошибка"
            elif already:
                # Видео уже в библиотеке: писать нечего - карточка гасится,
                # повторный запрос площадки на то же видео не плодится.
                self._add.update(
                    phase="done", fetch=None, plan=None, error=None,
                    error_kind=None,
                    result={"already": True, "url": snapshot["url"],
                            "title": snapshot["playlist"].get("title"),
                            "mode": self._add.get("mode"), "queued": 0,
                            "stats": {"new_videos": 0,
                                      "known_videos": counts["known_videos"],
                                      "links_to_create": 0}})
                self._status = "Уже в библиотеке"
            elif commit_direct:
                self._add.update(phase="committing", fetch=None, plan=None,
                                 error=None, error_kind=None,
                                 stages=self._stages())
                self._add_cancel.clear()
                self._claim_heavy("add")
                self._status = "Создание записей…"
            else:
                self._add.update(
                    phase="confirm", fetch=None, error=None,
                    error_kind=None,
                    plan={
                        "counts": counts,
                        "is_mix": plan["is_mix"],
                        "exists": plan["playlist"]["exists"],
                        "sync_mode": plan["playlist"]["sync_mode"],
                        "url": snapshot["url"],
                        "entries_total": plan["entries_total"],
                        "title": snapshot["playlist"].get("title"),
                        "kind": snapshot["playlist"].get("kind"),
                        "channel": (snapshot["playlist"].get("channel") or {}).get("title"),
                        "item_count": snapshot["playlist"].get("item_count"),
                    })
                self._add_snapshot = snapshot
                self._add_plan = plan
                self._status = "Проверьте план добавления"
            if not commit_direct:
                self._release_heavy("add")
        if commit_direct:
            self._add_snapshot = snapshot
            self._add_plan = plan
            self._log("План: новых {} · уже есть {} · пропущено {}".format(
                counts["new_videos"], counts["known_videos"], counts["skipped"]))
            thread = threading.Thread(target=self._add_commit_worker,
                                      daemon=True)
            self._add_thread = thread
            thread.start()
            return
        if error:
            self._log("Индексация: " + error)
        elif aborted:
            return
        elif already:
            self._log("Уже в библиотеке: " + str(snapshot["url"]))
        else:
            counts = plan["counts"]
            self._log("План: новых {} · уже есть {} · пропущено {}".format(
                counts["new_videos"], counts["known_videos"], counts["skipped"]))

    def _add_commit_worker(self) -> None:
        snapshot = self._add_snapshot
        plan = self._add_plan
        with self._lock:
            mode = self._add.get("mode", "partial")
            storage_id = self._add.get("storage_id")
            account_id = self._add.get("account_id")
        if snapshot is None or plan is None:
            with self._lock:
                self._add.update(phase="error",
                                 error="План потерян - повторите индексацию")
                self._release_heavy("add")
            return

        conn = self.db.conn

        def on_stage(name, state, current, total):
            # Отмена внутри транзакции: исключение уходит в with conn,
            # который откатывает все стадии разом.
            if self._add_cancel.is_set():
                raise sources.Aborted()
            with self._lock:
                for stage in self._add.get("stages", []):
                    if stage["id"] == name:
                        stage.update(state=state, current=current, total=total)

        try:
            # start_run и весь хвост - под защитой: исключение вне веток
            # оставляло фазу committing и «занято» навсегда.
            run_id = repo.start_run(conn, "add")
            try:
                stats = repo.commit_plan(conn, snapshot, plan,
                                         on_stage=on_stage,
                                         storage_id=storage_id,
                                         account_id=account_id)
            except sources.Aborted:
                repo.finish_run(conn, run_id, {"cancelled": True})
                with self._lock:
                    self._add.update(phase="idle", plan=None, error=None,
                                     result=None)
                    self._status = "Отменено - ничего не изменено"
                    self._release_heavy("add")
                self._log("Добавление отменено: транзакция откатена")
                return
            except Exception as exc:  # noqa: BLE001 - окно должно увидеть причину
                repo.finish_run(conn, run_id, {"error": str(exc)})
                self._log("Создание упало: " + str(exc))
                with self._lock:
                    self._add.update(phase="error",
                                     error=f"Не удалось записать: {exc}")
                    self._status = "Ошибка"
                    self._release_heavy("add")
                return

            playlist_id = stats.get("playlist_id")
            storage_label = None
            if storage_id:
                storage = storages_mod.get(conn, storage_id)
                storage_label = (storage or {}).get("label") or storage_id
            queued = 0
            picker, picker_total = [], 0
            if mode == "full" and playlist_id:
                # «Полная»: всё ожидающее в этом источнике встаёт в очередь -
                # в выбранную пользователем папку, а не в глобальную.
                queued = repo.enqueue_playlist(conn, playlist_id,
                                               storage_id=storage_id)
            elif mode == "partial" and playlist_id:
                # «Частичная»: вместо очереди - пикер, контент выбирают руками.
                # «Ручная» вообще ничего не готовит: источник просто занесён.
                picker_total, picker = repo.playlist_pending(conn, playlist_id,
                                                             limit=self.PICKER_LIMIT)
            repo.finish_run(conn, run_id, {"mode": mode, "queued": queued,
                                           **stats})
            if queued:
                # Режим «Полная»: очередь начинает качать сама.
                self.dl.start()

            with self._lock:
                for stage in self._add.get("stages", []):
                    stage.update(state="done", current=stage["total"],
                                 total=stage["total"])
                self._add.update(
                    phase="done", error=None,
                    result={"stats": stats, "mode": mode, "queued": queued,
                            "picker": picker, "picker_total": picker_total,
                            "storage_id": storage_id,
                            "storage_label": storage_label,
                            "account_id": account_id,
                            "account_label": (google_auth.account_labels()
                                              .get(account_id or "", "")),
                            "title": (snapshot["playlist"].get("title")
                                      or snapshot["playlist"].get("remote_id")),
                            "url": snapshot.get("url")})
                self._release_heavy("add")
                self._heavy_at = 0.0
                self._status = "Готово"
            self._log("Добавлено: плейлист {}, новых {}, связей {}{}{}".format(
                1, stats["new_videos"], stats["links_to_create"],
                f", в очередь {queued}" if queued else "",
                f", качать в «{storage_label}»" if storage_label else ""))
        except Exception as exc:  # noqa: BLE001 - хвост не должен молча умереть
            self._log("Создание записей упало: " + str(exc))
            with self._lock:
                if self._add.get("phase") == "committing":
                    self._add.update(phase="error",
                                     error=f"Не удалось записать: {exc}")
                    self._status = "Ошибка"
                    self._release_heavy("add")
        finally:
            with self._lock:
                if self._add.get("phase") == "committing":
                    # Исключение мимо всех веток: фазе и «занято» не висеть.
                    self._add.update(phase="error", error="Запись прервана")
                    self._status = "Ошибка"
                    self._release_heavy("add")
