/// Экран встроенного плеера (W6-параллель, Choreia): полный маршрут окна
/// поверх `ChoreiaPlayer` из пакета `choreia`.
///
/// Путь данных - тот же, что у байтовых маршрутов сервера
/// (app/http/server.py, media.py, hls.py):
///   1. `get_video(id)` под правом `read` называет дорожки строки;
///   2. берётся первая целая видеодорожка (`kind=video`, не `missing`,
///      путь назван) и первый sidecar-субтитр `.vtt`/`.srt`;
///   3. право `watch` подписывается ДО байтов (до открытия источника):
///      `/media`, `/subs` и `/hls` под ним (`app/http/scopes.py`);
///   4. `MediaSource` несёт адрес `/media/<file_id>`, заголовок
///      `Authorization: Bearer <token>` и пин сертификата слушателя; субтитры -
///      `SubtitleSource.url(/subs/<file_id>)` (тот же origin, поэтому шлюз
///      Choreia применяет к ним те же заголовки и пин);
///   5. движок создаётся инъекцией фабрики: production - `MpvEngine` с
///      видеотекстурой, тест - `FakePlaybackEngine` без нативной части.
///
/// Честные отказы называются текстом, а не пустым экраном: `create()` вернул
/// null (libmpv не поднялся), `MissingPluginException` (нативная часть не
/// подключена), отказ фасада (`ApiFailure`, поле `error`) и отказ движка
/// (встроенная панель Choreia). «Повторить» переоткрывает источник с
/// последней позиции, «Открыть в браузере» ведёт на страницу `/watch/<id>`
/// (`Facade.watchUrl` + `UrlOpener`).
///
/// Контроллер принадлежит экрану и закрывается ровно один раз в [dispose]
/// (движок закрывает контроллер, как IF-2 Choreia); если движок создан, а
/// контроллер ещё нет, движок закрывается напрямую - двойного закрытия нет.
library;

import 'dart:async';

import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'access.dart';
import 'api_client.dart';
import 'media_access.dart';
import 'player.dart';
import 'theme.dart';
import 'i18n.dart';

/// Заголовок экрана, пока название строки не прочитано.
const String kPlayerTitle = 'Плеер';

/// Подпись браузерного выхода: страница `/watch/<id>` остаётся запасным
/// путём, когда встроенный движок недоступен.
const String kOpenInBrowser = 'Открыть в браузере';

/// Подпись повтора с последней позиции.
const String kPlayerRetry = 'Повторить';

/// Что экран называет, пока читает строку.
const String kPlayerOpening = 'плеер открывается…';

/// Нативная часть Choreia не подключена (нет плагина окна/libmpv).
const String kNoPluginText =
    'плеер не открыт: нативная часть Choreia не подключена - плагин окна '
    'не зарегистрирован (MissingPluginException)';

/// `create()` вернул null: libmpv не инициализировался.
const String kNoEngineText =
    'плеер не открыт: движок libmpv не создался (create() вернул null) - '
    'libmpv-2.dll не найден или не загрузился';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get playerScreenPlayerTitle => AppI18n.text((l10n) => l10n.uiPlayerScreenPlayerTitle, kPlayerTitle);
  static String get playerScreenOpenInBrowser => AppI18n.text((l10n) => l10n.uiPlayerScreenOpenInBrowser, kOpenInBrowser);
  static String get playerScreenPlayerRetry => AppI18n.text((l10n) => l10n.uiPlayerScreenPlayerRetry, kPlayerRetry);
  static String get playerScreenPlayerOpening => AppI18n.text((l10n) => l10n.uiPlayerScreenPlayerOpening, kPlayerOpening);
  static String get playerScreenNoPluginText => AppI18n.text((l10n) => l10n.uiPlayerScreenNoPluginText, kNoPluginText);
  static String get playerScreenNoEngineText => AppI18n.text((l10n) => l10n.uiPlayerScreenNoEngineText, kNoEngineText);
}

/// Движок и id видеотекстуры (у подменённого движка текстуры нет - null).
typedef PlayerEngineHandle = ({PlaybackEngine engine, int? textureId});

