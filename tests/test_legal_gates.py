"""Стражи §5.3 LEGAL-REVIEW: возрастные и AUP-гейты не ослаблены.

Тесты не дублируют test_adult_gate.py и test_gui.py - они закрепляют то,
что те тесты не проверяют в коде:

  * legal.accept() вызывается ровно из двух названных явных точек: фасада
    legal_accept (клик человека в окне) и faces_enable (явный флаг
    биометрии из диалога лиц, только у машины сервера); авто-accept нет
    в gui.py, mesh/*, wormhole.py и настройках (скан по обоим видам
    импорта);
  * серверная смена настройки (mesh_enabled) не пишет юридические факты:
    включение mesh фиксирует согласие только UI по явному принятию правил;
  * гейт включения mesh в UI требует принятого AUP (aup_accepted_at) и
    регистрирует одноразовое предупреждение о передаче (first_send);
    отказ возвращает переключатель в выключенное состояние - это отказ,
    а не «мягкое предупреждение»;
  * операции mesh отказывают, когда участие выключено, и отказ называет
    причину (секция Mesh) - молчания нет;
  * первая передача по wormhole требует first_send_accepted, отказ называет
    причину (права на файл), и сам отказ НЕ пишет факт согласия;
  * даты не откатываются: повторное принятие с другим штампом сохраняет
    первую дату; first_send_accepted не сбрасывается пустым вызовом;
  * legal.json читают и пишут только через app/legal.py: ни один код-файл
    (включая тесты и инструменты) не открывает файл по имени напрямую;
  * Dart-исходники ui_flutter/lib сканируются тем же текстовым приёмом
    (S-G6): legal_accept без aup/adult-флагов, adult-вкладка без adult_ok,
    wormhole_send без first_send и legal.json мимо app/legal.py валят тест
    с названной причиной; гейт mesh в Dart, пока не построен (волна W3c),
    обязан быть назван волной, а построенный сверяется структурой
    legal_state -> диалог -> legal_accept(aup, first_send), отказ
    возвращает переключатель выключенным;
  * массовый гейт 18+ - один помощник _bulk_adult, его вызывают пять
    массовых эндпоинтов, помощник читает факт, а не пишет его;
  * ключи согласий не попадают в форму настроек (app/settings_schema.py);
  * dedicated-тест возрастного гейта не уменьшается: test_adult_gate.py
    содержит не меньше 16 проверок.
"""

import importlib
import re
import unittest
from pathlib import Path
from unittest import mock

from tests.test_gui import GuiCase

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
UI_JS = ROOT / "ui_src" / "app.js"
UI_FLUTTER_LIB = ROOT / "ui_flutter" / "lib"

CONSENT_KEYS = ("aup_accepted_at", "adult_ok", "first_send_accepted",
                "biometrics_ok", "faces_enabled")
CONSENT_FLAGS = ("aup", "adult", "first_send", "biometrics")


def enclosing_function(lines: list[str], index: int) -> str:
    """Имя функции, содержащей строку index (0-based), или "" вне функции."""
    for i in range(index, -1, -1):
        match = re.match(r"\s*def (\w+)\(", lines[i])
        if match:
            return match.group(1)
    return ""


def line_hits(paths, pattern: str) -> list[tuple[Path, int, str]]:
    """Строки файлов, совпадающие с регулярным выражением."""
    compiled = re.compile(pattern)
    hits: list[tuple[Path, int, str]] = []
    for path in paths:
        lines = path.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines, 1):
            if compiled.search(line):
                hits.append((path, index, line.strip()))
    return hits


def code_files() -> list[Path]:
    """Код репозитория: py, js, bat, cmd, html, css, воркфлоу (доки вне)."""
    skip_first_dirs = {"build", "dist", "release_pack", "client_dist",
                       "licenses", ".git"}
    out: list[Path] = []
    for glob in ("**/*.py", "**/*.js", "**/*.bat", "**/*.cmd", "**/*.html",
                 "**/*.css", ".github/workflows/*.yml"):
        for p in ROOT.glob(glob):
            if p.relative_to(ROOT).parts[0] in skip_first_dirs:
                continue
            out.append(p)
    return sorted(set(out))


