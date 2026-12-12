# Переход Omnistash на GPL-3.0: анализ совместимости и план

> **Статус 12.12.2026:** решение принято человеком, базовая часть перехода
> выполнена: `LICENSE` = точный текст GPL-3.0, `NOTICE`, `SOURCE-OFFER.md`,
> `docs/GPL-3.0.txt`; юр-пак и тесты переведены на GPL-3.0-or-later. Source
> offer для окна закрыт: `libmpv`, MSYS2-замыкание и Choreia названы в
> `SOURCE-OFFER.md` с written offer для LGPL-части. Открытые пункты
> (CLA/вклады, AUP §10, SBOM) остаются в разделах ниже.

**Статус:** анализ; базовая часть перехода выполнена 11.12.2026 (коммит `3594617`, см. шапку). Остальные пункты разбора ниже остаются открытыми (кроме source offer окна - он закрыт 12.12, см. `SOURCE-OFFER.md`). Это инженерный и лицензионный разбор, **не юридическая консультация**; финальное решение и формулировки подписывает юрист.

**Что прочитано для анализа:** `LICENSE`, `README.md`, `CONTRIBUTING.md`, `THIRD_PARTY_NOTICES.md`, `licenses/manifest.json`, `licenses/**`, `docs/LEGAL-REVIEW.md`, `docs/LEGAL_FAQ.md`, `docs/ACCEPTABLE_USE.md`, `docs/SERVER-CLIENT.md`, `docs/FLUTTER-TRANSITION.md`, `tools/build_legal_pack.py`, `tools/build_installer.py`, `Omnistash.spec`, `installer/omnistash.iss`, `.github/workflows/release.yml`, `.github/workflows/beta.yml`, `tests/test_release_pack.py`, `ui_flutter/pubspec.yaml` и `ui_flutter/pubspec.lock`; история git и лицензия Choreia (MIT) проверены отдельно.

---

## 1. Вывод

**Переход на GPL-3.0 технически возможен: в текущем поставляемом составе не найдено ни одного компонента, несовместимого с GPL-3.0, и ни одного GPL-2.0-only.** PyInstaller и UPX идут с собственными исключениями, OpenSSL/Apache-2.0 совместим именно с GPLv3 (а не с GPLv2), MPL-2.0 и PSF-2.0 тоже GPL-совместимы, а ffmpeg, zeroconf и magic-wormhole в сборку не входят. Жёстких лицензионных блокеров в коде и зависимостях нет. Но переход не сводится к замене `LICENSE`: GPLv3 требует предлагать Corresponding Source к каждому бинарнику, обновить legal pack и CI, решить судьбу вкладов и коммерческого лицензирования, а также проверить, что `ACCEPTABLE_USE.md` не является «дополнительным ограничением» по GPLv3 §10. **Рекомендация под этот проект: GPL-3.0-or-later с сохранением опциональной коммерческой лицензии и CLA-подобным грантом на вклады; AGPL-3.0 — только если появится hosted-сервис (relay/SaaS), MPL-2.0 или Apache-2.0 — если приоритетом станет adoption, а не copyleft; остаться на PolyForm рационально только если коммерческая эксклюзивность важнее статуса OSI open source.**

Коротко по трём осям:

| Ось | Ответ |
|---|---|
| Лицензионная совместимость зависимостей | **Да**, блокеров нет; есть условия (LGPL для libmpv, notices для Apache/MPL/PSF, source offer для GPL). |
| Юридическая возможность перелицензирования | **Да для кода автора**, но вклады и коммерческие обязательства нужно проверить; в этом checkout все коммиты — vilminessa. |
| Сохранение коммерческой лицензии | **Да**, GPL не запрещает двойное лицензирование; но GPL-версию нельзя ограничивать коммерчески, а для proprietary-версии нужен CLA. |

---

## 2. Границы анализа: что считается «поставляемым»

| Артефакт | Что это | Входит в анализ |
|---|---|---|
| `Omnistash.exe` | сервер: Python-бэкенд, БД, очередь, mesh, `--serve`, встроенный `ui_src` и `licenses/` (PyInstaller onefile) | да |
| `omnistash_ui.exe` + `data/` | окно Flutter: Dart-код, Choreia, Flutter engine, при наличии — `libmpv-2.dll` | да |
| `omnistash-client.zip` | клиентские страницы и `hls.js` для `--serve` | да |
| `Omnistash-Setup.exe`, portable ZIP | установщик и упаковка обоих бинарей + юридического пакета | да |
| `gateway` (Docker) | отдельный MCP-шлюз канала link; распространяется как исходники/контейнер | да, отдельной строкой |
| ffmpeg, zeroconf, magic-wormhole | ставятся пользователем отдельно, по его команде | да, как «не поставляется» |
| PyInstaller, UPX, Inno Setup, Flutter SDK | инструменты сборки | да, как «не поставляется с продуктом» |
| `tests/`, `tools/`, `docs/` | исходники и документация | да, как часть репозитория |

---

## 3. Таблица совместимости

### 3.1. Правила, по которым читается таблица

| Семейство | Совместимость с GPL-3.0 | Почему |
|---|---|---|
| MIT, BSD-2/3, ISC, Unlicense, curl license, MIT-0 | да | permissive: не накладывают ограничений на лицензирование производной работы; требуется сохранить copyright и текст условий |
| Apache-2.0 | да, **только с GPLv3** | Apache-2.0 совместим с GPLv3, но не с GPLv2; нужен NOTICE, если он есть |
| MPL-2.0 | да, через §3.3 | MPL разрешает распространять Larger Work под GPLv3, если файл не помечен «Incompatible With Secondary Licenses» (Exhibit B) |
| PSF-2.0 | да | PSF-2.0 — GPL-совместимая permissive-лицензия (FSF; Python 2.2+); нужен текст PSF |
| LGPL-2.1-or-later | да, при условиях LGPL | динамическая линковка, текст LGPL, исходник библиотеки, возможность замены; §3 LGPL-2.1 допускает переход на GPLv2+ |
| GPL-2.0-or-later WITH exception | да | «or later» включает GPLv3; исключение снимает GPL-обязательства с конкретного артефакта |
| GPL-2.0-only | **нет** | несовместим с GPLv3; это был бы блокер |
| PolyForm-Noncommercial-1.0.0 | несовместим с GPL как внешняя лицензия | но собственный код правообладатель может перелицензировать; чужие вклады — только с разрешения |
| proprietary / Microsoft | нет | не поставляется вместе с GPL-работой |

