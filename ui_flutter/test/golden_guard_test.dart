/// Страж: golden-тесты окна - локальные. Рендер зависит от GPU, драйвера и
/// шрифтов машины, поэтому они не гоняются ни в CI (.github/workflows), ни в
/// debug.bat (пункт H), а обычный `flutter test` их не подхватывает:
/// каталог test_golden/ лежит вне test/.
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Каталог окна (ui_flutter) от текущего каталога вверх: flutter test
/// запускают из него, но страж не держится на одном шаге вверх.
Directory _packageRoot() {
  Directory dir = Directory.current;
  while (!File('${dir.path}/pubspec.yaml').existsSync()) {
    final Directory parent = dir.parent;
    if (parent.path == dir.path) {
      fail('не найден ui_flutter (pubspec.yaml) от ${Directory.current.path}');
    }
    dir = parent;
  }
  return dir;
}

List<File> _dartFiles(Directory dir) => dir
    .listSync(recursive: true)
    .whereType<File>()
    .where((File file) => file.path.endsWith('.dart'))
    .toList();

void main() {
  final Directory package = _packageRoot();
  final Directory repo = package.parent;

  test('test_golden не упомянут в CI-воркфлоу', () {
    final Directory workflows = Directory('${repo.path}/.github/workflows');
    expect(
      workflows.existsSync(),
      isTrue,
      reason: 'нет каталога .github/workflows: стражу нечего сверять',
    );
    final List<File> yml = workflows
        .listSync()
        .whereType<File>()
        .where(
          (File file) =>
              file.path.endsWith('.yml') || file.path.endsWith('.yaml'),
        )
        .toList();
    expect(yml, isNotEmpty, reason: 'в .github/workflows нет ни одного yml');
    for (final File file in yml) {
      expect(
        file.readAsStringSync().contains('test_golden'),
        isFalse,
        reason: '${file.path}: golden-тесты окна локальные - CI их не гоняет',
      );
    }
  });

  test('debug.bat не запускает test_golden (пункт H)', () {
    final File bat = File('${repo.path}/debug.bat');
    expect(
      bat.existsSync(),
      isTrue,
      reason: 'нет debug.bat: стражу нечего сверять',
    );
    final String text = bat.readAsStringSync();
    final int hStart = text.indexOf(':op_flutter_check');
    expect(
      hStart,
      greaterThan(0),
      reason: 'в debug.bat нет пункта H (:op_flutter_check)',
    );
    final int hEnd = text.indexOf(':op_flutter_build', hStart);
    expect(
      hEnd,
      greaterThan(hStart),
      reason: 'пункт H не заканчивается перед пунктом I',
    );
    final String h = text.substring(hStart, hEnd);
    expect(
      h.contains('flutter test'),
      isTrue,
      reason: 'пункт H не гоняет flutter test: страж сверяет не тот блок',
    );
    expect(
      h.contains('test_golden'),
      isFalse,
      reason:
          'пункт H запускает golden-тесты: они локальные и в консоль '
          'управления не входят',
    );
    expect(
      text.contains('test_golden'),
      isFalse,
      reason:
          'debug.bat упоминает test_golden: golden-тесты в консоль '
          'управления не входят',
    );
  });

  test('README test_golden называет тесты локальными', () {
    final File readme = File('${package.path}/test_golden/README.md');
    expect(readme.existsSync(), isTrue, reason: 'нет test_golden/README.md');
    final String text = readme.readAsStringSync().toLowerCase();
    expect(
      text.contains('локальн'),
      isTrue,
      reason: 'README не называет golden-тесты локальными',
    );
    expect(
      text.contains('--update-goldens'),
      isTrue,
      reason: 'README не называет команду снятия эталонов',
    );
  });

  test('обычный flutter test не подхватывает test_golden', () {
    // flutter test без аргументов обходит только test/: сравнение с
    // эталоном живёт в test_golden/, а в test/ его быть не должно. Файл
    // стража исключён - он сам содержит строку поиска.
    final List<File> goldenFiles = _dartFiles(
      Directory('${package.path}/test_golden'),
    );
    expect(
      goldenFiles.where(
        (File file) => file.readAsStringSync().contains('matchesGoldenFile'),
      ),
      isNotEmpty,
      reason: 'в test_golden нет ни одного сравнения с эталоном',
    );
    final List<File> plainFiles = _dartFiles(Directory('${package.path}/test'))
        .where((File file) => !file.path.endsWith('golden_guard_test.dart'))
        .toList();
    for (final File file in plainFiles) {
      expect(
        file.readAsStringSync().contains('matchesGoldenFile'),
        isFalse,
        reason:
            '${file.path}: сравнение с эталоном в test/ - его '
            'подхватит обычный flutter test',
      );
    }
  });
}
