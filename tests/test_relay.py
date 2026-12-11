"""Relay (S-D1..S-D5): политика ретрансляции - гейт AUP, квоты, журнал.

Сеть здесь не участвует: проверяется ЯДРО политики, которым будущий
relay-сервер решает «отдать или нет» и что записать. Поэтому тесты
называют S-ID из docs/TEST-SCENARIOS.md и работают на настоящей базе
временного профиля (миграция v14 - relay_journal).
"""

import time
from unittest import mock

from app import repo
from app.mesh import relay
from tests.test_gui import GuiCase

AUP_OK = {"aup_accepted_at": "2026-12-01T10:00:00",
          "first_send_accepted": False, "adult_ok": ""}
AUP_EMPTY = {"aup_accepted_at": "", "first_send_accepted": False,
             "adult_ok": ""}
MIB = 1024 * 1024


class RelayCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.api = self.make_api()
        self.conn = self.api.db.conn
        self.patch_aup(AUP_OK)
        self.config = {"relay_enabled": True, "relay_daily_mb": 2,
                       "relay_daily_files": 2, "relay_monthly_mb": 0}
        self.own_id = "vid000000001"
        self.own_vid = self.make_own_file(self.own_id)

    def patch_aup(self, state):
        patcher = mock.patch("app.legal.state", return_value=state)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_own_file(self, remote_id):
        """Своя строка библиотеки с известным хешом - то, что можно отдать."""
        vid, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": remote_id,
            "key": f"youtube:{remote_id}", "title": f"Видео {remote_id}",
            "webpage_url": f"https://youtu.be/{remote_id}",
            "raw_json": "{}", "origin": "yt-dlp",
        })
        path = self.dir / f"{remote_id}.mp4"
        path.write_bytes(b"x")
        self.conn.execute(
            "INSERT INTO files (video_id, kind, path, size, hash) "
            "VALUES (?, 'video', ?, ?, ?)",
            (vid, str(path), 1, "sha256:" + "a" * 64))
        return vid

    def admit(self, *, requester="peer-a", remote_id=None, size=MIB,
              config=None, now=None, source=""):
        return relay.admit(
            self.conn, requester=requester,
            remote_id=remote_id or self.own_id, size=size,
            config=config if config is not None else self.config,
            now=now, source=source)


class TestGate(RelayCase):
    def test_disabled_by_default(self):
        """S-D1: без явного включения relay закрыт."""
        on, reason = relay.enabled({})
        self.assertFalse(on)
        self.assertIn("выключена", reason)

        decision = self.admit(config={})
        self.assertFalse(decision["allowed"])
        self.assertIn("выключена", decision["reason"])

    def test_enabled_requires_accepted_aup(self):
        """S-D1: включить relay без принятого AUP нельзя."""
        self.patch_aup(AUP_EMPTY)
        on, reason = relay.enabled(self.config)
        self.assertFalse(on)
        self.assertIn("правила использования", reason)

        decision = self.admit()
        self.assertFalse(decision["allowed"])
        self.assertIn("правила использования", decision["reason"])

    def test_enabled_with_aup(self):
        on, reason = relay.enabled(self.config)
        self.assertTrue(on, reason)
        self.assertEqual(reason, "")


class TestOwnFile(RelayCase):
    def test_relays_only_file_from_own_library(self):
        """S-D5: чужой/неизвестный файл не ретранслируется."""
        decision = self.admit(remote_id="vid999999999")
        self.assertFalse(decision["allowed"])
        self.assertIn("своей библиотеке", decision["reason"])

    def test_own_file_is_relayed(self):
        decision = self.admit()
        self.assertTrue(decision["allowed"], decision)
        self.assertEqual(decision["files_today"], 1)


