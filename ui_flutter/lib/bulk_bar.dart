/// Панель мультивыбора и диалоги операций (W2, шаг 4).
///
/// Канон: `sel-bar` из ui_src/index.html:173-201 (`role="toolbar"`,
/// `aria-label="Действия над выбранными"`, счётчик «Выбрано: N» с
/// `aria-live`, селект хранилища, ряд целей с разрушительной `.danger`),
/// диалог «Пометить…» (app.js:1370-1450, право `mark` -> `save_fields`),
/// диалог «Операции…» (app.js:1590-1759: теги и рейтинг под `mark`,
/// папка под `sources`, разрушительная цель `bulk_remove_rows` под
/// `sources` только после подтверждения диалога, называющего N - §3.7) и
/// разрушительный диалог по механизму `legalDialog` (app.js:1711-1732:
/// галка подтверждения, «Принять» до галки неактивна, вход - «Отклонить»
/// по §3.8). Проводки целей - те же формы, что `app/gui.py`
/// (bulk_download/bulk_tags/bulk_rating/bulk_collection/bulk_remove_rows/
/// save_fields/collections_list); сводки - строки канона из app.js, сверяемые
/// `tools/check_flutter_mirror.py` (тексты не выдумываются на клиенте).
///
/// Права подписываются до вызова (тот же `fetchAccess`+`applyAccess`: браузер
/// гасит цели без права, Flutter называет отказ текстом i18n `http.scope` на
/// шаге цели - расхождение формы названо в `access.dart`). «Операции…»
/// смешивает права (`mark` + `sources`): цели внутри диалога подписываются
/// отдельно - тот же канон (комментарий index.html:190-191), полоса не гасит
/// диалог целиком.
///
/// Гейт 18+ массовых операций (`adult_confirm` из app/gui.py: _bulk_adult)
/// назван волной W3: диалог «мне есть 18» не построен, повтор без
/// подтверждения бэкенд отвергнет - отказ показан текстом сервера.
///
/// «Перенести…» открывает `MigrateDialog` (`migrate_dialog.dart`, W6) с
/// выбранными строками - тот же диалог, что у кнопки toolbar экрана; без
/// выделения отказ называется текстом канона `kDiskNoSelection`.
///
/// «В коллекцию…» (index.html:180-181, право sources) открывает диалог
/// выбора папки: список `collections_list` под read и поле «номер или новое
/// имя» - тот же порядок, что prompt канона `collectAdd` (app.js:2908-2942):
/// номер берёт существующую папку, иное имя создаёт новую, затем
/// `collection_edit {id, add}`. Отказ без выделения назван текстом канона
/// («Сначала выделите строки»), а не молчанием.
///
/// Папочные цели канона («Убрать из папки», «Переименовать…», «Удалить
/// папку») в каноне скрыты для выбора пула (hidden до scope коллекции) -
/// в панели выделения их нет; панель папки (`CollectionBar`,
/// library_tree.dart) держит все три (remove/rename/delete), поэтому
/// `kToolbarTargetsNotBuilt` пуст.
///
/// `BulkDialog` работает и с папкой-целью: без выбора строк цели посылаются
/// с `collection_id` (канон `bulkTarget` app.js:1504-1511), а цели, которым
/// нужен явный список id (добавление/снятие связей), получают его из
/// открытой папки.
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'theme.dart';
import 'video_card.dart';
import 'i18n.dart';

/// Подписи панели и диалогов - канонные строки (их сверяет страж против
/// ui_src/app.js и ui_src/index.html; клиент не выдумывает слова).
const String kSelCountPrefix = 'Выбрано: ';
const String kToolbarAria = 'Действия над выбранными';
const String kStorageLabel = 'Хранилище:';
const String kMarkLabel = 'Пометить…';
const String kBulkLabel = 'Операции…';
const String kCollectLabel = 'В коллекцию…';
const String kDownloadLabel = 'Скачать';
const String kClearLabel = 'Снять выбор';
/// Подпись цели переноса - та же строка канона, что `kMigrateToolbarLabel`
/// (migrate_dialog.dart). Строка повторена здесь потому, что список и карта
/// целей панели собираются из констант этого файла (страж разворачивает
/// только локальные имена), а обе константы сверяются с каноном.
const String kMoveLabel = 'Перенести…';
const String kCancelLabel = 'Отмена';
const String kCloseLabel = 'Закрыть';
const String kApplyLabel = 'Применить';
const String kResetLabel = 'сбросить';
const String kUnmarkLabel = 'снять отметку';
const String kFolderAddLabel = 'в папку';
const String kFolderRemoveLabel = 'из папки';
const String kTagsAddLabel = 'Теги добавить';
const String kTagsRemoveLabel = 'Теги убрать';
const String kRatingLabel = 'Рейтинг';
const String kFolderLabel = 'Папка';
const String kTagsLabel = 'Теги';
const String kNotesLabel = 'Заметка';
const String kWatchedLabel = 'просмотрено';
const String kTagsAddPlaceholder = 'через запятую, несколько';
const String kTagsRemovePlaceholder = 'теги, которые надо снять';
const String kTagsPlaceholder = 'через запятую';

/// Заголовки диалога пометок канона: «Пометить: 1 строку» / «N строк»
/// (особая форма app.js:1375-1376) и «Операции: N строка/строки/строк»
/// (плюрализация app.js:1473-1476).
const String kMarkPrefix = 'Пометить: ';
const String kBulkPrefix = 'Операции: ';
const List<String> kRowPlural = <String>['строка', 'строки', 'строк'];

/// Плюрализация канона `plural` (app.js:929-937): 1 запись / 2 записи /
/// 5 записей, 11..14 по mod 100 - третья форма.
String pluralRu(int n, List<String> forms) {
  final int mod100 = n % 100;
  final int mod10 = n % 10;
  if (mod100 >= 11 && mod100 <= 14) return forms[2];
  if (mod10 == 1) return forms[0];
  if (mod10 >= 2 && mod10 <= 4) return forms[1];
  return forms[2];
}

String pluralRows(int n) => '$n ${pluralRu(n, kRowPlural)}';

/// Заголовок диалога пометок - канонная особая форма («1 строку»).
String markTitleFor(int n) => '${_L10n.bulkBarMarkPrefix}$n${n == 1 ? ' строку' : ' строк'}';

