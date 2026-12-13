---
title: Аудит состояния проекта (13.12.2026)
tags: [area/audit, kind/report, status/historical]
updated: 2026-12-13
aliases: [CLEANUP-AUDIT, Аудит состояния]
---

# Аудит состояния проекта (13.12.2026)

Источники: два агента аудита (инвентаризация дерева и фактический прогон проверок).
Это снимок фактов, а не план; план работ - docs/PLAN-3D.md.

## Git

- Ветка `main`, HEAD `db455a3` «docs: итоговая сводка работ 11-12.12», дерево чистое.
- Локально впереди локальной ссылки `origin/main` на 120 коммитов (работа 10-13.12), behind 0.
- Зарегистрированный worktree один: `B:/projs/Omnistash`.

## Корень и мусор

- Отслеживается 575 файлов; крупные нужные каталоги: ui_flutter (исходники), app, tests, docs, licenses, vendor, ui_src.
- Пересоздаваемые артефакты: `ui_flutter/build` 285.6 МБ, `ui_flutter/windows/flutter/ephemeral` 261.8 МБ,
  `ui_flutter/.dart_tool` 42.5 МБ, `__pycache__` 8.4 МБ, `Omnistash.exe` 34.4 МБ (ignored).
- `link_data/` (0.1 МБ) - рабочие данные `tools/link.py`, не кэш: удалять только осознанно.
- Потенциал очистки кэшей ~598 МБ (+ exe 34 МБ).

## `.delta`

- Рабочая копия инструмента Delta: 2 клона-зеркала Omnistash (alternates на основной `.git`, своих объектов нет)
  и 2 worktree. Оба worktree чистые, без stash и без уникальных коммитов (`emy1y52tdpcx` = main,
  `z5sjf88g4zy3` отстаёт на 8); результат уже влит в main fast-forward'ом.
- Исключён только через `.git/info/exclude` (строки `/.delta/worktrees/`, `/.delta/clones/`), не через `.gitignore`.
- Вывод: удаляемо без потери работы; перед удалением закрыть держащие его процессы (`delta-app`).

## Найденные дефекты (воспроизведены)

1. Устаревшая генерация gen_l10n во Flutter: `lib/l10n/app_localizations.dart` не содержит геттеров,
   которые уже есть в ARB (`aboutLicenseGpl`, `facesOptinTitle`, ...) -> 55 ошибок `undefined_getter`
   в `flutter analyze --no-pub` и 38 тестовых файлов не компилируются в `flutter test`.
   Лечение: `flutter gen-l10n` (файл генерируемый, gitignored).
2. Дрейф mirror-теста: `tests/test_flutter_mirror.py::test_grid_header_hidden_drift_is_named` ждёт якорь
   `if (_viewMode == 'grid')`, в `ui_flutter/lib/library_view.dart:2328` теперь `if (_viewMode != 'grid')`.
3. Устаревшие ссылки: `kAdultScreenNotBuilt` упомянут в `ui_flutter/README.md` и allow-list
   `tools/check_flutter_mirror.py`, хотя взрослая панель построена (`adult_site.dart`).
4. `kCardBlocksNotBuilt` непуст (`detailThumbHtml`, `detailMarksHtml`, `raw_json`), хотя `kCardBlocksBuilt`
   перечисляет их как построенные - страж читает только NotBuilt.

## Проверки на момент аудита

- `tools/check_flutter_mirror.py` exit 0; `tests.test_flutter_mirror` 336 тестов, 1 падение (п.2).
- Python-набор: 2820 проверок, 1 падение (п.2) + таймаут `test_legal_gates` в параллельном прогоне
  (отдельно проходит за 13 с - ресурсная конкуренция, не дефект).
- `build_installer.py --check`, `check_workflows.py`, `build_flutter_l10n.py --check`, `git diff --check` - зелёные.
- Flutter: `flutter analyze` требует Developer Mode для symlink плагинов (обходится junction'ом);
  `flutter test` красный из-за п.1 (память не при чём: peak 900 МБ из 4096).

## Связано

- [[PLAN-3D]]
- [[STATUS]]
- [[OPTIMIZATIONS]]
- [[ROADMAP]]
