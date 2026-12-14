/// Командный слой окна (L2 UX): горячие клавиши по docs/DESIGN-UI.md §5.3.
///
/// Один источник привязок - [kShortcutBindings]: по нему работает
/// [ShortcutCommands] и строится шпаргалка [showShortcutHelp] (список не
/// копируется руками; tools/check_flutter_mirror.py сверяет таблицу с §5.3,
/// а шпаргалку - с таблицей).
///
/// Правила слоя:
/// - в текстовом поле команды не перехватываются: символьная клавиша там -
///   ввод, а не горячая клавиша ([focusInTextField]); Esc - исключение
///   (сброс фильтра/закрытие панели остаётся доступным при фокусе в поиске);
/// - диалоги и меню закрываются своим Esc: их ловушки живут в своих
///   маршрутах/оверлеях и получают клавишу первыми, слой их не дублирует;
/// - команда считается обработанной, только если колбэк сказал true: иначе
///   клавиша идёт дальше (например, `?` от библиотеки - к оболочке окна).
///
/// Шпаргалка - диалог §3.8: имя - заголовок, выход - крестик `-close`,
/// Escape закрывает её ловушкой [DialogScaffold].
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'dialog_trap.dart';
import 'theme.dart';
import 'i18n.dart';

/// Команды окна, которые ведёт клавиатура.
enum AppCommand {
  /// Фокус в поле поиска библиотеки (`/`, Ctrl+F).
  focusSearch,

  /// Esc: сброс активного фильтра / закрытие панели / выход диалога.
  escape,

  /// Снять выделение строк (Ctrl+.).
  clearSelection,

  /// Фокус на список библиотеки (Ctrl+L).
  focusList,

  /// Переиндексация (F5) - та же цель, что у кнопки меню.
  reindex,

  /// Шпаргалка по клавишам (`?`).
  help,
}

/// Одна привязка: команда, клавиша, модификатор Ctrl и подпись клавиши для
/// шпаргалки. Подпись своя, а не `keyLabel`: у Escape он «Escape», а окно
/// называет клавишу коротко «Esc».
class ShortcutBinding {
  const ShortcutBinding(this.command, this.key,
      {this.control = false, required this.label});

  final AppCommand command;
  final LogicalKeyboardKey key;
  final bool control;
  final String label;

  /// Подпись для шпаргалки в форме канона браузера - «Ctrl+F».
  String get display => control ? 'Ctrl+$label' : label;
}

/// Таблица горячих клавиш - единственный источник и для обработчика, и для
/// шпаргалки. Глобальные клавиши §5.3 (`Esc`, `Ctrl+F`, `Ctrl+.`) плюс
/// расширение командного слоя (`/`, `Ctrl+L`, `F5`, `?`): их сверяет
/// tools/check_flutter_mirror.py.
const List<ShortcutBinding> kShortcutBindings = <ShortcutBinding>[
  ShortcutBinding(AppCommand.focusSearch, LogicalKeyboardKey.slash,
      label: '/'),
  ShortcutBinding(AppCommand.focusSearch, LogicalKeyboardKey.keyF,
      control: true, label: 'F'),
  ShortcutBinding(AppCommand.escape, LogicalKeyboardKey.escape, label: 'Esc'),
  ShortcutBinding(AppCommand.clearSelection, LogicalKeyboardKey.period,
      control: true, label: '.'),
  ShortcutBinding(AppCommand.focusList, LogicalKeyboardKey.keyL,
      control: true, label: 'L'),
  ShortcutBinding(AppCommand.reindex, LogicalKeyboardKey.f5, label: 'F5'),
  ShortcutBinding(AppCommand.help, LogicalKeyboardKey.question, label: '?'),
];

/// Подписи команд в шпаргалке: каждая команда названа, молчаливой строки нет.
const Map<AppCommand, String> kShortcutDescriptions = <AppCommand, String>{
  AppCommand.focusSearch: 'Фокус в поиск',
  AppCommand.escape: 'Сбросить фильтр, закрыть панель или диалог',
  AppCommand.clearSelection: 'Снять выделение',
  AppCommand.focusList: 'Фокус на список',
  AppCommand.reindex: 'Переиндексация',
  AppCommand.help: 'Эта шпаргалка',
};

/// Заголовок шпаргалки - клиентская строка (в словаре app/i18n.py её нет).
const String kShortcutHelpTitle = 'Горячие клавиши';

/// Подсказка о выходе: Esc закрывает шпаргалку своей ловушкой §3.8.
const String kShortcutHelpHint = 'Esc закрывает шпаргалку.';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get shortcutsTitle => AppI18n.text((l10n) => l10n.uiShortcutsTitle, kShortcutHelpTitle);
  static String get shortcutsHint => AppI18n.text((l10n) => l10n.uiShortcutsHint, kShortcutHelpHint);
}

