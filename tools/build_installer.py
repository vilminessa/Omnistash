"""Единый манифест упаковки Omnistash и сборка: portable ZIP и установщик Inno Setup (W5).

Продукт - два бинаря на одном Python-бэкенде: Omnistash.exe (сервер) и
omnistash_ui.exe (окно Flutter) со своим data/; клиент Stashroom
(stashroom.exe со своей data_stashroom) уезжает тем же каталогом Release,
если flavor собран. Состав упаковки описан ОДНИМ
манифестом (PROGRAM_FILES, PROGRAM_DIRS, DOC_FILES, LEGAL_ZIP, SHORTCUTS,
UNINSTALL_OPTIONS):

  * portable ZIP - ровно то, что установщик кладёт в каталог программы: оба
    бинаря, юр-пак и README/LICENSE/THIRD_PARTY_NOTICES;
  * installer/omnistash.iss генерируется из того же манифеста: файлы, ярлыки,
    запись в «Установленные программы» (её ведёт Inno по AppId), раздельные
    чекбоксы деинсталлятора (профиль %LOCALAPPDATA%\\Omnistash - отдельно,
    кеши и инструменты - отдельно; хранилища библиотеки не трогаются никогда).

    python tools/build_installer.py            # ZIP + .iss + Setup.exe (нужен ISCC)
    python tools/build_installer.py --check    # сверить .iss с манифестом, не писать
    python tools/build_installer.py --iss      # только перегенерировать .iss
    python tools/build_installer.py --zip      # только portable ZIP
    python tools/build_installer.py --digests  # subjects SLSA (sha256sum, base64)

installer/omnistash.iss коммитится: он сгенерирован, но лежит в репозитории,
чтобы --check ловил расхождение манифеста и скрипта без Flutter SDK и Inno
Setup (ci.yml). ISCC ищется в PATH, затем в стандартных каталогах Inno Setup 6;
не найден - отказ назван причиной, а не тихая сборка без установщика. Из сети
ничего не скачивается: Flutter-сборка, exe и юр-пак делаются до этого шага.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from version import __version__  # noqa: E402

# Раннер Windows отдаёт cp1252, а сообщения проекта русские: без этой
# строчки сборка упадёт на собственном print() - тот же приём, что в линте.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        pass

PACKAGE_DIR_REL = "build/package"
PACKAGE_DIR = ROOT / "build" / "package"
ISS_PATH = ROOT / "installer" / "omnistash.iss"
PORTABLE_ZIP = f"Omnistash-{__version__}-portable.zip"
SETUP_NAME = "Omnistash-Setup"

APP_NAME = "Omnistash"
APP_PUBLISHER = "Vilminessa"
APP_URL = "https://github.com/vilminessa/Omnistash"
# Стабильный GUID продукта: обновление поверх старой версии обновляет её,
# а не ставит вторую копию. Менять нельзя - иначе запись в «Установленные
# программы» станет двумя.
APP_ID = "6C1B3F5A-9D2E-4E8B-8A47-5F0C2D9E7B13"
# Каталог программы - по решению из docs/FLUTTER-TRANSITION.md §2:
# %ProgramData%\Omnistash (установщик требует прав администратора).
INSTALL_DIR = r"{commonappdata}\Omnistash"

# Состав упаковки. Источники - пути от корня репозитория; назначение -
# путь внутри каталога программы (он же путь внутри portable ZIP).
# Каталог уезжает целиком: окно Flutter - это exe, flutter_windows.dll и data/,
# и потеря любого файла ломает запуск молча.
SERVER_EXE = "Omnistash.exe"
WINDOW_EXE = "omnistash_ui.exe"
PROGRAM_FILES = (
    (SERVER_EXE, SERVER_EXE),
)
PROGRAM_DIRS = (
    ("ui_flutter/build/windows/x64/runner/Release", ""),
)
# Flavor Stashroom (W3d) кладёт в тот же Release свой exe и свою папку данных.
# Каталог уезжает целиком, но потеря половины flavor-сборки не должна
# проходить молча: guard в entries() называет её. Не собранный flavor -
# не ошибка (окно сервера собирается и без клиента), но это печатается.
STASHROOM_EXE = "stashroom.exe"
STASHROOM_DATA = "data_stashroom"
WINDOW_RELEASE = PROGRAM_DIRS[0][0]
# Полнота runtime окна: CMake кладёт в Release только libmpv-2.dll, а окно
# грузит ещё и MSYS2-замыкание. Пин - единственный список того, что обязано
# быть рядом.
MPV_DLL = "libmpv-2.dll"
WINDOW_DEPS_PIN = "tools/window_deps.json"
DOC_FILES = (
    ("README.md", "README.md"),
    ("LICENSE", "LICENSE"),
    ("NOTICE", "NOTICE"),
    ("SOURCE-OFFER.md", "SOURCE-OFFER.md"),
    ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
)
# Юр-пак уезжает сам архив (release_pack/omnistash-notices.zip): это ровно тот
# файл, что публикуется в релизе рядом с exe, с путями внутри пакета - распаковка
# здесь была бы второй формой того же текста.
LEGAL_ZIP = "release_pack/omnistash-notices.zip"
LEGAL_DEST = "omnistash-notices.zip"

# Ярлыки: (имя, exe в каталоге программы, аргументы). Главный вход -
# `Omnistash.exe --window`: сервер поднимает слушатель, выдаёт окну ключ и
# ждёт его закрытия (app/http/window_session.py). Отдельный пункт без
# аргументов - сервер без окна.
SHORTCUTS = (
    ("Omnistash", SERVER_EXE, "--window"),
    ("Omnistash: сервер", SERVER_EXE, ""),
)

# Раздельные чекбоксы деинсталлятора: (переменная результата, переменная
# чекбокса, подпись). Оба выключены по умолчанию - удаление данных это
# решение человека, а не побочный эффект удаления программы.
UNINSTALL_OPTIONS = (
    ("RemoveProfile", "ProfileCheck",
     "Профиль: %LOCALAPPDATA%\\Omnistash (настройки, база, токены)"),
    ("RemoveCaches", "CachesCheck",
     "Кеши и скачанные инструменты (HLS-кеш, ffmpeg)"),
)
# Хранилища библиотеки - папки-корни человека: деинсталлятор их не трогает
# и говорит это в диалоге (docs/FLUTTER-TRANSITION.md §2).
STORAGES_NOTE = "Файлы библиотеки (папки хранилищ) не удаляются никогда."

# Inno Setup: инструмент сборки, не поставляется с продуктом; версия
# закреплена (тот же пин держит release.yml - расхождение ловит тест).
INNO_VERSION = "6.7.4"
INNO_URL = ("https://github.com/jrsoftware/issrc/releases/download/"
            "is-6_7_4/innosetup-6.7.4.exe")
INNO_SHA256 = "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"
INNO_BYTES = 10_604_576

# ISCC ищется в PATH, затем здесь (ставится официальным установщиком).
ISCC_ENV = "ISCC"
ISCC_LOCATIONS = (
    r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe",
    r"%ProgramFiles%\Inno Setup 6\ISCC.exe",
    r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe",
)

APP = "{app}"
GROUP = "{group}"


def _win(path: str) -> str:
    """Путь манифеста (posix-разделители) в форму Inno Setup."""
    return path.replace("/", "\\")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stashroom_flavour(root: Path = ROOT) -> tuple[bool, list[str]]:
    """Flavor Stashroom в собранном окне: (собран, отказы).

    Release уезжает целиком, поэтому при собранном клиенте в поставку
    обязаны попасть и `stashroom.exe`, и его `data_stashroom`: Dart-код
    клиента лежит там, а не в `data/` окна сервера. Пустая папка данных -
    та же потеря. Не собран flavor - не ошибка, вызывающий называет это.
    """
    release = root / WINDOW_RELEASE
    if not (release / STASHROOM_EXE).is_file():
        return False, []
    data = release / STASHROOM_DATA
    if not data.is_dir():
        return True, [f"flavor Stashroom собран ({WINDOW_RELEASE}/{STASHROOM_EXE}), "
                      f"но {STASHROOM_DATA}/ нет: клиент уехал бы без Dart-кода"]
    if not any(path.is_file() for path in data.rglob("*")):
        return True, [f"flavor Stashroom собран, но {STASHROOM_DATA}/ пуст: "
                      "клиент уехал бы без Dart-кода"]
    return True, []


def window_runtime_guard(root: Path = ROOT) -> list[str]:
    """Окно везёт libmpv-2.dll - рядом обязано быть всё замыкание пина.

    Release уезжает целиком, но CMake кладёт туда только libmpv: без
    26 DLL MSYS2 окно падает с 0xC0000135 уже после установки. Пин
    tools/window_deps.json - единственный список того, что обязано быть
    рядом; отсутствие пина, записи или файла называется, а не пропускается.
    """
    release = root / WINDOW_RELEASE
    if not (release / MPV_DLL).is_file():
        return []
    pin = root / WINDOW_DEPS_PIN
    if not pin.is_file():
        return [f"в {WINDOW_RELEASE} есть {MPV_DLL}, но нет пина {WINDOW_DEPS_PIN}: "
                "полноту runtime проверить нечем - пересчитайте пины "
                "(python tools/provision_window_deps.py --pin)"]
    try:
        data = json.loads(pin.read_text(encoding="utf-8"))
        names = [str(item["name"]) for item in data.get("files") or []]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        return [f"{WINDOW_DEPS_PIN}: пин не читается ({exc}) - полнота runtime "
                "не проверена"]
    if not names:
        return [f"{WINDOW_DEPS_PIN}: пин пуст - рядом с {MPV_DLL} нечего проверять"]
    missing = sorted({name for name in names if not (release / name).is_file()})
    if missing:
        return [
            f"в {WINDOW_RELEASE} есть {MPV_DLL}, а рядом нет {len(missing)} DLL "
            f"из {WINDOW_DEPS_PIN}: {', '.join(missing)} - окно упало бы с "
            "0xC0000135; скопируйте замыкание: "
            "python tools/bundle_window_runtime.py"]
    return []


def entries(root: Path = ROOT) -> list[tuple[Path, str]]:
    """Развёрнутый состав упаковки: каждый файл и его путь назначения.

    Отсутствие файла называется причиной: сборка не начинается молча с
    половиной состава (не собран exe, окно или юр-пак - это разные шаги CI).
    """
    out: list[tuple[Path, str]] = []
    for source, dest in PROGRAM_FILES + PROGRAM_DIRS + DOC_FILES:
        path = root / source
        if not path.exists():
            raise ValueError(
                f"нет файла сборки ({source}): {path} отсутствует - "
                "упаковка не начинается с половиной состава")
        if path.is_dir():
            prefix = dest + "/" if dest else ""
            out += [(file, prefix + file.relative_to(path).as_posix())
                    for file in sorted(path.rglob("*")) if file.is_file()]
        else:
            out.append((path, dest))
    legal = root / LEGAL_ZIP
    if not legal.is_file():
        raise ValueError(
            f"нет юр-пака ({LEGAL_ZIP}): соберите tools/build_legal_pack.py --zip "
            "- условия лицензии не уедут с программой")
    out.append((legal, LEGAL_DEST))
    dests = [dest for _file, dest in out]
    if len(dests) != len(set(dests)):
        duplicated = sorted({dest for dest in dests if dests.count(dest) > 1})
        raise ValueError(f"состав упаковки дублирует пути: {duplicated}")
    built, flavour_problems = stashroom_flavour(root)
    if flavour_problems:
        raise ValueError("; ".join(flavour_problems))
    if built:
        if STASHROOM_EXE not in dests:
            raise ValueError(
                f"flavor Stashroom собран, но {STASHROOM_EXE} не в составе "
                "упаковки: клиент потерялся бы молча")
        if not any(dest.startswith(STASHROOM_DATA + "/") for dest in dests):
            raise ValueError(
                f"flavor Stashroom собран, но файлы {STASHROOM_DATA}/ не в "
                "составе упаковки: клиент уехал бы без Dart-кода")
    runtime_problems = window_runtime_guard(root)
    if runtime_problems:
        raise ValueError("; ".join(runtime_problems))
    return out


def build_portable(zip_path: Path | None = None,
                   root: Path = ROOT) -> tuple[int, list[str]]:
    """Portable ZIP: состав манифеста, пути - как у установщика в {app}."""
    try:
        files = entries(root)
    except ValueError as exc:
        return 1, [str(exc)]
    target = zip_path if zip_path is not None else PACKAGE_DIR / PORTABLE_ZIP
    target.parent.mkdir(parents=True, exist_ok=True)
    built, _problems = stashroom_flavour(root)
    if not built:
        print(f"flavor Stashroom не собран ({WINDOW_RELEASE}/{STASHROOM_EXE}): "
              "клиент в поставку не входит")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as pack:
        for file, dest in files:
            pack.write(file, dest)
    print(f"portable ZIP: {target} ({target.stat().st_size} байт, "
          f"файлов {len(files)})")
    return 0, []


def _files_block() -> list[str]:
    lines = ["[Files]"]
    for source, _dest in PROGRAM_FILES:
        lines.append(f'Source: "..\\{_win(source)}"; DestDir: "{APP}"; '
                     "Flags: ignoreversion")
    for source, _dest in PROGRAM_DIRS:
        lines.append(f'Source: "..\\{_win(source)}\\*"; DestDir: "{APP}"; '
                     "Flags: ignoreversion recursesubdirs createallsubdirs")
    for source, _dest in DOC_FILES:
        lines.append(f'Source: "..\\{_win(source)}"; DestDir: "{APP}"; '
                     "Flags: ignoreversion")
    lines.append(f'Source: "..\\{_win(LEGAL_ZIP)}"; DestDir: "{APP}"; '
                 "Flags: ignoreversion")
    return lines


def _shortcut_args(params: str) -> str:
    """Параметры ярлыка в форме Inno (пусто - без строки Parameters)."""
    return f'; Parameters: "{params}"' if params else ""


def _icons_block() -> list[str]:
    lines = ["[Icons]"]
    for name, target, params in SHORTCUTS:
        lines.append(f'Name: "{GROUP}\\{name}"; Filename: "{APP}\\{target}"'
                     + _shortcut_args(params))
    lines.append(f'Name: "{GROUP}\\Удалить {APP_NAME}"; '
                 'Filename: "{uninstallexe}"')
    name, target, params = SHORTCUTS[0]
    lines.append(f'Name: "{{autodesktop}}\\{APP_NAME}"; '
                 f'Filename: "{APP}\\{target}"'
                 + _shortcut_args(params) + '; Tasks: desktopicon')
    return lines


def _code_block() -> list[str]:
    """[Code] деинсталлятора: своя страница с чекбоксами до удаления.

    Приём взят из рабочей практики Inno (ollama/ollama app/ollama.iss):
    новая TNewNotebookPage в InnerNotebook, своя кнопка с mrOK, ShowModal и
    Abort на отмене; после диалога восстанавливается штатная страница хода.
    """
    profile = UNINSTALL_OPTIONS[0]
    caches = UNINSTALL_OPTIONS[1]
    text = f"""[Code]
