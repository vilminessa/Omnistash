/// Карточка человека (этап L2.4 дизайна лиц): крупный кроп, лица, видео/фото
/// и ручные правки.
///
/// Чтение - `person_get {id}` и `get_face_thumbs {ids}` под правом `read`
/// (app/api/faces.py); название каждого видео берётся той же карточкой
/// `get_video`, что у библиотеки (app/repo.py: video_detail), и её отказ
/// называется, а не прячется. Действия - права подписаны ДО запроса:
/// переименование/скрытие/привязка лица - `mark`, слияние/разделение/
/// удаление - `sources` (app/http/scopes.py: SCOPE_OF).
///
/// Подтверждение удаления данных - §3.8: жёсткая карточка без хореографии,
/// текст называет N лиц, «Удалить» держится disabled до галки, вход ведёт на
/// «Отклонить» (не на разрушительную цель). Взрослый человек без факта
/// `adult_ok` показывает заглушку вместо кропа: бэкенд кропы не отдаёт, его
/// отказ (adult_confirm) называется текстом ответа.
library;

import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'access.dart';
import 'api_client.dart';
import 'dialog_trap.dart';
import 'i18n.dart';
import 'people_view.dart';
import 'theme.dart';
import 'thumb_decode.dart';

// -- подписи карточки --------------------------------------------------------
//
// Новых ключей словаря на этом шаге нет: строки клиентские и названы таблицей
// mirror-стража; тексты с парой в app/i18n.py (18+, «Отмена») читаются через
// AppLocalizations.

const String kPersonTitle = 'Человек';
const String kPersonRename = 'Переименовать';
const String kPersonHide = 'Скрыть';
const String kPersonShow = 'Показать';
const String kPersonMerge = 'Объединить…';
const String kPersonSplit = 'Разделить…';
const String kPersonDelete = 'Удалить данные человека';
const String kPersonFaces = 'Лица';
const String kPersonVideos = 'Видео и фото';
const String kPersonSave = 'Сохранить';
const String kPersonNameLabel = 'Имя человека';
const String kPersonUnread = 'карточка человека не прочитана';
const String kPersonNoFaces = 'Лиц нет';
const String kPersonVideoUnknown = 'название не прочитано';
const String kPersonFaceNoCrop = 'кроп не сохранён';
const String kPersonFaceHuman = 'привязано вручную';
const String kPersonDeleteTitle = 'Удалить данные человека';
const String kPersonDeleteHead = 'Удалить данные человека «';
const String kPersonDeleteMiddle = '»? ';
const String kPersonDeleteTail =
    ' лиц вернутся в авто-пул: кропы и эмбеддинги этого человека стираются, '
    'сами лица не пропадают. Видео и фото на диске не трогаются.';
const String kPersonDeleteCheck = 'Я понимаю и подтверждаю';
const String kPersonDeleteApply = 'Удалить';
const String kPersonSplitTitle = 'Разделить человека';
const String kPersonSplitText =
    'Отмеченные лица уйдут в нового безымянного человека - его можно назвать '
    'потом.';
const String kPersonSplitApply = 'Отделить';
const String kPersonMergeTitle = 'Объединить с…';
const String kPersonMergeText =
    'Лица выбранного человека перейдут к этому, а сам он исчезнет из списка.';
const String kPersonMergeApply = 'Объединить';
const String kPersonAssignTitle = 'Назначить лицо';
const String kPersonThisIs = 'Это ';
const String kPersonNew = 'Новый человек';
const String kPersonMergeWith = 'Объединить с…';
const String kPersonUnassign = 'Отвязать от человека';
const String kPersonNoPeople = 'Людей для выбора нет';
const String kPersonFacePrefix = 'лицо ';
const String kPersonAudio = 'аудио';

