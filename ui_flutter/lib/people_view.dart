/// Экран «Люди» (этап L2.4 дизайна лиц): сетка людей, поиск по имени,
/// скрытые, неразобранные лица и пересборка групп.
///
/// Вход - из карточки «Лица» в настройках ([FacesCard] -> кнопка «Люди»), а
/// не пятой вкладкой: канон вкладок фиксирован (tabs.dart: TAB_RU).
///
/// Данные - app/api/faces.py: `people_list` (люди со счётчиком лиц,
/// скрытостью и флагом adult), `person_get` (карточка человека),
/// `get_face_thumbs` (кропы-обложки data-URI), `faces_recluster` (группы).
/// Права подписываются ДО запроса (access.dart, app/http/scopes.py):
/// чтение - [kPeopleReadScope] (`read`), правки имён/лиц - [kPeopleMarkScope]
/// (`mark`), группы и удаление данных - [kPeopleSourcesScope] (`sources`),
/// подтверждение 18+ - [kPeopleAdultAcceptScope] (`queue`).
///
/// Гейт 18+ (как у библиотеки и массовых операций): взрослый человек
/// (`adult: true`) без факта `adult_ok` не показывается, а его кроп-обложка
/// остаётся заглушкой - бэкенд кропы взрослых до подтверждения не отдаёт
/// вовсе. Отказ бэкенда (`adult_confirm`, лимит батча) показывается его
/// текстом: клиент причину не выдумывает (§8).
library;

import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'i18n.dart';
import 'neumorphism.dart';
import 'person_detail.dart';
import 'theme.dart';
import 'thumb_decode.dart';

// -- права целей (app/http/scopes.py: SCOPE_OF) ------------------------------
//
// Чтение людей и кропов - read; имя, скрытие и привязка лица - mark;
// слияние, разделение, удаление и пересборка - sources; дата 18+ пишется
// через legal_accept под queue. Отдельные константы - чтобы mirror-страж
// сверял их с картой бэкенда, а не с памятью клиента.

const String kPeopleReadScope = 'read';
const String kPeopleMarkScope = 'mark';
const String kPeopleSourcesScope = 'sources';
const String kPeopleAdultAcceptScope = 'queue';

/// Предел пачки кропов за один get_face_thumbs (THUMB_BATCH_LIMIT
/// app/gui.py): окно дробит запрос само, а не получает отказ на весь экран.
const int kPeopleThumbBatch = 100;

// -- подписи экрана ----------------------------------------------------------
//
// Новых ключей словаря на этом шаге нет: строки экрана - клиентские и
// названы таблицей mirror-стража (tools/check_flutter_mirror.py), а тексты
// с парой в app/i18n.py (18+, «Отмена») читаются через AppLocalizations.

const String kPeopleTitle = 'Люди';
const String kPeopleUnnamed = 'Без имени';
const String kPeopleSearchHint = 'Поиск по имени';
const String kPersonSearch = 'Поиск человека';
const String kPeopleShowHidden = 'Показать скрытых';
const String kPeopleUnassigned = 'Неразобранные лица';
const String kPeopleRecluster = 'Пересобрать группы';
const String kPeopleEmpty = 'Людей нет: лица ещё не сгруппированы';
const String kPeopleNoMatches = 'Ничего не найдено по фильтру';
const String kPeopleUnread = 'люди не прочитаны: people_list не ответил';
const String kPeopleRightsPending = 'права не прочитаны - цель не подписана';
const String kPeopleFacesPrefix = 'лиц: ';
const String kPeopleHiddenBadge = 'скрыт';
const String kPeopleAdultBadge = '18+';
const String kPeopleAdultHidden =
    'Взрослые люди скрыты: подтвердите, что вам есть 18 лет';
const String kPeopleAdultConfirm = 'Подтвердить 18+';
const String kPeopleAdultKept =
    'Взрослые люди остаются скрытыми: подтверждение 18+ не получено';
const String kPeopleFeatureOff =
    'Распознавание лиц выключено: группы не обновляются, список остаётся';
