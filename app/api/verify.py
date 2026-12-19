"""Домен verify: проверка целостности и обновление метаданных.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует VerifyMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import downloader as downloader_mod
from .. import repo
from .. import sources
from .. import verify as verify_mod
from ..metadata import normalize_video
from ..metadata import video_url
from ..util import now_iso

def _fallback_url(row: dict) -> str:
    """Ссылка на площадку для строки без webpage_url - по её платформе."""
    return (video_url(row.get("platform"), row.get("remote_id"))
            or "")


class VerifyMixin:
    """Проверка целостности и обновление метаданных."""

    def verify_start(self, request=None) -> dict:
        """Сверить выбранные (или текущую область) файлы с их хешами."""
        # Проверка «идёт?» и установка флага - под одним замком: иначе два
        # одновременных старта оба проходят проверку и запускают два воркера.
        with self._lock:
            if self._verify.get("running"):
                return {"error": "Проверка уже идёт"}
            self._verify_stop.clear()
            self._verify = {"running": True, "done": 0, "total": 0,
                            "current": "", "checked": 0, "filled": 0,
                            "broken": [], "broken_total": 0,
                            "missing": [], "missing_total": 0,
                            "summary": None, "error": None}
            self._claim_heavy("verify")
            self._status = "Проверка целостности…"
            thread = threading.Thread(
                target=self._verify_worker,
                args=(self._repack_selection(request),), daemon=True,
                name="omnistash-verify")
            self._verify_thread = thread
        thread.start()
        return {"ok": True}

    def verify_stop(self) -> dict:
        with self._lock:
            running = self._verify.get("running")
        if not running:
            return {"ok": False}
        self._verify_stop.set()
        self._log("Проверка целостности остановлена")
        return {"ok": True}

    def repair_broken(self) -> dict:
        """Поставить битые в очередь: файлы будут скачаны заново.

        Ключевой момент: yt-dlp счёл бы их уже скачанными, поэтому строке
        заранее пишется причина с префиксом CHECKSUM_PREFIX - по ней
        очередь включает перезапись.
        """
        with self._lock:
            broken = [row["video_id"] for row in self._verify.get("broken") or []]
        if not broken:
            return {"error": "Ремонтировать нечего"}
        conn = self.db.conn
        message = (repo.CHECKSUM_PREFIX +
                   " не совпала при проверке целостности")
        for video_id in broken:
            repo.set_status(conn, [video_id], "failed")
            repo.set_last_error(conn, video_id, message)
        queued = repo.enqueue(conn, broken)
        with self._lock:
            self._heavy_at = 0.0
        self._log(f"Ремонт: {queued} битых поставлено в очередь "
                  "(файлы будут перезаписаны)")
        if queued:
            self.dl.start()
        return {"queued": queued}

    def _verify_worker(self, selection: dict) -> None:
        def progress(done, total, current):
            with self._lock:
                self._verify.update(done=done, total=total, current=current)
                self._status = f"Проверка {done}/{total}"

        try:
            try:
                result = verify_mod.verify(self.db.conn, selection,
                                           progress=progress,
                                           stop=self._verify_stop)
            except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
                self._log(f"Проверка упала: {exc}")
                with self._lock:
                    self._verify.update(running=False, error=str(exc),
                                        summary=f"Ошибка: {exc}")
                    self._release_heavy("verify")
                return

            if result.get("error"):
                summary = result["error"]
            else:
                summary = (f"Проверено {result['checked']} из {result['total']}"
                           f" · битых {result['broken_total']}"
                           f" · без хеша {result['filled']}"
                           f" · нет файла {result['missing_total']}")
                if result.get("stopped"):
                    summary = "Остановлено: " + summary
            with self._lock:
                self._verify.update(
                    running=False, checked=result.get("checked", 0),
                    filled=result.get("filled", 0),
                    broken=result.get("broken") or [],
                    broken_total=result.get("broken_total", 0),
                    missing=result.get("missing") or [],
                    missing_total=result.get("missing_total", 0),
                    summary=summary, error=result.get("error"), current="")
                self._release_heavy("verify")
                self._status = "Готово"
                self._heavy_at = 0.0
            self._log(summary)
        finally:
            with self._lock:
                if self._verify.get("running"):
                    # Исключение мимо веток: резерв не должен остаться навсегда.
                    self._verify.update(running=False,
                                        summary="Ошибка: проверка прервана")
                    self._release_heavy("verify")

    def refresh_meta_start(self, request=None) -> dict:
        """Обойти все площадочные видео полным запросом и освежить строки.

        Это кнопка «обновить данные у уже скачанного»: файлы не трогаются,
        меняются только колонки (лайки, комменты, даты, обложки) и
        synced_at. Плоский синк таких полей не приносит - здесь приходят.
        """
        # Проверка и резерв - один захват: иначе два старта оба видят
        # «свободно», и clear() одного обнуляет стоп другого. Запрос строк
        # идёт уже под резервом running=True (быстрый отказ «нечего
        # обновлять» снимает его).
        with self._lock:
            if self._refresh.get("running"):
                return {"error": "Обновление метаданных уже идёт"}
            if self._sync.get("running"):
                return {"error": "Идёт синхронизация - дождитесь, она сама "
                                 "обновит метаданные источников"}
            self._refresh_stop.clear()
            self._refresh = {"running": True, "done": 0, "total": 0,
                             "current": "", "errors": 0, "summary": None}
            self._claim_heavy("refresh")
            self._status = "Обновление метаданных…"
        try:
            rows = [dict(r) for r in self.db.conn.execute(
                """SELECT id, remote_id, platform, webpage_url FROM videos
                    WHERE platform <> 'local'
                    ORDER BY id""")]
        except BaseException:
            with self._lock:
                self._refresh["running"] = False
                self._release_heavy("refresh")
            raise
        if not rows:
            with self._lock:
                self._refresh["running"] = False
                self._release_heavy("refresh")
            return {"error": "Обновлять нечего: площадочных видео нет"}
        thread = threading.Thread(target=self._refresh_worker, args=(rows,),
                                  daemon=True, name="omnistash-refresh-meta")
        with self._lock:
            self._refresh["total"] = len(rows)
            self._refresh_thread = thread
        try:
            thread.start()
        except RuntimeError as exc:  # поток не поднялся - резерв снимается
            with self._lock:
                self._refresh.update(running=False, summary=f"Ошибка: {exc}")
                self._release_heavy("refresh")
            return {"error": f"поток не запустился: {exc}"}
        self._log(f"Обновление метаданных: {len(rows)} видео "
                  "(без перекачки файлов)")
        return {"ok": True, "total": len(rows)}

    def refresh_meta_stop(self) -> dict:
        """Остановить обход: уже освежённые строки остаются."""
        with self._lock:
            if not self._refresh.get("running"):
                return {"ok": False}
        self._refresh_stop.set()
        self._log("Обновление метаданных остановлено")
        return {"ok": True}

    def _restore_unavailable(self, conn, video_id: int) -> None:
        """Снять метку «удалено на площадке», когда видео снова отдаётся.

        Файл остаётся скачанным, если был скачан (status='downloaded'),
        иначе строка снова «в индексе» (status='known'). Ничего не
        перекачивается - меняется только пометка.
        """
        row = conn.execute("SELECT status FROM videos WHERE id=?",
                           (video_id,)).fetchone()
        if not row or row["status"] != "unavailable":
            return
        has_file = conn.execute(
            "SELECT 1 FROM files WHERE video_id=? AND kind='video' "
            "AND missing=0 LIMIT 1", (video_id,)).fetchone()
        repo.set_status(conn, [video_id],
                        "downloaded" if has_file else "known")
        self._log(f"Видео снова доступно - метка «удалено» снята "
                  f"(id {video_id})")

    def _refresh_worker(self, rows: list[dict], *, final: bool = True) -> None:
        """Обход метаданных. final=False - этап внутри синхронизации
        (busy и статус дороги оставляет своему воркеру)."""
        conn = self.db.conn
        config = self._current_settings()
        done = errors = consecutive = 0
        stopped = False
        total = len(rows)
        crashed: Exception | None = None
        try:
            for row in rows:
                if self._refresh_stop.is_set():
                    stopped = True
                    break
                url = row["webpage_url"] or _fallback_url(row)
                current = ""
                try:
                    info = sources.fetch_video(url, settings=config,
                                               stop=self._refresh_stop)
                    data = normalize_video(info,
                                           platform=row.get("platform")
                                           or "youtube", origin="yt-dlp")
                    vid, _created = repo.upsert_video(conn, data, full=True)
                    if vid:
                        # Данные только что пришли с площадки - вот честное
                        # «время синка» для этой строки.
                        conn.execute("UPDATE videos SET synced_at=? WHERE id=?",
                                     (now_iso(), vid))
                        # Если строка была помечена «удалено» - метка снимается.
                        self._restore_unavailable(conn, vid)
                    current = data.get("title") or row["remote_id"]
                    consecutive = 0
                except Exception as exc:  # noqa: BLE001 - строка не валит обход
                    errors += 1
                    consecutive += 1
                    current = f"ошибка: {exc}"
                    if downloader_mod.unavailable_error(str(exc)):
                        # Удалено/приватное: помечаем строку архивной и НИЧЕГО
                        # не пишем поверх - последние известные данные (raw_json,
                        # колонки, файл) остаются как были.
                        try:
                            repo.set_status(conn, [row["id"]], "unavailable")
                            self._log(f"{row['remote_id'] or row['id']}: "
                                      "удалено на площадке - строка помечена, "
                                      "данные сохранены")
                        except Exception:  # noqa: BLE001 - пометка не должна валить обход
                            pass
                    elif consecutive <= 3 or consecutive % 20 == 0:
                        self._log(f"Метаданные {row['remote_id']}: {exc}")
                    if consecutive >= 3 and done < 2:
                        # С первых же строк ничего не идёт - связи нет, дальше
                        # мучать площадку бессмысленно.
                        self._log("Обновление метаданных прервано: "
                                  "площадка не отвечает с самого начала")
                        stopped = True
                        break
                done += 1
                with self._lock:
                    self._refresh.update(done=done, current=current,
                                         errors=errors)
                    self._status = f"Метаданные {done}/{total}"
                    if self._sync.get("meta_active"):
                        # Этап 2 синка: счётчики дублируются в состояние sync,
                        # чтобы вкладка «Источники» показывала прогресс этапа.
                        self._sync["meta"] = {"done": done, "total": total,
                                              "current": current,
                                              "errors": errors}
        except Exception as exc:  # noqa: BLE001 - фон не должен умереть молча
            crashed = exc
            self._log(f"Обновление метаданных упало: {exc}")
        finally:
            if crashed is not None:
                summary = f"Ошибка: {crashed}"
            else:
                summary = (f"Метаданные обновлены: {done} из {total}"
                           f" · ошибок {errors}")
                if stopped:
                    summary = "Остановлено: " + summary
            with self._lock:
                self._refresh.update(running=False, summary=summary,
                                     current="")
                if final:
                    # Только своё: этап внутри синка держит владельцем
                    # сам sync-воркер.
                    self._release_heavy("refresh")
                    self._status = "Готово"
                self._heavy_at = 0.0
            self._log(summary)
