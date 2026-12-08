"""Мета-страж реестра сценариев (docs/TEST-SCENARIOS.md).

Реестр обещает: у каждого сценария есть ID, статус и либо тест, либо
честная пометка «дыра/не сделано/вручную». Этот файл ловит расхождение,
которое иначе видно только глазами:

  * ID в тестах выдуман - его нет в реестре;
  * ID реестра повторён строкой;
  * статус не из известного словаря;
  * названный в статусе тестовый файл не существует;
  * «покрыто» не называет ни одного тестового файла;
  * сценарий назван «дыра/не сделано/вручную», а тест на него ссылается -
    покрытие притворное.

Сам реестр - документ, а не код: страж читает строки таблиц `| S-... |`.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "docs" / "TEST-SCENARIOS.md"
TEST_DIRS = (ROOT / "tests", ROOT / "ui_flutter" / "test")
ID = re.compile(r"\bS-[A-H]\d{1,2}[a-z]?\b")
FILE = re.compile(r"[\w./-]+\.(?:py|dart)")
STATUSES = ("покрыто", "red-first", "вручную", "дыра", "не сделано")
UNCOVERED = ("вручную", "дыра", "не сделано")


def registry_rows() -> dict[str, str]:
    """ID -> текст статуса (последняя ячейка строки таблицы)."""
    rows: dict[str, str] = {}
    for line in REGISTRY.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| S-"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) >= 4:
            rows[cells[0]] = cells[-1]
    return rows


def status_of(text: str) -> str:
    """Первое известное слово статуса (порядок важен: «не сделано» раньше)."""
    for word in STATUSES:
        if word in text:
            return word
    return ""


def test_file_names() -> set[str]:
    """Имена тестовых файлов, которые реально лежат в репозитории."""
    return {path.name for folder in TEST_DIRS if folder.is_dir()
            for path in folder.rglob("*")
            if path.is_file() and path.suffix in (".py", ".dart")
            and "__pycache__" not in path.parts}


def referenced_ids() -> dict[str, set[str]]:
    """ID, встреченные в тестах: ID -> файлы, которые на него ссылаются."""
    out: dict[str, set[str]] = {}
    for folder in TEST_DIRS:
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if not path.is_file() or path.suffix not in (".py", ".dart"):
                continue
            for found in ID.findall(path.read_text(encoding="utf-8")):
                out.setdefault(found, set()).add(path.name)
    return out


class TestScenarioRegistry(unittest.TestCase):
    def setUp(self):
        self.rows = registry_rows()
        self.files = test_file_names()
        self.referenced = referenced_ids()

    def test_registry_is_not_empty(self):
        self.assertGreaterEqual(len(self.rows), 40,
                                "реестр сценариев пуст или потерян")

    def test_ids_are_unique(self):
        ids = [line.split("|")[1].strip()
               for line in REGISTRY.read_text(encoding="utf-8").splitlines()
               if line.startswith("| S-")]
        duplicates = sorted({rid for rid in ids if ids.count(rid) > 1})
        self.assertEqual(duplicates, [], "ID сценария повторён строкой")

    def test_every_row_has_a_known_status(self):
        for rid, status in self.rows.items():
            self.assertIn(status_of(status), STATUSES,
                          f"{rid}: статус {status!r} не из словаря {STATUSES}")

    def test_named_test_files_exist(self):
        for rid, status in self.rows.items():
            for name in FILE.findall(status):
                short = name.split("/")[-1]
                if not (short.startswith("test_") or short.endswith("_test.dart")):
                    continue   # это не тестовый файл (например, app/legal.py)
                self.assertIn(short, self.files,
                              f"{rid}: назван тестовый файл {name!r}, "
                              "которого нет в репозитории - реестр устарел")

    def test_covered_rows_name_a_test_file(self):
        for rid, status in self.rows.items():
            if status_of(status) != "покрыто":
                continue
            self.assertTrue(FILE.findall(status),
                            f"{rid}: «покрыто» без тестового файла в статусе")

    def test_tests_do_not_claim_uncovered_scenarios(self):
        for rid, status in self.rows.items():
            if status_of(status) not in UNCOVERED:
                continue
            self.assertNotIn(rid, self.referenced,
                             f"{rid}: сценарий назван {status_of(status)!r}, "
                             f"но на него ссылается тест "
                             f"{sorted(self.referenced.get(rid, []))}")

    def test_no_orphan_ids_in_tests(self):
        for rid, files in sorted(self.referenced.items()):
            self.assertIn(rid, self.rows,
                          f"{rid} упомянут в {sorted(files)}, но его нет в "
                          "реестре - покрытие выдумано")


if __name__ == "__main__":
    unittest.main()