class TestQuotas(RelayCase):
    def test_daily_file_quota(self):
        """S-D2: квота файлов за сутки - третий запрос отказывается."""
        self.assertTrue(self.admit()["allowed"])
        self.assertTrue(self.admit()["allowed"])
        third = self.admit()
        self.assertFalse(third["allowed"])
        self.assertIn("квота", third["reason"])
        self.assertEqual(third["files_today"], 2)

    def test_daily_mb_quota(self):
        """S-D2: квота объёма - 1.5 МиБ + 1.5 МиБ при лимите 2 МиБ."""
        config = dict(self.config, relay_daily_files=10, relay_daily_mb=2)
        big = int(1.5 * MIB)
        self.assertTrue(self.admit(size=big, config=config)["allowed"])
        second = self.admit(size=big, config=config)
        self.assertFalse(second["allowed"])
        self.assertIn("квота", second["reason"])

    def test_zero_means_closed(self):
        """S-D2: 0 - сознательно закрыто, а не «без лимита»."""
        config = dict(self.config, relay_daily_files=0)
        self.assertFalse(self.admit(config=config)["allowed"])

    def test_quota_is_per_requester(self):
        """S-D2: исчерпанная квота одного не закрывает второго."""
        self.assertTrue(self.admit(requester="peer-a")["allowed"])
        self.assertTrue(self.admit(requester="peer-a")["allowed"])
        self.assertFalse(self.admit(requester="peer-a")["allowed"])
        self.assertTrue(self.admit(requester="peer-b")["allowed"])

    def test_quota_also_counts_source_address(self):
        """Новый ключ с того же адреса не обнуляет квоту (ключ бесплатен)."""
        config = dict(self.config, relay_daily_files=2)
        self.assertTrue(self.admit(requester="peer-a", source="1.2.3.4",
                                   config=config)["allowed"])
        self.assertTrue(self.admit(requester="peer-a", source="1.2.3.4",
                                   config=config)["allowed"])
        third = self.admit(requester="peer-b", source="1.2.3.4",
                           config=config)
        self.assertFalse(third["allowed"],
                         "свежий ключ с того же адреса обошёл квоту")
        self.assertIn("квота", third["reason"])
        self.assertIn("адрес источника", third["reason"])
        self.assertTrue(self.admit(requester="peer-c", source="5.6.7.8",
                                   config=config)["allowed"],
                        "другой адрес - своя квота")

    def test_utc_day_resets(self):
        """S-D2: счётчики календарные по UTC - новые сутки начинаются заново."""
        import calendar
        base = calendar.timegm(time.strptime("2026-12-08 00:00:00",
                                            "%Y-%m-%d %H:%M:%S"))
        first = self.admit(now=base + 60)
        second = self.admit(now=base + 120)
        after = self.admit(now=base + 24 * 3600 + 60)
        self.assertTrue(first["allowed"])
        self.assertTrue(second["allowed"])
        self.assertTrue(after["allowed"],
                        "новые UTC-сутки должны начать счёт заново")

    def test_counters_survive_restart(self):
        """S-D2: счётчики переживают перезапуск (журнал в базе, не в памяти)."""
        self.assertTrue(self.admit()["allowed"])
        self.assertTrue(self.admit()["allowed"])
        relaunched = self.make_api()   # «рестарт»: новый Api на том же профиле
        decision = relay.admit(
            relaunched.db.conn, requester="peer-a", remote_id=self.own_id,
            size=MIB, config=self.config)
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["files_today"], 2)


class TestJournal(RelayCase):
    def test_journal_records_accepted_and_denied(self):
        """S-D4: журнал фиксирует и выдачу, и отказ с причиной."""
        self.admit(requester="peer-a")
        self.admit(requester="peer-a", remote_id="vid999999999")
        rows = relay.journal(self.conn)
        self.assertEqual(len(rows), 2)
        accepted, denied = rows[1], rows[0]   # новые сверху
        self.assertEqual(accepted["decision"], "accepted")
        self.assertEqual(accepted["requester"], "peer-a")
        self.assertEqual(accepted["remote_id"], self.own_id)
        self.assertEqual(accepted["size"], MIB)
        self.assertEqual(denied["decision"], "declined")
        self.assertIn("своей библиотеке", denied["reason"])

    def test_anonymous_declines_are_capped(self):
        """Поток без подписи не растит журнал: старые "-"-отказы уходят."""
        with mock.patch.object(relay, "DECLINED_ANON_LIMIT", 5):
            for index in range(9):
                relay.decline(self.conn, requester="-",
                              remote_id=f"vid{index:09d}", size=1,
                              reason="подпись запроса не сошлась")
        rows = [row for row in relay.journal(self.conn, limit=100)
                if row["requester"] == "-"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["remote_id"], "vid000000008",
                         "новые отказы остаются, старые уходят")

    def test_declined_rows_are_capped(self):
        """Новый ключ на каждый запрос не должен растить журнал вечно."""
        with mock.patch.object(relay, "JOURNAL_DECLINED_LIMIT", 5):
            for index in range(9):
                relay.decline(self.conn, requester=f"peer-{index}",
                              remote_id=f"vid{index:09d}", size=1,
                              reason="отказ")
        rows = [row for row in relay.journal(self.conn, limit=100)
                if row["decision"] != "accepted"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["requester"], "peer-8",
                         "новые отказы остаются, старые уходят")

    def test_decline_prunes_old_rows(self):
        """Ретеншн работает и на отказных путях, не только в admit."""
        old = time.time() - 100 * 24 * 3600
        relay.decline(self.conn, requester="peer-a", remote_id="old",
                      reason="старое", now=old)
        relay.decline(self.conn, requester="peer-a", remote_id="new",
                      reason="новое")
        self.assertEqual([row["remote_id"] for row in relay.journal(self.conn)],
                         ["new"])

    def test_cancel_matches_named_requester(self):
        """«Отклонить» по requester относится к его записи, не к последней."""
        self.assertTrue(self.admit(requester="peer-a")["allowed"])
        self.assertTrue(self.admit(requester="peer-b")["allowed"])
        repo.enqueue(self.conn, [self.own_vid])
        result = relay.cancel(self.conn, remote_id=self.own_id,
                              requester="peer-a")
        self.assertTrue(result["ok"], result)
        rows = relay.journal(self.conn)
        self.assertEqual(rows[0]["decision"], "declined")
        self.assertEqual(rows[0]["requester"], "peer-a",
                         "отказ записан названному просителю")

    def test_journal_filters_by_requester(self):
        self.admit(requester="peer-a")
        self.admit(requester="peer-b")
        rows = relay.journal(self.conn, requester="peer-b")
        self.assertEqual([row["requester"] for row in rows], ["peer-b"])

    def test_journal_keeps_90_days(self):
        """S-D4: ретеншн - старые записи вычищаются при следующей записи."""
        old = time.time() - 100 * 24 * 3600
        self.admit(now=old)
        self.assertEqual(len(relay.journal(self.conn)), 1)
        self.admit(now=time.time())
        rows = relay.journal(self.conn)
        self.assertEqual(len(rows), 1, "запись старше 90 дней должна уйти")
        self.assertEqual(rows[0]["decision"], "accepted")


