"""Подписи интерфейса (M15): русский по умолчанию, английский - второй язык.

Что сверяет тест:
  * переключение языка действительно меняет подписи, которые UI рисует
    (ключи из разметки и из t() в app.js покрыты словарём на обоих языках);
  * непокрытый ключ остаётся русским: UI держит русскую строку как fallback
    и не показывает пустоту (никто не переводит «всё подряд»);
  * карточка настроек: на русском подписи остаются из settings_schema
    (schema_labels возвращает пустую карту), на английском - покрываются;
  * нейтральные публичные тексты: взрослая площадка называется «взрослая
    площадка» / "adult site", без её имени и доменов;
  * превью (mock в app.js) покрывает те же ключи: проверка переключения
    языка в превью не «рисуется» другим словарём.
"""

import re
import sys
import unittest
from pathlib import Path

from app import i18n, settings_schema
from tests.test_gui import GuiCase

UI = Path(__file__).resolve().parent.parent / "ui_src"
HTML = UI / "index.html"
JS = UI / "app.js"

# Генератор ARB и страж локализации - скрипты tools (как в test_flutter_mirror).
TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

# Сознательно не переводимые ключи - один список в app/i18n.py (RU_ONLY):
# его же читает страж ARB для Flutter, локальной копии здесь нет.


def referenced_keys() -> set:
    """Ключи подписей, которые UI реально использует (разметка + код)."""
    html = HTML.read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    keys = set(re.findall(r'data-l(?:-tip|-ph)?="([^"]+)"', html))
    keys |= set(re.findall(r'\bt\(\s*"([^"]+)"', js))
    return keys


