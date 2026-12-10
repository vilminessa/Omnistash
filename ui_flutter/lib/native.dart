/// Нативные цели окна (W6): проводник, системный плеер и файл журнала
/// выполняет само Flutter-окно - оно нативное, а не страница сервера.
///
/// Канон - нативные обработчики прежнего окна (`app/gui.py` до переложения
/// 122615d: `open_path`/`open_file`/`open_folder`/`open_log`) и цели с
/// `data-native` в ui_src/app.js («Открыть папку», «Файл журнала»). По HTTP
/// эти цели не выполняются: `app/http/scopes.py: NATIVE` держит их ради
/// честного 403 устаревшим клиентам («доступно только на сервере»).
/// `pick_folder` сюда не входит: диалог папки не возвращается (§2, §4),
/// путь вводится текстом и решает сервер.
///
/// Ни одной pub-зависимости: `dart:io` Process и ассоциации Windows - то,
/// что уже есть на машине; рантайм окна ничего не скачивает
/// (docs/FLUTTER-TRANSITION.md §7). Аргументы передаются списком, а не
/// конкатенацией строки, и оболочка не участвует: `cmd /c start` повторно
/// парсит строку, и `&`, `|`, `%` из пути или URL исполнились бы как
/// команда (см. `shellExecuteArgs`).
library;

import 'dart:io';

/// Итог нативной цели журнала: путь файла (канон ответа `open_log` несёт
/// `path`, и ui_src/app.js:7363 печатает `«Журнал: <path>»`) и текст отказа
/// (null - журнал открыт).
typedef LogOpen = ({String? path, String? failure});

/// Аргументы открытия цели ассоциацией Windows без оболочки:
/// `rundll32 url.dll,FileProtocolHandler <цель>` - это ShellExecute, а не
/// командная строка. `cmd /c start` повторно парсит строку (`&`, `|`, `%`
/// из URL или имени файла исполнились бы как команда): здесь цель - один
/// элемент списка аргументов, метасимволы остаются буквами.
List<String> shellExecuteArgs(String target) =>
    <String>['url.dll,FileProtocolHandler', target];

/// Нативные цели окна. Отказ возвращается текстом (null - цель выполнена):
/// отказ называется, а не глотается - молчание выглядело бы успехом.
abstract class Opener {
  /// Открыть папку в проводнике; файл - с выделением в его папке.
  Future<String?> openFolder(String path);

  /// Открыть файл системным плеером (ассоциация Windows по расширению).
  Future<String?> openFile(String path);

  /// Открыть файл журнала в ассоциированной программе.
  Future<LogOpen> openLog();
}

/// Путь журнала: `%LOCALAPPDATA%\Omnistash\omnistash.log` - тот же профиль,
/// что `app/paths.py: profile_dir()/log_path()`. null - переменной нет:
/// app/paths.py в этом случае берёт папку программы, а окно честно
/// отказывает - неизвестную папку журнала не открываем наугад.
String? logPathFrom(Map<String, String> environment) {
  final String? local = environment['LOCALAPPDATA'];
  if (local == null || local.isEmpty) return null;
  return '$local${Platform.pathSeparator}Omnistash'
      '${Platform.pathSeparator}omnistash.log';
}

/// Реальная Windows-реализация через Process (без новых зависимостей):
/// проводник - `explorer.exe`, файл - ассоциация Windows через ShellExecute
/// (`rundll32 url.dll,FileProtocolHandler`), журнал - файл профиля сервера
/// той же машины.
class NativeOpener implements Opener {
  /// environment подменяется тестом: путь журнала проверяется без записи
  /// в настоящий профиль.
  const NativeOpener({this.environment});

  final Map<String, String>? environment;

  @override
  Future<String?> openFolder(String path) async {
    final String target = path.trim();
    if (target.isEmpty) return 'путь пуст - открывать нечего';
    if (!Platform.isWindows) {
      return 'нативные цели окна доступны только на Windows';
    }
    final bool file = File(target).existsSync();
    if (!file && !Directory(target).existsSync()) {
      return 'путь не найден на диске: $target';
    }
    try {
      // explorer /select, <файл> выделяет строку в проводнике; папка
      // открывается сама. Выход explorer не ждётся и код возврата не
      // читается: он отдаёт 1 и при успехе (факт Windows), а ожидание могло
      // бы подвесить окно на живом shell-процессе.
      final List<String> args =
          file ? <String>['/select,', target] : <String>[target];
      await Process.start('explorer.exe', args);
      return null;
    } on Object catch (error) {
      return 'папка не открыта: $error';
    }
  }

  @override
  Future<String?> openFile(String path) async {
    final String target = path.trim();
    if (target.isEmpty) return 'путь пуст - открывать нечего';
    if (!Platform.isWindows) {
      return 'нативные цели окна доступны только на Windows';
    }
    if (!File(target).existsSync()) {
      return 'файл не найден на диске: $target';
    }
    try {
      // ShellExecute через rundll32 (см. shellExecuteArgs): ассоциация
      // Windows - плеер по умолчанию, без окна cmd.exe и его повторного
      // разбора строки. Цель - отдельный элемент списка аргументов.
      final ProcessResult result =
          await Process.run('rundll32.exe', shellExecuteArgs(target));
      if (result.exitCode != 0) {
        return 'файл не открыт: rundll32 вернул ${result.exitCode}: '
            '${_clip(result.stderr.toString())}';
      }
      return null;
    } on Object catch (error) {
      return 'файл не открыт: $error';
    }
  }

  @override
  Future<LogOpen> openLog() async {
    final String? path = logPathFrom(environment ?? Platform.environment);
    if (path == null) {
      return (path: null,
          failure: 'журнал не открыт: папка профиля не найдена '
              '(LOCALAPPDATA не задан)');
    }
    try {
      final File file = File(path);
      // Канон open_log: папка профиля и пустой журнал создаются, если их
      // ещё нет, - открывать нечего не значит «молча ничего не делать».
      await file.parent.create(recursive: true);
      if (!await file.exists()) await file.writeAsString('');
    } on Object catch (error) {
      return (path: path, failure: 'журнал не создан: $path: $error');
    }
    final String? failure = await openFile(path);
    return (path: path,
        failure: failure == null ? null : 'журнал не открыт: $failure');
  }
}

String _clip(String text, [int max = 160]) =>
    text.length <= max ? text : text.substring(0, max);