/// Подписи этого файла из словаря окна (i18n.dart): ru-константы
/// остаются fallback для тестов без локализации и для стража канона.
abstract final class _L10n {
  static String get personDetailFacePrefix => AppI18n.text((l10n) => l10n.uiPersonDetailFacePrefix, kPersonFacePrefix);
  static String get personDetailDeleteHead => AppI18n.text((l10n) => l10n.uiPersonDetailDeleteHead, kPersonDeleteHead);
  static String get personDetailDeleteTail => AppI18n.text((l10n) => l10n.uiPersonDetailDeleteTail, kPersonDeleteTail);
  static String get personDetailThisIs => AppI18n.text((l10n) => l10n.uiPersonDetailThisIs, kPersonThisIs);
  static String get personDetailFaces => AppI18n.text((l10n) => l10n.uiPersonDetailFaces, kPersonFaces);
  static String get personDetailVideos => AppI18n.text((l10n) => l10n.uiPersonDetailVideos, kPersonVideos);
  static String get personDetailVideoUnknown => AppI18n.text((l10n) => l10n.uiPersonDetailVideoUnknown, kPersonVideoUnknown);
  static String get peopleViewPeopleFacesPrefix => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleFacesPrefix, kPeopleFacesPrefix);
  static String get peopleViewPeopleUnnamed => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleUnnamed, kPeopleUnnamed);
  static String get peopleViewPersonSearch => AppI18n.text((l10n) => l10n.uiPeopleViewPersonSearch, kPersonSearch);
  static String get peopleViewPeopleAdultHidden => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleAdultHidden, kPeopleAdultHidden);
  static String get peopleViewPeopleMediaVideo => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleMediaVideo, kPeopleMediaVideo);
  static String get peopleViewPeopleMediaPhoto => AppI18n.text((l10n) => l10n.uiPeopleViewPeopleMediaPhoto, kPeopleMediaPhoto);
  static String get btnStop => AppI18n.text((l10n) => l10n.btnStop, kPeopleCancel);
  static String get personDetailTitle => AppI18n.text((l10n) => l10n.uiPersonDetailTitle, kPersonTitle);
  static String get personDetailRename => AppI18n.text((l10n) => l10n.uiPersonDetailRename, kPersonRename);
  static String get personDetailHide => AppI18n.text((l10n) => l10n.uiPersonDetailHide, kPersonHide);
  static String get personDetailShow => AppI18n.text((l10n) => l10n.uiPersonDetailShow, kPersonShow);
  static String get personDetailMerge => AppI18n.text((l10n) => l10n.uiPersonDetailMerge, kPersonMerge);
  static String get personDetailSplit => AppI18n.text((l10n) => l10n.uiPersonDetailSplit, kPersonSplit);
  static String get personDetailDelete => AppI18n.text((l10n) => l10n.uiPersonDetailDelete, kPersonDelete);
  static String get personDetailSave => AppI18n.text((l10n) => l10n.uiPersonDetailSave, kPersonSave);
  static String get personDetailNameLabel => AppI18n.text((l10n) => l10n.uiPersonDetailNameLabel, kPersonNameLabel);
  static String get personDetailUnread => AppI18n.text((l10n) => l10n.uiPersonDetailUnread, kPersonUnread);
  static String get personDetailNoFaces => AppI18n.text((l10n) => l10n.uiPersonDetailNoFaces, kPersonNoFaces);
  static String get personDetailFaceNoCrop => AppI18n.text((l10n) => l10n.uiPersonDetailFaceNoCrop, kPersonFaceNoCrop);
  static String get personDetailFaceHuman => AppI18n.text((l10n) => l10n.uiPersonDetailFaceHuman, kPersonFaceHuman);
  static String get personDetailDeleteTitle => AppI18n.text((l10n) => l10n.uiPersonDetailDeleteTitle, kPersonDeleteTitle);
  static String get personDetailDeleteCheck => AppI18n.text((l10n) => l10n.uiPersonDetailDeleteCheck, kPersonDeleteCheck);
  static String get personDetailDeleteApply => AppI18n.text((l10n) => l10n.uiPersonDetailDeleteApply, kPersonDeleteApply);
  static String get personDetailSplitTitle => AppI18n.text((l10n) => l10n.uiPersonDetailSplitTitle, kPersonSplitTitle);
  static String get personDetailSplitText => AppI18n.text((l10n) => l10n.uiPersonDetailSplitText, kPersonSplitText);
  static String get personDetailSplitApply => AppI18n.text((l10n) => l10n.uiPersonDetailSplitApply, kPersonSplitApply);
  static String get personDetailMergeTitle => AppI18n.text((l10n) => l10n.uiPersonDetailMergeTitle, kPersonMergeTitle);
  static String get personDetailMergeText => AppI18n.text((l10n) => l10n.uiPersonDetailMergeText, kPersonMergeText);
  static String get personDetailMergeApply => AppI18n.text((l10n) => l10n.uiPersonDetailMergeApply, kPersonMergeApply);
  static String get personDetailAssignTitle => AppI18n.text((l10n) => l10n.uiPersonDetailAssignTitle, kPersonAssignTitle);
  static String get personDetailNew => AppI18n.text((l10n) => l10n.uiPersonDetailNew, kPersonNew);
  static String get personDetailMergeWith => AppI18n.text((l10n) => l10n.uiPersonDetailMergeWith, kPersonMergeWith);
  static String get personDetailUnassign => AppI18n.text((l10n) => l10n.uiPersonDetailUnassign, kPersonUnassign);
  static String get personDetailNoPeople => AppI18n.text((l10n) => l10n.uiPersonDetailNoPeople, kPersonNoPeople);
  static String get watchAudio => AppI18n.text((l10n) => l10n.watchAudio, kPersonAudio);
}

