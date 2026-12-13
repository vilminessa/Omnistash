"""Страж W5: единый манифест упаковки, portable ZIP и установщик Inno Setup.

Упаковка описывается одним манифестом (tools/build_installer.py), из него
собираются обе формы - portable ZIP и installer/omnistash.iss. Проверяем, что
формы не расходятся с манифестом и что отказы названы, а не молчат:

  * .iss в репозитории совпадает с манифестом (--check), в нём есть ярлыки,
    запись в «Установленные программы» (AppId + UninstallDisplayName) и
    раздельные чекбоксы деинсталлятора - оба выключены по умолчанию, хранилища
    не удаляются ни одним путём;
  * подмена .iss, его отсутствие или лишняя строка называются файлом и
    строкой, а не «тихо прошло»;
  * отсутствие ISCC - названный отказ, а не сборка без установщика;
  * portable ZIP содержит ровно состав манифеста (на временных пустышках,
    без Flutter-сборки), отсутствие окна/exe/юр-пака называет причину;
  * воркфлоу: ci гоняет --check, release/beta ставят Flutter по пину
    (sha256), Inno Setup - закреплённой версией по sha256, собирают
    установщик и публикуют ZIP/Setup; пин в воркфлоу не расходится с
    манифестом;
  * документы называют волну.
"""

