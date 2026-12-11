# Omnistash Corresponding Source

Omnistash is distributed under GPL-3.0-or-later. The Corresponding Source for
every released binary is the source tree at the release tag in the public
repository:

- Repository: <https://github.com/vilminessa/Omnistash>
- Source for a release: the release tag in that repository (the tag is named
  in the release notes; the same release page carries the binaries)

That source tree includes the build scripts (`Omnistash.spec`, `tools/`,
`installer/`, `ui_flutter/`, `gateway/`), the dependency manifests
(`requirements.txt`, `ui_flutter/pubspec.lock`, `licenses/manifest.json`) and
the legal texts (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`).

Third-party components and their source locations are listed in
`THIRD_PARTY_NOTICES.md`; versions and license texts are mapped in
`licenses/manifest.json` (a license-text map, not a full SBOM). A SPDX-like
component inventory is built by `tools/build_source_manifest.py`
(`release_pack/SOURCE-MANIFEST.json`) from that map, `requirements.txt`,
`ui_flutter/pubspec.lock` and `version.py`.

Components whose source lives outside this repository:

- **Flutter SDK / engine / Dart** (BSD-3-Clause and other permissive
  licenses): <https://github.com/flutter/flutter>, version pinned in
  `tools/flutter_pin.json`.
- **Choreia** (MIT): <https://github.com/vilminessa/Choreia>, version and
  commit pinned in `ui_flutter/choreia_pin.json` (local development uses a
  sibling working tree; a release is built from the pinned commit).
- **libmpv** (LGPL-2.1-or-later), built from mpv commit
  `afd386480c27e8556e9fdef503a9ca82ab754d4f` and FFmpeg 8.1 with
  `-Dgpl=false`: build recipe `tool/build_mpv.md` in the Choreia repository,
  build record `BUILD-INFO.txt` in the libmpv bundle, license texts and
  copyright in `licenses/libmpv/`.
- **Python packages**: `requirements.txt`; their license texts are in
  `licenses/`.

The binaries are offered from the same place as this source, at no extra
charge (GPLv3 section 6(d)). If you received a binary without access to the
source, or you need a copy on another medium, contact
<vilminessa@gmail.com>.

Old releases (before the GPL transition) were distributed under PolyForm
Noncommercial 1.0.0; recipients of those copies keep the rights that license
gave them.