/// Фабрика движка: экран создаёт движок ею, тест подменяет её фейком.
/// `null` - движка нет (названный отказ экрана).
typedef PlayerEngineFactory = Future<PlayerEngineHandle?> Function();

/// Движок по умолчанию: нативный mpv и видеотекстура окна.
///
/// `create()` может бросить `MissingPluginException` (плагин не подключён) -
/// движок закрывается, исключение уходит экрану, который называет отказ.
Future<PlayerEngineHandle?> createMpvPlayerEngine() async {
  final MpvEngine engine = MpvEngine();
  try {
    final int? textureId = await engine.create();
    if (textureId == null) {
      await engine.dispose();
      return null;
    }
    return (engine: engine, textureId: textureId);
  } on Object {
    await engine.dispose();
    rethrow;
  }
}

/// Первая целая видеодорожка строки - тот же фильтр, что `openDetail`
/// (ui_src/app.js:3677) и `_video_file` сервера: `kind=video`, файл не
/// пропал, путь назван. `null` - играть нечего, и экран это называет.
Map<String, Object?>? firstVideoTrack(List<Map<String, Object?>> files) {
  for (final Map<String, Object?> file in files) {
    if (file['kind'] != 'video' || file['missing'] == true) continue;
    if (file['path'] is String && (file['path'] as String).isNotEmpty) {
      return file;
    }
  }
  return null;
}

/// Первый sidecar-субтитр `.vtt`/`.srt` - то, что `/subs/<id>` умеет отдать
/// (app/http/media.py: send_subs отвергает прочий формат кодом 415).
/// `null` - субтитров нет: это не отказ, плеер играет без них.
Map<String, Object?>? firstSubtitleTrack(List<Map<String, Object?>> files) {
  for (final Map<String, Object?> file in files) {
    if (file['kind'] != 'subtitle' || file['missing'] == true) continue;
    final Object? path = file['path'];
    if (path is! String || path.isEmpty) continue;
    final String lower = path.toLowerCase();
    if (lower.endsWith('.vtt') || lower.endsWith('.srt')) return file;
  }
  return null;
}

/// Числовой id файла строки (`files[].id` из repo.video_detail) или null.
int? fileIdOf(Map<String, Object?> file) {
  final Object? id = file['id'];
  return id is num ? id.toInt() : null;
}

/// Полноэкранный маршрут встроенного плеера для строки [videoId].
class PlayerScreen extends StatefulWidget {
  /// Создаёт экран: права [access] уже прочитаны вызывающим экраном, адреса
  /// байтов и реквизиты доверия даёт [media], [engineFactory] подменяется в
  /// тесте.
  const PlayerScreen({
    super.key,
    required this.videoId,
    required this.facade,
    required this.media,
    required this.access,
    required this.opener,
    this.engineFactory,
  });

  /// Id строки библиотеки (`get_video`).
  final int videoId;

  /// Транспорт фасада: чтение строки и адрес страницы `/watch/<id>`.
  final Facade facade;

  /// Адреса байтовых маршрутов, ключ и пин.
  final MediaAccess media;

  /// Права ключа - `read` до чтения строки, `watch` до байтов.
  final Access access;

  /// Системный браузер для «Открыть в браузере».
  final UrlOpener opener;

  /// Фабрика движка; `null` - нативный mpv.
  final PlayerEngineFactory? engineFactory;

  @override
  State<PlayerScreen> createState() => _PlayerScreenState();
}

class _PlayerScreenState extends State<PlayerScreen> {
  PlayerEngineHandle? _handle;
  ChoreiaController? _controller;
  StreamSubscription<ChoreiaEvent>? _events;
  MediaSource? _source;

  bool _loading = true;
  String? _refusal;
  String? _notice;
  String _title = '';

  /// Последняя позиция движка: ею «Повторить» переоткрывает источник.
  Duration _lastPosition = Duration.zero;

  @override
  void initState() {
    super.initState();
    unawaited(_start());
  }

  @override
  void dispose() {
    _events?.cancel();
    _events = null;
    final ChoreiaController? controller = _controller;
    _controller = null;
    if (controller != null) {
      // Контроллер владеет движком и закрывает его сам (IF-2 Choreia).
      unawaited(controller.dispose());
    } else {
      // Движок создан, а контроллер - нет: закрываем движок напрямую.
      final PlayerEngineHandle? handle = _handle;
      _handle = null;
      unawaited(handle?.engine.dispose());
    }
    super.dispose();
  }