const String kPeopleModelsMissing =
    'Модели лиц не установлены: новые лица не индексируются';
const String kPeopleFfmpegMissing =
    'ffmpeg не найден: лица из видео не индексируются, фото - индексируются';
const String kPeopleIndexHint =
    'Лица ищутся только в видео и фото: аудио не индексируется';
const String kPeopleUnassignedDone =
    'Готово: неразобранные лица собраны в новые безымянные группы';
const String kPeopleReclusterDone = 'Готово: группы пересобраны';
const String kPeopleMediaVideo = 'видео';
const String kPeopleMediaPhoto = 'фото';
const String kPeopleCancel = 'Отмена';
const String kPeopleClose = 'Закрыть';

/// Тексты диалога 18+ - значения app/i18n.py (dlg.adult.*, toast.adult_denied).
const String kPeopleAdultDialogTitle = 'Возрастной контент';
const String kPeopleAdultDialogText =
    'Группа содержит строки взрослой площадки. Подтвердите, что вам есть 18 '
    'лет, вы применяете эти материалы только для личного пользования и несёте '
    'ответственность за скачиваемое (docs/ACCEPTABLE_USE.md).';
const String kPeopleAdultDialogCheck = 'Мне есть 18 лет - подтверждаю';
const String kPeopleAdultDenied = 'Подтверждение 18+ не получено';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get peopleViewPeopleFacesPrefix => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleFacesPrefix, kPeopleFacesPrefix);
  static String get peopleViewPeopleUnassigned => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnassigned, kPeopleUnassigned);
  static String get peopleViewPeopleTitle => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleTitle, kPeopleTitle);
  static String get peopleViewPeopleUnnamed => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnnamed, kPeopleUnnamed);
  static String get peopleViewPeopleSearchHint => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleSearchHint, kPeopleSearchHint);
  static String get peopleViewPeopleShowHidden => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleShowHidden, kPeopleShowHidden);
  static String get peopleViewPeopleRecluster => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleRecluster, kPeopleRecluster);
  static String get peopleViewPeopleEmpty => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleEmpty, kPeopleEmpty);
  static String get peopleViewPeopleNoMatches => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleNoMatches, kPeopleNoMatches);
  static String get peopleViewPeopleUnread => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnread, kPeopleUnread);
  static String get peopleViewPeopleHiddenBadge => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleHiddenBadge, kPeopleHiddenBadge);
  static String get peopleViewPeopleAdultHidden => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleAdultHidden, kPeopleAdultHidden);
  static String get peopleViewPeopleAdultConfirm => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleAdultConfirm, kPeopleAdultConfirm);
  static String get peopleViewPeopleAdultKept => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleAdultKept, kPeopleAdultKept);
  static String get peopleViewPeopleFeatureOff => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleFeatureOff, kPeopleFeatureOff);
  static String get peopleViewPeopleModelsMissing => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleModelsMissing, kPeopleModelsMissing);
  static String get peopleViewPeopleFfmpegMissing => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleFfmpegMissing, kPeopleFfmpegMissing);
  static String get peopleViewPeopleIndexHint => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleIndexHint, kPeopleIndexHint);
  static String get peopleViewPeopleUnassignedDone => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnassignedDone, kPeopleUnassignedDone);
  static String get peopleViewPeopleReclusterDone => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleReclusterDone, kPeopleReclusterDone);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kPeopleCancel);
  static String get peopleViewPeopleClose => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleClose, kPeopleClose);
  static String get dlgAdultTitle => AppI18n.text((l10n) => l10n.dlgAdultTitle, kPeopleAdultDialogTitle);
  static String get dlgAdultText => AppI18n.text((l10n) => l10n.dlgAdultText, kPeopleAdultDialogText);
  static String get dlgAdultCheck => AppI18n.text((l10n) => l10n.dlgAdultCheck, kPeopleAdultDialogCheck);
  static String get toastAdultDenied => AppI18n.text((l10n) => l10n.toastAdultDenied, kPeopleAdultDenied);
}

