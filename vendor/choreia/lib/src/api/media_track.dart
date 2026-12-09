// SPDX-License-Identifier: MIT

/// Kind of a selectable media track (FR-9).
enum MediaTrackKind { video, audio, subtitle }

/// One selectable track reported by the engine (FR-9).
final class MediaTrack {
  const MediaTrack({
    required this.id,
    required this.kind,
    this.label,
    this.language,
    this.selected = false,
  });

  /// Engine-specific stable identifier.
  final String id;

  /// Track kind: video, audio or subtitle.
  final MediaTrackKind kind;

  /// Human readable label, e.g. `1080p` or `English`.
  final String? label;

  /// BCP-47 language tag, when the engine knows it.
  final String? language;

  /// Whether the track is currently selected.
  final bool selected;

  /// Copy with the selection flag replaced.
  MediaTrack copyWith({bool? selected}) {
    return MediaTrack(
      id: id,
      kind: kind,
      label: label,
      language: language,
      selected: selected ?? this.selected,
    );
  }

  @override
  bool operator ==(Object other) {
    return identical(this, other) ||
        other is MediaTrack &&
            other.id == id &&
            other.kind == kind &&
            other.label == label &&
            other.language == language &&
            other.selected == selected;
  }

  @override
  int get hashCode => Object.hash(id, kind, label, language, selected);

  @override
  String toString() {
    return 'MediaTrack(${kind.name}:$id${selected ? ', selected' : ''})';
  }
}