/// Подпись группы в диалоге операций: выбор - «N строка/строки/строк»
/// (`pluralRows`), папка целиком - «папка «имя»» (канон `bulkLabel`
/// app.js:1513-1521: выделение сильнее контекста, иначе открытая папка).
const String kFolderTargetPrefix = 'папка «';
const String kFolderTargetSuffix = '»';

String bulkLabelFor(int n) => pluralRows(n);

String bulkTitleFor(int n) => '${_L10n.bulkBarBulkPrefix}${bulkLabelFor(n)}';

String bulkFolderTitleFor(String name) =>
    '${_L10n.bulkBarBulkPrefix}${_L10n.bulkBarFolderTargetPrefix}$name$kFolderTargetSuffix';

/// Сводки канона (app.js): пропуск с причинами из бэка (`skipNote:1538`),
/// «строк в индексе нет» (`goneNote:1547`), ответ выкачки («В очередь: N из
/// M», downloadSelection app.js:1574), пометок («Помечено строк: N»,
/// app.js:1447), сводка apply по целям («Теги: ...», «Рейтинг N: ...»,
/// app.js:1654-1657, строки соединяются « · » - app.js:1663), папки
/// («В папку «имя»: x из y», app.js:1676), удаления («Убраны строки из
/// индекса: x из y (файлы на диске не тронуты)» - app.js:1726-1727).
const String kQueuedPrefix = 'В очередь: ';
const String kSkipPrefix = ' · пропущено: ';
const String kSkipJoin = ', ';
const String kGonePrefix = ' · строк в индексе нет: ';
const String kSummaryJoin = ' · ';
const String kTagsLine = 'Теги: ';
const String kRatingLine = 'Рейтинг ';
const String kMarkedPrefix = 'Помечено строк: ';
const String kCollectAddPrefix = 'В папку «';
const String kCollectRemovePrefix = 'Из папки «';
const String kCollectSuffix = '»: ';
const String kFromPrefix = ' из ';
const String kRemoveSuccessPrefix = 'Убраны строки из индекса: ';
const String kFilesKeptNote = ' (файлы на диске не тронуты)';
const String kDeleteCancelled = 'Удаление отменено';
const String kNothingFilled = 'Ничего не заполнено';
const String kNoFoldersOption = 'папок пока нет';
/// Папка-цель, а список её строк не пришёл (отказ list_videos): цель связи
/// не отправляется, причина названа.
const String kFolderIdsUnread =
    'строки папки не прочитаны - цель не отправлена';
const String kNoStorageText = 'Не выбрано хранилище - добавьте папку в настройках';
const String kNoSelectionText = 'Сначала выберите строки или откройте папку';
/// Канон после отказа «Скачать» без хранилища идёт `switchTab("settings")`
/// (app.js:1566). Вкладка «Настройки» построена (tabs.dart: SettingsHome),
/// но LibraryHome не получает обратного вызова перехода - подпись называет
/// вкладку, а не заглушку. Имя константы держится ради ссылок
/// library_view.dart.
const String kNoSettingsJump = 'откройте вкладку «Настройки»';
/// Гейт 18+ массовых операций: диалог «мне есть 18» (askAdult app.js:1483)
/// не построен - волна W3 вместе с юр-гейтами; бэкенд без подтверждения
/// повтор отвергнет, отказ показан текстом сервера (`adult_confirm`).
const String kAdultGateNotBuilt =
    'диалог 18+ не построен: волна W3 (гейт adult/legal вместе с юр-пунктами) '
    '- бэкенд без подтверждения повтор отвергнет';

/// Подсказки диалогов - канонные тексты (app.js:1391-1392 и 1612-1618).
const String kMarkHint =
    'Пустые поля не меняются: отмечается только то, что вы заполнили. '
    'По тегу ищется поиском в строке поиска.';
const String kBulkHint =
    'Теги - ваши локальные метки (по ним ищется поиск), теги площадки не '
    'меняются. «Из папки» снимает связи: строки видео остаются. «Скачать» '
    'не берёт строки, где файл уже на месте - они считаются пропуском и '
    'видны в сводке с причиной. Группа ограничена по размеру (страховка '
    'бэка: одна операция не должна переписывать всю библиотеку), слишком '
    'большую он откажет - разбейте на части. Кнопка удаления строк работает '
    'только после подтверждения диалога.';

/// Разрушительный диалог «Убрать строки из индекса» (app.js:1714-1720):
/// называет N группы, галка подтверждения, «Принять» до галки неактивна
/// (тот же `legal-accept disabled` index.html:624), вход - отказ (§3.8:
/// dialogExit по «-decline», app.js:4796-4799), Escape - отказ (браузер по
/// Escape кликает выход); без подтверждения бэк отказывает сам
/// («Нужно явное подтверждение удаления», app/gui.py bulk_remove_rows).
const String kRemoveConfirmTitle = 'Убрать строки из индекса';
const String kRemoveConfirmHead = 'Строки (';
const String kRemoveConfirmTail =
    ') уйдут из индекса: название, метаданные, пометки и связи с '
    'плейлистами/папками. ФАЙЛЫ НА ДИСКЕ НЕ удаляются - они остаются в '
    'хранилище, и переиндексация найдёт их заново.\n\nОтменить операцию '
    'можно только переиндексацией папок.';