class TestLanguageRegistry(unittest.TestCase):
    def test_languages_and_normalize(self):
        self.assertEqual(i18n.languages(),
                         [["ru", "Русский"], ["en", "English"]])
        self.assertEqual(i18n.language_ids(), ("ru", "en"))
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "ru")
        self.assertEqual(i18n.normalize("en"), "en")
        self.assertEqual(i18n.normalize("de"), "ru")      # битый -> русский
        self.assertEqual(i18n.normalize(None), "ru")
        self.assertEqual(i18n.normalize(""), "ru")

    def test_translation_and_fallback(self):
        self.assertEqual(i18n.t("tab.library", "ru"), "Библиотека")
        self.assertEqual(i18n.t("tab.library", "en"), "Library")
        # Битый язык: русская подпись, а не пустота и не английский.
        self.assertEqual(i18n.t("tab.library", "klingon"), "Библиотека")
        # Ключ без перевода остаётся русским.
        self.assertEqual(i18n.t("dlg.first_send.text", "en"),
                         i18n.t("dlg.first_send.text", "ru"))
        # Совсем неизвестный ключ - пустая строка: UI подставит свою
        # русскую подпись из разметки/кода.
        self.assertEqual(i18n.t("tab.unknown", "en"), "")
        self.assertFalse(i18n.has("tab.unknown"))

    def test_referenced_keys_are_covered(self):
        keys = referenced_keys()
        self.assertTrue(keys, "UI не использует ни одной подписи словаря")
        missing = sorted(key for key in keys if not i18n.has(key))
        self.assertEqual(missing, [],
                         f"ключи UI отсутствуют в словаре: {missing}")
        no_en = sorted(key for key in keys if key not in i18n.RU_ONLY
                       and not i18n.t(key, "en"))
        self.assertEqual(no_en, [],
                         f"переключение языка не покрывает эти подписи UI: {no_en}")

    def test_markup_has_attributes_for_switched_labels(self):
        html = HTML.read_text(encoding="utf-8")
        for key in ("tab.library", "tab.sync", "tab.queue", "tab.settings",
                    "btn.rescan", "btn.add", "btn.stop", "col.status",
                    "col.title", "col.channel", "col.dur", "col.date",
                    "col.size", "ph.search"):
            self.assertRegex(html, rf'data-l(?:-tip|-ph)?="{re.escape(key)}"',
                             f"разметка не помечена ключом {key}: переключение "
                             "языка её не тронет")
        # Язык страницы (атрибут lang) меняет app.js - признак смены языка.
        self.assertRegex(JS.read_text(encoding="utf-8"),
                         r"document\.documentElement\.lang\s*=")

    def test_texts_maps_by_language(self):
        ru = i18n.ui_texts("ru")
        self.assertEqual(ru["tab.library"], "Библиотека")
        self.assertEqual(ru["tab.settings"], "Настройки")
        self.assertIn("dlg.first_send.text", ru)   # русская подпись есть всегда

        en = i18n.ui_texts("en")
        self.assertEqual(en["tab.library"], "Library")
        self.assertNotIn("dlg.first_send.text", en,
                         "непокрытый ключ не должен попадать в карту второго "
                         "языка: UI показывает русскую подпись из разметки")
        # Битый язык -> полная русская карта (не смесь двух языков).
        self.assertEqual(i18n.ui_texts("klingon"), i18n.ui_texts("ru"))
        # Английская карта действительно английская: в ней нет кириллицы,
        # и непокрытые ключи в неё не попадают (см. dlg.first_send.text выше).
        self.assertFalse(any(any(char in "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЭЮЯабвгде"
                                 "жзиклмнопрстуфхцчшщэюя" for char in value)
                             for value in en.values()),
                         "карта en содержит русские подписи - переключение "
                         "языка показало бы смесь")
        self.assertTrue(set(en) < set(ru),
                        "карта en должна быть подмножеством русских подписей")

    def test_adult_site_name_is_neutral(self):
        self.assertEqual(i18n.adult_site_name("ru"), "Взрослая площадка")
        self.assertEqual(i18n.adult_site_name("en"), "Adult site")
        for language in ("ru", "en"):
            name = i18n.adult_site_name(language)
            self.assertNotIn("pornhub", name.lower())
            self.assertNotIn("PornHub", name)

    def test_dictionary_has_no_site_names_or_domains(self):
        """Публичные тексты не содержат имени площадки и её домена."""
        blob = "\n".join(value for entry in i18n._TEXTS.values()
                         for value in entry.values())
        self.assertNotIn("PornHub", blob)
        self.assertNotIn("pornhub.com", blob.lower())
        self.assertNotIn("PornHub", settings_schema.field("col_tags")["hint"])

    def test_schema_labels_only_for_second_language(self):
        self.assertEqual(i18n.schema_labels("ru"), {},
                         "русские подписи карточки берются из схемы - "
                         "переписывать их нечем")
        labels = i18n.schema_labels("en")
        visible = {field["key"] for field in settings_schema.schema()}
        self.assertTrue(labels)
        self.assertTrue(set(labels) <= visible,
                        f"перевод полей, которых нет в карточке: {set(labels) - visible}")
        for key, item in labels.items():
            self.assertTrue(item.get("label"), f"{key}: нет подписи поля")
            self.assertTrue(item.get("hint"), f"{key}: нет пояснения поля")
        self.assertEqual(labels["theme"]["label"], "Theme")
        self.assertEqual(labels["language"]["label"], "Interface language")
        self.assertEqual(labels["font_size"]["label"], "Font size, pixels")
        self.assertEqual(labels["font_family"]["label"], "Font family")
        self.assertEqual(labels["font_scale"]["label"], "Text size multiplier")
        self.assertEqual(labels["show_adult_tab"]["label"],
                         "Show the adult site tab")
        self.assertEqual(labels["subtitle_asr_engine"]["label"],
                         "Speech recognition (ASR)")
        self.assertEqual(labels["subtitle_mt_engine"]["label"],
                         "Subtitle translation")
        self.assertEqual(labels["subtitle_prefer_lang"]["label"],
                         "Player track language")

    def test_sections_cover_card_sections(self):
        sections = i18n.sections("en")
        names = {field["section"] for field in settings_schema.schema()
                 if field["section"]}
        self.assertTrue(names <= set(sections),
                        f"названия разделов не переведены: {names - set(sections)}")
        self.assertEqual(sections["Библиотека"], "Library")
        self.assertEqual(sections["Внешний вид"], "Appearance")
        self.assertEqual(sections["Аккаунт Google"], "Google account")
        self.assertEqual(sections["Субтитры"], "Subtitles")
        # fallback: раздел без перевода остаётся русским именем из схемы
        self.assertEqual(i18n.sections("ru")["Загрузка"], "Загрузка")

    def test_preview_mock_covers_same_keys(self):
        """Превью переключает язык тем же словарём - иначе проверка пустая."""
        js = JS.read_text(encoding="utf-8")
        match = re.search(r"var MOCK_EN\s*=\s*\{(.*?)\};", js, flags=re.DOTALL)
        self.assertTrue(match, "в превью нет карты второго языка (MOCK_EN)")
        covered = set(re.findall(r'"([^"]+)"\s*:', match.group(1)))
        missing = sorted(key for key in referenced_keys()
                         if key not in i18n.RU_ONLY and key not in covered)
        self.assertEqual(missing, [],
                         f"мок превью не покрывает подписи: {missing}")


