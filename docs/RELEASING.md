---
title: RELEASING - выпуск релиза
tags: [area/product, kind/reference, status/current]
updated: 2026-12-19
aliases: [RELEASING, Релиз, Release]
---

# Выпуск релиза

Релиз - это тег в `main`, за которым идёт workflow GitHub Actions; никаких коммитов с бампом
версии для бета-полосы не нужно (версия вписывается из тега при сборке). Две полосы:

| Полоса | Тег | Workflow | Релиз |
|---|---|---|---|
| Бета | `b0.1.13` | `.github/workflows/beta.yml` | Pre-release |
| Стабильная | `v0.1.13` | `.github/workflows/release.yml` | Обычный релиз |

## Откуда берётся версия

Версия живёт в двух файлах, и оба нужны:

- `app/__init__.py` - `__version__`; его переэкспортирует `version.py`, из него
  PyInstaller (`Omnistash.spec`) строит VersionInfo `Omnistash.exe`.
- `ui_flutter/pubspec.yaml` - `version:`; Flutter передаёт из него `FLUTTER_VERSION_*`
  в `ui_flutter/windows/runner/Runner.rc`, то есть из него берётся VERSIONINFO окна
  `omnistash_ui.exe` (`runner/CMakeLists.txt`).

`python tools/stamp_version.py <тег>` вписывает оба значения (байтовой заменой, без лишнего
диффа). Бета-полоса зовёт его в джобе build перед сборкой; стабильная - нет, она сверяет
`version.py` с тегом (см. ниже). Четвёртый компонент тега уходит в build-номер pubspec
(`v1.2.3.4` -> `1.2.3+4`): pub принимает только три числа.

## Блокеры

1. **Бандл зависимостей окна не опубликован.** В `tools/mpv_bundle_pin.json` URL - заглушка
   `<publish-url>`; `tools/fetch_window_deps.py` (и `--check`) честно отказывает, поэтому
   сборка окна в beta/release останавливается до публикации бандла. Нужно опубликовать
   архив (libmpv-2.dll, mpv.lib, include/mpv, runtime DLL MSYS2 clang64, юр-тексты) и
   вписать в пин `url` (`sha256` и `bytes` уже заполнены в
   `tools/mpv_bundle_pin.json`). До этого тег создавать бессмысленно:
   workflow упадёт на шаге бандла.
2. **Подпись кода отложена** (решение человека 13.12.2026). Бинарники не подписаны:
   SmartScreen покажет предупреждение - это известное поведение, а не дефект сборки.
   Не обещать в тексте релиза подписанные артефакты.

Замечание: flavor Stashroom CI не собирает. `tools/build_installer.py` кладёт
`stashroom.exe` и `data_stashroom/` в установщик, только если они есть в собранном
Release окна. Если Stashroom должен уехать в релиз, flavor собирается отдельно
(`debug.bat` пункт 5) до упаковки.

## Чек-лист

### 0. Что должно быть готово до тега

- [ ] Все изменения слиты, `main` чистый и **запушен**: тег беты проверяется гардом
      `git merge-base --is-ancestor` - тег на коммите, которого нет в `origin/main`, падает
      до сборки.
- [ ] Бандл окна опубликован и пин заполнен (блокер 1).
- [ ] Номер релиза выбран человеком (`b0.1.13` / `v0.1.13`).

### 1. Полный набор тестов

```powershell
python tools/run_tests.py          # офлайн-набор целиком, как в CI
python tools/check_workflows.py    # линт workflow: пины SHA, permissions
```

Окно (если менялся Flutter-код):

```powershell
cd ui_flutter
flutter analyze
flutter test                      # или python tools/run_capped.py --cmd "flutter test" --max-mem-mb 4096 --workdir ui_flutter
```

### 2. Юр-пак сверяется

```powershell
python tools/build_legal_pack.py --check
```

Отказ называет причину; «проверить потом» не бывает - тексты условий уезжают вместе с exe.

