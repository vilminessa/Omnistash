/// Нативные цели окна (W6): путь журнала, честные отказы до запуска
/// процесса и аргументы ShellExecute без оболочки. Реальная проводка
/// (проводник, плеер, журнал) проверяется подменой `FakeOpener` в
/// widget-тестах экрана и карточки; здесь - только то, что можно проверить
/// без запуска чужих программ.

library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:omnistash_ui/native.dart';

/// Открыватель, который не запускает процесс: путь журнала проверяется
/// целиком (файл создан), а ассоциация подменена записью.
class _RecordingOpener extends NativeOpener {
  _RecordingOpener({super.environment, this.openFailure});

  final String? openFailure;
  final List<String> files = <String>[];

  @override
  Future<String?> openFile(String path) async {
    files.add(path);
    return openFailure;
  }
}

void main() {
  test('путь журнала - тот же профиль, что app/paths.py', () {
    expect(
        logPathFrom(<String, String>{'LOCALAPPDATA': r'C:\Users\A\AppData\Local'}),
        r'C:\Users\A\AppData\Local\Omnistash\omnistash.log',
        reason: 'журнал ищется не в %LOCALAPPDATA%\\Omnistash - кнопка '
            'открыла бы чужой файл или ничего');
    expect(logPathFrom(<String, String>{}), isNull,
        reason: 'без LOCALAPPDATA путь журнала выдуман');
  }, skip: !Platform.isWindows
      ? 'ожидание C:\\... и обратных слэшей - разделитель пути только Windows'
      : false);

  test('метасимволы цели остаются одним аргументом, не командой оболочки', () {
    // cmd /c start повторно парсил строку: `& echo`, `%PATH%` и `| more`
    // исполнились бы как команда. Цель - отдельный элемент списка.
    const String file = r'C:\медиа & echo hacked %PATH% | more\клип.mp4';
    expect(shellExecuteArgs(file),
        <String>['url.dll,FileProtocolHandler', file],
        reason: 'путь с & | % склеен в строку команды - оболочка исполнит его');
    const String url = 'https://example.test/watch?v=1&next=2%20|3';
    expect(shellExecuteArgs(url),
        <String>['url.dll,FileProtocolHandler', url],
        reason: 'метасимволы URL потеряны при сборке аргументов');
  });

  test('пустой путь назван отказом, а не молчанием', () async {
    const opener = NativeOpener();
    expect(await opener.openFile('  '), 'путь пуст - открывать нечего');
    expect(await opener.openFolder(''), 'путь пуст - открывать нечего');
  });

  test('пропавший файл и папка названы до запуска процесса', () async {
    const opener = NativeOpener();
    final String? file = await opener.openFile(r'C:\omnistash-none\нет.mp4');
    expect(file, contains('файл не найден на диске'),
        reason: 'отсутствие файла не названо - кнопка выглядела бы успехом');
    final String? folder = await opener.openFolder(r'C:\omnistash-none\папка');
    expect(folder, contains('путь не найден на диске'),
        reason: 'отсутствие папки не названо');
  }, skip: !Platform.isWindows
      ? 'проверка платформенной ветки и диска - только Windows'
      : false);

  test('openLog создаёт журнал профиля и называет путь', () async {
    final String root =
        Directory.systemTemp.createTempSync('omnistash-native-').path;
    addTearDown(() => Directory(root).deleteSync(recursive: true));
    final opener = _RecordingOpener(
        environment: <String, String>{'LOCALAPPDATA': root});
    final LogOpen result = await opener.openLog();
    final String expected =
        logPathFrom(<String, String>{'LOCALAPPDATA': root})!;
    expect(opener.files, <String>[expected],
        reason: 'open_log открыл не путь профиля - кнопка назвала бы чужой файл');
    expect(File(expected).existsSync(), isTrue,
        reason: 'пустой журнал не создан: канон open_log создаёт файл до открытия');
    expect(result.failure, isNull);
    expect(result.path, expected,
        reason: 'успех open_log не назвал путь (канон «Журнал: <path>»)');
  });

  test('openLog называет отказ ассоциации с путём журнала', () async {
    final String root =
        Directory.systemTemp.createTempSync('omnistash-native-').path;
    addTearDown(() => Directory(root).deleteSync(recursive: true));
    final opener = _RecordingOpener(
        environment: <String, String>{'LOCALAPPDATA': root},
        openFailure: 'плеер не запустился');
    final LogOpen result = await opener.openLog();
    expect(result.failure, contains('журнал не открыт: плеер не запустился'),
        reason: 'отказ openLog проглочен - кнопка выглядела бы успехом');
    expect(result.path, isNotNull,
        reason: 'отказ не назвал путь журнала');
  });

  test('openLog без LOCALAPPDATA назван отказом', () async {
    final opener = _RecordingOpener(environment: const <String, String>{});
    final LogOpen result = await opener.openLog();
    expect(result.failure, contains('LOCALAPPDATA не задан'),
        reason: 'отсутствие профиля не названо');
    expect(opener.files, isEmpty,
        reason: 'без пути журнала открытие всё равно запускалось');
  });
}
