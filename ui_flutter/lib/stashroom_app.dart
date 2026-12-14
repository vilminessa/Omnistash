/// Stashroom (W3d): оболочка клиента после подключения.
///
/// Здесь нет серверных вкладок (`OmnistashTabs`): Stashroom - клиент
/// просмотра, а не окно сервера. По правам ключа из `GET /whoami`:
///   * есть `read` - открывается библиотека (`LibraryHome`) - тот же экран,
///     что у окна Omnistash, потому что контракт фасада один;
///   * нет `read` (или права не прочитаны) - библиотека НЕ рисуется пустой:
///     причина называется текстом (`Access.denial`), и предлагается
///     подключиться другим ключом.
/// Разделы, которые живут только на сервере (очередь, синхронизация,
/// настройки, участники и обмен), названы заглушкой в меню «Разделы
/// сервера»: пустоты вместо них нет - человек читает, что раздел скрыт и
/// где он открывается.
///
/// Сохранённый ключ проверяется при старте: отклонённый сервером
/// (401/403/битый ответ) стирается из профиля и экран подключения называет
/// причину; транспортный отказ (сервер не запущен) файл не стирает - адрес
/// остаётся для повтора.

library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'library_view.dart';
import 'media_access.dart';
import 'stashroom_connect.dart';
import 'theme.dart';
import 'i18n.dart';

/// Раздел окна сервера, которого у Stashroom нет: заголовок и что там
/// ведётся. Каждый назван заглушкой, а не пустотой.
typedef StashroomHiddenSection = ({String title, String note});

const List<StashroomHiddenSection> kStashroomHiddenSections =
    <StashroomHiddenSection>[
  (title: 'Очередь', note: 'загрузки и журнал очереди ведутся на сервере'),
  (
    title: 'Синхронизация',
    note: 'источники, расписание и ход синхронизации ведутся на сервере'
  ),
  (
    title: 'Настройки сервера',
    note: 'настройки, хранилища и доступ по HTTPS меняются в окне Omnistash'
  ),
  (
    title: 'Участники и обмен',
    note: 'доверие mesh, привязка устройств и передача файлов доступны '
        'только окну сервера'
  ),
];

/// Текст заглушки раздела: что скрыто и где открывается.
const String kStashroomHiddenSectionNote =
    'Раздел скрыт в Stashroom: он доступен только в окне Omnistash на '
    'сервере.';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get httpPairing => AppI18n.text((l10n) => l10n.httpPairing, kUnpairedText);
  static String get stashroomAppStashroomHiddenSectionNote => AppI18n.text((l10n) => l10n.uiStashroomAppStashroomHiddenSectionNote, kStashroomHiddenSectionNote);
}

/// Корень Stashroom: MaterialApp, экран подключения или библиотека.
class StashroomApp extends StatefulWidget {
  const StashroomApp({
    super.key,
    required this.store,
    required this.gateway,
    this.themeId = kDefaultThemeId,
  });

  final StashroomStore store;
  final StashroomGateway gateway;

  /// Тема окна: клиент красится той же палитрой реестра (app/themes.py).
  final String themeId;

  @override
  State<StashroomApp> createState() => _StashroomAppState();
}

class _StashroomAppState extends State<StashroomApp> {
  Facade? _facade;
  Access? _access;

  /// Сессия в памяти: открытая или последняя отклонённая - её адрес и пин
  /// заполняют экран подключения после отказа.
  StashroomSession? _session;
  bool _checking = false;
  String _problem = '';

  @override
  void initState() {
    super.initState();
    final StashroomLoad load = widget.store.load();
    _problem = load.problem;
    final StashroomSession? saved = load.session;
    if (saved != null) {
      _session = saved;
      _checking = true;
      _openSaved(saved);
    }
  }

  /// Проверка сохранённого ключа: /whoami решает, открыть библиотеку или
  /// назвать отказ. Отклонённый ключ стирается из профиля, транспортный
  /// отказ оставляет файл (сервер мог быть просто выключен).
  Future<void> _openSaved(StashroomSession session) async {
    try {
      final Facade facade = await widget.gateway.open(
          session.endpoint, session.pin,
          token: session.token);
      final Access access = await facade.access();
      if (!mounted) return;
      if (access.refusal != null) {
        // Стирается только явно отклонённый ключ (401 - текст «не привязан»):
        // отказ транспорта (сервер выключен) или непрочитанные права не
        // повод терять сохранённый ключ навсегда.
        final bool rejected = access.refusal == _L10n.httpPairing;
        if (rejected) widget.store.clear();
        setState(() {
          _checking = false;
          _facade = null;
          _access = null;
          _problem = rejected
              ? 'Сохранённый ключ не принят сервером: ${access.refusal}'
              : 'Права сохранённого ключа не прочитаны: ${access.refusal}';
        });
        return;
      }
      setState(() {
        _checking = false;
        _facade = facade;
        _access = access;
      });
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _checking = false;
        _facade = null;
        _access = null;
        _problem = 'Сохранённый ключ не прочитан: $error';
      });
    }
  }

  void _onConnected(Facade facade, Access access, StashroomSession session) {
    setState(() {
      _facade = facade;
      _access = access;
      _session = session;
      _problem = '';
    });
  }

  /// Отключение: ключ стирается из профиля человека - это его жест.
  void _disconnect() {
    widget.store.clear();
    setState(() {
      _facade = null;
      _access = null;
      _session = null;
      _problem = '';
    });
  }

  @override
  Widget build(BuildContext context) {
    final Facade? facade = _facade;
    final Access? access = _access;
    final Widget home;
    if (_checking) {
      home = const _CheckingHome();
    } else if (facade != null && access != null) {
      home = StashroomHome(
          facade: facade,
          access: access,
          session: _session!,
          onDisconnect: _disconnect);
    } else {
      home = StashroomConnectScreen(
        gateway: widget.gateway,
        store: widget.store,
        onConnected: _onConnected,
        initialAddress: _session?.endpoint.authority ?? '',
        initialPin: _session?.pin ?? '',
        problem: _problem,
      );
    }
    return MaterialApp(
      title: kStashroomAppName,
      debugShowCheckedModeBanner: false,
      theme: buildTheme(widget.themeId),
      home: home,
    );
  }
}