/// Карточка человека: чтение и ручные правки одного `persons`-ряда.
class PersonDetail extends StatefulWidget {
  const PersonDetail({
    super.key,
    required this.facade,
    required this.personId,
    this.access,
    this.people,
  });

  final Facade facade;
  final int personId;

  /// Права, уже прочитанные вызывающим экраном; null - карточка просит сама.
  final Access? access;

  /// Снимок списка людей из экрана «Люди» - для диалогов выбора; null -
  /// карточка просит `people_list` сама.
  final List<Map<String, Object?>>? people;

  @override
  State<PersonDetail> createState() => _PersonDetailState();
}

class _PersonDetailState extends State<PersonDetail> {
  Access? _access;
  Map<String, Object?>? _person;
  List<Map<String, Object?>> _faces = const <Map<String, Object?>>[];
  final Map<int, String> _covers = <int, String>{};
  final Map<int, Map<String, Object?>?> _videos =
      <int, Map<String, Object?>?>{};
  List<Map<String, Object?>>? _people;
  String _adultOk = '';
  String _notice = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _access = widget.access;
    _people = widget.people;
    _load();
  }

  void _notify(String text) {
    if (mounted) setState(() => _notice = text);
  }

  Future<Access> _rights() async => _access ??= await widget.facade.access();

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

  Future<void> _load() async {
    final Access access = await _rights();
    if (!access.has(kPeopleReadScope)) {
      _notify(access.denial(kPeopleReadScope));
      return;
    }
    final Map<String, Object?>? legal = await _read('legal_state');
    if (legal != null && mounted) {
      _adultOk = '${legal['adult_ok'] ?? ''}';
    }
    final Map<String, Object?>? res =
        await _read('person_get', <String, Object?>{'id': widget.personId});
    if (!mounted) return;
    if (res != null) {
      setState(() {
        final Object? person = res['person'];
        _person = person is Map
            ? Map<String, Object?>.from(person)
            : null;
        _faces = <Map<String, Object?>>[
          for (final Object? item in (res['faces'] as List? ?? const <Object?>[]))
            if (item is Map) Map<String, Object?>.from(item),
        ];
      });
    }
    if (_people == null) await _loadPeople();
    await _loadCovers();
    await _loadVideos();
  }

  /// Список людей для диалогов выбора (слияние, назначение лица): тот же
  /// `people_list` под read, что у экрана «Люди».
  Future<List<Map<String, Object?>>> _loadPeople() async {
    final Access access = await _rights();
    if (!access.has(kPeopleReadScope)) {
      _notify(access.denial(kPeopleReadScope));
      return const <Map<String, Object?>>[];
    }
    final Map<String, Object?>? res = await _read('people_list');
    if (res == null) return const <Map<String, Object?>>[];
    final List<Map<String, Object?>> rows = <Map<String, Object?>>[
      for (final Object? item in (res['people'] as List? ?? const <Object?>[]))
        if (item is Map) Map<String, Object?>.from(item),
    ];
    if (mounted) setState(() => _people = rows);
    return rows;
  }

  bool get _adult => _person?['adult'] == true;

  bool get _coverAllowed => !_adult || _adultOk.isNotEmpty;

  Future<void> _loadCovers() async {
    if (!_coverAllowed) return;
    final List<int> ids = <int>[
      for (final Map<String, Object?> face in _faces)
        if (face['id'] is num && !_covers.containsKey((face['id']! as num).toInt()))
          (face['id']! as num).toInt(),
    ];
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

  /// Названия видео/фото: по одному `get_video {id}` на уникальный id (та же
  /// карточка, что у библиотеки). Отказ называется текстом, а строка остаётся
  /// с id - непрочитанное не выдаётся названием.
  Future<void> _loadVideos() async {
    final Set<int> ids = <int>{
      for (final Map<String, Object?> face in _faces)
        if (face['video_id'] is num) (face['video_id']! as num).toInt(),
    };
    for (final int id in ids) {
      if (_videos.containsKey(id)) continue;
      try {
        final Map<String, Object?> detail =
            await widget.facade.call('get_video', id);
        final Object? refusal = detail['error'];
        if (refusal is String && refusal.isNotEmpty) {
          _videos[id] = null;
          _notify(refusal);
          continue;
        }
        _videos[id] = detail;
      } on ApiFailure catch (failure) {
        _videos[id] = null;
        _notify(failure.reason);
      }
    }
    if (mounted) setState(() {});
  }

  /// Правка под подписанным правом: без права цель не уходит вовсе (§4).
  Future<Map<String, Object?>?> _mutate(String name,
      Map<String, Object?> body, String scope) async {
    if (_busy) return null;
    final Access access = await _rights();
    if (!access.has(scope)) {
      _notify(access.denial(scope));
      return null;
    }
    setState(() => _busy = true);
    try {
      return await _read(name, body);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String get _displayName {
    final String name = '${_person?['name'] ?? ''}'.trim();
    return name.isEmpty ? _L10n.peopleViewPeopleUnnamed : name;
  }

  // -- действия ---------------------------------------------------------------

  Future<void> _rename() async {
    final String? name = await showDialog<String>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) =>
          _RenameDialog(name: '${_person?['name'] ?? ''}'),
    );
    if (name == null || !mounted) return;
    final Map<String, Object?>? res = await _mutate('person_rename',
        <String, Object?>{'id': widget.personId, 'name': name},
        kPeopleMarkScope);
    if (res != null) await _load();
  }

  Future<void> _hide() async {
    final bool hidden = _person?['hidden'] == true;
    final Map<String, Object?>? res = await _mutate('person_hide',
        <String, Object?>{'id': widget.personId, 'hidden': !hidden},
        kPeopleMarkScope);
    if (res != null) await _load();
  }

  /// Слияние: диалог выбирает цель, затем `person_merge {source, target}`.
  /// После успеха человека-источника больше нет - карточка закрывается.
  Future<void> _merge() async {
    final List<Map<String, Object?>> people = await _loadPeople();
    if (!mounted) return;
    final int? target = await _pickPerson(
      title: _L10n.personDetailMergeTitle,
      hint: _L10n.personDetailMergeText,
      people: people,
      excludeId: widget.personId,
      keyPrefix: 'person-merge',
      applyLabel: _L10n.personDetailMergeApply,
    );
    if (target == null || !mounted) return;
    final Map<String, Object?>? res = await _mutate('person_merge',
        <String, Object?>{'source': widget.personId, 'target': target},
        kPeopleSourcesScope);
    if (res != null && mounted) Navigator.of(context).pop(true);
  }

  Future<void> _split() async {
    final Set<int> checked = <int>{};
    final bool? done = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: _L10n.personDetailSplitTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text(_L10n.personDetailSplitText,
                style: Theme.of(context).textTheme.bodyMedium),
            for (final Map<String, Object?> face in _faces)
              CheckboxListTile(
                key: ValueKey<String>('person-split-check-${face['id']}'),
                value: checked.contains(
                    face['id'] is num ? (face['id']! as num).toInt() : 0),
                controlAffinity: ListTileControlAffinity.leading,
                contentPadding: EdgeInsets.zero,
                onChanged: (bool? value) => setDialogState(() {
                  final int id =
                      face['id'] is num ? (face['id']! as num).toInt() : 0;
                  if (value == true) {
                    checked.add(id);
                  } else {
                    checked.remove(id);
                  }
                }),
                title: Text('${_L10n.personDetailFacePrefix}${face['id']}'),
              ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
              key: const ValueKey<String>('person-split-apply'),
              focusNode: trap.node('accept'),
              onPressed: checked.isEmpty
                  ? null
                  : () => Navigator.of(dialogContext).pop(true),
              child: Text(_L10n.personDetailSplitApply),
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
    if (done != true || !mounted) return;
    final Map<String, Object?>? res = await _mutate(
        'person_split',
        <String, Object?>{
          'id': widget.personId,
          'face_ids': checked.toList(),
        },
        kPeopleSourcesScope);
    if (res != null) await _load();
  }

  /// Удаление данных человека (§3.8): текст называет N, галка обязательна,
  /// вход - на «Отклонить», разрушительная цель последней.
  Future<void> _delete() async {
    final int count = _faces.length;
    bool checked = false;
    final bool? confirmed = await showDialog<bool>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) =>
            DialogScaffold(
          title: _L10n.personDetailDeleteTitle,
          exitName: 'decline',
          showExitIcon: false,
          body: (BuildContext context, DialogTrap trap) => <Widget>[
            Text('${_L10n.personDetailDeleteHead}$_displayName$kPersonDeleteMiddle'
                '$count${_L10n.personDetailDeleteTail}',
                style: Theme.of(context).textTheme.bodyMedium),
            CheckboxListTile(
              key: const ValueKey<String>('person-delete-check'),
              value: checked,
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (bool? value) =>
                  setDialogState(() => checked = value ?? false),
              title: Text(_L10n.personDetailDeleteCheck),
            ),
          ],
          actions: (BuildContext context, DialogTrap trap) => <Widget>[
            FilledButton(
              key: const ValueKey<String>('person-delete-apply'),
              focusNode: trap.node('accept'),
              onPressed:
                  checked ? () => Navigator.of(dialogContext).pop(true) : null,
              child: Text(_L10n.personDetailDeleteApply),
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
    if (confirmed != true || !mounted) return;
    final Map<String, Object?>? res = await _mutate('person_delete',
        <String, Object?>{'id': widget.personId}, kPeopleSourcesScope);
    if (res != null && mounted) Navigator.of(context).pop(true);
  }

  /// Назначение лица: «Это <человек>» (face_assign под mark), «Новый человек»
  /// (person_split одного лица в безымянного, sources), «Объединить с…»
  /// (person_merge текущего человека с выбранным, sources) и отвязка
  /// (face_unassign под mark).
  Future<void> _assignFace(Map<String, Object?> face) async {
    final Object? rawFaceId = face['id'];
    if (rawFaceId is! num) return;
    final int faceId = rawFaceId.toInt();
    final List<Map<String, Object?>> people = await _loadPeople();
    if (!mounted) return;
    int? selected;
    String query = '';
    await showDialog<void>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          final String needle = query.trim().toLowerCase();
          final List<Map<String, Object?>> filtered = <Map<String, Object?>>[
            for (final Map<String, Object?> person in people)
              if (needle.isEmpty ||
                  _nameOf(person).toLowerCase().contains(needle))
                person,
          ];
          return DialogScaffold(
            title: _L10n.personDetailAssignTitle,
            exitName: 'close',
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              TextField(
                key: const ValueKey<String>('face-assign-search'),
                onChanged: (String value) =>
                    setDialogState(() => query = value),
                decoration: InputDecoration(hintText: _L10n.peopleViewPersonSearch),
              ),
              if (people.isEmpty)
                Text(_L10n.personDetailNoPeople,
                    style: Theme.of(context).textTheme.bodySmall),
              for (final Map<String, Object?> person in filtered)
                ListTile(
                  key: ValueKey<String>('face-assign-row-${person['id']}'),
                  selected: selected == _idOf(person),
                  onTap: () =>
                      setDialogState(() => selected = _idOf(person)),
                  contentPadding: EdgeInsets.zero,
                  title: Text(_nameOf(person)),
                  trailing: TextButton(
                    key: ValueKey<String>('face-assign-to-${person['id']}'),
                    onPressed: () async {
                      final Map<String, Object?>? res = await _mutate(
                          'face_assign',
                          <String, Object?>{
                            'face_id': faceId,
                            'person_id': person['id'],
                          },
                          kPeopleMarkScope);
                      if (res != null && dialogContext.mounted) {
                        Navigator.of(dialogContext).pop();
                      }
                    },
                    child: Text('${_L10n.personDetailThisIs}${_nameOf(person)}'),
                  ),
                ),
            ],
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              TextButton(
                key: const ValueKey<String>('face-assign-new'),
                onPressed: () async {
                  final Map<String, Object?>? res = await _mutate(
                      'person_split',
                      <String, Object?>{
                        'id': widget.personId,
                        'face_ids': <int>[faceId],
                      },
                      kPeopleSourcesScope);
                  if (res != null && dialogContext.mounted) {
                    Navigator.of(dialogContext).pop();
                  }
                },
                child: Text(_L10n.personDetailNew),
              ),
              TextButton(
                key: const ValueKey<String>('face-unassign'),
                onPressed: () async {
                  final Map<String, Object?>? res = await _mutate(
                      'face_unassign',
                      <String, Object?>{'face_id': faceId},
                      kPeopleMarkScope);
                  if (res != null && dialogContext.mounted) {
                    Navigator.of(dialogContext).pop();
                  }
                },
                child: Text(_L10n.personDetailUnassign),
              ),
              FilledButton(
                key: const ValueKey<String>('face-assign-merge'),
                onPressed: selected == null
                    ? null
                    : () async {
                        final Map<String, Object?>? res = await _mutate(
                            'person_merge',
                            <String, Object?>{
                              'source': widget.personId,
                              'target': selected,
                            },
                            kPeopleSourcesScope);
                        if (res != null && dialogContext.mounted) {
                          Navigator.of(dialogContext).pop();
                          if (mounted) Navigator.of(context).pop(true);
                        }
                      },
                child: Text(_L10n.personDetailMergeWith),
              ),
            ],
          );
        },
      ),
    );
    if (mounted) await _load();
  }

  /// Диалог выбора человека: поиск + радиовыбор; «Применить» disabled без
  /// выбора, вход ведёт на «Отмена» (§3.8). Возвращает id цели или null.
  Future<int?> _pickPerson({
    required String title,
    required String hint,
    required List<Map<String, Object?>> people,
    required int excludeId,
    required String keyPrefix,
    required String applyLabel,
  }) {
    int? selected;
    String query = '';
    return showDialog<int>(
      context: context,
      barrierColor: veilColor(themeIdOf(context)),
      builder: (BuildContext dialogContext) => StatefulBuilder(
        builder: (BuildContext context, StateSetter setDialogState) {
          final String needle = query.trim().toLowerCase();
          final List<Map<String, Object?>> filtered = <Map<String, Object?>>[
            for (final Map<String, Object?> person in people)
              if ((person['id'] is num
                      ? (person['id']! as num).toInt()
                      : 0) !=
                  excludeId)
                if (needle.isEmpty ||
                    _nameOf(person).toLowerCase().contains(needle))
                  person,
          ];
          return DialogScaffold(
            title: title,
            exitName: 'decline',
            showExitIcon: false,
            body: (BuildContext context, DialogTrap trap) => <Widget>[
              Text(hint, style: Theme.of(context).textTheme.bodyMedium),
              TextField(
                key: ValueKey<String>('$keyPrefix-search'),
                onChanged: (String value) =>
                    setDialogState(() => query = value),
                decoration: InputDecoration(hintText: _L10n.peopleViewPersonSearch),
              ),
              for (final Map<String, Object?> person in filtered)
                ListTile(
                  key: ValueKey<String>('$keyPrefix-target-${person['id']}'),
                  selected: selected == _idOf(person),
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(selected == _idOf(person)
                      ? Icons.radio_button_checked
                      : Icons.radio_button_unchecked),
                  onTap: () =>
                      setDialogState(() => selected = _idOf(person)),
                  title: Text(_nameOf(person)),
                ),
            ],
            actions: (BuildContext context, DialogTrap trap) => <Widget>[
              FilledButton(
                key: ValueKey<String>('$keyPrefix-apply'),
                focusNode: trap.node('accept'),
                onPressed: selected == null
                    ? null
                    : () => Navigator.of(dialogContext).pop(selected),
                child: Text(applyLabel),
              ),
              OutlinedButton(
                focusNode: trap.node('decline'),
                onPressed: () => Navigator.of(dialogContext).pop(),
                child: Text(_L10n.btnStop),
              ),
            ],
          );
        },
      ),
    );
  }

  int _idOf(Map<String, Object?> row) =>
      row['id'] is num ? (row['id']! as num).toInt() : 0;

  String _nameOf(Map<String, Object?> person) {
    final String name = '${person['name'] ?? ''}'.trim();
    return name.isEmpty ? _L10n.peopleViewPeopleUnnamed : name;
  }

  // -- вид --------------------------------------------------------------------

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

  Widget _placeholder(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return ColoredBox(
      color: theme.colorScheme.surfaceContainerHighest,
      child: Center(
        child: Icon(
          _adult && !_coverAllowed
              ? Icons.visibility_off_outlined
              : Icons.face_outlined,
          size: kMetrics.s7,
          color: theme.colorScheme.onSurfaceVariant,
        ),
      ),
    );
  }

  Widget _coverImage(BuildContext context, {required int? faceId}) {
    if (!_coverAllowed) return _placeholder(context);
    final Uint8List? bytes = faceId == null
        ? null
        : decodeDataUriBytes(_covers[faceId]);
    if (bytes == null) return _placeholder(context);
    return Image.memory(bytes, fit: BoxFit.cover, gaplessPlayback: true);
  }

  int? get _coverFaceId {
    final Object? cover = _person?['cover_face_id'];
    if (cover is num) return cover.toInt();
    for (final Map<String, Object?> face in _faces) {
      if (face['id'] is num) return (face['id']! as num).toInt();
    }
    return null;
  }

  Widget _bigCover(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(kMetrics.r3),
      child: AspectRatio(
        aspectRatio: 16 / 9,
        child: Stack(
          fit: StackFit.expand,
          children: <Widget>[
            _coverImage(context, faceId: _coverFaceId),
            if (_adult)
              Positioned(
                left: kMetrics.s2,
                top: kMetrics.s2,
                child: _badge(context, kPeopleAdultBadge),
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
          horizontal: kMetrics.s2, vertical: kMetrics.s1),
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        borderRadius: BorderRadius.circular(kMetrics.rFull),
      ),
      child: Text(text, style: theme.textTheme.labelSmall),
    );
  }

  Widget _faceTile(BuildContext context, Map<String, Object?> face) {
    final Object? rawId = face['id'];
    final int id = rawId is num ? rawId.toInt() : 0;
    final Uint8List? bytes =
        _coverAllowed ? decodeDataUriBytes(_covers[id]) : null;
    final bool human = face['assigned_by'] == 'human';
    return Tooltip(
      message: human
          ? _L10n.personDetailFaceHuman
          : face['has_crop'] == false
              ? _L10n.personDetailFaceNoCrop
              : '${_L10n.personDetailFacePrefix}$id',
      child: InkWell(
        key: ValueKey<String>('face-$id'),
        borderRadius: BorderRadius.circular(kMetrics.r2),
        onTap: () => _assignFace(face),
        child: SizedBox(
          width: kMetrics.s8 * 2,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              AspectRatio(
                aspectRatio: 1,
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(kMetrics.r2),
                  child: bytes == null
                      ? _placeholder(context)
                      : Image.memory(bytes,
                          fit: BoxFit.cover, gaplessPlayback: true),
                ),
              ),
              Text('${_L10n.personDetailFacePrefix}$id',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.labelSmall),
            ],
          ),
        ),
      ),
    );
  }

  Widget _facesSection(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text('${_L10n.personDetailFaces} (${_faces.length})',
            style: theme.textTheme.titleMedium),
        SizedBox(height: kMetrics.s2),
        if (_faces.isEmpty)
          _note(context, _L10n.personDetailNoFaces)
        else
          Wrap(
            spacing: kMetrics.s3,
            runSpacing: kMetrics.s3,
            children: <Widget>[
              for (final Map<String, Object?> face in _faces)
                _faceTile(context, face),
            ],
          ),
      ],
    );
  }

  /// Видео/фото человека: уникальные id с числом лиц; название - из
  /// прочитанной карточки get_video, иначе честно «название не прочитано».
  Widget _videosSection(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<int, int> counts = <int, int>{};
    for (final Map<String, Object?> face in _faces) {
      final Object? videoId = face['video_id'];
      if (videoId is num) {
        counts[videoId.toInt()] = (counts[videoId.toInt()] ?? 0) + 1;
      }
    }
    final List<int> ids = counts.keys.toList()..sort();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text('${_L10n.personDetailVideos} (${ids.length})',
            style: theme.textTheme.titleMedium),
        SizedBox(height: kMetrics.s2),
        if (ids.isEmpty) _note(context, _L10n.personDetailNoFaces),
        for (final int id in ids)
          Builder(builder: (BuildContext context) {
            final Map<String, Object?>? detail = _videos[id];
            final Object? title = detail?['title'];
            final String kind = '${detail?['media_kind'] ?? ''}';
            final String label = kind == 'image'
                ? _L10n.peopleViewPeopleMediaPhoto
                : kind == 'audio'
                    ? _L10n.watchAudio
                    : _L10n.peopleViewPeopleMediaVideo;
            return ListTile(
              key: ValueKey<String>('person-video-$id'),
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                  kind == 'image' ? Icons.image_outlined : Icons.videocam_outlined,
                  color: theme.colorScheme.onSurfaceVariant),
              title: Text(title is String && title.isNotEmpty
                  ? title
                  : '$label $id · ${_L10n.personDetailVideoUnknown}'),
              subtitle: Text('$label · ${_L10n.peopleViewPeopleFacesPrefix}${counts[id]}'),
            );
          }),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final ThemeData theme = Theme.of(context);
    final Map<String, Object?> person =
        _person ?? const <String, Object?>{};
    final bool hidden = person['hidden'] == true;
    return Scaffold(
      appBar: AppBar(title: Text(_L10n.personDetailTitle)),
      // Не ListView: карточка короткая, и все её строки (лица, видео) должны
      // быть построены сразу - ленивый список прятал бы нижние секции от AT
      // и от тестов до прокрутки.
      body: SingleChildScrollView(
        padding: EdgeInsets.all(kMetrics.s5),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
          if (_person == null)
            _note(context, _L10n.personDetailUnread)
          else ...<Widget>[
            _bigCover(context),
            SizedBox(height: kMetrics.s3),
            Text(_displayName,
                key: const ValueKey<String>('person-name'),
                style: theme.textTheme.headlineSmall),
            SizedBox(height: kMetrics.s2),
            Wrap(
              spacing: kMetrics.gapCta,
              runSpacing: kMetrics.s2,
              children: <Widget>[
                OutlinedButton(
                  key: const ValueKey<String>('person-rename'),
                  onPressed: _busy ? null : _rename,
                  child: Text(_L10n.personDetailRename),
                ),
                OutlinedButton(
                  key: const ValueKey<String>('person-hide'),
                  onPressed: _busy ? null : _hide,
                  child: Text(hidden ? _L10n.personDetailShow : _L10n.personDetailHide),
                ),
                OutlinedButton(
                  key: const ValueKey<String>('person-merge'),
                  onPressed: _busy ? null : _merge,
                  child: Text(_L10n.personDetailMerge),
                ),
                OutlinedButton(
                  key: const ValueKey<String>('person-split'),
                  onPressed: _busy ? null : _split,
                  child: Text(_L10n.personDetailSplit),
                ),
                TextButton(
                  key: const ValueKey<String>('person-delete'),
                  onPressed: _busy ? null : _delete,
                  child: Text(_L10n.personDetailDelete,
                      style: TextStyle(color: theme.colorScheme.error)),
                ),
              ],
            ),
            if (_notice.isNotEmpty) _note(context, _notice),
            if (_adult && !_coverAllowed) _note(context, _L10n.peopleViewPeopleAdultHidden),
            SizedBox(height: kMetrics.s4),
            _facesSection(context),
            SizedBox(height: kMetrics.s4),
            _videosSection(context),
          ],
          ],
        ),
      ),
    );
  }
}

