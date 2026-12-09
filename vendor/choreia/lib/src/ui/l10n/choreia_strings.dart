// SPDX-License-Identifier: MIT

import 'dart:ui' show Locale;

/// Keys of every caption the player UI can show.
enum ChoreiaStringKey {
  play,
  pause,
  mute,
  unmute,
  volume,
  fullscreen,
  exitFullscreen,
  retry,
  loading,
  buffering,
  reconnecting,
  completed,
  errorNetwork,
  errorNotFound,
  errorForbidden,
  errorUnsupported,
  errorCorrupt,
  errorInternal,
  subtitles,
  subtitlesOff,
  tracks,
  speed,
  quality,
  live,
  time,
  seek,
  settings,
  close,
  auto,
  audio,
  video,
}

/// Player UI captions in Russian and English (A11Y-5).
///
/// The host passes its language; [ChoreiaStrings.of] picks the dictionary:
/// English for `en`, Russian for everything else - Russian is the base.
/// A caption missing from a dictionary resolves to the Russian caption
/// (never to an empty string) and [fallbackKeys] names it, while
/// [ChoreiaStringsDictionary.fallback] names the dictionary it came from.
abstract class ChoreiaStrings {
  const ChoreiaStrings();

  /// Russian dictionary, the base every other dictionary falls back to.
  static const ChoreiaStrings ru = ChoreiaStringsRu();

  /// English dictionary.
  static const ChoreiaStrings en = ChoreiaStringsEn();

  /// Dictionary for the host [locale]: `en` for English, Russian otherwise.
  static ChoreiaStrings of(Locale? locale) =>
      locale?.languageCode.toLowerCase() == 'en' ? en : ru;

  /// Language of this dictionary.
  Locale get locale;

  /// Caption for [key]; never empty.
  String resolve(ChoreiaStringKey key);

  /// Keys not translated here and served by a fallback dictionary.
  Set<ChoreiaStringKey> get fallbackKeys;

  String get play => resolve(ChoreiaStringKey.play);
  String get pause => resolve(ChoreiaStringKey.pause);
  String get mute => resolve(ChoreiaStringKey.mute);
  String get unmute => resolve(ChoreiaStringKey.unmute);
  String get volume => resolve(ChoreiaStringKey.volume);
  String get fullscreen => resolve(ChoreiaStringKey.fullscreen);
  String get exitFullscreen => resolve(ChoreiaStringKey.exitFullscreen);
  String get retry => resolve(ChoreiaStringKey.retry);
  String get loading => resolve(ChoreiaStringKey.loading);
  String get buffering => resolve(ChoreiaStringKey.buffering);
  String get reconnecting => resolve(ChoreiaStringKey.reconnecting);
  String get completed => resolve(ChoreiaStringKey.completed);
  String get errorNetwork => resolve(ChoreiaStringKey.errorNetwork);
  String get errorNotFound => resolve(ChoreiaStringKey.errorNotFound);
  String get errorForbidden => resolve(ChoreiaStringKey.errorForbidden);
  String get errorUnsupported => resolve(ChoreiaStringKey.errorUnsupported);
  String get errorCorrupt => resolve(ChoreiaStringKey.errorCorrupt);
  String get errorInternal => resolve(ChoreiaStringKey.errorInternal);
  String get subtitles => resolve(ChoreiaStringKey.subtitles);
  String get subtitlesOff => resolve(ChoreiaStringKey.subtitlesOff);
  String get tracks => resolve(ChoreiaStringKey.tracks);
  String get speed => resolve(ChoreiaStringKey.speed);
  String get quality => resolve(ChoreiaStringKey.quality);
  String get live => resolve(ChoreiaStringKey.live);
  String get time => resolve(ChoreiaStringKey.time);
  String get seek => resolve(ChoreiaStringKey.seek);
  String get settings => resolve(ChoreiaStringKey.settings);
  String get close => resolve(ChoreiaStringKey.close);
  String get auto => resolve(ChoreiaStringKey.auto);
  String get audio => resolve(ChoreiaStringKey.audio);
  String get video => resolve(ChoreiaStringKey.video);
}

/// Map-backed dictionary shared by [ChoreiaStringsRu] and [ChoreiaStringsEn].
///
/// Subclasses provide [translations]; a key missing there resolves through
/// [fallback] - Russian for English - and, as the very last resort, through
/// the key name: never to an empty string (A11Y-5).
abstract class ChoreiaStringsDictionary extends ChoreiaStrings {
  const ChoreiaStringsDictionary();

  /// Captions defined directly by this dictionary.
  Map<ChoreiaStringKey, String> get translations;

  /// Dictionary consulted for keys missing from [translations], if any.
  ChoreiaStrings? get fallback => null;

  @override
  String resolve(ChoreiaStringKey key) {
    final String? caption = translations[key];
    if (caption != null && caption.isNotEmpty) {
      return caption;
    }
    return fallback?.resolve(key) ?? key.name;
  }