### 3.2. Что входит в `Omnistash.exe` (сервер)

| Компонент | SPDX / лицензия | GPL-3.0? | Почему и что требуется |
|---|---|---|---|
| Python 3.14 (python314.dll, stdlib) | `PSF-2.0` | да | PSF-2.0 GPL-совместима. Держать `licenses/python/LICENSE.txt` и copyright; источник CPython 3.14.2 — upstream. |
| OpenSSL 3 (libcrypto/libssl) | `Apache-2.0` | да, для GPLv3 | Apache-2.0 совместим с GPLv3, но не с GPLv2. Держать Apache-текст и NOTICE; источник upstream. Это аргумент за GPL-3.0, а не GPL-2.0. |
| SQLite (`_sqlite3.pyd`) | Public Domain | да | Ограничений нет; текст не требуется (уже назван в карте). |
| yt-dlp | `Unlicense` | да | Публичное достояние; текст Unlicense уже в `licenses/yt-dlp/LICENSE`. |
| curl_cffi | `MIT` | да | MIT notice; текст в `licenses/curl_cffi/LICENSE`. |
| libcurl (в комплекте curl_cffi) | `curl` | да | MIT-подобная curl license; текст в `licenses/curl/COPYING`; copyright Daniel Stenberg. |
| curl-impersonate (в комплекте curl_cffi) | `MIT` | да | MIT notice; текст в `licenses/curl-impersonate/LICENSE`. |
| cryptography | `Apache-2.0 OR BSD-3-Clause` | да | Обе лицензии GPLv3-совместимы; тексты `LICENSE.APACHE` и `LICENSE.BSD` уже есть; Apache NOTICE проверить. |
| requests | `Apache-2.0` | да | Apache-текст и `NOTICE` (38 байт) уже в `licenses/requests/`. |
| urllib3 | `MIT` | да | MIT notice. |
| certifi | `MPL-2.0` | да, через §3.3 | Текст MPL в `licenses/certifi/LICENSE` **не содержит Exhibit B**; если будущая версия его добавит, она станет GPL-несовместимой. Держать MPL-текст и исходник MPL-файлов. |
| charset-normalizer | `MIT` | да | MIT notice. |
| idna | `BSD-3-Clause` | да | BSD-текст и copyright. |
| PySocks | `BSD-2-Clause` (в тексте «BSD», Dan-Haim 2006) | да | BSD-текст и copyright; формально это два условия. |
| cffi | `MIT-0` | да | MIT No Attribution; текст `licenses/cffi/LICENSE`. |
| pycparser | `BSD-3-Clause` | да | BSD-текст. |
| pywin32-ctypes | `BSD-3-Clause` | да | BSD-текст. |
| packaging | `Apache-2.0 OR BSD-2-Clause` | да | Оба текста уже лежат; выбрать/указать оба. |
| altgraph | `MIT` | да | MIT notice. |
| pefile | `MIT` | да | MIT notice. |
| setuptools | `MIT` | да | MIT notice. |
| PyInstaller bootloader/runtime | `GPL-2.0-or-later WITH PyInstaller-bootloader-exception` | да | Исключение прямо разрешает встраивать bootloader/runtime в любые программы и распространять их без GPL-ограничений. **Не менять PyInstaller**: изменённые файлы уже под GPL. Runtime hooks — Apache-2.0. |
| UPX stub (если exe сжат) | `GPL-2.0-or-later WITH UPX-exception` | да, при условиях | Исключение требует **официального неизменённого** UPX и байт-в-байт stub. Если stub изменён, остаются GPL-условия (для GPL-3.0-проекта это уже не катастрофа, но лицензия UPX прямо отзывает право распространения сжатых программ). |
| hls.js v1.7.4 | `Apache-2.0` | да | Apache-текст `ui_src/vendor/hls.js.LICENSE.txt` и copyright Dailymotion/Brightcove; файл и текст закреплены по sha256; входит и в exe, и в клиентский бандл. |
| Собственный код Omnistash | на момент анализа `PolyForm-Noncommercial-1.0.0`; цель — `GPL-3.0-or-later` (выполнено 11.12.2026) | требует перелицензирования | Правообладатель может выдать GPL на свой код; чужие вклады — только по их разрешению (см. §6). |

### 3.3. Что входит в `omnistash_ui.exe` (окно Flutter)

| Компонент | SPDX / лицензия | GPL-3.0? | Почему и что требуется |
|---|---|---|---|
| Flutter engine (`flutter_windows.dll`) | `BSD-3-Clause` | да | BSD-текст и NOTICE; исходник Flutter engine — upstream, версия закреплена `tools/flutter_pin.json`. |
| Dart SDK/runtime | `BSD-3-Clause` | да | BSD-текст; исходник upstream. |
| Flutter framework / Material | `BSD-3-Clause` | да | BSD-текст; NOTICES Flutter. |
| Choreia (path-зависимость `../vendor/choreia` от `ui_flutter`) | `MIT` | да | MIT-текст; версия/коммит закреплены `ui_flutter/choreia_pin.json`, происхождение и патчи - `vendor/choreia/VENDOR.md`. Choreia скомпилирована в окно, поэтому её исходник входит в Corresponding Source и лежит в репозитории. |
| crypto (Dart) | `BSD-3-Clause` | да | BSD-текст. |
| cupertino_icons | `MIT` | да | MIT-текст. |
| intl | `BSD-3-Clause` | да | BSD-текст. |
| libmpv (`libmpv-2.dll`, если поставляется) | `LGPL-2.1-or-later` (сборка `-Dgpl=false`) | да, при условиях LGPL | Динамическая DLL, текст LGPL, исходник libmpv и скрипты сборки, возможность замены, notices. Это главная «особая обязанность» окна. Если в сборке окажется GPL-компонент, лицензия станет GPL-2.0+ (совместима с GPLv3, но тогда меняется режим). |
| FFmpeg-библиотеки внутри libmpv | `LGPL-2.1-or-later` (если без GPL-компонентов) | да, при условиях LGPL | Проверить конфигурацию сборки; notices и исходник. Если включены GPL-компоненты — GPLv2+ и иной режим. |
| libass | `ISC` | да | ISC-текст. |
| harfbuzz, fribidi | `MIT` | да | MIT-тексты. |
| dav1d | BSD | да | BSD-текст. |