import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_tool(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    assert spec and spec.loader, f"{relative} не загружается"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load_tool("build_installer", "tools/build_installer.py")
LINT = _load_tool("check_workflows", "tools/check_workflows.py")

CI = ROOT / ".github" / "workflows" / "ci.yml"
BETA = ROOT / ".github" / "workflows" / "beta.yml"
RELEASE = ROOT / ".github" / "workflows" / "release.yml"
ISS = ROOT / "installer" / "omnistash.iss"
DOCS = ROOT / "docs" / "FLUTTER-TRANSITION.md"
STATUS = ROOT / "docs" / "STATUS.md"
FLUTTER_PIN = ROOT / "tools" / "flutter_pin.json"


class TestIssMatchesManifest(unittest.TestCase):
    """installer/omnistash.iss - сгенерированная форма манифеста."""

    def test_iss_is_committed_and_matches_the_manifest(self):
        self.assertTrue(ISS.is_file(),
                        "installer/omnistash.iss не скоммичен: --check нечего "
                        "сверять без Inno Setup и Flutter SDK")
        self.assertEqual(BUILD.check_iss(), (0, []),
                         "installer/omnistash.iss расходится с манифестом - "
                         "перегенерируйте python tools/build_installer.py --iss")

    def test_iss_is_utf8_with_bom(self):
        """Inno 6 читает скрипт как Unicode только при BOM: без него русские
        подписи станут кракозябрами на англоязычном раннере."""
        self.assertTrue(ISS.read_bytes().startswith(b"\xef\xbb\xbf"),
                        "в .iss нет UTF-8 BOM - подписи читались бы как ANSI")

    def test_setup_metadata(self):
        text = ISS.read_text(encoding="utf-8-sig")
        from version import __version__
        self.assertIn(f"AppName={BUILD.APP_NAME}", text)
        self.assertIn(f"AppVersion={__version__}", text,
                      "версия .iss не совпадает с version.py")
        self.assertIn(f"DefaultDirName={BUILD.INSTALL_DIR}", text,
                      "каталог программы не тот, что решён в §2")
        self.assertIn("PrivilegesRequired=admin", text,
                      "запись в %ProgramData% требует прав администратора")
        self.assertIn(f"OutputBaseFilename={BUILD.SETUP_NAME}", text)
        self.assertIn("SetupIconFile=..\\assets\\omnistash.ico", text)
        # запись в «Установленные программы» ведёт Inno по AppId: имя,
        # издатель и иконка обязаны быть в скрипте.
        self.assertIn(f"UninstallDisplayName={BUILD.APP_NAME}", text)
        self.assertIn(f"UninstallDisplayIcon={BUILD.APP}\\{BUILD.WINDOW_EXE}",
                      text)
        self.assertIn(f"AppPublisher={BUILD.APP_PUBLISHER}", text)
        self.assertIn("AppId={{" + BUILD.APP_ID, text,
                      "AppId не записан: GUID без удвоенной скобки Inno читает "
                      "как константу")

    def test_shortcuts_from_manifest(self):
        text = ISS.read_text(encoding="utf-8-sig")
        for name, target, params in BUILD.SHORTCUTS:
            expected = (f'Name: "{{group}}\\{name}"; '
                        f'Filename: "{{app}}\\{target}"')
            if params:
                expected += f'; Parameters: "{params}"'
            self.assertIn(expected, text, f"ярлык {name} не сгенерирован")
        self.assertIn('Name: "{autodesktop}\\Omnistash"', text,
                      "ярлык на рабочий стол не сгенерирован")
        self.assertIn("Tasks: desktopicon", text)
        self.assertIn('Name: "desktopicon"', text)
        self.assertIn('Filename: "{uninstallexe}"', text,
                      "в группе нет удаления программы")

    def test_main_shortcut_starts_the_window_from_the_server(self):
        """Ярлык и [Run] - Omnistash.exe --window от имени пользователя:
        окно без адреса и ключа не подключается к серверу."""
        text = ISS.read_text(encoding="utf-8-sig")
        name, target, params = BUILD.SHORTCUTS[0]
        self.assertEqual(name, "Omnistash")
        self.assertEqual(params, "--window",
                         "главный ярлык не просит сервер поднять окно")
        self.assertIn(f'Name: "{{group}}\\{name}"; Filename: "{{app}}\\{target}"; '
                      f'Parameters: "{params}"', text)
        run_line = next(line for line in text.splitlines()
                        if line.startswith("Filename:")
                        and "postinstall" in line)
        self.assertIn(f'Filename: "{{app}}\\{target}"', run_line)
        self.assertIn(f'Parameters: "{params}"', run_line)
        self.assertIn("runasoriginaluser", run_line,
                      "[Run] запустил бы сервер от администратора: профиль и "
                      "окно были бы не пользователя")
        self.assertNotIn(BUILD.WINDOW_EXE, run_line,
                         "[Run] открывает окно без сервера - адреса и ключа нет")

    def test_files_section_covers_the_manifest(self):
        text = ISS.read_text(encoding="utf-8-sig")
        for source, _dest in BUILD.PROGRAM_FILES + BUILD.DOC_FILES:
            self.assertIn(f'Source: "..\\{source.replace("/", chr(92))}"', text,
                          f"{source} не уезжает установщиком")
        for source, _dest in BUILD.PROGRAM_DIRS:
            line = f'Source: "..\\{source.replace("/", chr(92))}\\*"'
            self.assertIn(line, text, f"окно {source} не уезжает установщиком")
            self.assertIn("recursesubdirs createallsubdirs", text,
                          "data/ окна потеряется: каталог не рекурсивный")
        self.assertIn(f'Source: "..\\{BUILD.LEGAL_ZIP.replace("/", chr(92))}"',
                      text, "юр-пак не уезжает установщиком")

    def test_files_section_takes_the_whole_release_dir(self):
        """Flavor Stashroom уезжает тем же каталогом: .iss не выбирает файлы
        окна поимённо и ничего не исключает - потеря stashroom.exe или
        data_stashroom была бы молчаливой."""
        text = ISS.read_text(encoding="utf-8-sig")
        source = BUILD.PROGRAM_DIRS[0][0].replace("/", chr(92))
        self.assertIn(f'Source: "..\\{source}\\*"; DestDir: "{{app}}"; '
                      "Flags: ignoreversion recursesubdirs createallsubdirs",
                      text)
        self.assertNotIn("Excludes:", text,
                         ".iss исключает файлы Release - состав поставки "
                         "разошёлся с манифестом")

    def test_uninstall_checkboxes_are_separate_and_off_by_default(self):
        text = ISS.read_text(encoding="utf-8-sig")
        self.assertIn("[Code]", text)
        for result, checkbox, caption in BUILD.UNINSTALL_OPTIONS:
            self.assertIn(caption, text, f"чекбокс {checkbox} не сгенерирован")
            self.assertIn(f"{result} := False;", text,
                          f"{result} не выключен по умолчанию")
            self.assertIn(f"{checkbox}.Checked := False;", text,
                          f"{checkbox} включён по умолчанию: удаление данных - "
                          "решение человека")
            self.assertIn(f"{result} := {checkbox}.Checked;", text)
        self.assertIn(BUILD.STORAGES_NOTE, text,
                      "диалог не говорит, что хранилища не трогаются")
        deletions = [line.strip() for line in text.splitlines()
                     if "DelTree(" in line and ":=" not in line]
        self.assertTrue(deletions, "нет ни одного удаления данных")
        for line in deletions:
            self.assertIn("ProfileDir", line,
                          f"удаление вне профиля: {line!r} - хранилища и чужие "
                          "папки деинсталлятор не трогает")


class TestCheckMode(unittest.TestCase):
    """--check: сверка без сборки, расхождение названо файлом и строкой."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="omnistash-iss-"))
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        self.path = self.dir / "omnistash.iss"
        self.path.write_text(BUILD.iss_text(), encoding="utf-8-sig")

    def test_clean_file_passes(self):
        self.assertEqual(BUILD.check_iss(self.path), (0, []))

    def test_missing_file_is_named(self):
        self.path.unlink()
        code, errors = BUILD.check_iss(self.path)
        self.assertEqual(code, 1)
        self.assertIn("нет omnistash.iss", errors[0])

    def test_tampered_line_is_named_with_number(self):
        lines = self.path.read_text(encoding="utf-8-sig").splitlines()
        index = next(i for i, line in enumerate(lines)
                     if line.startswith("DefaultDirName="))
        lines[index] = "DefaultDirName={autopf}\\Omnistash"
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        code, errors = BUILD.check_iss(self.path)
        self.assertEqual(code, 1)
        self.assertIn("omnistash.iss:", errors[0])
        self.assertIn(f":{index + 1}:", errors[0],
                      "отказ не называет строку расхождения")
        self.assertIn("расходится с манифестом", errors[0])

    def test_extra_line_is_named(self):
        with open(self.path, "a", encoding="utf-8-sig") as handle:
            handle.write("ExtraLine=1\n")
        code, errors = BUILD.check_iss(self.path)
        self.assertEqual(code, 1)
        self.assertIn("по числу строк", errors[0])

    def test_check_writes_nothing(self):
        before = self.path.read_bytes()
        BUILD.check_iss(self.path)
        self.assertEqual(self.path.read_bytes(), before)


class TestIsccLookup(unittest.TestCase):
    """ISCC: PATH/стандартные каталоги, отсутствие - названный отказ."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="omnistash-iscc-"))
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))

    def test_missing_iscc_is_a_named_refusal(self):
        package = self.dir / "package"
        with mock.patch.dict(os.environ, {"ISCC": ""}), \
                mock.patch.object(BUILD.shutil, "which", return_value=None), \
                mock.patch.object(BUILD, "ISCC_LOCATIONS",
                                  (str(self.dir / "нет" / "ISCC.exe"),)), \
                mock.patch.object(BUILD, "PACKAGE_DIR", package):
            self.assertIsNone(BUILD.find_iscc())
            code, errors = BUILD.build()
        self.assertEqual(code, 1)
        self.assertIn("ISCC.exe не найден", errors[0])
        self.assertIn("установщик не собран", errors[0])
        self.assertFalse((package / (BUILD.SETUP_NAME + ".exe")).exists(),
                         "без ISCC установщик всё равно появился")

    def test_iscc_is_found_in_a_standard_location(self):
        fake = self.dir / "Inno Setup 6" / "ISCC.exe"
        fake.parent.mkdir()
        fake.write_text("dummy")
        with mock.patch.dict(os.environ, {"ISCC": ""}), \
                mock.patch.object(BUILD.shutil, "which", return_value=None), \
                mock.patch.object(BUILD, "ISCC_LOCATIONS", (str(fake),)):
            self.assertEqual(BUILD.find_iscc(), fake)

    def test_iscc_is_found_in_path(self):
        with mock.patch.dict(os.environ, {"ISCC": ""}), \
                mock.patch.object(BUILD.shutil, "which",
                                  side_effect=lambda name: r"C:\Inno\ISCC.exe"
                                  if name.lower() == "iscc" else None):
            self.assertEqual(BUILD.find_iscc(), Path(r"C:\Inno\ISCC.exe"))

    def test_iscc_env_override_is_honoured_and_named_when_missing(self):
        fake = self.dir / "ISCC.exe"
        fake.write_text("dummy")
        with mock.patch.dict(os.environ, {"ISCC": str(fake)}):
            self.assertEqual(BUILD.find_iscc(), fake)
        with mock.patch.dict(os.environ, {"ISCC": str(self.dir / "нет.exe")}):
            self.assertIsNone(BUILD.find_iscc(),
                              "указанный, но отсутствующий ISCC не назван")


