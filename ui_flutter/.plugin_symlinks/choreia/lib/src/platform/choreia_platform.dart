// SPDX-License-Identifier: MIT

/// Platform seam for Choreia native capabilities.
///
/// The Dart layer talks to the native plugin only through this interface, so
/// additional platforms (Linux, macOS) can be added behind it without changing
/// the public API (PLT-2).
abstract interface class ChoreiaPlatform {
  /// Returns the host platform version string, or `null` if unavailable.
  Future<String?> platformVersion();
}