### 3. Установщик сверяется

```powershell
python tools/build_installer.py --check
```

Сверяет `installer/omnistash.iss` с манифестом; Inno Setup для `--check` не нужен.

### 4. Версия и CHANGELOG

- [ ] `CHANGELOG.md`: у готовящегося релиза есть раздел (сейчас `## [Не выпущено]`) с
      Added/Changed/Fixed; после выпуска он переименовывается в версию и дату.
- [ ] Бета: версию вписывает workflow из тега - сверять коммиты не нужно. Локально можно
      проверить: `python tools/stamp_version.py b0.1.13` (после проверки откатить рабочее
      дерево - это проба, а не коммит).
- [ ] Стабильная: `release.yml` сверяет `version.py` с тегом и **не** стампит -
      `python -c "import version; print(version.__version__)"` должно совпадать с тегом без
      `v`. Если не совпадает - коммит с бампом `app/__init__.py` (и `version:` в pubspec
      для VersionInfo окна) до тега.
- [ ] `git diff --check` чистый; лишних файлов нет.

### 5. Тег

```powershell
git tag -a b0.1.13 -m "Бета b0.1.13"
git push origin b0.1.13
```

Формат: бета - строго `bX.Y.Z` (регулярка в `beta.yml`), стабильная - `vX.Y.Z`.
Аннотированный тег удобнее (у него есть сообщение), но строгого требования нет:
часть прежних тегов лёгкие.

### 6. Наблюдение за workflow

```powershell
gh run list --workflow beta.yml --limit 5
gh run watch <run-id>
```

Или страница Actions. Джобы: `verify` (тесты, бандлы, юр-пак, формат тега, тег в main) ->
`build` (exe, окно, установщик, ZIP, провенанс-субъекты) -> `python-publish`
(создание/обновление pre-release) -> `generator-generic-ossf-slsa3-publish` ->
`verify-attestation`.

Упавший прогон до публикации: починить, запушить в `main` и, если нужно, переставить тег
(сообщение workflow говорит то же). После публикации ассетов - не переставлять тег, а
выпускать следующий.

### 7. Проверка ассетов и провенанса

```powershell
gh release view b0.1.13
```

Ожидаемые ассеты:

- [ ] `Omnistash.exe` - сервер;
- [ ] `Omnistash-Setup.exe` - установщик Inno;
- [ ] `Omnistash-*-portable.zip` - portable-набор (окно `omnistash_ui.exe` едет внутри);
- [ ] `omnistash-client.zip` - клиентский бандл (тот же состав, что раздаёт `--serve`);
- [ ] `omnistash-notices.zip` - юр-пак (условия GPL и путь к исходнику);
- [ ] `multiple.intoto.jsonl` - SLSA-провенанс.

Проверка подписи повторяется локально так же, как в джобе `verify-attestation`:

```powershell
gh release download b0.1.13 -p Omnistash.exe -p Omnistash-Setup.exe -p multiple.intoto.jsonl --clobber
gh attestation verify Omnistash.exe --bundle multiple.intoto.jsonl --repo <owner>/Omnistash `
  --predicate-type https://slsa.dev/provenance/v0.2 `
  --signer-repo slsa-framework/slsa-github-generator
```

Окно проверяется по распакованному из portable ZIP файлу `omnistash_ui.exe`.
Провенанс покрывает exe сервера, окно и установщик; клиентский бандл и юр-пак - без
провенанса (это сказано в тексте релиза).

### 8. После релиза

- [ ] В `CHANGELOG.md` раздел «Не выпущено» переименован в выпущенную версию с датой,
      ниже снова открыт пустой раздел для следующих изменений.
- [ ] Бета лежит как **Pre-release**, стабильная - как обычный релиз.

## Связано

- [../README.md](../README.md) - конвейер CI и сборка.
- [ROADMAP.md](ROADMAP.md) - веха `b0.1.13` и решения человека.
- [STATUS.md](STATUS.md) - состояние работ.