### 3.4. Ставится пользователем отдельно (проект не поставляет)

| Компонент | SPDX / лицензия | GPL-3.0? | Почему и что требуется |
|---|---|---|---|
| ffmpeg | `GPL-2.0-or-later` (зависит от сборки) | да, если когда-либо будет поставляться | Сейчас не входит ни в exe, ни в исходники. GPLv2+ совместим с GPLv3, но сборка может содержать GPLv2-only библиотеки — тогда блокер. Как отдельная программа, вызываемая через subprocess, не делает проект производной. |
| zeroconf | `LGPL-2.1-or-later` | да, при условиях LGPL | Сейчас не входит; ставится pip. Если встроить — нужны LGPL-условия (сложнее для Python-импорта). |
| magic-wormhole | `MIT` | да | Ставится в изолированный venv профиля; транзитивные Twisted (MIT), PyNaCl (Apache-2.0) остаются в venv. Если когда-либо поставлять venv — notices. |
| Microsoft WebView2 | proprietary Microsoft | н/д | Не поставляется: среда выполнения WebView2 — часть Windows. |

### 3.5. Инструменты сборки и отдельный gateway

| Компонент | SPDX / лицензия | GPL-3.0? | Почему и что требуется |
|---|---|---|---|
| PyInstaller (инструмент) | `GPL-2.0-or-later WITH PyInstaller-bootloader-exception` | да | То же исключение; не править PyInstaller. |
| UPX (инструмент) | `GPL-2.0-or-later WITH UPX-exception` | да | Использовать официальный неизменённый UPX. |
| Inno Setup 6 | `Apache-2.0` (исходники) | да | Инструмент сборки, не поставляется с продуктом; версия и sha256 закреплены. |
| Flutter SDK | `BSD-3-Clause` | да | Инструмент сборки; версия и sha256 закреплены `tools/flutter_pin.json`. |
| gateway: mcp SDK | `MIT` | да | Отдельный Docker-сервис; MIT notice. |
| gateway: uvicorn, Starlette | `BSD-3-Clause` | да | BSD-тексты. |
| gateway: Python base image | `PSF-2.0` | да | PSF-текст. |

### 3.6. Итог по совместимости

1. **GPL-2.0-only не найден.** Ни один поставляемый компонент не является GPLv3-несовместимым по лицензии.
2. **Все «слабые» лицензии совместимы с GPLv3**, но требуют notices: MIT/BSD/ISC/Unlicense/curl/PSF; Apache-2.0 (и NOTICE); MPL-2.0 (и исходник MPL-файлов); LGPL-2.1+ (и условия LGPL).
3. **GPLv2 был бы плохим выбором:** OpenSSL 3, requests, hls.js и Apache-2.0-ветки cryptography/packaging несовместимы с GPLv2. GPL-3.0 — правильная ветка GNU.
4. **PyInstaller и UPX не превращают exe в GPL** при соблюдении их исключений; это уже проверено в `docs/LEGAL-REVIEW.md` §5.2.
5. **ffmpeg/zeroconf/wormhole снаружи** снимают главные вопросы; это решение можно сохранить и после перехода (по размеру, ToS и удобству), даже когда GPL больше не запрещает встраивание.

---

## 4. Блокеры

### 4.1. Жёсткие блокеры

**В текущем поставляемом составе их нет.** Жёстким блокером было бы:

- зависимость или вендор под **GPL-2.0-only** (или другой лицензией, несовместимой с GPLv3);
- **модифицированный UPX/PyInstaller**, если из-за этого исчезает исключение и остаётся GPL-2.0-only;
- **чужой вклад**, который нельзя распространять под GPL (нет разрешения);
- **обязательство перед коммерческим лицензиатом**, которое запрещает GPL-версию;
- **текст, который нельзя включить в GPL-работу** (например, проприетарный шрифт или ассет без лицензии).

### 4.2. Условные блокеры

| # | Риск | Когда становится блокером | Что сделать |
|---|---|---|---|
| 1 | Чужие вклады | если контрибьютор не дал права на GPL-распространение | аудит GitHub PR/веток; письменное разрешение или CLA; сохранить copyright notices |
| 2 | Новая GPL-2.0-only зависимость | при добавлении библиотеки/вендора | CI-проверка allow-list лицензий; не добавлять без разрешения |
| 3 | libmpv | если DLL поставляется без LGPL-условий | динамическая линковка, LGPL-текст, исходник, возможность замены; решить, входит ли DLL в релиз |
| 4 | `ACCEPTABLE_USE.md` | если суд/юрист сочтёт AUP дополнительным ограничением прав GPLv3 §10 | оставить AUP отдельной политикой участия, не условием лицензии; проверить формулировки |
| 5 | Corresponding Source | если бинарник отдан без исходника/оферты | `SOURCE-OFFER.md`, тег, SBOM, source bundle; §6 GPLv3 |
| 6 | Коммерческая лицензия | если GPL-версию пытаются ограничить «только для некоммерческого» | не ограничивать; коммерческая лицензия — отдельная опция |
| 7 | Proprietary-версия | если в неё хотят включить GPL-вклады без CLA | CLA с правом релицензирования или отказ от proprietary-версии |
| 8 | Старые лицензии | не блокер для нового релиза, но нельзя отозвать | сохранить PolyForm-тексты и старые теги; не обещать «перелицензировали всё» |

