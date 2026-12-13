/// Встраиваемый плеер Omnistash поверх Choreia (W4, docs/FLUTTER-TRANSITION).
///
/// Канон поведения: карточка строки зовёт `UrlOpener.open(watchUrl)`.
/// Если адрес - страница `/watch/<id>` НАШЕГО сервера, `EmbeddedPlayerOpener`
/// открывает `EmbeddedPlayerPage` с байтами `/media/<id>` и теми же
/// токеном и пином сертификата, что у HTTP-фасада (IF-3, IF-4);
/// внешний адрес площадки уходит в системный браузер, как раньше.
/// Движок (libmpv, LGPL - динамическая DLL, vendor/choreia/VENDOR.md)
/// недоступен - страница называет причину и предлагает браузер, а не
/// притворяется плеером (FR-15).
library;

import 'dart:async';

import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';

import 'api_client.dart';
import 'native.dart' show LogOpen;
import 'player.dart';

/// id видео из адреса страницы воспроизведения НАШЕГО сервера.
///
/// `null` - это не `https://<host>:<port>/watch/<digits>` этого сервера:
/// внешний адрес площадки, чужой порт или мусор - всё уходит в браузер.
int? videoIdOfWatchUrl(String url, String host, int port) {
  final Uri? uri = Uri.tryParse(url);
  if (uri == null || uri.scheme != 'https' || uri.host != host) {
    return null;
  }
  if (uri.hasPort && uri.port != port) {
    return null;
  }
  final String path = uri.path;
  if (!path.startsWith('/watch/')) {
    return null;
  }
  final String tail = path.substring('/watch/'.length);
  if (tail.isEmpty || !RegExp(r'^[0-9]+$').hasMatch(tail)) {
    return null;
  }
  return int.tryParse(tail);
}

/// Адрес байтов видео: тот же origin, что у фасада (server.py: `/media`).
Uri mediaUriOf(int videoId, String host, int port) =>
    Uri.parse('https://$host:$port/media/$videoId');

/// MediaSource для нашего сервера: только Authorization и пин (IF-3, SEC-2).
///
/// Заголовок один и белый (allowedHeaderNames choreia), пин - sha256 DER
/// слушателя, как у HTTP-фасада; значения не логируются (SEC-3).
MediaSource buildEmbeddedSource({
  required Uri url,
  required String token,
  required String certSha256,
}) {
  return MediaSource(
    url: url,
    headers: <String, String>{'Authorization': 'Bearer $token'},
    certSha256: certSha256,
  );
}

/// Запущенный движок: текстура для виджета + опциональная статистика
/// (соотношение сторон). Шов для тестов: боевой путь - `bootMpvEngine`.
class EmbeddedEngineHandle {
  const EmbeddedEngineHandle({
    required this.engine,
    required this.textureId,
    this.stats,
  });

  final PlaybackEngine engine;
  final int textureId;
  final Future<Map<String, Object?>?> Function()? stats;
}

/// Запуск libmpv: null - DLL нет или движок не поднялся (названная причина).
Future<EmbeddedEngineHandle?> bootMpvEngine() async {
  final MpvEngine mpv = MpvEngine();
  final int? textureId = await mpv.create();
  if (textureId == null) {
    await mpv.dispose();
    return null;
  }
  return EmbeddedEngineHandle(
    engine: mpv,
    textureId: textureId,
    stats: mpv.stats,
  );
}

/// Открывает страницу плеера для адресов нашего сервера; остальное - браузер.
class EmbeddedPlayerOpener implements UrlOpener {
  EmbeddedPlayerOpener({
    required this.navigator,
    required this.client,
    this.fallback = const BrowserOpener(),
    this.boot,
  });

  /// Ключ навигатора MaterialApp (app.dart): push страницы без контекста.
  final GlobalKey<NavigatorState> navigator;

  /// HTTP-фасад: host/port/token/пин читаются в момент открытия
  /// (токен мог смениться после /pair - adoptToken).
  final ApiClient? client;