var
  {profile[0]}: Boolean;
  {caches[0]}: Boolean;

procedure InitializeUninstallProgressForm();
var
  OptionsPage: TNewNotebookPage;
  ConfirmButton: TNewButton;
  TitleText: TNewStaticText;
  {profile[1]}: TNewCheckBox;
  {caches[1]}: TNewCheckBox;
  StoragesNote: TNewStaticText;
  ctrl: TWinControl;
  OriginalPageName: string;
  OriginalPageDescription: string;
  OriginalCancelEnabled: Boolean;
  OriginalCancelModalResult: Integer;
begin
  {profile[0]} := False;
  {caches[0]} := False;
  if UninstallSilent then
    exit;

  ctrl := UninstallProgressForm.CancelButton;
  ConfirmButton := TNewButton.Create(UninstallProgressForm);
  ConfirmButton.Parent := UninstallProgressForm;
  ConfirmButton.Left := ctrl.Left - ctrl.Width - ScaleX(10);
  ConfirmButton.Top := ctrl.Top;
  ConfirmButton.Width := ctrl.Width;
  ConfirmButton.Height := ctrl.Height;
  ConfirmButton.TabOrder := ctrl.TabOrder;
  ConfirmButton.Caption := 'Удалить';
  ConfirmButton.ModalResult := mrOK;
  UninstallProgressForm.CancelButton.TabOrder := ConfirmButton.TabOrder + 1;

  OptionsPage := TNewNotebookPage.Create(UninstallProgressForm);
  OptionsPage.Notebook := UninstallProgressForm.InnerNotebook;
  OptionsPage.Parent := UninstallProgressForm.InnerNotebook;
  OptionsPage.Align := alClient;
  UninstallProgressForm.InnerNotebook.ActivePage := OptionsPage;

  TitleText := TNewStaticText.Create(UninstallProgressForm);
  TitleText.Parent := OptionsPage;
  TitleText.Left := ScaleX(10);
  TitleText.Top := ScaleY(10);
  TitleText.Width := ScaleX(360);
  TitleText.AutoSize := False;
  TitleText.Caption := 'Что удалить вместе с программой?';

  {profile[1]} := TNewCheckBox.Create(UninstallProgressForm);
  {profile[1]}.Parent := OptionsPage;
  {profile[1]}.Left := ScaleX(10);
  {profile[1]}.Top := ScaleY(40);
  {profile[1]}.Width := ScaleX(360);
  {profile[1]}.Caption := '{profile[2]}';
  {profile[1]}.Checked := False;

  {caches[1]} := TNewCheckBox.Create(UninstallProgressForm);
  {caches[1]}.Parent := OptionsPage;
  {caches[1]}.Left := ScaleX(10);
  {caches[1]}.Top := ScaleY(64);
  {caches[1]}.Width := ScaleX(360);
  {caches[1]}.Caption := '{caches[2]}';
  {caches[1]}.Checked := False;

  StoragesNote := TNewStaticText.Create(UninstallProgressForm);
  StoragesNote.Parent := OptionsPage;
  StoragesNote.Left := ScaleX(10);
  StoragesNote.Top := ScaleY(96);
  StoragesNote.Width := ScaleX(360);
  StoragesNote.AutoSize := False;
  StoragesNote.Caption := '{STORAGES_NOTE}';

  OriginalPageName := UninstallProgressForm.PageNameLabel.Caption;
  OriginalPageDescription := UninstallProgressForm.PageDescriptionLabel.Caption;
  OriginalCancelEnabled := UninstallProgressForm.CancelButton.Enabled;
  OriginalCancelModalResult := UninstallProgressForm.CancelButton.ModalResult;

  UninstallProgressForm.PageNameLabel.Caption := '';
  UninstallProgressForm.PageDescriptionLabel.Caption := '';
  UninstallProgressForm.CancelButton.Enabled := True;
  UninstallProgressForm.CancelButton.ModalResult := mrCancel;

  if UninstallProgressForm.ShowModal = mrCancel then
    Abort;

  ConfirmButton.Visible := False;
  UninstallProgressForm.PageNameLabel.Caption := OriginalPageName;
  UninstallProgressForm.PageDescriptionLabel.Caption := OriginalPageDescription;
  UninstallProgressForm.CancelButton.Enabled := OriginalCancelEnabled;
  UninstallProgressForm.CancelButton.ModalResult := OriginalCancelModalResult;
  UninstallProgressForm.InnerNotebook.ActivePage := UninstallProgressForm.InstallingPage;

  {profile[0]} := {profile[1]}.Checked;
  {caches[0]} := {caches[1]}.Checked;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ProfileDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    ProfileDir := ExpandConstant('{{localappdata}}') + '\\Omnistash';
    if {profile[0]} then
      DelTree(ProfileDir, True, True, True)
    else if {caches[0]} then
    begin
      DelTree(ProfileDir + '\\hls_cache', True, True, True);
      DelTree(ProfileDir + '\\bin', True, True, True);
    end;
  end;
