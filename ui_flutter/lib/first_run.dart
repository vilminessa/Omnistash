/// Первый запуск окна (W6): глобальный диалог правил использования (LEG-1) и
/// оверлей выбора первого хранилища.
///
/// Канон: `legalDialog` и boot-вызов из `bindSettings` (`ui_src/app.js:4782-
/// 4804`, `4905-4925`; разметка `#legal-overlay` - `ui_src/index.html:611-
/// 629`) и `#storage-overlay` (`ui_src/index.html:644-669`, `updateWizard`
/// app.js:3171-3184). Факт согласий хранит `app/legal.py` (aup_accepted_at,
/// first_send_accepted), поэтому диалог спрашивается один раз по состоянию
/// `legal_state`, а не по локальной памяти окна.
///
/// Отказ - это вход диалога: Escape и крестик закрывают его без записи
/// (ничего не пишется, §3.8). Галка обязательна: «Принять» до неё
/// неактивна.
library;

import 'package:flutter/material.dart';

import 'dialog_trap.dart';
import 'storages_card.dart' show kStoragePathNone, kStoragePathTip;
import 'theme.dart';

// -- правила использования (LEG-1): право и тексты ---------------------------

/// Право цели legal_accept (app/http/scopes.py) - согласие пишет сервер.
const String kAupScope = 'queue';

/// Тексты диалога правил - канон `index.html:615-625` и `app.js:4911-4923`.
const String kAupTitle = 'Правила использования';
const String kAupText =
    'Участие в mesh и функция relay работают в рамках документа\n'
    'docs/ACCEPTABLE_USE.md (лежит рядом с программой): контент - '
    'только ваши права, передача - другим лицам, relay - opt-in '
    'с квотами.\n\nБез принятия правил функции mesh/relay не включаются.';
const String kAupCheck = 'Правила использования приняты';
const String kAupAccept = 'Принять';
const String kAupDecline = 'Отклонить';
const String kAupAccepted = 'Правила приняты - спасибо';
const String kAupDenied =
    'Правила не приняты - mesh/relay остаются выключенными';

/// Факт клиента: права ключа ещё не прочитаны - принятие не отправляется.
const String kAupRightsPending =
    'права ключа ещё не прочитаны - принятие не отправляется';

// -- первое хранилище: право и тексты ----------------------------------------

/// Право storage_add (app/http/scopes.py) и право чтения storages_list.
const String kWizardScope = 'sources';
const String kWizardReadScope = 'read';

/// Тексты оверлея - канон `index.html:645-669`.
const String kWizardTitle = 'Где хранить видео?';
const String kWizardText =
    'Omnistash индексирует и скачивает в папки-хранилища. Укажите первую: '
    'позже можно добавить ещё (внешний диск, сетевой шар) и выбрать, куда '
    'качать, при каждой загрузке.';
const String kWizardMuted =
    'Папку можно сменить в любой момент в настройках; смена пути не '
    'перекачивает файлы.';
const String kWizardPathLabel = 'Путь папки хранилища';
const String kWizardPathHint = 'путь папки хранилища…';
const String kWizardAdd = 'Добавить папку';
const String kWizardLater = 'Настроить позже';

