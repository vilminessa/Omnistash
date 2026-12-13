"""Леджер канона W6: отказы на пропуск, якорь, retire, замену и счётчик.

Каждый случай - временная копия настоящей таблицы с одной правкой: так
проверяется ровно правило, а не весь леджер. Текущий репозиторий обязан
проходить --check без правок.
"""

import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import w6_canon_ledger as ledger  # noqa: E402 - путь добавлен выше


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _replace_row(text: str, row_id: str, fate: str, replacement: str = "нет",
                 reason: str = "к решению", anchor: str | None = None) -> str:
    lines = text.splitlines()
    prefix = f"| {row_id} |"
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            cells = _cells(line)
            cells[3], cells[4], cells[5] = fate, replacement, reason
            if anchor is not None:
                cells[2] = anchor
            lines[index] = "| " + " | ".join(cells) + " |"
            return "\n".join(lines)
    raise AssertionError(f"в таблице нет строки {row_id}")


def _drop_row(text: str, row_id: str) -> str:
    lines = text.splitlines()
    kept = [line for line in lines if not line.startswith(f"| {row_id} |")]
    assert len(kept) == len(lines) - 1, f"строка {row_id} не найдена"
    return "\n".join(kept)


def _header(text: str, retire: int) -> str:
    changed, count = re.subn(r"retire:\s*\d+", f"retire: {retire}", text, count=1)
    assert count == 1, "шапка не называет счётчик retire"
    return changed


class LedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = ledger.LEDGER.read_text(encoding="utf-8")

    def check(self, text: str, canon: bool = True) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "W6-CANON-LEDGER.md"
            path.write_text(text, encoding="utf-8")
            return ledger.check(ledger.Context(ledger=path, canon=canon))

    def test_current_repo_passes(self):
        self.assertEqual(ledger.check(ledger.Context()), [])

    def test_missing_group_is_refused(self):
        problems = self.check(_drop_row(self.text, "G-tabs_problems"))
        self.assertTrue(any("tabs_problems" in problem and "не покрыта" in problem
                            for problem in problems), problems)

    def test_unknown_group_is_refused(self):
        text = self.text + ("\n| G-no_such_problems | выдумка | no_such_problems "
                            "| pending | нет | к решению |\n")
        problems = self.check(text)
        self.assertTrue(any("неизвестная группа" in problem for problem in problems),
                        problems)

    def test_duplicate_row_is_refused(self):
        line = next(line for line in self.text.splitlines()
                    if line.startswith("| G-tabs_problems |"))
        problems = self.check(self.text + "\n" + line + "\n")
        self.assertTrue(any("повторён" in problem for problem in problems), problems)

    def test_anchor_must_exist_in_app_js(self):
        text = _replace_row(self.text, "G-contract_problems", "pending",
                            anchor="app.js:999999")
        problems = self.check(text)
        self.assertTrue(any("app.js:999999" in problem and "не найден" in problem
                            for problem in problems), problems)

    def test_retire_without_reason_is_refused(self):
        text = _header(_replace_row(self.text, "G-tabs_problems", "retire"),
                       1)
        problems = self.check(text, canon=False)
        self.assertTrue(any("retire без причины" in problem for problem in problems),
                        problems)

    def test_retire_without_wave_is_refused(self):
        text = _header(_replace_row(self.text, "G-tabs_problems", "retire",
                                    reason="больше не нужна"), 1)
        problems = self.check(text, canon=False)
        self.assertTrue(any("подписи волны" in problem for problem in problems),
                        problems)

    def test_retire_replacement_must_be_none(self):
        text = _header(_replace_row(self.text, "G-tabs_problems", "retire",
                                    replacement="tests/test_ui_grid.py",
                                    reason="W6: заменено гридом"), 1)
        problems = self.check(text, canon=False)
        self.assertTrue(any("«нет»" in problem for problem in problems), problems)

    def test_missing_test_replacement_is_refused(self):
        text = _replace_row(self.text, "G-tabs_problems", "retarget",
                            replacement="tests/test_no_such_module.py")
        problems = self.check(text, canon=False)
        self.assertTrue(any("не существует" in problem for problem in problems),
                        problems)

    def test_existing_test_replacement_is_accepted(self):
        text = _replace_row(self.text, "G-tabs_problems", "retarget",
                            replacement="tests/test_ui_grid.py")
        problems = self.check(text, canon=False)
        self.assertFalse([problem for problem in problems
                          if "G-tabs_problems" in problem], problems)

    def test_missing_fixture_key_is_refused(self):
        text = _replace_row(self.text, "G-tabs_problems", "fixture",
                            replacement="no.such.key")
        problems = self.check(text, canon=False)
        self.assertTrue(any("ключ fixture" in problem for problem in problems),
                        problems)

    def test_counter_must_match_retire_rows(self):
        problems = self.check(_header(self.text, 3))
        self.assertTrue(any("счётчик retire" in problem for problem in problems),
                        problems)

    def test_pending_is_refused_after_canon_removal(self):
        problems = self.check(self.text, canon=False)
        self.assertTrue(any("pending" in problem for problem in problems), problems)


if __name__ == "__main__":
    unittest.main()
