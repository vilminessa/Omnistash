/// Открытие адресов и нативных целей окна: системный браузер, проводник,
/// системный плеер и журнал - без новых pub-зависимостей.
///
/// Карточка видео (W2, шаг 3) имеет три «открыть»: страница воспроизведения
/// сервера `/watch/<id>`, адрес площадки (`webpage_url`) и путь файла на
/// диске. Адреса открывает системный браузер (`open`); нативные цели -
/// `Opener` из native.dart: Flutter-окно само нативное (W6), поэтому
/// `open_file`/`open_folder`/`open_log` выполняются локально, а не по HTTP
/// (`app/http/scopes.py: NATIVE` держит их ради честного 403 устаревшим
/// клиентам).
///
/// Здесь нет ни одной pub-зависимости: ShellExecute через
/// `rundll32 url.dll,FileProtocolHandler` - то, что уже есть на Windows, и
/// рантайм окна ничего не скачивает (docs/FLUTTER-TRANSITION.md §7).
/// Аргументы передаются списком, а не конкатенацией строки: адрес с пробелом
/// или знаком `&` остаётся одним аргументом, а не командой.
library;

import 'dart:io';

import 'native.dart';

/// Открытие адреса. Возвращает текст отказа (null - адрес открыт).
///
/// Нативные цели (папка, файл, журнал) объявлены `Opener`: подмена в тесте
/// видит и точный адрес, и точный путь.
abstract class UrlOpener implements Opener {
  Future<String?> open(String url);
}

/// Системный браузер: ShellExecute без оболочки
/// (`rundll32 url.dll,FileProtocolHandler <адрес>` - обработчик адреса по
/// умолчанию). Нативные цели наследуются от `NativeOpener`: окно одно,
/// открыватель один.
class BrowserOpener extends NativeOpener implements UrlOpener {
  const BrowserOpener();

  @override
  Future<String?> open(String url) async {
    if (url.isEmpty) return 'адрес пуст - открывать нечего';
    if (!url.startsWith('http://') && !url.startsWith('https://')) {
      // Не адрес: путь открывает NativeOpener по точному пути, а системному
      // обработчику адреса чужой путь отдавать нельзя - это было бы
      // молчанием о том, что именно открылось.
      return 'это не адрес http(s): системный обработчик адреса не '
          'вызывается - папку и файл открывает NativeOpener';
    }
    try {
      // Адрес - отдельный элемент списка аргументов, оболочки нет: `&`,
      // `|` и `%` из query-строки остаются буквами (cmd /c start парсил бы
      // строку повторно и исполнил их как команду).
      final result = await Process.run('rundll32.exe', shellExecuteArgs(url));
      if (result.exitCode != 0) {
        return 'браузер не открыт: rundll32 вернул ${result.exitCode}: '
            '${_clip(result.stderr.toString())}';
      }
      return null;
    } on Object catch (error) {
      // rundll32 не найден, процесс не запущен: отказ называется, а не молчит.
      return 'браузер не открыт: $error';
    }
  }
}

String _clip(String text, [int max = 160]) =>
    text.length <= max ? text : text.substring(0, max);