  @override
  Set<ChoreiaStringKey> get fallbackKeys {
    final ChoreiaStrings? next = fallback;
    if (next == null) {
      return const <ChoreiaStringKey>{};
    }
    return <ChoreiaStringKey>{
      for (final ChoreiaStringKey key in ChoreiaStringKey.values)
        if (!(translations[key]?.isNotEmpty ?? false)) key,
    };
  }
}

/// Russian dictionary - the base implementation.
class ChoreiaStringsRu extends ChoreiaStringsDictionary {
  const ChoreiaStringsRu();

  static const Map<ChoreiaStringKey, String> _captions =
      <ChoreiaStringKey, String>{
        ChoreiaStringKey.play: 'Воспроизвести',
        ChoreiaStringKey.pause: 'Пауза',
        ChoreiaStringKey.mute: 'Выключить звук',
        ChoreiaStringKey.unmute: 'Включить звук',
        ChoreiaStringKey.volume: 'Громкость',
        ChoreiaStringKey.fullscreen: 'Полный экран',
        ChoreiaStringKey.exitFullscreen: 'Выйти из полноэкранного режима',
        ChoreiaStringKey.retry: 'Повторить',
        ChoreiaStringKey.loading: 'Загрузка…',
        ChoreiaStringKey.buffering: 'Буферизация…',
        ChoreiaStringKey.reconnecting: 'Переподключение…',
        ChoreiaStringKey.completed: 'Воспроизведение завершено',
        ChoreiaStringKey.errorNetwork: 'Нет связи с сервером',
        ChoreiaStringKey.errorNotFound: 'Файл не найден',
        ChoreiaStringKey.errorForbidden: 'Доступ запрещён',
        ChoreiaStringKey.errorUnsupported: 'Формат не поддерживается',
        ChoreiaStringKey.errorCorrupt: 'Поток повреждён',
        ChoreiaStringKey.errorInternal: 'Внутренняя ошибка',
        ChoreiaStringKey.subtitles: 'Субтитры',
        ChoreiaStringKey.subtitlesOff: 'Субтитры выключены',
        ChoreiaStringKey.tracks: 'Дорожки',
        ChoreiaStringKey.speed: 'Скорость',
        ChoreiaStringKey.quality: 'Качество',
        ChoreiaStringKey.live: 'Прямой эфир',
        ChoreiaStringKey.time: 'Время',
        ChoreiaStringKey.seek: 'Перемотка',
        ChoreiaStringKey.settings: 'Настройки',
        ChoreiaStringKey.close: 'Закрыть',
        ChoreiaStringKey.auto: 'Авто',
        ChoreiaStringKey.audio: 'Аудио',
        ChoreiaStringKey.video: 'Видео',
      };

  @override
  Locale get locale => const Locale('ru');

  @override
  Map<ChoreiaStringKey, String> get translations => _captions;
}

/// English dictionary; captions it lacks fall back to Russian (A11Y-5).
class ChoreiaStringsEn extends ChoreiaStringsDictionary {
  const ChoreiaStringsEn();

  static const Map<ChoreiaStringKey, String> _captions =
      <ChoreiaStringKey, String>{
        ChoreiaStringKey.play: 'Play',
        ChoreiaStringKey.pause: 'Pause',
        ChoreiaStringKey.mute: 'Mute',
        ChoreiaStringKey.unmute: 'Unmute',
        ChoreiaStringKey.volume: 'Volume',
        ChoreiaStringKey.fullscreen: 'Fullscreen',
        ChoreiaStringKey.exitFullscreen: 'Exit fullscreen',
        ChoreiaStringKey.retry: 'Retry',
        ChoreiaStringKey.loading: 'Loading…',
        ChoreiaStringKey.buffering: 'Buffering…',
        ChoreiaStringKey.reconnecting: 'Reconnecting…',
        ChoreiaStringKey.completed: 'Playback completed',
        ChoreiaStringKey.errorNetwork: 'Network unavailable',
        ChoreiaStringKey.errorNotFound: 'File not found',
        ChoreiaStringKey.errorForbidden: 'Access denied',
        ChoreiaStringKey.errorUnsupported: 'Unsupported format',
        ChoreiaStringKey.errorCorrupt: 'Corrupted stream',
        ChoreiaStringKey.errorInternal: 'Internal error',
        ChoreiaStringKey.subtitles: 'Subtitles',
        ChoreiaStringKey.subtitlesOff: 'Subtitles off',
        ChoreiaStringKey.tracks: 'Tracks',
        ChoreiaStringKey.speed: 'Speed',
        ChoreiaStringKey.quality: 'Quality',
        ChoreiaStringKey.live: 'Live',
        ChoreiaStringKey.time: 'Time',
        ChoreiaStringKey.seek: 'Seek',
        ChoreiaStringKey.settings: 'Settings',
        ChoreiaStringKey.close: 'Close',
        ChoreiaStringKey.auto: 'Auto',
        ChoreiaStringKey.audio: 'Audio',
        ChoreiaStringKey.video: 'Video',
      };

  @override
  Locale get locale => const Locale('en');

  @override
  Map<ChoreiaStringKey, String> get translations => _captions;

  @override
  ChoreiaStrings? get fallback => ChoreiaStrings.ru;
}