end;
"""
    return text.rstrip("\n").splitlines()


def iss_text(version: str = __version__) -> str:
    """Текст installer/omnistash.iss из манифеста (--check сверяет его с файлом)."""
    lines = [
        "; СГЕНЕРИРОВАН tools/build_installer.py - не править вручную.",
        "; Сверка: python tools/build_installer.py --check",
        "; Манифест: PROGRAM_FILES, PROGRAM_DIRS, DOC_FILES, LEGAL_ZIP,",
        "; SHORTCUTS, UNINSTALL_OPTIONS в tools/build_installer.py.",
        "",
        "[Setup]",
        # AppId пишется с удвоенной открывающей скобкой: Inno читает {{ как
        # литерал {, иначе GUID приняли бы за константу (PreprocessingError).
        "AppId={{" + APP_ID + "}",
        f"AppName={APP_NAME}",
        f"AppVersion={version}",
        f"VersionInfoVersion={version}",
        f"AppPublisher={APP_PUBLISHER}",
        f"AppPublisherURL={APP_URL}",
        f"AppSupportURL={APP_URL}",
        f"DefaultDirName={INSTALL_DIR}",
        f"DefaultGroupName={APP_NAME}",
        "DisableProgramGroupPage=yes",
        "PrivilegesRequired=admin",
        "ArchitecturesInstallIn64BitMode=x64compatible",
        "OutputDir=..\\build\\package",
        f"OutputBaseFilename={SETUP_NAME}",
        "SetupIconFile=..\\assets\\omnistash.ico",
        "Compression=lzma2",
        "SolidCompression=yes",
        "WizardStyle=modern",
        f"UninstallDisplayName={APP_NAME}",
        f"UninstallDisplayIcon={APP}\\{WINDOW_EXE}",
        "",
        "[Languages]",
        'Name: "russian"; MessagesFile: "compiler:Languages\\Russian.isl"',
        'Name: "english"; MessagesFile: "compiler:Default.isl"',
        "",
        "[Tasks]",
        'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; '
        'GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked',
        "",
    ]
    lines += _files_block()
    lines += [""]
    lines += _icons_block()
    _name, target, params = SHORTCUTS[0]
    lines += ["", "[Run]",
              f'Filename: "{APP}\\{target}"'
              + _shortcut_args(params) +
              '; Description: "{cm:LaunchProgram,Omnistash}"; '
              # runasoriginaluser: окно и профиль - вошедшего человека, а не
              # администратора, которым ставили программу (ProgramData -
              # только каталог программы).
              "Flags: nowait postinstall skipifsilent runasoriginaluser",
              ""]
    lines += _code_block()
    return "\n".join(lines) + "\n"


def write_iss(path: Path = ISS_PATH) -> None:
    """Записать .iss (UTF-8 с BOM: Inno 6 читает BOM-скрипт как Unicode)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(iss_text(), encoding="utf-8-sig", newline="\n")
    print(f".iss сгенерирован: {path}")