/// Диалог правил использования: галка обязательна, «Принять» до неё
/// неактивна, вход ведётся на отказ (§3.8). `true` - человек принял,
/// `false`/`null` - отказ (Escape и крестик тоже): ничего не пишется.
Future<bool?> showAupDialog(BuildContext context) {
  bool checked = false;
  return showDialog<bool>(
    context: context,
    // Канон legalDialog закрывается только кнопками/Escape, не кликом мимо:
    // мимо окна ничего не решало бы, и согласие не могло бы «пропасть».
    barrierDismissible: false,
    barrierColor: veilColor(themeIdOf(context)),
    builder: (BuildContext dialogContext) => StatefulBuilder(
      builder: (BuildContext context, StateSetter setDialogState) =>
          DialogScaffold(
        title: kAupTitle,
        exitName: 'decline',
        showExitIcon: false,
        body: (BuildContext context, DialogTrap trap) => <Widget>[
          Text(kAupText, style: Theme.of(context).textTheme.bodyMedium),
          CheckboxListTile(
            key: const ValueKey<String>('aup-check'),
            value: checked,
            controlAffinity: ListTileControlAffinity.leading,
            contentPadding: EdgeInsets.zero,
            onChanged: (bool? value) =>
                setDialogState(() => checked = value ?? false),
            title: const Text(kAupCheck),
          ),
        ],
        actions: (BuildContext context, DialogTrap trap) => <Widget>[
          FilledButton(
            focusNode: trap.node('accept'),
            onPressed: checked ? () => Navigator.pop(context, true) : null,
            child: const Text(kAupAccept),
          ),
          OutlinedButton(
            focusNode: trap.node('decline'),
            onPressed: () => Navigator.pop(context, false),
            child: const Text(kAupDecline),
          ),
        ],
      ),
    ),
  );
}

/// Оверлей первого хранилища: путь пишется текстом (проводника папки у
/// клиента нет - §2, §4), добавление проводит [add] и возвращает текст
/// отказа или null. Успех закрывает оверлей и называет добавленный путь;
/// «Настроить позже» закрывает его до конца сессии (результат null).
Future<String?> showStorageWizard(
  BuildContext context, {
  required Future<String?> Function(String path) add,
}) {
  return showDialog<String>(
    context: context,
    barrierDismissible: false,
    barrierColor: veilColor(themeIdOf(context)),
    builder: (BuildContext dialogContext) => _StorageWizardBody(add: add),
  );
}

/// Тело оверлея хранилища: контроллер пути живёт в State и освобождается с
/// маршрутом (после анимации закрытия) - не раньше, иначе кадр закрытия
/// прочитал бы освобождённый контроллер (факт прогона).
class _StorageWizardBody extends StatefulWidget {
  const _StorageWizardBody({required this.add});

  final Future<String?> Function(String path) add;

  @override
  State<_StorageWizardBody> createState() => _StorageWizardBodyState();
}

class _StorageWizardBodyState extends State<_StorageWizardBody> {
  final TextEditingController _path = TextEditingController();
  String _notice = '';
  bool _busy = false;

  @override
  void dispose() {
    _path.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final String typed = _path.text.trim();
    if (typed.isEmpty) {
      // Пустой путь назван до запроса (§8): сервер ничего бы не проверил.
      setState(() => _notice = kStoragePathNone);
      return;
    }
    if (_busy) return;
    setState(() => _busy = true);
    final String? refusal = await widget.add(typed);
    if (!mounted) return;
    if (refusal != null) {
      setState(() {
        _busy = false;
        _notice = refusal;
      });
      return;
    }
    Navigator.of(context).pop(typed);
  }

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: kWizardTitle,
      exitName: 'later',
      showExitIcon: false,
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        Text(kWizardText, style: Theme.of(context).textTheme.bodyMedium),
        SizedBox(height: kMetrics.s2),
        Text(kWizardMuted, style: Theme.of(context).textTheme.bodySmall),
        SizedBox(height: kMetrics.s3),
        TextField(
          key: const ValueKey<String>('wizard-path'),
          controller: _path,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: kWizardPathLabel,
            hintText: kWizardPathHint,
            helperText: kStoragePathTip,
          ),
          onSubmitted: (_) => _submit(),
        ),
        if (_notice.isNotEmpty) dialogNotice(context, _notice),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          focusNode: trap.node('add'),
          onPressed: _busy ? null : _submit,
          child: const Text(kWizardAdd),
        ),
        OutlinedButton(
          focusNode: trap.node('later'),
          onPressed: () => Navigator.pop(context),
          child: const Text(kWizardLater),
        ),
      ],
    );
  }
}