### 4.3. Что блокером **не** является

- **PyInstaller GPL-2.0+** — исключение снимает GPL с собранного exe; не менять сам PyInstaller.
- **UPX GPL-2.0+** — исключение действует при официальном неизменённом stub; текущая сборка, по `docs/LEGAL-REVIEW.md`, не сжата.
- **ffmpeg GPL** — не поставляется; как отдельная программа не делает проект производной. Если когда-нибудь встроить, GPLv2+ совместим с GPLv3, но проверить сборку.
- **zeroconf LGPL** — не поставляется; если встроить, это вопрос LGPL-условий, а не GPL-совместимости.
- **OpenSSL Apache-2.0** — совместим с GPLv3; был бы блокером только для GPLv2.
- **certifi MPL-2.0** — совместим через §3.3; следить за Exhibit B в новых версиях.
- **Choreia MIT, Flutter BSD** — совместимы; нужны notices и исходник в source offer.

---

## 5. Что технически и юридически потребуется

### 5.1. Сначала решения, потом файлы

До правки `LICENSE` нужно зафиксировать:

1. **`GPL-3.0-only` или `GPL-3.0-or-later`.** Рекомендация: `or-later` (совместимость с будущими версиями, LGPL-конверсия, обычная практика FSF). `only` имеет смысл, если автор хочет сам решать судьбу будущих версий.
2. **Сохраняется ли коммерческая лицензия.** Если да — нужен CLA-подобный грант на вклады; если нет — достаточно DCO/inbound=outbound.
3. **AGPL или GPL.** Решить до текстов, потому что от этого зависит README/FAQ.
4. **Кто и как будет давать source offer** (GitHub-тег, source bundle, written offer).
5. **Юридическая проверка AUP и коммерческого договора** на совместимость с GPLv3 §10.

### 5.2. `LICENSE`, `NOTICE` и исторические тексты

- Заменить `LICENSE` на **полный неизменённый текст GPL-3.0** (`https://www.gnu.org/licenses/gpl-3.0.txt`). Не вставлять copyright внутрь GPL-текста: это делает сверку по SPDX хрупкой. Copyright и контакт — в `NOTICE` и README.
- Добавить `NOTICE` с copyright, кратким grant-уведомлением и контактом коммерческой лицензии (черновик в §9.1).
- Сохранить `docs/POLYFORM-NONCOMMERCIAL-1.0.0.txt` как **исторический** текст (старые релизы). Не удалять: получатели старых версий сохраняют права.
- Добавить `docs/GPL-3.0.txt` (канонический якорь) и закрепить sha256; `tools/build_legal_pack.py` должен сверять `LICENSE` с ним, а не с PolyForm.
- В README явно сказать: «релизы до X — PolyForm; с X — GPL-3.0-or-later». Не обещать «всё перелицензировано»: старые копии уже розданы.

### 5.3. SPDX-идентификаторы и заголовки

SPDX-заголовки **не требуются GPL**, но полезны и упрощают CI. Предлагаемый формат:

```python
# SPDX-FileCopyrightText: 2026 vilminessa
# SPDX-License-Identifier: GPL-3.0-or-later
```

```dart
// SPDX-FileCopyrightText: 2026 vilminessa
// SPDX-License-Identifier: GPL-3.0-or-later
```

```js
// SPDX-FileCopyrightText: 2026 vilminessa
// SPDX-License-Identifier: GPL-3.0-or-later
```

```html
<!-- SPDX-FileCopyrightText: 2026 vilminessa -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
```

- Добавить заголовки в `app/**`, `gateway/**`, `tools/**`, `tests/**`, `omnistash.py`, `ui_flutter/lib/**`, собственные `ui_src/*.js|css|html`, `version.py`.
- **Не трогать** `ui_src/vendor/hls.js` и `licenses/**`: у них свои лицензии и свои notices.
- Для JSON/YAML/бинарных ассетов использовать `REUSE.toml` или `.reuse/dep5` (карта путь → лицензия), а не комментарии.
- Добавить проверку в CI: `reuse lint` или собственный скрипт, который требует SPDX для собственных файлов и разрешает исключения только для вендоров/лицензий.

### 5.4. README, бейдж и UI

- Бейдж: `![License](https://img.shields.io/badge/license-GPL--3.0-blue)` вместо PolyForm.
- Раздел «Лицензия, права и Disclaimer»: переписать (черновик §9.2), убрать «коммерческое использование запрещено», объяснить GPL и опциональную коммерческую лицензию.
- Footer: `© 2026 vilminessa · GPL-3.0-or-later · vilminessa@gmail.com`.
- **UI «О программе» сейчас нет** (в `ui_src` и `ui_flutter/lib` не найдено экрана/строки лицензии). GPL не требует экрана, но он полезен для source offer и notices. Добавить экран/строку в настройки с версией, лицензией, ссылкой на исходник и `THIRD_PARTY_NOTICES`. Тексты — в `app/i18n.py` и ARB (генерация `tools/build_flutter_l10n.py`), не вручную в Dart.
- Установщик: добавить `NOTICE` и `SOURCE-OFFER.md` в `DOC_FILES`/`omnistash.iss`; страницу лицензии Inno можно не включать, но ссылку на текст — да.

### 5.5. CONTRIBUTING, вклады и CLA

- Переписать раздел «Лицензия вашего вклада» (черновик §9.3).
- Ввести **DCO** (`Signed-off-by`) как минимум; при сохранении коммерческой лицензии — **CLA** с явным правом релицензирования (включая GPL и коммерческие условия) и patent grant.
- Проверить все вклады: `git shortlog -sne --all` в этом checkout показывает только `vilminessa` (288 коммитов). Но GitHub PR/другие ветки/форки нужно проверить отдельно; этот клон не доказывает отсутствие чужих вкладов.
- Если чужие вклады есть: получить письменное разрешение (issue/email) или подтвердить, что текущий грант CONTRIBUTING покрывает GPL. Текущая формулировка («на любых других условиях, включая коммерческие») **вероятно** покрывает, но это юридический вопрос, не инженерный.
- Сохранять copyright notices контрибьюторов в GPL-версии.

