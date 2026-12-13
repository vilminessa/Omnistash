/// Адаптивность экрана настроек (master-detail, аудит M2) и его карточек:
/// окно 600x500 (самое узкое - навигация выпадающим списком сверху), 800x600,
/// 900x700 и 1200x800 при масштабе текста 1.5 и 2.0. Проверяется то, что видит
/// человек: каждая секция открывается без переполнений (в тесте RenderFlex
/// overflow - это провал, отдельного перехвата не нужно), длинные значения
/// хранилищ, ключей и аккаунтов остаются видны, к последней секции можно
/// доскроллить и выбрать её из списка, Tab не теряет фокус, кольцо фокуса
/// рисуется, а высокая контрастность и reduced motion не меняют раскладку.
library;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/account_card.dart';
import 'package:omnistash_ui/neumorphism.dart';
import 'package:omnistash_ui/serve_card.dart';
import 'package:omnistash_ui/settings.dart';
import 'package:omnistash_ui/storages_card.dart';
import 'package:omnistash_ui/theme.dart';

import 'fake_facade.dart';

/// Окна из задачи: от самого узкого к широкому.
const List<Size> kAdaptiveSizes = <Size>[
  Size(600, 500),
  Size(800, 600),
  Size(900, 700),
  Size(1200, 800),
];

/// Пороги крупного текста из задачи (1.0 - базовая проверка широкой строки
/// в отдельном тесте выравнивания).
const List<double> kAdaptiveScales = <double>[1.5, 2.0];

/// Длинное хранилище: метка без короткой шапки и путь в несколько папок -
/// оба значения должны читаться целиком, а не обрезаться.
const Map<String, Object?> kLongStorage = <String, Object?>{
  'id': 'st-long',
  'label': 'Внешний архив на 4 ТБ (Seagate Expansion, переезд с D:)'
      ' - очень длинное название хранилища',
  'path': r'D:\Видео\Очень длинный путь\с вложенными папками\'
      r'и ещё одной папкой\архив 2024-2025\финальная папка',
  'status': 'active',
  'enabled': 1,
  'available': 1,
  'free_bytes': 987654321,
};

/// Снимок аккаунтов и предупреждений сервера: длинная почта, пустая метка,
/// длинные примечание и предупреждение браузера.
Map<String, Object?> longAccountState() => <String, Object?>{
  'accounts': <Map<String, Object?>>[
    <String, Object?>{
      'id': 'a1',
      'label': 'very.long.account.label.with.many.parts@example-subdomain'
          '.example.com',
      'since': 1720000000,
    },
    <String, Object?>{'id': 'a2', 'label': '', 'since': 1720000000},
  ],
  'note': 'Замечание сервера: длинный текст с подробностями о том, почему '
      'куки не применились и что делать дальше - очень длинная строка без '
      'переносов в данных, но текст должен переноситься.',
  'browser_warning': 'Предупреждение: браузер с App-Bound Encryption не даёт '
      'экспортировать куки - Chrome/Edge v127+, используйте Firefox.',
};

/// Снимок слушателя: длинный адрес, примечание, ошибка и ключи со скоупами.
Map<String, Object?> longServeState() => <String, Object?>{
  'running': true,
  'url': 'https://192.168.100.200:1001',
  'mode': 'wildcard',
  'allowlist': '192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12',
  'consent': true,
  'note': 'Длинное примечание сервера о слушателе и о том, что доступ '
      'разрешён только в локальной сети и что порт вне зоны DPI.',
  'problem': 'mdns не поднялся: имя хоста не разрешается - слушатель '
      'доступен только по адресу',
  'count': 2,
  'pairing': <String, Object?>{
    'active': 1,
    'expires_at': DateTime.now().add(const Duration(minutes: 9))
        .millisecondsSinceEpoch ~/ 1000,
    'wrong_attempts': 4,
  },
  'tokens': <Map<String, Object?>>[
    <String, Object?>{
      'id': 't1',
      'label': 'Длинная метка ключа от ноутбука в другой комнате',
      'scopes': <String>['read', 'watch', 'queue', 'mark', 'sources'],
      'created_at': '2026-11-15T10:00:00',
    },
  ],
};

const List<String> _allScopes = <String>[
  'read', 'watch', 'queue', 'mark', 'sources', 'mesh', 'accounts',
  'server_config',
];

FakeFacade adaptiveFacade() => FakeFacade(
      scopes: _allScopes,
      storages: <Map<String, Object?>>[kLongStorage],
      accountState: longAccountState(),
      ffmpegState: <String, Object?>{
        'found': true,
        'path': r'C:\Users\vilmi\AppData\Local\Omnistash\bin\ffmpeg.exe',
        'running': 0,
      },
      refreshState: <String, Object?>{
        'running': false,
        'summary': 'Сводка сервера: обновлено 1234 из 43210 видео, '
            'ошибок 12 - очень длинная строка сводки без переносов.',
      },
    );