def dart_sources() -> dict[Path, str]:
    """Dart-исходники окна: файл -> текст (тот же текстовый приём, что JS)."""
    return {path: path.read_text(encoding="utf-8")
            for path in sorted(UI_FLUTTER_LIB.rglob("*.dart"))}


def dart_code_lines(text: str) -> list[tuple[int, str]]:
    """(номер, строка) без строк-комментариев: вызов в комментарии не считается."""
    return [(index, line) for index, line in enumerate(text.splitlines(), 1)
            if not line.lstrip().startswith("//")]


def dart_call_sites(text: str, name: str) -> list[tuple[int, str]]:
    """(строка, аргументы) вызовов фасада call('name', ...) с балансом скобок.

    Имя фасада в Dart приходит строкой (`facade.call('legal_accept', ...)`),
    поэтому ищется `call(` + имя в кавычках, а не имя как функция.
    """
    out: list[tuple[int, str]] = []
    pattern = re.compile(rf"\bcall\(\s*['\"]{re.escape(name)}['\"]")
    lines = text.splitlines()
    for match in pattern.finditer(text):
        index = text.count("\n", 0, match.start())
        if lines[index].lstrip().startswith("//"):
            continue
        open_paren = text.find("(", match.start())
        depth = 0
        end = open_paren
        while end < len(text):
            char = text[end]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    break
            end += 1
        out.append((index + 1, text[match.end():end]))
    return out


def passes_flag(args: str, flag: str) -> bool:
    """Флаг согласия передан в аргументах вызова: `flag: true`."""
    return re.search(rf"\b{re.escape(flag)}['\"]?\s*:\s*true\b",
                     args) is not None


def dart_legal_problems(sources: dict[Path, str]) -> list[str]:
    """Ослабления юр-гейтов в Dart: пустой список - канон держится (S-G6)."""
    problems: list[str] = []
    for path, text in sources.items():
        rel = path.relative_to(ROOT).as_posix()
        for line, args in dart_call_sites(text, "legal_accept"):
            if not any(passes_flag(args, flag) for flag in CONSENT_FLAGS):
                problems.append(
                    f"{rel}:{line}: legal_accept без флага согласия - "
                    "принятие не регистрирует, что именно принято")
            if passes_flag(args, "adult") and not passes_flag(args, "aup"):
                problems.append(
                    f"{rel}:{line}: adult без aup - канон app.js:6784 "
                    "фиксирует оба факта одним явным принятием")
        if path.name != "settings.dart" and "show_adult_tab" in text \
                and "adult_ok" not in text:
            problems.append(
                f"{rel}: show_adult_tab без adult_ok - флаг показа не "
                "заменяет подтверждение 18+ (S-E1)")
        if dart_call_sites(text, "wormhole_send"):
            # Правило файловое (слабее идеального «на каждый вызов»): файл,
            # который передаёт файл, обязан иметь И обработку need_confirm,
            # И принятие first_send - одного из двух мало.
            first_send = any(
                passes_flag(args, "first_send")
                for _line, args in dart_call_sites(text, "legal_accept"))
            if not first_send or "need_confirm" not in text:
                problems.append(
                    f"{rel}: wormhole_send без first_send/need_confirm - "
                    "первая передача уйдёт без предупреждения (S-G2)")
        for index, line in dart_code_lines(text):
            if "legal.json" in line and re.search(
                    r"readAs|writeAs|File\(|open\(|read_text|write_text", line):
                problems.append(
                    f"{rel}:{index}: legal.json открывается напрямую - "
                    "факты читает и пишет только app/legal.py")
    return problems


