"""Копии юридических текстов окна Flutter: байты, ассеты и подписи.

Окно несёт свои лицензии само (ui_flutter/assets/licenses): GPL-3.0,
NOTICE, SOURCE-OFFER.md, Choreia (MIT) и libmpv (LGPL-2.1+ с copyright
mpv/FFmpeg). Копия - не пересказ: она обязана быть байт-в-байт равна
источнику в корне, иначе окно показывает один текст, а репозиторий
другой. Сверка идёт по sha256 и здесь, а не только в flutter test:
Flutter-тесты не запускаются на GitHub-раннере, а дрейф копий должен
ловиться в CI.

Что проверяется:
  * каждая копия совпадает с источником по sha256 и по байтам;
  * лишних и недостающих копий нет: набор файлов под assets/licenses -
    ровно карта;
  * pubspec.yaml регистрирует все три каталога ассетов;
  * оба Dart-списка (LicenseRegistry и экран «О программе») покрывают
    ровно те же ассеты - копия не спрятана и не показана дважды;
  * словарь app/i18n.py называет Choreia, MIT, LGPL-2.1 и GPL-3.0-or-later
    на обоих языках - экран не может «забыть» компонент молча.
"""

from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

from app import i18n

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "ui_flutter" / "assets" / "licenses"
PUBSPEC = ROOT / "ui_flutter" / "pubspec.yaml"
LICENSES_DART = ROOT / "ui_flutter" / "lib" / "licenses.dart"
ABOUT_DART = ROOT / "ui_flutter" / "lib" / "about_screen.dart"

# Копия в окне -> источник в репозитории. Единственная карта: новый текст
# лицензии добавляется здесь и в оба Dart-списка, иначе тест назовёт
# расхождение.
COPIES = {
    "LICENSE": "LICENSE",
    "NOTICE": "NOTICE",
    "SOURCE-OFFER.md": "SOURCE-OFFER.md",
    "choreia/LICENSE": "licenses/choreia/LICENSE",
    "libmpv/Copyright": "licenses/libmpv/Copyright",
    "libmpv/LICENSE.LGPL": "licenses/libmpv/LICENSE.LGPL",
    "libmpv/ffmpeg-LGPL-2.1-or-later.txt":
        "licenses/libmpv/ffmpeg-LGPL-2.1-or-later.txt",
    "libmpv/mpv-LGPL-2.1-or-later.txt":
        "licenses/libmpv/mpv-LGPL-2.1-or-later.txt",
}

# Ассет в Dart-строке: 'assets/licenses/...'. Голый префикс
# 'assets/licenses/' (обрезка в подписи) ассетом не считается.
DART_ASSET = re.compile(r"'(assets/licenses/[^']+)'")


def dart_assets(path: Path) -> set[str]:
    return set(DART_ASSET.findall(path.read_text(encoding="utf-8")))


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class TestLicenseCopies(unittest.TestCase):
    """Копии в окне - те же байты, что источники в корне."""

    def test_copies_are_byte_identical_to_sources(self):
        for copy, source in COPIES.items():
            target = ASSETS / copy
            self.assertTrue(target.is_file(), f"{copy}: копия не найдена")
            got = target.read_bytes()
            want = (ROOT / source).read_bytes()
            self.assertTrue(want, f"{source}: пустой источник")
            self.assertEqual(
                sha256(got), sha256(want),
                f"{copy}: sha256 не совпадает с {source} - копия уехала от "
                "источника (правь копию из источника, а не наоборот)")
            self.assertEqual(got, want, f"{copy}: байты не равны {source}")

    def test_asset_set_is_exactly_the_map(self):
        found = {path.relative_to(ASSETS).as_posix()
                 for path in ASSETS.rglob("*") if path.is_file()}
        self.assertEqual(sorted(found), sorted(COPIES),
                         "набор копий разошёлся с картой: лишний файл не "
                         "сверяется, недостающий не показан")

    def test_pubspec_registers_the_license_assets(self):
        text = PUBSPEC.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^  assets:\s*$",
                         "pubspec не объявляет assets - копии не попадут в "
                         "сборку окна")
        for directory in ("assets/licenses/", "assets/licenses/choreia/",
                          "assets/licenses/libmpv/"):
            self.assertIn(f"- {directory}", text,
                          f"pubspec не регистрирует {directory}")

    def test_both_dart_lists_cover_every_copy(self):
        expected = {f"assets/licenses/{copy}" for copy in COPIES}
        self.assertEqual(dart_assets(LICENSES_DART), expected,
                         "licenses.dart: LicenseRegistry покрывает не все "
                         "копии (или выдумал ассет)")
        self.assertEqual(dart_assets(ABOUT_DART), expected,
                         "about_screen.dart: список экрана покрывает не все "
                         "копии (или выдумал ассет)")


class TestComponentNames(unittest.TestCase):
    """Словарь называет компоненты на обоих языках, а не молчит."""

    def text(self, key: str, lang: str) -> str:
        self.assertIn(key, i18n._TEXTS, f"{key}: подписи нет в словаре")
        value = i18n._TEXTS[key].get(lang, "")
        self.assertTrue(value, f"{key}: пустой {lang}")
        return value

    def test_choreia_and_libmpv_are_named(self):
        for lang in ("ru", "en"):
            self.assertIn("Choreia", self.text("about.license.choreia", lang))
            self.assertIn("MIT", self.text("about.license.choreia", lang))
            self.assertIn("LGPL-2.1-or-later",
                          self.text("about.license.libmpv", lang))
            self.assertIn("GPL-3.0-or-later",
                          self.text("about.license.gpl", lang))

    def test_third_party_line_names_the_components(self):
        for lang in ("ru", "en"):
            line = self.text("about.third_party", lang)
            for component in ("Flutter", "Choreia", "MIT", "libmpv",
                               "LGPL-2.1-or-later", "mpv", "FFmpeg"):
                self.assertIn(component, line,
                              f"about.third_party/{lang} не называет "
                              f"{component}")


if __name__ == "__main__":
    unittest.main()
