/// Дерево библиотеки и панель папки (W6): виджет-тесты на снимок poll.tree,
/// выбор области и четыре операции папки (collection_create/rename/delete/
/// edit). Формы запросов сверяются с каноном app.js и app/api/library.py, а не
/// «по ощущению»: FakeFacade пишет проводку.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/bulk_bar.dart'
    show kAcceptLabel, kApplyLabel, BulkDialog;
import 'package:omnistash_ui/first_run.dart' show kWizardLater;
import 'package:omnistash_ui/library_tree.dart';
import 'package:omnistash_ui/library_view.dart'
    show kLibraryEmptyText, kLibraryFilterNone, kPageLimit, kPollIntervalMs;
import 'package:omnistash_ui/motion.dart';
import 'package:omnistash_ui/neumorphism.dart';

import 'fake_facade.dart';
import 'harness.dart';

/// PNG 1x1 в форме data-URI бэкенда (`app/gui.py: _thumb_data_uri`): аватар
/// приходит тем же декодером, что обложка (`decodeThumbDataUri`).
const String kChannelAvatarPngUri =
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1Pe'
    'AAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC';

/// Снимок repo.tree той же формы, что отдаёт сервер (app/repo.py: tree):
/// пул со счётчиком, канал, плейлист, папка и узел медиатеки (id/name/preset -
/// счётчика у неё в дереве нет: COUNT живёт в libraries_list).
/// `channelHasAvatar` добавляет поле канала из контракта с бэкендом
/// (`has_avatar`), не выдавая его за уже пришедшее, когда параметр не задан.
Map<String, Object?> treeFixture({bool? channelHasAvatar}) => <String, Object?>{
  'pool': <String, Object?>{'total': 12},
  'channels': <Map<String, Object?>>[
    <String, Object?>{
      'id': 2, 'title': 'Канал А', 'total': 5, 'downloaded': 3,
      'has_avatar': ?channelHasAvatar,
    },
  ],
  'playlists': <Map<String, Object?>>[
    <String, Object?>{
      'id': 3, 'title': 'Плейлист Б', 'total': 4, 'downloaded': 4,
    },
  ],
  'collections': <Map<String, Object?>>[
    collection('4', 'Папка А', total: 7),
  ],
  'libraries': <Map<String, Object?>>[
    <String, Object?>{
      'id': 5, 'name': 'Медиатека В', 'preset': 'mixed',
    },
  ],
};

/// Строка `libraries_list` (app/repo.py: id, name, preset, filter, sort,
/// position, created_at, updated_at, total) - фильтр пуст, если не задан.
Map<String, Object?> library(int id, String name,
        {int total = 0, Map<String, Object?>? filter, String? error}) =>
    <String, Object?>{
      'id': id,
      'name': name,
      'preset': 'mixed',
      'filter': filter ?? <String, Object?>{},
      'sort': null,
      'position': id,
      'total': total,
      'error': ?error,
    };

Future<void> pumpLibrary(WidgetTester tester, FakeFacade facade,
    {bool expandGroups = true}) async {
  // Широкое окно: дерево - постоянный рейл (M1), а не выезжающая панель
  // узкого окна, и все группы видны без гамбургера.
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(OmnistashApp(facade: facade));
  await pumpFrames(tester);
  if (!expandGroups) return;
  // Группы по умолчанию свёрнуты, кроме текущей области: тест раскрывает
  // нужные ему группы тем же кликом, что человек.
  for (final String group in <String>[
    kTreeChannelsLabel,
    kTreePlaylistsLabel,
    kTreeCollectionsLabel,
  ]) {
    // hitTestable, а не голый find.text: оверлей первого запуска (список
    // хранилищ пуст) перекрывает дерево барьером, и тап по группе под ним
    // промахивался. Недоступную группу раскроет openCollection, когда тест
    // закроет оверлей, - кликать сквозь барьер тест не должен.
    final Finder finder = find.text(group).hitTestable();
    if (finder.evaluate().isEmpty) continue;
    await tester.tap(finder);
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));
  }
}

/// Тап по цели в прокручиваемой шапке: дерево и панель папки живут в верхней
/// полосе (она прокручивается, когда окно ниже), поэтому цель сначала
/// показывается, как её показал бы человек.
Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await pumpFrames(tester);
}

Future<void> openCollection(WidgetTester tester) async {
  // Группа папок могла остаться свёрнутой (например, оверлей первого
  // запуска перекрыл первичное раскрытие) - раскрываем её тем же кликом.
  if (find.text('Папка А').evaluate().isEmpty) {
    await tapVisible(tester, find.text(kTreeCollectionsLabel));
  }
  await tapVisible(tester, find.text('Папка А'));
}