def dart_mesh_gate_problems(sources: dict[Path, str]) -> list[str]:
    """S-G1 в Dart: включение mesh идёт через AUP-диалог, либо названо волной.

    Построенный гейт сверяется структурой (как JS-скан выше): legal_state ->
    проверка aup_accepted_at -> диалог правил -> legal_accept(aup,
    first_send); отказ возвращает переключатель выключенным. Пока гейт не
    построен (волна W3c), его отсутствие обязано быть названо волной в
    Dart-тексте: молчаливое отсутствие выглядело бы полным интерфейсом.
    """
    settings = sources.get(UI_FLUTTER_LIB / "settings.dart", "")
    branch = [line for _index, line in dart_code_lines(settings)
              if "mesh_enabled" in line and "'key': 'mesh_enabled'" not in line]
    if not branch:
        named = [path.relative_to(ROOT).as_posix()
                 for path, text in sources.items()
                 if re.search(r"волна W\d", text)
                 and re.search(r"AUP|adult_ok|first_send", text)]
        if named:
            return []
        return ["юр-гейты AUP/adult/first_send не построены в Dart и это "
                "нигде не названо волной - молчаливое отсутствие гейта "
                "включения mesh (S-G1)"]
    problems: list[str] = []
    missing = [name for name in ("legal_state", "aup_accepted_at")
               if name not in settings]
    accepts = dart_call_sites(settings, "legal_accept")
    if not any(passes_flag(args, "aup") and passes_flag(args, "first_send")
               for _line, args in accepts):
        missing.append("legal_accept с aup и first_send")
    if not re.search(r"value: false|_save\(entry, false\)|"
                     r"_overrides\[key\] = false", settings):
        missing.append("возврат переключателя при отказе")
    if missing:
        problems.append(
            "ui_flutter/lib/settings.dart: ветка mesh_enabled есть, но гейт "
            "AUP ослаблен - нет " + ", ".join(missing))
    return problems


