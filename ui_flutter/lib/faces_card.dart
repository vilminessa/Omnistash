/// Карточка «Лица» (Ф8): согласие на биометрию, включение/выключение и
/// честное состояние лицевого домена (app/api/faces.py).
///
/// Состояние читается из `faces_status` под правом `read`: включено ли
/// распознавание, есть ли датированное согласие (`biometrics_ok`),
/// доступны ли модели и ffmpeg, счётчики и честная причина. Согласие -
/// отдельный факт (app/legal.py), а не настройка: карточка спрашивает его
/// один раз явным диалогом с галкой и отправляет `faces_enable
/// {biometrics: true}`; без текста сервер отказывает, дата пишется один раз,
/// и повторный вопрос не задаётся.
///
/// Права читаются до запроса (access.dart): включение - `server_config`
/// (и только у машины сервера, зеркало server_side()), выключение -
/// `sources` (доступно и удалённому клиенту), чтение - `read`. Карточка
/// ничего не запускает сама: индексации лиц в этом окне нет (воркер не
/// построен), и `running_reason` называется текстом, а не молчанием.
library;

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'i18n.dart';
import 'people_view.dart';
import 'theme.dart';

/// Права целей карточки (app/http/scopes.py: SCOPE_OF).
const String kFacesReadScope = 'read';
const String kFacesEnableScope = 'server_config';
const String kFacesDisableScope = 'sources';

/// Подписи - значения app/i18n.py (ru). Это fallback для окна без
/// локализации; в окне те же строки читаются из AppLocalizations.
const String kFacesTitle = 'Распознавание лиц';
const String kFacesStatusUnread = 'состояние лиц не прочитано';
const String kFacesEnabled = 'Распознавание лиц включено';
const String kFacesDisabled = 'Распознавание лиц выключено';
const String kFacesConsentAt = 'Согласие на биометрию:';
const String kFacesConsentNone = 'согласия на биометрию нет';
const String kFacesEnable = 'Включить распознавание лиц';
const String kFacesDisable = 'Выключить распознавание лиц';
const String kFacesCancel = 'Отмена';
const String kFacesOptinTitle = 'Распознавание лиц: согласие на биометрию';
const String kFacesOptinCheck =
    'Даю явное согласие на обработку биометрии (лица, эмбеддинги, кропы) '
    'на этом компьютере';
const String kFacesOptinText =
    'Распознавание лиц работает только с вашего явного согласия. '
    'Что считается: лица на кадрах ваших видео и фото, их эмбеддинги '
    '(числовые векторы для сравнения) и кропы лиц (небольшие фрагменты '
    'изображения). Где хранится: в вашем профиле на этом компьютере - '
    'строки в базе и файлы кропов; наружу ничего не уходит, индексация и '
    'сравнение выполняются локально (внешний ffmpeg извлекает кадры, модели '
    'считают лица). Это особая категория биометрии: GDPR (ст. 9), 152-ФЗ '
    'и BIPA требуют явного согласия - без него распознавание не включается. '
    'Имена не присваиваются автоматически: группа лиц остаётся безымянной, '
    'пока вы сами не назовёте человека. Удалить данные можно по человеку или '
    'все сразу в любой момент - выключение распознавания ничего не удаляет.';
const String kFacesDeniedRemote =
    'Включение биометрии доступно только у машины сервера: локальное окно '
    'или HTTP с loopback и правом server_config';
const String kFacesDisableKept =
    'Распознавание выключено; лица, эмбеддинги и кропы сохранены - удалить их '
    'можно по человеку или все сразу';
const String kFacesModelMissing =
    'Модели лиц не найдены в профиле: распознавание не запустится, пока вы '
    'не положите веса в папку профиля';
const String kFacesFfmpegMissing =
    'ffmpeg не найден: кадры из видео не извлечь';
const String kFacesIndexingIdle =
    'Индексация лиц не идёт: прогон не запущен';
const String kFacesIndexingRunning = 'Индексация лиц идёт';
const String kFacesCountsPersons = 'Люди:';
const String kFacesCountsFaces = 'Лица:';
const String kFacesCountsUnassigned = 'Без группы:';
const String kFacesCountsVideos = 'Видео:';

