/// Экран «О программе» окна Flutter: версия, лицензия, исходник и тексты.
///
/// Версия приходит из get_initial (app/api/core.py: version) через
/// app.dart -> tabs.dart -> settings.dart; второго источника нет. Ссылка на
/// исходник открывается тем же UrlOpener, что адреса карточек (player.dart).
/// Тексты лицензий - ассеты assets/licenses/, зарегистрированные в
/// LicenseRegistry (licenses.dart); экран читает их через rootBundle и
/// показывает целиком, а не пересказом. «Все лицензии» - штатная страница
/// Flutter: engine и Dart-пакеты плюс записи нашего LicenseRegistry.
///
/// Строки - из словаря app/i18n.py через ARB/gen_l10n; русская константа
/// остаётся fallback для виджета без локализации (как в остальном окне).
/// Факты, которые не переводятся (SPDX-id, адрес, копирайт), - константы.
///
/// Оформление - неоморфизм (docs/DESIGN-NEOMORPHISM.md §4-§6): одна плоскость
/// --bg на экран, карточка секции и строка-действие с парой теней, внутри
/// карточки строки плоские. Тени рисуются под содержимым, поэтому текст читает
/// --text на плоскости; фокус - кольцо из --focus поверх тени, а не вместо неё;
/// строки доступны с клавиатуры (Enter/Space), disabled не фокусируется.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart'
    show KeyDownEvent, KeyUpEvent, LogicalKeyboardKey, rootBundle;

import 'dialog_trap.dart' show DialogScaffold, DialogTrap;
import 'i18n.dart';
import 'neumorphism.dart';
import 'player.dart' show UrlOpener;
import 'theme.dart';

/// SPDX-идентификатор лицензии программы - факт, а не подпись.
const String kAboutLicenseId = 'GPL-3.0-or-later';

/// Адрес исходника - тот же, что называют NOTICE и SOURCE-OFFER.md.
const String kAboutSourceUrl = 'https://github.com/vilminessa/Omnistash';

/// Копирайт - имя и год, не переводятся.
const String kAboutCopyright = '© 2026 vilminessa';

/// Один юридический документ списка: ассет, геттер словаря и русский
/// fallback подписи.
class AboutLegalDoc {
  const AboutLegalDoc({
    required this.asset,
    required this.pick,
    required this.fallback,
  });

  final String asset;
  final String Function(AppLocalizations) pick;
  final String fallback;
}

/// Документы в порядке показа. Список покрывает ровно ассеты, которые несёт
/// окно (licenses.dart): копия без подписи не прячется, подпись без файла не
/// рисуется - покрытие сверяет тест.
final List<AboutLegalDoc> kAboutLegalDocs = <AboutLegalDoc>[
  AboutLegalDoc(
    asset: 'assets/licenses/LICENSE',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseGpl,
    fallback: 'Omnistash - GNU GPL-3.0-or-later',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/NOTICE',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseNotice,
    fallback: 'NOTICE - авторство и товарные знаки',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/SOURCE-OFFER.md',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseSourceOffer,
    fallback: 'SOURCE-OFFER.md - предложение исходного кода',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/choreia/LICENSE',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseChoreia,
    fallback: 'Choreia - MIT (медиаплеер окна)',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/libmpv/LICENSE.LGPL',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseLibmpv,
    fallback: 'libmpv - LGPL-2.1-or-later',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/libmpv/mpv-LGPL-2.1-or-later.txt',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseMpv,
    fallback: 'mpv - LGPL-2.1-or-later',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/libmpv/ffmpeg-LGPL-2.1-or-later.txt',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseFfmpeg,
    fallback: 'FFmpeg - LGPL-2.1-or-later',
  ),
  AboutLegalDoc(
    asset: 'assets/licenses/libmpv/Copyright',
    pick: (AppLocalizations l10n) => l10n.aboutLicenseLibmpvCopyright,
    fallback: 'libmpv - Copyright (mpv и FFmpeg)',
  ),
];

/// Экран «О программе»: что за программа, под какой лицензией, где исходник
/// и полные тексты всех компонентов.
class AboutScreen extends StatelessWidget {
  const AboutScreen({
    super.key,
    this.version = '',
    this.opener,
    this.licenseLoader,
  });