  /// Читает строку, выбирает дорожки и открывает источник.
  Future<void> _start() async {
    if (mounted) {
      setState(() {
        _loading = true;
        _refusal = null;
      });
    }
    final Access access = widget.access;
    if (!access.has('read')) {
      _refuse('плеер не открыт: ${access.denial('read')}');
      return;
    }
    final Map<String, Object?> detail;
    try {
      detail = await widget.facade.call('get_video', widget.videoId);
    } on ApiFailure catch (failure) {
      _refuse('плеер не открыт: ${failure.reason}');
      return;
    } on Object catch (error) {
      _refuse('плеер не открыт: $error');
      return;
    }
    if (!mounted) return;
    final Object? refusal = detail['error'];
    if (refusal is String && refusal.isNotEmpty) {
      _refuse('плеер не открыт: $refusal');
      return;
    }
    final List<Map<String, Object?>> files =
        (detail['files'] as List?)?.cast<Map<String, Object?>>() ??
            const <Map<String, Object?>>[];
    final Map<String, Object?>? video = firstVideoTrack(files);
    final int? videoFileId = video == null ? null : fileIdOf(video);
    if (videoFileId == null) {
      _refuse('плеер не открыт: целой видеодорожки нет - смотреть нечего '
          '(не скачано или пропало с диска)');
      return;
    }
    final Map<String, Object?>? subtitle = firstSubtitleTrack(files);
    final int? subtitleFileId = subtitle == null ? null : fileIdOf(subtitle);
    // Право watch решает байты (/media, /subs, /hls): подписывается до
    // открытия источника, а не после 403 сервера.
    if (!access.has('watch')) {
      _refuse('плеер не открыт: ${access.denial('watch')}');
      return;
    }
    if (mounted) {
      setState(() => _title = detail['title'] is String
          ? detail['title'] as String
          : '');
    }
    final MediaSource source = MediaSource(
      url: widget.media.mediaUrl(videoFileId),
      // Тот же ключ, что предъявляет фасад; значение не печатается (SEC-3).
      headers: <String, String>{
        'Authorization': 'Bearer ${widget.media.token}',
      },
      certSha256: widget.media.certSha256,
      subtitles: subtitleFileId == null
          ? null
          : SubtitleSource.url(widget.media.subsUrl(subtitleFileId)),
    );
    await _open(source);
  }

  /// Создаёт движок и контроллер и открывает [source].
  Future<void> _open(MediaSource source) async {
    _source = source;
    final PlayerEngineFactory factory =
        widget.engineFactory ?? createMpvPlayerEngine;
    PlayerEngineHandle? handle;
    try {
      handle = await factory();
    } on MissingPluginException {
      _refuse(_L10n.playerScreenNoPluginText);
      return;
    } on Object catch (error) {
      _refuse('плеер не открыт: движок не создан: $error');
      return;
    }
    if (!mounted) {
      // Маршрут снят, пока создавался движок: закрываем его и не заводим
      // контроллер - иначе он пережил бы экран.
      await handle?.engine.dispose();
      return;
    }
    if (handle == null) {
      _refuse(_L10n.playerScreenNoEngineText);
      return;
    }
    _handle = handle;
    final ChoreiaController controller = ChoreiaController(engine: handle.engine);
    _controller = controller;
    _events = controller.events.listen(_onEvent);
    setState(() => _loading = false);
    try {
      await controller.open(source.copyWith(startPosition: _lastPosition));
    } on ChoreiaError {
      // Экран снят, пока открывался источник: dispose уже закрыл контроллер,
      // а отказы движка приходят событиями, а не исключением.
    }
  }

  /// События контроллера: позиция для повтора; отказ движка называет
  /// встроенная панель Choreia (ErrorView), дублировать его не нужно.
  void _onEvent(ChoreiaEvent event) {
    switch (event) {
      case PositionChanged(:final Duration position):
        _lastPosition = position;
      case ErrorOccurred():
      case StateChanged():
      case DurationChanged():
      case BufferedChanged():
      case TracksChanged():
      case TrackSelected():
      case Completed():
      case Reconnecting():
        break;
    }
  }