### 5.6. THIRD_PARTY_NOTICES и legal pack

- `THIRD_PARTY_NOTICES.md`: заменить «Проект и его файлы» с PolyForm на GPL; добавить GPL-3.0 в состав; добавить строки Flutter engine/Dart/Choreia/crypto/libmpv (если поставляется); сохранить ffmpeg/zeroconf/wormhole как «не поставляется».
- `licenses/manifest.json`: добавить тексты Flutter/Dart/Choreia/crypto (или сослаться на `NOTICES` Flutter), libmpv (если поставляется); сохранить пины sha256.
- `tools/build_legal_pack.py`:
  - `CANONICAL_FILE` → `docs/GPL-3.0.txt`; `CANONICAL_SHA256` → новый пин; `CANONICAL_SPDX` → `GPL-3.0-or-later`; `LICENSE_URL` → `https://www.gnu.org/licenses/gpl-3.0.html`.
  - `STATEMENTS["LICENSE"]` → маркеры GPL-3.0 (например, «GNU GENERAL PUBLIC LICENSE», «Version 3», «29 June 2007»).
  - `PACK_FILES` → добавить `NOTICE` и `SOURCE-OFFER.md`.
  - `NOTICES_ASSERTIONS` → заменить `POLYFORM-NONCOMMERCIAL-1.0.0.txt` на `GPL-3.0.txt`; сохранить `GPL` (для ffmpeg) и `LGPL` (zeroconf).
  - `STATEMENTS["README.md"]` → `GPL-3.0-or-later` вместо `PolyForm Noncommercial`.
  - `manifest()` → поле `requiredNotice` заменить на `copyright`/`notice`.
- `tests/test_release_pack.py`: обновить assertions `spdx` и `requiredNotice`; добавить проверку, что `LICENSE` = GPL и что PolyForm не упоминается как текущая лицензия в пакете.
- `ui_flutter/README.md` содержит старые цифры юр-пака в записях прогонов («35 файлов, 28 текстов, 22 компонента»); текущая сводка - вывод `python tools/build_legal_pack.py --check` (на 12.12: 76 файлов, 67 текстов, 33 компонента), старые записи помечены как мерки своего времени.

### 5.7. Упаковка exe, окна и установщика

- `Omnistash.spec`: `datas += [("licenses", "licenses")]` уже есть; добавить `LICENSE`, `NOTICE`, `SOURCE-OFFER.md` (или файл с source offer) в `datas`, чтобы копия exe, переданная мимо релиза, несла их с собой.
- `ui_flutter`: добавить `LICENSE`/`NOTICE` в assets (или в `data/` рядом с окном), чтобы копия `omnistash_ui.exe` мимо установщика несла текст; Flutter сам генерирует `NOTICES` для Dart-пакетов — проверить, что Choreia, crypto и Flutter engine в него попали.
- `tools/build_installer.py`: `DOC_FILES` → добавить `NOTICE`, `SOURCE-OFFER.md`; `LEGAL_ZIP` остаётся; перегенерировать `installer/omnistash.iss` (`--iss`) и прогнать `--check`.
- `tools/check_exe_contents.py`: требовать новые файлы по TOC.
- `.github/workflows/release.yml` и `beta.yml`: обновить комментарии и текст релизных notes (сейчас там «условие Notices PolyForm»); добавить проверку, что source offer указывает на существующий тег.
- `installer/omnistash.iss` не редактировать вручную: он генерируется из `tools/build_installer.py`.

### 5.8. Source offer для бинарников

GPLv3 §6 требует передавать Corresponding Source вместе с object code или предлагать его. Практическая схема:

1. **Публиковать каждый GPL-релиз тегом** (`vX.Y.Z`), в котором лежит весь исходник, включая `Omnistash.spec`, `requirements.txt`/lock, `ui_flutter/pubspec.lock`, `tools/`, `installer/`, `gateway/`, `docs/`.
2. В релизных notes и в `SOURCE-OFFER.md` дать ссылку на тег и инструкцию сборки.
3. Использовать §6(d)(4) GPLv3: exe предлагается с GitHub-релиза, исходник — с того же места (GitHub), по тому же адресу, без дополнительной платы.
4. Для состава exe приложить **SBOM/source manifest**: точные версии Python, OpenSSL, пакетов pip, Flutter SDK, Choreia-коммита, libmpv (если есть) и ссылки на их исходники. `licenses/manifest.json` уже даёт часть версий; расширить до полного SBOM.
5. Если получатель просит source не через GitHub — иметь **written offer** (email) или source bundle.
6. Для `libmpv-2.dll` (LGPL) отдельно приложить исходник libmpv и скрипты сборки; для Choreia — пин коммита и ссылку; для Flutter engine/Dart — версию и upstream-ссылку.
7. Установщик и portable ZIP должны содержать `SOURCE-OFFER.md` и `NOTICE`; один и тот же source offer действует для всех бинарей релиза.

### 5.9. CI и проверки

| Проверка | Что делает |
|---|---|
| `python tools/build_legal_pack.py --check` | GPL-текст, notices, новые файлы, пины |
| `python tools/check_exe_contents.py` | LICENSE/NOTICE/SOURCE-OFFER внутри exe |
| `python tools/build_installer.py --check` | `.iss` совпадает с манифестом |
| `python tools/run_tests.py` | весь Python-набор, включая `test_release_pack` |
| `reuse lint` (или свой скрипт) | SPDX-заголовки для собственных файлов |
| license allow-list | новая зависимость не GPL-2.0-only/несовместимая |
| `flutter analyze`, `flutter test` | окно не сломано |
| проверка source offer | тег существует, ссылка не 404 |

### 5.10. Коммуникация и релиз

