/// Адаптивность библиотеки (зона: library_view, grid_cells, tiles,
/// library_tree, bulk_bar): окна 600×500..1600×900, TextScaler 1.0/1.5/2.0,
/// узкая и широкая сетка, дерево и панель выделения.
///
/// Каждый тест проверяет измеренное свойство, а не «выглядит нормально»:
/// переполнение ловится исключением кадра (RenderFlex overflow), цели -
/// размером против kMetrics.targetMin, рост строки под масштаб текста -
/// itemExtent и природной высотой подписи.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/bulk_bar.dart';
import 'package:omnistash_ui/grid_cells.dart';
import 'package:omnistash_ui/library_tree.dart';
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// Окна из задачи: узкое, два средних, широкий и самый широкий breakpoint
/// 900 (канон `max-width: 900px`).
const List<Size> kWindows = <Size>[
  Size(600, 500),
  Size(800, 600),
  Size(900, 700),
  Size(1200, 800),
  Size(1600, 900),
];

/// Снимок repo.tree той же формы, что у сервера: все группы заполнены.
Map<String, Object?> adaptiveTree() => <String, Object?>{
      'pool': <String, Object?>{'total': 12},
      'channels': <Map<String, Object?>>[
        <String, Object?>{
          'id': 2, 'title': 'Канал с очень длинным названием', 'total': 5,
          'downloaded': 3,
        },
      ],
      'playlists': <Map<String, Object?>>[
        <String, Object?>{'id': 3, 'title': 'Плейлист Б', 'total': 4,
          'downloaded': 4},
      ],
      'collections': <Map<String, Object?>>[
        <String, Object?>{'id': 4, 'name': 'Папка А', 'total': 7},
      ],
      'libraries': <Map<String, Object?>>[
        <String, Object?>{'id': 5, 'name': 'Медиатека с длинным названием',
          'preset': 'mixed'},
      ],
    };

/// Фасад с длинным названием первой строки и полным деревом: длинный текст
/// и все узлы - те части, которые ломаются первыми.
FakeFacade adaptiveFacade({int total = 6}) => FakeFacade(
      total: total,
      tree: adaptiveTree(),
      pages: total == 0
          ? const <List<Map<String, Object?>>>[]
          : <List<Map<String, Object?>>>[
              <Map<String, Object?>>[
                for (int i = 0; i < total; i++)
                  <String, Object?>{
                    ...row(i),
                    if (i == 0)
                      'title': 'Очень длинное название клипа, которое не помещается в колонку',
                  },
              ],
            ],
    );

/// Экран библиотеки в окне [size] с масштабом текста [textScale].
/// `tester.view` - физический размер окна; при dpr 1 логический равен ему.
Future<void> pumpLibrary(
  WidgetTester tester,
  Size size, {
  FakeFacade? facade,
  double textScale = 1.0,
  Map<String, Object?> settings = const <String, Object?>{},
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme('coolors'),
    builder: (BuildContext context, Widget? child) => MediaQuery(
      data: MediaQuery.of(context)
          .copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: LibraryHome(
      key: UniqueKey(),
      facade: facade ?? adaptiveFacade(),
      settings: settings,
    ),
  ));
  await pumpFrames(tester);
}

/// Горизонтальная прокрутка полотна списка (не полоса тулбара).
ScrollableState listScroll(WidgetTester tester) =>
    tester.state<ScrollableState>(find
        .descendant(
            of: find.byType(Scrollbar),
            matching: find.byWidgetPredicate((Widget widget) =>
                widget is Scrollable &&
                widget.axisDirection == AxisDirection.right))
        .first);

