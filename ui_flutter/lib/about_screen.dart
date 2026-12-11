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
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show rootBundle;

import 'dialog_trap.dart' show DialogScaffold, DialogTrap;
import 'i18n.dart';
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
    final String versionText = version.isEmpty
        ? t(context, (AppLocalizations l10n) => l10n.aboutVersionUnknown,
            'не прочитана')
        : version;
    return Scaffold(
      backgroundColor: theme.colorScheme.surfaceContainerLowest,
      appBar: AppBar(
        title: Text(t(context, (AppLocalizations l10n) => l10n.aboutTitle,
            'О программе')),
      ),
      body: ListView(
        padding: EdgeInsets.all(kMetrics.s5),
        children: <Widget>[
          Text('Omnistash', style: theme.textTheme.headlineMedium),
          SizedBox(height: kMetrics.s2),
          Text(
            '${t(context, (AppLocalizations l10n) => l10n.aboutVersion, 'Версия')}'
            ': $versionText',
            key: const ValueKey<String>('about-version'),
            style: theme.textTheme.bodyMedium,
          ),
          Text(kAboutCopyright, style: theme.textTheme.bodyMedium),
          SizedBox(height: kMetrics.s3),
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
          SizedBox(height: kMetrics.s3),
          _sourceLink(context),
          SizedBox(height: kMetrics.s4),
          Text(
            t(context, (AppLocalizations l10n) => l10n.aboutLicenses,
                'Лицензии и уведомления'),
            style: theme.textTheme.headlineSmall,
          ),
          for (final AboutLegalDoc doc in kAboutLegalDocs) _docTile(context, doc),
          _allLicensesTile(context),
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
    return InkWell(
      key: const ValueKey<String>('about-source'),
      onTap: open == null ? null : () => open.open(kAboutSourceUrl),
      child: Padding(
        padding: EdgeInsets.symmetric(vertical: kMetrics.s2),
        child: Text(
          '${t(context, (AppLocalizations l10n) => l10n.aboutSource, 'Исходный код')}'
          ': $kAboutSourceUrl',
          style: theme.textTheme.bodyMedium?.copyWith(
            color: theme.colorScheme.primary,
            decoration:
                open == null ? null : TextDecoration.underline,
          ),
        ),
      ),
    );
  }

  Widget _docTile(BuildContext context, AboutLegalDoc doc) {
    final ThemeData theme = Theme.of(context);
    return ListTile(
      key: ValueKey<String>('about-license-${doc.asset}'),
      contentPadding: EdgeInsets.zero,
      title: Text(t(context, doc.pick, doc.fallback)),
      subtitle: Text(
        doc.asset.replaceFirst('assets/licenses/', ''),
        style: theme.textTheme.bodySmall,
      ),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => _showText(context, doc),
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
    return ListTile(
      key: const ValueKey<String>('about-all-licenses'),
      contentPadding: EdgeInsets.zero,
      title: Text(t(context,
          (AppLocalizations l10n) => l10n.aboutAllLicenses,
          'Все лицензии пакетов и Flutter')),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => showLicensePage(
        context: context,
        applicationName: 'Omnistash',
        applicationVersion: version,
        applicationLegalese: kAboutCopyright,
      ),
    );
  }
}