  /// Версия из get_initial; пустая - честно «не прочитана», не выдумана.
  final String version;

  /// Открытие исходника: системный браузер в окне, подмена в тесте.
  final UrlOpener? opener;

  /// Чтение текста лицензии; null - rootBundle (ассеты окна). Тест подменяет
  /// загрузчик, чтобы не зависеть от файловой системы.
  final Future<String> Function(String asset)? licenseLoader;

  Future<String> _load(String asset) {
    final Future<String> Function(String) loader =
        licenseLoader ?? (String path) => rootBundle.loadString(path);
    return loader(asset);
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final String versionText = version.isEmpty
        ? t(context, (AppLocalizations l10n) => l10n.aboutVersionUnknown,
            'не прочитана')
        : version;
    return Scaffold(
      backgroundColor: scheme.surfaceContainerLowest,
      appBar: AppBar(
        backgroundColor: scheme.surfaceContainerLowest,
        foregroundColor: scheme.onSurface,
        elevation: 0,
        scrolledUnderElevation: 0,
        title: Text(t(context, (AppLocalizations l10n) => l10n.aboutTitle,
            'О программе')),
      ),
      body: ListView(
        padding: EdgeInsets.all(kMetrics.s5),
        children: <Widget>[
          Text('Omnistash', style: theme.textTheme.headlineSmall),
          SizedBox(height: kMetrics.s2),
          Align(
            alignment: Alignment.centerLeft,
            // Выпуклая плитка версии: текст не лежит на внутренней тени (§6.7).
            child: NeumorphicSurface(
              depth: NeumorphicDepth.raised,
              radius: BorderRadius.circular(kMetrics.rFull),
              padding: EdgeInsets.symmetric(
                  horizontal: kMetrics.s3, vertical: kMetrics.s1),
              child: Text(
                '${t(context, (AppLocalizations l10n) => l10n.aboutVersion, 'Версия')}'
                ': $versionText',
                key: const ValueKey<String>('about-version'),
                style: theme.textTheme.labelLarge,
              ),
            ),
          ),
          SizedBox(height: kMetrics.s1),
          Text(kAboutCopyright, style: theme.textTheme.bodySmall),
          SizedBox(height: kMetrics.s4),
          Text(
            t(context, (AppLocalizations l10n) => l10n.aboutLicenseName,
                kAboutLicenseId),
            style: theme.textTheme.titleMedium,
          ),
          SizedBox(height: kMetrics.s2),
          Text(
            t(context, (AppLocalizations l10n) => l10n.aboutLicenseText,
                'Свободная программа под GNU GPL v3 или новее: её можно '
                'использовать, изучать, распространять и изменять.'),
            style: theme.textTheme.bodyMedium,
          ),
          SizedBox(height: kMetrics.s4),
          _sourceLink(context),
          SizedBox(height: kMetrics.s6),
          Text(
            t(context, (AppLocalizations l10n) => l10n.aboutLicenses,
                'Лицензии и уведомления'),
            style: theme.textTheme.titleMedium,
          ),
          SizedBox(height: kMetrics.s3),
          _AboutCard(
            child: Column(
              children: <Widget>[
                for (int index = 0;
                    index < kAboutLegalDocs.length;
                    index++) ...<Widget>[
                  if (index > 0)
                    Divider(
                        height: kMetrics.s2,
                        color: scheme.outlineVariant),
                  _docTile(context, kAboutLegalDocs[index]),
                ],
                Divider(height: kMetrics.s2, color: scheme.outlineVariant),
                _allLicensesTile(context),
              ],
            ),
          ),
          SizedBox(height: kMetrics.s4),
          Text(
            t(context, (AppLocalizations l10n) => l10n.aboutThirdParty,
                'Окно собрано на Flutter и Dart (BSD-3-Clause и другие '
                'permissive-лицензии). В его состав входит Choreia (MIT), а с '
                'плеером - libmpv (LGPL-2.1-or-later) с частями mpv и FFmpeg.'),
            style: theme.textTheme.bodySmall,
          ),
        ],
      ),
    );
  }