const String kRemoveConfirmCheck = 'Я понимаю и подтверждаю';
const String kAcceptLabel = 'Принять';
const String kDeclineLabel = 'Отклонить';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get videoCardNoStoragesText => AppI18n.text((l10n) => l10n.uiVideoCardNoStoragesText, kNoStoragesText);
  static String get bulkBarMarkPrefix => AppI18n.text((l10n) => l10n.uiBulkBarMarkPrefix, kMarkPrefix);
  static String get bulkBarBulkPrefix => AppI18n.text((l10n) => l10n.uiBulkBarBulkPrefix, kBulkPrefix);
  static String get bulkBarFolderTargetPrefix => AppI18n.text((l10n) => l10n.uiBulkBarFolderTargetPrefix, kFolderTargetPrefix);
  static String get bulkBarGonePrefix => AppI18n.text((l10n) => l10n.uiBulkBarGonePrefix, kGonePrefix);
  static String get bulkBarSkipPrefix => AppI18n.text((l10n) => l10n.uiBulkBarSkipPrefix, kSkipPrefix);
  static String get bulkBarAdultGateNotBuilt => AppI18n.text((l10n) => l10n.uiBulkBarAdultGateNotBuilt, kAdultGateNotBuilt);
  static String get bulkBarSelCountPrefix => AppI18n.text((l10n) => l10n.uiBulkBarSelCountPrefix, kSelCountPrefix);
  static String get bulkBarMarkedPrefix => AppI18n.text((l10n) => l10n.uiBulkBarMarkedPrefix, kMarkedPrefix);
  static String get bulkBarFromPrefix => AppI18n.text((l10n) => l10n.uiBulkBarFromPrefix, kFromPrefix);
  static String get bulkBarTagsLine => AppI18n.text((l10n) => l10n.uiBulkBarTagsLine, kTagsLine);
  static String get bulkBarRatingLine => AppI18n.text((l10n) => l10n.uiBulkBarRatingLine, kRatingLine);
  static String get bulkBarRemoveSuccessPrefix => AppI18n.text((l10n) => l10n.uiBulkBarRemoveSuccessPrefix, kRemoveSuccessPrefix);
  static String get bulkBarFilesKeptNote => AppI18n.text((l10n) => l10n.uiBulkBarFilesKeptNote, kFilesKeptNote);
  static String get bulkBarRemoveConfirmHead => AppI18n.text((l10n) => l10n.uiBulkBarRemoveConfirmHead, kRemoveConfirmHead);
  static String get bulkBarRemoveConfirmTail => AppI18n.text((l10n) => l10n.uiBulkBarRemoveConfirmTail, kRemoveConfirmTail);
  static String get bulkBarToolbarAria => AppI18n.text((l10n) => l10n.uiBulkBarToolbarAria, kToolbarAria);
  static String get bulkBarStorageLabel => AppI18n.text((l10n) => l10n.uiBulkBarStorageLabel, kStorageLabel);
  static String get bulkBarMarkLabel => AppI18n.text((l10n) => l10n.uiBulkBarMarkLabel, kMarkLabel);
  static String get bulkBarBulkLabel => AppI18n.text((l10n) => l10n.uiBulkBarBulkLabel, kBulkLabel);
  static String get bulkBarCollectLabel => AppI18n.text((l10n) => l10n.uiBulkBarCollectLabel, kCollectLabel);
  static String get bulkBarDownloadLabel => AppI18n.text((l10n) => l10n.uiBulkBarDownloadLabel, kDownloadLabel);
  static String get bulkBarClearLabel => AppI18n.text((l10n) => l10n.uiBulkBarClearLabel, kClearLabel);
  static String get bulkBarMoveLabel => AppI18n.text((l10n) => l10n.uiBulkBarMoveLabel, kMoveLabel);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kCancelLabel);
  static String get bulkBarCloseLabel => AppI18n.text((l10n) => l10n.uiBulkBarCloseLabel, kCloseLabel);
  static String get bulkBarApplyLabel => AppI18n.text((l10n) => l10n.uiBulkBarApplyLabel, kApplyLabel);
  static String get bulkBarResetLabel => AppI18n.text((l10n) => l10n.uiBulkBarResetLabel, kResetLabel);
  static String get bulkBarUnmarkLabel => AppI18n.text((l10n) => l10n.uiBulkBarUnmarkLabel, kUnmarkLabel);
  static String get bulkBarFolderAddLabel => AppI18n.text((l10n) => l10n.uiBulkBarFolderAddLabel, kFolderAddLabel);
  static String get bulkBarFolderRemoveLabel => AppI18n.text((l10n) => l10n.uiBulkBarFolderRemoveLabel, kFolderRemoveLabel);
  static String get bulkBarTagsAddLabel => AppI18n.text((l10n) => l10n.uiBulkBarTagsAddLabel, kTagsAddLabel);
  static String get bulkBarTagsRemoveLabel => AppI18n.text((l10n) => l10n.uiBulkBarTagsRemoveLabel, kTagsRemoveLabel);
  static String get bulkBarRatingLabel => AppI18n.text((l10n) => l10n.uiBulkBarRatingLabel, kRatingLabel);
  static String get bulkBarFolderLabel => AppI18n.text((l10n) => l10n.uiBulkBarFolderLabel, kFolderLabel);
  static String get bulkBarTagsLabel => AppI18n.text((l10n) => l10n.uiBulkBarTagsLabel, kTagsLabel);
  static String get bulkBarNotesLabel => AppI18n.text((l10n) => l10n.uiBulkBarNotesLabel, kNotesLabel);
  static String get bulkBarWatchedLabel => AppI18n.text((l10n) => l10n.uiBulkBarWatchedLabel, kWatchedLabel);
  static String get bulkBarTagsAddPlaceholder => AppI18n.text((l10n) => l10n.uiBulkBarTagsAddPlaceholder, kTagsAddPlaceholder);
  static String get bulkBarTagsRemovePlaceholder => AppI18n.text((l10n) => l10n.uiBulkBarTagsRemovePlaceholder, kTagsRemovePlaceholder);
  static String get bulkBarTagsPlaceholder => AppI18n.text((l10n) => l10n.uiBulkBarTagsPlaceholder, kTagsPlaceholder);
  static String get bulkBarCollectAddPrefix => AppI18n.text((l10n) => l10n.uiBulkBarCollectAddPrefix, kCollectAddPrefix);
  static String get bulkBarCollectRemovePrefix => AppI18n.text((l10n) => l10n.uiBulkBarCollectRemovePrefix, kCollectRemovePrefix);
  static String get bulkBarDeleteCancelled => AppI18n.text((l10n) => l10n.uiBulkBarDeleteCancelled, kDeleteCancelled);
  static String get bulkBarNothingFilled => AppI18n.text((l10n) => l10n.uiBulkBarNothingFilled, kNothingFilled);
  static String get bulkBarNoFoldersOption => AppI18n.text((l10n) => l10n.uiBulkBarNoFoldersOption, kNoFoldersOption);
  static String get bulkBarFolderIdsUnread => AppI18n.text((l10n) => l10n.uiBulkBarFolderIdsUnread, kFolderIdsUnread);
  static String get bulkBarMarkHint => AppI18n.text((l10n) => l10n.uiBulkBarMarkHint, kMarkHint);
  static String get bulkBarBulkHint => AppI18n.text((l10n) => l10n.uiBulkBarBulkHint, kBulkHint);
  static String get bulkBarRemoveConfirmTitle => AppI18n.text((l10n) => l10n.uiBulkBarRemoveConfirmTitle, kRemoveConfirmTitle);
  static String get bulkBarRemoveConfirmCheck => AppI18n.text((l10n) => l10n.uiBulkBarRemoveConfirmCheck, kRemoveConfirmCheck);
  static String get bulkBarAcceptLabel => AppI18n.text((l10n) => l10n.uiBulkBarAcceptLabel, kAcceptLabel);
  static String get bulkBarDeclineLabel => AppI18n.text((l10n) => l10n.uiBulkBarDeclineLabel, kDeclineLabel);
}

