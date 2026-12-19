"""Очередь загрузки: воркер, который превращает queued в downloaded.

Очередь живёт в таблице videos (а не в памяти), поэтому переживает рестарт
окна: закрыли посреди списка - открыли, нажали «Запустить», и поехали с
того же места. Один поток, по одной ссылке: так проще честно показывать
прогресс и так спокойнее к площадке.
"""

from __future__ import annotations

import os
import threading

from . import downloader, repo, storages
from .mesh import fetch as mesh_fetch
from .util import human_size


class DownloadWorker:
    """Цикл «взять queued -> скачать -> записать в индекс»."""

    def __init__(self, db, settings_provider, *, log=None):
        self.db = db
        self._settings_provider = settings_provider
        self._log = log or (lambda message: None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._state = {"running": False, "done": 0, "failed": 0,
                       "attempted": 0, "current": None, "error": None,
                       # Площадка просила вход («подтвердите, что не бот»):
                       # окно подскажет настроить аккаунт.
                       "bot_hint": False}
        # Раз за сессию предупреждаем, что без ffmpeg идёт тихая деградация.
        self._ffmpeg_warned = False
        # ...и что имитация браузера включена без установленной curl_cffi.
        self._cffi_warned = False
        # Повтор с другой дорогой выкачки (M13): задаётся кнопкой «Повторить
        # упавшие» с attempt_chain=True, живёт один прогон очереди.
        self._chain_retry = False

    # ------------------------------------------------------------------ #

    @property
    def state(self) -> dict:
        """Снимок для окна: счётчики и текущая закачка."""
        with self._lock:
            snap = dict(self._state)
            snap["current"] = dict(self._state["current"]) if self._state["current"] else None
            return snap

    @property
    def ffmpeg_warned(self) -> bool:
        """Очередь уже жаловалась на отсутствие ffmpeg (раз за сессию).

        Окно превращает это в заметку: раз деградация реально случилась -
        пусть видна, но гаснет после установки, а не висит вечно.
        """
        return self._ffmpeg_warned

    def start(self) -> dict:
        """Запустить цикл (идемпотентно: повторный вызов - no-op)."""
        # Проверка «уже идёт», проверка очереди, смена состояния и подмена
        # потока - под одним захватом: иначе два одновременных start оба
        # видят «потока нет», берут одну и ту же строку и качают в один .part.
        with self._lock:
            if self._state["running"] or (
                    self._thread is not None and self._thread.is_alive()):
                return {"ok": True, "already": True}
            pending = repo.stats(self.db.conn)["queued"]
            if not pending:
                return {"ok": False, "error": "Очередь пуста", "queued": 0}
            self._stop.clear()
            self._state.update(running=True, error=None)
            thread = threading.Thread(target=self._run, name="omnistash-queue",
                                      daemon=True)
            self._thread = thread
        self._log(f"Очередь запущена: ждут {pending}")
        try:
            thread.start()
        except Exception:
            # Поток не поднялся - не оставляем очередь «running» навсегда.
            with self._lock:
                self._thread = None
                self._state["running"] = False
            raise
        return {"ok": True, "queued": pending}

    def stop(self) -> dict:
        """Остановить: текущая закачка прервётся и вернётся в очередь."""
        with self._lock:
            thread = self._thread
        self._stop.set()
        if thread and thread.is_alive():
            self._log("Очередь останавливается…")
            return {"ok": True, "stopping": True}
        with self._lock:
            self._state["running"] = False
        return {"ok": True, "stopping": False}

    def retry_failed(self, attempt_chain: bool = False) -> dict:
        """Упавшие снова в очередь (остальные статусы не трогаем).

        attempt_chain=True - «попробовать другую дорогу» (M13): для этого
        прогона забываем выигравшую дорогу площадки, поэтому цепочка дорог
        выкачки проходит полный список, а не повторяет прежний способ.
        """
        self._chain_retry = bool(attempt_chain)
        count = repo.retry_failed(self.db.conn)
        if count:
            self._log(f"Повтор: {count} упавших вернулись в очередь"
                      + (" (другие дороги выкачки)" if self._chain_retry else ""))
        return {"ok": True, "retried": count, "attempt_chain": self._chain_retry}

    def wait(self, timeout: float | None = None) -> bool:
        """Дождаться конца цикла (для тестов и головного запуска)."""
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=timeout)
            return not thread.is_alive()
        return True

    # ------------------------------------------------------------------ #

    def _run(self) -> None:
        conn = self.db.conn
        try:
            # Настройки читаются внутри try: исключение из провайдера не должно
            # оставить running=True (его сбросит finally, а причина - в error).
            settings = dict(self._settings_provider() or {})
            while not self._stop.is_set():
                row = repo.next_queued(conn)
                if row is None:
                    break
                try:
                    self._download_one(conn, row, settings)
                except Exception as exc:  # noqa: BLE001 - одна строка не валит очередь
                    # Сбой на строке (например, запись в индекс) не должен
                    # оставлять её навсегда в 'downloading' - иначе она не
                    # попадёт даже в «Повторить упавшие».
                    self._fail(conn, row, f"сбой обработки: {exc}")
        except Exception as exc:  # noqa: BLE001 - воркер не должен молча умереть
            self._log(f"Очередь упала: {exc}")
            with self._lock:
                self._state["error"] = str(exc)
        finally:
            with self._lock:
                self._state["running"] = False
                self._state["current"] = None
            self._chain_retry = False       # «другие дороги» - на один прогон
            self._log("Очередь остановлена")

    def _resolve_target(self, conn, row: dict, settings: dict):
        """Куда качать эту строку: цель из очереди -> резолвер -> ошибка.

        Фон не может спрашивать пользователя, поэтому отсутствие выбора -
        это тоже результат, который видно в списке очереди.
        """
        return storages.resolve_for_row(conn, row, settings)

    def _fail(self, conn, row: dict, error: str | None = None, *,
              log_text: str | None = None, bot_hint: bool = False) -> None:
        """Пометить строку упавшей: статус, причина, счётчик и строка журнала.

        Один хвост на все отказы загрузки: без него счётчик failed и
        last_error легко разъезжаются между ветками.
        """
        repo.set_status(conn, [row["id"]], "failed")
        if error is not None:
            repo.set_last_error(conn, row["id"], error)
        with self._lock:
            self._state["failed"] += 1
            if bot_hint:
                # Площадка просит сессию/подтверждение человека -
                # подсказываем про аккаунт и токен (гаснет, как только
                # куки или подтверждение появятся).
                self._state["bot_hint"] = True
        self._log(log_text or f"Ошибка: {row['title'] or row['key']} - {error}")

    def _download_one(self, conn, row: dict, settings: dict) -> None:
        if not self._ffmpeg_warned and not downloader.find_ffmpeg():
            # Без ffmpeg склейки и субтитров в файл не будет, а перекодировка
            # пропустится молча - пусть в журнале это видно ровно один раз.
            self._ffmpeg_warned = True
            extra = (" (перекодировка из настроек будет пропущена)"
                     if str(settings.get("transcode") or "none") != "none"
                     else "")
            self._log("ffmpeg не найден: склейка видео+аудио, метаданные и "
                      "субтитры в файл, перекодировка - недоступны"
                      f"{extra}; установка кнопкой в настройках, «Загрузка»")
        if (not self._cffi_warned
                and str(settings.get("impersonate") or "off") != "off"
                and downloader.impersonate_target(settings) is None):
            # Имитация включена, но недоступна (нет библиотеки или цели):
            # качается обычным отпечатком - юзер должен знать, почему
            # площадка может отвечать 403/410. Ровно один раз за сессию.
            self._cffi_warned = True
            self._log("имитация браузера включена, но недоступна: "
                      "не установлена библиотека curl_cffi или цель не "
                      "поддерживается - запрос уйдёт обычным отпечатком "
                      "Python; установите: pip install curl_cffi")
        target, error = self._resolve_target(conn, row, settings)
        if error:
            self._fail(conn, row, error)
            return

        repo.set_status(conn, [row["id"]], "downloading")
        # Файл, который проверка целостности признала битым, нужно скачать
        # ПОВТОРНО, а не пропустить как уже скачанный. Флаг снимаем до
        # вызова (last_error чистится), поэтому запоминаем заранее.
        overwrite = str(row.get("last_error") or "").startswith(
            repo.CHECKSUM_PREFIX)
        repo.set_last_error(conn, row["id"], None)
        with self._lock:
            self._state["attempted"] += 1
            self._state["current"] = {
                "id": row["id"], "title": row["title"] or row["key"],
                "percent": 0, "stage": "подготовка", "speed": None, "eta": None,
                "storage": target.get("label"),
            }

        def progress(delta: dict) -> None:
            with self._lock:
                current = self._state["current"]
                if not current:
                    return
                current.update(
                    percent=int(delta.get("percent") or 0),
                    stage=str(delta.get("stage") or current["stage"]),
                    speed=delta.get("speed"),
                    eta=delta.get("eta"))

        result = downloader.download(row, settings, stop=self._stop,
                                     on_progress=progress,
                                     dest=target["path"],
                                     overwrite=overwrite,
                                     # Куки аккаунта источника: цепочка
                                     # playlist_items -> playlists.account_id.
                                     account_id=repo.video_account_id(
                                         conn, row["id"]),
                                     # Ход дорог выкачки виден в журнале (M13).
                                     log=self._log,
                                     attempt_chain=self._chain_retry)

        if result.get("cancelled"):
            # Стоп - не ошибка: файл остаётся к докачке (.part), статус
            # возвращается в очередь, чтобы продолжить со следующего запуска.
            repo.set_status(conn, [row["id"]], "queued")
            self._log(f"Остановлено: {row['title'] or row['key']}")
            return

        if result.get("error"):
            classified = downloader.unavailable_error(result["error"])
            # Причина отказа площадки от цепочки дорог (M13): kind точнее, чем
            # поиск подстроки - «подтвердите, что вы не бот» и «площадка
            # недоступна из сети» выглядят похожими строками.
            kind = str(result.get("kind") or "")
            needs_login = kind == "bot" or "требует вход" in str(result["error"])
            # Mesh: участники могут дать файл, которого площадка больше не
            # отдаёт (удалено) или не даёт без входа - пробуем, пока включён.
            if (classified or needs_login) and settings.get("mesh_enabled"):
                if mesh_fetch.restore(conn, row, settings, target["path"],
                                      log=self._log, stop=self._stop,
                                      reason=result["error"]):
                    with self._lock:
                        self._state["done"] += 1
                        self._state["current"] = None
                    return   # файл получен и проверен внутри попытки
            if classified:
                # Удалено/приватное: не «упадёт» и не пойдёт в «повторить
                # упавшие» (бессмысленно) - строка помечается архивной,
                # файл и последние данные остаются как были.
                repo.set_status(conn, [row["id"]], "unavailable")
                repo.set_last_error(conn, row["id"], result["error"])
                self._log(f"Удалено на площадке: "
                          f"{row['title'] or row['key']} - {result['error']}")
                return
            self._fail(conn, row, result["error"],
                       bot_hint=needs_login or kind == "bot")
            return

        recorded = 0
        files = result.get("files") or []
        for path, kind in files:
            try:
                stat = os.stat(path)
            except OSError:
                continue
            digest = result.get("hash") if kind == "video" else None
            repo.record_file(conn, row["id"], path, kind, size=stat.st_size,
                             mtime=stat.st_mtime, digest=digest)
            recorded += 1
        # record_file(kind='video') сам переводит запись в downloaded.
        if not any(kind == "video" for _path, kind in files):
            self._fail(conn, row,
                       log_text=f"Файл не найден после загрузки: "
                                f"{row['title'] or row['key']}")
            return
        if not recorded:
            # Качалка отчиталась об успехе, но ни один файл не записался
            # в индекс (не существует, не читается): это не успех - строка
            # иначе навсегда останется в 'downloading'.
            self._fail(conn, row,
                       log_text=f"Файлы не записаны в индекс: "
                                f"{row['title'] or row['key']}")
            return

        # Размер для журнала - до счётчика: сбой stat не должен превращать
        # уже записанную строку в упавшую.
        size = 0
        for path, kind in files:
            if kind == "video":
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
                break
        with self._lock:
            self._state["done"] += 1
            self._state["current"] = None
        self._log(f"Скачано: {row['title'] or row['key']} ({human_size(size)}, "
                  f"строк в индекс: {recorded})")