/// Диалог переименования: контроллер живёт в State и переживает анимацию
/// закрытия маршрута (dispose сразу после showDialog - «controller used after
/// being disposed», факт прогона).
class _RenameDialog extends StatefulWidget {
  const _RenameDialog({required this.name});

  final String name;

  @override
  State<_RenameDialog> createState() => _RenameDialogState();
}

class _RenameDialogState extends State<_RenameDialog> {
  late final TextEditingController _controller =
      TextEditingController(text: widget.name);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return DialogScaffold(
      title: _L10n.personDetailRename,
      exitName: 'decline',
      showExitIcon: false,
      body: (BuildContext context, DialogTrap trap) => <Widget>[
        TextField(
          key: const ValueKey<String>('person-rename-field'),
          controller: _controller,
          decoration: InputDecoration(labelText: _L10n.personDetailNameLabel),
        ),
      ],
      actions: (BuildContext context, DialogTrap trap) => <Widget>[
        FilledButton(
          key: const ValueKey<String>('person-rename-apply'),
          focusNode: trap.node('accept'),
          onPressed: () =>
              Navigator.of(context).pop(_controller.text.trim()),
          child: Text(_L10n.personDetailSave),
        ),
        OutlinedButton(
          focusNode: trap.node('decline'),
          onPressed: () => Navigator.of(context).pop(),
          child: Text(_L10n.btnStop),
        ),
      ],
    );
  }
}