/// Построенные цели панели в канонном порядке (`sel-bar` index.html:173-201:
/// «В коллекцию…», «Пометить…», «Перенести…», «Операции…», «Скачать», «Снять
/// выбор»; папочные цели скрыты каноном до области коллекции - они живут в
/// панели папки, `CollectionBar`). Право цели - тот же `data-need` канона;
/// «Операции…» права смешивает внутри диалога (`''` - полоса её не гасит,
/// канонный комментарий index.html:190-191).
const List<String> kToolbarBuilt =
    <String>[kCollectLabel, kMarkLabel, kMoveLabel, kBulkLabel, kDownloadLabel, kClearLabel];
const Map<String, String> kToolbarScopes = <String, String>{
  kCollectLabel: 'sources',
  kMarkLabel: 'mark',
  kMoveLabel: 'sources',
  kBulkLabel: '',
  kDownloadLabel: 'queue',
  kClearLabel: '',
};

/// Цели канона `sel-bar` без дома: подпись -> причина и волна (страж
/// сверяет, что каждая названа и указывает волну). Пусто - все цели канона
/// есть: папочные («Убрать из папки», «Переименовать…», «Удалить папку»)
/// живут в панели папки (`CollectionBar`, library_tree.dart), остальные -
/// кнопки этой полосы.
const Map<String, String> kToolbarTargetsNotBuilt = <String, String>{};

/// Ключи пометок канона `save_fields` (whitelist app/repo.py:976-995 -
/// локальные поля человека; статус, хранилище и метаданные площадки отсюда
/// менять нельзя). Страж сверяет список с whitelist бэкенда.
const List<String> kMarkFieldKeys = <String>['user_rating', 'user_tags', 'notes', 'watched'];

String goneNoteOf(Map<String, Object?> res) {
  final Object? gone = res['gone'];
  return gone is num && gone > 0 ? '${_L10n.bulkBarGonePrefix}${gone.toInt()}' : '';
}

/// Ряд рейтинга - канонные звёздные цели (`stars` app.js:1378-1386: пять
/// целей + сброс). Форма названа расхождением: `SegmentedButton` из пяти
/// целей с подписями 1..5 плюс отдельная цель `kResetLabel`; radiogroup
/// ложится на AT только с волной W3. Семантика цели - `Semantics(selected:)`
/// у сегментов (М3 так и делает), выбранное значение читается AT; повторный
/// тап по выбранной цели рейтинг не сбрасывает (канон: звёздный ряд
/// остаётся), сброс - только `kResetLabel`.
///
/// Выбор формы - факт прогонов тест-рендерера этого SDK: `DropdownButton`
/// раздувает commit `flutter_tester` до 8.1-9.3 GB даже статично,
/// `ToggleButtons` с тапом и перестройкой - 8.35 GB, `Radio`-ряд - 7.8-8.4 GB,
/// `DropdownMenu` с выбором - 9.0 GB; `SegmentedButton` с перестройкой по
/// selection - 660 MB в том же `DialogScaffold` (факт probe'ов шага 4).
Widget ratingRow(BuildContext context, DialogTrap trap, int? rating,
    void Function(int? value) onChange) {
  return Wrap(
    spacing: kMetrics.s2,
    crossAxisAlignment: WrapCrossAlignment.center,
    children: <Widget>[
      SegmentedButton<int>(
        segments: const <ButtonSegment<int>>[
          ButtonSegment<int>(value: 1, label: Text('1')),
          ButtonSegment<int>(value: 2, label: Text('2')),
          ButtonSegment<int>(value: 3, label: Text('3')),
          ButtonSegment<int>(value: 4, label: Text('4')),
          ButtonSegment<int>(value: 5, label: Text('5')),
        ],
        selected: rating == null ? const <int>{} : <int>{rating},
        emptySelectionAllowed: true,
        showSelectedIcon: false,
        onSelectionChanged: (Set<int> next) {
          final int? value = next.isEmpty ? null : next.first;
          if (value == null) return;
          onChange(value);
        },
      ),
      TextButton(
        focusNode: trap.node('ratingReset'),
        onPressed: () => onChange(null),
        child: Text(_L10n.bulkBarResetLabel),
      ),
    ],
  );
}

/// Сводка пропуска выкачки: причины приходят из бэка (`reasons`
/// app/gui.py: _bulk_apply), UI их угадывает не - тот же `skipNote` канона
/// (app.js:1538-1544: « · пропущено: причина: n, ...»).
String skipNoteOf(Map<String, Object?> res) {
  final Object? reasons = res['reasons'];
  if (reasons is! Map) return '';
  final List<String> parts = <String>[];
  for (final MapEntry<Object?, Object?> entry in reasons.entries) {
    parts.add('${entry.key}: ${entry.value}');
  }
  return parts.isEmpty ? '' : '${_L10n.bulkBarSkipPrefix}${parts.join(kSkipJoin)}';
}

/// Массовый вызов с гейтом 18+: отказ сервера с полем `adult_confirm`
/// назван текстом сервера + волной гейта (браузер спрашивал «мне есть 18» и
/// повторял цель - askAdult app.js:1483-1497; диалог не построен, повтор
/// здесь отправлять нечем). Возвращает сводку или null (отказ уже назван
/// в notice).
Future<Map<String, Object?>?> bulkCall(Facade facade, Access access, String name,
    Map<String, Object?> payload, String scope, void Function(String) notice) async {
  if (!access.has(scope)) {
    notice(access.denial(scope));
    return null;
  }
  try {
    final Map<String, Object?> res = await facade.call(name, payload);
    if (res['adult_confirm'] == true) {
      final Object? error = res['error'];
      notice('${error is String ? error : 'отказ 18+ не назван'} · ${_L10n.bulkBarAdultGateNotBuilt}');
      return null;
    }
    final Object? refusal = res['error'];
    if (refusal is String && refusal.isNotEmpty) {
      notice(refusal);
      return null;
    }
    return res;
  } on ApiFailure catch (failure) {
    notice(failure.reason);
    return null;
  } catch (error) {
    notice('$name не выполнен: $error');
    return null;
  }
}