/// Вход в экран «Люди» (people_view.dart): сетка людей, их лица и группы.
/// Не пятая вкладка - канон вкладок фиксирован (tabs.dart).
const String kFacesPeople = 'Люди';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get facesStatusUnread => AppI18n.text((l10n) => l10n.facesStatusUnread, kFacesStatusUnread);
  static String get facesEnabled => AppI18n.text((l10n) => l10n.facesEnabled, kFacesEnabled);
  static String get facesDisabled => AppI18n.text((l10n) => l10n.facesDisabled, kFacesDisabled);
  static String get facesConsentNone => AppI18n.text((l10n) => l10n.facesConsentNone, kFacesConsentNone);
  static String get facesEnable => AppI18n.text((l10n) => l10n.facesEnable, kFacesEnable);
  static String get facesDisable => AppI18n.text((l10n) => l10n.facesDisable, kFacesDisable);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kFacesCancel);
  static String get facesOptinTitle => AppI18n.text((l10n) => l10n.facesOptinTitle, kFacesOptinTitle);
  static String get facesOptinCheck => AppI18n.text((l10n) => l10n.facesOptinCheck, kFacesOptinCheck);
  static String get facesOptinText => AppI18n.text((l10n) => l10n.facesOptinText, kFacesOptinText);
  static String get facesDeniedRemote => AppI18n.text((l10n) => l10n.facesDeniedRemote, kFacesDeniedRemote);
  static String get facesDisableKept => AppI18n.text((l10n) => l10n.facesDisableKept, kFacesDisableKept);
  static String get facesModelMissing => AppI18n.text((l10n) => l10n.facesModelMissing, kFacesModelMissing);
  static String get facesFfmpegMissing => AppI18n.text((l10n) => l10n.facesFfmpegMissing, kFacesFfmpegMissing);
  static String get facesIndexingIdle => AppI18n.text((l10n) => l10n.facesIndexingIdle, kFacesIndexingIdle);
  static String get facesIndexingRunning => AppI18n.text((l10n) => l10n.facesIndexingRunning, kFacesIndexingRunning);
  static String get facesCardPeople => AppI18n.text((l10n) => l10n.uiFacesCardPeople, kFacesPeople);
}

class FacesCard extends StatefulWidget {
  const FacesCard({super.key, required this.facade});

  final Facade facade;

  @override
  State<FacesCard> createState() => _FacesCardState();
}