class TestNonces(RelayCase):
    """Одноразовый nonce запроса /request (анти-replay)."""

    def test_nonce_single_use(self):
        self.assertTrue(relay.remember_nonce(self.conn, "ab" * 16))
        self.assertFalse(relay.remember_nonce(self.conn, "ab" * 16),
                         "та же подпись второй раз - повтор")

    def test_nonce_format(self):
        self.assertTrue(relay.nonce_ok("ab" * 16))
        self.assertFalse(relay.nonce_ok(""))
        self.assertFalse(relay.nonce_ok("zz" * 16), "только hex")
        self.assertFalse(relay.nonce_ok("ab"), "слишком короткий")

    def test_nonce_table_is_capped(self):
        """Подпись бесплатна: таблица nonce не растёт без предела."""
        base = time.time()
        with mock.patch.object(relay, "NONCE_LIMIT", 5):
            for index in range(9):
                self.assertTrue(relay.remember_nonce(
                    self.conn, f"{index:032x}", now=base + index))
            relay.prune_nonces(self.conn, now=base + 10)
        rows = self.conn.execute(
            "SELECT nonce FROM relay_nonces ORDER BY ts, rowid").fetchall()
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1]["nonce"], f"{8:032x}",
                         "самые старые nonce уходят, свежие остаются")

    def test_prune_forgets_old(self):
        """Nonce старше окна забывается: ts-проверка уже режет такой запрос."""
        base = time.time()
        self.assertTrue(relay.remember_nonce(self.conn, "cd" * 16, now=base))
        later = base + relay.NONCE_TTL_S + 60
        relay.prune_nonces(self.conn, now=later)
        self.assertTrue(relay.remember_nonce(self.conn, "cd" * 16, now=later))


class TestFacade(RelayCase):
    """Проводка целей relay_cancel и relay_journal через фасад Api."""

    def test_relay_journal_target(self):
        self.admit()
        answer = self.api.relay_journal({"limit": 5})
        self.assertEqual(len(answer["rows"]), 1)
        self.assertEqual(answer["rows"][0]["decision"], "accepted")

    def test_relay_journal_scope_is_mesh(self):
        """Журнал relay - часть mesh-права, а не общего чтения."""
        from app.http import scopes
        self.assertEqual(scopes.scope_for("relay_journal"), "mesh")

    def test_relay_cancel_target(self):
        """«Отклонить» из фасада снимает relay-строку и пишет declined."""
        self.assertTrue(self.admit()["allowed"])
        repo.enqueue(self.conn, [self.own_vid])
        result = self.api.relay_cancel({"remote_id": self.own_id})
        self.assertTrue(result["ok"], result)
        status = self.conn.execute(
            "SELECT status FROM videos WHERE id=?",
            (self.own_vid,)).fetchone()["status"]
        self.assertEqual(status, "known")
        rows = self.api.relay_journal()["rows"]
        self.assertEqual(rows[0]["decision"], "declined")
        self.assertEqual(rows[1]["decision"], "accepted")