/// Панель мультивыбора (`sel-bar` канона): появляется при nonzero выборе;
/// счётчик «Выбрано: N» - живой регион (эквивалент `aria-live="polite"`
/// index.html:175); селект хранилища - тот же `storageOptionsHtml`
/// (пустой список назван текстом канона); ряд целей в канонном порядке,
/// первичная «Скачать»; цели канона, не построенные сейчас, названы
/// строками ниже - полоса неполная, и это видно.
class SelectionBar extends StatelessWidget {
  const SelectionBar({
    super.key,
    required this.count,
    required this.storages,
    required this.storageId,
    required this.nodes,
    required this.onStorage,
    required this.onCollect,
    required this.onMark,
    required this.onMove,
    required this.onBulk,
    required this.onDownload,
    required this.onClear,
  });

  final int count;
  final List<Map<String, Object?>> storages;
  final String storageId;
  /// Узлы фокуса целей: возврат фокуса на инициатор диалога (§3.8,
  /// dialogLeave app.js:4810) после pop делает caller post-frame.
  final Map<String, FocusNode> nodes;
  final ValueChanged<String?> onStorage;
  final VoidCallback onCollect;
  final VoidCallback onMark;
  final VoidCallback onMove;
  final VoidCallback onBulk;
  final VoidCallback onDownload;
  final VoidCallback onClear;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<DropdownMenuItem<String>> items = <DropdownMenuItem<String>>[
      if (storages.isEmpty)
        DropdownMenuItem<String>(value: '', child: Text(_L10n.videoCardNoStoragesText))
      else
        for (final Map<String, Object?> storage in storages)
          DropdownMenuItem<String>(value: '${storage['id']}', child: Text(storageLabel(storage))),
    ];
    // defaultStorageId канона (app.js:3076): выбранный id из ответа,
    // иначе первое активное хранилище.
    final String chosen = storages.any((Map<String, Object?> s) => '${s['id']}' == storageId)
        ? storageId
        : (storages.isEmpty ? '' : '${storages.first['id']}');
    return Semantics(
      // Эквивалент role="toolbar" + aria-label канона: панель названа;
      // отдельных toolbar-ролей в семантике Flutter нет - названо
      // расхождением (AT читает ряд кнопок внутри подписи панели).
      // container: true - подпись панели отдельным узлом: без неё label
      // merge'ится в ancestors и точный bySemanticsLabel теряет панель
      // (факт прогона widget-теста).
      container: true,
      label: _L10n.bulkBarToolbarAria,
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: kMetrics.s4, vertical: kMetrics.s2),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Wrap(
              spacing: kMetrics.gapCta,
              runSpacing: kMetrics.s2,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                Semantics(
                  // Живый регион счётчика (aria-live у sel-count канона).
                  liveRegion: true,
                  container: true,
                  label: '${_L10n.bulkBarSelCountPrefix}$count',
                  child: Semantics(
                    excludeSemantics: true,
                    child: Text('${_L10n.bulkBarSelCountPrefix}$count',
                        style: theme.textTheme.bodySmall?.copyWith(
                            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()])),
                  ),
                ),
                Text(_L10n.bulkBarStorageLabel, style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant)),
                // Нативный select канона сжимается CSS-шириной панели;
                // Row DropdownButton даёт подписи неограниченную ширину, и
                // на 600 px с текстом x2 ряд переполнялся (зонд
                // адаптивности: 576 + 95 px). Потолок - ширина плитки:
                // длинная подпись переносится внутри селекта, а не
                // выдавливает цели панели.
                SizedBox(
                  width: kMetrics.tileMin,
                  child: DropdownButton<String>(
                    isExpanded: true,
                    focusNode: nodes['storage'],
                    value: chosen,
                    items: items,
                    onChanged: onStorage,
                  ),
                ),
                OutlinedButton(focusNode: nodes['collect'], onPressed: onCollect, child: Text(_L10n.bulkBarCollectLabel)),
                OutlinedButton(focusNode: nodes['mark'], onPressed: onMark, child: Text(_L10n.bulkBarMarkLabel)),
                OutlinedButton(focusNode: nodes['migrate'], onPressed: onMove, child: Text(_L10n.bulkBarMoveLabel)),
                OutlinedButton(focusNode: nodes['bulk'], onPressed: onBulk, child: Text(_L10n.bulkBarBulkLabel)),
                FilledButton(focusNode: nodes['download'], onPressed: onDownload, child: Text(_L10n.bulkBarDownloadLabel)),
                OutlinedButton(focusNode: nodes['clear'], onPressed: onClear, child: Text(_L10n.bulkBarClearLabel)),
              ],
            ),
            // Цели канона без дома: подпись и причина с волной, а не
            // молчание. Сейчас список пуст - все цели sel-bar есть (папочные
            // в CollectionBar), механизм оставлен на будущие цели.
            for (final MapEntry<String, String> entry in kToolbarTargetsNotBuilt.entries)
              Padding(
                padding: EdgeInsets.only(top: kMetrics.s2),
                child: Text('${entry.key}: ${entry.value}',
                    style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant)),
              ),
          ],
        ),
      ),
    );
  }
}

/// Диалог «Пометить…» (канон openMark app.js:1370-1450): поля пишутся
/// только если заполнены или тронуты (`touched` канона: звёзды и галка
/// считаются изменёнными после взаимодействия); пустой набор - отказ
/// «Ничего не заполнено» без вызова цели; право `mark` подписывается до
/// `save_fields`; ответ сводки канона - «Помечено строк: N».
///
/// Звёздный ряд канона (5 целей с «сбросить») переложен dropdown-ом 1..5 +
/// «сбросить» (0) - форма названа расхождением, radiogroup ложится на W3.
class MarkDialog extends StatefulWidget {
  const MarkDialog({super.key, required this.facade, required this.ids, required this.access});

  final Facade facade;
  final List<int> ids;
  final Access access;

  @override
  State<MarkDialog> createState() => _MarkDialogState();
}

class _MarkDialogState extends State<MarkDialog> {
  final TextEditingController _tags = TextEditingController();
  final TextEditingController _notes = TextEditingController();
  int? _rating;
  bool _ratingTouched = false;
  bool _watched = false;
  bool _watchedTouched = false;
  String? _notice;

  @override
  void dispose() {
    _tags.dispose();
    _notes.dispose();
    super.dispose();
  }

