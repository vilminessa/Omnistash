"""Домен bulk: помощники массовых операций (M17).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует BulkMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

from .. import repo


class BulkMixin:
    """Помощники массовых операций (M17)."""

    def _bulk_selection(self, request) -> tuple[list[int], str | None]:
        """(id-шники группы, ошибка). Группа - мультивыбор ИЛИ папка.

        collection_id вместо ids даёт те же эндпоинты без выделения строк
        («Скачать всё» в папке). Дубли и нули убираем: Set из окна уже чист,
        но повторный вызов или кривый запрос не должен удваивать работу.

        Лимит проверяется только для явного списка из окна. Папка целиком
        может быть больше лимита - её операция выполняется частями
        (см. _bulk_chunks), иначе «Скачать всё» в папке выше лимита было бы
        навсегда невозможно.
        """
        request = request or {}
        raw = request.get("ids")
        from_collection = raw is None and bool(request.get("collection_id"))
        if from_collection:
            raw = repo.collection_ids(self.db.conn,
                                      int(request.get("collection_id") or 0))
        try:
            ids = [int(v) for v in raw or []]
        except (TypeError, ValueError):
            return [], "Некорректный список id"
        ids = list(dict.fromkeys(v for v in ids if v > 0))
        if not ids:
            return [], "Ничего не выбрано"
        if not from_collection and len(ids) > repo.BULK_LIMIT:
            return [], (f"Группа слишком большая: {len(ids)} строк, "
                        f"лимит {repo.BULK_LIMIT} - разбейте на части")
        return ids, None

    def _bulk_chunks(self, ids: list[int]) -> list[list[int]]:
        """Разбить группу на части по лимиту репо (одна часть для обычной группы).

        Каждая часть - отдельный вызов репо, сводки сводятся вместе: человек
        видит «сделано / пропущено с причиной» по всей папке, а не по первой
        части.
        """
        limit = repo.BULK_LIMIT
        return [ids[start:start + limit] for start in range(0, len(ids), limit)]

    @staticmethod
    def _merge_summaries(parts: list[dict]) -> dict:
        """Свести сводки частей одной операции: числа складываются, причины - вместе."""
        out: dict = {}
        for part in parts:
            for key, value in part.items():
                if key == "reasons":
                    reasons = out.setdefault("reasons", {})
                    for why, count in (value or {}).items():
                        reasons[why] = reasons.get(why, 0) + int(count)
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    out[key] = out.get(key, 0) + value
                else:
                    out.setdefault(key, value)
        return out

    def _bulk_apply(self, action: str, ids: list[int], work):
        """Выполнить операцию по частям и сводить сводки (папка выше лимита).

        Ошибка любой части - отказ всей операции с честной строкой (окно
        увидит причину и сможет повторить мелкой группой).
        """
        parts = []
        for chunk in self._bulk_chunks(ids):
            part = self._bulk_guard(action, lambda chunk=chunk: work(chunk))
            if part.get("error"):
                return part
            parts.append(part)
        return self._merge_summaries(parts)

    def _refused(self, why: str, ids: list[int] | None = None) -> dict:
        """Отказ до записи: причина в журнале и в ответе окна.

        Никаких изменений не было - журнал должен это видеть, иначе «массовая
        операция» выглядела бы выполненной, когда человек её не подтвердил.
        """
        self._log(f"Массовая операция отклонена: {why}"
                  + (f" ({len(ids)} строк)" if ids else ""))
        return {"error": why}

    def _bulk_guard(self, action: str, work):
        """Общий отказ массовых операций: ошибка БД не должна ронять окно.

        Сводка важнее traceback: окно показывает причину и может повторить
        более мелкой группой.
        """
        try:
            return work()
        except Exception as exc:  # noqa: BLE001 - честная строка вместо падения
            self._log(f"{action}: {exc}")
            return {"error": f"Не удалось выполнить: {exc}"}
