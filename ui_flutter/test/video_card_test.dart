/// Тесты карточки видео (W2, шаг 3): поля из `get_video`, действия по
/// статусу и диалог §3.8 (APG Dialog (Modal)): имя, ловушка Tab на границе
/// focus-scope маршрута, Escape и возврат фокуса на инициатора.
///
/// Фокус читается семантикой (`flagsCollection.isFocused`) - тот же уровень,
/// на котором Narrator объявляет фокус, а не «по внутреннему узлу виджета».

library;

import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/access.dart';
import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/dialog_trap.dart';
import 'package:omnistash_ui/first_run.dart' show kWizardLater;
import 'package:omnistash_ui/library_view.dart';
import 'package:omnistash_ui/player_screen.dart';
import 'package:omnistash_ui/thumb_decode.dart';
import 'package:omnistash_ui/video_card.dart';

import 'fake_facade.dart';
import 'fake_player_engine.dart';

Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 120));
  await tester.pump(Duration(milliseconds: kPollIntervalMs));
}

/// Поиск внутри карточки: экран списка под модальным барьером остаётся в
/// дереве и имеет свои подписи колонок («Статус», «Канал»), поэтому сверка
/// полей карточки ведётся внутри диалога, а не по всему дереву.
Finder _card(Finder finder) =>
    find.descendant(of: find.byType(VideoCardDialog), matching: finder);

/// Тап по контролу карточки: тело диалога прокручивается, и нижние цели
/// (пометки, mesh) сначала показываются - иначе hit-test уходит мимо.
Future<void> _tapCard(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await tester.pump();
}

/// Карточка скачанного видео с локальным файлом, плейлистом и пропадающим
/// файлом обложки - форма `repo.video_detail`.
Map<String, Object?> downloadedVideo() => videoFixture(
      7,
      files: <Map<String, Object?>>[
        videoFile('D:\\media\\clip.mp4'),
        videoFile('D:\\media\\cover.jpg', kind: 'thumbnail', missing: true),
      ],
      playlists: <Map<String, Object?>>[
        <String, Object?>{'title': 'Избранное', 'kind': 'manual', 'position': 3,
          'removed_at': null},
        <String, Object?>{'title': 'Часовой', 'kind': 'uploads', 'position': 1,
          'removed_at': '2026-11-02T00:00:00'},
      ],
    );

Future<void> _openCard(WidgetTester tester, FakeFacade facade, FakeOpener opener,
    {FakePlaybackEngine? engine}) async {
  await tester.pumpWidget(OmnistashApp(
    facade: facade,
    opener: opener,
    engineFactory: engine == null
        ? null
        : () async => (engine: engine, textureId: null),
  ));
  await _pump(tester);
  // Пустой список хранилищ поднимает оверлей первого запуска («Где хранить
  // видео?») - он модальный, поэтому список под ним не нажать: сначала
  // «Настроить позже» (тест про карточку, а не про оверлей).
  if (find.text(kWizardLater).evaluate().isNotEmpty) {
    await tester.tap(find.text(kWizardLater));
    await _pump(tester);
  }
  await tester.tap(find.text('Клип 7'));
  await tester.pump();
  await tester.pump(kDoubleTapTimeout);
  await _pump(tester);
}

/// Подпись строки-инициатора из `_rowSemantics` (row 7: канал 7 % 3 = 1,
/// длительность списка 125+7 = 132 с, обложка id%2 - нет).
const String kRowLabel = 'Клип 7, скачано, Канал 1, 2:12, видео, нет обложки';

/// Закрытие карточки по Escape (§3.8): тест открывает карточку повторно и
/// обязан сначала снять прежнюю - барьер диалога гасит pointer-события списка.
Future<void> _closeCard(WidgetTester tester) async {
  await tester.sendKeyEvent(LogicalKeyboardKey.escape);
  await _pump(tester);
}

