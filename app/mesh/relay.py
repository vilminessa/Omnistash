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

Канал запроса (POST /request в app/mesh/server.py) тоже решается здесь:
request_message - канон подписанного запроса (клиент подписывает то же
самое), accept - admit + постановка строки в очередь, cancel - «Отклонить»
(снять relay-строку и записать отказ), decline - запись отказа в журнал
для решений, принятых до/вне admit.
"""

from __future__ import annotations

import sqlite3
import time

from .. import legal

DEFAULT_DAILY_MB = 1024
DEFAULT_DAILY_FILES = 10
DEFAULT_MONTHLY_MB = 20480
JOURNAL_DAYS = 90
MIB = 1024 * 1024
# Окно подписи запроса /request: анти-replay. ts - секунды UNIX, окно
# симметричное (часы запросчика могут отставать не меньше, чем спешить).
WINDOW_SECONDS = 300
# Сколько помним использованные nonce: два окна подписи - запрос старше
# окна и так отвергается по ts, значит и nonce уже не нужен.
NONCE_TTL_S = WINDOW_SECONDS * 2
# Потолок отказов для requester="-": подпись таких запросов не доказана,
# и неаутентифицированный поток не должен растить журнал без предела.
DECLINED_ANON_LIMIT = 500
# Общий потолок НЕ-выдач: новый ключ на каждый запрос не должен растить
# журнал бесконечно (выдачи не трогаются - по ним считаются квоты).
JOURNAL_DECLINED_LIMIT = 5000
# Потолок запомненных nonce: подпись бесплатна, и поток запросов не должен
# раздувать таблицу между чистками по TTL.
NONCE_LIMIT = 20000
# Префикс канона подписи: запрос, подписанный для другого маршрута, не
# должен сойтись здесь, даже если поля совпали.
REQUEST_PREFIX = "omnistash-relay-request-v1"
MAX_REMOTE_ID = 128
NONCE_MIN = 16
NONCE_MAX = 64


def request_message(remote_id: str, size: int, ts: int, nonce: str) -> bytes:
    """Канон подписанного запроса /request: префикс и поля по строкам.

    Подписывается ровно эта строка, а не JSON: порядок ключей и пробелы
    в теле тогда не важны, а сервер собирает её из уже проверенных полей.
    remote_id не содержит пробельных символов (проверяется при приёме) -
    иначе граница полей была бы неоднозначной. nonce (hex) делает каждый
    запрос одноразовым: повтор той же подписи в окне отвергается.
    """
    return (f"{REQUEST_PREFIX}\n{remote_id}\n{int(size)}\n{int(ts)}\n"
            f"{nonce}").encode("utf-8")


def nonce_ok(nonce) -> bool:
    """nonce запроса: hex-строка разумной длины (одноразовый маркер)."""
    text = str(nonce or "")
    return (NONCE_MIN <= len(text) <= NONCE_MAX
            and all(ch in "0123456789abcdef" for ch in text))


def prune_nonces(conn, *, now: float | None = None,
                 limit: int | None = None) -> int:
    """Забыть nonce старше окна: реплей такого запроса режет проверка ts.

    Сверх TTL действует потолок размера: подпись запроса бесплатна, и
    поток уникальных nonce внутри окна иначе рос бы без предела. При
    переполнении уходят самые старые записи (их окно ближе всего к концу).
    """
    now = time.time() if now is None else now
    cutoff = _stamp(now - NONCE_TTL_S)
    cur = conn.execute("DELETE FROM relay_nonces WHERE ts < ?", (cutoff,))
    limit = NONCE_LIMIT if limit is None else max(0, int(limit))
    count = int(conn.execute(
        "SELECT COUNT(*) FROM relay_nonces").fetchone()[0])
    extra = count - limit
    if extra > 0:
        conn.execute(
            "DELETE FROM relay_nonces WHERE rowid IN ("
            "SELECT rowid FROM relay_nonces ORDER BY ts, rowid LIMIT ?)",
            (extra,))
    return int(cur.rowcount or 0)


def remember_nonce(conn, nonce: str, *, now: float | None = None) -> bool:
    """Отметить nonce использованным; False - он уже был (повтор запроса).

    Хранилище - таблица relay_nonces в рабочей базе (миграция v18): она
    общая для потоков сервера, переживает перезапуск и не требует
    отдельного файла. Здесь только запись: схему создаёт миграция.
    """
    prune_nonces(conn, now=now)
    try:
        conn.execute("INSERT INTO relay_nonces (nonce, ts) VALUES (?, ?)",
                     (str(nonce), _stamp(time.time() if now is None else now)))
    except sqlite3.IntegrityError:
        return False
    return True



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


def usage(conn, *, requester: str, source: str | None = None,
          now: float | None = None) -> dict:
    """Израсходовано запросчиком: файлы/МиБ за UTC-сутки и МиБ за месяц.

    Считается ДВАЖДЫ - по ключу и по адресу источника: ключ бесплатен
    (новый на каждый запрос обходил бы квоту), а адрес менять дорого.
    Честный TOFU-участник с одним ключом видит те же лимиты, что раньше;
    source_files_today/... - счётчики адреса (0, если адрес не назван).
    """
    now = time.time() if now is None else now
    stamp = _stamp(now)
    day, month = stamp[:10], stamp[:7]

    def totals(column: str, value: str) -> dict:
        if not value:
            return {"files_today": 0, "bytes_today": 0, "bytes_month": 0}
        row = conn.execute(
            f"SELECT COUNT(*) n, COALESCE(SUM(size),0) b FROM relay_journal "
            f"WHERE {column}=? AND decision='accepted' AND ts LIKE ?",
            (value, day + "%")).fetchone()
        month_row = conn.execute(
            f"SELECT COALESCE(SUM(size),0) b FROM relay_journal "
            f"WHERE {column}=? AND decision='accepted' AND ts LIKE ?",
            (value, month + "%")).fetchone()
        return {"files_today": int(row["n"]), "bytes_today": int(row["b"]),
                "bytes_month": int(month_row["b"])}

    by_key = totals("requester", str(requester or "-"))
    by_source = totals("source", str(source or ""))
    return {**by_key,
            "source_files_today": by_source["files_today"],
            "source_bytes_today": by_source["bytes_today"],
            "source_bytes_month": by_source["bytes_month"]}


def prune(conn, *, now: float | None = None,
          days: int = JOURNAL_DAYS) -> int:
    """Удалить записи старше ретеншна; вернуть число удалённых."""
    now = time.time() if now is None else now
    cutoff = _stamp(now - days * 24 * 3600)
    cur = conn.execute("DELETE FROM relay_journal WHERE ts < ?", (cutoff,))
    return int(cur.rowcount or 0)


def _record(conn, *, stamp: str, requester: str, remote_id: str,
            size: int, decision: str, reason: str,
            source: str = "") -> None:
    conn.execute(
        "INSERT INTO relay_journal "
        "(ts, requester, remote_id, size, decision, reason, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (stamp, requester, remote_id, size, decision, reason, source))


def admit(conn, *, requester: str, remote_id: str, size: int,
          config: dict, now: float | None = None,
          source: str = "") -> dict:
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
    source = str(source or "").strip()
    try:
        size = max(0, int(size))
    except (TypeError, ValueError, OverflowError):
        size = 0
    limit_mb = max(0, _int(config, "relay_daily_mb", DEFAULT_DAILY_MB))
    limit_files = max(0, _int(config, "relay_daily_files", DEFAULT_DAILY_FILES))
    limit_month = max(0, _int(config, "relay_monthly_mb", DEFAULT_MONTHLY_MB))

    own_tx = not conn.in_transaction
    if own_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        prune(conn, now=now)
        used = usage(conn, requester=requester or "-", source=source, now=now)
        result = {"allowed": False, "reason": "", **used,
                  "limit_files": limit_files, "limit_mb": limit_mb}
        # Квота - строже из двух счётчиков: новый ключ с того же адреса
        # не обнуляет израсходованное, а честный ключ не страдает.
        files_used = max(used["files_today"], used["source_files_today"])
        bytes_used = max(used["bytes_today"], used["source_bytes_today"])
        month_used = max(used["bytes_month"], used["source_bytes_month"])

        def where(source_used: int, key_used: int) -> str:
            return " (адрес источника)" if source_used > key_used else ""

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
        elif limit_files <= 0 or files_used >= limit_files:
            result["reason"] = (
                f"квота исчерпана: файлов за сутки {files_used}/"
                f"{limit_files}"
                + where(used["source_files_today"], used["files_today"]))
            decision = "quota"
        elif bytes_used + size > limit_mb * MIB:
            result["reason"] = (
                f"квота исчерпана: объём за сутки {bytes_used / MIB:.1f}"
                f"/{limit_mb} МиБ"
                + where(used["source_bytes_today"], used["bytes_today"]))
            decision = "quota"
        elif limit_month and month_used + size > limit_month * MIB:
            result["reason"] = (
                f"квота исчерпана: месяц {month_used / MIB:.1f}"
                f"/{limit_month} МиБ"
                + where(used["source_bytes_month"], used["bytes_month"]))
            decision = "quota"
        else:
            result["allowed"] = True
            decision = "accepted"
            # Ответ описывает состояние ПОСЛЕ решения: только что отданный
            # файл уже считается в квоте.
            result.update(files_today=used["files_today"] + 1,
                          bytes_today=used["bytes_today"] + size,
                          bytes_month=used["bytes_month"] + size,
                          source_files_today=used["source_files_today"] + 1,
                          source_bytes_today=used["source_bytes_today"] + size,
                          source_bytes_month=used["source_bytes_month"] + size)

        _record(conn, stamp=stamp, requester=requester or "-",
                remote_id=remote_id, size=size, decision=decision,
                reason=result["reason"], source=source)
        if not requester:
            _cap_anonymous(conn)
        if decision != "accepted":
            _cap_declined(conn)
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


def _cap_anonymous(conn) -> None:
    """Держать отказы requester="-" в пределе: поток без подписи не растит журнал.

    Удаляются самые старые строки; выдачи и отказы доказанных ключей не
    трогаются - их квота и история нужны для ответа на обращения.
    """
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM relay_journal "
        "WHERE requester='-' AND decision='declined'").fetchone()
    extra = int(row["n"]) - DECLINED_ANON_LIMIT
    if extra > 0:
        conn.execute(
            "DELETE FROM relay_journal WHERE id IN ("
            "SELECT id FROM relay_journal WHERE requester='-' "
            "AND decision='declined' ORDER BY id LIMIT ?)", (extra,))


def _cap_declined(conn) -> None:
    """Держать НЕ-выдачи в пределе: новый ключ не растит журнал вечно.

    Выдачи (accepted) не удаляются никогда - по ним считаются квоты и
    живёт история для обращений. Отказы и квоты - диагностика, и её
    хватает в объёме потолка; уходят самые старые.
    """
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM relay_journal "
        "WHERE decision IN ('declined','quota')").fetchone()
    extra = int(row["n"]) - JOURNAL_DECLINED_LIMIT
    if extra > 0:
        conn.execute(
            "DELETE FROM relay_journal WHERE id IN ("
            "SELECT id FROM relay_journal "
            "WHERE decision IN ('declined','quota') "
            "ORDER BY id LIMIT ?)", (extra,))


def decline(conn, *, requester: str, remote_id: str = "", size: int = 0,
            reason: str, now: float | None = None,
            source: str = "") -> None:
    """Записать отказ в журнал: факт, а не только решение admit.

    Нужен там, где решение принимается ДО/вне политики: запрос отклонён
    по подписи или окну времени, либо человек снял relay-строку с
    очереди (relay_cancel). Журнал остаётся единственным источником
    ответа на «что я решил и почему», а declined не расходует квоту.
    Ретеншн и потолок для "-" действуют и здесь: отказные пути
    вызываются неаутентифицированным потоком.
    """
    now = time.time() if now is None else now
    try:
        size = max(0, int(size))
    except (TypeError, ValueError, OverflowError):
        size = 0
    prune(conn, now=now)
    _record(conn, stamp=_stamp(now), requester=str(requester or "-"),
            remote_id=str(remote_id or ""), size=size,
            decision="declined", reason=str(reason or ""),
            source=str(source or "").strip())
    _cap_anonymous(conn)
    _cap_declined(conn)


def accept(conn, *, requester: str, remote_id: str, size: int,
           config: dict, now: float | None = None,
           source: str = "") -> dict:
    """Валидный запрос: admit -> постановка в очередь -> состояние строки.

    Возвращает {"ok", "reason"?, "state"?, "remote_id"?}. В очередь
    строка встаёт, только если её там нет: repo.enqueue не трогает
    скачанное и качающееся, а state честно называет уже наступивший
    итог (downloaded/downloading/...) вместо выдуманного «queued».
    Relay-строку потом снимает cancel.
    """
    from .. import repo

    decision = admit(conn, requester=requester, remote_id=remote_id,
                     size=size, config=config, now=now, source=source)
    if not decision["allowed"]:
        return {"ok": False, "reason": decision["reason"]}
    row = conn.execute(
        "SELECT id, status FROM videos WHERE remote_id=? ORDER BY id LIMIT 1",
        (remote_id,)).fetchone()
    if row is None:                     # гонка: строку убрали после admit
        return {"ok": False, "reason": "строки нет в библиотеке"}
    status = str(row["status"] or "")
    if status not in ("downloaded", "downloading", "queued"):
        repo.enqueue(conn, [int(row["id"])])
        status = str(conn.execute(
            "SELECT status FROM videos WHERE id=?",
            (row["id"],)).fetchone()["status"] or status)
    return {"ok": True, "state": status, "remote_id": remote_id}


def cancel(conn, *, remote_id: str, requester: str | None = None,
           reason: str = "отклонено получателем",
           now: float | None = None) -> dict:
    """«Отклонить»: снять relay-строку с очереди и записать declined.

    Очередь не помечает строки источником, поэтому relay-строка
    опознаётся парой «есть accepted в журнале» + «строка ещё queued»:
    скачанное, качающееся или поставленное в очередь вручную не
    трогается - отказ называет причину. requester (если дан) сужает
    поиск записи: у одной строки могло быть несколько просителей, и
    отказ обязан относиться к названному, а не к последнему вообще.
    Статус возвращается в known (файла локально нет), в журнал
    дописывается declined.
    """
    from .. import repo

    remote_id = str(remote_id or "").strip()
    if not remote_id:
        return {"ok": False, "reason": "не назван remote_id"}
    row = conn.execute(
        "SELECT id, status FROM videos WHERE remote_id=? ORDER BY id LIMIT 1",
        (remote_id,)).fetchone()
    if row is None:
        return {"ok": False, "reason": "строки нет в библиотеке"}
    if requester:
        last = conn.execute(
            "SELECT requester, size FROM relay_journal WHERE remote_id=? "
            "AND decision='accepted' AND requester=? "
            "ORDER BY id DESC LIMIT 1",
            (remote_id, str(requester))).fetchone()
    else:
        last = conn.execute(
            "SELECT requester, size FROM relay_journal WHERE remote_id=? "
            "AND decision='accepted' ORDER BY id DESC LIMIT 1",
            (remote_id,)).fetchone()
    if last is None:
        return {"ok": False, "reason": "relay-запроса по строке не было"}
    status = str(row["status"] or "")
    if status != "queued":
        return {"ok": False,
                "reason": f"строка не в очереди (статус {status}) - "
                          "уже качается или скачана"}
    repo.set_status(conn, [int(row["id"])], "known")
    decline(conn, requester=str(requester or last["requester"] or "-"),
            remote_id=remote_id, size=int(last["size"] or 0),
            reason=reason, now=now)
    return {"ok": True, "remote_id": remote_id, "reason": reason}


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