  /// Поля по канону bindMark: touched и непустые строки только.
  Map<String, Object?> _fields() {
    final Map<String, Object?> fields = <String, Object?>{};
    if (_ratingTouched) fields['user_rating'] = _rating ?? 0;
    if (_tags.text.trim().isNotEmpty) fields['user_tags'] = _tags.text.trim();
    if (_notes.text.trim().isNotEmpty) fields['notes'] = _notes.text.trim();
    if (_watchedTouched) fields['watched'] = _watched;
    return fields;
  }

  Future<void> _apply() async {
    final Map<String, Object?> fields = _fields();
    if (fields.isEmpty) {
      setState(() => _notice = _L10n.bulkBarNothingFilled);
      return;
    }
    if (!widget.access.has('mark')) {
      setState(() => _notice = widget.access.denial('mark'));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'save_fields', <String, Object?>{'ids': widget.ids, 'fields': fields});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = refusal);
        return;
      }
      if (!mounted) return;
      Navigator.of(context).pop('${_L10n.bulkBarMarkedPrefix}${res['updated'] ?? 0}');
    } on ApiFailure catch (failure) {
      setState(() => _notice = failure.reason);
    } catch (error) {
      setState(() => _notice = 'пометка не записалась: $error');
    }
  }

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: markTitleFor(widget.ids.length),
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        dialogField(context, _L10n.bulkBarRatingLabel, ratingRow(
          context, trap, _rating,
          (int? value) => setState(() {
            _rating = value;
            _ratingTouched = true;
          }),
        )),
        dialogField(context, _L10n.bulkBarTagsLabel, TextField(
          focusNode: trap.node('tags'),
          controller: _tags,
          // Подсказка канона «через запятую» - через InputDecoration:
          // `placeholder` и `hintText` как shortcut-параметры TextField
          // в этом SDK (3.47) не определены (факт flutter analyze),
          // форма названа расхождением, текст - канонный.
          decoration: InputDecoration(hintText: _L10n.bulkBarTagsPlaceholder),
        )),
        dialogField(context, _L10n.bulkBarNotesLabel, TextField(
          focusNode: trap.node('notes'),
          controller: _notes,
          maxLines: 2,
        )),
        dialogField(context, _L10n.bulkBarWatchedLabel, Wrap(
          spacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Semantics(
              label: _L10n.bulkBarWatchedLabel,
              checked: _watched,
              child: Checkbox(
                focusNode: trap.node('watched'),
                value: _watched,
                onChanged: (bool? value) => setState(() {
                  _watched = value ?? false;
                  _watchedTouched = true;
                }),
              ),
            ),
            TextButton(
              focusNode: trap.node('watchedReset'),
              onPressed: () => setState(() {
                _watched = false;
                _watchedTouched = true;
              }),
              child: Text(_L10n.bulkBarUnmarkLabel),
            ),
          ],
        )),
        dialogHint(context, _L10n.bulkBarMarkHint),
        if (_notice != null) dialogNotice(context, _notice!),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        OutlinedButton(
          focusNode: trap.node('cancel'),
          // Отмена = выход канона (hidden overlay без записи;
          // не-разрушительный дефолт - §3.8).
          onPressed: () => Navigator.of(context).pop(),
          child: Text(_L10n.btnStop),
        ),
        FilledButton(
          focusNode: trap.node('apply'),
          onPressed: _apply,
          child: Text(_L10n.bulkBarApplyLabel),
        ),
      ],
    );
  }
}

/// Диалог «Операции…» (канон openBulk app.js:1590-1759). Ряд целей - тот же
/// DOM-порядок канона (app.js:1620-1625): разрушительная «Убрать строки из
/// индекса», «Закрыть», первичная «Применить». Разрушительная цель работает
/// только после диалога, называющего N (§3.7; бэкенд без `confirm:true`
/// отказывает сам - app/gui.py bulk_remove_rows). `Применить` ведёт цели по
/// очереди (тот же канон: сводка каждой цели видна по порядку -
/// app.js:1643-1666). Папки читает `collections_list` под `read`.
class BulkDialog extends StatefulWidget {
  const BulkDialog({
    super.key,
    required this.facade,
    required this.ids,
    required this.access,
    required this.onReload,
    this.collectionId,
    this.collectionName,
    this.folderIds,
  });

  final Facade facade;
  final List<int> ids;
  final Access access;
  /// Перерисовка строк после операции (канон renderGrid после сводки):
  /// caller перечитывает загруженные страницы.
  final VoidCallback onReload;

  /// Папка-цель (канон `bulkTarget` app.js:1504-1511): строки не выбраны,
  /// открыта папка - цели идут с `collection_id`, а не с `ids`. null - цель
  /// обычная группа выбранных строк.
  final int? collectionId;

  /// Имя папки-цели для заголовка (канон `bulkLabel` «папка «имя»»); без
  /// снимка дерева берётся id.
  final String? collectionName;

  /// Все id строк открытой папки: цели, которым сервер не разворачивает
  /// `collection_id` сам (добавление/снятие связей), получают явный список.
  /// null - списка нет, такие цели назовут отказ.
  final Future<List<int>?> Function()? folderIds;

  @override
  State<BulkDialog> createState() => _BulkDialogState();
}

class _BulkDialogState extends State<BulkDialog> {
  final TextEditingController _tagsAdd = TextEditingController();
  final TextEditingController _tagsRemove = TextEditingController();
  int? _rating;
  bool _ratingTouched = false;
  List<Map<String, Object?>> _collections = const <Map<String, Object?>>[];
  int? _folderId;
  String? _notice;
  /// Узел разрушительной цели: на него возвращается фокус после диалога
  /// подтверждения (dialogLeave канона - инициатор диалога).
  FocusNode? _dangerNode;

  @override
  void initState() {
    super.initState();
    _loadFolders();
  }

  @override
  void dispose() {
    _tagsAdd.dispose();
    _tagsRemove.dispose();
    super.dispose();
  }

  /// Папки читает цель `collections_list` под `read` (дерево канона из
  /// get_initial не построено: W3) - отказ называется, молчания нет.
  Future<void> _loadFolders() async {
    if (!widget.access.has('read')) {
      setState(() => _notice = widget.access.denial('read'));
      return;
    }
    try {
      final Map<String, Object?> res = await widget.facade.call('collections_list', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        setState(() => _notice = 'папки не прочитаны: $refusal');
        return;
      }
      final List<Map<String, Object?>> list =
          (res['collections'] as List?)?.cast<Map<String, Object?>>() ?? const <Map<String, Object?>>[];
      setState(() {
        _collections = list;
        // default select канона (bulkCollectionOptions app.js:1580): в папке
        // выбран сама открытая папка (canon current), иначе первый список;
        // пустой список назван текстом.
        final int? current = widget.collectionId;
        _folderId = list.isEmpty
            ? null
            : (current != null &&
                    list.any((Map<String, Object?> c) =>
                        (c['id'] as num?)?.toInt() == current)
                ? current
                : (list.first['id'] as num).toInt());
      });
    } on ApiFailure catch (failure) {
      setState(() => _notice = 'папки не прочитаны: ${failure.reason}');
    } catch (error) {
      setState(() => _notice = 'папки не прочитаны: $error');
    }
  }