class _FacesCardState extends State<FacesCard> {
  Access? _access;
  Map<String, Object?>? _status;
  String _notice = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    widget.facade.access().then((Access access) {
      if (mounted) setState(() => _access = access);
    });
    // Только чтение: карточка ничего не включает и не выключает сама.
    _read();
  }

  void _notify(String text) {
    if (mounted) setState(() => _notice = text);
  }

  Future<Access> _rights() async => _access ?? await widget.facade.access();

  /// Экран «Люди» - отдельным маршрутом из карточки лиц: вкладок по-прежнему
  /// четыре (канон tabs.dart), а люди живут входом из настроек.
  void _openPeople() {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (BuildContext context) =>
          PeopleView(facade: widget.facade, access: _access),
    ));
  }

  /// Снимок лицевого домена под правом `read`; отказ назван текстом, а не
  /// пустым состоянием.
  Future<Map<String, Object?>?> _read() async {
    final Access access = await _rights();
    if (!access.has(kFacesReadScope)) {
      _notify(access.denial(kFacesReadScope));
      return null;
    }
    try {
      final Map<String, Object?> res =
          await widget.facade.call('faces_status', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return null;
      }
      if (mounted) setState(() => _status = res);
      return res;
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
      return null;
    }
  }

  /// Включение: право и «у сервера» подписаны до запроса; согласие
  /// спрашивается явно только когда его ещё нет.
  Future<void> _enable() async {
    if (_busy) return;
    final Access access = await _rights();
    if (!access.has(kFacesEnableScope)) {
      _notify(access.denial(kFacesEnableScope));
      return;
    }
    if (!widget.facade.serverSideUi(access)) {
      _notify(_L10n.facesDeniedRemote);
      return;
    }
    Map<String, Object?>? status = _status;
    status ??= await _read();
    if (status == null) return;
    final bool consented = status['consent'] == true;
    if (!consented) {
      final bool? accepted = await _consentDialog();
      if (accepted != true) return;
    }
    setState(() => _busy = true);
    try {
      final Map<String, Object?> res = await widget.facade.call(
          'faces_enable',
          consented ? null : <String, Object?>{'biometrics': true});
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      await _read();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Выключение: данные и дата согласия остаются (app/legal.py) - карточка
  /// называет это текстом, а не молчанием.
  Future<void> _disable() async {
    if (_busy) return;
    final Access access = await _rights();
    if (!access.has(kFacesDisableScope)) {
      _notify(access.denial(kFacesDisableScope));
      return;
    }
    setState(() => _busy = true);
    try {
      final Map<String, Object?> res =
          await widget.facade.call('faces_disable', null);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return;
      }
      _notify(_L10n.facesDisableKept);
      await _read();
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Диалог согласия: галка обязательна, вход ведёт на отказ (§3.8).
  Future<bool?> _consentDialog() {
    bool checked = false;
    return showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: _L10n.facesOptinTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(
                _L10n.facesOptinText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('faces-consent-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: Text(
                  _L10n.facesOptinCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
                key: const ValueKey<String>('faces-consent-accept'),
                focusNode: trap.node('accept'),
                onPressed: checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: Text(_L10n.facesEnable)),
            OutlinedButton(
                focusNode: trap.node('decline'),
                onPressed: () => Navigator.pop(context, false),
                child: Text(_L10n.btnStop)),
          ],
        ),
      ),
    );
  }

  Widget _note(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s2),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      ),
    );
  }

  String _count(Map<String, Object?> counts, String key) {
    final Object? value = counts[key];
    return value is num ? '$value' : '0';
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> status = _status ?? const <String, Object?>{};
    final bool enabled = status['enabled'] == true;
    final bool consent = status['consent'] == true;
    final String consentAt = '${status['consent_at'] ?? ''}';
    final String reason = '${status['reason'] ?? ''}';
    final bool running = status['running'] == true;
    final Map<String, Object?> counts = status['counts'] is Map
        ? Map<String, Object?>.from(status['counts']! as Map)
        : const <String, Object?>{};
    final String enabledText = enabled
        ? _L10n.facesEnabled
        : _L10n.facesDisabled;
    final int total = <String>['persons', 'faces', 'unassigned', 'videos']
        .fold(0,
            (int sum, String key) => sum + (int.tryParse(_count(counts, key)) ?? 0));
    final List<Widget> children = <Widget>[
      Wrap(
        spacing: kMetrics.gapCta,
        runSpacing: kMetrics.s2,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          if (enabled)
            OutlinedButton(
              key: const ValueKey<String>('faces-disable'),
              onPressed: _busy ? null : _disable,
              child: Text(t(
                  context, (AppLocalizations l10n) => l10n.facesDisable,
                  _L10n.facesDisable)),
            )
          else
            FilledButton(
              key: const ValueKey<String>('faces-enable'),
              onPressed: _busy ? null : _enable,
              child: Text(t(
                  context, (AppLocalizations l10n) => l10n.facesEnable,
                  _L10n.facesEnable)),
            ),
          OutlinedButton(
            key: const ValueKey<String>('faces-people'),
            onPressed: _openPeople,
            child: Text(_L10n.facesCardPeople),
          ),
          Semantics(
            liveRegion: true,
            label: enabledText,
            child: Text(enabledText, style: theme.textTheme.bodySmall),
          ),
        ],
      ),
      SizedBox(height: kMetrics.s2),
      Text(
        consent
            ? '${t(context, (AppLocalizations l10n) => l10n.facesConsentAt, kFacesConsentAt)} $consentAt'
            : _L10n.facesConsentNone,
        style: theme.textTheme.bodySmall,
      ),
      if (_status == null)
        _note(
            context,
            _L10n.facesStatusUnread),
      if (reason.isNotEmpty) _note(context, reason),
      _note(
          context,
          running
              ? _L10n.facesIndexingRunning
              : _L10n.facesIndexingIdle),
      if (status['model_present'] != true)
        _note(
            context,
            _L10n.facesModelMissing),
      if (status['ffmpeg'] != true)
        _note(
            context,
            _L10n.facesFfmpegMissing),
      if (total > 0)
        _note(
            context,
            '${t(context, (AppLocalizations l10n) => l10n.facesCountsPersons, kFacesCountsPersons)} ${_count(counts, 'persons')} · '
            '${t(context, (AppLocalizations l10n) => l10n.facesCountsFaces, kFacesCountsFaces)} ${_count(counts, 'faces')} · '
            '${t(context, (AppLocalizations l10n) => l10n.facesCountsUnassigned, kFacesCountsUnassigned)} ${_count(counts, 'unassigned')} · '
            '${t(context, (AppLocalizations l10n) => l10n.facesCountsVideos, kFacesCountsVideos)} ${_count(counts, 'videos')}'),
      if (_notice.isNotEmpty) _note(context, _notice),
    ];
    return Padding(
      padding: EdgeInsets.symmetric(vertical: kMetrics.s3),
      child: Column(
          crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}
