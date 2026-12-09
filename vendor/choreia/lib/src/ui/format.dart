// SPDX-License-Identifier: MIT

/// Formats [value] as `m:ss` or `h:mm:ss` for time captions.
///
/// Negative values are shown as zero: a UI clock never counts below the start.
String formatMediaTime(Duration value) {
  final Duration clamped = value < Duration.zero ? Duration.zero : value;
  final int hours = clamped.inHours;
  final int minutes = clamped.inMinutes.remainder(60);
  final int seconds = clamped.inSeconds.remainder(60);
  final String secondsText = seconds.toString().padLeft(2, '0');
  if (hours > 0) {
    return '$hours:${minutes.toString().padLeft(2, '0')}:$secondsText';
  }
  return '$minutes:$secondsText';
}