void main() {
  for (final double scale in <double>[1.0, 1.5, 2.0]) {
    testWidgets('окна от 600×500 до 1600×900 при TextScaler $scale: без переполнений',
        (tester) async {
      for (final Size size in kWindows) {
        await pumpLibrary(tester, size, textScale: scale);
        expect(tester.takeException(), isNull,
            reason: 'переполнение кадра при ${size.width}×${size.height} '
                'и TextScaler $scale');
      }
    });
  }

  testWidgets('плитки всех размеров на узком и широком окне при x2: без переполнений',
      (tester) async {
    for (final String tileSize in <String>['small', 'medium', 'large']) {
      for (final Size size in <Size>[const Size(600, 500), const Size(1600, 900)]) {
        for (final double scale in <double>[1.0, 2.0]) {
          await pumpLibrary(tester, size, textScale: scale, settings: <String, Object?>{
            'view_mode': 'grid',
            'tile_size': tileSize,
          });
          expect(tester.takeException(), isNull,
              reason: 'Column плитки ($tileSize) переполнен при '
                  '${size.width}×${size.height} и TextScaler $scale');
        }
      }
    }
  });

  testWidgets('узкое окно держит канонную ширину колонок, цели ≥ targetMin',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500));
    expect(tester.takeException(), isNull);

    final Finder head = find.byKey(const ValueKey<String>('library-head-plane'));
    final double checkWidth = tester
        .getSize(find
            .descendant(of: head, matching: find.byType(Checkbox))
            .first)
        .width;
    expect(checkWidth, greaterThanOrEqualTo(kMetrics.targetMin),
        reason: 'галка «выбрать всё» сжата ниже targetMin: цель меньше пальца');

    for (final Element element in find
        .descendant(of: head, matching: find.byType(TextButton))
        .evaluate()) {
      final double width = (element.renderObject! as RenderBox).size.width;
      expect(width, greaterThanOrEqualTo(kMetrics.targetMin),
          reason: 'кнопка шапки уже targetMin: подпись не читается, цель теряется');
    }

    final ScrollableState scroll = listScroll(tester);
    expect(scroll.position.viewportDimension, 600);
    expect(scroll.position.maxScrollExtent + 600,
        listMinWidth(const <String, Object?>{}, true),
        reason: 'полотно не равно канонному минимуму ширины колонок');
    expect(scroll.position.maxScrollExtent, greaterThan(0),
        reason: 'узкое окно не прокручивается: колонки сжаты вместо скролла');
  });

  testWidgets('широкое окно 1600 помещает канонный минимум без прокрутки',
      (tester) async {
    await pumpLibrary(tester, const Size(1600, 900));
    // С открытым рейлом списку остаётся 1600-240 - канонный минимум колонок
    // туда не помещается, и горизонтальный скролл честен. Свёрнутый рейл
    // возвращает списку всё окно - тогда скролла быть не должно.
    await tester.tap(find.byKey(const Key('tree-toggle')));
    await tester.pump();
    expect(find.byType(Scrollbar), findsNothing,
        reason: 'на 1600 со свёрнутым деревом канонный минимум колонок '
            'помещается - скролл лишний');
    expect(tester.getSize(find.byType(ListView).first).width, 1600,
        reason: 'строка уже окна без причины: полотно не заняло всю ширину');
  });

  testWidgets('TextScaler растит высоту строки и не обрезает подпись',
      (tester) async {
    await pumpLibrary(tester, const Size(800, 600));
    final double plain =
        tester.widget<ListView>(find.byType(ListView).first).itemExtent!;

    await pumpLibrary(tester, const Size(800, 600), textScale: 2.0);
    final double scaled =
        tester.widget<ListView>(find.byType(ListView).first).itemExtent!;
    expect(scaled, greaterThan(plain),
        reason: 'текст x2 не поднял высоту строки: подпись обрезана');

    // Природная высота подписи против выданной: обрезка была бы меньше.
    final RenderBox text = tester.renderObject(find.text('в индексе').first);
    expect(text.size.height,
        greaterThanOrEqualTo(text.getMaxIntrinsicHeight(double.infinity)),
        reason: 'подпись статуса получила меньше высоты, чем просит текст');
  });

  testWidgets('панель выделения 600×500 x2: цели ≥ targetMin, без переполнения',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500), textScale: 2.0,
        facade: FakeFacade(
          total: 1,
          scopes: kFakeBulkScopes,
          pages: <List<Map<String, Object?>>>[
            <Map<String, Object?>>[row(0)],
          ],
        ));
    await tester.tap(find
        .descendant(of: find.byType(ListView), matching: find.byType(Checkbox))
        .first);
    await pumpFrames(tester);
    expect(tester.takeException(), isNull,
        reason: 'панель целей переполнила кадр при 600×500 и тексте x2');

    expect(find.byType(LibraryActionBar), findsOneWidget);
    final Finder targets = find.descendant(
        of: find.byType(LibraryActionBar),
        matching: find.byWidgetPredicate((Widget widget) =>
            widget is ButtonStyleButton));
    final int targetCount = targets.evaluate().length;
    expect(targetCount, kToolbarBuilt.length,
        reason: 'ряд целей панели не совпал с построенными целями канона');
    for (int i = 0; i < targetCount; i++) {
      final Size size = tester.getSize(targets.at(i));
      expect(size.width, greaterThanOrEqualTo(kMetrics.targetMin));
      expect(size.height, greaterThanOrEqualTo(kMetrics.targetMin));
      await tester.ensureVisible(targets.at(i));
      await tester.pump();
      expect(tester.getRect(targets.at(i)).overlaps(Offset.zero & const Size(600, 500)),
          isTrue,
          reason: 'цель панели не достижима прокруткой шапки');
    }

    final Size storage = tester.getSize(find
        .descendant(
            of: find.byType(LibraryActionBar),
            matching: find.byType(DropdownButton<String>))
        .first);
    expect(storage.width, lessThanOrEqualTo(600),
        reason: 'селект хранилища шире окна: ряд целей переполнится');
  });

  testWidgets('дерево в узком окне: гамбургер выезжает панель, группы сворачиваются',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500), textScale: 2.0);
    expect(find.byType(LibraryTree), findsNothing,
        reason: 'на узком окне дерево занимает место до гамбургера');

    await tester.tap(find.byKey(const Key('tree-toggle')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(LibraryTree), findsOneWidget,
        reason: 'гамбургер не выехал панель дерева');
    expect(tester.getSize(find.byType(LibraryTree)).width,
        lessThanOrEqualTo(kTreeRailWidth),
        reason: 'выехавшая панель шире рейла');

    for (final String group in <String>[
      kTreeChannelsLabel,
      kTreePlaylistsLabel,
      kTreeCollectionsLabel,
      kTreeLibrariesLabel,
    ]) {
      final Finder finder = find.text(group);
      await tester.ensureVisible(finder);
      await tester.pump();
      await tester.tap(finder);
      await tester.pump(const Duration(milliseconds: 300));
      expect(tester.takeException(), isNull,
          reason: 'сворачивание «$group» переполнило кадр');
    }

    // Барьер закрывает панель - список снова единственная поверхность.
    await tester.tap(find.byKey(const Key('tree-drawer-barrier')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(LibraryTree), findsNothing,
        reason: 'барьер не закрыл выезжающую панель');

    final ListView list = tester.widget<ListView>(find.byType(ListView).first);
    expect(tester.getSize(find.byType(ListView).first).height,
        greaterThanOrEqualTo(list.itemExtent!),
        reason: 'список сжался ниже одной строки: дерево съело его');
  });

  testWidgets('пустой список и непрочитанное дерево без переполнений',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500), textScale: 2.0,
        facade: FakeFacade(total: 0, tree: adaptiveTree()));
    expect(tester.takeException(), isNull);

    await pumpLibrary(tester, const Size(600, 500), textScale: 2.0,
        facade: FakeFacade(total: 3, pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1), row(2)],
        ]));
    expect(tester.takeException(), isNull);
    expect(find.byType(LibraryTree), findsNothing,
        reason: 'закрытая панель узкого окна не занимает место');
    await tester.tap(find.byKey(const Key('tree-toggle')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(LibraryTree), findsOneWidget);
  });

  testWidgets('Tab обходит цели при 600×500 x2 и фокус остаётся в окне',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500), textScale: 2.0);
    // Фокус на первой строке (roving focus канона): следующий Tab уходит
    // на строку 1. Строка шире окна, и хвостовое выравнивание обхода
    // уезжало бы к правому краю полотна, пряча название.
    tester
        .widget<Focus>(find.byKey(const ValueKey<String>('row-0')))
        .focusNode!
        .requestFocus();
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    expect(listScroll(tester).position.pixels, 0,
        reason: 'Tab по строке шире окна увёл полотно к правому краю');
    for (int i = 0; i < 16; i++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
      final FocusNode? focus = tester.binding.focusManager.primaryFocus;
      expect(focus, isNotNull, reason: 'Tab $i никуда не привёл фокус');
      final BuildContext? context = focus?.context;
      if (context == null || !context.mounted) continue;
      final RenderObject? object = context.findRenderObject();
      if (object is! RenderBox || !object.hasSize) continue;
      final Rect rect = object.localToGlobal(Offset.zero) & object.size;
      expect(rect.overlaps(Offset.zero & const Size(600, 500)), isTrue,
          reason: 'фокус на шаге $i ушёл за окно: ${focus?.debugLabel} $rect');
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('фокус строки виден: узел семантики помечен focused',
      (tester) async {
    await pumpLibrary(tester, const Size(600, 500));
    tester
        .widget<Focus>(find.byKey(const ValueKey<String>('row-0')))
        .focusNode!
        .requestFocus();
    await tester.pump();
    expect(
        find.byWidgetPredicate((Widget widget) =>
            widget is Semantics &&
            widget.properties.focused == true &&
            (widget.properties.label ?? '')
                .contains('Очень длинное название клипа')),
        findsOneWidget,
        reason: 'фокус строки не объявлен AT (и кольцо рисуется тем же флагом)');
  });
}