class TestFacesConsentTexts(unittest.TestCase):
    """Ф8: тексты opt-in биометрии полны на обоих языках и называют границы."""

    KEYS = ("faces.optin.title", "faces.optin.text", "faces.optin.check",
            "faces.enable", "faces.disable", "faces.enabled", "faces.disabled",
            "faces.consent_at", "faces.consent_none", "faces.denied.consent",
            "faces.denied.remote", "faces.disable.kept")

    def test_keys_are_covered_in_both_languages(self):
        for key in self.KEYS:
            with self.subTest(key=key):
                self.assertTrue(i18n.has(key), key)
                self.assertTrue(i18n.t(key, "ru"), key)
                self.assertTrue(i18n.t(key, "en"), key)
                self.assertNotEqual(i18n.t(key, "ru"), i18n.t(key, "en"), key)

    def test_optin_russian_text_names_what_where_and_why(self):
        text = i18n.t("faces.optin.text", "ru")
        for needle in ("лица", "эмбеддинги", "кропы", "профиле",
                       "GDPR", "152-ФЗ", "BIPA", "локально",
                       "Имена не присваиваются", "по человеку",
                       "все сразу", "выключение"):
            self.assertIn(needle, text,
                          f"текст opt-in не называет {needle!r}")

    def test_optin_english_text_names_what_where_and_why(self):
        text = i18n.t("faces.optin.text", "en")
        for needle in ("faces", "embeddings", "crops", "profile",
                       "GDPR", "152-FZ", "BIPA", "locally",
                       "Names are not assigned", "per person",
                       "all at once", "disabling"):
            self.assertIn(needle, text,
                          f"opt-in text does not name {needle!r}")


class TestLanguageApi(GuiCase):
    """API окна: подписи текущего языка и смена языка (факт в настройках)."""

    def test_ui_texts_reports_current_language(self):
        api = self.make_api()
        got = api.ui_texts()
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["language"], "ru")
        self.assertEqual(got["texts"]["tab.library"], "Библиотека")
        self.assertEqual(got["labels"], {},
                         "на русском подписи карточки берются из схемы")
        self.assertEqual(got["adult_site"], "Взрослая площадка")

    def test_language_switch_persists_and_relabels(self):
        api = self.make_api()
        res = api.language_set("en")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["language"], "en")
        self.assertEqual(res["texts"]["tab.library"], "Library")
        self.assertEqual(res["sections"]["Внешний вид"], "Appearance")
        self.assertEqual(res["adult_site"], "Adult site")
        self.assertEqual(res["settings"]["language"], "en")

        again = api.ui_texts()
        self.assertEqual(again["language"], "en",
                         "язык должен сохраняться в настройках между вызовами")
        self.assertEqual(again["texts"]["col.status"], "Status")
        self.assertEqual(again["adult_site"], "Adult site")

    def test_broken_language_returns_russian(self):
        api = self.make_api()
        api.language_set("de")
        got = api.ui_texts()
        self.assertEqual(got["language"], "ru")
        self.assertEqual(got["labels"], {})
        self.assertEqual(got["texts"]["tab.library"], "Библиотека")

    def test_language_list(self):
        api = self.make_api()
        got = api.language_list()
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["languages"], i18n.languages())
        self.assertEqual(got["language"], "ru")

    def test_theme_list_reports_language(self):
        api = self.make_api()
        api.language_set("en")
        self.assertEqual(api.theme_list()["language"], "en",
                         "список тем должен называть текущий язык")


