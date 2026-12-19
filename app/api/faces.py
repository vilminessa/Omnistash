"""Домен faces: люди и лица библиотеки (Ф6) - чтение, правки, пересборка.

Методы - тонкие обёртки над app/faces_cluster.py и чтением таблиц v17:
модуль не ходит в сеть и не отдаёт наружу пути файлов (кропы уходят
только содержимым data-URI). Ф8: согласие на биометрию (biometrics_ok) и
включение/выключение распознавания; включение - только у машины сервера,
выключение и удаление данных доступны удалённо. Индексация - фоновый
воркер (faces_index_start/stop): прогресс отдаёт faces_status, тяжёлый
замок общий с другими операциями (_busy), итог пишется в runs. Авто-
старта после скана нет: биометрия запускается явным действием человека.
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from collections.abc import Iterable
from pathlib import Path

from .. import faces as faces_mod
from .. import faces_cluster
from .. import faces_index
from .. import faces_models as faces_models_mod
from .. import i18n as i18n_mod
from .. import legal as legal_mod
from .. import platforms as platforms_mod
from .. import repo
from ..http import context as serve_context

# Что человек вводит для необратимого стирания всех лиц.
WIPE_CONFIRM = "УДАЛИТЬ"

# Суммарный предел кропов за один вызов get_face_thumbs. Один кроп 112x112
# JPEG - единицы-десятки КБ, полная пачка (THUMB_BATCH_LIMIT = 100) - около
# 1-2 МБ. 16 МиБ - запас на необычно крупные файлы; сверх него - честный
# отказ: гигантский ответ в окно не нужен, окно дробит пачку само (как и
# по числу id).
FACE_THUMBS_MAX_BYTES = 16 * 1024 * 1024


def _models_dir():
    """Папка профиля с весами моделей лиц (установка - кнопкой, см. faces_models)."""
    return faces_models_mod.models_dir()


def _missing_models() -> list[Path]:
    """Каких весов нет или какие не сходятся с пином (пусто - все на месте)."""
    return faces_models_mod.missing_files(_models_dir())


def _adult_platform_ids() -> set[str]:
    """Идентификаторы взрослых площадок (реестр app/platforms.py)."""
    return {str(platform_id) for platform_id in platforms_mod.adult_ids()}


def _adult_person_ids(conn, person_ids: Iterable[int] | None = None) -> set[int]:
    """Люди, ВСЕ лица которых - на взрослых площадках (и лица есть).

    Упрощение Ф6: взрослость берётся с платформы видео лица, а не с
    содержимого кадра. Человек без лиц взрослым не считается, человек с
    хоть одним лицом на обычной площадке - тоже: флаг нужен для гейта,
    а не для догадок.
    """
    wanted: list[int] | None = None
    if person_ids is not None:
        wanted = sorted({int(person_id) for person_id in person_ids})
        if not wanted:
            return set()
    sql = ("SELECT f.person_id AS person_id, v.platform AS platform, "
           "COUNT(*) AS n FROM faces f "
           "LEFT JOIN videos v ON v.id=f.video_id "
           "WHERE f.person_id IS NOT NULL")
    args: list = []
    if wanted is not None:
        sql += f" AND f.person_id IN ({','.join('?' * len(wanted))})"
        args.extend(wanted)
    sql += " GROUP BY f.person_id, v.platform"
    adult_platforms = _adult_platform_ids()
    totals: dict[int, int] = {}
    outside: dict[int, int] = {}
    for row in conn.execute(sql, args):
        person_id = int(row["person_id"])
        count = int(row["n"])
        totals[person_id] = totals.get(person_id, 0) + count
        if row["platform"] not in adult_platforms:
            outside[person_id] = outside.get(person_id, 0) + count
    return {person_id for person_id, total in totals.items()
            if total and not outside.get(person_id)}


def _integer(request: dict, *keys: str) -> int:
    """Первое непустое целое из ключей запроса (0 - ни одного не было)."""
    for key in keys:
        value = request.get(key)
        if value is None or value == "":
            continue
        return int(value)
    return 0


def _positive(request: dict, keys: tuple[str, ...],
              what: str) -> tuple[int | None, dict | None]:
    """Положительный id из запроса: (id, None) или (None, отказ окну)."""
    try:
        value = _integer(request, *keys)
    except (TypeError, ValueError):
        return None, {"ok": False,
                      "error": f"Некорректный {what}: нужно целое число"}
    if value <= 0:
        return None, {"ok": False, "error": f"Не указан {what}"}
    return value, None


def _id_list(request: dict, key: str = "ids") -> list[int]:
    """Список id из запроса: dedupe с сохранением порядка, мусор - отказ."""
    values = request.get(key) or []
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{key}: нужен список id")
    ids = [int(value) for value in values]
    return [value for value in dict.fromkeys(ids) if value > 0]


def _bbox(raw) -> list:
    """faces.bbox_json -> список чисел; битый JSON не роняет карточку."""
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


class FacesMixin:
    """Люди и лица: чтение (Ф6), ручные правки и пересборка групп."""

    def _faces_apply(self, action: str, work) -> dict:
        """Правка домена: ValueError - отказ окну, прочий сбой - строка.

        Окно не должно падать от гонки или опечатки в id: причина
        возвращается текстом, а в журнал пишется та же строка.
        """
        try:
            report = work()
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - честная строка вместо падения
            self._log(f"{action}: {exc}")
            return {"ok": False, "error": f"Не удалось выполнить: {exc}"}
        self._log(action)
        return {"ok": True, **(report or {})}

    # ------------------------------------------------------------------ #
    #  Чтение: состояние, люди, лицо, кропы
    # ------------------------------------------------------------------ #

    def faces_status(self) -> dict:
        """Состояние лицевого домена: согласие, включение, модели, прогон.

        enabled/consent - настоящие факты: переключатель и дата согласия
        лежат в app/legal.py (biometrics_ok пишется один раз явным
        действием, faces_enabled - только через faces_enable после него).
        running и progress - живое состояние воркера индексации (он же
        poll лицевого домена): done/total файлов, текущий путь, кадры и
        найденные лица. running_reason называет, что мешает запуску, а
        не молчит. Отсутствие моделей или ffmpeg не ошибка чтения - это
        поля статуса. model_present считается по манифесту моделей
        (app/faces_models.py): файл с верным именем, но битым хешем - не
        «модель есть». Установка моделей - фоновый воркер
        (faces_models_start/stop), её ход отдаётся полем models.
        """
        model_present = faces_models_mod.model_present(_models_dir())
        row = self.db.conn.execute(
            "SELECT (SELECT COUNT(*) FROM persons) AS persons, "
            "(SELECT COUNT(*) FROM faces) AS faces, "
            "(SELECT COUNT(*) FROM faces WHERE person_id IS NULL) "
            "AS unassigned, "
            "(SELECT COUNT(DISTINCT video_id) FROM faces) AS videos"
        ).fetchone()
        facts = legal_mod.state()
        consent_at = str(facts.get("biometrics_ok") or "")
        enabled = bool(facts.get("faces_enabled"))
        if not consent_at:
            reason = "нужно согласие на биометрию"
        elif not enabled:
            reason = "распознавание лиц выключено"
        else:
            reason = ""
        with self._lock:
            state = dict(self._faces_state())
            models_state = dict(self._faces_models_state())
        running = bool(state.get("running"))
        if running:
            running_reason = ""
        elif reason:
            running_reason = reason
        elif not model_present:
            running_reason = i18n_mod.t("faces.model_missing", "ru")
        else:
            running_reason = ""
        return {
            "ok": True,
            "enabled": enabled,
            "consent": bool(consent_at),
            "consent_at": consent_at,
            "consent_note": consent_at or "не настроено",
            "model_present": bool(model_present),
            "models": {"running": bool(models_state.get("running")),
                       "phase": str(models_state.get("phase") or ""),
                       "pct": int(models_state.get("pct") or 0),
                       "error": models_state.get("error")},
            "ffmpeg": bool(faces_index.find_ffmpeg()),
            "counts": {"persons": int(row["persons"]),
                       "faces": int(row["faces"]),
                       "unassigned": int(row["unassigned"]),
                       "videos": int(row["videos"])},
            "running": running,
            "reason": reason,
            "running_reason": running_reason,
            "progress": {"done": int(state.get("done") or 0),
                         "total": int(state.get("total") or 0),
                         "path": str(state.get("path") or ""),
                         "frames": int(state.get("frames") or 0),
                         "faces": int(state.get("faces") or 0)},
            "summary": state.get("summary"),
            "error": state.get("error"),
        }

    def faces_enable(self, request=None) -> dict:
        """Включить распознавание лиц: только у машины сервера и с согласием.

        Биометрия - особая категория, поэтому включение решает человек у
        сервера - тот же гейт, что у согласия «что уходит наружу» и кода
        привязки (app/http/context.py: процесс сервера или HTTP с loopback
        этой машины и правом server_config), а не удалённый клиент с любым
        правом. Веса моделей проверяются до согласия: без них включение
        было бы «успехом», а индекс упал бы на первом видео, поэтому отказ
        называет причину и НЕ пишет дату согласия. Согласие само не
        появляется: без biometrics_ok - отказ с названной причиной, а
        явный флаг человека из диалога (`biometrics: true`) фиксирует дату
        через app/legal.py - один раз, повтор её не откатывает. Выключение
        и удаление данных удалённо разрешены (faces_disable, person_delete,
        faces_wipe_all).
        """
        request = request or {}
        if not serve_context.server_side():
            return {"ok": False, "code": "window",
                    "error": i18n_mod.t("faces.denied.remote", "ru")}
        if _missing_models():
            return {"ok": False, "model_present": False,
                    "error": i18n_mod.t("faces.model_missing", "ru")}
        consent_at = str(legal_mod.state().get("biometrics_ok") or "")
        explicit = bool(request.get("biometrics") or request.get("biometrics_ok")
                        or request.get("consent"))
        if not consent_at and not explicit:
            return {"ok": False, "need_consent": True, "consent": False,
                    "error": i18n_mod.t("faces.denied.consent", "ru")}
        if not consent_at:
            # Явное действие человека из диалога - единственный путь
            # появления даты; legal.accept пишет её один раз.
            consent_at = str(legal_mod.accept(
                biometrics=True).get("biometrics_ok") or "")
        legal_mod.set_faces_enabled(True)
        self._log(f"Распознавание лиц включено (согласие на биометрию "
                  f"{consent_at})")
        return {"ok": True, "enabled": True, "consent": True,
                "consent_at": consent_at}

    def faces_disable(self, request=None) -> dict:
        """Выключить распознавание лиц, НЕ удаляя данные.

        Доступно и удалённому клиенту (право sources): выключение только
        останавливает использование. Лица, эмбеддинги, кропы и дата
        согласия остаются; удалить их можно по человеку (person_delete)
        или все сразу (faces_wipe_all).
        """
        facts = legal_mod.set_faces_enabled(False)
        self._log("Распознавание лиц выключено: данные сохранены")
        return {"ok": True, "enabled": False,
                "consent": bool(facts.get("biometrics_ok")),
                "consent_at": str(facts.get("biometrics_ok") or "")}

    # ------------------------------------------------------------------ #
    #  Индексация: фоновый воркер по кнопке (не авто-старт после скана)
    # ------------------------------------------------------------------ #

    def _faces_state(self) -> dict:
        """Живое состояние воркера лиц; создаётся лениво (вызывать под _lock).

        Api не заводит поля в конструкторе окна: модуль сам заботится о
        своих атрибутах, чтобы не менять app/gui.py ради одного домена.
        """
        state = getattr(self, "_faces", None)
        if state is None:
            state = {"running": False, "done": 0, "total": 0, "path": "",
                     "frames": 0, "faces": 0, "summary": None, "error": None}
            self._faces = state
            self._faces_stop = threading.Event()
            self._faces_thread: threading.Thread | None = None
        return state

    # ------------------------------------------------------------------ #
    #  Установка весов моделей: фоновый воркер по кнопке (как ffmpeg)
    # ------------------------------------------------------------------ #

    def _faces_models_state(self) -> dict:
        """Живое состояние установки моделей; создаётся лениво (под _lock)."""
        state = getattr(self, "_faces_models", None)
        if state is None:
            state = {"running": False, "phase": "", "pct": 0, "error": None}
            self._faces_models = state
            self._faces_models_stop = threading.Event()
            self._faces_models_thread: threading.Thread | None = None
        return state

    def faces_models_start(self, request=None) -> dict:
        """Скачать и поставить веса моделей лиц в профиль - явная кнопка.

        Сеть трогает только app/faces_models.py: пины (размер и sha256),
        staging и атомарная подмена папки - там. Здесь - фон, прогресс в
        faces_status (поле models) и честные ответы: уже стоят - already
        без сети; идёт - отказ; поток не поднялся - отказ. Право цели -
        server_config: качает машина сервера.
        """
        if faces_models_mod.model_present(_models_dir()):
            with self._lock:
                self._faces_models_state().update(
                    running=False, phase="found", pct=100, error=None)
            return {"ok": True, "already": True, "model_present": True}
        with self._lock:
            state = self._faces_models_state()
            if state.get("running"):
                return {"ok": False, "error": "Установка моделей лиц уже идёт"}
            state.update(running=True, phase="start", pct=0, error=None)
            self._faces_models_stop.clear()
            thread = threading.Thread(target=self._faces_models_worker,
                                      name="omnistash-face-models", daemon=True)
            self._faces_models_thread = thread
        self._log("Установка моделей лиц запущена")
        try:
            thread.start()
        except RuntimeError as exc:  # поток не поднялся - честный отказ
            with self._lock:
                state.update(running=False, phase="error", error=str(exc))
            return {"ok": False, "error": f"поток не запустился: {exc}"}
        return {"ok": True}

    def faces_models_stop(self, request=None) -> dict:
        """Отменить установку моделей (staging убирает воркер)."""
        with self._lock:
            state = self._faces_models_state()
            thread = self._faces_models_thread
        if not state.get("running") or thread is None or not thread.is_alive():
            return {"ok": False, "error": "Установка моделей лиц не идёт"}
        self._faces_models_stop.set()
        self._log("Остановка установки моделей лиц запрошена")
        return {"ok": True}

    def _faces_models_worker(self) -> None:
        """Фон: install(...) с прогрессом; итог - в состоянии models."""
        def progress(phase: str, pct: float) -> None:
            with self._lock:
                self._faces_models_state().update(phase=phase, pct=int(pct))

        try:
            path = faces_models_mod.install(progress=progress, log=self._log,
                                            stop=self._faces_models_stop)
        except faces_models_mod.InstallCancelled:
            with self._lock:
                self._faces_models_state().update(
                    running=False, phase="cancelled", pct=0)
            self._log("Установка моделей лиц отменена")
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            with self._lock:
                self._faces_models_state().update(
                    running=False, phase="error", error=str(exc))
            self._log(f"Модели лиц не установлены: {exc}")
        else:
            with self._lock:
                self._faces_models_state().update(
                    running=False, phase="done", pct=100, error=None)
            self._log(f"Модели лиц готовы: {path}")

    def faces_index_start(self, request=None) -> dict:
        """Запустить индексацию лиц в фоне - явная кнопка, не авто-старт.

        Почему кнопка: биометрия - особая категория, и тяжёлый прогон не
        должен начинаться сам после каждого скана; человек решает, когда
        грузить модели и считать лица. Гейты названы: без даты согласия
        (biometrics_ok) и без включения отказ перечисляет, чего не
        хватает; веса моделей проверяются ещё раз - их могли убрать после
        faces_enable. Замок - общий self._busy (как у скана/переноса), а
        не строки очереди: второй тяжёлый прогон поверх первого не идёт.
        """
        facts = legal_mod.state()
        consent_at = str(facts.get("biometrics_ok") or "")
        if not consent_at:
            return {"ok": False, "need_consent": True, "consent": False,
                    "error": i18n_mod.t("faces.denied.consent", "ru")}
        if not facts.get("faces_enabled"):
            return {"ok": False, "enabled": False,
                    "error": "Распознавание лиц выключено: включите его "
                             "(faces_enable) перед индексацией"}
        if _missing_models():
            return {"ok": False, "model_present": False,
                    "error": i18n_mod.t("faces.model_missing", "ru")}
        with self._lock:
            state = self._faces_state()
            if state.get("running"):
                return {"ok": False, "error": "Индексация лиц уже идёт"}
            if self._busy:
                return {"ok": False, "busy": True,
                        "error": "Занято: идёт другая тяжёлая операция - "
                                 "дождитесь её конца"}
            self._faces_stop.clear()
            state.update({"running": True, "done": 0, "total": 0, "path": "",
                          "frames": 0, "faces": 0, "summary": None,
                          "error": None})
            self._busy = True
            self._status = "Индексация лиц…"
            thread = threading.Thread(target=self._faces_index_worker,
                                      name="omnistash-faces", daemon=True)
            self._faces_thread = thread
        self._log("Индексация лиц запущена")
        try:
            thread.start()
        except RuntimeError as exc:  # поток не поднялся - честный отказ
            with self._lock:
                state.update({"running": False, "error": str(exc)})
                self._busy = False
                self._status = "Ошибка индексации лиц"
            return {"ok": False, "error": f"поток не запустился: {exc}"}
        return {"ok": True}

    def faces_index_stop(self, request=None) -> dict:
        """Попросить индексацию лиц остановиться между файлами/кадрами.

        Текущий файл не пишется половиной: app/faces_index.py бросает
        IndexCancelled до записи, а запись файла - одна транзакция.
        """
        with self._lock:
            state = self._faces_state()
            thread = self._faces_thread
        if not state.get("running") or thread is None or not thread.is_alive():
            return {"ok": False, "error": "Индексация лиц не идёт"}
        self._faces_stop.set()
        self._log("Индексация лиц остановлена пользователем")
        return {"ok": True}

    def _faces_progress(self, tick: dict) -> None:
        """Тик воркера -> poll-снимок: done/total, путь, кадры и лица."""
        with self._lock:
            state = self._faces_state()
            state.update({"done": int(tick.get("done") or 0),
                          "total": int(tick.get("total") or 0),
                          "path": str(tick.get("file") or ""),
                          "frames": int(tick.get("frames") or 0),
                          "faces": int(tick.get("faces") or 0)})
            self._status = (f"Индексация лиц {state['done']}/"
                            f"{state['total']}")

    def _faces_report_text(self, report: dict) -> str:
        """Короткий итог прогона строкой: файлы, лица, кадры, ошибки."""
        parts = [f"файлов {report['files_total']}",
                 f"проиндексировано {report['files_indexed']}",
                 f"пропущено {report['files_skipped']}"]
        if report["tracks"]:
            parts.append(f"лиц {report['tracks']}")
        if report["frames"]:
            parts.append(f"кадров {report['frames']}")
        if report["files_failed"]:
            parts.append(f"ошибок {report['files_failed']}")
        if report["ffmpeg"] is None:
            parts.append("ffmpeg не найден: видео пропущено")
        return ", ".join(parts)

    def _faces_stats(self, report: dict) -> dict:
        """Итоги index_files для журнала runs: числа и причины, без путей."""
        return {
            "files_total": report["files_total"],
            "files_indexed": report["files_indexed"],
            "files_skipped": report["files_skipped"],
            "files_failed": report["files_failed"],
            "frames": report["frames"], "faces": report["faces"],
            "tracks": report["tracks"], "dedup": report["dedup"],
            "model_changed": report["model_changed"],
            "cancelled": report["cancelled"],
            "ffmpeg": report["ffmpeg"],
            "errors": [item["reason"] for item in report["errors"]],
        }

    def _face_crops(self):
        """crops= для faces_index: кадр -> кроп в кэше профиля под LRU-потолком."""
        folder = faces_mod.crops_dir()

        def write(data, bbox):
            return faces_mod.crop_frame_to_cache(
                data, bbox, folder, faces_mod.CROPS_LRU_BYTES)
        return write

    def _faces_index_worker(self) -> None:
        """Фон: отбор файлов, модели один раз, index_files, итог в runs.

        Ошибки моделей и весов называются в summary (а не тонут в «лиц
        нет»); ошибки ffmpeg по файлам собирает сам index_files и они
        попадают в журнал. При закрытии Api прогон останавливается тем же
        стоп-событием (faces_index.StopSignal) и журнал уже не пишется.
        """
        started = time.time()
        run_id = 0
        report: dict | None = None
        error = ""
        closing = getattr(self, "_closing", None)
        stop = faces_index.StopSignal(self._faces_stop, closing)
        try:
            run_id = repo.start_run(self.db.conn, "faces")
            rows = faces_index.library_files(self.db.conn)
            with self._lock:
                self._faces["total"] = len(rows)
            if rows:
                # Модели - один раз на прогон, не на файл: загрузка
                # YuNet+SFace дороже самих кадров.
                models = faces_mod.FaceModels.load(_models_dir())
                # Кроп-кэш Ф3 подключён здесь, а не только в тестах:
                # get_face_thumbs отдаёт обложки людей из faces.crop_path.
                report = faces_index.index_files(
                    self.db.conn, rows, models, stop=stop,
                    progress=self._faces_progress, crops=self._face_crops())
        except faces_mod.FaceError as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            error = f"{type(exc).__name__}: {exc}"
            self._log("Индексация лиц упала: "
                      + traceback.format_exc(limit=3))

        if error:
            summary = "Ошибка: " + error
            status = "Ошибка индексации лиц"
        elif report is None:
            summary = "Нечего индексировать: подходящих файлов нет"
            status = "Готово"
        elif report["cancelled"]:
            summary = "Остановлено: " + self._faces_report_text(report)
            status = "Остановлено"
        else:
            summary = "Готово: " + self._faces_report_text(report)
            status = "Готово"

        with self._lock:
            self._faces.update({"running": False, "path": "",
                                "summary": summary,
                                "error": error or None})
            self._busy = False
            self._status = status
        if run_id and not (closing is not None and closing.is_set()):
            try:
                if error:
                    stats: dict = {"error": error}
                elif report is None:
                    stats = {"files_total": 0, "cancelled": False}
                else:
                    stats = self._faces_stats(report)
                stats["duration_s"] = round(time.time() - started, 3)
                repo.finish_run(self.db.conn, run_id, stats)
            except Exception as exc:  # noqa: BLE001 - журнал не роняет воркер
                self._log(f"Журнал индексации лиц не закрыт: {exc}")
        if report is not None:
            for item in report["errors"][:5]:
                self._log(f"Лица: {item['file']}: {item['reason']}")
        self._log(summary)

    def people_list(self, request=None) -> dict:
        """Люди с числом лиц и флагом взрослости (обложку отдаёт кроп).

        hidden возвращается полем, а не прячет строку: список решает окно.
        """
        conn = self.db.conn
        counts = {int(row["person_id"]): int(row["n"]) for row in conn.execute(
            "SELECT person_id, COUNT(*) AS n FROM faces "
            "WHERE person_id IS NOT NULL GROUP BY person_id")}
        adult = _adult_person_ids(conn)
        people = []
        for row in conn.execute(
                "SELECT id, name, hidden, cover_face_id FROM persons "
                "ORDER BY id"):
            person_id = int(row["id"])
            people.append({
                "id": person_id,
                "name": row["name"],
                "hidden": bool(row["hidden"]),
                "faces": counts.get(person_id, 0),
                "adult": person_id in adult,
                "cover_face_id": row["cover_face_id"],
            })
        return {"ok": True, "people": people}

    def person_get(self, request=None) -> dict:
        """Карточка человека: поля, флаг взрослости и его лица без путей.

        crop_path наружу не уходит: файл кропа - локальный путь профиля,
        клиент получает только флаг has_crop и сам кроп через
        get_face_thumbs.
        """
        request = request or {}
        person_id, error = _positive(request, ("id", "person_id"), "id человека")
        if error:
            return error
        conn = self.db.conn
        row = conn.execute(
            "SELECT id, name, hidden, cover_face_id FROM persons WHERE id=?",
            (person_id,)).fetchone()
        if row is None:
            return {"ok": False, "error": f"человека {person_id} нет"}
        faces = [{
            "id": int(face["id"]),
            "video_id": int(face["video_id"]),
            "frame_ts": face["frame_ts"],
            "bbox": _bbox(face["bbox_json"]),
            "det_score": face["det_score"],
            "assigned_by": face["assigned_by"],
            "has_crop": bool(face["crop_path"]),
        } for face in conn.execute(
            "SELECT id, video_id, frame_ts, bbox_json, det_score, "
            "assigned_by, crop_path FROM faces WHERE person_id=? ORDER BY id",
            (person_id,))]
        adult = person_id in _adult_person_ids(conn, (person_id,))
        return {"ok": True,
                "person": {"id": person_id, "name": row["name"],
                           "hidden": bool(row["hidden"]),
                           "cover_face_id": row["cover_face_id"],
                           "faces": len(faces), "adult": adult},
                "faces": faces}

    def get_face_thumbs(self, request=None) -> dict:
        """Пачка кропов лиц как data-URI: {"thumbs": {face_id: data}}.

        Право - read (обложки - чтение, не байты медиа). Лимиты: число id
        (тот же THUMB_BATCH_LIMIT, что у get_thumbs) и суммарный размер
        отдаваемых кропов (FACE_THUMBS_MAX_BYTES); сверх любого - честный
        отказ, пусть окно дробит само. Кропы лиц со взрослой площадки не
        отдаются до подтверждения 18+ (тот же adult_confirm, что у
        массовых операций): гейт решает по платформе видео каждого лица,
        а не только по человеку; пути файлов в ответ не попадают никогда.
        """
        request = request or {}
        try:
            ids = _id_list(request)
        except (TypeError, ValueError):
            return {"ok": False, "error": "некорректный список id"}
        if not ids:
            return {"ok": True, "thumbs": {}}
        # Константы и помощник живы в app/gui.py: импорт в вызове, не сверху -
        # gui импортирует этот миксин, цикл на загрузке недопустим.
        from ..gui import THUMB_BATCH_LIMIT, _thumb_data_uri
        if len(ids) > THUMB_BATCH_LIMIT:
            return {"ok": False,
                    "error": f"слишком много id за раз: {len(ids)} "
                             f"(максимум {THUMB_BATCH_LIMIT})"}
        marks = ",".join("?" * len(ids))
        # Платформа - у каждого лица своя (JOIN videos): гейт ниже решает
        # по ней, а не только по человеку запрошенных лиц.
        rows = self.db.conn.execute(
            f"SELECT f.id, f.crop_path, f.person_id, v.platform AS platform "
            f"FROM faces f LEFT JOIN videos v ON v.id = f.video_id "
            f"WHERE f.id IN ({marks}) ORDER BY f.id", ids).fetchall()
        gate = self._face_adult_gate(rows)
        if gate:
            return gate
        thumbs = {}
        total = 0
        for row in rows:
            if not row["crop_path"]:
                continue
            data = _thumb_data_uri(row["crop_path"])
            if not data:
                continue
            # data-URI - ASCII: длина строки и есть байты ответа.
            total += len(data)
            if total > FACE_THUMBS_MAX_BYTES:
                return {"ok": False,
                        "error": "слишком большой суммарный размер кропов: "
                                 f"максимум {FACE_THUMBS_MAX_BYTES} байт "
                                 "за раз - запросите меньше лиц"}
            thumbs[str(row["id"])] = data
        return {"ok": True, "thumbs": thumbs}

    def _face_adult_gate(self, rows) -> dict | None:
        """Гейт 18+ для кропов: None - можно, иначе отказ с adult_confirm.

        Каждое лицо гейтится по платформе СВОЕГО видео (faces JOIN videos):
        лицо без человека и лицо смешанного человека со взрослой площадки
        тоже не отдаются без adult_ok. Взрослость человека (все его лица на
        взрослых площадках) - дополнительная проверка, а не единственная.
        """
        if not rows:
            return None
        if legal_mod.state().get("adult_ok"):
            return None
        adult_platforms = _adult_platform_ids()
        adult_faces = [row for row in rows
                       if str(row["platform"] or "") in adult_platforms]
        person_ids = [int(row["person_id"]) for row in rows
                      if row["person_id"] is not None]
        adult_people = _adult_person_ids(self.db.conn, person_ids)
        if not adult_faces and not adult_people:
            return None
        self._log(f"Кропы лиц: {len(adult_faces)} со взрослой площадки "
                  f"(взрослых людей {len(adult_people)}) - нужно "
                  "подтверждение 18+")
        return {"ok": False, "adult_confirm": True,
                "error": "Лица со взрослой площадки: подтвердите, "
                         "что вам есть 18 лет"}

    # ------------------------------------------------------------------ #
    #  Правки: имя, скрытие, привязка лица
    # ------------------------------------------------------------------ #

    def person_rename(self, request=None) -> dict:
        """Назвать человека: пустое имя снова делает его безымянным."""
        request = request or {}
        person_id, error = _positive(request, ("id", "person_id"), "id человека")
        if error:
            return error
        return self._faces_apply(
            f"Человек {person_id}: имя {request.get('name')!r}",
            lambda: faces_cluster.rename_person(self.db.conn, person_id,
                                                request.get("name")))

    def person_hide(self, request=None) -> dict:
        """Скрыть (по умолчанию) или показать человека в списках."""
        request = request or {}
        person_id, error = _positive(request, ("id", "person_id"), "id человека")
        if error:
            return error
        hidden = bool(request.get("hidden", True))
        return self._faces_apply(
            f"Человек {person_id}: {'скрыт' if hidden else 'показан'}",
            lambda: faces_cluster.hide_person(self.db.conn, person_id, hidden))

    def face_assign(self, request=None) -> dict:
        """Привязать лицо к человеку вручную (assigned_by='human')."""
        request = request or {}
        face_id, error = _positive(request, ("face_id", "id"), "id лица")
        if error:
            return error
        person_id, error = _positive(request, ("person_id",), "id человека")
        if error:
            return error
        return self._faces_apply(
            f"Лицо {face_id} -> человек {person_id}",
            lambda: faces_cluster.face_assign(self.db.conn, face_id, person_id))

    def face_unassign(self, request=None) -> dict:
        """Вернуть лицо в авто-пул: person_id NULL, assigned_by='cluster'."""
        request = request or {}
        face_id, error = _positive(request, ("face_id", "id"), "id лица")
        if error:
            return error
        return self._faces_apply(
            f"Лицо {face_id} отвязано",
            lambda: faces_cluster.face_unassign(self.db.conn, face_id))

    # ------------------------------------------------------------------ #
    #  Источники: пересборка групп, слияние/разделение/удаление, стирание
    # ------------------------------------------------------------------ #

    def faces_recluster(self, request=None) -> dict:
        """Пересобрать людей: mode 'rebuild' (по умолчанию) или 'cluster'.

        rebuild привязывает кластеры к существующим людям, cluster создаёт
        только новых безымянных; ручные привязки не двигаются в обоих.
        """
        request = request or {}
        mode = str(request.get("mode") or "rebuild")
        if mode == "cluster":
            action = "Лица: кластеризация непривязанных"
            work = lambda: faces_cluster.cluster_unassigned(self.db.conn)
        elif mode == "rebuild":
            action = "Лица: пересборка групп"
            work = lambda: faces_cluster.rebuild_groups(self.db.conn)
        else:
            return {"ok": False,
                    "error": f"неизвестный режим пересборки: {mode}"}
        return self._faces_apply(action, work)

    def person_merge(self, request=None) -> dict:
        """Слить человека source в target: лица переезжают, source удаляется."""
        request = request or {}
        source, error = _positive(request, ("source", "source_id"),
                                 "id источника")
        if error:
            return error
        target, error = _positive(request, ("target", "target_id"),
                                 "id цели")
        if error:
            return error
        return self._faces_apply(
            f"Люди: слияние {source} -> {target}",
            lambda: faces_cluster.merge_persons(self.db.conn, source, target))

    def person_split(self, request=None) -> dict:
        """Отделить лица от человека: в нового безымянного или target_person_id."""
        request = request or {}
        person_id, error = _positive(request, ("id", "person_id"), "id человека")
        if error:
            return error
        try:
            face_ids = _id_list(request, "face_ids")
        except (TypeError, ValueError):
            return {"ok": False,
                    "error": "некорректный список face_ids: нужны целые id"}
        target = request.get("target_person_id")
        target_person_id = None
        if target is not None and target != "":
            try:
                target_person_id = int(target)
            except (TypeError, ValueError):
                return {"ok": False,
                        "error": "Некорректный target_person_id: нужно целое число"}
            if target_person_id <= 0:
                return {"ok": False, "error": "Не указан target_person_id"}
        return self._faces_apply(
            f"Человек {person_id}: отделено лиц {len(face_ids)}",
            lambda: faces_cluster.split_person(
                self.db.conn, person_id, face_ids,
                target_person_id=target_person_id))

    def person_delete(self, request=None) -> dict:
        """Удалить человека: его лица возвращаются в авто-пул, не пропадают."""
        request = request or {}
        person_id, error = _positive(request, ("id", "person_id"), "id человека")
        if error:
            return error
        return self._faces_apply(
            f"Человек {person_id} удалён",
            lambda: faces_cluster.delete_person(self.db.conn, person_id))

    def faces_wipe_all(self, request=None) -> dict:
        """Стереть ВСЕ лица, людей, кэш скана и кропы: нужен ввод-подтверждение.

        Кропы на диске удаляются вместе со строками (файлы только из папки
        кэша профиля): «биометрия при удалении стирается полностью», а не
        оставляет JPEG-сирот.
        """
        request = request or {}
        confirm = request.get("confirm")
        typed = str(confirm or "").strip().upper()
        if confirm is not True and typed != WIPE_CONFIRM:
            return {"ok": False, "needs_confirm": WIPE_CONFIRM,
                    "error": "Стирание всех лиц необратимо: введите "
                             f"«{WIPE_CONFIRM}» для подтверждения"}
        return self._faces_apply(
            "Лица: все данные стёрты",
            lambda: faces_cluster.wipe_all(
                self.db.conn, crops_dir=faces_mod.crops_dir()))
