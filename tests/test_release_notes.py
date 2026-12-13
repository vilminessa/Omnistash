"""CHANGELOG и порядок выпуска: разделы есть, блокеры названы, шаги не выдуманы.

Заметки о выпуске - документы, но они управляют действиями человека:
пустой раздел, забытый блокер или шаг с несуществующей командой стоят
релиза. Тест держит минимум: структуру Keep a Changelog, базу сравнения,
отсутствие заглушек и наличие реальных команд в чек-листе.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
RELEASING = ROOT / "docs" / "RELEASING.md"


class TestChangelog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = CHANGELOG.read_text(encoding="utf-8")

    def test_keep_a_changelog_shape(self):
        self.assertTrue(self.text.startswith("# Changelog"), "нет заголовка")
        self.assertIn("keepachangelog.com", self.text, "формат не назван")
        self.assertIn("## [Не выпущено]", self.text, "нет раздела готовящегося релиза")

    def test_base_tag_is_named(self):
        """От какой базы считаны изменения - названо, иначе список не проверить."""
        match = re.search(r"База[^\n]*`(b\d+\.\d+\.\d+)`", self.text)
        self.assertIsNotNone(match, "база сравнения не названа")
        self.assertEqual(match.group(1), "b0.1.12")

    def test_sections_have_entries(self):
        positions = {}
        for name in ("Added", "Changed", "Fixed"):
            match = re.search(rf"(?m)^### {name}$", self.text)
            self.assertIsNotNone(match, f"нет раздела {name}")
            positions[name] = match.start()
        self.assertEqual(list(positions),
                         sorted(positions, key=positions.get),
                         "порядок разделов Added/Changed/Fixed нарушен")
        order = sorted(positions, key=positions.get)
        for index, name in enumerate(order):
            start = positions[name]
            end = positions[order[index + 1]] if index + 1 < len(order) else len(self.text)
            section = self.text[start:end]
            self.assertRegex(section, r"(?m)^- \S",
                             f"раздел {name} пуст")

    def test_no_placeholders_or_merge_noise(self):
        for word in ("TODO", "TBD", "XXX", "???", "Merge branch", "итог агента"):
            self.assertNotIn(word, self.text, f"в заметках остался {word!r}")

    def test_no_empty_bullets(self):
        self.assertEqual(re.findall(r"(?m)^- *$", self.text), [],
                         "пустые пункты списка")


class TestReleasing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = RELEASING.read_text(encoding="utf-8")

    def test_named_blockers(self):
        """Блокеры честные: бандл окна и подпись - иначе чек-лист врёт."""
        self.assertIn("mpv_bundle_pin.json", self.text)
        self.assertIn("<publish-url>", self.text)
        self.assertIn("Подпись кода отложена", self.text)
        self.assertIn("SmartScreen", self.text)

    def test_commands_exist(self):
        """Шаги ссылаются на реальные инструменты, а не на «запустить проверки»."""
        for command in ("tools/run_tests.py", "tools/check_workflows.py",
                        "tools/build_legal_pack.py --check",
                        "tools/build_installer.py --check",
                        "tools/stamp_version.py"):
            self.assertIn(command, self.text, f"нет команды {command}")
        for path in ("tools/run_tests.py", "tools/check_workflows.py",
                     "tools/build_legal_pack.py", "tools/build_installer.py",
                     "tools/stamp_version.py"):
            self.assertTrue((ROOT / path).is_file(), f"инструмент {path} не найден")

    def test_both_tag_lanes_and_provenance(self):
        for anchor in ("b0.1.13", "v0.1.13", "multiple.intoto.jsonl",
                       "gh attestation verify", "Pre-release"):
            self.assertIn(anchor, self.text, f"нет {anchor!r}")


if __name__ == "__main__":
    unittest.main()
