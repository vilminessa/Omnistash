// SPDX-License-Identifier: MIT

#ifndef FLUTTER_PLUGIN_CHOREIA_MEDIA_SESSION_H_
#define FLUTTER_PLUGIN_CHOREIA_MEDIA_SESSION_H_

#include <windows.h>

#include <cstdint>
#include <functional>
#include <memory>
#include <string>

namespace choreia {

// Windows System Media Transport Controls (SMTC) bridge: the media flyout,
// hardware media keys and lock-screen controls.
//
// SMTC is bound to a top-level window, so Init() takes the final top-level
// HWND. Resolve it lazily, at the moment of the first use: when the plugin
// registers, the Flutter view is not parented to the runner window yet, so
// GetAncestor(GA_ROOT) at registration time would return the wrong window.
//
// ButtonPressed is raised on a background thread. Its handler forwards the
// button as a command string ("play", "pause", "stop", "next", "previous",
// "seekForward", "seekBackward") to |command_callback|; the caller must
// marshal it to the platform thread (the plugin posts it to its message-only
// window).
class MediaSession {
 public:
  using CommandCallback = std::function<void(std::string command)>;

  explicit MediaSession(CommandCallback command_callback);
  ~MediaSession();

  MediaSession(const MediaSession&) = delete;
  MediaSession& operator=(const MediaSession&) = delete;

  bool initialized() const;

  // Creates the SMTC for |top_level_window| and enables the transport
  // buttons. Idempotent; a failed attempt may be retried (the window may not
  // be ready on the first call). Never throws.
  bool Init(HWND top_level_window);

  // Pushes metadata, playback status and timeline (when |duration_ms| > 0).
  // Returns false when SMTC is not initialized or a call failed. Never
  // throws.
  bool Update(const std::string& title, const std::string& artist,
              int64_t duration_ms, int64_t position_ms, bool playing);

  // Revokes the button handler and disables the controls. Idempotent.
  void Shutdown();

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace choreia

#endif  // FLUTTER_PLUGIN_CHOREIA_MEDIA_SESSION_H_
