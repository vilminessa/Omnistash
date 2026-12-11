"""Страж SOURCE-MANIFEST.json (tools/build_source_manifest.py).

Опись - SPDX-подобный ответ на вопрос «что за компоненты и версии в
поставке», собранный из четырёх источников репозитория:
`licenses/manifest.json`, `requirements.txt`, `ui_flutter/pubspec.lock` и
`version.py`. Проверяем, что все четыре источника попали в опись, что
pip-диапазон не выдаётся за точную версию, что неизвестная лицензия -
NOASSERTION, а не выдумка, что опись детерминирована и что --check называет
расхождение, а не молчит.
"""

import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "build_source_manifest", ROOT / "tools" / "build_source_manifest.py")
    assert spec and spec.loader, "tools/build_source_manifest.py не загружается"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SOURCE = _load_tool()


def by_name(document: dict, name: str) -> list[dict]:
    return [item for item in document["components"] if item["name"] == name]


class TestManifestSources(unittest.TestCase):
    """Опись собирается из всех четырёх источников и ничего не выдумывает."""

    def setUp(self):
        self.document = SOURCE.manifest()

    def test_project_version_comes_from_version_py(self):
        import version

        self.assertEqual(self.document["project"]["version"], version.__version__,
                         "версия проекта в описи - не из version.py")
        self.assertEqual(self.document["project"]["license"], "GPL-3.0-or-later")
        self.assertEqual(self.document["project"]["path"], SOURCE.VERSION)

    def test_license_card_components_are_present(self):
        for name in ("cryptography", "libmpv", "zstd", "pyinstaller-hooks-contrib"):
            records = by_name(self.document, name)
            self.assertTrue(records, f"компонент карты {name} не попал в опись")
            self.assertTrue(records[0]["path"].startswith("licenses/"),
                            f"{name}: путь к тексту лицензии не назван")

    def test_direct_requirements_are_attached_not_duplicated(self):
        for name, spec in (("yt-dlp", ">=2026.8.19"), ("curl_cffi", ">=0.13"),
                           ("PyInstaller", ">=6.11"), ("cryptography", ">=46")):
            records = by_name(self.document, name)
            self.assertEqual(len(records), 1,
                             f"{name}: компонент продублирован картой и requirements.txt")
            self.assertIn(spec, records[0].get("requirements") or [],
                          f"{name}: диапазон requirements.txt не назван")
            self.assertNotEqual(records[0]["version"], spec,
                                f"{name}: диапазон выдан за точную версию")

    def test_dart_packages_come_from_the_lock(self):
        for name in ("characters", "choreia", "material_color_utilities"):
            records = by_name(self.document, name)
            self.assertTrue(records, f"Dart-пакет {name} не попал в опись")
            self.assertEqual(records[0]["path"], SOURCE.PUBSPEC_LOCK)
        choreia = by_name(self.document, "choreia")[0]
        self.assertIn("path:", choreia["source"], "источник path-пакета не назван")
        self.assertEqual(choreia["license"], "MIT",
                         "лицензия Choreia не взята из карты текстов")

    def test_unknown_license_is_noassertion_not_invented(self):
        async_pkg = by_name(self.document, "async")[0]
        self.assertEqual(async_pkg["license"], SOURCE.NOASSERTION,
                         "неизвестная лицензия Dart-пакета выдана за известную")

    def test_every_component_names_the_five_fields(self):
        for item in self.document["components"]:
            for field in ("name", "version", "license", "source", "path"):
                self.assertIn(field, item, f"{item.get('name')}: нет поля {field}")
                self.assertTrue(item[field], f"{item.get('name')}: поле {field} пустое")

    def test_manifest_is_deterministic(self):
        self.assertEqual(SOURCE.render(self.document), SOURCE.render(SOURCE.manifest()),
                         "опись зависит от порядка обхода - пин невоспроизводим")
        json.loads(SOURCE.render(self.document))  # валидный JSON


class TestManifestRefusals(unittest.TestCase):
    """--check называет расхождение и отсутствие, а не молчит."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="omnistash-source-manifest-")
        self.addCleanup(self.dir.cleanup)
        self.target = pathlib.Path(self.dir.name) / SOURCE.OUT_NAME

    def test_written_file_passes_check(self):
        self.target.write_text(SOURCE.render(SOURCE.manifest()), encoding="utf-8")
        self.assertEqual(SOURCE.check(self.target), [])

    def test_missing_file_is_named(self):
        errors = SOURCE.check(self.target)
        self.assertTrue(errors)
        self.assertIn(SOURCE.OUT_NAME, errors[0])
        self.assertIn("нет", errors[0])

    def test_changed_file_is_named(self):
        self.target.write_text("{}\n", encoding="utf-8")
        errors = SOURCE.check(self.target)
        self.assertTrue(errors)
        self.assertIn(SOURCE.OUT_NAME, errors[0])
        self.assertIn("расходится", errors[0])

    def test_cli_check_exit_code(self):
        self.assertEqual(SOURCE.main(["--check", f"--out={self.target}"]), 1)
        self.target.write_text(SOURCE.render(SOURCE.manifest()), encoding="utf-8")
        self.assertEqual(SOURCE.main(["--check", f"--out={self.target}"]), 0)


class TestPubspecParser(unittest.TestCase):
    """Минимальный разбор pubspec.lock: hosted и path, без YAML-зависимости."""

    TEXT = """\
# Generated by pub
packages:
  choreia:
    dependency: "direct main"
    description:
      path: "../../Choreia"
      relative: true
    source: path
    version: "0.1.0-dev"
  material_color_utilities:
    dependency: transitive
    description:
      name: material_color_utilities
      sha256: abc
      url: "https://pub.dev"
    source: hosted
    version: "0.13.0"
sdks:
  dart: ">=3.13.0 <4.0.0"
"""

    def test_hosted_and_path_are_read(self):
        records = {item["name"]: item for item in SOURCE.parse_pubspec_lock(self.TEXT)}
        self.assertEqual(set(records), {"choreia", "material_color_utilities"})
        self.assertEqual(records["choreia"]["version"], "0.1.0-dev")
        self.assertEqual(records["choreia"]["source"], "path: ../../Choreia")
        self.assertEqual(records["material_color_utilities"]["source"],
                         "https://pub.dev")
        self.assertEqual(records["material_color_utilities"]["version"], "0.13.0")

    def test_requirements_parser_keeps_the_range(self):
        records = SOURCE.parse_requirements("# комментарий\nyt-dlp>=2026.8.19\ncurl_cffi\n")
        self.assertEqual([item["name"] for item in records], ["yt-dlp", "curl_cffi"])
        self.assertEqual(records[0]["version"], ">=2026.8.19")
        self.assertEqual(records[1]["version"], "не пинится")


if __name__ == "__main__":
    unittest.main()
