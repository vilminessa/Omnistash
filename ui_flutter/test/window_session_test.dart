import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omnistash_ui/app.dart';
import 'package:omnistash_ui/main.dart';

/// Подключение окна к серверу ярлыка: файл `window_client.json` из профиля
/// пользователя (продуктовый путь) и dev-окружение debug.bat [1].
void main() {
  late Directory dir;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('omnistash-window-');
  });
  tearDown(() {
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  });

  File fixture([Map<String, Object?>? values]) {
    final file = File(
        '${dir.path}${Platform.pathSeparator}$kWindowSessionFile');
    file.writeAsStringSync(jsonEncode(values ?? const <String, Object?>{
      'url': 'https://127.0.0.1:1001',
      'token': 'token-from-file',
      'cert_sha256': 'pin-from-file',
    }));
    return file;
  }

  test('окно с фикстурой файла строит ApiClient', () {
    final connection =
        connectWindow(env: const {}, sessionPath: fixture().path);
    expect(connection.api, isNotNull);
    expect(connection.api!.host, '127.0.0.1');
    expect(connection.api!.port, 1001);
    expect(connection.api!.token, 'token-from-file');
    expect(connection.api!.certSha256, 'pin-from-file');
    expect(connection.problem, isEmpty);
  });

  test('окно без файла не выдумывает подключение', () {
    final connection = connectWindow(
        env: const {},
        sessionPath: '${dir.path}${Platform.pathSeparator}нет.json');
    expect(connection.api, isNull);
    expect(connection.problem, contains('ярлык Omnistash'));
    expect(connection.problem, isNot(contains('OMNISTASH_API_URL')),
        reason: 'экран ярлыка перечисляет переменные окружения');
  });

  test('пустое значение файла не право', () {
    final connection = connectWindow(
        env: const {},
        sessionPath: fixture(const {
          'url': 'https://127.0.0.1:1001',
          'token': '',
          'cert_sha256': 'pin',
        }).path);
    expect(connection.api, isNull);
    expect(connection.problem, contains('неполон'));
  });

  test('битый файл назван, а не проглочен', () {
    final file = File(
        '${dir.path}${Platform.pathSeparator}$kWindowSessionFile');
    file.writeAsStringSync('{не json');
    final connection =
        connectWindow(env: const {}, sessionPath: file.path);
    expect(connection.api, isNull);
    expect(connection.problem, contains('повреждён'));
  });

  test('dev-окружение сохранено и главнее файла', () {
    final connection = connectWindow(
        env: const {
          'OMNISTASH_API_URL': 'https://127.0.0.1:2002',
          'OMNISTASH_API_TOKEN': 'dev-token',
          'OMNISTASH_API_CERT_SHA256': 'dev-pin',
        },
        sessionPath: fixture().path);
    expect(connection.api, isNotNull);
    expect(connection.api!.port, 2002,
        reason: 'явное dev-окружение перекрыто старым файлом сессии');
    expect(connection.api!.token, 'dev-token');
  });

  testWidgets('окно без файла показывает ярлык, а не переменные',
      (tester) async {
    final connection = connectWindow(
        env: const {},
        sessionPath: '${dir.path}${Platform.pathSeparator}нет.json');
    await tester.pumpWidget(OmnistashApp(
        facade: connection.api, startupProblem: connection.problem));
    await tester.pump();
    expect(find.textContaining('ярлык Omnistash'), findsOneWidget);
    expect(find.textContaining('OMNISTASH_API_URL'), findsNothing);
  });

  testWidgets('окно с фикстурой файла открывает окно, а не экран без сервера',
      (tester) async {
    final connection =
        connectWindow(env: const {}, sessionPath: fixture().path);
    expect(connection.api, isNotNull);
    await tester.pumpWidget(OmnistashApp(facade: connection.api));
    await tester.pump();
    expect(find.textContaining('Сервер не запущен'), findsNothing);
    // Остановить фоновые опросы окна до конца теста.
    await tester.pumpWidget(const SizedBox());
  });
}