  /// Цель запроса: ids выбранных строк или collection_id открытой папки
  /// (канон `bulkTarget` app.js:1504-1511 - выделение сильнее контекста,
  /// иначе папка целиком).
  Map<String, Object?> get _target => widget.collectionId == null
      ? <String, Object?>{'ids': widget.ids}
      : <String, Object?>{'collection_id': widget.collectionId};

  /// Подпись группы для заголовка и разрушительного диалога: N строк или
  /// «папка «имя»» (канон `bulkLabel` app.js:1513-1521).
  String get _groupLabel => widget.collectionId == null
      ? bulkLabelFor(widget.ids.length)
      : '${_L10n.bulkBarFolderTargetPrefix}${widget.collectionName ?? widget.collectionId}'
          '$kFolderTargetSuffix';

  Future<void> _collect(String action) async {
    // Тот же канон (runCollect app.js:1669-1671): collection_id кладётся
    // только когда папка выбрана; без неё бэкенд отказывает сам
    // («Не указана коллекция», app/gui.py:902-903) - текст отказа приходит
    // от сервера, клиент не выдумывает свою подпись.
    final int? cid = _folderId;
    // Папка-цель: сервер разворачивает `collection_id` в строки, но здесь
    // collection_id - цель связи, и явный список строк открытой папки
    // разводит источник и цель (канон Object.assign складывал папку в себя).
    final List<int>? ids =
        widget.collectionId == null ? widget.ids : await widget.folderIds?.call();
    if (ids == null) {
      setState(() => _notice = _L10n.bulkBarFolderIdsUnread);
      return;
    }
    final Map<String, Object?> payload = <String, Object?>{
      'ids': ids, 'action': action,
    };
    if (cid != null && cid != 0) payload['collection_id'] = cid;
    final Map<String, Object?>? res = await bulkCall(widget.facade, widget.access,
        'bulk_collection', payload, 'sources', (String text) => setState(() => _notice = text));
    if (res == null) return;
    final Object? movedRaw = action == 'add' ? res['added'] : res['removed'];
    final int moved = movedRaw is num ? movedRaw.toInt() : 0;
    final String prefix = action == 'add' ? _L10n.bulkBarCollectAddPrefix : _L10n.bulkBarCollectRemovePrefix;
    setState(() {
      _notice = '$prefix${res['collection_name'] ?? ''}$kCollectSuffix$moved${_L10n.bulkBarFromPrefix}'
          '${res['total'] ?? 0}${goneNoteOf(res)}';
    });
    // Канон renderGrid после сводки: диалог остаётся открытым, строки
    // перерисовываются сразу.
    widget.onReload();
  }

  /// Применить - цепочка по очереди (канон app.js:1637-1666): сначала теги,
  /// потом рейтинг; отказ останавливает цепочку; сводки соединяются « · ».
  Future<void> _apply() async {
    final List<String> steps = <String>[];
    final List<String> lines = <String>[];
    final String add = _tagsAdd.text.trim();
    final String remove = _tagsRemove.text.trim();
    if (add.isNotEmpty || remove.isNotEmpty) steps.add('tags');
    if (_ratingTouched) steps.add('rating');
    if (steps.isEmpty) {
      setState(() => _notice = _L10n.bulkBarNothingFilled);
      return;
    }
    for (final String step in steps) {
      if (step == 'tags') {
        final Map<String, Object?>? res = await bulkCall(widget.facade, widget.access,
            'bulk_tags', <String, Object?>{..._target, 'add': add, 'remove': remove},
            'mark', (String text) => setState(() => _notice = text));
        if (res == null) return;
        final Object? updated = res['updated'];
        lines.add('${_L10n.bulkBarTagsLine}${pluralRows(updated is num ? updated.toInt() : 0)}${goneNoteOf(res)}');
      } else {
        final int rating = _rating ?? 0;
        final Map<String, Object?>? res = await bulkCall(widget.facade, widget.access,
            'bulk_rating', <String, Object?>{..._target, 'rating': rating},
            'mark', (String text) => setState(() => _notice = text));
        if (res == null) return;
        final Object? updated = res['updated'];
        lines.add('${_L10n.bulkBarRatingLine}$rating: ${pluralRows(updated is num ? updated.toInt() : 0)}${goneNoteOf(res)}');
      }
    }
    widget.onReload();
    if (!mounted) return;
    Navigator.of(context).pop(lines.join(kSummaryJoin));
  }