- Обновить `README`, `docs/LEGAL_FAQ.md`, `docs/ACCEPTABLE_USE.md` footer, `docs/SERVER-CLIENT.md` (фраза «нельзя GPL/AGPL-зависимости»), `docs/FLUTTER-TRANSITION.md` (таблица лицензий), `docs/DESIGN-UI.md`, `docs/STATUS.md`, `docs/TEST-SCENARIOS.md`, `app/ffmpeg_installer.py` (комментарий про PolyForm), `CONTRIBUTING.md`, `THIRD_PARTY_NOTICES.md`.
- `docs/LEGAL-REVIEW.md` — это review эпохи PolyForm. Либо пометить его шапкой «historical; current license is GPL-3.0», либо перенести в `docs/archive/LEGAL-REVIEW-polyform.md` и написать новый review.
- Не переписывать историю git и не удалять старые теги: старые релизы остаются PolyForm.
- Объявить переход в release notes; объяснить, что GPL-версия бесплатна для коммерческого использования при соблюдении GPL, а коммерческая лицензия — опция.

---

## 6. Судьба текущей модели

### 6.1. Можно ли сохранить двойное/коммерческое лицензирование

**Да.** GPL не запрещает правообладателю продавать коммерческие лицензии: так делают Qt, MySQL, Ghostscript и другие. Но есть границы:

- GPL-версия должна оставаться полноценной GPL: нельзя говорить «коммерческое использование только по коммерческой лицензии» — это дополнительное ограничение (GPLv3 §10).
- Коммерческая лицензия должна быть **опцией**, а не условием использования GPL-кода.
- Коммерческая лицензия может давать то, чего нет в GPL: поддержку, гарантию, indemnity, право включать код в proprietary-продукт, иные условия.
- Если проект принимает GPL-вклады без CLA, правообладатель **не сможет** включить их в proprietary-версию. Для сохранения двойной модели нужен CLA.
- Старые коммерческие лицензии и PolyForm-релизы остаются в силе; новый GPL-релиз их не отменяет.
- Ценность коммерческой лицензии падает: компания может использовать GPL-версию бесплатно, если соблюдает GPL. Это нужно честно сказать в README.

### 6.2. Что будет с уже полученными вкладами

- Контрибьютор сохраняет copyright на свой вклад; проект получает лицензию, а не собственность.
- На момент анализа `CONTRIBUTING.md` давал автору «бессрочную, всемирную, безвозмездную лицензию на ваш вклад: использовать, изменять, включать в проект и распространять его — на условиях PolyForm Noncommercial 1.0.0 и на любых других условиях, включая коммерческие». Сейчас он переписан: вклад входит в проект под GPL-3.0-or-later, а автор получает CLA-подобный грант (включая коммерческие условия) и DCO/`Signed-off-by`. Если прежний грант покрывает GPL, проект может распространять комбинированную работу под GPL - это **нужно подтвердить юристу**.
- Если грант не покрывает GPL, нужны письменные разрешения всех контрибьюторов (или удаление их кода, что в истории git невозможно без переписывания).
- В этом checkout `git shortlog -sne --all` показывает только `vilminessa`; внешних коммитов нет. Это снимает вопрос **для этого клона**, но не доказывает отсутствие PR/форков на GitHub.
- GPLv3 §5 требует сохранять notices и даты изменений; имена контрибьюторов в copyright-строках остаются.

### 6.3. Нужен ли CLA или разрешение всех контрибьюторов

| Цель | Механизм |
|---|---|
| Только GPL, без proprietary-версии | DCO + inbound=outbound GPL; разрешения нужны только если текущий грант не покрывает GPL |
| GPL + коммерческая/proprietary-версия | **CLA** с правом релицензирования, patent grant и сохранением copyright у автора |
| Максимальная простота | DCO; но тогда двойное лицензирование вкладов невозможно |

**Рекомендация:** если коммерческая лицензия сохраняется — CLA; если нет — DCO. В обоих случаях сначала аудит существующих вкладов.

### 6.4. Что происходит с PolyForm-текстами в репозитории

- `LICENSE` в новой ветке/релизе становится GPL-3.0; PolyForm-текст остаётся в истории git и в старых тегах.
- `docs/POLYFORM-NONCOMMERCIAL-1.0.0.txt` сохранить как исторический якорь; можно перенести в `docs/archive/` с пометкой.
- `tools/build_legal_pack.py` больше не должен использовать PolyForm-текст для текущего пакета; старый пин можно оставить в историческом документе.
- README/FAQ должны объяснять: старые версии — PolyForm, новые — GPL; получатель старой копии не обязан переходить на GPL.
- Не удалять PolyForm из старых релизов и не пытаться «отозвать» уже выданные права.

### 6.5. Что происходит с уже выданными лицензиями

- PolyForm-лицензии на старые копии **не отзываются**.
- Коммерческие лицензии, выданные ранее, действуют по своим договорам; их нужно проверить на конфликт с GPL-версией.
- Новый GPL-релиз — это отдельная лицензия на новую версию; он не «превращает» старые копии в GPL.
- Если один и тот же код предлагается под GPL и PolyForm, получатель может выбрать GPL; PolyForm не может ограничить GPL-права получателя GPL-копии.

---

## 7. Риски и альтернативы

### 7.1. GPL-3.0

**Плюсы:** OSI open source; сильный copyleft; совместим со всеми текущими зависимостями; сохраняет возможность коммерческой лицензии; закрывает proprietary-форки; понятен компаниям.

**Минусы:** любой, кто распространяет форк, должен открыть исходник; компании, которые не хотят открывать свои изменения, будут покупать коммерческую лицензию или не использовать проект; GPLv3 добавляет patent/anti-tivoization/termination-условия; для mesh-участников, которые не распространяют, а запускают, GPL не требует source offer (в отличие от AGPL).

### 7.2. AGPL-3.0

**Плюсы:** закрывает «SaaS-лазейку»: если кто-то поднимает изменённый `--serve`/relay как сетевой сервис, он должен предложить исходник пользователям; сильнее защищает mesh/relay-код.

