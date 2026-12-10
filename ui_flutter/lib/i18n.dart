/// Локализация окна (W3, этап 2): тонкая обёртка над AppLocalizations
/// gen_l10n (`lib/l10n`, ARB пишет tools/build_flutter_l10n.py из
/// app/i18n.py) и текущим языком из настроек сервера.
///
/// Язык - настройка `language` в снимке `get_initial` (settings.dart):
/// ru - шаблон ARB и дефолт окна, en - второй язык. `app.dart` отдаёт
/// MaterialApp локаль через [localeOfSettings] вместе с делегатами и
/// supportedLocales, поэтому запись настройки (save_setting + перечитывание
/// снимка) перестраивает подписи окна без перезапуска.
///
/// Подписи, для которых в словаре уже есть ключ, читаются из
/// AppLocalizations; русская константа Dart остаётся fallback - словарь
/// покрывает не всё окно, и это честный промежуточный шаг (названо в
/// README, не молчание). Виджет, собранный тестом без MaterialApp-
/// локализации, получает null и показывает fallback.
///
/// Код без BuildContext (Access.denial, транспорт api_client) читает текущий
/// словарь через [AppI18n.current]: его выставляет [L10nBinder] под
/// MaterialApp. Это мост промежуточного шага, а не второй источник текстов -
/// значения те же AppLocalizations.
library;

import 'package:flutter/widgets.dart';

import 'l10n/app_localizations.dart';

// Геттеры словаря нужны вызывающему коду (t(context, (l10n) => l10n.…)):
// тип и сам словарь экспортируются здесь, чтобы карточки импортировали один
// i18n.dart, а не два файла.
export 'l10n/app_localizations.dart' show AppLocalizations;

/// Язык окна из снимка настроек сервера: поле `language`, ru - дефолт.
/// Неизвестное значение возвращается ru: битая настройка не оставляет окно
/// без подписей (тот же приём, что normalizeThemeId у темы).
Locale localeOfSettings(Map<String, Object?> settings) {
  final Object? raw = settings['language'];
  return Locale(raw == 'en' ? 'en' : 'ru');
}

/// Словарь gen_l10n для контекста, если делегат установлен: виджеты,
/// собранные тестом без локализации MaterialApp, получают null и читают
/// русский fallback константы.
AppLocalizations? l10nOf(BuildContext context) =>
    Localizations.of<AppLocalizations>(context, AppLocalizations);

/// Подпись из словаря окна по выбору геттера; [fallback] - русская
/// константа Dart (значение того же ключа в app/i18n.py).
String t(
  BuildContext context,
  String Function(AppLocalizations) pick,
  String fallback,
) =>
    _pick(l10nOf(context), pick, fallback);

String _pick(
  AppLocalizations? l10n,
  String Function(AppLocalizations) pick,
  String fallback,
) {
  if (l10n == null) return fallback;
  return pick(l10n);
}

/// Текущий словарь окна для кода без BuildContext (отказ прав в
/// access.dart, разбор ответа в api_client.dart): [L10nBinder] держит его
/// равным словарю MaterialApp, тест без локализации оставляет null.
class AppI18n {
  AppI18n._();

  static AppLocalizations? current;

  /// Подпись из текущего словаря; без словаря - русский fallback.
  static String text(String Function(AppLocalizations) pick, String fallback) =>
      _pick(current, pick, fallback);
}

/// Привязка [AppI18n.current] к словарю MaterialApp на время жизни поддерева:
/// язык сменился - зависимость от Localizations перестроила привязку.
class L10nBinder extends StatefulWidget {
  const L10nBinder({super.key, required this.child});

  final Widget child;

  @override
  State<L10nBinder> createState() => _L10nBinderState();
}

class _L10nBinderState extends State<L10nBinder> {
  /// Словарь, который этот биндер выставил последним: dispose снимает
  /// глобальную ссылку только если она всё ещё его - подменённое дерево не
  /// гасит словарь нового окна, поднявшегося в том же кадре.
  AppLocalizations? _bound;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _bound = l10nOf(context);
    AppI18n.current = _bound;
  }

  @override
  void dispose() {
    // Поддерево ушло (окно закрыто/подменено) - глобальная ссылка не держит
    // словарь чужой локализации.
    if (identical(AppI18n.current, _bound)) AppI18n.current = null;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