def check_iss(path: Path = ISS_PATH) -> tuple[int, list[str]]:
    """Сверить .iss с манифестом, ничего не пересобирая (работает без Inno)."""
    if not path.is_file():
        return 1, [f"нет {path.name} в {path.parent}: .iss не сгенерирован - "
                   "соберите python tools/build_installer.py --iss"]
    expected = iss_text()
    actual = path.read_text(encoding="utf-8-sig")
    if actual == expected:
        print(f".iss соответствует манифесту: {path.name} "
              f"({len(expected.splitlines())} строк)")
        return 0, []
    actual_lines = actual.splitlines()
    expected_lines = expected.splitlines()
    for number, (have, want) in enumerate(zip(actual_lines, expected_lines), 1):
        if have != want:
            return 1, [f"{path.name}:{number}: .iss расходится с манифестом: "
                       f"в файле {have!r}, по манифесту {want!r}"]
    return 1, [f"{path.name}: .iss расходится с манифестом по числу строк: "
               f"в файле {len(actual_lines)}, по манифесту {len(expected_lines)}"]


def find_iscc() -> Path | None:
    """ISCC.exe: явный путь из окружения, PATH, затем стандартные каталоги Inno 6."""
    override = os.environ.get(ISCC_ENV)
    if override:
        path = Path(override)
        return path if path.is_file() else None
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return Path(found)
    for location in ISCC_LOCATIONS:
        path = Path(os.path.expandvars(location))
        if path.is_file():
            return path
    return None