**Минусы:** §13 распространяется на сетевых пользователей; для mesh-пиров это может быть обременительно; компании избегают AGPL; коммерческая лицензия сложнее; для десктопного приложения, которое и так распространяется бинарником, выигрыш меньше.

**Когда выбирать:** если основной продукт — hosted relay/SaaS или если цель — не дать закрытому сервису использовать код.

### 7.3. MPL-2.0

**Плюсы:** OSI open source; file-level copyleft; можно комбинировать с proprietary-кодом; GPL-совместим через §3.3; бизнес-дружелюбен; проще для корпоративных вкладов.

**Минусы:** не заставляет открывать новые файлы; proprietary-форк возможен; коммерческая лицензия теряет смысл (компании могут использовать MPL-часть бесплатно); mesh/relay-изменения в новых файлах останутся закрытыми.

**Когда выбирать:** если приоритет — adoption и корпоративные вклады, а не copyleft.

### 7.4. Apache-2.0

**Плюсы:** максимальный adoption; patent grant; удобен для компаний; OSI open source; GPLv3-совместим.

**Минусы:** нет copyleft; любой может сделать proprietary-форк; коммерческая лицензия почти обесценена; проект не получит обратно изменения.

**Когда выбирать:** если цель — экосистема/стандарт и не важна коммерческая эксклюзивность.

### 7.5. Остаться на PolyForm

**Плюсы:** сохраняет текущую коммерческую модель; не нужны source offer/CLA/перелицензирование; юридический пакет уже готов.

**Минусы:** не OSI open source; несовместим с GPL/AGPL-кодом; ограничивает вклады и экосистему; некоторые площадки/компании не используют source-available; «open source» в README будет неточным.

**Когда выбирать:** если коммерческая эксклюзивность важнее открытости и вкладов.

### 7.6. Сравнение

| Критерий | GPL-3.0 | AGPL-3.0 | MPL-2.0 | Apache-2.0 | PolyForm |
|---|---|---|---|---|---|
| OSI open source | да | да | да | да | нет |
| Copyleft | сильный | сильный + сеть | file-level | нет | нет |
| Закрытый форк | нет | нет | возможен | возможен | возможен |
| Коммерческая лицензия | совместима | совместима, сложнее | почти не нужна | не нужна | основа модели |
| Mesh/relay-изменения | при распространении | при сети | только MPL-файлы | нет | нет |
| Adoption | средний | низкий | высокий | высокий | низкий |
| Сложность перехода | средняя | средняя | низкая | низкая | нулевая |

### 7.7. Рекомендация

**GPL-3.0-or-later с опциональной коммерческой лицензией и CLA** — лучший баланс для этого проекта:

- десктопное приложение распространяется бинарником, поэтому GPL copyleft работает по назначению;
- mesh и `--serve` остаются в GPL-поле; если появится hosted-сервис, можно пересмотреть в пользу AGPL;
- коммерческая лицензия сохраняется как опция, но перестаёт быть «единственным способом легального использования»;
- текущие зависимости совместимы именно с GPLv3;
- MPL/Apache разумны, если автор решит, что adoption важнее copyleft; PolyForm разумен, если коммерческая эксклюзивность важнее всего.

**Не юридическая консультация:** рекомендация инженерная; финальный выбор и тексты должны пройти юриста, особенно AUP, CLA и source offer.

---

## 8. Открытые вопросы

1. `GPL-3.0-only` или `GPL-3.0-or-later`?
2. Есть ли внешние вклады вне этого клона (GitHub PR, другие ветки, форки)? Покрывает ли текущий грант CONTRIBUTING GPL?
3. Сохраняется ли коммерческая лицензия? Если да — CLA или отдельное соглашение?
4. Кто подписывает CLA и как хранятся подписи?
5. Входит ли `libmpv-2.dll` в текущий/будущий релиз? Кто собирает и как обеспечивается LGPL-замена?
6. Достаточно ли Flutter `NOTICES` для Dart/Flutter/Choreia или нужен отдельный legal pack?
7. Какой source offer: GitHub-тег (§6(d)(4)), written offer или source bundle?
8. Достаточно ли SBOM из `licenses/manifest.json` или нужен полный SPDX/CycloneDX?
9. Не является ли `ACCEPTABLE_USE.md` дополнительным ограничением по GPLv3 §10?
10. Что делать с `docs/LEGAL-REVIEW.md`: архивировать или переписать?
11. Нужен ли AGPL из-за `--serve`/relay? Решить до выбора текста.
12. Как маркировать старые PolyForm-релизы и коммерческие лицензии?
13. Нужна ли отдельная лицензия на документацию (`docs/**`) или она входит в GPL-работу?
14. Как быть с `youtube`-функциональностью и ToS — это не решается лицензией, но переход не должен создавать ложного впечатления «GPL легализует скачивание».

### Резолюции 11.12.2026

1. **Решено:** `GPL-3.0-or-later`.
2. **Частично:** в этом клоне чужих вкладов нет (один автор); GitHub PR/форки вне клона не проверены - открыто.
3. **Открыто:** сохраняется ли коммерческая лицензия; для неё нужен CLA.
4. **Открыто:** кто подписывает CLA и где хранятся подписи.
5. **Решено для поставки:** `libmpv-2.dll` поставляется; тексты LGPL/FFmpeg/mpv и copyright - в `licenses/libmpv/`, source offer для него и MSYS2-замыкания - в `SOURCE-OFFER.md` (written offer), замена DLL описана. Закрыто 12.12.
6. **Частично:** `NOTICES` Flutter плюс собственные ассеты окна (`licenses.dart`) и юр-пак; отдельный legal pack окна не нужен.
7. **Решено:** §6(d) - исходник по тегу релиза, `SOURCE-OFFER.md`.
8. **Частично:** `SOURCE-MANIFEST.json` собирается `tools/build_source_manifest.py`; полный SPDX/CycloneDX не делался.
9. **Открыто:** юридическая проверка AUP на GPLv3 §10; гейты не ослаблять.
10. **Решено:** `LEGAL-REVIEW.md` помечен historical, не переносился.
11. **Решено:** GPL-3.0; AGPL - только если появится hosted relay/SaaS.
12. **Решено:** README/FAQ/STATUS говорят, что старые релизы остаются PolyForm.
13. **Решено:** документация входит в GPL-работу, отдельная лицензия не нужна.
14. **Не лицензионный вопрос:** остаётся на уровне текстов README/AUP.