  /// Разрушительная цель: право `sources` подписывается до диалога, диалог
  /// называет N группы, `confirm:true` ставит только галка человека (тот же
  /// канон; бэкенд без подтверждения отказывает сам).
  Future<void> _removeRows() async {
    if (!widget.access.has('sources')) {
      setState(() => _notice = widget.access.denial('sources'));
      return;
    }
    final bool? accepted = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      barrierLabel: 'отклонить удаление',
      traversalEdgeBehavior: TraversalEdgeBehavior.closedLoop,
      requestFocus: false,
      animationStyle: AnimationStyle(
        duration: durationExpand(),
        curve: kMetrics.easeExpressive,
        reverseCurve: kMetrics.easeExit,
      ),
      routeSettings: const RouteSettings(name: 'confirm-remove'),
      builder: (BuildContext context) => ConfirmDialog(
        title: _L10n.bulkBarRemoveConfirmTitle,
        label: _groupLabel,
        checkLabel: _L10n.bulkBarRemoveConfirmCheck,
      ),
    );
    // Возврат фокуса на инициатор (dialogLeave): отказ/Escape возвращают
    // обход на разрушительную кнопку - post-frame после снятия маршрута.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final FocusNode? danger = _dangerNode;
      if (danger != null && danger.parent != null) danger.requestFocus();
    });
    if (accepted != true) {
      setState(() => _notice = _L10n.bulkBarDeleteCancelled);
      return;
    }
    final Map<String, Object?>? res = await bulkCall(widget.facade, widget.access,
        'bulk_remove_rows', <String, Object?>{..._target, 'confirm': true},
        'sources', (String text) => setState(() => _notice = text));
    if (res == null) return;
    if (!mounted) return;
    final Object? removed = res['removed'];
    Navigator.of(context).pop('${_L10n.bulkBarRemoveSuccessPrefix}${removed is num ? removed.toInt() : 0}'
        '${_L10n.bulkBarFromPrefix}${res['total'] ?? 0}${_L10n.bulkBarFilesKeptNote}${goneNoteOf(res)}');
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final List<DropdownMenuItem<String>> folderItems = <DropdownMenuItem<String>>[
      if (_collections.isEmpty)
        DropdownMenuItem<String>(value: '', child: Text(_L10n.bulkBarNoFoldersOption))
      else
        for (final Map<String, Object?> folder in _collections)
          DropdownMenuItem<String>(
            value: '${folder['id']}',
            child: Text('${folder['name'] ?? ''} (${folder['total'] ?? 0})'),
          ),
    ];
    return DialogScaffold(
      title: widget.collectionId == null
          ? bulkTitleFor(widget.ids.length)
          : bulkFolderTitleFor(widget.collectionName ?? '${widget.collectionId}'),
      exitName: 'exit',
      body: (BuildContext context, DialogTrap trap) {
        _dangerNode = trap.node('danger');
        return <Widget>[
          dialogField(context, _L10n.bulkBarTagsAddLabel, TextField(
            focusNode: trap.node('tagsAdd'),
            controller: _tagsAdd,
            decoration: InputDecoration(hintText: _L10n.bulkBarTagsAddPlaceholder),
          )),
          dialogField(context, _L10n.bulkBarTagsRemoveLabel, TextField(
            focusNode: trap.node('tagsRemove'),
            controller: _tagsRemove,
            decoration: InputDecoration(hintText: _L10n.bulkBarTagsRemovePlaceholder),
          )),
          dialogField(context, _L10n.bulkBarRatingLabel, ratingRow(
            context, trap, _rating,
            (int? value) => setState(() {
              _rating = value;
              _ratingTouched = true;
            }),
          )),
          dialogField(context, _L10n.bulkBarFolderLabel, Wrap(
            spacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              DropdownButton<String>(
                focusNode: trap.node('folder'),
                // Значение - выбранная папка; без неё канонный select держит
                // '' и сервер отказывает своим текстом («Не указана коллекция»,
                // app/gui.py:902-903), клиент не выдумывает подпись. Браузер при
                // пустом значении рисует первую подпись списка, Flutter - hint
                // '—': форма названа расхождением, поведение то же (цель уходит
                // без collection_id).
                value: _folderId == null ? '' : '$_folderId',
                hint: const Text('—'),
                items: folderItems,
                onChanged: (String? value) => setState(() => _folderId = int.tryParse(value ?? '')),
              ),
              OutlinedButton(
                focusNode: trap.node('collectAdd'),
                onPressed: () => _collect('add'),
                child: Text(_L10n.bulkBarFolderAddLabel),
              ),
              OutlinedButton(
                focusNode: trap.node('collectRemove'),
                onPressed: () => _collect('remove'),
                child: Text(_L10n.bulkBarFolderRemoveLabel),
              ),
            ],
          )),
          dialogHint(context, _L10n.bulkBarBulkHint),
          if (_notice != null) dialogNotice(context, _notice!),
        ];
      },
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
          OutlinedButton(
            // Разрушительная цель `.danger` канона (app.js:1621): цвет err
            // из реестра, работает только после подтверждения диалога с N.
            focusNode: _dangerNode!,
            style: OutlinedButton.styleFrom(
              foregroundColor: theme.colorScheme.error,
              side: BorderSide(color: theme.colorScheme.error),
            ),
            onPressed: _removeRows,
            child: Text(_L10n.bulkBarRemoveConfirmTitle),
          ),
          OutlinedButton(
            focusNode: trap.node('close'),
            onPressed: () => Navigator.of(context).pop(),
            child: Text(_L10n.bulkBarCloseLabel),
          ),
          FilledButton(
            focusNode: trap.node('apply'),
            onPressed: _apply,
            child: Text(_L10n.bulkBarApplyLabel),
          ),
        ],
      );
  }
}

/// Разрушительный диалог по механизму `legalDialog` (канон правил и 18+,
/// index.html:613-626): галка подтверждения, «Принять» до галки неактивна
/// (`legal-accept disabled`), вход - «Отклонить» (§3.8 дефолт
/// не-разрушительный, dialogExit по `-decline`), Escape - отказ. Возвращает
/// true только после явной галки и «Принять»; отказ и закрытие - false/null,
/// caller называет «Удаление отменено» (канон app.js:1722).
class ConfirmDialog extends StatefulWidget {
  const ConfirmDialog({
    super.key,
    required this.title,
    required this.label,
    required this.checkLabel,
  });

  final String title;
  /// N группы в тексте диалога (канон называет сколько строк сгинет).
  final String label;
  final String checkLabel;

  @override
  State<ConfirmDialog> createState() => _ConfirmDialogState();
}

class _ConfirmDialogState extends State<ConfirmDialog> {
  bool _checked = false;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return DialogScaffold(
      title: widget.title,
      exitName: 'decline',
      showExitIcon: false,
      onExit: () => Navigator.of(context).pop(false),
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        Padding(
          padding: EdgeInsets.only(bottom: kMetrics.s3),
          child: Text('${_L10n.bulkBarRemoveConfirmHead}${widget.label}${_L10n.bulkBarRemoveConfirmTail}',
              style: theme.textTheme.bodySmall),
        ),
        Wrap(
          spacing: kMetrics.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Semantics(
              label: widget.checkLabel,
              checked: _checked,
              child: Checkbox(
                focusNode: trap.node('check'),
                value: _checked,
                onChanged: (bool? value) => setState(() => _checked = value ?? false),
              ),
            ),
            Semantics(
              excludeSemantics: true,
              child: Text(widget.checkLabel, style: theme.textTheme.bodySmall),
            ),
          ],
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('accept'),
          // «Принять» до галки неактивна - тот же канон; disabled узел
          // обходом пропускается (тот же фильтр dialogTargets -
          // :not([disabled])).
          onPressed: _checked ? () => Navigator.of(context).pop(true) : null,
          child: Text(_L10n.bulkBarAcceptLabel),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(false),
          child: Text(_L10n.bulkBarDeclineLabel),
        ),
      ],
    );
  }
}