  /// «Повторить»: с последней позиции через тот же контроллер (open - путь
  /// повтора в Choreia, FR-17), а до контроллера - с начала чтения строки.
  Future<void> _retry() async {
    final ChoreiaController? controller = _controller;
    final MediaSource? source = _source;
    if (controller == null || source == null) {
      await _start();
      return;
    }
    try {
      await controller.open(source.copyWith(startPosition: _lastPosition));
    } on ChoreiaError {
      // Контроллер закрыт: экран уже снят.
    }
  }

  /// Запасной путь: страница `/watch/<id>` тем же браузером, что у карточки.
  Future<void> _openInBrowser() async {
    final String? failure =
        await widget.opener.open(widget.facade.watchUrl(widget.videoId));
    if (!mounted || failure == null) return;
    setState(() => _notice = failure);
  }

  /// Называет отказ текстом: пустой экран выглядел бы «ещё грузится».
  void _refuse(String text) {
    if (!mounted) return;
    setState(() {
      _loading = false;
      _refusal = text;
    });
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ChoreiaController? controller = _controller;
    final String? refusal = _refusal;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      appBar: AppBar(
        title: Text(_title.isEmpty ? _L10n.playerScreenPlayerTitle : _title),
        actions: <Widget>[
          TextButton(
            onPressed: _openInBrowser,
            child: Text(_L10n.playerScreenOpenInBrowser),
          ),
        ],
      ),
      body: Column(
        children: <Widget>[
          if (_notice != null)
            Padding(
              padding: EdgeInsets.symmetric(
                  horizontal: kMetrics.s4, vertical: kMetrics.s2),
              child: Semantics(
                liveRegion: true,
                container: true,
                label: 'ответ действия: $_notice',
                child: Semantics(
                  excludeSemantics: true,
                  child: Text(_notice!,
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: theme.colorScheme.error)),
                ),
              ),
            ),
          Expanded(
            child: _loading
                ? Center(
                    child: Text(_L10n.playerScreenPlayerOpening,
                        style: theme.textTheme.bodySmall),
                  )
                : refusal != null
                    ? _refusalPanel(context, refusal)
                    : controller == null
                        ? Center(
                            child: Text(_L10n.playerScreenNoEngineText,
                                style: theme.textTheme.bodySmall),
                          )
                        : ChoreiaPlayer(
                            controller: controller,
                            textureId: _handle?.textureId,
                            // Окно программы русское целиком: подписи
                            // Choreia берутся из русского словаря, а не из
                            // системной локали (английский - только явно).
                            locale: const Locale('ru'),
                            autofocus: true,
                          ),
          ),
        ],
      ),
    );
  }

  /// Панель отказа до движка: причина, повтор и браузерный выход.
  ///
  /// Прокручивается: длинный отказ сервера с крупным текстом выше окна
  /// (факт adaptive_layout_test: 600x500 при масштабе 2.0), а цели должны
  /// остаться достижимыми. В обычном окне содержимое остаётся по центру.
  Widget _refusalPanel(BuildContext context, String refusal) {
    final ThemeData theme = Theme.of(context);
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) =>
          SingleChildScrollView(
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: constraints.maxHeight),
          child: Padding(
            padding: EdgeInsets.all(kMetrics.s5),
            child: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Semantics(
                    liveRegion: true,
                    container: true,
                    label: refusal,
                    child: Semantics(
                      excludeSemantics: true,
                      child: Text(
                        refusal,
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodyMedium
                            ?.copyWith(color: theme.colorScheme.error),
                      ),
                    ),
                  ),
                  SizedBox(height: kMetrics.s4),
                  Wrap(
                    spacing: kMetrics.gapCta,
                    runSpacing: kMetrics.s2,
                    alignment: WrapAlignment.center,
                    children: <Widget>[
                      FilledButton(
                          onPressed: _retry, child: Text(_L10n.playerScreenPlayerRetry)),
                      OutlinedButton(
                        onPressed: _openInBrowser,
                        child: Text(_L10n.playerScreenOpenInBrowser),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
