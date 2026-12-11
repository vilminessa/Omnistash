// SPDX-License-Identifier: MIT

import '../api/errors.dart';

/// Converts a gateway refusal into the failure the engine reports.
///
/// The gateway already names every refusal with a stable [ChoreiaError.code]
/// (its design taxonomy), and the engine keeps those codes: they are the
/// contract the controller and the UI match on (FR-15, NFR-5). This function
/// pins the [ChoreiaErrorKind] for the codes the engine promises to surface,
/// so a later gateway change cannot silently reclassify them:
///
/// * `pin_mismatch` - network: the TLS peer did not match the pin (IF-4);
/// * `origin_forbidden`, `gateway_token`, `redirect_foreign` - forbidden:
///   the gateway refused to reach the target (IF-6);
/// * `upstream_not_found` - notFound: the upstream answered 404/410;
/// * `upstream_unauthorized`, `upstream_forbidden` - forbidden: the upstream
///   answered 401/403.
///
/// Every other code keeps the gateway's kind, message and retry hint.
ChoreiaError mapGatewayError(ChoreiaError error) {
  final ChoreiaErrorKind kind = switch (error.code) {
    'pin_mismatch' => ChoreiaErrorKind.network,
    'origin_forbidden' ||
    'gateway_token' ||
    'redirect_foreign' => ChoreiaErrorKind.forbidden,
    'upstream_not_found' => ChoreiaErrorKind.notFound,
    'upstream_unauthorized' ||
    'upstream_forbidden' => ChoreiaErrorKind.forbidden,
    _ => error.kind,
  };
  if (kind == error.kind) {
    return error;
  }
  return ChoreiaError(
    kind: kind,
    code: error.code,
    message: error.message,
    retryable: error.retryable,
  );
}