class _CheckingHome extends StatelessWidget {
  const _CheckingHome();

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const CircularProgressIndicator(),
            SizedBox(height: kMetrics.s3),
            const Text('Подключение к сохранённому серверу…'),
          ],
        ),
      ),
    );
  }
}

/// Главный экран Stashroom: библиотека по правам плюс названные заглушки
/// серверных разделов.
class StashroomHome extends StatelessWidget {
  const StashroomHome({
    super.key,
    required this.facade,
    required this.access,
    required this.session,
    this.onDisconnect,
  });

  final Facade facade;
  final Access access;
  final StashroomSession session;
  final VoidCallback? onDisconnect;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final MediaAccess? media = facade is MediaAccess ? facade as MediaAccess : null;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const Text(kStashroomAppName),
            Text(session.endpoint.authority,
                style: theme.textTheme.bodySmall),
          ],
        ),
        actions: <Widget>[
          IconButton(
            key: const ValueKey<String>('stashroom-sections'),
            tooltip: 'Разделы сервера',
            icon: const Icon(Icons.dns_outlined),
            onPressed: () => _showSections(context),
          ),
          if (onDisconnect != null)
            IconButton(
              key: const ValueKey<String>('stashroom-disconnect'),
              tooltip: 'Отключиться',
              icon: const Icon(Icons.logout),
              onPressed: onDisconnect,
            ),
        ],
      ),
      body: access.has(kStashroomReadScope)
          ? LibraryHome(facade: facade, media: media)
          : _NoLibrary(access: access, onReconnect: onDisconnect),
    );
  }

  /// Заглушки серверных разделов: список раскрывается диалогом, а не
  /// пустой панелью.
  Future<void> _showSections(BuildContext context) => showDialog<void>(
        context: context,
        builder: (BuildContext context) => AlertDialog(
          title: const Text('Разделы сервера'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                for (final StashroomHiddenSection section
                    in kStashroomHiddenSections) ...<Widget>[
                  Text(section.title,
                      style: Theme.of(context).textTheme.titleSmall),
                  Text(section.note,
                      style: Theme.of(context).textTheme.bodySmall),
                  SizedBox(height: kMetrics.s2),
                ],
                Text(_L10n.stashroomAppStashroomHiddenSectionNote,
                    style: Theme.of(context).textTheme.bodyMedium),
              ],
            ),
          ),
          actions: <Widget>[
            TextButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('Понятно')),
          ],
        ),
      );
}

/// Нет права читать библиотеку: причина названа, пустой список не рисуется.
class _NoLibrary extends StatelessWidget {
  const _NoLibrary({required this.access, this.onReconnect});

  final Access access;
  final VoidCallback? onReconnect;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Icon(Icons.lock_outline,
                size: 40, color: theme.colorScheme.onSurfaceVariant),
            SizedBox(height: kMetrics.s3),
            Text('Библиотека недоступна',
                style: theme.textTheme.titleMedium),
            SizedBox(height: kMetrics.s2),
            Semantics(
              liveRegion: true,
              child: Text(
                access.denial(kStashroomReadScope),
                key: const ValueKey<String>('stashroom-rights-refusal'),
                textAlign: TextAlign.center,
              ),
            ),
            SizedBox(height: kMetrics.s2),
            Text(
              'Ключ выдан сервером без права читать библиотеку. Подключитесь '
              'другим кодом привязки или попросите сервер выдать ключ с '
              'правом read.',
              style: theme.textTheme.bodySmall,
              textAlign: TextAlign.center,
            ),
            if (onReconnect != null) ...<Widget>[
              SizedBox(height: kMetrics.s4),
              OutlinedButton(
                key: const ValueKey<String>('stashroom-reconnect'),
                onPressed: onReconnect,
                child: const Text('Подключиться другим ключом'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