void main() {
  test('activeStorages принимает enabled обеих форм: bool и число 1/0', () {
    // Сервер отдаёт колонку SQLite числом (1/0), снимок-зеркало - bool;
    // канон app.js:3070 читает истинность, поэтому терять хранилище с
    // enabled: 1 нельзя (находка рядом из прогона W6).
    final res = <String, Object?>{
      'storages': <Map<String, Object?>>[
        <String, Object?>{'id': 'num-on', 'status': 'active', 'enabled': 1},
        <String, Object?>{'id': 'bool-on', 'status': 'active', 'enabled': true},
        <String, Object?>{'id': 'num-off', 'status': 'active', 'enabled': 0},
        <String, Object?>{'id': 'bool-off', 'status': 'active', 'enabled': false},
        <String, Object?>{'id': 'detached-on', 'status': 'detached', 'enabled': 1},
      ],
    };
    expect(activeStorages(res).map((storage) => storage['id']),
        <Object?>['num-on', 'bool-on'],
        reason: 'фильтр читает одну форму enabled: хранилище с enabled: 1 '
            'пропадает из списка активных');
    expect(storageEnabled(null), false,
        reason: 'непрочитанное значение выдано за включённое хранилище');
  });

  test('audioMetaOf читает media=audio из format_json строки', () {
    final files = <Map<String, Object?>>[
      videoFile('D:\\media\\cover.jpg', kind: 'thumbnail'),
      videoFile('D:\\media\\song.mp3', formatJson: audioFormatJson()),
    ];
    final decoded = jsonDecode(files[1]['format_json'] as String);
    expect(decoded, isA<Map<String, Object?>>(),
        reason: 'format_json не разобран: текст ${files[1]['format_json']}');
    expect((decoded as Map<String, Object?>)['media'], 'audio',
        reason: 'ключ media не в разобранном тексте');
    final meta = audioMetaOf(files);
    expect(meta, isNotNull,
        reason: 'метки аудио не прочитаны из files.format_json (канон '
            'audioFileInfo в app.js:3750: kind=video и media == "audio")');
    expect(meta?['media'], 'audio', reason: 'ключ media прочитан неверно');
    expect(meta?['probe'], 'ffprobe', reason: 'ключ probe прочитан неверно');
    expect(cardFieldsOf(videoFixture(7, files: files))
        .where((field) => field.label == 'Длительность файла').length, 1,
        reason: 'поле «Длительность файла» не собрано из меток аудио');
  });

  testWidgets('карточка показывает поля из get_video 1-в-1 с каноном',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());

    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'карточка не открылась: список не имеет пути к деталям строки');
    expect(facade.calls, contains('get_video'),
        reason: 'карточка не прочитана через цель фасада get_video');

    // Подписи канона openDetail (ui_src/app.js:3581-3656).
    for (final label in <String>['Статус', 'Тип', 'Ключ', 'Канал', 'Опубликовано',
        'Длительность', 'Просмотров', 'Лайков', 'Комментариев', 'Синк данных',
        'Происхождение', 'URL', 'Первый раз замечено', 'Скачано', 'Обновлено',
        'Плейлисты', 'Файлы']) {
      expect(_card(find.text(label)), findsOneWidget,
          reason: 'подпись поля "$label" из канона не показана внутри карточки');
    }
    expect(_card(find.text('1:02:00')), findsOneWidget,
        reason: 'длительность 3720 с не в форме humanDuration (часы + pad секунд)');
    expect(_card(find.text('1 234 567')), findsOneWidget,
        reason: 'просмотры не разбиты разрядами (toLocaleString ru-RU)');
    expect(_card(find.text('youtube|UCaaaa|abc')), findsOneWidget,
        reason: 'ключ строки (data.key) не показан');
    expect(_card(find.textContaining('video: D:\\media\\clip.mp4')), findsOneWidget,
        reason: 'файл дорожки не назван строкой kind: path');
    expect(_card(find.textContaining('thumbnail: D:\\media\\cover.jpg [пропал]')),
        findsOneWidget,
        reason: 'пропавший файл не помечен [пропал] (канон app.js:3655)');
    expect(_card(find.textContaining('Избранное #3')), findsOneWidget,
        reason: 'плейлист не назван позицией (канон: title #position)');
    expect(_card(find.textContaining('Часовой (убран)')), findsOneWidget,
        reason: 'убранный плейлист не помечен (канон: title (убран))');
    expect(_card(find.text('2026-10-25')), findsOneWidget,
        reason: 'дата публикации не в форме shortDate (первые 10 символов iso)');
    expect(_card(find.text('2026-10-25 12:00')), findsOneWidget,
        reason: 'момент скачивания не в форме shortTime (T на пробел, 16 символов)');
    expect(_card(find.text('2026-10-26 08:12')), findsOneWidget,
        reason: 'синк данных не в форме shortTime');
  });

  testWidgets('карточка аудио показывает метки файла и обложку из тега',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(
        7,
        status: 'downloaded',
        mediaKind: 'audio',
        duration: null,
        files: <Map<String, Object?>>[
          videoFile('D:\\media\\song.mp3',
              formatJson: audioFormatJson(duration: 254.3)),
          videoFile('D:\\media\\cover.jpg', kind: 'thumbnail'),
        ],
      ),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());

    for (final label in <String>['Длительность файла', 'Битрейт', 'Частота',
        'Каналы', 'Кодекс', 'Исполнитель', 'Альбом', 'Жанр', 'Дата релиза',
        'Номер трека', 'Тег читан из', 'Обложка']) {
      expect(_card(find.text(label)), findsOneWidget,
          reason: 'подпись блока меток аудио "$label" из канона не показана');
    }
    expect(_card(find.text('4:14')), findsOneWidget,
        reason: 'дробная длительность из ffprobe не округлена до целых '
            '(иначе выглядела бы 4:14.300000000000011)');
    expect(_card(find.text('320 кбит/с')), findsOneWidget,
        reason: 'битрейт не в форме кбит/с (app.js:3625)');
    expect(_card(find.text('44.1 кГц')), findsOneWidget,
        reason: 'частота не в форме кГц (app.js:3628)');
    expect(_card(find.text('из тега файла')), findsOneWidget,
        reason: 'обложка в теге файла не названа (канон app.js:3642)');
    // Значения меток читаются из format_json (app/audio.py: meta), а не
    // выдумываются: подпись и значение различаются текстом.
    expect(_card(find.text('Меломан')), findsOneWidget,
        reason: 'исполнитель из тега не показан значением поля');
    expect(_card(find.text('Ромашка')), findsOneWidget,
        reason: 'альбом из тега не показан значением поля');
    expect(_card(find.text('Электронная')), findsOneWidget,
        reason: 'жанр из тега не показан значением поля');
    expect(_card(find.text('ID3v2')), findsOneWidget,
        reason: 'схема тегов (tags_scheme) не показана значением поля');
  });

  testWidgets('без ffprobe метки названы «не получены» с причиной, а не молчат',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(
        7,
        status: 'downloaded',
        mediaKind: 'audio',
        files: <Map<String, Object?>>[
          videoFile('D:\\media\\song.mp3',
              formatJson: audioFormatJson(probe: 'no probe',
                  probeNote: 'ffprobe не установлен: длительность и битрейт '
                      'не прочитаны', duration: null, bitrate: null,
                  sampleRate: null, channels: null, codec: null)),
        ],
      ),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());

    expect(_card(find.textContaining('ffprobe не установлен')), findsOneWidget,
        reason: 'метки аудио без ffprobe не названы причиной из probe_note '
            '(канон app.js:3622)');
    expect(_card(find.text('не получена')), findsOneWidget,
        reason: 'длительность файла без ffprobe должна быть названа '
            '«не получена», а не молча пропущена');
    expect(_card(find.text('не получена (в теге файла её нет)')), findsOneWidget,
        reason: 'обложка без тега не названа причиной отсутствия');
    expect(_card(find.text('Битрейт')), findsNothing,
        reason: 'битрейт без значения выдуман: пустое поле не рисуется');
  });

  testWidgets('отказ get_video назван текстом, карточка не выглядит пустой',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      videoRefusal: 'Нет видео по id 7',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(_card(find.textContaining('Отказ: Нет видео по id 7')), findsOneWidget,
        reason: 'отказ фасада внутри 200 скрыт: карточка выглядела бы пустой');
    expect(_card(find.text('Плейлисты')), findsNothing,
        reason: 'при отказе поля канона не должны рисоваться из подменённых данных');
    await _closeCard(tester);

    final absent = FakeFacade(
      total: 1,
      videoAbsent: true,
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, absent, FakeOpener());
    expect(_card(find.textContaining('карточка не прочитана')), findsOneWidget,
        reason: 'ответ null (app/gui.py get_video -> None) назван как '
            '«не найдено»: браузер молча выходил, Flutter называет причину');
    await _closeCard(tester);
  });

  testWidgets('«Открыть папку» и площадка - нативные цели, «Открыть» - плеер',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    final opener = FakeOpener();
    final engine = FakePlaybackEngine();
    await _openCard(tester, facade, opener, engine: engine);

    expect(_card(find.text('Открыть')), findsOneWidget,
        reason: 'скачанное с локальным файлом не имеет кнопки «Открыть» '
            '(канон app.js:3683)');
    expect(_card(find.text('Открыть папку')), findsOneWidget,
        reason: 'скачанное с локальным файлом не имеет кнопки «Открыть папку» '
            '(канон app.js:3707)');
    await tester.tap(_card(find.text('Открыть папку')));
    await _pump(tester);
    expect(opener.folders, <String>['D:\\media\\clip.mp4'],
        reason: '«Открыть папку» не передала точный путь проводнику (open_folder)');
    expect(_card(find.textContaining('папка открыта')), findsOneWidget,
        reason: 'открытие папки не названо ответом');
    expect(opener.opened, isEmpty,
        reason: 'нативная цель ушла в системный браузер вместо проводника');

    await tester.tap(_card(find.text('Открыть на площадке')));
    await _pump(tester);
    expect(opener.opened, <String>['https://www.youtube.com/watch?v=abc'],
        reason: '«Открыть на площадке» не открыл webpage_url строки');

    await tester.tap(_card(find.text('Открыть')));
    await _pump(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'карточка не закрылась перед маршрутом плеера: route открылся '
            'внутри диалога');
    expect(find.byType(PlayerScreen), findsOneWidget,
        reason: '«Открыть» не открыл встроенный плеер Choreia');
    expect(engine.opened.single.url, facade.mediaUrl(1),
        reason: 'плеер открыл не адрес дорожки из get_video (/media)');
    expect(opener.files, isEmpty,
        reason: '«Открыть» снова зовёт open_file вместо встроенного плеера');
  });

  testWidgets('отказ нативной цели назван текстом, а не проглочен',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    final opener = FakeOpener(failure: 'проводник не запущен: отказ подмены');
    await _openCard(tester, facade, opener);

    await tester.tap(_card(find.text('Открыть папку')));
    await _pump(tester);
    expect(_card(find.textContaining('проводник не запущен: отказ подмены')),
        findsOneWidget,
        reason: 'отказ open_folder проглочен: кнопка выглядела бы успехом');
    await _closeCard(tester);
  });

  testWidgets('«Открыть» нет у строки без локального файла и у known',
      (tester) async {
    final missing = FakeFacade(
      total: 1,
      video: videoFixture(7, files: <Map<String, Object?>>[
        videoFile('D:\\media\\clip.mp4', missing: true),
      ]),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, missing, FakeOpener());
    expect(_card(find.text('Открыть')), findsNothing,
        reason: '«Открыть» показана для файла, который пропал: плеер получил бы '
            'отказ на пустом файле');
    await _closeCard(tester);

    final known = FakeFacade(
      total: 1,
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      storages: <Map<String, Object?>>[storage('main')],
      defaultStorage: 'main',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    );
    await _openCard(tester, known, FakeOpener());
    expect(_card(find.text('Открыть')), findsNothing,
        reason: 'у строки «в индексе» нет локального файла - кнопки плеера нет');
    expect(_card(find.text('Скачать')), findsOneWidget,
        reason: 'у known нет пути скачать (канон: known/failed/missing/detached)');
    expect(known.calls, contains('storages_list'),
        reason: 'выбор хранилища не прочитан: фоновая очередь не может спрашивать');
  });

  testWidgets('«Скачать» ставит строку в очередь тем же аргументом',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      queued: 1,
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      storages: <Map<String, Object?>>[
        storage('main'),
        storage('disk2', label: 'Второй диск', available: false),
      ],
      defaultStorage: 'disk2',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    );
    await _openCard(tester, facade, FakeOpener());

    expect(_card(find.textContaining('Второй диск (нет носителя)')), findsOneWidget,
        reason: 'хранилище без носителя не помечено (канон storageOptionsHtml)');
    await tester.tap(_card(find.text('Скачать')));
    await _pump(tester);

    expect(facade.enqueueRequests, <Map<String, Object?>>[
      <String, Object?>{'ids': <int>[7], 'storage_id': 'disk2'},
    ],
        reason: 'enqueue послан не той проводкой, что браузер (ids + storage_id)');
    expect(_card(find.textContaining('В очередь поставлено: 1')), findsOneWidget,
        reason: 'ответ очереди не назван текстом канона (app.js:3886)');
    await _closeCard(tester);
  });

  testWidgets('отказ enqueue и отказ хранилищ названы текстом', (tester) async {
    final refused = FakeFacade(
      total: 1,
      enqueueRefusal: 'Хранилище не найдено или отвязано',
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      storages: <Map<String, Object?>>[storage('main')],
      defaultStorage: 'main',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    );
    await _openCard(tester, refused, FakeOpener());
    await tester.tap(_card(find.text('Скачать')));
    await _pump(tester);
    expect(_card(find.textContaining('Хранилище не найдено или отвязано')),
        findsOneWidget,
        reason: 'отказ очереди скрыт: экран выглядел бы поставленным в очередь');
    await _closeCard(tester);

    final noStorages = FakeFacade(
      total: 1,
      // Пустой список хранилищ - предмет проверки: оверлей первого запуска
      // закрывает helper, карточка называет канонный текст.
      storages: const <Map<String, Object?>>[],
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    );
    await _openCard(tester, noStorages, FakeOpener());
    expect(_card(find.textContaining(kNoStoragesText)), findsOneWidget,
        reason: 'пустой список хранилищ назван текстом канона, а не молчит '
            '(app.js:3091)');
    await _closeCard(tester);

    final denied = FakeFacade(
      total: 1,
      scopes: <String>['read'],
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      storages: <Map<String, Object?>>[storage('main')],
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    );
    await _openCard(tester, denied, FakeOpener());
    await tester.tap(_card(find.text('Скачать')));
    await _pump(tester);
    expect(denied.enqueueRequests, isEmpty,
        reason: 'enqueue вызван без права queue: сервер ответил бы 403 молча');
    expect(_card(find.textContaining(kScopeDeniedText)), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
    await _closeCard(tester);
  });

  testWidgets('диалог: вход на выход, Tab замыкается внутри, Escape возвращает фокус',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: FakeOpener()));
    await _pump(tester);

    // `isFocused` в этом SDK - Tristate (тот же приём, что isSelected:
    // преобразование в bool, найдено фактом прогона).
    bool rowFocused() => tester.getSemantics(find.bySemanticsLabel(kRowLabel))
        .flagsCollection.isFocused.toBoolOrNull() ?? false;

    expect(rowFocused(), true,
        reason: 'список не имеет входа с клавиатуры: roving tabindex из app.js не перенесён');
    await tester.tap(find.text('Клип 7'));
    await tester.pump();
    await tester.pump(kDoubleTapTimeout);
    await _pump(tester);

    expect(find.byType(VideoCardDialog), findsOneWidget);
    expect(rowFocused(), false,
        reason: 'фокус остался на строке: модальный диалог не принял фокус');
    // Имя диалога - заголовок карточки (aria-labelledby="detail-title" в
    // ui_src/index.html:509). Узел семантики контейнера сливает подписи
    // потомков, поэтому сверка ведётся подстрокой, а не точным текстом.
    expect(find.bySemanticsLabel(RegExp('Клип 7')), findsWidgets,
        reason: 'карточка не названа своим заголовком: AT объявит безымянное окно');

    // Дефолт входа - выход (не-разрушительный): §3.8 и dialogEnter. Узел
    // выхода сливает подпись иконки, поэтому сверка ведётся подстрокой.
    expect(_card(find.bySemanticsLabel(RegExp('Закрыть'))), findsOneWidget);
    expect(tester.getSemantics(_card(find.bySemanticsLabel(RegExp('Закрыть'))))
        .flagsCollection.isFocused.toBoolOrNull(), true,
        reason: 'вход диалога не на выход: фокус на разрушительном действии');

    // Ловушка Tab: обход замыкается внутри карточки (closedLoop на маршруте),
    // и не уходит в затемнённый список (APG Dialog (Modal)).
    final state = tester.state<VideoCardDialogState>(find.byType(VideoCardDialog));
    final order = state.focusOrder();
    expect(order.length, 14,
        reason: 'карточка скачанного видео должна иметь выход, историю обложек, '
            '«Открыть», «Открыть папку», площадку и ряд пометок (5 звёзд, '
            'просмотрено, теги, заметка, сохранить) в порядке обхода');
    for (int step = 1; step < order.length; step++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pump();
      expect(order[step].hasFocus, true,
          reason: 'Tab не перешёл к контролу $step: обход потерял узел');
    }
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    expect(order[0].hasFocus, true,
        reason: 'Tab после последнего контрола вышел из диалога: ловушка '
            '(замкнутый обход) потеряна - AT читает затемнённый фон');
    // Shift+Tab - обратный ход по кругу (APG Dialog (Modal)).
    await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    await tester.pump();
    expect(order.last.hasFocus, true,
        reason: 'Shift+Tab не развернул обход назад: ловушка работает только вперёд');
    expect(rowFocused(), false,
        reason: 'фокус ушёл в список под диалогом: ловушка не работает');
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'обход закрыл диалог вместо замыкания');

    // Escape закрывает и возвращает фокус на инициатора.
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pump(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'Escape не закрыл карточку (§3.8: Escape закрывает диалог)');
    expect(rowFocused(), true,
        reason: 'фокус не вернулся на строку-инициатор (dialogLeave в app.js)');
    handle.dispose();
  });

  testWidgets('выход карточки закрывает диалог и возвращает фокус строке',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: FakeOpener()));
    await _pump(tester);
    await tester.tap(find.text('Клип 7'));
    await tester.pump();
    await tester.pump(kDoubleTapTimeout);
    await _pump(tester);

    expect(tester.getSemantics(find.bySemanticsLabel(kRowLabel))
        .flagsCollection.isFocused.toBoolOrNull(), false,
        reason: 'фокус остался на списке под модальным диалогом');
    await tester.tap(_card(find.byTooltip('Закрыть')));
    await _pump(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'выход не закрыл диалог: карточка остаётся модальной');
    expect(tester.getSemantics(find.bySemanticsLabel(kRowLabel))
        .flagsCollection.isFocused.toBoolOrNull(), true,
        reason: 'закрытие выходом не вернуло фокус на инициатора');
    handle.dispose();
  });

  testWidgets('список под барьером не открывает вторую карточку', (tester) async {
    // Стек диалогов построен (карточка - маршрут, подтверждения ложатся
    // поверх), но список под модальным барьером не нажимается: через список
    // открывается ровно одна карточка, а после её закрытия - следующая.
    // flutter_test не имеет API семантических действий (нет
    // performSemanticsAction - найдено чтением packages/flutter_test), поэтому
    // тест сверяет инвариант: диалог ровно один и после закрытия открывается
    // следующий, а не два поверх.
    final facade = FakeFacade(
      total: 2,
      video: downloadedVideo(),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано'), row(8)],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'первая карточка не открылась ровно одним диалогом');
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pump(tester);
    await tester.tap(find.text('Клип 8'));
    await tester.pump();
    await tester.pump(kDoubleTapTimeout);
    await _pump(tester);
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'вторая карточка открылась вторым диалогом поверх: стек '
            'диалогов не построен, и их должно быть ровно N=1');
    expect(facade.calls.where((name) => name == 'get_video').length, 2,
        reason: 'обе карточки не прочитаны: вторая строка не имеет пути к деталям');
  });

  testWidgets('метасимволы пути и URL доходят до нативной цели буквами',
      (tester) async {
    // cmd /c start повторно парсил строку: `&`, `|` и `%` из имени файла и
    // адреса исполнились бы как команда. Подменённый opener видит точную
    // строку целиком - она обязана остаться одним аргументом.
    const String file = r'D:\media\a & echo b %TEMP% | c.mp4';
    const String url = 'https://example.test/watch?v=1&next=2%20|3';
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(7,
          webpageUrl: url,
          files: <Map<String, Object?>>[videoFile(file)]),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    final opener = FakeOpener();
    await _openCard(tester, facade, opener);
    await tester.tap(_card(find.text('Открыть папку')));
    await _pump(tester);
    expect(opener.folders, <String>[file],
        reason: 'путь с метасимволами искажён до открывателя');
    await tester.tap(_card(find.text('Открыть на площадке')));
    await _pump(tester);
    expect(opener.opened, <String>[url],
        reason: 'URL с & и % искажён до открывателя');
    await _closeCard(tester);
  });

  testWidgets('пустой webpage_url не рисует «Открыть на площадке»',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(7, webpageUrl: ''),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(_card(find.text('Открыть на площадке')), findsNothing,
        reason: 'кнопка обещает открыть адрес, которого нет');
    await _closeCard(tester);
  });

  // -- остатки W6: обложка, пометки, raw_json, mesh, очередь ------------------

  /// PNG 1x1 в форме data-URI бэкенда (`app/gui.py: _thumb_data_uri`).
  const String thumbPngUri =
      'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1Pe'
      'AAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC';

  /// Файл mesh-копии: провенанс в format_json (app/mesh/verify.py: поле
  /// source=mesh, level/consensus/peer_synced_at/peer_offenses).
  Map<String, Object?> meshFile(String path, {bool missing = false}) =>
      videoFile(path, missing: missing, formatJson: jsonEncode(<String, Object?>{
        'source': 'mesh',
        'level': 'подтверждён 2 узлами',
        'consensus': 2,
        'peer_synced_at': '2026-12-01T10:00:00',
        'peer_offenses': 1,
      }));

  testWidgets('обложка карточки: get_thumb под read, картинка или причина',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      thumbUris: <String, String>{'7': thumbPngUri},
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(facade.calls, contains('get_thumb'),
        reason: 'обложка не запрошена у сервера (канон loadThumb)');
    expect(_card(find.byType(Image)), findsOneWidget,
        reason: 'data-URI обложки не показан картинкой');
    await _closeCard(tester);

    final noThumb = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      thumbReason: 'обложка не скачана',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, noThumb, FakeOpener());
    expect(_card(find.text('обложка не скачана')), findsOneWidget,
        reason: 'причина отказа сервера не названа - пустое место вместо неё');
    await _closeCard(tester);
  });

  /// Снимок истории в форме бэкенда: дата захвата, источник и data-URI.
  Map<String, Object?> historyItem(String capturedAt, String source,
          {String? uri}) =>
      <String, Object?>{
        'captured_at': capturedAt,
        'source_url': source,
        'data': uri ?? thumbPngUri,
      };

  testWidgets('история обложек: запрос только при открытии, снимки с датой',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      avatarHistory: <String, List<Map<String, Object?>>>{
        'video:7': <Map<String, Object?>>[
          historyItem('2026-12-02T10:00:00', 'https://example.invalid/new.jpg'),
          historyItem('2026-11-01T09:30:00', 'https://example.invalid/old.jpg'),
        ],
      },
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(facade.avatarHistoryRequests, isEmpty,
        reason: 'история запрошена до открытия диалога');

    await _tapCard(tester, _card(find.text('История обложек')));
    await tester.pump();
    await tester.pump();

    expect(facade.avatarHistoryRequests,
        <Map<String, Object?>>[
          <String, Object?>{'kind': 'video', 'id': 7},
        ],
        reason: 'история спрошена не той целью/аргументом');
    expect(find.text('История обложек (2)'), findsOneWidget,
        reason: 'заголовок не назвал число снимков');
    expect(find.text('текущая обложка'), findsOneWidget,
        reason: 'новый снимок не назван текущим');
    expect(find.text('прошлая обложка'), findsOneWidget,
        reason: 'старый снимок не назван прошлым');
    expect(find.text('захвачено: 2026-12-02 10:00'), findsOneWidget,
        reason: 'дата захвата текущего снимка не показана');
    expect(find.text('захвачено: 2026-11-01 09:30'), findsOneWidget,
        reason: 'дата захвата прошлого снимка не показана');
    expect(
        find.descendant(
            of: find.byType(AvatarHistoryDialog), matching: find.byType(Image)),
        findsNWidgets(2),
        reason: 'data-URI снимков не нарисованы картинками');
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
  });

  testWidgets('история обложек: перестройка не декодирует тот же снимок второй раз',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      avatarHistory: <String, List<Map<String, Object?>>>{
        'video:7': <Map<String, Object?>>[
          historyItem('2026-12-02T10:00:00', 'https://example.invalid/new.jpg'),
          historyItem('2026-11-01T09:30:00', 'https://example.invalid/old.jpg'),
        ],
      },
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    thumbDecodeCache.clear();
    final int before = thumbDecodeCache.decodes;
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.text('История обложек')));
    await tester.pump();
    await tester.pump();
    final int opened = thumbDecodeCache.decodes;
    expect(opened, greaterThan(before),
        reason: 'история не декодировала ни одного снимка - проверка была бы пустой');
    final Finder images = find.descendant(
        of: find.byType(AvatarHistoryDialog), matching: find.byType(Image));
    final Image imageBefore = tester.widget<Image>(images.first);

    // Перестройка диалога: тот же снимок читается из кэша, а не из base64.
    await tester.pumpWidget(OmnistashApp(facade: facade, opener: FakeOpener()));
    await tester.pump();
    expect(find.byType(AvatarHistoryDialog), findsOneWidget,
        reason: 'перестройка окна потеряла открытую историю');
    expect(identical(tester.widget<Image>(images.first), imageBefore), isFalse,
        reason: 'диалог не перестроился - проверка кэша была бы пустой');
    expect(thumbDecodeCache.decodes, opened,
        reason: 'перестройка строки истории декодировала data-URI заново');
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
  });

  testWidgets('пустая история обложек названа, а не пустым диалогом',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      avatarHistory: <String, List<Map<String, Object?>>>{
        'video:7': <Map<String, Object?>>[],
      },
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.text('История обложек')));
    await tester.pump();
    await tester.pump();

    expect(find.text('История пуста: сохранённых снимков нет'), findsOneWidget,
        reason: 'пустая история не названа - диалог выглядит пустым');
    expect(
        find.descendant(
            of: find.byType(AvatarHistoryDialog), matching: find.byType(Image)),
        findsNothing,
        reason: 'пустая история нарисовала картинки');
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
  });

  testWidgets('отказ истории не ломает карточку: причина названа в диалоге',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: downloadedVideo(),
      avatarHistoryRefusal: 'нет права read',
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.text('История обложек')));
    await tester.pump();
    await tester.pump();

    expect(tester.takeException(), isNull,
        reason: 'отказ get_avatar_history уронил карточку');
    expect(find.text('История не прочитана: нет права read'), findsOneWidget,
        reason: 'причина отказа фасада не названа');
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'отказ истории закрыл карточку');

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'Escape закрыл карточку, а не только историю');
  });

  testWidgets('пометки: save_fields под mark только тронутыми полями',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: <String, Object?>{
        ...videoFixture(7),
        'user_rating': 2,
        'user_tags': 'живое',
        'notes': 'старая заметка',
      },
      scopes: <String>[...kFakeScopes, 'mark'],
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.byTooltip('4')));
    await _tapCard(tester, _card(find.byType(Checkbox)));
    await _tapCard(tester, _card(find.text('Сохранить пометки')));
    await _pump(tester);

    final calls = facade.bulkRequests
        .where((Map<String, Object?> call) => call['name'] == 'save_fields')
        .toList();
    expect(calls, hasLength(1),
        reason: 'save_fields не отправлен ровно один раз');
    expect(calls.single['request'], <String, Object?>{
      'ids': <int>[7],
      'fields': <String, Object?>{
        'user_rating': 4,
        'watched': true,
        'user_tags': 'живое',
        'notes': 'старая заметка',
      },
    }, reason: 'проводка пометок не та, что detailFields канона');
    expect(_card(find.text('Пометки сохранены')), findsOneWidget);
    await _closeCard(tester);
  });

  testWidgets('пометки без права mark: отказ назван, цель не отправлена',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: <String, Object?>{
        ...videoFixture(7),
        'user_rating': 3,
      },
      scopes: <String>['read'],
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.byTooltip('2')));
    await _tapCard(tester, _card(find.text('Сохранить пометки')));
    await _pump(tester);
    expect(
        facade.bulkRequests.where(
            (Map<String, Object?> call) => call['name'] == 'save_fields'),
        isEmpty,
        reason: 'save_fields отправлен без права mark: сервер ответил бы 403');
    expect(_card(find.textContaining(kScopeDeniedText)), findsOneWidget,
        reason: 'отказ по праву не назван текстом i18n');
    await _closeCard(tester);
  });

  testWidgets('raw_json: разобранные метаданные показаны, пустой назван',
      (tester) async {
    final filled = FakeFacade(
      total: 1,
      video: <String, Object?>{
        ...videoFixture(7),
        'raw': <String, Object?>{'title': 'Клип 7', 'id': 'abc'},
      },
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, filled, FakeOpener());
    expect(_card(find.textContaining('"title": "Клип 7"')), findsOneWidget,
        reason: 'разобранный raw_json не показан');
    await _closeCard(tester);

    final empty = FakeFacade(
      total: 1,
      video: videoFixture(7),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, empty, FakeOpener());
    expect(
        _card(find.textContaining('raw_json пока пуст')),
        findsOneWidget,
        reason: 'пустой raw_json назван честно, а не спрятан');
    await _closeCard(tester);
  });

  testWidgets('mesh: поле состояния из poll, запрос и остановка под mesh',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      settingsExtra: <String, Object?>{'mesh_enabled': true},
      video: videoFixture(7, status: 'known', label: 'в индексе'),
      storages: <Map<String, Object?>>[storage('main')],
      scopes: <String>[...kFakeScopes, 'mesh'],
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7)],
      ],
    )..meshState = <String, Object?>{
        'running': false, 'video_id': 7, 'summary': 'Готово: 1 файл',
      };
    await _openCard(tester, facade, FakeOpener());
    expect(_card(find.text('Готово: 1 файл')), findsOneWidget,
        reason: 'поле Mesh не показало сводку запроса из poll');

    await _tapCard(tester, _card(find.text('Запросить у участников')));
    await _pump(tester);
    expect(facade.meshRequests.single,
        <String, Object?>{'name': 'mesh_fetch_video', 'request': <String, Object?>{'id': 7}},
        reason: 'запрос ушёл не той целью/аргументом');
    expect(_card(find.text('Остановить запрос')), findsOneWidget,
        reason: 'после запуска кнопка не сменилась на остановку');

    await _tapCard(tester, _card(find.text('Остановить запрос')));
    await _pump(tester);
    expect(facade.meshRequests.last['name'], 'mesh_fetch_stop');
    await _closeCard(tester);
  });

  testWidgets('отзыв mesh-копии: подтверждение поверх карточки, затем mesh_reject',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(7, files: <Map<String, Object?>>[
        meshFile('D:\\mesh\\clip.mp4'),
      ]),
      scopes: <String>[...kFakeScopes, 'mesh'],
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'downloaded', label: 'скачано')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    expect(_card(find.textContaining('подтверждён 2 узлами')), findsOneWidget,
        reason: 'провенанс mesh не показан подписью');
    await _tapCard(tester, _card(find.text('Файл оказался не тем?')));
    await _pump(tester);
    // Стек диалогов: карточка под подтверждением, а не вместо неё.
    expect(find.byType(VideoCardDialog), findsOneWidget);
    expect(find.byType(DialogScaffold), findsOneWidget);
    await tester.tap(find.text('Отклонить'));
    await _pump(tester);
    expect(facade.meshRequests, isEmpty,
        reason: 'отказ подтверждения всё равно отправил отзыв');
    expect(find.byType(DialogScaffold), findsNothing);
    expect(find.byType(VideoCardDialog), findsOneWidget,
        reason: 'закрытие подтверждения сняло и карточку: стек схлопнулся');

    await _tapCard(tester, _card(find.text('Файл оказался не тем?')));
    await _pump(tester);
    await tester.tap(find.text('Подтверждаю: отозвать файл'));
    await _pump(tester);    expect(facade.meshRequests.single['name'], 'mesh_reject');
    expect(facade.meshRequests.single['request'],
        <String, Object?>{'id': 7});
    await _closeCard(tester);
  });

  testWidgets('«К очереди» закрывает карточку и переключает вкладку',
      (tester) async {
    final facade = FakeFacade(
      total: 1,
      video: videoFixture(7, status: 'queued', label: 'в очереди'),
      pages: <List<Map<String, Object?>>>[
        <Map<String, Object?>>[row(7, status: 'queued', label: 'в очереди')],
      ],
    );
    await _openCard(tester, facade, FakeOpener());
    await _tapCard(tester, _card(find.text('К очереди')));
    await _pump(tester);
    expect(find.byType(VideoCardDialog), findsNothing,
        reason: 'карточка осталась поверх после «К очереди»');
    final TabBar bar = tester.widget<TabBar>(find.byType(TabBar));
    expect(bar.controller!.index, 2,
        reason: 'вкладка очереди не выбрана (канон switchTab("queue"))');
  });
}