  /// Системный браузер для внешних адресов и отказов.
  final UrlOpener fallback;

  /// Шов запуска движка (тесты подменяют; null - боевой bootMpvEngine).
  final Future<EmbeddedEngineHandle?> Function()? boot;

  // Нативные цели окна не касаются плеера: их делает тот же fallback
  // (системный открыватель), что открывает внешние адреса.
  @override
  Future<String?> openFolder(String path) => fallback.openFolder(path);

  @override
  Future<String?> openFile(String path) => fallback.openFile(path);

  @override
  Future<LogOpen> openLog() => fallback.openLog();

  @override
  Future<String?> open(String url) async {
    final ApiClient? maybe = client;
    if (maybe == null) {
      return fallback.open(url);
    }
    final int? videoId = videoIdOfWatchUrl(url, maybe.host, maybe.port);
    if (videoId == null) {
      return fallback.open(url);
    }
    final NavigatorState? nav = navigator.currentState;
    if (nav == null) {
      return 'окно ещё не готово - страница плеера не открыта';
    }
    // Не-null локальные значения: builder - замыкание, промоушен в него
    // не переносится.
    final Uri mediaUrl = mediaUriOf(videoId, maybe.host, maybe.port);
    final String token = maybe.token;
    final String pin = maybe.certSha256;
    nav.push<void>(MaterialPageRoute<void>(
      builder: (BuildContext context) => EmbeddedPlayerPage(
        mediaUrl: mediaUrl,
        token: token,
        certSha256: pin,
        watchUrl: url,
        browserOpener: fallback,
        boot: boot,
      ),
    ));
    return null;
  }
}

/// Страница воспроизведения одного видео.
class EmbeddedPlayerPage extends StatefulWidget {
  const EmbeddedPlayerPage({
    super.key,
    required this.mediaUrl,
    required this.token,
    required this.certSha256,
    required this.watchUrl,
    required this.browserOpener,
    this.boot,
  });

  final Uri mediaUrl;
  final String token;
  final String certSha256;

  /// Страница `/watch/<id>` для фоллбэка в браузер.
  final String watchUrl;
  final UrlOpener browserOpener;
  final Future<EmbeddedEngineHandle?> Function()? boot;

  @override
  State<EmbeddedPlayerPage> createState() => _EmbeddedPlayerPageState();
}

class _EmbeddedPlayerPageState extends State<EmbeddedPlayerPage> {
  ChoreiaController? _controller;
  StreamSubscription<ChoreiaEvent>? _events;
  int? _textureId;
  double? _aspectRatio;
  bool _aspectChecked = false;

  /// null - запущен (или движок запускается); иначе - названная причина
  /// отказа (libmpv недоступен, ошибка открытия).
  String? _problem = 'Запуск движка…';
  String? _fallbackFailure;

  @override
  void initState() {
    super.initState();
    unawaited(_start());
  }

  Future<void> _start() async {
    final Future<EmbeddedEngineHandle?> Function() boot =
        widget.boot ?? bootMpvEngine;
    // Присваивание до try: иначе переменная «потенциально не присвоена»
    // и промоушен после проверки не работает.
    EmbeddedEngineHandle? started;
    String? failure;
    try {
      started = await boot();
    } on Object catch (error) {
      failure = 'Движок не запустился: $error';
    }
    if (!mounted) {
      return;
    }
    if (failure != null || started == null) {
      setState(() => _problem = failure ??
          'libmpv недоступен: DLL не найдена или окно не собралось с '
          'MPV_ROOT (см. vendor/choreia/VENDOR.md)');
      return;
    }
    final EmbeddedEngineHandle handle = started;
    final ChoreiaController controller =
        ChoreiaController(engine: handle.engine);
    _controller = controller;
    _events = controller.events.listen(_onEvent);
    _lastHandle = handle;
    setState(() {
      _textureId = handle.textureId;
      _problem = null;
    });
    try {
      await controller.open(buildEmbeddedSource(
        url: widget.mediaUrl,
        token: widget.token,
        certSha256: widget.certSha256,
      ));
    } on ChoreiaError catch (error) {
      if (mounted) {
        setState(() => _problem =
            'Не удалось открыть видео: ${error.code}'
            '${error.message == null ? '' : ' - ${error.message}'}');
      }
    } on Object catch (error) {
      if (mounted) {
        setState(() => _problem = 'Не удалось открыть видео: $error');
      }
    }
  }

