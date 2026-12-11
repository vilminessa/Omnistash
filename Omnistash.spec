# -*- mode: python ; coding: utf-8 -*-
# Сборка Omnistash.exe (onefile, как в Synfronia): проверки -> exe -> zip/релиз.
# Контракт с кодом: app/paths.py в заморозке ищет ui_src в _MEIPASS (бандл),
# а папкой программы считает каталог самой exe - туда человек кладёт bin/.
import os
import sys
import tempfile

from PyInstaller.utils.hooks import collect_all

# Читаем version.py - единственная правда о номере; вешаем её на exe
sys.path.insert(0, SPECPATH)
from version import __version__  # noqa: E402

# Иконка exe - собственный asset, собирается tools/make_icon.py из палитры
# темы «Бренд» (app/themes.py: coolors, решение и дизайн подтверждены
# человеком 06.11.2026). Файла нет (например, частичный checkout) - exe
# собирается без иконки: это честный случай, а не ошибка сборки.
_icon = os.path.join(SPECPATH, "assets", "omnistash.ico")

_v = [int(x) for x in __version__.split(".")]
_v4 = tuple(_v[:4]) + (0,) * (4 - len(_v))
_version_file = os.path.join(tempfile.gettempdir(), "omnistash-version-info.txt")
with open(_version_file, "w", encoding="utf-8") as _fh:
    _fh.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({_v4[0]}, {_v4[1]}, {_v4[2]}, {_v4[3]}),
    prodvers=({_v4[0]}, {_v4[1]}, {_v4[2]}, {_v4[3]}),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'Vilminessa'),
            StringStruct('FileDescription', 'Omnistash - загрузка, синхронизация и организация YouTube-архивов'),
            StringStruct('FileVersion', '{__version__}'),
            StringStruct('InternalName', 'Omnistash'),
            StringStruct('OriginalFilename', 'Omnistash.exe'),
            StringStruct('ProductName', 'Omnistash'),
            StringStruct('ProductVersion', '{__version__}')
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")

datas = []
binaries = []
hiddenimports = []
# yt_dlp собирает обновления по сети (extractor'ы подгружаются сами) -
# collect_all берёт их целиком, хуки не гадят. webview выведен из состава
# с переложением запуска (09.11.2026): окно программы на Flutter.
# curl_cffi (имитация отпечатка браузера, настройка «Имитация браузера»)
# необязательна: нет в среде сборки - exe собирается без неё, программа
# деградирует мягко (без имитации, о чём пишет журнал).
for pkg in ("yt_dlp", "curl_cffi"):
    try:
        tmp_ret = collect_all(pkg)
    except Exception:
        if pkg == "curl_cffi":
            continue
        raise
    datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

# Интерфейс: ui.py читает ui_src/{index.html,app.css,app.js} и вшивает в страницу.
# Тот же каталог несёт клиентские файлы шагов S4-S7: ui_src/watch.html и
# ui_src/watch.js (страница воспроизведения), ui_src/vendor/hls.js с метадатой
# и текстом лицензии Apache-2.0 - их раздаёт --serve по карте CLIENT_ASSETS, и
# их же собирает tools/build_client.py в бандл. Поэтому один список каталога,
# а не отдельный список файлов: клиентский состав не расходится с exe.
# Режим --serve живёт в том же exe: exe читает sys.argv и добавляет слушатель
# к тому же процессу (база, хранилища и очередь остаются здесь).
datas += [("ui_src", "ui_src")]

# Тексты лицензий бандла внутри exe: условия MIT/BSD/Apache-2.0/MIT-0/MPL
# требуют, чтобы их получил каждый, кто получил копию программы - не только
# тот, кто скачал релиз или репозиторий. Тот же набор уезжает юр-пакетом
# (tools/build_legal_pack.py), поэтому сверяются обе дороги:
# tools/check_exe_contents.py по TOC требует каждый файл карты
# licenses/manifest.json внутри exe, а tools/build_legal_pack.py --check
# сверяет тексты и их sha256 в пакете. Карта - единственный список того,
# что уезжает; в рантайме и в CI ничего не скачивается.
# Условия GPL-3.0 и путь к Corresponding Source - рядом с exe: получатель
# копии, переданной мимо релиза, всё равно должен их получить.
datas += [("licenses", "licenses")]
datas += [("LICENSE", "."), ("NOTICE", "."), ("SOURCE-OFFER.md", ".")]

a = Analysis(
    ['omnistash.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Omnistash',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_icon if os.path.exists(_icon) else None,
    version=_version_file,
)
