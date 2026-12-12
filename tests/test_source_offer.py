"""Страж source offer: libmpv и MSYS2-замыкание окна названы, ссылки - https.

SOURCE-OFFER.md уезжает рядом с exe (`tools/build_legal_pack.py`). Для
libmpv (LGPL) и 26 DLL MSYS2 clang64 соответствующая исходная форма -
upstream-проект, версия и адрес: молчание или http-ссылка сделали бы
предложение неполным. Проверяем:

  * каждая DLL и каждый пакет из runtime-таблицы `THIRD_PARTY_NOTICES.md`
    названы в `SOURCE-OFFER.md` по имени (и версия - по строке версии);
  * все ссылки в `SOURCE-OFFER.md` - `https://` (http и прочие схемы - отказ);
  * GPL-текст и `SOURCE-OFFER.md` входят в юр-пак, и `--check` юр-пака чист;
  * письменное предложение называет контакт, срок и LGPL-компоненты;
  * `THIRD_PARTY_NOTICES.md` ссылается обратно на source offer.
"""

import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OFFER = ROOT / "SOURCE-OFFER.md"
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"


def _load_tool():
    """Загрузить tools/build_legal_pack.py: tools - не пакет, имя не импортируется."""
    spec = importlib.util.spec_from_file_location(
        "build_legal_pack", ROOT / "tools" / "build_legal_pack.py")
    assert spec and spec.loader, "tools/build_legal_pack.py не загружается"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load_tool()

# Заголовок runtime-таблицы notices: по нему находится именно замыкание окна,
# а не таблицы exe и Python-пакетов.
RUNTIME_HEADER = "Компонент (DLL, версия пакета MSYS2)"
DLL = re.compile(r"([A-Za-z0-9+_.-]+\.dll)")
PACKAGE = re.compile(r"\(([^()]*)\)")
VERSIONED = re.compile(r"(.+?)\s+(\d[^\s]*)")
URL = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://")


def runtime_rows(text: str) -> list[str]:
    """Строки runtime-таблицы notices (первая колонка - DLL и пакет)."""
    rows: list[str] = []
    inside = False
    for line in text.splitlines():
        if RUNTIME_HEADER in line:
            inside = True
            continue
        if not inside:
            continue
        if line.startswith("|"):
            rows.append(line)
        elif line.strip():
            break
    return rows


def first_cell(row: str) -> str:
    return row.strip().strip("|").split("|")[0]


class TestRuntimeComponents(unittest.TestCase):
    """Каждый поставляемый DLL назван в source offer - по имени и версии."""

    def setUp(self):
        self.rows = runtime_rows(NOTICES.read_text(encoding="utf-8"))
        self.offer = OFFER.read_text(encoding="utf-8")

    def test_runtime_table_is_not_silently_empty(self):
        self.assertGreaterEqual(len(self.rows), 25,
                                "runtime-таблица notices сузилась - проверка не должна "
                                "молча проходить")
        dlls = [name for row in self.rows for name in DLL.findall(first_cell(row))]
        self.assertGreaterEqual(len(dlls), 27,
                                "libmpv плюс 26 DLL MSYS2: состав назван не полностью")

    def test_every_runtime_component_is_named_in_the_source_offer(self):
        missing = []
        for row in self.rows:
            cell = first_cell(row)
            for dll in DLL.findall(cell):
                if dll not in self.offer:
                    missing.append(dll)
            package = PACKAGE.search(cell)
            match = VERSIONED.match(package.group(1)) if package else None
            if not match:
                continue  # libmpv: коммит mpv и FFmpeg названы отдельно
            name, version = match.group(1), match.group(2)
            if name not in self.offer:
                missing.append(name)
            if version not in self.offer:
                missing.append(f"{name} {version}")
        self.assertEqual(missing, [],
                         "SOURCE-OFFER.md не называет runtime-компоненты из "
                         "THIRD_PARTY_NOTICES.md - source offer неполон")

    def test_libmpv_commit_and_ffmpeg_are_named(self):
        self.assertIn("afd386480c27e8556e9fdef503a9ca82ab754d4f", self.offer,
                      "source offer не пинит коммит mpv")
        self.assertIn("FFmpeg 8.1", self.offer, "source offer не называет FFmpeg")
        self.assertIn("ffmpeg-8.1.tar.xz", self.offer,
                      "source offer не называет tarball FFmpeg")

    def test_links_are_https(self):
        schemes = sorted({match.group(1).lower() for match in URL.finditer(self.offer)})
        self.assertEqual(schemes, ["https"],
                         "в SOURCE-OFFER.md есть ссылки не https:// - source offer "
                         "должен вести на защищённый источник")
        self.assertGreaterEqual(len(URL.findall(self.offer)), 20,
                                "source offer почти не ссылается на источники")

    def test_written_offer_names_contact_term_and_lgpl_components(self):
        self.assertIn("vilminessa@gmail.com", self.offer,
                      "written offer не называет контакт")
        self.assertIn("three years", self.offer,
                      "written offer не называет срок хранения исходника")
        self.assertIn("Written offer", self.offer,
                      "в source offer нет раздела письменного предложения")
        for component in ("libmpv", "libplacebo", "libiconv", "fribidi",
                          "glib2", "graphite2", "gettext-runtime"):
            self.assertIn(component, self.offer,
                          f"written offer не связывает LGPL-компонент {component}")

    def test_notices_point_back_to_the_source_offer(self):
        notices = NOTICES.read_text(encoding="utf-8")
        self.assertIn("SOURCE-OFFER.md", notices,
                      "THIRD_PARTY_NOTICES.md не ссылается на source offer")
        self.assertIn("Window native runtime", notices,
                      "обратная ссылка не называет раздел source offer")


class TestLegalPackCarriesTheOffer(unittest.TestCase):
    """GPL-текст и source offer уезжают в юр-пак, и пак проходит --check."""

    def test_gpl_text_and_source_offer_are_packed(self):
        self.assertIn("LICENSE", BUILD.PACK_FILES, "в юр-пак не входит GPL-текст")
        self.assertIn("SOURCE-OFFER.md", BUILD.PACK_FILES,
                      "в юр-пак не входит source offer")
        self.assertTrue((ROOT / BUILD.CANONICAL_FILE).is_file(),
                        "нет канонического якоря GPL-текста")

    def test_legal_pack_check_is_clean(self):
        code, errors = BUILD.build(check_only=True, want_zip=False)
        self.assertEqual((code, errors), (0, []), errors)


if __name__ == "__main__":
    unittest.main()
