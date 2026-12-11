// SPDX-License-Identifier: MIT

/// Named limits and timeouts of the loopback media gateway (SEC-5).
///
/// Values are the starting constants of the network-layer design
/// (`docs/research/pinning-gateway.md`, section 4.8). They are refined by
/// measurement (NFR-1/NFR-2, TEST-7) and are never inlined at call sites, so
/// a hostile playlist or segment cannot grow memory unboundedly.
abstract final class GatewayLimits {
  /// Largest manifest body buffered for URI rewriting.
  ///
  /// Four concurrent manifests stay below 32 MiB (NFR-2).
  static const int maxManifestBytes = 8 * 1024 * 1024;

  /// Largest number of lines accepted in a manifest.
  static const int maxManifestLines = 200000;

  /// Largest buffered subtitle document (VTT/SRT).
  static const int maxSubtitleBytes = 4 * 1024 * 1024;

  /// Largest media body forwarded per request, counted while streaming
  /// (never buffered): this bounds an endless upstream stream, not large
  /// legitimate files - Omnistash serves whole movies through `/media`, and
  /// a 4K feature can exceed 50 GiB.
  static const int maxSegmentBytes = 64 * 1024 * 1024 * 1024;

  /// Concurrent in-flight requests served by one gateway session.
  static const int maxConcurrentRequests = 4;

  /// Requests waiting for a slot; beyond this the gateway answers 503.
  static const int maxQueuedRequests = 8;

  /// Concurrent upstream connections (`HttpClient.maxConnectionsPerHost`).
  static const int maxUpstreamConnections = 4;

  /// TCP connect timeout (`HttpClient.connectionTimeout`).
  static const Duration connectTimeout = Duration(seconds: 10);

  /// Time allowed for sending the request and receiving response headers.
  static const Duration headersTimeout = Duration(seconds: 20);

  /// Longest pause between two body chunks before the request is aborted.
  static const Duration bodyIdleTimeout = Duration(seconds: 30);

  /// Absolute ceiling for one proxied request.
  static const Duration maxRequestDuration = Duration(minutes: 10);

  /// Largest accepted mirrored URL (path and query) in bytes.
  static const int maxUrlBytes = 8 * 1024;

  /// Largest accepted single header value forwarded from the engine.
  static const int maxHeaderValueBytes = 8 * 1024;

  /// Redirect hops followed for one upstream request.
  static const int maxRedirects = 5;

  /// Idle timeout of the loopback server (shorter than the 120 s default).
  static const Duration serverIdleTimeout = Duration(seconds: 30);

  /// Entropy of the per-session token.
  static const int tokenBytes = 32;
}
