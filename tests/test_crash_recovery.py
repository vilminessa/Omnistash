"""Восстановление после падения процесса (S-A15).

`os._exit` посреди операции - как отключение питания: без finally, без
rollback-вызовов, без закрытия базы. Проверяется, что следующий запуск на
том же профиле видит согласованное состояние, а не полузаписанные строки:

  * незавершённая транзакция откатилась (ни плейлиста, ни видео);
  * база цела (PRAGMA integrity_check = ok);
  * фоновое состояние после рестарта не висит;
  * повтор операции идемпотентен и доводит работу до конца.

Дочерний процесс нужен настоящий: убить поток в одном процессе нельзя
так, чтобы база осталась в состоянии «как после сбоя питания».
"""

import multiprocessing
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.test_add_flow import PLAYLIST_URL, fixture_snapshot
from tests.test_gui import GuiCase


def _profile_patches(directory: Path):
    """Те же подмены профиля, что GuiCase: ничего не пишется в настоящий."""
    return [
        mock.patch("app.settings.settings_path",
                   return_value=directory / "settings.json"),
        mock.patch("app.db.db_path", return_value=directory / "library.db"),
        mock.patch("app.gui.log_path", return_value=directory / "omnistash.log"),
    ]


def _die_during_add(profile: str) -> None:
    """Упасть посреди транзакции добавления источника (фаза videos)."""
    from app import repo
    from app.gui import Api

    directory = Path(profile)
    patchers = _profile_patches(directory)
    for patcher in patchers:
        patcher.start()
    api = Api()
    snapshot = fixture_snapshot(count=3)
    with mock.patch("app.gui.sources.fetch_snapshot", return_value=snapshot):
        api.add_start({"url": PLAYLIST_URL, "mode": "partial"})
        while api.poll(0)["add_flow"]["phase"] != "confirm":
            time.sleep(0.02)
        real_commit = repo.commit_plan

        def dying_commit(conn, snap, plan, on_stage=None, **kwargs):
            def hook(name, state, *args):
                if name == "videos" and state == "active":
                    os._exit(9)
                if on_stage:
                    on_stage(name, state, *args)

            return real_commit(conn, snap, plan, on_stage=hook, **kwargs)

        with mock.patch("app.repo.commit_plan", side_effect=dying_commit):
            api.add_confirm()
            time.sleep(60)     # сюда дойти не должно


def _die_during_scan(profile: str) -> None:
    """Упасть посреди скана хранилища после нескольких файлов."""
    from app import indexer, storages
    from app.gui import Api

    directory = Path(profile)
    patchers = _profile_patches(directory)
    for patcher in patchers:
        patcher.start()
    api = Api()
    root = directory / "library"
    root.mkdir(exist_ok=True)
    # Прогресс скана приходит не на каждый файл (на 20 файлах - 3 вызова),
    # поэтому падение привязано к отметке прогресса, а файлов столько, чтобы
    # вторая отметка гарантированно была далека от конца.
    files = 450
    for index in range(files):
        (root / f"file-{index:03d}.mp4").write_bytes(b"x")
    storages.add(api.db.conn, str(root))

    real_scan = indexer.scan
    seen = {"n": 0}

    def dying_scan(roots, db, progress=None, stop=None, **kwargs):
        def hook(done, total, path):
            seen["n"] += 1
            if seen["n"] >= 2:
                os._exit(9)
            if progress:
                progress(done, total, path)

        return real_scan(roots, db, progress=hook, stop=stop, **kwargs)

    with mock.patch("app.api.scan.indexer.scan", side_effect=dying_scan):
        api.start_scan()
        time.sleep(60)         # сюда дойти не должно


class TestCrashRecovery(GuiCase):
    def _run_child(self, target, profile: Path) -> None:
        context = multiprocessing.get_context("spawn")
        process = context.Process(target=target, args=(str(profile),))
        process.start()
        process.join(timeout=120)
        if process.is_alive():
            process.terminate()
            self.fail("дочерний процесс не упал на ожидаемой фазе (завис)")
        self.assertEqual(process.exitcode, 9,
                         "дочерний процесс не дошёл до точки падения")

    def test_add_crash_leaves_no_half_rows_and_repeat_works(self):
        """S-A15: падение в середине commit_plan не оставляет полустрок."""
        self._run_child(_die_during_add, self.dir)

        api = self.make_api()
        integrity = api.db.conn.execute("PRAGMA integrity_check").fetchone()[0]
        self.assertEqual(integrity, "ok", "база повреждена после падения")
        self.assertEqual(
            api.db.conn.execute("SELECT COUNT(*) n FROM videos").fetchone()["n"],
            0, "незавершённая транзакция оставила видео")
        self.assertEqual(
            api.db.conn.execute("SELECT COUNT(*) n FROM playlists").fetchone()["n"],
            0, "незавершённая транзакция оставила плейлист")
        self.assertEqual(api.poll(0)["add_flow"]["phase"], "idle",
                         "состояние добавления не сбросилось после рестарта")

        # Повтор идемпотентен: тот же источник добавляется до конца.
        with mock.patch("app.gui.sources.fetch_snapshot",
                        return_value=fixture_snapshot(count=3)):
            api.add_start({"url": PLAYLIST_URL, "mode": "partial"})
            self.wait_phase(api, "confirm")
            api.add_confirm()
            self.wait_phase(api, "done")
            api.add_close()
        self.assertEqual(api.poll(0)["stats"]["total"], 3)

    def test_scan_crash_then_rescan_is_idempotent(self):
        """S-A15: падение в середине скана не мешает следующему."""
        self._run_child(_die_during_scan, self.dir)

        api = self.make_api()
        integrity = api.db.conn.execute("PRAGMA integrity_check").fetchone()[0]
        self.assertEqual(integrity, "ok", "база повреждена после падения скана")
        self.assertFalse((api.poll(0)["scan"] or {}).get("running"),
                         "скан «висит» после рестарта")

        started = api.start_scan()
        self.assertTrue(started.get("ok"), started)
        api._scan_thread.join(timeout=120)
        snap = api.poll(0)
        self.assertEqual(snap["stats"]["files"], 450,
                         "повторный скан не довёл индексацию до конца")


if __name__ == "__main__":
    unittest.main()