class TestFlutterArb(unittest.TestCase):
    """ARB для Flutter (ui_flutter/lib/l10n) собираются из того же словаря.

    gen_l10n не принимает ключи с точками, поэтому ресурс называется
    геттером camelCase, а исходные ключи лежат в ARB картой KEY_MAP. Тест
    сверяет генерацию, карту и отказы стража: расхождение называется, а не
    молчит.
    """

    @classmethod
    def setUpClass(cls):
        import build_flutter_l10n as gen
        import check_flutter_mirror as mirror
        cls.gen = gen
        cls.mirror = mirror
        cls.ru = mirror.arb_data(mirror.L10N_RU)
        cls.en = mirror.arb_data(mirror.L10N_EN)

    def test_ru_only_is_the_single_list(self):
        self.assertEqual(
            i18n.RU_ONLY,
            frozenset(key for key, entry in i18n._TEXTS.items()
                      if not entry.get("en")),
            "RU_ONLY разошёлся с ключами без английского варианта")

    def test_getter_map_is_explicit_and_collision_free(self):
        mapping = self.gen.getter_map()
        self.assertEqual(set(mapping), set(i18n._TEXTS),
                         "карта геттеров покрывает не весь словарь")
        self.assertEqual(self.gen.getter_collisions(), {},
                         "два ключа дают один геттер gen_l10n")
        self.assertEqual(mapping["tab.library"], "tabLibrary")
        self.assertEqual(mapping["settings.serve_enabled.label"],
                         "settingsServeEnabledLabel")

    def test_arb_matches_generation(self):
        for path, text in self.gen.render().items():
            self.assertEqual(path.read_text(encoding="utf-8"), text,
                             f"{path.name} не совпадает с генерацией")

    def test_guard_passes(self):
        self.assertEqual(self.mirror.l10n_problems(), [])

    def test_original_keys_are_preserved_in_arb(self):
        for data in (self.ru, self.en):
            key_map = data[self.gen.KEY_MAP]
            self.assertTrue(key_map, "карта исходных ключей пуста")
            for getter, key in key_map.items():
                self.assertEqual(self.gen.getter_name(key), getter,
                                 f"{key}: геттер в карте не по правилу")

    def test_cyrillic_in_en_is_named(self):
        en = dict(self.en)
        en["tabLibrary"] = "Библиотека"
        problems = self.mirror.l10n_problems(ru=self.ru, en=en)
        self.assertTrue(any("кириллица" in line for line in problems), problems)

    def test_missing_en_translation_is_named(self):
        en = dict(self.en)
        del en["tabLibrary"]
        problems = self.mirror.l10n_problems(ru=self.ru, en=en)
        self.assertTrue(any("tabLibrary" in line and "RU_ONLY" in line
                            for line in problems), problems)

    def test_ru_only_translated_is_named(self):
        en = dict(self.en)
        en["dlgFirstSendText"] = "The file goes to other people."
        problems = self.mirror.l10n_problems(ru=self.ru, en=en)
        self.assertTrue(any("RU_ONLY" in line for line in problems), problems)

    def test_placeholder_mismatch_is_named(self):
        en = dict(self.en)
        en["tabLibrary"] = "Library {count}"
        problems = self.mirror.l10n_problems(ru=self.ru, en=en)
        self.assertTrue(any("плейсхолдер" in line for line in problems), problems)

    def test_empty_value_is_named(self):
        ru = dict(self.ru)
        ru["tabLibrary"] = ""
        problems = self.mirror.l10n_problems(ru=ru, en=self.en)
        self.assertTrue(any("пуст" in line for line in problems), problems)

    def test_key_map_drift_is_named(self):
        ru = dict(self.ru)
        ru[self.gen.KEY_MAP] = dict(ru[self.gen.KEY_MAP])
        ru[self.gen.KEY_MAP]["tabLibrary"] = "tab.wrong"
        problems = self.mirror.l10n_problems(ru=ru, en=self.en)
        self.assertTrue(any(self.gen.KEY_MAP in line for line in problems),
                        problems)

    def test_every_localized_dart_label_has_its_resource(self):
        """Каждый `_L10n.x` окна читает ресурс ARB, и ru-ресурс не разошёлся
        с русской константой Dart: перевод не потерян и не выдуман."""
        lib = Path(__file__).resolve().parent.parent / "ui_flutter" / "lib"
        getter_line = re.compile(
            r"static String get (\w+) => AppI18n\.text\("
            r"\(l10n\) => l10n\.(\w+), (\w+)\);")
        messages_ru = self.mirror.arb_messages(self.ru)
        messages_en = self.mirror.arb_messages(self.en)
        key_of = {getter: key for key, getter in self.gen.getter_map().items()}
        checked = 0
        for path in sorted(lib.glob("*.dart")):
            text = path.read_text(encoding="utf-8")
            for local, getter, const_name in getter_line.findall(text):
                with self.subTest(file=path.name, getter=getter):
                    self.assertIn(getter, messages_ru,
                                  f"{local}: ресурс ru потерян")
                    if key_of.get(getter) not in i18n.RU_ONLY:
                        self.assertIn(getter, messages_en,
                                      f"{local}: en-перевод потерян")
                    try:
                        declared = self.mirror.dart_text_constant(
                            text, const_name, path.name)
                    except AssertionError:
                        continue  # константа объявлена в другом файле
                    if "\\" in declared:
                        # dart_text_constant знает только \n \r \t \' \\;
                        # незнакомый escape Dart (\b, \O) он оставляет
                        # буквально, а значение ARB - как в рантайме.
                        continue
                    self.assertEqual(
                        messages_ru[getter], declared,
                        f"{local}: ru-ресурс разошёлся с константой "
                        f"{const_name}")
                checked += 1
        self.assertGreater(checked, 500,
                           "сверка нашла слишком мало локализованных подписей")


if __name__ == "__main__":
    unittest.main()
