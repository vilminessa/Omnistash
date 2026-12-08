"""Relay: политика ретрансляции - можно ли отдать файл по чужой просьбе.

Ретранслятор (relay) - участник, который по запросу другого участника
качает файл своей очередью и отдаёт его mesh-путём. Он посредник, поэтому
решение принимается по правилам, а не «по доброте»:

  * только свой файл - строка есть в СВОЕЙ библиотеке с известным хешом
    (чужой архив по чужой просьбе не качается и не отдаётся);
  * только при принятых правилах - включение требует AUP
    (docs/ACCEPTABLE_USE.md; факт в app/legal.py, ключ aup_accepted_at);
  * квоты на запросчика - суточные файлы/объём и, опционально, месячный
    потолок (docs/mesh-platform.md §7: relay_daily_mb=1024,
    relay_daily_files=10); 0 у суточной квоты = сознательно закрыто;
  * всё решённое пишется в журнал (таблица relay_journal, миграция v14) -
    и выдачи, и отказы с причиной; журнал же источник счётчиков, поэтому
    перезапуск их не обнуляет, а ретеншн 90 дней ограничивает хранение.

Сеть здесь не живёт: модуль - ядро решения, которое relay-сервер вызовет
перед отдачей байтов. Сценарии - S-D1..S-D5 в docs/TEST-SCENARIOS.md.
"""

from __future__ import annotations

import time

from .. import legal

DEFAULT_DAILY_MB = 1024
DEFAULT_DAILY_FILES = 10
DEFAULT_MONTHLY_MB = 20480
JOURNAL_DAYS = 90
MIB = 1024 * 1024


def _int(config: dict, key: str, default: int) -> int:
    try:
        return int(config.get(key, default))
    except (TypeError, ValueError):
        return default


