import 'dart:ui' show CheckedState;
import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'fake_facade.dart';
import 'fake_player_engine.dart';
import 'harness.dart';
import 'package:flutter/material.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/add_flow.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/dedupe_dialog.dart'
    show kDedupeToolbarLabel, kVerifyButton;
import 'package:omnistash_ui/library_tree.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/migrate_dialog.dart' show kMigrateToolbarLabel;
import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/player_screen.dart';
import 'package:omnistash_ui/repack_dialog.dart' show kRepackToolbarLabel;
import 'package:omnistash_ui/theme.dart';
import 'package:omnistash_ui/video_card.dart';

/// Раскрыть журнал канала статуса: «Подробнее» в подвале.
Future<void> showJournal(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('journal-toggle')));
  await tester.pump();
}

/// Широкое окно: дерево - постоянный рейл (M1), и его виджет существует без
/// гамбургера узкого окна.
void useWideWindow(WidgetTester tester) {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  testWidgets('строки из фасада показаны с подписью статуса', (tester) async {
    final facade = FakeFacade(total: 3, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0), row(1), row(2)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text('Клип 0'), findsOneWidget);
    expect(find.text('Клип 2'), findsOneWidget);
    expect(find.text('в индексе'), findsNWidgets(3),
        reason: 'подпись статуса из app/repo.py STATUS_LABELS не показана');
    expect(facade.calls, contains('list_videos'),
        reason: 'экран не вызвал list_videos - список пришёл не из фасада');
    expect(counterText(tester), '3 из 3',
        reason: 'счётчик показанных строк не равен total из ответа');
  });

  testWidgets('тема приходит из настройки бэкенда, а не из литерала',
      (tester) async {
    final facade = FakeFacade(theme: 'coolors', total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(facade.calls, contains('get_initial'),
        reason: 'экран не прочитал get_initial: тема настройки не применена');
    expect(tester.widget<Scaffold>(find.byType(Scaffold).first).backgroundColor,
        Color(role('coolors', 'bg')),
        reason: 'подложка окна не из роли bg выбранной темы');
  });

  testWidgets('цвет статуса - роль из токенов темы', (tester) async {
    final facade = FakeFacade(theme: 'coolors', total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final style = tester.widget<Text>(find.text('скачано')).style;
    expect(style?.color, Color(role('coolors', 'ok')),
        reason: 'статус downloaded не красится ролью ok из токенов темы');
  });

  testWidgets('высота строки списка - формула токена, не литерал',
      (tester) async {
    final facade = FakeFacade(fontSize: 22.0, total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final list = tester.widget<ListView>(find.byType(ListView).first);
    expect(list.itemExtent, rowHeight(22.0),
        reason: 'ряд не равен формуле max(rowMin, fontSize * rowFactor)');
    expect(list.itemExtent, greaterThan(rowHeight(13.0)),
        reason: 'крупный текст не поднял высоту ряда: подписи обрежутся');
  });

  testWidgets('размер текста из настройки ограничивается границами реестра',
      (tester) async {
    final facade = FakeFacade(fontSize: 90.0, total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final theme = tester.widget<MaterialApp>(find.byType(MaterialApp)).theme!;
    final identity = theme.extension<ThemeIdentity>()!;
    expect(identity.fontSizePx, kFontBounds.sizeMax,
        reason: 'битый размер текста из настройки не ограничен kFontBounds');
    expect(identity.id, 'coolors',
        reason: 'id темы не положен в контекст: роли читаются не из той палитры');
  });

  testWidgets('отказ фасада внутри 200 назван текстом, а не молчит',
      (tester) async {
    final facade = FakeFacade(refusal: 'Ничего не выбрано', total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.textContaining('Отказ: Ничего не выбрано'), findsOneWidget,
        reason: 'экран скрыл отказ фасада: список выглядел пустым успехом');
    expect(find.text('Клип 0'), findsNothing,
        reason: 'при отказе строки не должны рисоваться из подменённых данных');
  });

  testWidgets('вторая страница грузится вызовом с offset', (tester) async {
    final facade = FakeFacade(total: 250, pages: <List<Map<String, Object?>>>[
      List<Map<String, Object?>>.generate(kPageLimit, (i) => row(i)),
      List<Map<String, Object?>>.generate(250 - kPageLimit,
          (i) => row(kPageLimit + i)),
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(counterText(tester), '$kPageLimit из 250',
        reason: 'первая страница не равна kPageLimit: PAGE из app.js не применён');
    // Кнопка следующей страницы строится только когда попадает на экран
    // (ListView.builder виртуализирует): тест прокручивает список drag-ом.
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    expect(find.text('Ещё (${250 - kPageLimit})'), findsOneWidget,
        reason: 'total больше loaded: экрана без пути к следующей странице нет');
    await tester.tap(find.text('Ещё (${250 - kPageLimit})'));
    await pumpFrames(tester);

    expect(counterText(tester), '250 из 250',
        reason: 'вторая страница не добавлена - offset не передан');
    expect(facade.calls.where((name) => name == 'list_videos').length, 2,
        reason: 'пагинация не сделала второй вызов list_videos');
  });

  testWidgets('семантика строки называет её целиком и выбор', (tester) async {
    final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0), row(1)],
    ]);
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.bySemanticsLabel('Клип 0, в индексе, Канал 0, 2:05, видео, '
        'обложка есть'), findsOneWidget,
        reason: 'строка не названа целиком - AT передаёт только имя');
    // Space - выбор (канон клавиатуры строк), карточку не открывает.
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);

    // Чекбокс строки отмечен (эквивалент checked у `.row-check` канона);
    // ListTile больше не рисуется: строка собрана из ячеек грида
    // (grid_cells.dart), поэтому выбор читается через Semantics, а не
    // через виджет списка. Первый чекбокс - строка 0: подписи чекбоксов
    // одинаковы по канону (`Выбрать строку`), точный finder без .first
    // дал бы «Finder returned more than one element» (факт прогона теста).
    // isChecked в этом SDK возвращает CheckedState (dart:ui) - сверка
    // перечислением, notBool нет (факт компиляции теста: toBoolOrNull не
    // определён для CheckedState; isSelected остаётся TriState bool).
    expect(tester.getSemantics(find.bySemanticsLabel('Выбрать строку').first).flagsCollection.isChecked, CheckedState.isTrue,
        reason: 'чекбокс строки не отмечен - выбор не передан в Semantics.checked');
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'Space открыл карточку: выбор должен переключаться, а не '
            'показывать диалог (ui_src/app.js: чекбокс не открывает карточку)');
    final rowFlags = tester.getSemantics(find.bySemanticsLabel(
        'Клип 0, в индексе, Канал 0, 2:05, видео, обложка есть')).flagsCollection;
    // Tristate не экспортируется публично, поэтому выбор читается
    // преобразованием в bool - тот же приём, что в самом Flutter.
    expect(rowFlags.isSelected.toBoolOrNull(), true,
        reason: 'Semantics.selected не выставлен - AT не скажет «выбрано»');
    expect(rowFlags.isButton, true,
        reason: 'строка не активна как кнопка - с AT одиночное действие потеряно');
    await showJournal(tester);
    final liveLabel = 'журнал: мок: запись журнала';
    expect(find.bySemanticsLabel(liveLabel), findsOneWidget,
        reason: 'журнал не назван текстом записи - AT не объявит изменение');
    final liveFlags = tester.getSemantics(find.bySemanticsLabel(liveLabel)).flagsCollection;
    expect(liveFlags.isLiveRegion, true,
        reason: 'журнал не живый регион (эквивалент aria-live)');
    handle.dispose();
  });

  testWidgets('одинарный клик открывает карточку, двойной - плеер',
      (tester) async {
    final facade = FakeFacade(total: 2, video: videoFixture(0,
        files: <Map<String, Object?>>[videoFile('D:\\media\\clip0.mp4')]),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    final opener = FakeOpener();
    final engine = FakePlaybackEngine();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: opener,
        engineFactory: () async => (engine: engine, textureId: null)));
    await pumpFrames(tester);

    // Одиночный жест: карточка (GestureDetector различает жесты, двойной
    // побеждает одинарный - канон app.js различает их таймером 240 мс).
    await tester.tap(find.text('Клип 0'));
    await tester.pump();
    await tester.pump(kDoubleTapTimeout);
    await pumpFrames(tester);
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'одинарный клик не открыл карточку: список не имеет пути к деталям');
    expect(facade.videoRequests, <Object?>[0],
        reason: 'карточка не прочитана через get_video с id строки');

    await tester.tap(find.byTooltip('Закрыть'));
    await pumpFrames(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'выход карточки не закрыл диалог');
    expect(opener.opened, isEmpty,
        reason: 'закрытие карточки не должно открывать адрес молча');
    expect(opener.files, isEmpty,
        reason: 'закрытие карточки не должно открывать файл молча');

    // Двойной жест - плеер, карточка не открывается (dblclick в app.js:3415).
    await tester.tap(find.text('Клип 1'));
    await tester.pump(const Duration(milliseconds: 80));
    await tester.tap(find.text('Клип 1'));
    await tester.pump();
    await tester.pump(kDoubleTapTimeout);
    await pumpFrames(tester);
    expect(find.byType(PlayerScreen), findsOneWidget,
        reason: 'двойной клик не открыл встроенный плеер Choreia');
    expect(engine.opened.single.url, facade.mediaUrl(1),
        reason: 'плеер открыл не адрес байтов дорожки из get_video (/media)');
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'двойной клик открыл карточку вместо плеера');
  });

  testWidgets('Enter - карточка, Ctrl+Enter - плеер', (tester) async {
    final facade = FakeFacade(total: 2, video: videoFixture(0,
        files: <Map<String, Object?>>[videoFile('D:\\media\\clip0.mp4')]),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    final opener = FakeOpener();
    final engine = FakePlaybackEngine();
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: opener,
        engineFactory: () async => (engine: engine, textureId: null)));
    await pumpFrames(tester);

    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await pumpFrames(tester);
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'Enter не открыл карточку (канон: Enter - карточка)');
    // Enter не трогает выбор: строка названа через Semantics (ListTile
    // больше не рисуется - грид ячеек шага 4).
    final rowFlags = tester.getSemantics(find.bySemanticsLabel(
        'Клип 0, в индексе, Канал 0, 2:05, видео, обложка есть')).flagsCollection;
    expect(rowFlags.isSelected.toBoolOrNull(), false,
        reason: 'Enter не должен менять выбор строки');

    await tester.tap(find.byTooltip('Закрыть'));
    await pumpFrames(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'карточка не закрылась выходом');

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await pumpFrames(tester);
    expect(find.byType(PlayerScreen), findsOneWidget,
        reason: 'Ctrl+Enter не открыл встроенный плеер');
    expect(engine.opened.single.url, facade.mediaUrl(1),
        reason: 'плеер не получил адрес дорожки из get_video');
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'Ctrl+Enter открыл карточку вместо плеера');
    handle.dispose();
  });

  testWidgets('плеер без права read называет отказ и не открывает файл',
      (tester) async {
    final facade = FakeFacade(total: 1, scopes: <String>['watch'],
        video: videoFixture(0,
            files: <Map<String, Object?>>[videoFile('D:\\media\\clip0.mp4')]),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0, status: 'downloaded', label: 'скачано')],
        ]);
    final opener = FakeOpener();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: opener));
    await pumpFrames(tester);

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await pumpFrames(tester);

    expect(opener.files, isEmpty,
        reason: 'файл открыт без права read: путь читает get_video, и клиент '
            'обязан подписать отказ до вызова');
    expect(facade.videoRequests, isEmpty,
        reason: 'get_video вызван без права read - сервер ответил бы 403 молча');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n (http.scope)');
  });

  testWidgets('права не прочитаны - отказ назван, плеер не открывается',
      (tester) async {
    final facade = FakeFacade(total: 1, accessRefusal: kUnpairedText,
        video: videoFixture(0), pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    final opener = FakeOpener();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: opener));
    await pumpFrames(tester);

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await pumpFrames(tester);

    expect(opener.files, isEmpty,
        reason: 'цель подписана при непрочитанных правах: молчаливое открытие '
            'выглядит как доступ, которого нет');
    expect(find.textContaining(kUnpairedText), findsOneWidget,
        reason: 'непрочитанные права названы причиной привязки (i18n http.pairing)');
    expect(find.textContaining('whoami'), findsNothing,
        reason: 'подмена фасада не должна печатать имя цели в интерфейсе');
  });

  testWidgets('плеер называет отказ: нет целой видеодорожки',
      (tester) async {
    final noFile = FakeFacade(total: 1, video: videoFixture(0),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    final engine = FakePlaybackEngine();
    await tester.pumpWidget(OmnistashApp(facade: noFile, opener: FakeOpener(),
        engineFactory: () async => (engine: engine, textureId: null)));
    await pumpFrames(tester);

    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await pumpFrames(tester);
    expect(find.byType(PlayerScreen), findsOneWidget,
        reason: 'маршрут плеера не открылся');
    expect(engine.opened, isEmpty,
        reason: 'движок открыт, хотя целой видеодорожки нет');
    expect(find.textContaining('целой видеодорожки нет'), findsOneWidget,
        reason: 'отсутствие файла не названо - плеер выглядел бы пустым экраном');
  });

  testWidgets('«Файл журнала» зовёт нативную цель журнала и называет отказ',
      (tester) async {
    final facade = FakeFacade(total: 0);
    final opener = FakeOpener();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: opener));
    await pumpFrames(tester);

    await tester.tap(find.text('Файл журнала'));
    await pumpFrames(tester);
    expect(opener.logOpens, 1,
        reason: '«Файл журнала» не позвал нативную цель open_log');
    expect(find.textContaining('Журнал: C:\\Users\\A\\AppData\\Local\\'
        'Omnistash\\omnistash.log'), findsOneWidget,
        reason: 'успех open_log не назвал путь (канон «Журнал: <path>»)');

    final failing = FakeOpener(failure: 'журнал не открыт: ассоциация не найдена');
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: failing));
    await pumpFrames(tester);
    await tester.tap(find.text('Файл журнала'));
    await pumpFrames(tester);
    expect(find.textContaining('ассоциация не найдена'), findsOneWidget,
        reason: 'отказ open_log проглочен: человек не знает, почему журнал '
            'не открылся');
  });

  testWidgets('без сервера список называет причину, а не пустую библиотеку',
      (tester) async {
    await tester.pumpWidget(const OmnistashApp(facade: null));
    await pumpFrames(tester);

    expect(find.textContaining('Сервер не запущен'), findsOneWidget,
        reason: 'отсутствие слушателя названо, а не показано как пустая библиотека');
    expect(find.text('Клип 0'), findsNothing,
        reason: 'без фасада строки не должны появляться из подменённых данных');
    expect(find.textContaining('тема:'), findsOneWidget,
        reason: 'экран не называет, какая палитра применена без сервера');
  });

  testWidgets('переиндексация: цель, полоса хода из poll и отмена',
      (tester) async {
    final facade = FakeFacade(scopes: kFakeBulkScopes);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    // Редкие цели живут в меню «⋯», а не постоянным рядом (M1).
    expect(find.text(kRescanLabel), findsNothing,
        reason: 'меню закрыто - цель скана не должна висеть в toolbar');
    await tester.tap(find.byKey(const Key('library-menu')));
    await tester.pump();
    expect(find.text(kRescanLabel), findsOneWidget);
    expect(find.text(kScanCancelLabel), findsNothing,
        reason: '«Отмена» видна без идущего скана (канон hidden)');
    await tester.tap(find.text(kRescanLabel));
    await pumpFrames(tester);
    expect(facade.scanRequests, <String>['start_scan'],
        reason: 'кнопка не позвала start_scan');

    facade.scanState = scanFixture(
        running: true, done: 2, total: 10, path: r'D:\Видео');
    await pumpFrames(tester);
    await tester.pump();
    expect(find.text('Переиндексация 2 / 10 · D:\\Видео'), findsOneWidget,
        reason: 'ход скана done/total и путь не показаны из poll');
    await tester.tap(find.byKey(const Key('library-menu')));
    await tester.pump();
    expect(find.text(kScanCancelLabel), findsOneWidget);

    await tester.tap(find.text(kScanCancelLabel));
    await pumpFrames(tester);
    expect(facade.scanRequests, <String>['start_scan', 'stop_scan'],
        reason: '«Отмена» не позвала stop_scan');
  });

  testWidgets('пропавшее поле scan не стирает прочитанный ход',
      (tester) async {
    final facade = FakeFacade(scopes: kFakeBulkScopes,
        scanState: scanFixture(running: true, done: 4, total: 8));
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text('Переиндексация 4 / 8'), findsOneWidget);
    // Ответ без поля scan: непрочитанное не выдаётся за «скана нет» (§8).
    facade.scanUnread = true;
    await pumpFrames(tester);
    expect(find.text('Переиндексация 4 / 8'), findsOneWidget,
        reason: 'отсутствие поля scan превратило ход в пустоту');
  });

  testWidgets('сводка скана после прогона показана полосой', (tester) async {
    final facade = FakeFacade(scopes: kFakeBulkScopes,
        scanState: scanFixture(
            done: 12, total: 12, summary: 'Готово: скан 12 файлов'));
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text('Готово: скан 12 файлов'), findsOneWidget,
        reason: 'сводка сервера после скана не показана');
  });

  testWidgets('без права sources скан не стартует, отказ назван',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    await tester.tap(find.byKey(const Key('library-menu')));
    await tester.pump();
    await tester.tap(find.text(kRescanLabel));
    await pumpFrames(tester);
    expect(facade.scanRequests, isEmpty,
        reason: 'start_scan ушёл без подписанного права sources (§4)');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget);
  });

  testWidgets('«Добавить» открывает флоу добавления источника',
      (tester) async {
    final facade = FakeFacade();
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    // Кнопка toolbar, а не одноимённая цель пустого пула в списке.
    await tester.tap(find.descendant(
        of: find.byTooltip(kAddSourceTip),
        matching: find.text(kAddSourceLabel)));
    await pumpFrames(tester);
    expect(find.byType(AddSourceDialog), findsOneWidget,
        reason: 'кнопка «Добавить» не открыла диалог флоу');
  });

  testWidgets('пустой пул: подпись и кнопка добавления источника',
      (tester) async {
    final facade = FakeFacade(total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text(kLibraryPoolEmpty), findsOneWidget,
        reason: 'пустой пул не назван подписью - пустое место выглядит ответом');
    await tester.tap(find.byKey(const Key('empty-pool-add')));
    await pumpFrames(tester);
    expect(find.byType(AddSourceDialog), findsOneWidget,
        reason: 'кнопка пустого пула не открыла флоу добавления');
  });

  testWidgets('пустой фильтр: «Ничего не найдено» и сброс', (tester) async {
    final facade = FakeFacade(total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.enterText(
        find.byKey(const Key('library-search')), 'нет такого');
    await tester.pump(const Duration(milliseconds: kSearchDebounceMs));
    await tester.pump();

    expect(find.text(kLibraryNoMatches), findsOneWidget,
        reason: 'пустой результат фильтра не назван подписью канона');
    final Finder reset = find.byKey(const Key('reset-filters'));
    await tester.ensureVisible(reset);
    await tester.pump();
    await tester.tap(reset);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: kSearchDebounceMs));

    expect(find.text(kLibraryNoMatches), findsNothing,
        reason: 'сброс фильтров не вернул полный список');
    expect(
        tester
            .widget<TextField>(find.byKey(const Key('library-search')))
            .controller!
            .text,
        '',
        reason: 'поле поиска не очищено сбросом');
    expect(facade.listRequests.last['query'], '');
  });

  testWidgets('ответ без rows назван непрочитанным, а не пустой библиотекой',
      (tester) async {
    final facade = FakeFacade(total: 0, listNoRows: true);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text(kRowsUnread), findsOneWidget,
        reason: 'ответ без rows не назван - пустота выдана за прочитанную');
    expect(find.text(kLibraryPoolEmpty), findsNothing,
        reason: 'непрочитанный список показан пустым пулом (§8)');
  });

  testWidgets('один канал статуса: журнал раскрывается, заглушек пустоты нет',
      (tester) async {
    final facade = FakeFacade(total: 0, logs: <String>['строка журнала']);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text('действий пока не было'), findsNothing,
        reason: 'заглушка пустого ответа вернулась в подвал');
    expect(find.text('журнал пуст'), findsNothing,
        reason: 'заглушка пустого журнала вернулась в подвал');
    expect(find.text('строка журнала'), findsNothing,
        reason: 'журнал показан до раскрытия - панель не сворачивается');
    await showJournal(tester);
    expect(find.text('строка журнала'), findsOneWidget,
        reason: '«Подробнее» не раскрыло журнал');
    await tester.tap(find.byKey(const Key('journal-toggle')));
    await tester.pump();
    expect(find.text('строка журнала'), findsNothing,
        reason: '«Свернуть» не свернуло журнал');
  });

  testWidgets('неизменившийся снимок poll не перестраивает дерево и список',
      (tester) async {
    useWideWindow(tester);
    final facade = FakeFacade(
      total: 2,
      tree: <String, Object?>{
        'pool': <String, Object?>{'total': 2},
        'channels': <Object?>[],
      },
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(0), row(1)],
      ],
    );
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await showJournal(tester);

    final LibraryTree treeBefore =
        tester.widget<LibraryTree>(find.byType(LibraryTree));
    final ListView listBefore =
        tester.widget<ListView>(find.byType(ListView).first);
    final Text journalBefore =
        tester.widget<Text>(find.text('мок: запись журнала'));

    // Следующий тик: фасад отвечает тем же снимком (новые Map того же
    // содержимого) - ни одна подпись не обязана перестраиваться.
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();

    expect(identical(tester.widget<LibraryTree>(find.byType(LibraryTree)),
            treeBefore), isTrue,
        reason: 'тик poll перестроил дерево при том же снимке');
    expect(identical(tester.widget<ListView>(find.byType(ListView).first),
            listBefore), isTrue,
        reason: 'тик poll перестроил список при том же снимке');
    expect(identical(tester.widget<Text>(find.text('мок: запись журнала')),
            journalBefore), isTrue,
        reason: 'тик poll перестроил строку журнала без новой записи');
  });

  testWidgets('новая запись журнала перестраивает только журнал',
      (tester) async {
    useWideWindow(tester);
    final logs = <String>['мок: запись журнала'];
    final facade = FakeFacade(total: 1, logs: logs,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await showJournal(tester);

    final LibraryTree treeBefore =
        tester.widget<LibraryTree>(find.byType(LibraryTree));
    final ListView listBefore =
        tester.widget<ListView>(find.byType(ListView).first);

    logs.add('вторая запись');
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();

    expect(find.text('вторая запись'), findsOneWidget,
        reason: 'новая запись журнала не показана - подпись потеряла обновление');
    expect(identical(tester.widget<LibraryTree>(find.byType(LibraryTree)),
            treeBefore), isTrue,
        reason: 'запись журнала перестроила дерево');
    expect(identical(tester.widget<ListView>(find.byType(ListView).first),
            listBefore), isTrue,
        reason: 'запись журнала перестроила список');
  });

  testWidgets('изменённый снимок дерева перестраивает дерево, не список',
      (tester) async {
    useWideWindow(tester);
    final tree = <String, Object?>{
      'pool': <String, Object?>{'total': 1},
      'channels': <Object?>[],
    };
    final facade = FakeFacade(total: 1, tree: tree,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final LibraryTree treeBefore =
        tester.widget<LibraryTree>(find.byType(LibraryTree));
    final ListView listBefore =
        tester.widget<ListView>(find.byType(ListView).first);

    tree['pool'] = <String, Object?>{'total': 3};
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();

    final LibraryTree treeAfter =
        tester.widget<LibraryTree>(find.byType(LibraryTree));
    expect(identical(treeAfter, treeBefore), isFalse,
        reason: 'изменённый снимок дерева не дошёл до дерева - обновление потеряно');
    expect(treeAfter.tree?['pool'], <String, Object?>{'total': 3});
    expect(identical(tester.widget<ListView>(find.byType(ListView).first),
            listBefore), isTrue,
        reason: 'изменение дерева перестроило список строк');
  });

  testWidgets('строки списка: стабильные ключи и высота между тиками poll',
      (tester) async {
    final logs = <String>['мок: запись журнала'];
    final facade = FakeFacade(total: 2, logs: logs,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final Finder first = find.byKey(const ValueKey<String>('row-0'));
    expect(first, findsOneWidget,
        reason: 'строка списка без стабильного ключа по id');
    final Element element = tester.element(first);
    final Size size = tester.getSize(first);
    expect(size.height, rowHeight(13.0),
        reason: 'высота строки не itemExtent списка (формула токена)');

    logs.add('вторая запись');
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();
    expect(identical(tester.element(first), element), isTrue,
        reason: 'тик poll пересоздал элемент строки');
    expect(tester.getSize(first), size,
        reason: 'раскладка строки изменилась от poll');

    // Полная перестройка страницы (выбор строки Space) - ключ держит элемент.
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);
    expect(identical(tester.element(first), element), isTrue,
        reason: 'перестройка страницы пересоздала строку с тем же id');
    expect(tester.getSize(first), size,
        reason: 'выбор строки изменил высоту ряда');
  });

  // -- неоморфный материал и веяния панели ------------------------------------

  testWidgets('шапка колонок - плоскость: тон surface-2, без пары теней',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final Finder plane =
        find.byKey(const ValueKey<String>('library-head-plane'));
    expect(plane, findsOneWidget, reason: 'шапка колонок не отмечена плоскостью');
    final BoxDecoration decoration =
        tester.widget<DecoratedBox>(plane).decoration as BoxDecoration;
    final ThemeData theme = Theme.of(tester.element(plane));
    expect(decoration.color, theme.colorScheme.surfaceContainerLow,
        reason: 'шапка не на тоне --surface-2 канона (.grid-head)');
    expect(decoration.boxShadow, anyOf(isNull, isEmpty),
        reason: 'шапка получила тень - колонки должны быть плоскостью');
  });

  testWidgets('строка плоская: hover и selected - подсветка и полоса, без тени',
      (tester) async {
    final facade = FakeFacade(total: 2, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0), row(1)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    final BuildContext context = tester.element(find.byType(ListView));
    final String themeId = themeIdOf(context);
    final ThemeData theme = Theme.of(context);

    BoxDecoration surfaceOf(int id) => tester
        .widget<DecoratedBox>(find.byKey(ValueKey<String>('row-surface-$id')))
        .decoration as BoxDecoration;

    expect(surfaceOf(0).color, Colors.transparent,
        reason: 'строка в покое закрашена своим тоном вместо плоскости панели');
    expect(surfaceOf(0).boxShadow, anyOf(isNull, isEmpty),
        reason: 'строка в покое несёт тень');

    final TestGesture mouse =
        await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer(location: Offset.zero);
    addTearDown(mouse.removePointer);
    await mouse.moveTo(
        tester.getCenter(find.byKey(const ValueKey<String>('row-1'))));
    await tester.pump();
    expect(surfaceOf(1).color, roleColor(themeId, 'hover'),
        reason: 'hover не взял роль --hover');
    expect(surfaceOf(1).boxShadow, anyOf(isNull, isEmpty),
        reason: 'hover вырастил тень на строке виртуального списка');

    await mouse.moveTo(Offset.zero);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    expect(surfaceOf(0).color, roleColor(themeId, 'selected'),
        reason: 'выбор не взял роль --selected');
    expect(surfaceOf(0).boxShadow, anyOf(isNull, isEmpty),
        reason: 'выбранная строка несёт тень вместо плоской полосы');
    final Border border = surfaceOf(0).border! as Border;
    expect(border.left.color, theme.colorScheme.primary,
        reason: 'левая полоса выбора не accent (канон .row.picked)');
    expect(border.left.width, kMetrics.s1,
        reason: 'ширина полосы выбора - литерал, а не шаг kMetrics');
    expect(border.bottom.color, theme.colorScheme.outlineVariant,
        reason: 'разделитель строки не --line канона');
  });

  testWidgets('нижняя панель действий - raised-поверхность и короткий вход сдвигом',
      (tester) async {
    final facade = FakeFacade(total: 1, pages: <List<Map<String, Object?>>>[
      <Map<String, Object?>>[row(0)],
    ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();

    final Finder bar = find.byType(LibraryActionBar);
    expect(bar, findsOneWidget, reason: 'панель действий не появилась');
    final NeumorphicSurface surface = tester.widget<NeumorphicSurface>(
        find.descendant(of: bar, matching: find.byType(NeumorphicSurface)).first);
    expect(surface.depth, NeumorphicDepth.raised,
        reason: 'панель действий не выпуклая поверхность');
    final MotionSlide slide = tester.widget<MotionSlide>(
        find.ancestor(of: bar, matching: find.byType(MotionSlide)));
    expect(slide.duration, MotionName.medium,
        reason: 'вход панели не короткий из шкалы motion.dart');
  });

  testWidgets('скан: ход в строке статуса, прогресс кита', (tester) async {
    final facade = FakeFacade(
        scopes: kFakeBulkScopes,
        scanState: scanFixture(
            running: true, done: 2, total: 10, path: r'D:\Видео'));
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.text('Переиндексация 2 / 10 · D:\\Видео'), findsOneWidget);
    // Отдельной полосы над списком больше нет (M1): ход читается строкой
    // статуса, а прогресс живёт в ней же.
    final Finder progress = find.byKey(const Key('scan-status-progress'));
    expect(progress, findsOneWidget, reason: 'ход скана не в строке статуса');
    expect(tester.widget<NeumorphicProgress>(progress).value, closeTo(0.2, 1e-9),
        reason: 'процент хода не из done/total канона');
    expect(find.byType(LinearProgressIndicator), findsNothing,
        reason: 'Material-полоса осталась рядом с неоморфной');
  });

  testWidgets('сетка плиток - один вдавленный колодец, а не тень на плитке',
      (tester) async {
    final facade = FakeFacade(total: 2,
        settingsExtra: <String, Object?>{'view_mode': 'grid'},
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    final Finder grid = find.byType(GridView);
    expect(grid, findsOneWidget);
    final NeumorphicSurface well = tester.widget<NeumorphicSurface>(
        find.ancestor(of: grid, matching: find.byType(NeumorphicSurface)).first);
    expect(well.depth, NeumorphicDepth.inset,
        reason: 'сетка плиток лежит на плоскости без колодца региона');
  });

  testWidgets('reduced motion: вход панели и прогресса без кадров анимации',
      (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    final facade = FakeFacade(total: 1,
        scopes: kFakeBulkScopes,
        scanState: scanFixture(running: true, done: 1, total: 4),
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();

    Duration tweenDuration<T>(Finder root) => tester
        .widget<TweenAnimationBuilder<T>>(find.descendant(
            of: root, matching: find.byType(TweenAnimationBuilder<T>)))
        .duration;

    expect(
        tweenDuration<Offset>(find.ancestor(
            of: find.byType(LibraryActionBar),
            matching: find.byType(MotionSlide))),
        Duration.zero,
        reason: 'reduced motion не выключил вход панели действий');
    // Прогресс скана - статичная полоса кита в строке статуса: при reduced
    // motion не остаётся ни одного кадра анимации.
    final Finder progress = find.byKey(const Key('scan-status-progress'));
    expect(progress, findsOneWidget);
    expect(
        find.descendant(
            of: progress, matching: find.byType(TweenAnimationBuilder<double>)),
        findsNothing,
        reason: 'reduced motion оставил анимацию прогресса');
  });

  // -- M1 UX-аудита: рейл дерева, одна панель, меню toolbar ------------------

  testWidgets('M1: левый рейл дерева сворачивается кнопкой и возвращается',
      (tester) async {
    useWideWindow(tester);
    final facade = FakeFacade(total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    expect(find.byType(LibraryTree), findsOneWidget,
        reason: 'на широком окне дерево не стоит постоянным рейлом');
    expect(tester.getSize(find.byType(LibraryTree)).width,
        lessThanOrEqualTo(kTreeRailWidth),
        reason: 'рейл шире названной ширины');

    await tester.tap(find.byKey(const Key('tree-toggle')));
    await tester.pump();
    expect(find.byType(LibraryTree), findsNothing,
        reason: 'кнопка не свернула рейл дерева');

    await tester.tap(find.byKey(const Key('tree-toggle')));
    await tester.pump();
    expect(find.byType(LibraryTree), findsOneWidget,
        reason: 'рейл не вернулся второй кнопкой');
  });

  testWidgets('M1: одна нижняя панель действий и один селект хранилища',
      (tester) async {
    useWideWindow(tester);
    final facade = FakeFacade(total: 2,
        scopes: kFakeBulkScopes,
        storages: <Map<String, Object?>>[storage('main')],
        defaultStorage: 'main',
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);
    await tester.tap(find
        .descendant(of: find.byType(ListView), matching: find.byType(Checkbox))
        .first);
    await pumpFrames(tester);

    final Finder bar = find.byType(LibraryActionBar);
    expect(bar, findsOneWidget, reason: 'панель действий не появилась');
    expect(
        find.descendant(
            of: bar, matching: find.byType(DropdownButton<String>)),
        findsOneWidget,
        reason: 'в нижней панели не один селект хранилища');
    expect(find.descendant(of: bar, matching: find.byKey(const Key('sel-download'))),
        findsOneWidget,
        reason: 'цель выделения не в нижней панели');
  });

  testWidgets('M1: меню toolbar держит пять канонных операций',
      (tester) async {
    useWideWindow(tester);
    final facade = FakeFacade(total: 0);
    await tester.pumpWidget(OmnistashApp(facade: facade));
    await pumpFrames(tester);

    await tester.tap(find.byKey(const Key('library-menu')));
    await tester.pump();
    for (final String label in <String>[
      kRescanLabel,
      kVerifyButton,
      kRepackToolbarLabel,
      kDedupeToolbarLabel,
      kMigrateToolbarLabel,
    ]) {
      expect(find.text(label), findsOneWidget,
          reason: 'операция «$label» потеряна из меню toolbar');
    }
  });
}
