// SPDX-License-Identifier: MIT

#ifndef FLUTTER_PLUGIN_CHOREIA_PLUGIN_H_
#define FLUTTER_PLUGIN_CHOREIA_PLUGIN_H_

#include <flutter/method_channel.h>
#include <flutter/plugin_registrar_windows.h>

#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>

#include "d3d_texture_spike.h"
#include "media_session.h"
#include "mpv_spike.h"

namespace choreia {

class ChoreiaPlugin : public flutter::Plugin {
 public:
  static void RegisterWithRegistrar(flutter::PluginRegistrarWindows *registrar);

  explicit ChoreiaPlugin(flutter::PluginRegistrarWindows *registrar);

  virtual ~ChoreiaPlugin();

  // Disallow copy and assign.
  ChoreiaPlugin(const ChoreiaPlugin&) = delete;
  ChoreiaPlugin& operator=(const ChoreiaPlugin&) = delete;

  // Called when a method is called on this plugin's channel from Dart.
  void HandleMethodCall(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);

 private:
  void HandleCreateD3dTextureSpike(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleDisposeD3dTextureSpike(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleD3dTextureSpikeStats(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);

  void HandleCreateMpvTexture(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleDisposeMpvTexture(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvOpen(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvSeek(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvSetVolume(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvSetRate(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvSetProperty(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleMpvStats(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleSmtcUpdate(
      const flutter::MethodCall<flutter::EncodableValue> &method_call,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);
  void HandleInitialMediaPath(
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);

  // Called on the mpv event thread; queues events for the platform thread.
  void OnMpvEvent(flutter::EncodableMap event);
  // Called on the SMTC event thread; queues the command as an event so it is
  // delivered to Dart on the platform thread.
  void OnSmtcCommand(std::string command);

  // Top-level HWND of the Flutter view. Resolved lazily, at the moment of the
  // first SMTC use: at registration time the view is not yet parented to the
  // runner window, so GA_ROOT would not reach it.
  HWND ResolveTopLevelWindow();

  // Sends all queued mpv events to Dart; platform thread only.
  void DrainMpvEvents();

  // Creates the message-only window that receives the mpv wake-up from the
  // event thread. Must be called on the platform thread.
  void EnsureMessageWindow();

  static LRESULT CALLBACK MessageWindowProc(HWND hwnd,
                                           UINT message,
                                           WPARAM wparam,
                                           LPARAM lparam);

  flutter::PluginRegistrarWindows *registrar_ = nullptr;
  // Message-only window owned by the plugin; the mpv event thread posts to it
  // and the platform thread's message loop dispatches it to MessageWindowProc.
  HWND message_window_ = nullptr;
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>> channel_;
  std::unique_ptr<D3dTextureSpike> d3d_texture_spike_;
  std::unique_ptr<MpvSpike> mpv_spike_;
  std::unique_ptr<MediaSession> media_session_;

  // Bounded mpv event queue. Property events are coalesced per property name
  // and other events are capped (drop-oldest), so a consumer that never runs
  // cannot grow memory without limit.
  std::mutex event_mutex_;
  std::map<std::string, flutter::EncodableMap> pending_property_events_;
  std::deque<flutter::EncodableMap> pending_events_;
  bool mpv_event_wake_posted_ = false;
};

}  // namespace choreia

#endif  // FLUTTER_PLUGIN_CHOREIA_PLUGIN_H_