/// Узел дерева по подписи: полоса чипсов называет медиатеку тем же именем
/// (счётчик приходит только из libraries_list), и `find.text` был бы
/// неоднозначен.
Finder treeNode(String label) =>
    find.descendant(of: find.byType(LibraryTree), matching: find.text(label));

void main() {
  testWidgets('дерево рисует области poll.tree со счётчиками канона',
      (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 9),
        ]);
    await pumpLibrary(tester, facade);

    for (final String group in <String>[
      kTreePoolLabel, kTreeChannelsLabel, kTreePlaylistsLabel,
      kTreeCollectionsLabel, kTreeLibrariesLabel,
    ]) {
      expect(find.text(group), findsOneWidget,
          reason: 'группа дерева «$group» не нарисована');
    }
    expect(find.bySemanticsLabel('Пул, 12'), findsOneWidget,
        reason: 'счётчик пула не прочитан из tree.pool.total');
    expect(find.bySemanticsLabel('Канал А, 3/5'), findsOneWidget,
        reason: 'канал назван без скачано/всего (канон item: done/total)');
    expect(find.bySemanticsLabel('Плейлист Б, 4'), findsOneWidget,
        reason: 'у плейлиста done == total - одна подпись, как канон');
    expect(find.bySemanticsLabel('Папка А, 7'), findsOneWidget,
        reason: 'счётчик папки не из collection_list total');
    expect(find.bySemanticsLabel('Медиатека В, 9'), findsOneWidget,
        reason: 'счётчик медиатеки не из libraries_list total');
    handle.dispose();
  });

  testWidgets('счётчик медиатеки в дереве - из libraries_list, не из дерева',
      (tester) async {
    final handle = tester.ensureSemantics();
    final Map<String, Object?> tree = treeFixture();
    // Старое поле count дерево больше не отдаёт: даже если оно придёт,
    // узел его не читает - счётчик называет libraries_list.
    ((tree['libraries'] as List).first as Map<String, Object?>)['count'] = 99;
    final facade = FakeFacade(tree: tree, total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 4),
        ]);
    await pumpLibrary(tester, facade);

    expect(find.bySemanticsLabel('Медиатека В, 4'), findsOneWidget,
        reason: 'узел не взял счётчик из libraries_list');
    expect(find.bySemanticsLabel('Медиатека В, 99'), findsNothing,
        reason: 'узел прочитал count из снимка дерева - источник раздвоился');
    handle.dispose();
  });

  testWidgets('отказ libraries_list в дереве - не ноль, а текст полосы',
      (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        librariesRefusal: 'база занята');
    await pumpLibrary(tester, facade);

    expect(
        find.descendant(
            of: find.byType(LibraryTree),
            matching: find.bySemanticsLabel('Медиатека В')),
        findsOneWidget,
        reason: 'непрочитанный счётчик выдан за число или узел пропал');
    expect(find.bySemanticsLabel('Медиатека В, 0'), findsNothing,
        reason: 'отказ libraries_list выдан за ноль строк (§8)');
    expect(find.textContaining('медиатеки не прочитаны: база занята'),
        findsOneWidget,
        reason: 'отказ libraries_list не назван текстом');
    handle.dispose();
  });

  testWidgets('смена статусов пула перечитывает libraries_list',
      (tester) async {
    final Map<String, Object?> tree = treeFixture();
    final facade = FakeFacade(tree: tree, total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 9),
        ]);
    await pumpLibrary(tester, facade);
    final int before =
        facade.calls.where((String name) => name == 'libraries_list').length;

    // Скан добавил строки / загрузка сменила статус: дерево отдаёт новый
    // снимок пула, а счётчики медиатек живут в libraries_list - он
    // перечитывается, чтобы чипсы не отставали.
    tree['pool'] = <String, Object?>{
      'total': 13,
      'by_status': <String, Object?>{'downloaded': 1, 'known': 12},
    };
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();
    await pumpFrames(tester);

    expect(facade.calls.where((String name) => name == 'libraries_list').length,
        greaterThan(before),
        reason: 'счётчики медиатек не перечитаны после изменения статусов');
  });

  testWidgets('узлы дерева держат стабильные ключи между тиками poll',
      (tester) async {
    final handle = tester.ensureSemantics();
    final tree = treeFixture();
    final facade = FakeFacade(tree: tree, total: 0);
    await pumpLibrary(tester, facade);

    final Finder pool = find.byKey(const ValueKey<String>('tree-pool:'));
    expect(pool, findsOneWidget, reason: 'у узла пула нет стабильного ключа');
    final Element before = tester.element(pool);
    final Size size = tester.getSize(pool);

    // Новый снимок того же дерева (счётчик изменился) перестраивает узлы.
    tree['pool'] = <String, Object?>{'total': 13};
    await tester.pump(const Duration(milliseconds: kPollIntervalMs));
    await tester.pump();

    expect(find.bySemanticsLabel('Пул, 13'), findsOneWidget,
        reason: 'изменённый счётчик пула не дошёл до подписи');
    expect(identical(tester.element(pool), before), isTrue,
        reason: 'новый снимок пересоздал элемент узла с тем же id');
    expect(tester.getSize(pool), size,
        reason: 'перестройка изменила раскладку узла дерева');
    handle.dispose();
  });

  testWidgets('аватар канала рисуется при has_avatar и не спрашивается дважды',
      (tester) async {
    final facade = FakeFacade(
      tree: treeFixture(channelHasAvatar: true),
      total: 0,
      channelAvatars: <String, String>{'2': kChannelAvatarPngUri},
    );
    await pumpLibrary(tester, facade);
    // Права приходят ответом whoami: аватар спрашивается, когда они уже
    // прочитаны, - лишний кадр отдаёт ответ виджету.
    await tester.pump();

    expect(facade.channelAvatarRequests, <int>[2],
        reason: 'аватар спрошен не для той строки или повторно после poll');
    expect(
        find.descendant(
            of: find.byType(LibraryTree), matching: find.byType(Image)),
        findsOneWidget,
        reason: 'data-URI аватара не нарисован картинкой');
    expect(
        find.descendant(
            of: find.byType(LibraryTree), matching: find.text(kTreeChannelIcon)),
        findsNothing,
        reason: 'глиф остался рядом с аватаром');
  });

  testWidgets('без has_avatar строка остаётся глифом и аватар не спрашивается',
      (tester) async {
    final facade = FakeFacade(
      tree: treeFixture(channelHasAvatar: false),
      total: 0,
      channelAvatars: <String, String>{'2': kChannelAvatarPngUri},
    );
    await pumpLibrary(tester, facade);

    expect(facade.channelAvatarRequests, isEmpty,
        reason: 'аватар спрошен у строки без has_avatar');
    expect(find.text(kTreeChannelIcon), findsOneWidget,
        reason: 'глиф канала пропал без аватара');
    expect(
        find.descendant(
            of: find.byType(LibraryTree), matching: find.byType(Image)),
        findsNothing,
        reason: 'картинка нарисована без has_avatar');
  });

  testWidgets('отказ фасада аватара не ломает строку - тихий глиф',
      (tester) async {
    final facade = FakeFacade(
      tree: treeFixture(channelHasAvatar: true),
      total: 0,
      channelAvatarRefusal: 'нет права read',
    );
    await pumpLibrary(tester, facade);
    await tester.pump();

    expect(tester.takeException(), isNull,
        reason: 'отказ get_channel_avatar уронил дерево');
    expect(facade.channelAvatarRequests, <int>[2]);
    expect(find.text('Канал А'), findsOneWidget,
        reason: 'строка канала пропала из дерева');
    expect(find.text(kTreeChannelIcon), findsOneWidget,
        reason: 'отказ не откатился на глиф');
  });

  testWidgets('непрочитанное дерево названо, а не пустыми группами',
      (tester) async {
    final facade = FakeFacade(total: 0);
    await pumpLibrary(tester, facade);

    expect(find.text(kTreeUnread), findsOneWidget,
        reason: 'молчание poll не названо - пустое дерево выглядело бы пустой библиотекой');
    expect(find.text(kTreeNoChannels), findsNothing,
        reason: 'непрочитанное выдано за «нет каналов» (§8)');
  });

  testWidgets('пустые группы названы подписями канона', (tester) async {
    final facade = FakeFacade(total: 0, tree: <String, Object?>{
      'pool': <String, Object?>{'total': 0},
      'channels': <Object?>[],
      'playlists': <Object?>[],
      'collections': <Object?>[],
      'libraries': <Object?>[],
    });
    await pumpLibrary(tester, facade);

    expect(find.text(kTreeNoChannels), findsOneWidget);
    expect(find.text(kTreeNoPlaylists), findsOneWidget);
    expect(find.text(kTreeNoCollections), findsOneWidget);
    expect(find.text(kTreeNoLibraries), findsOneWidget);
  });

  testWidgets('поле группы, которого нет в снимке, названо непрочитанным',
      (tester) async {
    final facade = FakeFacade(total: 0, tree: <String, Object?>{
      'pool': <String, Object?>{'total': 1},
      // остальные поля не пришли - ответ неполный.
    });
    await pumpLibrary(tester, facade);

    expect(find.text('${kTreeFieldUnreadPrefix}channels'), findsOneWidget);
    expect(find.text(kTreeNoChannels), findsNothing,
        reason: 'отсутствующее поле выдано за пустой список (§8)');
  });

  testWidgets('группа дерева сворачивается и раскрывается', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);
    expect(find.text('Канал А'), findsOneWidget,
        reason: 'группа по умолчанию не раскрыта');

    await tester.tap(find.text(kTreeChannelsLabel));
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));
    expect(find.text('Канал А'), findsNothing,
        reason: 'строка осталась видимой после сворачивания группы');
    expect(find.text('Канал А', skipOffstage: false), findsOneWidget,
        reason: 'свёрнутая группа потеряла строки - кэш аватара пропал бы');

    await tester.tap(find.text(kTreeChannelsLabel));
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));
    expect(find.text('Канал А'), findsOneWidget,
        reason: 'строка не вернулась после раскрытия группы');
  });

  testWidgets('по умолчанию открыта только группа текущей области',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade, expandGroups: false);

    // Область пула не живёт ни в одной группе - открыты «Медиатеки»,
    // остальные группы свёрнуты (M1: дерево не занимает весь экран).
    expect(find.text('Медиатека В'), findsOneWidget,
        reason: 'группа медиатек не открыта по умолчанию');
    expect(find.text('Канал А'), findsNothing,
        reason: 'группа каналов открыта, хотя область - пул');
    expect(find.text('Плейлист Б'), findsNothing,
        reason: 'группа плейлистов открыта, хотя область - пул');
    expect(find.text('Папка А'), findsNothing,
        reason: 'группа папок открыта, хотя область - пул');

    // Переход в папку открывает её группу (снимок области меняется).
    await tester.tap(find.text(kTreeCollectionsLabel));
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));
    await tapVisible(tester, find.text('Папка А'));
    expect(find.text('Папка А'), findsWidgets,
        reason: 'выбранная папка потерялась из дерева после смены области');
  });

  testWidgets('reduced motion сворачивает группу в одном кадре',
      (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    await tester.tap(find.text(kTreeChannelsLabel));
    await tester.pump();

    expect(find.text('Канал А'), findsNothing,
        reason: 'при reduced motion группа не свернулась сразу');
    final AnimatedRotation rotation = tester.widget<AnimatedRotation>(
        find.descendant(
            of: find.byKey(const ValueKey<String>('tree-group-channels')),
            matching: find.byType(AnimatedRotation)));
    expect(rotation.duration, Duration.zero,
        reason: 'при reduced motion осталась анимация поворота шеврона');
  });

  testWidgets('заголовок группы называет раскрытие семантикой',
      (tester) async {
    final handle = tester.ensureSemantics();
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    expect(
        tester
            .getSemantics(find.bySemanticsLabel(kTreeChannelsLabel))
            .flagsCollection
            .isExpanded
            .toBoolOrNull(),
        true,
        reason: 'раскрытая группа не названа expanded для AT');

    await tester.tap(find.text(kTreeChannelsLabel));
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));

    expect(
        tester
            .getSemantics(find.bySemanticsLabel(kTreeChannelsLabel))
            .flagsCollection
            .isExpanded
            .toBoolOrNull(),
        false,
        reason: 'свёрнутая группа не названа collapsed для AT');
    handle.dispose();
  });

  testWidgets('дерево - одна неоморфная плоскость, строки плоские',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    // Панель, по секции на группу и «+» коллекций/медиатек: тень держат они,
    // а не строки.
    expect(find.byType(NeumorphicSurface), findsNWidgets(7));
    for (final String key in <String>[
      'tree-pool:', 'tree-channel:2', 'tree-playlist:3',
    ]) {
      expect(
          find.descendant(
              of: find.byKey(ValueKey<String>(key)),
              matching: find.byType(NeumorphicSurface)),
          findsNothing,
          reason: 'строка $key получила тень - строки остаются плоскими');
    }

    NeumorphicSurface groupSurface(String group) =>
        tester.widget<NeumorphicSurface>(find
            .descendant(
                of: find.byKey(ValueKey<String>('tree-group-$group')),
                matching: find.byType(NeumorphicSurface))
            .first);
    expect(groupSurface('channels').depth, NeumorphicDepth.inset,
        reason: 'раскрытая группа не вдавлена');

    await tester.tap(find.text(kTreeChannelsLabel));
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));
    expect(groupSurface('channels').depth, NeumorphicDepth.raised,
        reason: 'свёрнутая группа осталась вдавленной');
  });

  testWidgets('фокус строки виден кольцом, Enter открывает область',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    final Finder row = find.byKey(const ValueKey<String>('tree-channel:2'));
    final InkWell ink = tester.widget<InkWell>(
        find.descendant(of: row, matching: find.byType(InkWell)));
    ink.focusNode!.requestFocus();
    await tester.pump();

    final Container ring = tester.widget<Container>(
        find.byKey(const ValueKey<String>('tree-focus-channel:2')));
    expect(ring.decoration, isNotNull,
        reason: 'фокус строки не нарисован кольцом');

    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await pumpFrames(tester);
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'channel', 'id': 2},
        reason: 'Enter на строке не открыл область');
  });

  testWidgets('Space на заголовке группы сворачивает её', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    // Первый InkWell группы - сам заголовок: содержимое идёт после него.
    final InkWell header = tester.widget<InkWell>(find
        .descendant(
            of: find.byKey(const ValueKey<String>('tree-group-channels')),
            matching: find.byType(InkWell))
        .first);
    header.focusNode!.requestFocus();
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    await tester.pump(motionDuration(MotionName.medium));

    expect(find.text('Канал А'), findsNothing,
        reason: 'Space на заголовке не свернул группу');
  });

  testWidgets('длинная группа раскрывается без анимации высоты',
      (tester) async {
    final Map<String, Object?> tree = treeFixture();
    tree['channels'] = List<Map<String, Object?>>.generate(
        21,
        (int i) => <String, Object?>{
              'id': i,
              'title': 'Канал $i',
              'total': 1,
              'downloaded': 0,
            });
    final facade = FakeFacade(tree: tree, total: 0);
    await pumpLibrary(tester, facade);

    AnimatedSize sizeOf(String group) => tester.widget<AnimatedSize>(
        find.descendant(
            of: find.byKey(ValueKey<String>('tree-group-$group')),
            matching: find.byType(AnimatedSize)));
    expect(
        find.descendant(
            of: find.byKey(const ValueKey<String>('tree-group-channels')),
            matching: find.byType(AnimatedSize)),
        findsNothing,
        reason: '21 строка анимируется высотой - кадр на layout всего списка');
    expect(sizeOf('playlists').duration, motionDuration(MotionName.medium),
        reason: 'короткая группа потеряла короткую анимацию');
  });

  testWidgets('выбор узла отдаёт область в list_videos', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    expect(facade.scopeRequests.first, <String, Object?>{'type': 'pool'},
        reason: 'первый запрос списка не подписан областью пула');

    await tapVisible(tester, find.text('Канал А'));
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'channel', 'id': 2},
        reason: 'выбор канала не изменил scope list_videos');

    await tapVisible(tester, treeNode('Медиатека В'));
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'library', 'id': 5},
        reason: 'выбор медиатеки не изменил scope list_videos');
  });

  testWidgets('выбор папки показывает панель с именем и N связей',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    expect(find.text(kCollectionAddSelected), findsNothing,
        reason: 'панель папки видна вне области коллекции (канон hidden)');

    await openCollection(tester);

    expect(find.text('Папка «Папка А» · 7 строк'), findsOneWidget,
        reason: 'заголовок панели не повторяет updateCollectionBar канона');
    expect(
        find.descendant(
            of: find.byType(LibraryActionBar),
            matching: find.byType(NeumorphicSurface)),
        findsOneWidget,
        reason: 'панель папки осталась плоской Material-полосой');
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'collection', 'id': 4},
        reason: 'выбор папки не изменил scope list_videos');
  });

  testWidgets('создание папки шлёт collection_create и открывает её',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);

    await tapVisible(tester, find.byTooltip(kCollectionCreateTip));
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionNameDialog),
            matching: find.byType(TextField)),
        'Новая папка');
    await tester.tap(find.text(kCollectionCreateAccept));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_create');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'name': 'Новая папка'},
        reason: 'тело collection_create не {name} (app/api/library.py)');
    expect(find.text('Новая папка'), findsOneWidget,
        reason: 'дерево не перечитано после создания папки');
    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'collection', 'id': 5},
        reason: 'новая папка не открыта (канон ставит scope на созданную)');
  });

  testWidgets('переименование шлёт collection_rename с id и именем',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionRenameLabel));
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionNameDialog),
            matching: find.byType(TextField)),
        'Папка Б');
    await tester.tap(find.text(kCollectionRenameAccept));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_rename');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'name': 'Папка Б'},
        reason: 'тело collection_rename не {id, name} (app/api/library.py)');
    expect(find.text('Папка Б'), findsOneWidget,
        reason: 'имя папки не обновилось в дереве после переименования');
  });

  testWidgets('удаление папки спрашивает N и шлёт collection_delete после галки',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionDeleteLabel));
    expect(find.text('Удалить папку «Папка А»?'), findsOneWidget,
        reason: 'диалог не называет папку');
    expect(find.textContaining('Убираются только связи папки (7 строк)'),
        findsOneWidget,
        reason: 'диалог не называет N связей (§3.7)');
    final FilledButton accept = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, kAcceptLabel));
    expect(accept.onPressed, isNull,
        reason: '«Принять» активна до галки - удаление прошло бы по Enter');

    await tester.tap(find.descendant(
        of: find.byType(CollectionDeleteDialog),
        matching: find.byType(Checkbox)));
    await pumpFrames(tester);
    await tester.tap(find.text(kAcceptLabel));
    await pumpFrames(tester);

    expect(facade.collectionRequests.single['name'], 'collection_delete');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4},
        reason: 'тело collection_delete не {id} (app/api/library.py)');
    expect(facade.scopeRequests.last, <String, Object?>{'type': 'pool'},
        reason: 'после удаления папки область не вернулась в пул (канон)');
  });

  testWidgets('добавление выбранных шлёт collection_edit add', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 2,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);
    await tapVisible(tester, find.text(kCollectionAddSelected));

    expect(facade.collectionRequests.single['name'], 'collection_edit');
    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'add': <int>[0]},
        reason: 'тело collection_edit add не {id, add:[id строки]}');
  });

  testWidgets('убрать из папки шлёт collection_edit remove', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await pumpFrames(tester);
    await tapVisible(tester, find.text(kCollectionRemoveLabel));

    expect(facade.collectionRequests.single['request'],
        <String, Object?>{'id': 4, 'remove': <int>[0]},
        reason: 'тело collection_edit remove не {id, remove:[id строки]}');
  });

  testWidgets('без выбранных строк папка называет причину, а не молчит',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddSelected));

    expect(facade.collectionRequests, isEmpty,
        reason: 'пустой выбор ушёл на сервер');
    expect(find.text(kCollectionNoSelection), findsOneWidget,
        reason: 'канон молчал на пустом выборе - здесь причина названа (§8)');
  });

  testWidgets('отказ сервера показан его текстом', (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 0,
        collectionRefusal: 'коллекция «Папка А» уже есть');
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionRenameLabel));
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionNameDialog),
            matching: find.byType(TextField)),
        'Папка А');
    await tester.tap(find.text(kCollectionRenameAccept));
    await pumpFrames(tester);

    expect(find.text('коллекция «Папка А» уже есть'), findsOneWidget,
        reason: 'отказ сервера не назван его текстом (клиент не угадывает)');
  });

  testWidgets('без права sources цель не уходит и отказ назван', (tester) async {
    // Права по умолчанию: read+watch+queue - sources не выдан.
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);

    await tester.tap(find.byTooltip(kCollectionCreateTip));
    await pumpFrames(tester);

    expect(facade.collectionRequests, isEmpty,
        reason: 'без права sources цель ушла на сервер');
    expect(find.textContaining(kScopeDeniedText), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n http.scope');
  });

  // -- заголовок группы медиатек (M1): цели вместо полосы чипсов --------------

  testWidgets('заголовок группы медиатек держит «+ медиатека» и правку текущей',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 9),
        ]);
    await pumpLibrary(tester, facade);

    expect(find.byTooltip(kLibraryCreateLabel), findsOneWidget,
        reason: '«+ медиатека» не переехала в заголовок группы');
    expect(find.byTooltip(kLibraryEditLabel), findsNothing,
        reason: '«Редактировать» видна вне выбранной медиатеки');

    await tapVisible(tester, treeNode('Медиатека В'));
    expect(find.byTooltip(kLibraryEditLabel), findsOneWidget,
        reason: '«Редактировать» не появилась у выбранной медиатеки');
  });

  testWidgets('выбор медиатеки в дереве открывает её область', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 9),
        ]);
    await pumpLibrary(tester, facade);

    await tapVisible(tester, treeNode('Медиатека В'));

    expect(facade.scopeRequests.last,
        <String, Object?>{'type': 'library', 'id': 5},
        reason: 'узел медиатеки не отправил scope в list_videos');
    expect(find.text('Библиотека / Медиатека В'), findsOneWidget,
        reason: 'хлебная крошка не назвала открытую медиатеку');
  });

  testWidgets('узел пула возвращает область и крошку', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0);
    await pumpLibrary(tester, facade);
    await tapVisible(tester, treeNode('Медиатека В'));

    await tapVisible(tester, find.text(kTreePoolLabel));

    expect(facade.scopeRequests.last, <String, Object?>{'type': 'pool'},
        reason: 'узел пула не вернул область пула');
    expect(find.text('Библиотека / Пул'), findsOneWidget,
        reason: 'крошка не вернулась к пулу');
  });

  testWidgets('пустая медиатека называет фильтр, а не пустой экран',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 0, filter: <String, Object?>{
            'version': 1,
            'match': 'all',
            'rules': <Map<String, Object?>>[
              <String, Object?>{
                'field': 'platform', 'op': 'in',
                'values': <String>['youtube'],
              },
            ],
          }),
        ]);
    await pumpLibrary(tester, facade);
    await tapVisible(tester, treeNode('Медиатека В'));

    expect(find.text(kLibraryEmptyText), findsOneWidget,
        reason: 'пустая медиатека не названа - пустой экран выглядит отказом');
    expect(find.textContaining('platform in [youtube]'), findsOneWidget,
        reason: 'фильтр медиатеки не назван: «пусто» не отличить от '
            '«не подходит»');
  });

  testWidgets('пустой фильтр медиатеки назван, а не скрыт', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        libraries: <Map<String, Object?>>[
          library(5, 'Медиатека В', total: 0),
        ]);
    await pumpLibrary(tester, facade);
    await tapVisible(tester, treeNode('Медиатека В'));

    expect(find.textContaining(kLibraryFilterNone), findsOneWidget,
        reason: 'пустой фильтр не назван - непонятно, почему медиатека пуста');
  });

  testWidgets('отказ libraries_list назван текстом, а не пустой полосой',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        librariesRefusal: 'база занята');
    await pumpLibrary(tester, facade);

    expect(find.textContaining('медиатеки не прочитаны: база занята'),
        findsOneWidget,
        reason: 'отказ чтения медиатек проглочен - полоса выглядела бы пустой');
  });

  testWidgets('ответ без списка медиатек назван непрочитанным',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        librariesUnread: true);
    await pumpLibrary(tester, facade);

    expect(find.textContaining('медиатеки не прочитаны: ответ сервера без поля'),
        findsOneWidget,
        reason: 'отсутствие поля выдано за пустой список медиатек (§8)');
  });

  testWidgets('отказ list_videos в медиатеке назван текстом', (tester) async {
    final facade = FakeFacade(tree: treeFixture(), total: 0,
        refusal: 'Медиатека не найдена');
    await pumpLibrary(tester, facade);
    await tapVisible(tester, treeNode('Медиатека В'));

    expect(find.textContaining('Отказ: Медиатека не найдена'), findsOneWidget,
        reason: 'отказ сервера не назван - пустой список выглядел бы успехом');
    expect(find.text(kLibraryEmptyText), findsNothing,
        reason: 'отказ списка выдан за честный пустой результат медиатеки');
  });

  testWidgets('догрузка и перечитывание медиатеки шлют её scope',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), total: 130,
        storages: <Map<String, Object?>>[storage('main')],
        defaultStorage: 'main',
        pages: <List<Map<String, Object?>>>[
          List<Map<String, Object?>>.generate(kPageLimit, (i) => row(i)),
          List<Map<String, Object?>>.generate(10, (i) => row(kPageLimit + i)),
        ]);
    await pumpLibrary(tester, facade);
    await tapVisible(tester, treeNode('Медиатека В'));
    final int mark = facade.scopeRequests.length;

    // Перечитывание: выбор строки и «Скачать» перечитывают загруженные
    // страницы (downloadSelection -> renderGrid(true)).
    await tester.tap(find
        .descendant(of: find.byType(ListView), matching: find.byType(Checkbox))
        .first);
    await pumpFrames(tester);
    // Панель выделения живёт в прокручиваемой шапке: цель показывается, как
    // её показал бы человек (иначе тап попадает в строку под ней).
    await tester.ensureVisible(barButton('Скачать'));
    await tester.pump();
    await tester.tap(barButton('Скачать'));
    await pumpFrames(tester);

    // Догрузка: вторая страница под тем же фильтром.
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    await tester.drag(find.byType(ListView), const Offset(0.0, -2500.0));
    await pumpFrames(tester);
    await tester.tap(find.text('Ещё (10)'));
    await pumpFrames(tester);

    expect(facade.scopeRequests.length, greaterThan(mark + 1),
        reason: 'ни догрузки, ни перечитывания не было - тест потерял вызовы');
    for (final Map<String, Object?>? scope
        in facade.scopeRequests.skip(mark)) {
      expect(scope, <String, Object?>{'type': 'library', 'id': 5},
          reason: 'запрос списка ушёл без scope медиатеки - чужая страница');
    }
  });

  // -- действия папки (W6): «Скачать всё», «Операции…», «В коллекцию…» -------

  testWidgets('«Скачать всё» папки ставит строки папки в очередь',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 0,
        storages: <Map<String, Object?>>[storage('main')],
        defaultStorage: 'main');
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionDownloadAllLabel));

    expect(facade.bulkRequests.single['name'], 'bulk_download');
    expect(facade.bulkRequests.single['request'],
        <String, Object?>{'collection_id': 4, 'storage_id': 'main'},
        reason: '«Скачать всё» не шлёт папку и хранилище (канон col-download '
            '-> downloadSelection, bulkTarget папки app.js:1504-1511)');
    expect(find.textContaining('В очередь: 7 из 7'), findsOneWidget,
        reason: 'сводка выкачки папки не названа каноном');
  });

  testWidgets('«Скачать всё» без хранилища называет отказ канона',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 0, storages: const <Map<String, Object?>>[]);
    await pumpLibrary(tester, facade);
    await tester.tap(find.text(kWizardLater));
    await pumpFrames(tester);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionDownloadAllLabel));

    expect(facade.bulkRequests, isEmpty,
        reason: 'выкачка папки ушла без хранилища');
    expect(find.textContaining('Не выбрано хранилище - добавьте папку в настройках'),
        findsOneWidget,
        reason: 'отказ без хранилища не назван текстом канона (app.js:1565)');
  });

  testWidgets('«Операции…» папки ведут BulkDialog папкой-целью',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionOpsLabel));

    expect(find.text('Операции: папка «Папка А»'), findsOneWidget,
        reason: 'заголовок диалога не назвал папку (bulkLabel канона '
            'app.js:1513-1521)');
    await tester.enterText(
        find.descendant(
            of: find.byType(BulkDialog), matching: find.byType(TextField)).first,
        'папка');
    await tester.tap(find.text(kApplyLabel));
    await pumpFrames(tester);

    expect(facade.bulkRequests.first['name'], 'bulk_tags');
    expect(facade.bulkRequests.first['request'], <String, Object?>{
      'collection_id': 4, 'add': 'папка', 'remove': '',
    }, reason: 'цель папки ушла не с collection_id (канон bulkTarget) или '
        'потеряла поля канона');
  });

  testWidgets('«В коллекцию…» папки добавляет строки папки в выбранную папку',
      (tester) async {
    final facade = FakeFacade(
        tree: treeFixture(), scopes: kFakeBulkScopes, total: 2,
        collections: <Map<String, Object?>>[
          collection('4', 'Папка А', total: 7),
          collection('6', 'Другая', total: 3),
        ],
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0), row(1)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddToLabel));

    expect(find.text(kCollectExistingPrefix), findsOneWidget,
        reason: 'диалог не назвал существующие папки');
    expect(find.text('1) Папка А (7)'), findsOneWidget);
    expect(find.text('2) Другая (3)'), findsOneWidget);
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionPickDialog),
            matching: find.byType(TextField)),
        '2');
    await tester.tap(find.descendant(of: find.byType(CollectionPickDialog), matching: find.text(kCollectPickAccept)));
    await pumpFrames(tester);

    expect(facade.collectionRequests.last['name'], 'collection_edit');
    expect(facade.collectionRequests.last['request'],
        <String, Object?>{'id': 6, 'add': <int>[0, 1]},
        reason: 'номер списка не стал collection_edit add выбранной папки');
    expect(find.text('Добавлено в папку: 2'), findsOneWidget);
  });

  testWidgets('«В коллекцию…» с новым именем создаёт папку и добавляет в неё',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 1,
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddToLabel));
    await tester.enterText(
        find.descendant(
            of: find.byType(CollectionPickDialog),
            matching: find.byType(TextField)),
        'Новая папка');
    await tester.tap(find.descendant(of: find.byType(CollectionPickDialog), matching: find.text(kCollectPickAccept)));
    await pumpFrames(tester);

    expect(
        facade.collectionRequests
            .map((Map<String, Object?> entry) => entry['name']),
        <String>['collection_create', 'collection_edit'],
        reason: 'новое имя не создало папку перед добавлением (канон '
            'collectAdd app.js:2945-2952)');
    expect(facade.collectionRequests.last['request'],
        <String, Object?>{'id': 5, 'add': <int>[0]});
  });

  testWidgets('непрочитанный список папок назван в диалоге, а не пустым',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 1, collectionsRefusal: 'база занята',
        pages: <List<Map<String, Object?>>>[
          <Map<String, Object?>>[row(0)],
        ]);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddToLabel));

    expect(find.textContaining('папки не прочитаны: база занята'), findsOneWidget,
        reason: 'отказ collections_list спрятан - список выглядел бы пустым (§8)');
    expect(find.text(kCollectNoFoldersHint), findsNothing,
        reason: 'отказ выдан за «папок пока нет» (§8)');
  });

  testWidgets('«В коллекцию…» пустой папки называет причину, а не молчит',
      (tester) async {
    final facade = FakeFacade(tree: treeFixture(), scopes: kFakeBulkScopes,
        total: 0);
    await pumpLibrary(tester, facade);
    await openCollection(tester);

    await tapVisible(tester, find.text(kCollectionAddToLabel));

    expect(facade.collectionRequests, isEmpty,
        reason: 'цель ушла без строк');
    expect(find.text(kCollectionNoSelection), findsOneWidget,
        reason: 'пустой набор строк назван причиной, а не молчанием');
  });
}
