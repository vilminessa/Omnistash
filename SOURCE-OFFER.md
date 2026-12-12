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
- **Choreia** (MIT): vendored in `vendor/choreia`; the upstream commit and
  the patches are named in `vendor/choreia/VENDOR.md`.
- **libmpv** (LGPL-2.1-or-later), built from mpv commit
  `afd386480c27e8556e9fdef503a9ca82ab754d4f` and FFmpeg 8.1 with
  `-Dgpl=false`: <https://github.com/mpv-player/mpv>, <https://ffmpeg.org>;
  build recipe `tool/build_mpv.md` in the Choreia repository, build record
  `BUILD-INFO.txt` in the libmpv bundle, license texts and copyright in
  `licenses/libmpv/`. The MSYS2 runtime closure is listed in "Window native
  runtime" below.
- **Python packages**: `requirements.txt`; their license texts are in
  `licenses/`.

## Window native runtime (`omnistash_ui.exe`)

The window ships `libmpv-2.dll` and, next to it, the MSYS2 clang64 runtime
closure (26 DLLs) copied by `tools/bundle_window_runtime.py`. Versions and
license texts are in `THIRD_PARTY_NOTICES.md` (section 1b) and
`licenses/manifest.json` (entry `libmpv`). The DLLs are not stored in this
repository. Their versions are the MSYS2 clang64 packages named in the
notices; each row below names the upstream project and the address published
by that package's metadata. The source of a shipped DLL is the upstream
release of the version in the same row.

### libmpv and FFmpeg

- **mpv** `0.42.0-UNKNOWN` (as reported by `BUILD-INFO.txt`), commit
  `afd386480c27e8556e9fdef503a9ca82ab754d4f`:
  <https://github.com/mpv-player/mpv>.
- **FFmpeg 8.1**, LGPL build (`--disable-gpl --disable-nonfree
  --disable-version3`): <https://ffmpeg.org>; release tarball
  <https://ffmpeg.org/releases/ffmpeg-8.1.tar.xz>.
- **Build recipe**: `tool/build_mpv.md` in the Choreia project (available
  on request with the written offer below); the build record is
  `BUILD-INFO.txt` in the libmpv bundle. mpv is configured with
  `-Dgpl=false -Dlibmpv=true -Dcplayer=false -Dd3d11=enabled
  -Dd3d-hwaccel=enabled`; FFmpeg is static and LGPL (no GPL, nonfree or
  version3 code) with D3D11VA/DXVA2 hardware decoding enabled.

### MSYS2 clang64 runtime DLLs

| DLL | Upstream project, version | Upstream source |
|---|---|---|
| `libass-9.dll` | libass 0.17.5 | <https://github.com/libass/libass> |
| `libplacebo-387.dll` | libplacebo 7.387.0 | <https://code.videolan.org/videolan/libplacebo> |
| `libz-1.dll`, `zlib1.dll` | zlib 1.4 | <https://www.zlib.net/> |
| `libiconv-2.dll` | libiconv 1.19.1 | <https://www.gnu.org/software/libiconv/> |
| `liblcms2-2.dll` | lcms2 2.20 | <https://www.littlecms.com/color-engine/> |
| `libjpeg-8.dll` | libjpeg-turbo 3.2.1 | <https://libjpeg-turbo.virtualgl.org/> |
| `libshaderc_shared.dll` | shaderc 2026.5 | <https://github.com/google/shaderc> |
| `libspirv-cross-c-shared.dll` | SPIRV-Cross 1.4.363.0 | <https://github.com/KhronosGroup/SPIRV-Cross/> |
| `libbz2-1.dll` | bzip2 1.0.8 | <https://sourceware.org/bzip2/> |
| `liblzma-5.dll` | xz 5.8.5 (liblzma) | <https://tukaani.org/xz> |
| `libfontconfig-1.dll` | fontconfig 2.18.4 | <https://gitlab.freedesktop.org/fontconfig/fontconfig> |
| `libfreetype-6.dll` | freetype 2.15.0 | <https://www.freetype.org/> |
| `libharfbuzz-0.dll` | harfbuzz 15.2.0 | <https://harfbuzz.github.io/> |
| `libfribidi-0.dll` | fribidi 1.0.18 | <https://github.com/fribidi/fribidi> |
| `libunibreak-7.dll` | libunibreak 7.0 | <https://github.com/adah1972/libunibreak/> |
| `libglib-2.0-0.dll` | glib2 2.90.2 | <https://gitlab.gnome.org/GNOME/glib> |
| `libpcre2-8-0.dll` | pcre2 10.49 | <https://pcre.org/> |
| `libgraphite2.dll` | graphite2 1.3.15 | <https://github.com/silnrsi/graphite> |
| `libexpat-1.dll` | expat 2.11.0 | <https://libexpat.github.io/> |
| `libintl-8.dll` | gettext-runtime 1.0 | <https://www.gnu.org/software/gettext/> |
| `libpng16-16.dll` | libpng 1.6.59 | <https://www.libpng.org/pub/png/libpng.html> |
| `libbrotlidec.dll`, `libbrotlicommon.dll` | brotli 1.2.1 | <https://github.com/google/brotli> |
| `libc++.dll` | libc++ 23.1.7 (LLVM) | <https://libcxx.llvm.org/> |
| `libdovi.dll` | libdovi 3.4.0 (dovi_tool) | <https://github.com/quietvoid/dovi_tool/tree/main/dolby_vision> |

No runtime DLL source is vendored in this repository. The fontconfig address
in the MSYS2 package metadata points to a removed wiki page, so the row above
names the project's source repository instead. If an upstream address stops
working, the project name and version in the same row identify the source to
ask for.

### Written offer for the LGPL components

The LGPL-licensed components in this closure are libmpv/FFmpeg
(LGPL-2.1-or-later), libplacebo, libiconv, fribidi, glib2, graphite2 (we use
its LGPL choice) and gettext-runtime. For them - and for any other runtime
DLL above - Corresponding Source is also available by written request if you
cannot use the public repository or upstream: write to
<vilminessa@gmail.com>, name the release tag and the component (or "window
runtime"), and we will send the source for the exact versions listed in this
document as an archive or on a physical medium, at no charge beyond the cost
of the medium, if any. This written offer follows LGPL-2.1 section 6 and
GPLv3 section 6(b), is valid for at least three years from the date you
received the binary, and the source is kept for at least that period.

The binaries are offered from the same place as this source, at no extra
charge (GPLv3 section 6(d)). If you received a binary without access to the
source, or you need a copy on another medium, contact
<vilminessa@gmail.com>.

Old releases (before the GPL transition) were distributed under PolyForm
Noncommercial 1.0.0; recipients of those copies keep the rights that license
gave them.
