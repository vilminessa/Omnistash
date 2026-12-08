"""Домен core: состояние окна, опрос, агрегаты и закрытие.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует CoreMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import time

from .. import __version__
from .. import downloader as downloader_mod
from .. import google_auth
from .. import i18n as i18n_mod
from .. import repo
from .. import schedule as schedule_mod
from .. import settings
from .. import settings_schema
from .. import storages as storages_mod
from ..mesh import dht as mesh_dht

HEAVY_TTL = 1.0  # секунд между пересчётом агрегатов

def _sources_with_accounts(conn, labels: dict | None = None) -> list[dict]:
    """Источники + подписи их аккаунтов.

    Метки аккаунтов живут в accounts.json (не в БД), поэтому JOIN тут
    невозможен - подмешиваем из реестра, как «куда качать» из хранилищ.
    labels можно передать: снимок окна считает реестр один раз на тик и
    отдаёт результат сюда, иначе accounts.json читался и парсился трижды
    за каждые 500 мс опроса.
    """
    if labels is None:
        labels = google_auth.account_labels()
    out = []
    for source in repo.sources(conn):
        item = dict(source)
        account_id = item.get("account_id")
        item["account_label"] = labels.get(account_id, "") if account_id else ""
        out.append(item)
    return out


class CoreMixin:
    """Состояние окна, опрос, агрегаты и закрытие."""

    def _set_status(self, text: str) -> None:
        with self._lock:
            self._status = text

    def _current_settings(self) -> dict:
        with self._lock:
            return settings.reload_if_changed(self._settings_cache)

    def _heavy_snapshot(self, *, labels: dict | None = None) -> dict:
        """Агрегаты для окна, но не чаще HEAVY_TTL секунд.

        stats считается один раз и передаётся в tree (tree пересчитывает
        агрегаты сам, если pool не передан) — иначе агрегатный проход по
        библиотеке делался дважды на тик. labels (метки аккаунтов) тоже
        передаются: реестр читается один раз на снимок, а не трижды.
        """
        now = time.time()
        with self._lock:
            if self._heavy is None or now - self._heavy_at >= HEAVY_TTL:
                conn = self.db.conn
                pool = repo.stats(conn)
                self._heavy = {
                    "stats": pool,
                    "tree": repo.tree(conn, pool=pool),
                    "sources": _sources_with_accounts(conn, labels),
                    "runs": repo.runs(conn),
                    "queue": repo.queue_rows(conn),
                    "storages": storages_mod.all_storages(conn,
                                                          include_detached=True),
                }
                self._heavy_at = now
            return self._heavy

    def _availability_worker(self) -> None:
        """Проверить доступность хранилищ, не мешая старту окна."""
        try:
            state = storages_mod.refresh_availability(self.db.conn)
        except Exception as exc:  # noqa: BLE001 - фон не должен валить старт
            self._log(f"Проверка хранилищ не удалась: {exc}")
            return
        with self._lock:
            self._heavy_at = 0.0
        if state.get("lost"):
            self._log(f"Хранилищ недоступно: {state['lost']} "
                      f"(проверено {state['checked']})")

    def get_initial(self) -> dict:
        config = self._current_settings()
        return {
            "version": __version__,
            "settings": settings.as_public(config),
            "schema": settings_schema.schema(),
            "settings_rev": self._settings_rev,
            "db_path": str(self.db.path),
            "profile": str(self.db.path.parent),
        }

    def poll(self, since: int = 0) -> dict:
        """Снимок состояния: журнал дельтой, агрегаты, ход скана."""
        try:
            since = int(since or 0)
        except (TypeError, ValueError):
            since = 0
        with self._lock:
            logs = self._logs[since:] if since <= len(self._logs) else list(self._logs)
            cursor = len(self._logs)
            status = self._status
            busy = self._busy
            scan = dict(self._scan) if self._scan else None
            rev = self._settings_rev
            add_flow = dict(self._add)
            add_flow["stages"] = [dict(s) for s in self._add.get("stages", [])]
            dl_state = self.dl.state
            sync_state = dict(self._sync)
            sync_state["results"] = [dict(r) for r in self._sync.get("results", [])]
            sync_state["new_ids"] = list(self._sync.get("new_ids") or [])[:200]
            migrate_state = dict(self._migrate)
            repack_state = dict(self._repack)
            schedule_state = self.sched.state()
            verify_state = dict(self._verify)
            verify_state["broken"] = list(self._verify.get("broken") or [])[:100]
            verify_state["missing"] = list(self._verify.get("missing") or [])[:100]
            refresh_state = dict(self._refresh)
            mesh_state = dict(self._mesh)
            ffmpeg_state = dict(self._ffmpeg)
        # Найден ли ffmpeg - дешёвые stat-вызовы: спрашиваем при каждом
        # опросе, чтобы правда не отставала от установки/удаления руками.
        ff_path = downloader_mod.find_ffmpeg()
        ffmpeg_state["found"] = bool(ff_path)
        ffmpeg_state["path"] = ff_path
        # Очередь уже качала без ffmpeg? -> в панели очереди появится заметка.
        ffmpeg_state["degraded"] = bool(getattr(self.dl, "ffmpeg_warned", False))
        # Какие кодировщики реально есть в сборке (кэш по mtime в downloader):
        # настройка «Перекодировка» гасит недоступные варианты честно.
        ffmpeg_state["encoders"] = (downloader_mod.available_transcoders(ff_path)
                                    if ff_path else [])
        # Аккаунты Google: реестр меток (accounts.json), никаких секретов.
        account_state = {
            "accounts": google_auth.load_registry(),
            "labels": google_auth.account_labels(),
            "note": "",
            "browser_warning": google_auth.browser_warning(
                self._current_settings()),
        }
        with self._lock:
            account_state["note"] = self._account_note
        config = settings.as_public(self._current_settings())
        heavy = self._heavy_snapshot(labels=account_state["labels"])
        return {
            "log_cursor": cursor,
            "logs": logs,
            "status": status,
            "busy": busy,
            "scan": scan,
            "add_flow": add_flow,
            "dl": dl_state,
            "sync": sync_state,
            "migrate": migrate_state,
            "repack": repack_state,
            "schedule": schedule_state,
            "verify": verify_state,
            "refresh": refresh_state,
            "mesh": mesh_state,
            "ffmpeg": ffmpeg_state,
            "account": account_state,
            "settings": config,
            "settings_rev": rev,
            **heavy,
        }

    def save_setting(self, pair=None) -> dict:
        """Значение из карточки настроек: {key, value} -> свежие настройки."""
        if not isinstance(pair, dict):
            return settings.as_public(self._current_settings())
        key = str(pair.get("key") or "")
        if key == "serve_expose_consent":
            # Согласие принимается диалогом на сервере (serve_consent_accept):
            # прямая запись - «галка, которую никто не подтвердил», а клиент с
            # правом server_config открыл бы доступ наружу сам себе (§7).
            self._log("Согласие «что уходит наружу» не сохранено напрямую: "
                      + i18n_mod.t("http.expose_consent", "ru"))
            return {"error": i18n_mod.t("http.expose_consent", "ru")}
        try:
            settings.set_value(key, pair.get("value"))
        except Exception as exc:  # noqa: BLE001
            self._log(f"Настройка {key} не сохранена: {exc}")
            return {"error": str(exc)}
        with self._lock:
            self._settings_rev += 1
            self._settings_cache.clear()
        settings.reload_if_changed(self._settings_cache)
        if key == "library_roots":
            self._log("Корни библиотеки обновлены")
        else:
            self._log(f"Настройка {key} = {pair.get('value')!r}")
        self._heavy_at = 0.0  # дерево/счётчики могли измениться
        if key in ("mesh_enabled", "mesh_port", "mesh_upnp",
                    "mesh_max_mb", "mesh_rate_mbit"):
            # Согласие/порт/лимиты - сервер и проброс следуют сразу.
            self._mesh_apply()
        if key in ("serve_enabled", "serve_bind", "serve_port", "serve_allowlist",
                   "serve_rate_mbit", "serve_watchers_max"):
            # Согласие/адрес/режим/allowlist/порт/лимиты - слушатель клиента
            # следует сразу: человек включил или выключил доступ в этом же
            # сохранении. allowlist меняет адресную проверку - это новый
            # слушатель (перезапуск в _serve_apply).
            self._serve_apply()
        if key == "mesh_nick":
            # Смена ника объявляется сразу (при включённом участии):
            # другие участники увидят новый адрес без перезапуска.
            self._start_nick_announce()
        if key in ("scan_interval_min", "sync_interval_min"):
            # Смена интервала переносит срок сразу: не ждём старого.
            self.sched.apply_settings(
                settings.as_public(self._current_settings()))
            self._log("Расписание: " + " | ".join(
                schedule_mod.describe(self.sched.state()[name], label)
                for name, label in (("scan", "автоскан"),
                                    ("sync", "автосинк"))))
        return {"settings": settings.as_public(self._current_settings()),
                "settings_rev": self._settings_rev}

    def _close(self) -> None:
        """Остановить фон и закрыть соединения (включая воркеров).

        Метод приватный: публичной цели «закрыть приложение» больше нет
        (окно - Flutter, окно сервера не поднимается), имя держится в
        NATIVE-списке scopes.py как честный отказ для устаревших клиентов."""
        self._stop_scan.set()
        self._add_stop.set()
        self._add_cancel.set()
        self._sync_stop.set()
        self._migrate_stop.set()
        self._repack_stop.set()
        self._verify_stop.set()
        self._ffmpeg_stop.set()
        self._mesh_stop.set()
        self.dl.stop()
        self.sched.stop()
        for thread in (self._scan_thread, self._add_thread, self._sync_thread,
                       self._migrate_thread, self._repack_thread,
                       self._verify_thread, self._ffmpeg_thread,
                       self._mesh_thread,
                       getattr(self, "_avail_thread", None),
                       getattr(self, "_check_thread", None)):
            if thread is not None and thread.is_alive():
                thread.join(timeout=15)
        self._mesh_server.stop()
        self._mesh_dht.stop_sync()
        mesh_dht.set_current(None)
        self._nat_stop()
        # Слушатель клиента снимаем вместе с процессом: порт не должен
        # остаться живым после выхода окна (и журнал аудита дописывается).
        self._serve_server.stop()
        self.dl.wait(timeout=15)
        self.db.close()
