"""Фасад Api после разделения на миксины (app/api): имена РЕЗОЛВЯТСЯ.

Стражи имён (tests/test_ui_transport.py, tests/test_serve.py) читают AST
класса Api в app/gui.py. После сплита там остались и тонкие делегаты
`return super().<имя>()`, поэтому одного имени мало: реализация может
исчезнуть из миксина, а страж имён останется зелёным - цель упадёт с
AttributeError только в рантайме. Этот файл проверяет именно резолв.

Плюс правило переноса: относительный импорт `from .x` внутри app/api
означает САМ пакет app/api, а не app; после переноса кода из app/gui.py
это молча меняет адресата (`from .mesh import health` указывал на
app.api.mesh). Такое самоподобное импортирование - отказ.
"""

import ast
import inspect
import unittest
from pathlib import Path

from app.gui import Api
from app.http import scopes

ROOT = Path(__file__).resolve().parent.parent
API_DIR = ROOT / "app" / "api"


class FacadeResolutionTest(unittest.TestCase):
    def test_every_delegate_resolves_to_an_implementation(self):
        """Делегат `super()` обязан найти реализацию в миксинах."""
        checked = 0
        for name, attr in vars(Api).items():
            if name.startswith("__") or not inspect.isfunction(attr):
                continue
            if "return super()." not in inspect.getsource(attr):
                continue
            checked += 1
            owners = [cls for cls in Api.__mro__[1:] if name in vars(cls)]
            self.assertTrue(
                owners,
                f"делегат {name} не резолвится: реализация потеряна в app/api")
        self.assertGreater(checked, 0, "делегатов не найдено - фасад перестроен")

    def test_http_targets_resolve_to_real_implementations(self):
        """Цепочка делегатов цели обязана заканчиваться реализацией."""
        for name in sorted(scopes.exposed()):
            self.assertTrue(callable(getattr(Api, name, None)),
                            f"цель {name} не резолвится через Api")
            owners = [cls for cls in Api.__mro__ if name in vars(cls)]
            source = inspect.getsource(vars(owners[-1])[name])
            self.assertNotIn(
                "return super().", source,
                f"цель {name}: последний владелец {owners[-1].__name__} - "
                "тоже делегат, реализации нет")

    def test_mixin_methods_are_reachable_from_api(self):
        """Осиротевший метод миксина (не в MRO Api) - названный отказ."""
        for path in sorted(API_DIR.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if not isinstance(node, ast.ClassDef):
                    continue
                for item in node.body:
                    if (isinstance(item, (ast.FunctionDef,
                                          ast.AsyncFunctionDef))
                            and not item.name.startswith("__")):
                        self.assertIn(
                            item.name, dir(Api),
                            f"{path.name}:{item.lineno}: {item.name} не "
                            "достижим через Api")

    def test_api_modules_do_not_import_themselves_as_a_sibling(self):
        """`from .<своё имя>` в app/api - перенос сменил адресата (факт 606e486)."""
        for path in sorted(API_DIR.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.level != 1:
                    continue
                module = node.module or ""
                if module and module.split(".")[0] == path.stem:
                    self.fail(
                        f"{path.name}:{node.lineno}: from .{module} - в "
                        "app/api это сам пакет, а не app; нужен `..`")


class LibrariesFacadeTest(unittest.TestCase):
    """Домен медиатек подключён к фасаду, а не потерян при сплите."""

    def test_libraries_targets_resolve_to_the_mixin(self):
        from app.api.libraries import LibrariesMixin
        self.assertIn(LibrariesMixin, Api.__mro__,
                      "миксин медиатек не подключён к Api")
        for name in ("libraries_list", "library_preview", "library_create",
                     "library_edit", "library_delete"):
            self.assertIn(name, scopes.SCOPE_OF, f"{name} не уходит по HTTP")
            owners = [cls for cls in Api.__mro__ if name in vars(cls)]
            self.assertIs(owners[-1], LibrariesMixin,
                          f"{name}: реализация не в LibrariesMixin "
                          f"({owners[-1].__name__})")


class FacesFacadeTest(unittest.TestCase):
    """Домен лиц (Ф6) подключён к фасаду, а не потерян при сплите."""

    EXPECTED = {
        "faces_status": "read", "people_list": "read", "person_get": "read",
        "get_face_thumbs": "read",
        "person_rename": "mark", "person_hide": "mark",
        "face_assign": "mark", "face_unassign": "mark",
        "faces_recluster": "sources", "person_merge": "sources",
        "person_split": "sources", "person_delete": "sources",
        "faces_wipe_all": "sources",
    }

    def test_faces_targets_resolve_to_the_mixin(self):
        from app.api.faces import FacesMixin
        self.assertIn(FacesMixin, Api.__mro__,
                      "миксин лиц не подключён к Api")
        for name, scope in self.EXPECTED.items():
            with self.subTest(name=name):
                self.assertEqual(scopes.scope_for(name), scope)
                self.assertIn(name, scopes.SCOPE_OF,
                              f"{name} не уходит по HTTP")
                owners = [cls for cls in Api.__mro__ if name in vars(cls)]
                self.assertIs(owners[-1], FacesMixin,
                              f"{name}: реализация не в FacesMixin "
                              f"({owners[-1].__name__})")


if __name__ == "__main__":
    unittest.main()