---

## 9. Черновики формулировок (частично применены)

> Базовые формулировки применены 11.12.2026; остальное — предложения,
> которые нельзя вставлять в файлы без юридической проверки.

### 9.1. `NOTICE` / заголовок лицензии

`LICENSE` должен остаться точным текстом GPL-3.0. Заголовок с copyright и контактом — отдельный `NOTICE`:

```text
Omnistash
Copyright (C) 2026 vilminessa

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.

Commercial licensing (optional, for terms different from the GPL):
vilminessa@gmail.com

Source code: https://github.com/vilminessa/Omnistash
```

### 9.2. README-абзац

```markdown
### Лицензия

Omnistash распространяется по **GNU General Public License v3.0 или
более поздней версии** (GPL-3.0-or-later). Это свободная лицензия:
программу можно использовать, изучать, менять и распространять, в том
числе коммерчески, при условии, что производные работы
распространяются под той же лицензией и получатель получает исходный
код. Исходники: https://github.com/vilminessa/Omnistash.

Если вам нужны условия, отличные от GPL (поддержка, гарантия,
распространение в составе закрытого продукта), автор предлагает
отдельную коммерческую лицензию: vilminessa@gmail.com. Она
**дополняет** GPL, а не заменяет её: GPL-версия остаётся свободной,
включая коммерческое использование по GPL.

Старые релизы (до перехода) распространялись по PolyForm
Noncommercial 1.0.0; их получатели сохраняют права по той лицензии.
```

### 9.3. CONTRIBUTING-абзац

Вариант A (только GPL, DCO):

```markdown
## Лицензия вашего вклада

Проект распространяется по GPL-3.0-or-later. Отправляя pull request,
вы соглашаетесь, что ваш вклад лицензируется на условиях
GPL-3.0-or-later. Подписывая коммит (`Signed-off-by: Имя <email>`), вы
подтверждаете Developer Certificate of Origin 1.1: у вас есть право
передать этот код, и он не нарушает чужие права.
```

Вариант B (GPL + коммерческая лицензия, CLA-подобный грант):

```markdown
## Лицензия вашего вклада

Проект распространяется по GPL-3.0-or-later, и автор также предлагает
коммерческие лицензии. Отправляя pull request, вы подтверждаете, что
обладаете правами на вклад, и предоставляете автору проекта
(vilminessa) бессрочную, всемирную, безвозмездную, неисключительную
лицензию с правом сублицензирования: использовать, изменять,
распространять вклад на условиях GPL-3.0-or-later и на любых других
условиях, включая коммерческие. Вы сохраняете copyright на вклад;
ваши copyright notices сохраняются в проекте. Вы также подтверждаете
DCO 1.1 (`Signed-off-by`).
```

### 9.4. `SOURCE-OFFER.md`

```text
Omnistash Corresponding Source

Release: <tag / version>
Repository: https://github.com/vilminessa/Omnistash
Source of this release: https://github.com/vilminessa/Omnistash/tree/<tag>

This release is distributed under GPL-3.0-or-later. The Corresponding
Source for the binaries in this release is the source tree at the tag
above, including the build scripts (Omnistash.spec, tools/,
installer/, ui_flutter/, gateway/) and the dependency manifests
(requirements.txt, ui_flutter/pubspec.lock, licenses/manifest.json).

Third-party components and their source locations are listed in
THIRD_PARTY_NOTICES.md and the SBOM at <path>.

If you received a binary without this offer, or you need a copy of the
source on another medium, contact vilminessa@gmail.com.
```

### 9.5. UI «О программе»

Русский:

```text
Omnistash <version>
© 2026 vilminessa
Лицензия: GPL-3.0-or-later
Исходный код: github.com/vilminessa/Omnistash
Сторонние компоненты: THIRD_PARTY_NOTICES.md
```

English:

```text
Omnistash <version>
© 2026 vilminessa
License: GPL-3.0-or-later
Source: github.com/vilminessa/Omnistash
Third-party notices: THIRD_PARTY_NOTICES.md
```

---

## 10. Что проверено и источники

- `LICENSE`, `docs/POLYFORM-NONCOMMERCIAL-1.0.0.txt`, `CONTRIBUTING.md`, `README.md`, `THIRD_PARTY_NOTICES.md`, `licenses/manifest.json` и тексты `licenses/**`.
- `docs/LEGAL-REVIEW.md` §2, §5.1-5.2, §6; `docs/LEGAL_FAQ.md`; `docs/ACCEPTABLE_USE.md`; `docs/SERVER-CLIENT.md`; `docs/FLUTTER-TRANSITION.md`.
- `tools/build_legal_pack.py`, `tools/build_installer.py`, `Omnistash.spec`, `installer/omnistash.iss`, `.github/workflows/release.yml`, `.github/workflows/beta.yml`, `tests/test_release_pack.py`.
- `ui_flutter/pubspec.yaml`, `ui_flutter/pubspec.lock`, `ui_flutter/choreia_pin.json`, лицензия Choreia (MIT, Copyright (c) 2026 Choreia authors).
- `git shortlog -sne --all`: 288 коммитов, один автор — `vilminessa <vilminessa@gmail.com>`.
- FSF: PSF-2.0 GPL-совместима; Apache-2.0 совместим с GPLv3; MPL-2.0 совместим через §3.3; LGPL-2.1 §3 допускает GPLv2+.

**Ещё раз:** это не юридическая консультация. Перед выпуском GPL-релиза нужны проверка юриста, аудит вкладов и решение по CLA/коммерческой лицензии.
