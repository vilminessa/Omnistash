/// Командный слой окна (L2 UX, DESIGN-UI §5.3): каждая горячая клавиша
/// проверяется на своём экране - `/` и Ctrl+F ведут в поиск, Esc сбрасывает
/// фильтр/закрывает панель/диалог по контексту, Ctrl+. снимает выделение,
/// Ctrl+L ведёт в список, F5 переиндексирует (с подтверждением при идущем
/// скане/очереди), `?` открывает и закрывает шпаргалку. Отдельная группа -
/// правило «в текстовом поле команды не читаются, кроме Esc».
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/bulk_bar.dart' show kCancelLabel;
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/shortcuts.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Ctrl+клавиша: у KeyEvent в этом SDK нет модификаторов - они приходят
/// отдельными событиями controlLeft (тот же приём, что у строки списка).
Future<void> pressCtrl(WidgetTester tester, LogicalKeyboardKey key) async {
  await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
  await tester.sendKeyEvent(key);
  await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
  await tester.pump();
}

/// Узел фокуса строки списка по id.
FocusNode? rowFocus(WidgetTester tester, int id) =>
    tester.widget<Focus>(find.byKey(ValueKey<String>('row-$id'))).focusNode;

/// Узел фокуса поля поиска.
FocusNode? searchFocus(WidgetTester tester) =>
    tester.widget<TextField>(find.byKey(const Key('library-search'))).focusNode;

/// `?` на клавиатуре - Shift+/, а у синтетического LogicalKeyboardKey.question
/// нет физической клавиши (assert прогона): событие шлётся символом '?' на
/// клавише slash - тем же символом, что приносит раскладка.
Future<void> pressQuestion(WidgetTester tester) async {
  await tester.sendKeyDownEvent(LogicalKeyboardKey.slash, character: '?');
  await tester.sendKeyUpEvent(LogicalKeyboardKey.slash);
  await tester.pump();
}

