---
title: TAGS
tags: [status/current]
updated: 2026-12-13
aliases: [Теги, Tags]
---

# Теги vault

Таксономия тегов для frontmatter заметок этого vault. Теги пишутся вложенными путями и только из этого списка; новый тег сначала добавляется сюда, иначе поиск по тегам расползается.

Форма записи в заметке:

```yaml
---
tags: [area/architecture, kind/design, status/current]
---
```

## status/ - актуальность

- `status/current` - документ описывает текущее состояние и поддерживается.
- `status/historical` - снимок прошлого: не переписывается, дата и числа относятся к моменту записи.

## area/ - область

- `area/product` - статус, дорожная карта, продуктовая страница.
- `area/plans` - планы, переходы, журналы прогонов.
- `area/architecture` - сервер, клиент, mesh-обмен, реестры тестов.
- `area/ui` - дизайн интерфейса, движение, иконки.
- `area/legal` - лицензии, правила использования, юр-аудит.
- `area/adapters` - адаптеры площадок.
- `area/audit` - аудит, ревью, оптимизации, журналы работ.
- `area/archive` - архивные заметки (`docs/archive/*`).

## kind/ - тип документа

- `kind/design` - спецификация или дизайн-документ.
- `kind/report` - отчёт, ревью, аудит.
- `kind/plan` - план или журнал прогона.
- `kind/legal` - правовой документ или текст лицензии.
- `kind/adapter` - заметка об адаптере площадки.
- `kind/log` - журнал работ и летопись.
- `kind/note` - заметка-пояснение.
- `kind/reference` - справочник: API, тесты, адаптеры, релиз-процесс.
- `kind/snapshot` - снимок канона; только вместе с `status/historical`.

## platform/ - площадка

- `platform/<id>` - id записи реестра `app/platforms.py` (`youtube`, `vk`,
  `hitomi`, `hentaichan`, `pixiv`, `kemono`, `adult-site`, `x`, `instagram`).
  Ставится только на заметке адаптера и только id реестра - никогда публичное
  имя площадки.

## Правила

- У заметки один `status/` и один `kind/`; `area/` - по одной на область.
- MOC-заметки несут `area/<область>` и **не ставят `kind/`** (это карта
  области, а не документ); исключение - MOC-Archive: у него только `status/historical`.
- INDEX и TAGS - только `status/current`.
- Архивные заметки - `status/historical` плюс `area/audit`, `area/plans` или
  `area/archive` по содержанию.
- Тег не дублирует папку: `docs/adapters/*` получают `area/adapters`;
  `platform/<id>` называет площадку по реестру, а не папку.