/// Команда события: Ctrl-привязки сверяются по логической клавише, одиночные -
/// сначала по символу (`KeyEvent.character`), потом по клавише. Символ важен
/// для раскладки: `?` на русской клавиатуре - Shift+7 (логическая клавиша
/// digit7), `/` на не-US раскладках тоже может прийти с другой клавиши.
/// Символ сверяется по ВСЕЙ таблице до клавиш: иначе `?` на клавише slash
/// совпал бы с привязкой `/` по логической клавише.
AppCommand? commandFor(KeyEvent event, {required bool control}) {
  if (!control) {
    final String? character = event.character;
    if (character != null && character.isNotEmpty) {
      for (final ShortcutBinding binding in kShortcutBindings) {
        if (!binding.control && binding.label == character) {
          return binding.command;
        }
      }
    }
  }
  for (final ShortcutBinding binding in kShortcutBindings) {
    if (binding.control != control) continue;
    if (binding.key == event.logicalKey) return binding.command;
  }
  return null;
}

/// Фокус сейчас в текстовом поле (TextField/TextFormField и любой
/// EditableText): там символьные клавиши - ввод, а не команды. Узел фокуса
/// поля живёт внутри EditableText, поэтому ищется состоянием предка, а не
/// типом самого узла.
bool focusInTextField() {
  final BuildContext? context = FocusManager.instance.primaryFocus?.context;
  if (context == null) return false;
  return context.findAncestorStateOfType<EditableTextState>() != null;
}

/// Слой команд: один Focus-узел над содержимым, который читает нажатия и
/// отдаёт команды колбэку. handled возвращается, только когда колбэк сказал
/// true, - вложенный слой не глушит внешний.
class ShortcutCommands extends StatefulWidget {
  const ShortcutCommands({
    super.key,
    required this.onCommand,
    required this.child,
  });

  /// Что сделать по команде: true - клавиша обработана и дальше не идёт.
  final bool Function(AppCommand command) onCommand;
  final Widget child;

  @override
  State<ShortcutCommands> createState() => _ShortcutCommandsState();
}

class _ShortcutCommandsState extends State<ShortcutCommands> {
  /// Состояние Ctrl: у KeyEvent в этом SDK нет модификаторов (тот же факт,
  /// что у строки списка), поэтому оно ведётся локально по down/up.
  bool _controlDown = false;

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final LogicalKeyboardKey key = event.logicalKey;
    if (key == LogicalKeyboardKey.controlLeft ||
        key == LogicalKeyboardKey.controlRight) {
      _controlDown = event is KeyDownEvent;
      return KeyEventResult.ignored;
    }
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    final AppCommand? command = commandFor(event, control: _controlDown);
    if (command == null) return KeyEventResult.ignored;
    // Текстовое поле: символьные клавиши - ввод; Esc остаётся командой
    // (сброс фильтра/панели не теряется при фокусе в поиске).
    if (command != AppCommand.escape && focusInTextField()) {
      return KeyEventResult.ignored;
    }
    return widget.onCommand(command)
        ? KeyEventResult.handled
        : KeyEventResult.ignored;
  }

  @override
  Widget build(BuildContext context) => Focus(
        // Сам слой не точка Tab и не цель фокуса: он только читает нажатия
        // с узлов-потомков.
        canRequestFocus: false,
        skipTraversal: true,
        onKeyEvent: _onKey,
        child: widget.child,
      );
}

/// Шпаргалка по клавишам - диалог §3.8 со списком привязок.
Future<void> showShortcutHelp(BuildContext context) {
  return showDialog<void>(
    context: context,
    barrierColor: veilColor(themeIdOf(context)),
    routeSettings: const RouteSettings(name: 'shortcut-help'),
    builder: (BuildContext context) => DialogScaffold(
      title: _L10n.shortcutsTitle,
      exitName: 'close',
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        for (final ShortcutBinding binding in kShortcutBindings)
          _ShortcutRow(binding: binding),
        dialogHint(context, _L10n.shortcutsHint),
      ],
    ),
  );
}

/// Строка шпаргалки: клавиша «шильдиком» и подпись команды.
class _ShortcutRow extends StatelessWidget {
  const _ShortcutRow({required this.binding});

  final ShortcutBinding binding;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(bottom: kMetrics.s2),
      child: Row(
        children: <Widget>[
          Container(
            constraints: BoxConstraints(minWidth: kMetrics.s8),
            padding: EdgeInsets.symmetric(
                horizontal: kMetrics.s2, vertical: kMetrics.s1),
            decoration: BoxDecoration(
              color: theme.colorScheme.surfaceContainerHigh,
              borderRadius: BorderRadius.circular(kMetrics.r1),
              border: Border.all(color: theme.colorScheme.outlineVariant),
            ),
            child: Text(binding.display,
                textAlign: TextAlign.center,
                style: theme.textTheme.labelMedium),
          ),
          SizedBox(width: kMetrics.s3),
          Expanded(
            child: Text(
              kShortcutDescriptions[binding.command] ?? binding.command.name,
              style: theme.textTheme.bodyMedium,
            ),
          ),
        ],
      ),
    );
  }
}
