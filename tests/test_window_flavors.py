"""Страж flavor-сборки окна (W3d): Stashroom - свой exe рядом с окном сервера.

Flutter SDK в CI нет, поэтому сборка не запускается; сверяется текст
конфигурации: flavor выбирает имя exe и папку данных, ресурс версии называет
продукт и его иконку, точка входа Dart - main_stashroom.dart, консоль
собирает клиента с PRODUCT=stashroom, а лаунчер ищет ровно тот exe, который
кладёт сборка. Расхождение названо строкой, как в прочих стражах.
"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = ROOT / "ui_flutter" / "windows"
RELEASE = (ROOT / "ui_flutter" / "build" / "windows" / "x64" / "runner"
           / "Release")


class WindowFlavorCase(unittest.TestCase):
    def test_cmake_switches_the_binary_and_its_data_dir(self):
        text = (WINDOWS / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn('if(PRODUCT STREQUAL "stashroom")', text,
                      "flavor stashroom не назван в CMake - сборка не знает продукт")
        self.assertIn('set(BINARY_NAME "stashroom")', text,
                      "flavor не переименовывает exe: лаунчер искал бы чужой бинарь")
        self.assertIn(
            'set(INSTALL_BUNDLE_DATA_DIR "${CMAKE_INSTALL_PREFIX}/data_stashroom")',
            text,
            "у клиента нет своей папки данных: exe двух продуктов делили бы "
            "один Dart-код")
        runner = (WINDOWS / "runner" / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn('"PRODUCT_STASHROOM"', runner,
                      "ресурс раннера не узнаёт flavor - иконка и имя остались бы "
                      "серверными")

    def test_runner_names_the_client_and_its_icon(self):
        rc = (WINDOWS / "runner" / "Runner.rc").read_text(encoding="utf-8")
        self.assertIn("#ifdef PRODUCT_STASHROOM", rc)
        self.assertIn('"Stashroom"', rc, "Runner.rc не называет продукт Stashroom")
        self.assertIn('"stashroom.exe"', rc, "OriginalFilename не клиентский")
        self.assertIn("assets\\\\stashroom.ico", rc,
                      "Runner.rc не берёт иконку Stashroom из корневых ассетов")
        main = (WINDOWS / "runner" / "main.cpp").read_text(encoding="utf-8")
        self.assertIn('L"data_stashroom"', main,
                      "раннер читает общую папку данных - Dart-код мог быть чужим")

    def test_console_builds_the_client_entrypoint(self):
        debug = (ROOT / "debug.bat").read_text(encoding="utf-8", errors="replace")
        self.assertIn('set "PRODUCT=stashroom"', debug,
                      "консоль не выставляет flavor перед сборкой")
        self.assertIn("-t lib\\main_stashroom.dart", debug,
                      "консоль не собирает точку входа Stashroom")
        self.assertIn('set "PRODUCT="', debug,
                      "flavor не сбрасывается - следующая сборка стала бы Stashroom")

    def test_console_menu_runs_the_client(self):
        debug = (ROOT / "debug.bat").read_text(encoding="utf-8", errors="replace")
        self.assertIn("python tools\\launch_ui.py --flavor stashroom", debug,
                      "пункты [3]-[6] не запускают клиента через лаунчер")
        for point, label in (("5", "op_stashroom"), ("6", "op_stashroom_logs")):
            self.assertIn(f'if "%sel%"=="{point}" goto {label}', debug,
                          f"пункт [{point}] не ведёт в {label}")

    def test_data_dir_name_is_shared_with_the_installer_guard(self):
        """Имя папки данных одно у раннера и у стража упаковки: разойдясь,
        они молча оставили бы клиента без Dart-кода в поставке."""
        spec = importlib.util.spec_from_file_location(
            "omnistash_build_installer_flavors",
            ROOT / "tools" / "build_installer.py")
        assert spec and spec.loader, "tools/build_installer.py не загружается"
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        runner = (WINDOWS / "runner" / "main.cpp").read_text(encoding="utf-8")
        self.assertIn(f'L"{module.STASHROOM_DATA}"', runner,
                      "раннер пишет данные в другую папку, чем стережёт упаковка")
        self.assertEqual(module.STASHROOM_EXE, "stashroom.exe")

    def test_launcher_looks_for_the_built_exe(self):
        spec = importlib.util.spec_from_file_location(
            "omnistash_launch_ui_flavors", ROOT / "tools" / "launch_ui.py")
        assert spec and spec.loader, "tools/launch_ui.py не загружается"
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.STASHROOM_EXE, RELEASE / "stashroom.exe",
                         "лаунчер ищет не тот exe, который кладёт flavor-сборка")


if __name__ == "__main__":
    unittest.main()
