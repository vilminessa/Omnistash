"""Fixture текстового канона браузерного клиента: заморожен и сверяется.

Что проверяется:
  * tests/canon/ui_texts.json существует, проходит схему (sha256 источника,
    непустые тексты, номера строк) и держит ровно источники ui_src/app.js и
    ui_src/index.html;
  * --check на живом ui_src зелёный: sha256 и каждая запись совпадают;
  * подмена русского текста в копии источника ловится (sha256 и сама запись),
    а не проходит молча;
  * после «удаления» источника (временная копия без app.js) --check сверяет
    только схему - и падает, если в fixture пустой текст;
  * одинаковые тексты на одной строке не затирают друг друга (ключи разные),
    дубликат ключа в JSON - отказ с названием.
"""

import json
import pathlib
import shutil
import sys
import tempfile
import unittest

SRC = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SRC / "tools"))

import freeze_ui_texts as canon  # noqa: E402 - путь добавлен выше

FIXTURE = SRC / canon.FIXTURE_REL


def _copy_canon(root: pathlib.Path, sources: tuple[str, ...]) -> None:
    """Fixture и выбранные источники - во временный корень для guard-тестов."""
    fixture = root / canon.FIXTURE_REL
    fixture.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURE, fixture)
    for name in sources:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SRC / name, target)


class CanonTextsTest(unittest.TestCase):
    def test_fixture_exists_and_valid(self):
        self.assertTrue(FIXTURE.is_file(),
                        f"fixture {canon.FIXTURE_REL} отсутствует - текстовый "
                        "канон браузерного клиента не заморожен")
        fixture = canon.load(FIXTURE)
        self.assertEqual(canon.schema_problems(fixture), [])
        self.assertEqual(set(fixture["source"]), set(canon.SOURCES),
                         "fixture держит не те источники, что заморожены")
        for name, record in fixture["source"].items():
            self.assertTrue(record["entries"], f"{name}: ни одной записи")
            for key, entry in record["entries"].items():
                self.assertTrue(entry["text"].strip(),
                                f"{name}: {key!r}: пустой текст")
                self.assertGreaterEqual(entry["line"], 1,
                                        f"{name}: {key!r}: нет номера строки")

    def test_check_is_green(self):
        self.assertEqual(canon.check(), [],
                         "fixture расходится с ui_src - канон снят с другой "
                         "версии источников; прогоните --write")

    def test_changed_text_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _copy_canon(root, canon.SOURCES)
            self.assertEqual(canon.check(root=root), [])
            fixture = canon.load(root / canon.FIXTURE_REL)
            entries = fixture["source"]["ui_src/app.js"]["entries"]
            lines = (root / "ui_src/app.js").read_text(
                encoding="utf-8").splitlines(keepends=True)
            # Запись, чей текст целиком и один раз лежит на своей строке:
            # подмена видна и в sha256, и в самой записи (fixture называет
            # старый текст), и соседняя запись той же строки не задета.
            key = None
            for candidate in sorted(entries, key=lambda item: entries[item]["line"]):
                entry = entries[candidate]
                if lines[entry["line"] - 1].count(entry["text"]) == 1:
                    key = candidate
                    break
            self.assertIsNotNone(key, "в fixture нет однозначной записи для подмены")
            entry = entries[key]
            line_index = entry["line"] - 1
            lines[line_index] = lines[line_index].replace(
                entry["text"], entry["text"] + " ИЗМЕНЕНО", 1)
            (root / "ui_src/app.js").write_text("".join(lines), encoding="utf-8")
            problems = canon.check(root=root)
            self.assertTrue(any("sha256" in problem for problem in problems),
                            f"подмена текста не поймана по sha256: {problems}")
            self.assertTrue(any("изменился" in problem for problem in problems),
                            f"подмена текста не названа записью: {problems}")

    def test_deleted_source_checks_schema_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _copy_canon(root, ("ui_src/index.html",))   # app.js «удалён»
            self.assertEqual(canon.check(root=root), [],
                             "после удаления источника fixture обязан "
                             "проверяться хотя бы схемой")
            fixture = canon.load(root / canon.FIXTURE_REL)
            record = fixture["source"]["ui_src/app.js"]
            key = sorted(record["entries"])[0]
            record["entries"][key]["text"] = ""
            (root / canon.FIXTURE_REL).write_text(
                json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
            problems = canon.check(root=root)
            self.assertTrue(problems, "пустой текст в fixture не пойман")
            self.assertTrue(any("текст пуст" in problem for problem in problems),
                            f"отказ не назвал пустой текст: {problems}")

    def test_same_text_on_one_line_keeps_both_entries(self):
        result = canon.entries([(7, "Списком"), (7, "Списком"), (9, "Отмена")])
        self.assertEqual(len(result), 3,
                         "одинаковые тексты на одной строке затёрли друг друга")
        self.assertEqual(sorted(entry["line"] for entry in result.values()),
                         [7, 7, 9])
        self.assertEqual({entry["text"] for entry in result.values()},
                         {"Списком", "Отмена"})

    def test_duplicate_keys_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ui_texts.json"
            path.write_text(
                '{"source": {"ui_src/app.js": {"sha256": "' + "0" * 64 + '", '
                '"entries": {"Отмена": {"text": "Отмена", "line": 1}, '
                '"Отмена": {"text": "Отмена", "line": 2}}}}}',
                encoding="utf-8")
            with self.assertRaises(canon.CanonError) as caught:
                canon.load(path)
            self.assertIn("Отмена", str(caught.exception))

    def test_report_counts_match_fixture(self):
        fixture = canon.load(FIXTURE)
        total = sum(len(record["entries"])
                    for record in fixture["source"].values())
        lines = canon.report_lines(fixture)
        self.assertIn(f"всего: {total} строк", lines[-1])
        self.assertEqual(len(lines), len(fixture["source"]) + 1,
                         "отчёт обязан назвать каждый источник и итог")


if __name__ == "__main__":
    unittest.main()