  void _onEvent(ChoreiaEvent event) {
    if (!mounted || event is! PositionChanged || _aspectChecked) {
      return;
    }
    // Первый тик позиции - момент, когда mpv уже знает размер кадра:
    // рисуем letterbox по нему, а не растягиваем (как в примере Choreia).
    _aspectChecked = true;
    unawaited(_refreshAspect());
  }

  Future<void> _refreshAspect() async {
    final EmbeddedEngineHandle? handle = _handle;
    final Future<Map<String, Object?>?> Function()? stats = handle?.stats;
    if (stats == null) {
      return;
    }
    final Map<String, Object?>? info = await stats();
    if (!mounted || info == null) {
      return;
    }
    final num? width = info['width'] as num?;
    final num? height = info['height'] as num?;
    if (width == null || height == null || width <= 0 || height <= 0) {
      return;
    }
    setState(() => _aspectRatio = width / height);
  }

  /// Текущий движок для статистики: хранится отдельно от контроллера,
  /// потому что контроллер - владелец, а handle - шов (IF-5: dispose
  /// контроллера освобождает движок).
  EmbeddedEngineHandle? get _handle => _lastHandle;
  EmbeddedEngineHandle? _lastHandle;

  @override
  void dispose() {
    unawaited(_events?.cancel());
    unawaited(_controller?.dispose());
    super.dispose();
  }

  Future<void> _openInBrowser() async {
    final String? failure =
        await widget.browserOpener.open(widget.watchUrl);
    if (mounted) {
      setState(() => _fallbackFailure = failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ChoreiaController? controller = _controller;
    final int? textureId = _textureId;
    final String? problem = _problem;
    return Scaffold(
      appBar: AppBar(title: const Text('Воспроизведение')),
      body: problem != null
          ? _ProblemView(
              problem: problem,
              fallbackFailure: _fallbackFailure,
              onOpenInBrowser: _openInBrowser,
            )
          : controller == null || textureId == null
              ? const Center(child: CircularProgressIndicator())
              : ChoreiaPlayer(
                  controller: controller,
                  textureId: textureId,
                  aspectRatio: _aspectRatio,
                  // Встроенное окно: фокус не воруем у карточки (IF-5).
                  autofocus: false,
                ),
    );
  }
}

/// Отказ движка: причина текстом и запасной путь в браузер (FR-15, FR-17).
class _ProblemView extends StatelessWidget {
  const _ProblemView({
    required this.problem,
    required this.fallbackFailure,
    required this.onOpenInBrowser,
  });

  final String problem;
  final String? fallbackFailure;
  final Future<void> Function() onOpenInBrowser;

  @override
  Widget build(BuildContext context) {
    final TextTheme text = Theme.of(context).textTheme;
    // Отказ с крупным текстом может быть выше окна (факт
    // adaptive_layout_test: 600x500 при масштабе 2.0): тело прокручивается,
    // а браузерный выход остаётся достижимым. В обычном окне - по центру.
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) =>
          SingleChildScrollView(
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: constraints.maxHeight),
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Semantics(
                    liveRegion: true,
                    child: Text(problem, textAlign: TextAlign.center),
                  ),
                  if (fallbackFailure != null) ...<Widget>[
                    const SizedBox(height: 12),
                    Text(fallbackFailure!, textAlign: TextAlign.center,
                        style: text.bodySmall),
                  ],
                  const SizedBox(height: 16),
                  FilledButton(
                    key: const ValueKey<String>('embedded-open-browser'),
                    onPressed: onOpenInBrowser,
                    child: const Text('Открыть в браузере'),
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
