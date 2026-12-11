/// Юридические тексты окна: ассеты `assets/licenses/` в LicenseRegistry.
///
/// Flutter сам собирает NOTICES для Dart-пакетов и engine, но Choreia - не
/// обычный pub-пакет (локальный путь, см. choreia_pin.json), а libmpv - нативная
/// DLL, поэтому их тексты в NOTICES не попадают. Копии корневых LICENSE,
/// NOTICE, SOURCE-OFFER.md и текстов Choreia/libmpv лежат ассетами окна
/// (ui_flutter/assets/licenses, байт-в-байт с источниками; сверка -
/// tests/test_flutter_licenses.py), а [registerBundledLicenses] отдаёт их
/// LicenseRegistry - тогда они видны и на странице лицензий Flutter
/// (showLicensePage), и в экране «О программе» (about_screen.dart).
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Один текст лицензии: имя пакета для группировки на странице лицензий и
/// путь ассета. Пакет - имя компонента, а не файла: LicensePage группирует
/// записи по нему.
class BundledLicenseText {
  const BundledLicenseText(this.package, this.asset);

  final String package;
  final String asset;
}

/// Тексты, которые окно несёт само. Порядок - порядок показа в списке
/// «О программе»: сначала лицензия самой программы, затем уведомления и
/// предложение исходника, затем сторонние компоненты.
const List<BundledLicenseText> kBundledLicenseTexts = <BundledLicenseText>[
  BundledLicenseText('Omnistash', 'assets/licenses/LICENSE'),
  BundledLicenseText('Omnistash', 'assets/licenses/NOTICE'),
  BundledLicenseText('Omnistash', 'assets/licenses/SOURCE-OFFER.md'),
  BundledLicenseText('Choreia', 'assets/licenses/choreia/LICENSE'),
  BundledLicenseText('libmpv', 'assets/licenses/libmpv/LICENSE.LGPL'),
  BundledLicenseText('libmpv', 'assets/licenses/libmpv/mpv-LGPL-2.1-or-later.txt'),
  BundledLicenseText(
      'libmpv', 'assets/licenses/libmpv/ffmpeg-LGPL-2.1-or-later.txt'),
  BundledLicenseText('libmpv', 'assets/licenses/libmpv/Copyright'),
];

/// Зарегистрирован ли уже этот набор: LicenseRegistry - глобальный список
/// isolate, и повторный вызов (hot restart, несколько тестов в файле) не
/// должен двоить записи.
bool _registered = false;

/// Добавить тексты окна в LicenseRegistry. Вызывается в main() до runApp;
/// тесты могут звать повторно - дублей не будет.
void registerBundledLicenses() {
  if (_registered) return;
  _registered = true;
  LicenseRegistry.addLicense(() async* {
    for (final BundledLicenseText entry in kBundledLicenseTexts) {
      final String text = await rootBundle.loadString(entry.asset);
      yield LicenseEntryWithLineBreaks(<String>[entry.package], text);
    }
  });
}