void main() {
  group('ShortcutCommands', () {
    testWidgets('без текстового поля команды доходят до обработчика',
        (tester) async {
      final List<AppCommand> calls = <AppCommand>[];
      await tester.pumpWidget(MaterialApp(
        home: ShortcutCommands(
          onCommand: (AppCommand command) {
            calls.add(command);
            return true;
          },
          child: const Focus(autofocus: true, child: SizedBox.expand()),
        ),
      ));
      await tester.pump();

      await tester.sendKeyEvent(LogicalKeyboardKey.slash);
      await pressCtrl(tester, LogicalKeyboardKey.keyF);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await pressCtrl(tester, LogicalKeyboardKey.period);
      await pressCtrl(tester, LogicalKeyboardKey.keyL);
      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pressQuestion(tester);

      expect(calls, <AppCommand>[
        AppCommand.focusSearch, AppCommand.focusSearch, AppCommand.escape,
        AppCommand.clearSelection, AppCommand.focusList, AppCommand.reindex,
        AppCommand.help,
      ], reason: 'таблица привязок не покрыла команду §5.3');
    });

    testWidgets('в текстовом поле команды не читаются, Esc - исключение',
        (tester) async {
      final List<AppCommand> calls = <AppCommand>[];
      final FocusNode field = FocusNode();
      addTearDown(field.dispose);
      await tester.pumpWidget(MaterialApp(
        home: ShortcutCommands(
          onCommand: (AppCommand command) {
            calls.add(command);
            return true;
          },
          child: Material(child: TextField(focusNode: field)),
        ),
      ));
      field.requestFocus();
      await tester.pump();

      await tester.sendKeyEvent(LogicalKeyboardKey.slash);
      await pressQuestion(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pressCtrl(tester, LogicalKeyboardKey.keyF);
      await pressCtrl(tester, LogicalKeyboardKey.period);
      await pressCtrl(tester, LogicalKeyboardKey.keyL);

      expect(calls, isEmpty,
          reason: 'в текстовом поле символьные клавиши - ввод, а не команды');
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      expect(calls, <AppCommand>[AppCommand.escape],
          reason: 'Esc обязан работать и из текстового поля');
    });

    testWidgets('обработанная команда останавливает клавишу, ignored - нет',
        (tester) async {
      final List<AppCommand> outer = <AppCommand>[];
      final List<AppCommand> inner = <AppCommand>[];
      await tester.pumpWidget(MaterialApp(
        home: ShortcutCommands(
          onCommand: (AppCommand command) {
            outer.add(command);
            return false;
          },
          child: ShortcutCommands(
            onCommand: (AppCommand command) {
              inner.add(command);
              return command == AppCommand.focusSearch;
            },
            child: const Focus(autofocus: true, child: SizedBox.expand()),
          ),
        ),
      ));
      await tester.pump();

      await tester.sendKeyEvent(LogicalKeyboardKey.slash);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);

      expect(inner, <AppCommand>[AppCommand.focusSearch, AppCommand.escape]);
      expect(outer, <AppCommand>[AppCommand.escape],
          reason: 'внешний слой получил уже обработанную клавишу');
    });
  });

  group('горячие клавиши библиотеки', () {
    testWidgets('/ фокусирует поиск', (tester) async {
      final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0), row(1)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      expect(rowFocus(tester, 0)?.hasFocus, isTrue,
          reason: 'roving-вход не на первой строке - тест не с того фокуса');

      await tester.sendKeyEvent(LogicalKeyboardKey.slash);
      await tester.pump();

      expect(searchFocus(tester)?.hasFocus, isTrue,
          reason: '`/` не перевёл фокус в поле поиска');
    });

    testWidgets('Ctrl+F фокусирует поиск', (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await pressCtrl(tester, LogicalKeyboardKey.keyF);

      expect(searchFocus(tester)?.hasFocus, isTrue,
          reason: 'Ctrl+F не перевёл фокус в поле поиска');
    });

    testWidgets('в поле поиска F, ? и Ctrl-цели не читаются',
        (tester) async {
      final facade = FakeFacade(scopes: kFakeBulkScopes,
          total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.slash);
      await tester.pump();

      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pressQuestion(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await pumpFrames(tester);

      expect(facade.scanRequests, isEmpty,
          reason: 'F5 сработал из текстового поля - там он не команда');
      expect(find.text(kShortcutHelpTitle), findsNothing,
          reason: '`?` открыл шпаргалку из текстового поля');
      expect(find.byKey(const Key('library-action-bar')), findsNothing,
          reason: 'Space в поле поиска выбрал строку');
    });

    testWidgets('Esc сбрасывает активный поиск и не теряет поле',
        (tester) async {
      final facade = FakeFacade(total: 0);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.enterText(
          find.byKey(const Key('library-search')), 'нет такого');
      await tester.pump(const Duration(milliseconds: kSearchDebounceMs));
      await tester.pump();
      expect(find.text(kLibraryNoMatches), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: kSearchDebounceMs));

      expect(
          tester
              .widget<TextField>(find.byKey(const Key('library-search')))
              .controller!
              .text,
          '',
          reason: 'Esc не очистил поле поиска');
      expect(facade.listRequests.last['query'], '',
          reason: 'Esc не перечитал список без фильтра');
      expect(find.text(kLibraryNoMatches), findsNothing);
    });

    testWidgets('Esc закрывает панель фильтров', (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.tap(find.byKey(const Key('filters-toggle')));
      await tester.pump();
      expect(find.byKey(const Key('filter-status')), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();

      expect(find.byKey(const Key('filter-status')), findsNothing,
          reason: 'Esc не закрыл панель фильтров');
    });

    testWidgets('Esc закрывает выезжающую панель дерева', (tester) async {
      tester.view.physicalSize = const Size(800, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.tap(find.byKey(const Key('tree-toggle')));
      await tester.pump();
      expect(find.byKey(const Key('tree-drawer-barrier')), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();

      expect(find.byKey(const Key('tree-drawer-barrier')), findsNothing,
          reason: 'Esc не закрыл выезжающую панель дерева');
    });

    testWidgets('Ctrl+. снимает выделение строк', (tester) async {
      final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0), row(1)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await tester.pump();
      expect(find.byKey(const Key('library-action-bar')), findsOneWidget);

      await pressCtrl(tester, LogicalKeyboardKey.period);

      expect(find.byKey(const Key('library-action-bar')), findsNothing,
          reason: 'Ctrl+. не снял выделение');
    });

    testWidgets('Ctrl+L фокусирует область списка', (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      expect(rowFocus(tester, 0)?.hasFocus, isTrue);

      await pressCtrl(tester, LogicalKeyboardKey.keyL);

      final Focus list = tester
          .widget<Focus>(find.byKey(const Key('library-list-focus')));
      expect(list.focusNode?.hasFocus, isTrue,
          reason: 'Ctrl+L не перевёл фокус в область списка');
    });

    testWidgets('F5 запускает переиндексацию (та же цель, что кнопка)',
        (tester) async {
      final facade = FakeFacade(scopes: kFakeBulkScopes,
          total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pumpFrames(tester);

      expect(facade.scanRequests, <String>['start_scan'],
          reason: 'F5 не позвал start_scan');
      expect(find.text(kReindexConfirmTitle), findsNothing,
          reason: 'подтверждение спрошено без идущей работы');
    });

    testWidgets('F5 без права sources называет отказ, как кнопка',
        (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pumpFrames(tester);

      expect(facade.scanRequests, isEmpty,
          reason: 'start_scan ушёл без подписанного права sources (§4)');
      expect(find.textContaining(kScopeDeniedText), findsOneWidget);
    });

    testWidgets('F5 при идущей очереди спрашивает подтверждение',
        (tester) async {
      final facade = FakeFacade(
          scopes: kFakeBulkScopes, stats: statsFixture(queued: 2),
          total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pumpFrames(tester);

      expect(find.text(kReindexConfirmTitle), findsOneWidget,
          reason: 'F5 при идущей очереди не спросил подтверждения');
      expect(facade.scanRequests, isEmpty,
          reason: 'скан стартовал до ответа диалога');
      await tester.tap(find.text(kRescanLabel));
      await pumpFrames(tester);
      expect(facade.scanRequests, <String>['start_scan']);
    });

    testWidgets('F5 при идущем скане: отмена не запускает второй', (tester) async {
      final facade = FakeFacade(
          scopes: kFakeBulkScopes,
          scanState: scanFixture(running: true, done: 1, total: 3),
          total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await tester.sendKeyEvent(LogicalKeyboardKey.f5);
      await pumpFrames(tester);
      expect(find.text(kReindexConfirmTitle), findsOneWidget);

      await tester.tap(find.text(kCancelLabel));
      await pumpFrames(tester);

      expect(facade.scanRequests, isEmpty,
          reason: '«Отмена» в подтверждении не отменила запуск');
      expect(find.text(kReindexConfirmTitle), findsNothing);
    });

    testWidgets('? открывает шпаргалку со всеми клавишами, Esc закрывает',
        (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);

      await pressQuestion(tester);
      await tester.pump();

      expect(find.text(kShortcutHelpTitle), findsOneWidget,
          reason: '`?` не открыл шпаргалку');
      for (final ShortcutBinding binding in kShortcutBindings) {
        expect(find.text(binding.display), findsWidgets,
            reason: 'шпаргалка не назвала клавишу ${binding.display}');
      }
      for (final String description in kShortcutDescriptions.values) {
        expect(find.text(description), findsWidgets,
            reason: 'шпаргалка не назвала команду «$description»');
      }

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 800));

      expect(find.text(kShortcutHelpTitle), findsNothing,
          reason: 'Esc не закрыл шпаргалку');
    });

    testWidgets('Esc закрывает шпаргалку, а не панель под ней',
        (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.tap(find.byKey(const Key('filters-toggle')));
      await tester.pump();
      expect(find.byKey(const Key('filter-status')), findsOneWidget);

      await pressQuestion(tester);
      await tester.pump();
      expect(find.text(kShortcutHelpTitle), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 800));

      expect(find.text(kShortcutHelpTitle), findsNothing);
      expect(find.byKey(const Key('filter-status')), findsOneWidget,
          reason: 'Esc диалога закрыл ещё и панель под ним - ловушка '
              'диалога не удержала клавишу');
    });

    testWidgets('меню закрывается своим Esc, панель фильтров остаётся',
        (tester) async {
      final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0)],
      ]);
      await tester.pumpWidget(OmnistashApp(facade: facade));
      await pumpFrames(tester);
      await tester.tap(find.byKey(const Key('filters-toggle')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('library-menu')));
      await tester.pump();
      expect(find.text(kRescanLabel), findsOneWidget);

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));

      expect(find.text(kRescanLabel), findsNothing,
          reason: 'Esc не закрыл меню');
      expect(find.byKey(const Key('filter-status')), findsOneWidget,
          reason: 'Esc меню добрался до панели фильтров под ним');
    });
  });
}