/// Секции зеркала в порядке первого появления (hidden не считаются) - список
/// для обхода формы, независимый от навигации карточки.
List<String> schemaSections() {
  final List<String> out = <String>[];
  for (final Map<String, Object?> entry in kSettingsFields) {
    if (entry['hidden'] == true) continue;
    final String section = entry['section'] as String;
    if (section.isEmpty || out.contains(section)) continue;
    out.add(section);
  }
  return out;
}

String sectionTitle(String section) =>
    kSettingsSectionTitles[section] ?? section;

/// Открыть секцию в любой форме: на широком окне - пункт рельсы (редкие -
/// после раскрытия группы), на узком - элемент выпадающего списка (пункт
/// меню лежит в оверлее последним). Перед открытием списка поиск сужается до
/// подписи секции: меню строит элементы лениво, и последние пункты длинного
/// списка ещё не существуют, пока до них не прокрутили.
Future<void> openSection(WidgetTester tester, String section) async {
  final Finder dropdown =
      find.byKey(const ValueKey<String>('settings-section-dropdown'));
  if (dropdown.evaluate().isNotEmpty) {
    await tester.enterText(
        find.byKey(const ValueKey<String>('settings-search')),
        sectionTitle(section));
    await tester.pump();
    await tester.tap(dropdown);
    await tester.pumpAndSettle();
    final Finder item = find.text(sectionTitle(section)).last;
    await tester.ensureVisible(item);
    await tester.pump();
    await tester.tap(item);
    await tester.pumpAndSettle();
    return;
  }
  final Finder item =
      find.byKey(ValueKey<String>('settings-nav-$section'));
  if (item.evaluate().isEmpty &&
      kSettingsAdvancedSections.contains(section)) {
    final Finder toggle =
        find.byKey(const ValueKey<String>('settings-advanced'));
    await tester.ensureVisible(toggle);
    await tester.pump();
    await tester.tap(toggle);
    await tester.pump();
  }
  final Finder navItem =
      find.byKey(ValueKey<String>('settings-nav-$section'));
  await tester.ensureVisible(navItem);
  await tester.pump();
  await tester.tap(navItem);
  await tester.pump();
}

/// Кадры без pumpAndSettle: у карточек живые опросы и таймеры хода.
Future<void> _frames(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
}

/// Подмена окна и масштаба текста: тот же приём, что у задач адаптивности -
/// view.physicalSize при devicePixelRatio 1 и MediaQuery(textScaler).
Future<void> pumpAdaptive(
  WidgetTester tester,
  Widget child, {
  required Size size,
  required double scale,
  bool highContrast = false,
  bool reduceMotion = false,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme('coolors'),
    home: MediaQuery(
      data: MediaQueryData(
        size: size,
        textScaler: TextScaler.linear(scale),
        highContrast: highContrast,
        disableAnimations: reduceMotion,
      ),
      child: Scaffold(body: child),
    ),
  ));
  await _frames(tester);
}

String _describe(Size size, double scale) =>
    '${size.width.toInt()}x${size.height.toInt()} @$scale';