class TestPortableZip(unittest.TestCase):
    """portable ZIP на временных пустышках: состав манифеста и отказы."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="omnistash-pkg-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))
        (self.root / "Omnistash.exe").write_text("server")
        ui = self.root / "ui_flutter" / "build" / "windows" / "x64" / "runner" / "Release"
        (ui / "data").mkdir(parents=True)
        (ui / "omnistash_ui.exe").write_text("ui")
        (ui / "flutter_windows.dll").write_text("dll")
        (ui / "data" / "app.so").write_text("app")
        for name in ("README.md", "LICENSE", "NOTICE", "SOURCE-OFFER.md",
                     "THIRD_PARTY_NOTICES.md"):
            (self.root / name).write_text(name)
        (self.root / "release_pack").mkdir()
        (self.root / "release_pack" / "omnistash-notices.zip").write_text("notices")
        self.zip = self.root / "out" / "portable.zip"

    def test_zip_contains_exactly_the_manifest(self):
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual((code, errors), (0, []), errors)
        with zipfile.ZipFile(self.zip) as pack:
            names = sorted(pack.namelist())
        self.assertEqual(names, sorted([
            "Omnistash.exe",
            "omnistash_ui.exe",
            "flutter_windows.dll",
            "data/app.so",
            "README.md",
            "LICENSE",
            "NOTICE",
            "SOURCE-OFFER.md",
            "THIRD_PARTY_NOTICES.md",
            "omnistash-notices.zip",
        ]), "portable ZIP разошёлся с манифестом")

    def test_missing_window_build_is_named(self):
        shutil.rmtree(
            self.root / "ui_flutter" / "build" / "windows" / "x64" / "runner" / "Release")
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("нет файла сборки", errors[0])
        self.assertIn("ui_flutter", errors[0])
        self.assertFalse(self.zip.exists(), "отказ, а архив записан")

    def test_missing_server_exe_is_named(self):
        (self.root / "Omnistash.exe").unlink()
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("Omnistash.exe", errors[0])

    def test_missing_legal_pack_is_named(self):
        (self.root / "release_pack" / "omnistash-notices.zip").unlink()
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("юр-пака", errors[0])
        self.assertIn("build_legal_pack", errors[0])

    def test_duplicate_destination_is_named(self):
        with mock.patch.object(BUILD, "DOC_FILES",
                               (("README.md", "Omnistash.exe"),)):
            code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("дублирует пути", errors[0])

    @property
    def _ui(self) -> Path:
        return (self.root / "ui_flutter" / "build" / "windows" / "x64"
                / "runner" / "Release")

    def _add_stashroom(self) -> None:
        (self._ui / BUILD.STASHROOM_EXE).write_text("client")
        (self._ui / BUILD.STASHROOM_DATA).mkdir()
        (self._ui / BUILD.STASHROOM_DATA / "app.so").write_text("client app")

    def test_stashroom_flavour_is_packaged_with_its_data(self):
        """Собранный flavor уезжает целиком: exe клиента и его Dart-код."""
        self._add_stashroom()
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual((code, errors), (0, []), errors)
        with zipfile.ZipFile(self.zip) as pack:
            names = set(pack.namelist())
        self.assertIn(BUILD.STASHROOM_EXE, names,
                      "stashroom.exe не попал в архив")
        self.assertIn(f"{BUILD.STASHROOM_DATA}/app.so", names,
                      "data_stashroom не попал в архив: клиент не запустится")

    def test_stashroom_exe_without_data_dir_is_named(self):
        (self._ui / BUILD.STASHROOM_EXE).write_text("client")
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn(BUILD.STASHROOM_DATA, errors[0])
        self.assertFalse(self.zip.exists(), "отказ, а архив записан")

    def test_empty_stashroom_data_is_named(self):
        (self._ui / BUILD.STASHROOM_EXE).write_text("client")
        (self._ui / BUILD.STASHROOM_DATA).mkdir()
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("пуст", errors[0])

    def test_stashroom_lost_from_the_manifest_is_named(self):
        """Каталог сузили поимённо - guard называет потерянного клиента."""
        self._add_stashroom()
        narrowed = ((f"{BUILD.WINDOW_RELEASE}/omnistash_ui.exe",
                     "omnistash_ui.exe"),)
        with mock.patch.object(BUILD, "PROGRAM_DIRS", narrowed):
            code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn(BUILD.STASHROOM_EXE, errors[0])

    def test_stashroom_data_lost_from_the_manifest_is_named(self):
        self._add_stashroom()
        narrowed = ((f"{BUILD.WINDOW_RELEASE}/{BUILD.STASHROOM_EXE}",
                     BUILD.STASHROOM_EXE),)
        with mock.patch.object(BUILD, "PROGRAM_DIRS", narrowed):
            code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn(BUILD.STASHROOM_DATA, errors[0])

    def test_absent_stashroom_flavour_is_named_not_an_error(self):
        """Не собранный flavor - не ошибка: окно сервера ставится и без клиента,
        но человек читает, что клиента в поставке нет."""
        out = io.StringIO()
        with redirect_stdout(out):
            code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual((code, errors), (0, []), errors)
        self.assertIn("flavor Stashroom не собран", out.getvalue())
        self.assertTrue(self.zip.is_file())

    def _add_window_runtime(self, complete: bool = True) -> None:
        """libmpv в Release и пин замыкания (временный, два файла)."""
        (self._ui / BUILD.MPV_DLL).write_text("mpv")
        tools = self.root / "tools"
        tools.mkdir(exist_ok=True)
        (tools / "window_deps.json").write_text(json.dumps({
            "schema": 1,
            "files": [
                {"name": BUILD.MPV_DLL, "source": "mpv", "sha256": "0" * 64},
                {"name": "libass-9.dll", "source": "msys2", "sha256": "1" * 64},
            ],
        }), encoding="utf-8")
        if complete:
            (self._ui / "libass-9.dll").write_text("ass")

    def test_libmpv_without_its_runtime_closure_is_named(self):
        """libmpv уехал, замыкания нет - установка упала бы с 0xC0000135."""
        self._add_window_runtime(complete=False)
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("libass-9.dll", errors[0])
        self.assertIn("0xC0000135", errors[0])
        self.assertFalse(self.zip.exists(), "отказ, а архив записан")

    def test_libmpv_with_complete_runtime_closure_is_packaged(self):
        self._add_window_runtime()
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual((code, errors), (0, []), errors)
        with zipfile.ZipFile(self.zip) as pack:
            names = set(pack.namelist())
        self.assertIn(BUILD.MPV_DLL, names)
        self.assertIn("libass-9.dll", names)

    def test_libmpv_without_the_pin_is_named(self):
        (self._ui / BUILD.MPV_DLL).write_text("mpv")
        code, errors = BUILD.build_portable(self.zip, root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("window_deps.json", errors[0])


class TestWorkflows(unittest.TestCase):
    """Конвейер: лёгкая сверка в ci, сборка и публикация в release/beta."""

    def test_workflow_lint_passes(self):
        for path in (CI, BETA, RELEASE):
            self.assertEqual(LINT.check(path), [], f"{path.name}: линт отказал")

    def test_ci_checks_the_iss_after_the_workflow_lint(self):
        text = CI.read_text(encoding="utf-8")
        lint_at = text.index("tools/check_workflows.py")
        check_at = text.index("tools/build_installer.py --check")
        self.assertLess(lint_at, check_at)
        self.assertIn("--check", text)

    def test_release_and_beta_build_and_publish_the_package(self):
        for path in (BETA, RELEASE):
            text = path.read_text(encoding="utf-8")
            self.assertIn("tools/flutter_pin.json", text,
                          f"{path.name}: Flutter SDK не пинится файлом пина")
            self.assertIn("flutter build windows --release", text,
                          f"{path.name}: окно не собирается")
            self.assertIn("tools/build_installer.py", text,
                          f"{path.name}: упаковка не собирается")
            self.assertIn("Omnistash-Setup.exe", text,
                          f"{path.name}: установщик не выкладывается")
            self.assertIn("portable", text,
                          f"{path.name}: portable ZIP не выкладывается")
            self.assertIn("multiple.intoto.jsonl", text,
                          f"{path.name}: провенанс нескольких бинарей назван "
                          "не тем файлом")

    def test_flutter_pin_is_verified_by_sha256(self):
        pin = json.loads(FLUTTER_PIN.read_text(encoding="utf-8"))
        self.assertTrue(pin["sha256"])
        for path in (BETA, RELEASE):
            text = path.read_text(encoding="utf-8")
            self.assertIn("$pin.sha256", text,
                          f"{path.name}: sha256 архива SDK не сверяется")
            self.assertIn("Get-FileHash", text)
            self.assertNotIn("subosito/flutter-action", text,
                             f"{path.name}: SDK ставится экшеном без сверки sha256")

    def test_inno_pin_matches_the_manifest(self):
        for path in (BETA, RELEASE):
            text = path.read_text(encoding="utf-8")
            self.assertIn(BUILD.INNO_URL, text,
                          f"{path.name}: Inno Setup ставится не закреплённым URL")
            self.assertIn(BUILD.INNO_SHA256, text,
                          f"{path.name}: sha256 установщика Inno не сверяется")
            self.assertIn(BUILD.INNO_VERSION, text)
            self.assertNotIn("choco install innosetup", text.lower(),
                             f"{path.name}: Inno из choco без пина")

    def test_setup_is_a_provenance_subject(self):
        text = RELEASE.read_text(encoding="utf-8")
        self.assertIn("Omnistash-Setup.exe", text.split("base64-subjects")[0],
                      "установщик не попал в subjects провенанса")
        self.assertIn("for file in Omnistash.exe Omnistash-Setup.exe "
                      "portable/omnistash_ui.exe", text,
                      "подпись установщика и окна не проверяется")
        self.assertIn('gh attestation verify "$file"', text)

    def test_window_deps_come_from_the_pinned_bundle(self):
        """MPV_ROOT больше не переменная репозитория: бандл скачивается по пину."""
        for path in (BETA, RELEASE):
            text = path.read_text(encoding="utf-8")
            self.assertIn("tools/fetch_window_deps.py", text,
                          f"{path.name}: бандл зависимостей окна не скачивается "
                          "по пину")
            self.assertIn("tools/provision_window_deps.py --check", text,
                          f"{path.name}: пины DLL окна не сверяются")
            self.assertNotIn("vars.MPV_ROOT", text,
                             f"{path.name}: MPV_ROOT всё ещё приходит из "
                             "переменной репозитория")


class TestDocs(unittest.TestCase):
    def test_transition_doc_names_w5_work(self):
        text = DOCS.read_text(encoding="utf-8")
        section = text[text.index("### W5"):text.index("### W6")]
        self.assertIn("build_installer.py", section)
        self.assertIn("portable", section.lower())
        self.assertIn("omnistash.iss", section)
        self.assertIn("Сделано", section,
                      "раздел W5 не говорит, что сделано, а что только в CI")

    def test_status_build_block_names_the_installer(self):
        text = STATUS.read_text(encoding="utf-8")
        start = text.index("### Сборка exe и CI")
        end = text.index("### Разработка: debug.bat")
        block = text[start:end]
        self.assertIn("tools/build_installer.py", block)
        self.assertIn("Omnistash-Setup.exe", block)


if __name__ == "__main__":
    unittest.main()