/// Экран «Люди»: сетка карточек, поиск, скрытые, неразобранные и пересборка.
class PeopleView extends StatefulWidget {
  const PeopleView({super.key, required this.facade, this.access});

  final Facade facade;

  /// Права, уже прочитанные вызывающим экраном (карточка лиц); null -
  /// экран просит их сам.
  final Access? access;

  @override
  State<PeopleView> createState() => _PeopleViewState();
}

class _PeopleViewState extends State<PeopleView> {
  Access? _access;
  List<Map<String, Object?>>? _people;
  final Map<int, String> _covers = <int, String>{};
  Map<String, Object?>? _status;
  int? _unassigned;
  String _adultOk = '';
  String _query = '';
  bool _showHidden = false;
  String _notice = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _access = widget.access;
    _load();
  }

  void _notify(String text) {
    if (mounted) setState(() => _notice = text);
  }

  Future<Access> _rights() async => _access ??= await widget.facade.access();

  /// Вызов чтения: отказ бэкенка и сбой транспорта называются текстом, а не
  /// пустым ответом (§8). null - цель не ответила.
  Future<Map<String, Object?>?> _read(String name, [Object? arg]) async {
    try {
      final Map<String, Object?> res = await widget.facade.call(name, arg);
      final Object? refusal = res['error'];
      if (refusal is String && refusal.isNotEmpty) {
        _notify(refusal);
        return null;
      }
      return res;
    } on ApiFailure catch (failure) {
      _notify(failure.reason);
      return null;
    }
  }

  /// Снимок экрана: люди (под read), состояние лиц (счётчик неразобранных и
  /// честные причины) и факт 18+ для гейта. Право подписано до запроса.
  Future<void> _load() async {
    final Access access = await _rights();
    if (!access.has(kPeopleReadScope)) {
      _notify(access.denial(kPeopleReadScope));
      return;
    }
    final Map<String, Object?>? people = await _read('people_list');
    final Map<String, Object?>? status = await _read('faces_status');
    final Map<String, Object?>? legal = await _read('legal_state');
    if (!mounted) return;
    setState(() {
      if (people != null) {
        _people = <Map<String, Object?>>[
          for (final Object? item
              in (people['people'] as List? ?? const <Object?>[]))
            if (item is Map) Map<String, Object?>.from(item),
        ];
      }
      if (status != null) {
        _status = status;
        final Object? counts = status['counts'];
        if (counts is Map && counts['unassigned'] is num) {
          _unassigned = (counts['unassigned'] as num).toInt();
        }
      }
      if (legal != null) _adultOk = '${legal['adult_ok'] ?? ''}';
    });
    await _loadCovers();
  }

  /// Кропы-обложки видимых людей пачками по [kPeopleThumbBatch]. Взрослый без
  /// факта 18+ не запрашивается: бэкенд всё равно откажет, а заглушка честнее
  /// пустого запроса. Отказ (adult_confirm, лимит) называется его текстом.
  Future<void> _loadCovers() async {
    final List<int> ids = <int>[];
    for (final Map<String, Object?> person in _visiblePeople) {
      if (!_coverAllowed(person)) continue;
      final Object? faceId = person['cover_face_id'];
      if (faceId is num && !_covers.containsKey(faceId.toInt())) {
        ids.add(faceId.toInt());
      }
    }
    for (int start = 0; start < ids.length; start += kPeopleThumbBatch) {
      final int end = start + kPeopleThumbBatch < ids.length
          ? start + kPeopleThumbBatch
          : ids.length;
      final Map<String, Object?>? res = await _read(
          'get_face_thumbs', <String, Object?>{'ids': ids.sublist(start, end)});
      if (res == null) return;
      final Object? thumbs = res['thumbs'];
      if (thumbs is Map) {
        for (final MapEntry<Object?, Object?> entry in thumbs.entries) {
          final int? faceId = int.tryParse('${entry.key}');
          final Object? data = entry.value;
          if (faceId != null && data is String) _covers[faceId] = data;
        }
      }
    }
    if (mounted) setState(() {});
  }

  /// Взрослый человек без факта 18+ скрыт; его кроп не запрашивается.
  bool _coverAllowed(Map<String, Object?> person) =>
      person['adult'] != true || _adultOk.isNotEmpty;

  bool _keep(Map<String, Object?> person) {
    if (person['hidden'] == true && !_showHidden) return false;
    if (!_coverAllowed(person)) return false;
    final String query = _query.trim().toLowerCase();
    if (query.isEmpty) return true;
    return _displayName(person).toLowerCase().contains(query);
  }

  List<Map<String, Object?>> get _visiblePeople {
    final List<Map<String, Object?>> all =
        _people ?? const <Map<String, Object?>>[];
    return <Map<String, Object?>>[
      for (final Map<String, Object?> person in all)
        if (_keep(person)) person,
    ];
  }

  bool get _anyAdult =>
      (_people ?? const <Map<String, Object?>>[])
          .any((Map<String, Object?> person) => person['adult'] == true);

  String _displayName(Map<String, Object?> person) {
    final String name = '${person['name'] ?? ''}'.trim();
    return name.isEmpty ? _L10n.peopleViewPeopleUnnamed : name;
  }

  int _faceCount(Map<String, Object?> person) =>
      person['faces'] is num ? (person['faces'] as num).toInt() : 0;

  String? _coverOf(Map<String, Object?> person) {
    final Object? faceId = person['cover_face_id'];
    return faceId is num ? _covers[faceId.toInt()] : null;
  }

  /// Подтверждение 18+ для взрослых людей: тот же факт legal_state, дату
  /// пишет legal_accept {adult: true} под queue - право подписано до запроса.
  Future<void> _confirmAdult() async {
    if (_busy) return;
    final Access access = await _rights();
    if (!access.has(kPeopleAdultAcceptScope)) {
      _notify(access.denial(kPeopleAdultAcceptScope));
      return;
    }
    if (!mounted) return;
    bool checked = false;
    final bool? accepted = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: _L10n.dlgAdultTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(
                _L10n.dlgAdultText,
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('people-adult-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: Text(
                  _L10n.dlgAdultCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
              key: const ValueKey<String>('people-adult-accept'),
              focusNode: trap.node('accept'),
              onPressed: checked
                  ? () => Navigator.of(dialogContext).pop(true)
                  : null,
              child: Text(_L10n.peopleViewPeopleAdultConfirm),
            ),
            OutlinedButton(
              focusNode: trap.node('decline'),
              onPressed: () => Navigator.of(dialogContext).pop(false),
              child: Text(_L10n.btnStop),
            ),
          ],
        ),
      ),
    );
    if (accepted != true || !mounted) return;
    setState(() => _busy = true);
    try {
      final Map<String, Object?>? res =
          await _read('legal_accept', <String, Object?>{'adult': true});
      if (res == null) {
        _notify(_L10n.peopleViewPeopleAdultKept);
        return;
      }
      final Map<String, Object?>? legal = await _read('legal_state');
      if (!mounted) return;
      setState(() => _adultOk = '${legal?['adult_ok'] ?? _adultOk}');
      if (_adultOk.isEmpty) _notify(_L10n.toastAdultDenied);
      await _loadCovers();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Пересборка/кластеризация: тяжёлая правка групп под sources. Кнопка
  /// называет режим; отказ бэкенка и права - текстом.
  Future<void> _recluster(String mode) async {
    if (_busy) return;
    final Access access = await _rights();
    if (!access.has(kPeopleSourcesScope)) {
      _notify(access.denial(kPeopleSourcesScope));
      return;
    }
    setState(() => _busy = true);
    try {
      final Map<String, Object?>? res = await _read(
          'faces_recluster', <String, Object?>{'mode': mode});
      if (res != null) {
        _notify(mode == 'cluster'
            ? _L10n.peopleViewPeopleUnassignedDone
            : _L10n.peopleViewPeopleReclusterDone);
        await _load();
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openPerson(Map<String, Object?> person) async {
    final Object? rawId = person['id'];
    if (rawId is! num) return;
    final bool? changed = await Navigator.of(context).push<bool>(
      MaterialPageRoute<bool>(
        builder: (BuildContext context) => PersonDetail(
          facade: widget.facade,
          personId: rawId.toInt(),
          access: _access,
          people: _people,
        ),
      ),
    );
    if (changed == true && mounted) await _load();
  }

  Widget _cover(BuildContext context, Map<String, Object?> person) {
    final ThemeData theme = Theme.of(context);
    final Uint8List? bytes = decodeDataUriBytes(_coverOf(person));
    if (bytes == null) {
      return ColoredBox(
        color: theme.colorScheme.surfaceContainerHighest,
        child: Center(
          child: Icon(
            person['adult'] == true
                ? Icons.visibility_off_outlined
                : Icons.face_outlined,
            size: kMetrics.s6,
            color: theme.colorScheme.onSurfaceVariant,
          ),
        ),
      );
    }
    return Image.memory(bytes, fit: BoxFit.cover, gaplessPlayback: true);
  }

  /// Карточка человека: кроп-обложка, имя или «Без имени», число лиц и
  /// пометки скрытого/взрослого. Тап открывает карточку человека.
  Widget _personCard(BuildContext context, Map<String, Object?> person) {
    final ThemeData theme = Theme.of(context);
    final Object? rawId = person['id'];
    final int id = rawId is num ? rawId.toInt() : 0;
    final bool hidden = person['hidden'] == true;
    final bool adult = person['adult'] == true;
    return NeumorphicSurface(
      depth: NeumorphicDepth.raised,
      radius: BorderRadius.circular(kMetrics.r3),
      child: InkWell(
        key: ValueKey<String>('person-$id'),
        borderRadius: BorderRadius.circular(kMetrics.r3),
        onTap: () => _openPerson(person),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            AspectRatio(
              aspectRatio: 1,
              child: ClipRRect(
                borderRadius: BorderRadius.vertical(
                    top: Radius.circular(kMetrics.r3)),
                child: Stack(
                  fit: StackFit.expand,
                  children: <Widget>[
                    _cover(context, person),
                    if (adult)
                      Positioned(
                        right: kMetrics.s1,
                        top: kMetrics.s1,
                        child: _badge(context, kPeopleAdultBadge),
                      ),
                    if (hidden)
                      Positioned(
                        left: kMetrics.s1,
                        top: kMetrics.s1,
                        child: _badge(context, _L10n.peopleViewPeopleHiddenBadge),
                      ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: EdgeInsets.all(kMetrics.s2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(_displayName(person),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodyMedium),
                  Text('${_L10n.peopleViewPeopleFacesPrefix}${_faceCount(person)}',
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _badge(BuildContext context, String text) {
    final ThemeData theme = Theme.of(context);
    return Container(
      padding: EdgeInsets.symmetric(
          horizontal: kMetrics.s1, vertical: kMetrics.s1 / 2),
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        borderRadius: BorderRadius.circular(kMetrics.rFull),
      ),
      child: Text(text, style: theme.textTheme.labelSmall),
    );
  }

  Widget _note(BuildContext context, String text) {
    return Padding(
      padding: EdgeInsets.only(top: kMetrics.s1),
      child: Semantics(
        liveRegion: true,
        label: text,
        child: Text(text, style: Theme.of(context).textTheme.bodySmall),
      ),
    );
  }

  /// Сетка карточек: число колонок от ширины, каждая карточка - квадратная
  /// обложка с подписью. Пустые состояния названы (не прочитано / пусто /
  /// ничего по фильтру), а не выданы пустой сеткой (§8).
  Widget _grid(BuildContext context) {
    final List<Map<String, Object?>> shown = _visiblePeople;
    if (_people == null) return _note(context, _L10n.peopleViewPeopleUnread);
    if (_people!.isEmpty) return _note(context, _L10n.peopleViewPeopleEmpty);
    if (shown.isEmpty) return _note(context, _L10n.peopleViewPeopleNoMatches);
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final double maxWidth = constraints.maxWidth;
        final int columns = maxWidth >= kMetrics.s8 * 12
            ? 4
            : maxWidth >= kMetrics.s8 * 8
                ? 3
                : 2;
        final double width =
            (maxWidth - kMetrics.s3 * (columns - 1)) / columns;
        return Wrap(
          spacing: kMetrics.s3,
          runSpacing: kMetrics.s3,
          children: <Widget>[
            for (final Map<String, Object?> person in shown)
              SizedBox(width: width, child: _personCard(context, person)),
          ],
        );
      },
    );
  }

  /// Честные причины пустоты действий: выключенное распознавание, не
  /// установленные модели и ffmpeg - поля статуса, а не ошибки чтения.
  List<Widget> _statusNotes(BuildContext context) {
    final Map<String, Object?> status =
        _status ?? const <String, Object?>{};
    final List<Widget> notes = <Widget>[];
    if (_status == null) return notes;
    if (status['enabled'] != true) notes.add(_note(context, _L10n.peopleViewPeopleFeatureOff));
    if (status['model_present'] != true) {
      notes.add(_note(context, _L10n.peopleViewPeopleModelsMissing));
    }
    if (status['ffmpeg'] != true) notes.add(_note(context, _L10n.peopleViewPeopleFfmpegMissing));
    notes.add(_note(context, _L10n.peopleViewPeopleIndexHint));
    return notes;
  }

  @override
  Widget build(BuildContext context) {
    final bool adultHidden = _anyAdult && _adultOk.isEmpty;
    return Scaffold(
      appBar: AppBar(title: Text(_L10n.peopleViewPeopleTitle)),
      body: ListView(
        padding: EdgeInsets.all(kMetrics.s5),
        children: <Widget>[
          Wrap(
            spacing: kMetrics.s3,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              SizedBox(
                width: kMetrics.s8 * 4 + kMetrics.s7,
                child: TextField(
                  key: const Key('people-search'),
                  onChanged: (String value) => setState(() => _query = value),
                  decoration: InputDecoration(
                    hintText: _L10n.peopleViewPeopleSearchHint,
                    isDense: true,
                    border: OutlineInputBorder(),
                  ),
                ),
              ),
              FilterChip(
                key: const Key('people-show-hidden'),
                label: Text(_L10n.peopleViewPeopleShowHidden),
                selected: _showHidden,
                onSelected: (bool value) {
                  setState(() => _showHidden = value);
                  // Вернувшиеся карточки просят свои кропы: обложки не были
                  // прочитаны, пока человек был скрыт.
                  _loadCovers();
                },
              ),
            ],
          ),
          SizedBox(height: kMetrics.s2),
          Wrap(
            spacing: kMetrics.gapCta,
            runSpacing: kMetrics.s2,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              OutlinedButton(
                key: const Key('people-unassigned'),
                onPressed: _busy ? null : () => _recluster('cluster'),
                child: Text('${_L10n.peopleViewPeopleUnassigned}'
                    '${_unassigned == null ? '' : ' ($_unassigned)'}'),
              ),
              OutlinedButton(
                key: const Key('people-recluster'),
                onPressed: _busy ? null : () => _recluster('rebuild'),
                child: Text(_L10n.peopleViewPeopleRecluster),
              ),
            ],
          ),
          if (adultHidden) ...<Widget>[
            SizedBox(height: kMetrics.s2),
            _note(context, _L10n.peopleViewPeopleAdultHidden),
            TextButton(
              key: const Key('people-adult-confirm'),
              onPressed: _busy ? null : _confirmAdult,
              child: Text(_L10n.peopleViewPeopleAdultConfirm),
            ),
          ],
          ..._statusNotes(context),
          if (_notice.isNotEmpty) _note(context, _notice),
          SizedBox(height: kMetrics.s4),
          _grid(context),
          SizedBox(height: kMetrics.s4),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
              onPressed: () => Navigator.of(context).pop(),
              child: Text(_L10n.peopleViewPeopleClose),
            ),
          ),
        ],
      ),
    );
  }
}