void main() {
  for (final Size size in kAdaptiveSizes) {
    for (final double scale in kAdaptiveScales) {
      testWidgets(
          'экран настроек ${_describe(size, scale)}: master-detail без переполнений',
          (tester) async {
        await pumpAdaptive(
            tester,
            SettingsHome(
                facade: adaptiveFacade(),
                settings: const <String, Object?>{'theme': 'coolors'}),
            size: size,
            scale: scale);
        // Форма раскладки: широкое окно - рельса навигации, узкое - список
        // сверху; справа всегда одна прокручиваемая секция.
        final bool wide = size.width >= kSettingsWideWidth;
        expect(find.byKey(const ValueKey<String>('settings-nav-scroll')),
            wide ? findsOneWidget : findsNothing);
        expect(
            find.byKey(const ValueKey<String>('settings-section-dropdown')),
            wide ? findsNothing : findsOneWidget);
        expect(find.byKey(const ValueKey<String>('settings-detail-stack')),
            findsOneWidget);
        // Каждая секция зеркала открывается и её строки не переполняются.
        for (final String section in schemaSections()) {
          await openSection(tester, section);
          expect(find.byKey(const ValueKey<String>('settings-detail-stack')),
              findsOneWidget,
              reason: 'секция $section не открылась');
        }
        // Лица и «О программе» - тоже пункты навигации.
        await openSection(tester, kSettingsFacesSection);
        await openSection(tester, kSettingsAboutSection);
        expect(find.byKey(const ValueKey<String>('open-about')),
            findsOneWidget);
      });
    }
  }

  testWidgets('хранилище: длинные метка и путь при 600x500 @2.0 видны',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'sources'],
      storages: <Map<String, Object?>>[kLongStorage],
    );
    await pumpAdaptive(
        tester, SingleChildScrollView(child: StoragesCard(facade: facade)),
        size: const Size(600, 500), scale: 2.0);
    // Обе подписи состояния на месте: строка переносится, а не теряет их.
    expect(find.text(kStateAvailable), findsOneWidget);
    expect(find.textContaining(kFreeSuffix), findsOneWidget);
    // Путь виден и строкой, и в поле правки - оба места читаемы.
    expect(find.text(kLongStorage['path'] as String), findsWidgets);
  });

  testWidgets('хранилище: на широком окне состояние и место остаются справа',
      (tester) async {
    final facade = FakeFacade(scopes: const <String>['read', 'sources']);
    await pumpAdaptive(
        tester, SingleChildScrollView(child: StoragesCard(facade: facade)),
        size: const Size(1200, 800), scale: 1.0);
    // spaceBetween: короткая метка слева, состояние и место - у правого края.
    expect(tester.getTopLeft(find.text(kStateAvailable)).dx, greaterThan(600));
    expect(tester.getTopRight(find.textContaining(kFreeSuffix)).dx,
        closeTo(1200, 1));
  });

  testWidgets('доступ: длинное состояние, код и ключи при 600x500 @2.0',
      (tester) async {
    final facade = FakeFacade(
      httpMode: true,
      serverSide: true,
      scopes: const <String>['read', 'server_config'],
      serveState: longServeState(),
      pairBegin: <String, Object?>{
        'code': '123456',
        'format': 'digits',
        'expires_at': DateTime.now().add(const Duration(minutes: 9))
            .millisecondsSinceEpoch ~/ 1000,
        'scopes': <String>['read', 'watch', 'queue', 'mark', 'sources'],
      },
    );
    await pumpAdaptive(
        tester, SingleChildScrollView(child: ServeAccessCard(facade: facade)),
        size: const Size(600, 500), scale: 2.0);
    await tester.ensureVisible(find.text(kServeRefresh));
    await tester.pump();
    await tester.tap(find.text(kServeRefresh));
    await _frames(tester);
    expect(find.textContaining('192.168.100.200'), findsOneWidget);
    await tester.ensureVisible(find.text(kPairBegin));
    await tester.pump();
    await tester.tap(find.text(kPairBegin));
    await _frames(tester);
    // Код назван и сводкой, и строкой кода со скоупами.
    expect(find.textContaining('123456'), findsWidgets);
  });

  testWidgets('аккаунты: длинная почта и предупреждения при 600x500 @2.0',
      (tester) async {
    final facade = FakeFacade(
      scopes: const <String>['read', 'accounts'],
      accountState: longAccountState(),
    );
    await pumpAdaptive(
        tester, SingleChildScrollView(child: AccountCard(facade: facade)),
        size: const Size(600, 500), scale: 2.0);
    expect(
        find.textContaining('very.long.account.label'), findsOneWidget);
    expect(find.textContaining('App-Bound Encryption'), findsOneWidget);
  });

  testWidgets('прокрутка: «О программе» достижимо при 600x500 @2.0',
      (tester) async {
    await pumpAdaptive(tester, SettingsHome(facade: adaptiveFacade()),
        size: const Size(600, 500), scale: 2.0);
    // Узкое окно: пункт выбирается из выпадающего списка (поиск сужает его
    // до одного пункта - длинный список на 500 px прокручивается).
    await tester.enterText(
        find.byKey(const ValueKey<String>('settings-search')), 'О программе');
    await _frames(tester);
    await openSection(tester, kSettingsAboutSection);
    final Finder about = find.byKey(const ValueKey<String>('open-about'));
    await tester.ensureVisible(about);
    await tester.pump();
    final Rect rect = tester.getRect(about);
    expect(rect.top, greaterThanOrEqualTo(0));
    expect(rect.bottom, lessThanOrEqualTo(500));
    // Подпись перехода не обрезана многоточием: на 2.0 она переносится.
    expect(
        tester
            .renderObject<RenderParagraph>(find.text('О программе и лицензии'))
            .didExceedMaxLines,
        isFalse);
  });

  testWidgets('фокус: кольцо видно, Tab не теряет фокус при 600x500',
      (tester) async {
    await pumpAdaptive(tester, SettingsHome(facade: adaptiveFacade()),
        size: const Size(600, 500), scale: 1.0);
    // Кольцо фокуса поля поиска: тот же ключ, что у кита (узкое окно -
    // рельсы навигации нет, фокус начинается с поиска).
    final Finder search = find.byKey(const ValueKey<String>('settings-search'));
    await tester.tap(search);
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const ValueKey<String>(kNeumorphicFocusRingKey)),
        findsOneWidget);
    // Tab идёт вперёд и не теряет фокус в дереве экрана.
    for (int i = 0; i < 8; i++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
      expect(FocusManager.instance.primaryFocus?.context, isNotNull,
          reason: 'Tab потерял фокус на шаге $i');
    }
  });

  testWidgets('высокая контрастность и reduced motion не ломают раскладку',
      (tester) async {
    await pumpAdaptive(
        tester, SettingsHome(facade: adaptiveFacade()),
        size: const Size(600, 500),
        scale: 2.0,
        highContrast: true,
        reduceMotion: true);
    expect(find.byKey(const ValueKey<String>('settings-section-dropdown')),
        findsOneWidget);
    expect(find.byKey(const ValueKey<String>('settings-detail-stack')),
        findsOneWidget);
  });
}