class LegalFactsCase(GuiCase):
    """Факты согласий - в изолированном профиле теста.

    Без патча гейты читали бы настоящие принятия человека (legal.json в
    профиле) и не срабатывали бы.
    """

    def setUp(self):
        super().setUp()
        patcher = mock.patch("app.legal.legal_path",
                            return_value=self.dir / "legal.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.api = self.make_api()

    def logs(self) -> list[str]:
        return self.api.poll(0)["logs"]


class TestAcceptOnlyFromUi(LegalFactsCase):
    def test_accept_called_only_from_named_entry_points(self):
        """legal.accept - только из двух явных точек, каждая названа.

        legal_accept - клик «Принять» в окне; faces_enable - явный флаг
        биометрии из диалога лиц (и только у машины сервера: гейт
        проверяет test_faces_api). Авто-accept (настройки, mesh,
        wormhole, старт воркера) запрещён: точки сверяются именами
        функций, а не «где-то в app».
        """
        hits = line_hits(sorted(APP.rglob("*.py")),
                         r"legal(_mod)?\.accept\(")
        named = []
        for path, index, _line in hits:
            lines = path.read_text(encoding="utf-8").splitlines()
            named.append((path.relative_to(ROOT).as_posix(),
                          enclosing_function(lines, index - 1)))
        self.assertEqual(sorted(named),
                         [("app/api/faces.py", "faces_enable"),
                          ("app/gui.py", "legal_accept")],
                         f"accept вне названных явных точек: {named}")

    def test_generic_settings_path_cannot_enable_faces(self):
        """faces_enabled не пишется общей формой настроек - только faces_enable."""
        self.api.save_setting({"key": "faces_enabled", "value": True})
        self.assertIs(self.api.faces_status()["enabled"], False,
                      "общий save_setting включил биометрию в обход гейта")
        self.assertEqual(self.api.legal_state()["biometrics_ok"], "")

    def test_facade_never_called_from_python_internals(self):
        """Никакой путь кода не вызывает legal_accept сам (нет авто-accept)."""
        hits = line_hits(sorted(APP.rglob("*.py")), r"self\.legal_accept\(")
        self.assertEqual(hits, [], "gui.py или mesh/wormhole вызывают "
                                  "принятие сами - авто-accept")

    def test_server_setting_change_never_writes_consent(self):
        """Смена mesh_enabled на сервере НЕ пишет юридические факты.

        UI фиксирует принятие отдельным явным действием (legal_accept);
        фасад настроек не имеет права создавать факт согласия. Старт
        сервера заглушен: проверяется именно отсутствие записи фактов.
        """
        with mock.patch("app.gui.Api._mesh_apply", lambda self: None):
            saved = self.api.save_setting({"key": "mesh_enabled", "value": True})
        self.assertIs(saved["settings"]["mesh_enabled"], True,
                      "настройка не сохранена - проверка не состоялась")
        state = self.api.legal_state()
        self.assertEqual(state["aup_accepted_at"], "",
                         "включение mesh на сервере само записало принятие "
                         "правил - авто-accept")
        self.assertFalse(state["first_send_accepted"],
                         "включение mesh само записало предупреждение о "
                         "передаче - авто-accept")
        self.assertEqual(state["adult_ok"], "",
                         "включение mesh само записало подтверждение 18+ - "
                         "авто-accept")
        self.assertEqual(state["biometrics_ok"], "",
                         "включение mesh само записало согласие на биометрию - "
                         "авто-accept")
        self.assertFalse(state["faces_enabled"],
                         "включение mesh включило распознавание лиц")


class TestMeshUiGate(LegalFactsCase):
    def test_mesh_enable_requires_aup_and_blocks_refusal(self):
        """Гейт включения mesh в UI: без принятого AUP включение не состоится.

        Сверяется структура блока, а не слова: вызов legal_state, проверка
        aup_accepted_at, диалог правил, отказ возвращает переключатель
        (input.checked = false + syncSwitch) и НЕ сохраняет настройку,
        принятие регистрирует aup И first_send.
        """
        text = UI_JS.read_text(encoding="utf-8")
        marker = re.search(r"if \(key === \"mesh_enabled\" && value\) \{",
                           text)
        self.assertIsNotNone(marker,
                             "гейт mesh_enabled в UI не найден - включение "
                             "участия стало молчаливым")
        accept_match = re.search(
            r'call\("legal_accept",\s*\{\s*aup: true,\s*first_send: true\s*\}',
            text[marker.start():])
        self.assertIsNotNone(accept_match,
                             "в гейте mesh_enabled нет вызова legal_accept с "
                             "aup и first_send - принятие не регистрируется")
        block = text[marker.start():marker.start() + accept_match.end() + 40]
        # Порядок: proceed defined -> saveSetting внутри proceed -> проверка
        # факта -> отказ -> принятие -> proceed.
        idx = {
            "proceed_def": block.find("var proceed = function"),
            "save": block.find("saveSetting(key, value);"),
            "state": block.find('call("legal_state")'),
            "aup_check": block.find("legal.aup_accepted_at"),
            "refusal": block.find("if (!accepted)"),
            "dialog": block.find("legalDialog("),
            "accept_call": block.find('call("legal_accept"'),
        }
        for name, value in idx.items():
            self.assertNotEqual(value, -1,
                                f"в гейте mesh_enabled нет элемента {name} - "
                                "проверка принятия ослаблена")
        self.assertLess(idx["proceed_def"], idx["save"])
        self.assertLess(idx["save"], idx["state"])
        self.assertLess(idx["state"], idx["aup_check"])
        self.assertLess(idx["dialog"], idx["accept_call"])
        # Отказ - возврат переключателя, а не мягкое предупреждение.
        self.assertRegex(block,
                         r"if \(!accepted\) \{[^}]*input\.checked = false;"
                         r"[^}]*syncSwitch\(input\)[^}]*return;",
                         "отказ непринявшего rules должен возвращать "
                         "переключатель в выключенное состояние")
        self.assertEqual(block.count("saveSetting(key, value);"), 1,
                         "mesh_enabled сохраняется больше одного раза - "
                         "появился путь в обход принятия")
        self.assertRegex(block,
                         r"call\(\"legal_accept\",\s*\{\s*aup: true,\s*"
                         r"first_send: true\s*\}\)",
                         "включение mesh не регистрирует принятие правил или "
                         "предупреждение о передаче (aup/first_send)")
        # proceed вызывается только после факта или после принятия.
        self.assertEqual(block.count("proceed"), 3,
                         "в блоке появились дополнительные пути включения "
                         "mesh без сверки факта")

    def test_mesh_ops_refuse_with_named_reason(self):
        """Операции mesh отказывают при выключенном участии - причина названа."""
        for op, payload in (("nick_search", {"query": "ник"}),
                            ("catalog_refresh", {}),
                            ("nick_probe", {"addr": "127.0.0.1:1"})):
            result = getattr(self.api, op)(payload)
            self.assertIn("error", result,
                          f"{op}: отказ молчаливый - вернулся успех без причины")
            self.assertIn("mesh выключено", result["error"],
                          f"{op}: отказ не называет причину выключенного "
                          "участия")


class TestFirstSendGate(LegalFactsCase):
    def test_wormhole_send_blocks_until_accepted(self):
        """Первая передача по wormhole требует first_send_accepted.

        Отказ называет причину (файл уходит другому лицу, права), и сам
        отказ НЕ пишет факт: согласие создаёт только явное принятие.
        """
        with mock.patch("app.gui.wormhole_mod.installed",
                        return_value=False):
            gated = self.api.wormhole_send({"path": "x.mp4"})
        self.assertIn("need_confirm", gated,
                      "wormhole_send отправил файл без принятого "
                      "предупреждения")
        self.assertIn("ДРУГОМУ ЛИЦУ", gated["need_confirm"],
                      "отказ не называет, что файл уходит другому лицу")
        self.assertFalse(self.api.legal_state()["first_send_accepted"],
                         "отказ-гейт сам записал согласие - авто-accept")
        self.assertFalse(any("wormhole" in line for line in self.logs()),
                         "заблокированная передача оставила ход в журнале - "
                         "отказ-гейт должен быть без хода")

        self.api.legal_accept({"first_send": True})
        with mock.patch("app.gui.wormhole_mod.installed",
                        return_value=False):
            after = self.api.wormhole_send({"path": "x.mp4"})
        self.assertNotIn("need_confirm", after,
                         "после принятия гейт не снят - передача блокируется")
        self.assertIn("не установлен", after.get("error", ""),
                      "отказ не называет, что wormhole не установлен")

    def test_dates_and_flags_do_not_roll_back(self):
        """Повторное принятие с другим штампом сохраняет первую дату.

        Юридически важен первый момент: штампы подменяются, чтобы повтор
        не выглядел победой времени. first_send_accepted не сбрасывается
        пустым вызовом accept.
        """
        stamps = ["2026-01-01T00:00:00", "2099-12-31T23:59:59"]

        def fake_stamp(fmt: str) -> str:
            return stamps.pop(0) if stamps else "2099-12-31T23:59:59"

        with mock.patch("app.legal.time.strftime", side_effect=fake_stamp):
            first = self.api.legal_accept({"aup": True, "adult": True})
            self.assertEqual(first["aup_accepted_at"], "2026-01-01T00:00:00")
            self.assertEqual(first["adult_ok"], "2026-01-01T00:00:00")
            second = self.api.legal_accept(
                {"aup": True, "adult": True, "first_send": True})
        self.assertEqual(second["aup_accepted_at"], "2026-01-01T00:00:00",
                         "второе принятие откатило дату принятия правил")
        self.assertEqual(second["adult_ok"], "2026-01-01T00:00:00",
                         "второе принятие откатило дату подтверждения 18+")
        self.assertTrue(second["first_send_accepted"])
        empty = self.api.legal_accept({})
        self.assertTrue(empty["first_send_accepted"],
                        "пустой вызов сбросил предупреждение о передаче")
        self.assertEqual(empty["aup_accepted_at"], "2026-01-01T00:00:00",
                         "пустой вызов откатил дату правил")


class TestBulkAdultGate(LegalFactsCase):
    def test_bulk_gate_is_one_helper_for_five_endpoints(self):
        """Массовые эндпоинты держат 18+ через один помощник - пять вызовов."""
        gui = APP / "gui.py"
        hits = line_hits([gui], r"self\._bulk_adult\(")
        call_sites = [hit for hit in hits if hit[2].startswith("gate =")]
        self.assertEqual(len(call_sites), 5,
                         f"число массовых эндпоинтов с гейтом изменилось: "
                         f"{len(call_sites)} - сверка с docs/archive/REVIEW-WAVE1.md "
                         "нужна вручную")
        lines = gui.read_text(encoding="utf-8").splitlines()
        for _path, index, _line in call_sites:
            name = enclosing_function(lines, index - 1)
            self.assertTrue(name.startswith("bulk"),
                            f"массовый гейт вызывается из {name} - не из "
                            "массового эндпоинта")

    def test_bulk_helper_reads_consent_not_writes(self):
        """Помощник читает adult_ok и не вызывает принятие."""
        gui = APP / "gui.py"
        hits = line_hits([gui], r"_bulk_adult\(ids\)")
        self.assertEqual(len(hits), 5,
                         "число вызовов массового гейта изменилось")
        writes = line_hits([gui], r"legal(_mod)?\.accept\(")
        self.assertTrue(all(enclosing_function(
            gui.read_text(encoding="utf-8").splitlines(), index - 1)
            == "legal_accept" for _p, index, _l in writes),
                        "write-путь принятия появился вне фасада явного клика")

    def test_consent_keys_absent_from_settings_form(self):
        """Факты согласий не вылезают в форму настроек (схема их не содержит)."""
        schema = APP / "settings_schema.py"
        hits = line_hits([schema], "|".join(re.escape(k) for k in CONSENT_KEYS))
        self.assertEqual(hits, [],
                         "ключ юридического факта попал в settings_schema - "
                         "он должен жить в app/legal.py")

    def test_adult_gate_dedicated_test_not_shrunk(self):
        """Dedicated-тест возрастного гейта не уменьшается ниже 16 проверок."""
        module = importlib.import_module("tests.test_adult_gate")
        count = unittest.TestLoader().loadTestsFromModule(module).countTestCases()
        self.assertGreaterEqual(count, 16,
                                f"test_adult_gate сокращён до {count} проверок "
                                "- возрастной гейт остался без dedicated-теста")


class TestLegalFileAccess(LegalFactsCase):
    def test_no_direct_read_or_write_of_legal_json(self):
        """legal.json открывают только через app/legal.py (по имени файла).

        Ни один код-файл - включая тесты, инструменты, воркфлоу и UI - не
        читает и не пишет файл по строке «legal.json»: путь дают только
        app/paths.py (определение) и app/legal.py (работает через
        legal_path()). Тесты патчат app.legal.legal_path, а не открывают
        файл.
        """
        read_write = re.compile(r"read_text|read_bytes|write_text|"
                                r"write_bytes|open\(|cat |Get-Content|Set-Content")
        bad = []
        for path in code_files():
            for index, line in enumerate(
                    path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if "legal.json" in line and read_write.search(line):
                    bad.append(f"{path.relative_to(ROOT)}:{index}: {line.strip()[:110]}")
        self.assertEqual(bad, [],
                         "появился путь, читающий/пишущий legal.json мимо "
                         "app/legal.py")
        # Файл с фактами создаёт только legal._write (через legal_path).
        writers = line_hits(sorted(APP.rglob("*.py")), r"legal\.json")
        self.assertEqual([w[0].name for w in writers], ["paths.py"],
                         "имя legal.json упомянут вне app/paths.py "
                         "(единственного места, где путь определён)")


class TestDartLegalGates(unittest.TestCase):
    """S-G6: юр-гейты в Dart-исходниках ui_flutter/lib - текстовый скан.

    Flutter SDK на машине может не быть: скан не запускает Dart, а читает
    исходники как текст - тот же приём, что JS-скан выше. Ослабление гейта
    (вызов legal_accept без aup, adult-вкладка без adult_ok, передача без
    first_send, legal.json мимо app/legal.py) валит тест с названной
    причиной; образцы ниже доказывают, что правила не пустые.
    """

    SETTINGS = UI_FLUTTER_LIB / "settings.dart"
    TABS = UI_FLUTTER_LIB / "tabs.dart"
    PEERS = UI_FLUTTER_LIB / "peers_card.dart"

    def test_dart_sources_are_scanned(self):
        """Скан читает именно окно Flutter, а не пустой каталог."""
        sources = dart_sources()
        self.assertIn(self.SETTINGS, sources,
                      "карточка настроек Flutter не найдена - скан читает не то")
        self.assertGreaterEqual(len(sources), 10,
                                f"Dart-исходников найдено {len(sources)} - "
                                "скан потерял файлы окна")

    def test_no_weakened_legal_gate_in_dart(self):
        """S-G6: ни один Dart-файл не ослабляет AUP/adult/first_send."""
        problems = dart_legal_problems(dart_sources())
        self.assertEqual(problems, [], "\n".join(problems))

    def test_mesh_gate_matches_canon_or_is_named(self):
        """S-G1 в Dart: гейт mesh сверяется структурой, отсутствие - волной."""
        problems = dart_mesh_gate_problems(dart_sources())
        self.assertEqual(problems, [], "\n".join(problems))

    def test_scan_catches_accept_without_aup(self):
        """Образец «adult без aup» валит скан с названной причиной."""
        base = self.SETTINGS.read_text(encoding="utf-8")
        weakened = base + (
            "\nFuture<void> weakened(Facade facade) async {\n"
            "  await facade.call('legal_accept', <String, Object?>{'adult': true});\n"
            "}\n")
        problems = dart_legal_problems({self.SETTINGS: weakened})
        self.assertTrue(any("adult без aup" in line for line in problems),
                        f"ослабление не названо: {problems}")

    def test_scan_catches_empty_accept(self):
        """Образец «legal_accept без флагов» валит скан: принятие без факта."""
        base = self.SETTINGS.read_text(encoding="utf-8")
        weakened = base + (
            "\nFuture<void> weakened(Facade facade) async {\n"
            "  await facade.call('legal_accept', <String, Object?>{});\n"
            "}\n")
        problems = dart_legal_problems({self.SETTINGS: weakened})
        self.assertTrue(any("без флага согласия" in line for line in problems),
                        f"ослабление не названо: {problems}")

    def test_scan_catches_adult_tab_without_adult_ok(self):
        """Образец «вкладка 18+ по одному show_adult_tab» валит скан (S-E1)."""
        base = self.TABS.read_text(encoding="utf-8")
        weakened = base + (
            "\nbool adultTabVisible(Map<String, Object?> settings) =>\n"
            "    settings['show_adult_tab'] == true;\n")
        problems = dart_legal_problems({self.TABS: weakened})
        self.assertTrue(any("show_adult_tab без adult_ok" in line
                            for line in problems),
                        f"ослабление не названо: {problems}")

    def test_scan_catches_wormhole_send_without_first_send(self):
        """Образец «передача файла без first_send» валит скан (S-G2).

        Файл синтетический: настоящая карточка содержит и need_confirm, и
        legal_accept(first_send), а правило файловое - на фоне настоящей
        карточки плохой вызов был бы неотличим от защищённого.
        """
        weakened = (
            "Future<void> sendIt(Facade facade, String path) async {\n"
            "  await facade.call('wormhole_send', "
            "<String, Object?>{'path': path});\n"
            "}\n")
        problems = dart_legal_problems({self.PEERS: weakened})
        self.assertTrue(any("wormhole_send" in line and "first_send" in line
                            for line in problems),
                        f"ослабление не названо: {problems}")

    def test_scan_catches_direct_legal_json_access(self):
        """Образец «legal.json напрямую» валит скан: факты только через legal.py."""
        base = self.SETTINGS.read_text(encoding="utf-8")
        weakened = base + (
            "\nFuture<String> readFacts() => File('legal.json').readAsString();\n")
        problems = dart_legal_problems({self.SETTINGS: weakened})
        self.assertTrue(any("legal.json" in line for line in problems),
                        f"ослабление не названо: {problems}")

    def test_canon_accept_is_not_flagged(self):
        """Канонное принятие (aup + first_send) скан не трогает - правило не пустое."""
        base = self.SETTINGS.read_text(encoding="utf-8")
        canon = base + (
            "\nFuture<void> accept(Facade facade) async {\n"
            "  await facade.call('legal_accept',\n"
            "      <String, Object?>{'aup': true, 'first_send': true});\n"
            "}\n")
        self.assertEqual(dart_legal_problems({self.SETTINGS: canon}), [])


if __name__ == "__main__":
    unittest.main()
