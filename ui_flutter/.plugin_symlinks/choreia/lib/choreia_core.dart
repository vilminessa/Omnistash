// SPDX-License-Identifier: MIT

/// Core Choreia API: player contracts, controller and platform seam,
/// without Material.
library;

import 'src/platform/choreia_platform.dart';
import 'src/platform/method_channel_choreia_platform.dart';

export 'src/api/errors.dart';
export 'src/api/events.dart';
export 'src/api/media_source.dart';
export 'src/api/media_track.dart';
export 'src/api/playback_state.dart';
export 'src/api/subtitle_source.dart';
export 'src/controller/choreia_controller.dart';
export 'src/engine/playback_engine.dart';
export 'src/platform/choreia_platform.dart';
export 'src/subtitles/srt_parser.dart';
export 'src/subtitles/subtitle_cue.dart';
export 'src/subtitles/subtitle_parse.dart';
export 'src/subtitles/subtitle_track.dart';
export 'src/subtitles/webvtt_parser.dart';

/// Marker facade of the Choreia package.
class Choreia {
  const Choreia();

  /// Human readable package name.
  static const String name = 'Choreia';
}

/// Creates the platform seam backed by the native plugin channel.
///
/// Returns the [ChoreiaPlatform] interface: the MethodChannel-backed
/// implementation stays internal to the package.
ChoreiaPlatform createChoreiaPlatform() => MethodChannelChoreiaPlatform();