def _stamp(now: float) -> str:
    """UTC-метка ISO с Z: по ней считаются сутки и месяц квот."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def enabled(config: dict) -> tuple[bool, str]:
    """(включён, причина отказа). Включён = настройка + принятый AUP."""
    if not config.get("relay_enabled"):
        return False, "ретрансляция выключена"
    if not legal.state().get("aup_accepted_at"):
        return False, "нужно принять правила использования (AUP)"
    return True, ""


def _own_file(conn, remote_id: str) -> bool:
    """Строка своей библиотеки с известным хешом - то, что можно отдать."""
    row = conn.execute(
        "SELECT 1 FROM files f JOIN videos v ON v.id = f.video_id "
        "WHERE v.remote_id=? AND f.kind='video' "
        "AND f.hash IS NOT NULL AND f.hash<>'' LIMIT 1",
        (remote_id,)).fetchone()
    return row is not None


def usage(conn, *, requester: str, now: float | None = None) -> dict:
    """Израсходовано запросчиком: файлы/МиБ за UTC-сутки и МиБ за месяц."""
    now = time.time() if now is None else now
    stamp = _stamp(now)
    day, month = stamp[:10], stamp[:7]
    row = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(size),0) b FROM relay_journal "
        "WHERE requester=? AND decision='accepted' AND ts LIKE ?",
        (requester, day + "%")).fetchone()
    month_row = conn.execute(
        "SELECT COALESCE(SUM(size),0) b FROM relay_journal "
        "WHERE requester=? AND decision='accepted' AND ts LIKE ?",
        (requester, month + "%")).fetchone()
    return {"files_today": int(row["n"]), "bytes_today": int(row["b"]),
            "bytes_month": int(month_row["b"])}


def prune(conn, *, now: float | None = None,
          days: int = JOURNAL_DAYS) -> int:
    """Удалить записи старше ретеншна; вернуть число удалённых."""
    now = time.time() if now is None else now
    cutoff = _stamp(now - days * 24 * 3600)
    cur = conn.execute("DELETE FROM relay_journal WHERE ts < ?", (cutoff,))
    return int(cur.rowcount or 0)


def _record(conn, *, stamp: str, requester: str, remote_id: str,
            size: int, decision: str, reason: str) -> None:
    conn.execute(
        "INSERT INTO relay_journal "
        "(ts, requester, remote_id, size, decision, reason) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (stamp, requester, remote_id, size, decision, reason))


def admit(conn, *, requester: str, remote_id: str, size: int,
          config: dict, now: float | None = None) -> dict:
    """Решение по запросу + запись в журнал. Атомарно.

    Возвращает {"allowed", "reason", "files_today", "bytes_today",
    "limit_files", "limit_mb"}: отказ всегда назван причиной, а не молчанием.
    Решение и запись идут в одной транзакции BEGIN IMMEDIATE - два
    одновременных запроса не могут оба увидеть свободную квоту.
    """
    now = time.time() if now is None else now
    stamp = _stamp(now)
    requester = str(requester or "").strip()
    remote_id = str(remote_id or "").strip()
    try:
        size = max(0, int(size))
    except (TypeError, ValueError):
        size = 0
    limit_mb = max(0, _int(config, "relay_daily_mb", DEFAULT_DAILY_MB))
    limit_files = max(0, _int(config, "relay_daily_files", DEFAULT_DAILY_FILES))
    limit_month = max(0, _int(config, "relay_monthly_mb", DEFAULT_MONTHLY_MB))

    own_tx = not conn.in_transaction
    if own_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        prune(conn, now=now)
        used = usage(conn, requester=requester or "-", now=now)
        result = {"allowed": False, "reason": "", **used,
                  "limit_files": limit_files, "limit_mb": limit_mb}

        on, why = enabled(config)
        if not requester:
            result["reason"] = "не назван запросчик"
            decision = "declined"
        elif not on:
            result["reason"] = why
            decision = "declined"
        elif not remote_id or not _own_file(conn, remote_id):
            result["reason"] = "файла нет в своей библиотеке"
            decision = "declined"
        elif limit_files <= 0 or used["files_today"] >= limit_files:
            result["reason"] = (f"квота исчерпана: файлов за сутки "
                                f"{used['files_today']}/{limit_files}")
            decision = "quota"
        elif used["bytes_today"] + size > limit_mb * MIB:
            result["reason"] = (f"квота исчерпана: объём за сутки "
                                f"{used['bytes_today'] / MIB:.1f}"
                                f"/{limit_mb} МиБ")
            decision = "quota"
        elif limit_month and used["bytes_month"] + size > limit_month * MIB:
            result["reason"] = (f"квота исчерпана: месяц "
                                f"{used['bytes_month'] / MIB:.1f}"
                                f"/{limit_month} МиБ")
            decision = "quota"
        else:
            result["allowed"] = True
            decision = "accepted"
            # Ответ описывает состояние ПОСЛЕ решения: только что отданный
            # файл уже считается в квоте.
            result.update(files_today=used["files_today"] + 1,
                          bytes_today=used["bytes_today"] + size,
                          bytes_month=used["bytes_month"] + size)

        _record(conn, stamp=stamp, requester=requester or "-",
                remote_id=remote_id, size=size, decision=decision,
                reason=result["reason"])
        if own_tx:
            conn.execute("COMMIT")
        return result
    except BaseException:
        if own_tx:
            try:
                conn.execute("ROLLBACK")
            except Exception:  # noqa: BLE001 - битый коннект уже мёртв
                pass
        raise


def journal(conn, *, requester: str | None = None,
            limit: int = 100) -> list[dict]:
    """Последние решения (новые сверху), при желании - одного запросчика."""
    if requester:
        rows = conn.execute(
            "SELECT * FROM relay_journal WHERE requester=? "
            "ORDER BY id DESC LIMIT ?", (requester, int(limit))).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM relay_journal ORDER BY id DESC LIMIT ?",
            (int(limit),)).fetchall()
    return [dict(row) for row in rows]