  Widget _sourceLink(BuildContext context) {
    final UrlOpener? open = opener;
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = open != null;
    return _AboutAction(
      key: const ValueKey<String>('about-source'),
      onPressed: enabled ? () => open.open(kAboutSourceUrl) : null,
      raised: true,
      child: Row(
        children: <Widget>[
          ExcludeSemantics(
            child: Icon(Icons.link,
                size: kMetrics.s5,
                color: enabled ? scheme.primary : scheme.onSurfaceVariant),
          ),
          SizedBox(width: kMetrics.s3),
          Expanded(
            child: Text(
              '${t(context, (AppLocalizations l10n) => l10n.aboutSource, 'Исходный код')}'
              ': $kAboutSourceUrl',
              style: theme.textTheme.bodyMedium?.copyWith(
                color: enabled ? scheme.onSurface : scheme.onSurfaceVariant,
                decoration: enabled ? TextDecoration.underline : null,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _docTile(BuildContext context, AboutLegalDoc doc) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    return _AboutAction(
      key: ValueKey<String>('about-license-${doc.asset}'),
      onPressed: () => _showText(context, doc),
      child: Row(
        children: <Widget>[
          ExcludeSemantics(
            child: Icon(Icons.article_outlined,
                size: kMetrics.s5, color: scheme.onSurfaceVariant),
          ),
          SizedBox(width: kMetrics.s3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(t(context, doc.pick, doc.fallback),
                    style: theme.textTheme.bodyMedium),
                Text(
                  doc.asset.replaceFirst('assets/licenses/', ''),
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ),
          ),
          SizedBox(width: kMetrics.s2),
          ExcludeSemantics(
            child: Icon(Icons.chevron_right,
                size: kMetrics.s5, color: scheme.onSurfaceVariant),
          ),
        ],
      ),
    );
  }

  Future<void> _showText(BuildContext context, AboutLegalDoc doc) async {
    String text;
    try {
      text = await _load(doc.asset);
    } on Object catch (error) {
      if (!context.mounted) return;
      text = '${t(context, (AppLocalizations l10n) => l10n.aboutLicenseUnreadable,
          'текст лицензии не прочитан: ')}$error';
    }
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      builder: (BuildContext dialogContext) => DialogScaffold(
        title: t(dialogContext, doc.pick, doc.fallback),
        exitName: 'close',
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          SelectableText(text, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }

  Widget _allLicensesTile(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    return _AboutAction(
      key: const ValueKey<String>('about-all-licenses'),
      onPressed: () => showLicensePage(
        context: context,
        applicationName: 'Omnistash',
        applicationVersion: version,
        applicationLegalese: kAboutCopyright,
      ),
      child: Row(
        children: <Widget>[
          ExcludeSemantics(
            child: Icon(Icons.widgets_outlined,
                size: kMetrics.s5, color: scheme.onSurfaceVariant),
          ),
          SizedBox(width: kMetrics.s3),
          Expanded(
            child: Text(
              t(context, (AppLocalizations l10n) => l10n.aboutAllLicenses,
                  'Все лицензии пакетов и Flutter'),
              style: theme.textTheme.bodyMedium,
            ),
          ),
          SizedBox(width: kMetrics.s2),
          ExcludeSemantics(
            child: Icon(Icons.chevron_right,
                size: kMetrics.s5, color: scheme.onSurfaceVariant),
          ),
        ],
      ),
    );
  }
}

/// Карточка секции: выпуклая поверхность кита с парой теней. В контрастном
/// режиме (MediaQuery.highContrastOf) тени выключаются, а граница секции
/// остаётся - глубина не единственный носитель границы (§5.6).
class _AboutCard extends StatelessWidget {
  const _AboutCard({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final EdgeInsetsGeometry padding = EdgeInsets.all(kMetrics.s2);
    if (!MediaQuery.highContrastOf(context)) {
      return NeumorphicCard(padding: padding, child: child);
    }
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        borderRadius: BorderRadius.circular(kMetrics.r3),
        border: Border.all(color: theme.colorScheme.outline),
      ),
      child: child,
    );
  }
}

/// Строка-действие экрана: выпуклая на плоскости (raised) или плоская внутри
/// карточки. Держит pressed-состояние (глубина кита или заливка --widget),
/// фокус-кольцо из --focus и клавиатуру Enter/Space; disabled не фокусируется.
class _AboutAction extends StatefulWidget {
  const _AboutAction({
    super.key,
    required this.onPressed,
    required this.child,
    this.raised = false,
  });

  final VoidCallback? onPressed;
  final Widget child;
  final bool raised;

  @override
  State<_AboutAction> createState() => _AboutActionState();
}

class _AboutActionState extends State<_AboutAction> {
  bool _focused = false;
  bool _pressed = false;
  bool _hovered = false;

  bool get _enabled => widget.onPressed != null;

  void _setPressed(bool pressed) {
    if (!_enabled || _pressed == pressed) return;
    setState(() => _pressed = pressed);
  }

  void _setHovered(bool hovered) {
    if (!_enabled || _hovered == hovered) return;
    setState(() => _hovered = hovered);
  }

  void _setFocused(bool focused) {
    if (_focused == focused) return;
    setState(() {
      _focused = focused;
      // Фокус ушёл во время нажатия (Enter открыл диалог) - inset не залипает.
      if (!focused) _pressed = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final ColorScheme scheme = theme.colorScheme;
    final bool enabled = _enabled;
    final EdgeInsetsGeometry padding = EdgeInsets.symmetric(
        horizontal: kMetrics.s4, vertical: kMetrics.s3);
    final bool highContrast = MediaQuery.highContrastOf(context);

    Widget content = Padding(padding: padding, child: widget.child);
    if (widget.raised && !highContrast) {
      content = NeumorphicSurface(
        depth: _pressed ? NeumorphicDepth.pressed : NeumorphicDepth.raised,
        radius: BorderRadius.circular(kMetrics.r2),
        child: content,
      );
    } else {
      content = AnimatedContainer(
        duration: durationFast(),
        curve: kMetrics.easeProductive,
        decoration: BoxDecoration(
          color: widget.raised
              ? scheme.surface
              : _pressed
                  ? scheme.surfaceContainerHighest
                  : _hovered
                      ? scheme.surfaceContainerLow
                      : Colors.transparent,
          borderRadius: BorderRadius.circular(kMetrics.r2),
          border: highContrast ? Border.all(color: scheme.outline) : null,
        ),
        child: content,
      );
    }

    return Semantics(
      button: true,
      enabled: enabled,
      child: Focus(
        canRequestFocus: enabled,
        onFocusChange: _setFocused,
        onKeyEvent: (FocusNode node, KeyEvent event) {
          if (!enabled) return KeyEventResult.ignored;
          final LogicalKeyboardKey key = event.logicalKey;
          if (key != LogicalKeyboardKey.enter &&
              key != LogicalKeyboardKey.space) {
            return KeyEventResult.ignored;
          }
          if (event is KeyDownEvent) {
            _setPressed(true);
            widget.onPressed!();
            return KeyEventResult.handled;
          }
          if (event is KeyUpEvent) {
            _setPressed(false);
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: MouseRegion(
          cursor:
              enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          onEnter: (_) => _setHovered(true),
          onExit: (_) => _setHovered(false),
          child: GestureDetector(
            onTap: widget.onPressed,
            onTapDown: enabled ? (_) => _setPressed(true) : null,
            onTapUp: enabled ? (_) => _setPressed(false) : null,
            onTapCancel: enabled ? () => _setPressed(false) : null,
            child: _aboutFocusRing(context, content,
                focused: enabled && _focused, radius: kMetrics.r2),
          ),
        ),
      ),
    );
  }
}

/// Кольцо фокуса строки: зазор и граница из [focusRing], тот же ключ, что у
/// кита (neumorphism.dart): тест ищет один вид кольца. Форма повторена здесь,
/// потому что помощник кита приватный; кольцо - граница поверх тени, а не
/// более глубокая тень (§5.2).
Widget _aboutFocusRing(BuildContext context, Widget child,
    {required bool focused, required double radius}) {
  if (!focused) return child;
  final ({Color gap, Color ring, double gapWidth, double ringWidth}) focus =
      focusRing(themeIdOf(context));
  return Container(
    key: const ValueKey<String>(kNeumorphicFocusRingKey),
    padding: EdgeInsets.all(focus.gapWidth),
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(radius + focus.gapWidth),
      border: Border.all(color: focus.ring, width: focus.ringWidth),
    ),
    child: child,
  );
}