def run_iscc(iscc: Path, iss: Path = ISS_PATH) -> tuple[int, list[str]]:
    """Скомпилировать .iss. Ошибки ISCC возвращаются хвостом, а не глотаются."""
    proc = subprocess.run([str(iscc), "/Qp", str(iss)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-20:]
        return 1, [f"ISCC отказал (код {proc.returncode}): {iss}"] + tail
    print(f"установщик: {PACKAGE_DIR / (SETUP_NAME + '.exe')}")
    return 0, []


def digests(root: Path = ROOT) -> tuple[int, list[str]]:
    """Subjects SLSA: sha256sum-строки exe сервера, окна и установщика, base64.

    Подписывается каждый бинарь, который человек запускает; portable ZIP,
    бандл клиента и юр-пак - файлы релиза без провенанса (это сказано в
    тексте релиза). Печатается ровно то, что принимает generator_generic_slsa3
    в base64-subjects.
    """
    server = root / PROGRAM_FILES[0][0]
    window = root / PROGRAM_DIRS[0][0] / WINDOW_EXE
    setup = root / PACKAGE_DIR_REL / (SETUP_NAME + ".exe")
    lines = []
    for path in (server, window, setup):
        if not path.is_file():
            return 1, [f"нет артефакта для провенанса ({path}): соберите exe, "
                       "окно и установщик до subjects"]
        lines.append(f"{sha256_file(path)}  {path.name}")
    print(base64.b64encode(("\n".join(lines) + "\n").encode()).decode())
    return 0, []


def build(check_only: bool = False, zip_only: bool = False,
          iss_only: bool = False) -> tuple[int, list[str]]:
    if check_only:
        return check_iss()
    if iss_only:
        write_iss()
        return 0, []
    if not zip_only:
        iscc = find_iscc()
        if iscc is None:
            return 1, [
                "ISCC.exe не найден (переменная ISCC, PATH и стандартные каталоги "
                "Inno Setup 6 проверены): установщик не собран - поставьте Inno "
                f"Setup {INNO_VERSION} или укажите ISCC; молча собирать без "
                "установщика нельзя"]
    code, errors = build_portable()
    if code:
        return code, errors
    if zip_only:
        return 0, []
    write_iss()
    return run_iscc(iscc)


def main(argv: list[str]) -> int:
    check_only = "--check" in argv
    zip_only = "--zip" in argv
    iss_only = "--iss" in argv
    want_digests = "--digests" in argv
    if sum((check_only, zip_only, iss_only, want_digests)) > 1:
        print("отказ: --check, --iss, --zip и --digests не сочетаются",
              file=sys.stderr)
        return 1
    if want_digests:
        code, errors = digests()
    else:
        code, errors = build(check_only=check_only, zip_only=zip_only,
                             iss_only=iss_only)
    for line in errors:
        print(f"отказ: {line}", file=sys.stderr)
    if code:
        print("упаковка не собрана: причины названы выше - молчания нет",
              file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
