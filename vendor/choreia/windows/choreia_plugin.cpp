// SPDX-License-Identifier: MIT

#include "choreia_plugin.h"

// This must be included before many other Windows headers.
#include <windows.h>
// CommandLineToArgvW for initialMediaPath.
#include <shellapi.h>

// For getPlatformVersion; remove unless needed for your plugin implementation.
#include <VersionHelpers.h>

#include <flutter/method_channel.h>
#include <flutter/plugin_registrar_windows.h>
#include <flutter/standard_method_codec.h>

#include <memory>
#include <cstdio>
#include <sstream>
#include <string>
#include <utility>

namespace choreia {

namespace {

// Custom window message used to marshal mpv events onto the platform thread.
constexpr UINT kMpvEventMessage = WM_APP + 0x41;

// Upper bound for queued non-property mpv events (drop-oldest).
constexpr size_t kMaxPendingEvents = 64;

const std::string* GetStringArgument(const flutter::EncodableValue* arguments,
                                     const char* key) {
  if (arguments == nullptr) {
    return nullptr;
  }
  const auto* map = std::get_if<flutter::EncodableMap>(arguments);
  if (map == nullptr) {
    return nullptr;
  }
  const auto iterator = map->find(flutter::EncodableValue(key));
  if (iterator == map->end()) {
    return nullptr;
  }
  return std::get_if<std::string>(&iterator->second);
}

double GetDoubleArgument(const flutter::EncodableValue* arguments,
                         const char* key,
                         double fallback) {
  if (arguments == nullptr) {
    return fallback;
  }
  const auto* map = std::get_if<flutter::EncodableMap>(arguments);
  if (map == nullptr) {
    return fallback;
  }
  const auto iterator = map->find(flutter::EncodableValue(key));
  if (iterator == map->end()) {
    return fallback;
  }
  if (const double* value = std::get_if<double>(&iterator->second)) {
    return *value;
  }
  if (const int32_t* value = std::get_if<int32_t>(&iterator->second)) {
    return static_cast<double>(*value);
  }
  if (const int64_t* value = std::get_if<int64_t>(&iterator->second)) {
    return static_cast<double>(*value);
  }
  return fallback;
}

bool GetBoolArgument(const flutter::EncodableValue* arguments,
                     const char* key,
                     bool fallback) {
  if (arguments == nullptr) {
    return fallback;
  }
  const auto* map = std::get_if<flutter::EncodableMap>(arguments);
  if (map == nullptr) {
    return fallback;
  }
  const auto iterator = map->find(flutter::EncodableValue(key));
  if (iterator == map->end()) {
    return fallback;
  }
  if (const bool* value = std::get_if<bool>(&iterator->second)) {
    return *value;
  }
  if (const int32_t* value = std::get_if<int32_t>(&iterator->second)) {
    return *value != 0;
  }
  return fallback;
}

// UTF-8 copy of a UTF-16 string; empty on conversion failure.
std::string Utf8FromWide(const wchar_t* wide) {
  if (wide == nullptr) {
    return std::string();
  }
  const int size = ::WideCharToMultiByte(CP_UTF8, 0, wide, -1, nullptr, 0,
                                        nullptr, nullptr);
  if (size <= 1) {
    return std::string();
  }
  std::string utf8(static_cast<size_t>(size), '\0');
  ::WideCharToMultiByte(CP_UTF8, 0, wide, -1, utf8.data(), size, nullptr,
                       nullptr);
  utf8.resize(static_cast<size_t>(size - 1));
  return utf8;
}

}  // namespace

// static
void ChoreiaPlugin::RegisterWithRegistrar(
    flutter::PluginRegistrarWindows *registrar) {
  auto plugin = std::make_unique<ChoreiaPlugin>(registrar);

  plugin->channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          registrar->messenger(), "choreia",
          &flutter::StandardMethodCodec::GetInstance());

  ChoreiaPlugin* plugin_pointer = plugin.get();
  plugin->channel_->SetMethodCallHandler(
      [plugin_pointer](const auto &call, auto result) {
        plugin_pointer->HandleMethodCall(call, std::move(result));
      });

  registrar->AddPlugin(std::move(plugin));
}

ChoreiaPlugin::ChoreiaPlugin(flutter::PluginRegistrarWindows *registrar)
    : registrar_(registrar) {}

ChoreiaPlugin::~ChoreiaPlugin() {
  // Revokes the SMTC button handler before the channel and the message window
  // go away: a queued button command must not outlive them.
  media_session_.reset();

  // Releases the mpv instance (joins its threads) and the spike texture.
  mpv_spike_.reset();
  d3d_texture_spike_.reset();

  // No producer is left; drop whatever the platform thread never consumed.
  {
    std::lock_guard<std::mutex> lock(event_mutex_);
    pending_property_events_.clear();
    pending_events_.clear();
    mpv_event_wake_posted_ = false;
  }
  if (message_window_ != nullptr) {
    ::DestroyWindow(message_window_);
    message_window_ = nullptr;
  }
  channel_.reset();
}

void ChoreiaPlugin::EnsureMessageWindow() {
  if (message_window_ != nullptr) {
    return;
  }
  HINSTANCE instance = ::GetModuleHandle(nullptr);
  WNDCLASS window_class = {};
  window_class.lpfnWndProc = &ChoreiaPlugin::MessageWindowProc;
  window_class.hInstance = instance;
  window_class.lpszClassName = L"ChoreiaMpvEventWindow";
  ::RegisterClass(&window_class);
  message_window_ = ::CreateWindowEx(
      0, window_class.lpszClassName, L"", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr,
      instance, this);
  if (message_window_ != nullptr) {
    ::SetWindowLongPtr(message_window_, GWLP_USERDATA,
                       reinterpret_cast<LONG_PTR>(this));
  }
  std::fprintf(stderr, "[ChoreiaPlugin] message window %p\n",
               static_cast<void *>(message_window_));
  std::fflush(stderr);
}

// static
LRESULT CALLBACK ChoreiaPlugin::MessageWindowProc(HWND hwnd,
                                                  UINT message,
                                                  WPARAM wparam,
                                                  LPARAM lparam) {
  if (message == kMpvEventMessage) {
    auto *plugin = reinterpret_cast<ChoreiaPlugin *>(
        ::GetWindowLongPtr(hwnd, GWLP_USERDATA));
    if (plugin != nullptr) {
      plugin->DrainMpvEvents();
    }
    return 0;
  }
  return ::DefWindowProc(hwnd, message, wparam, lparam);
}

void ChoreiaPlugin::DrainMpvEvents() {
  std::deque<flutter::EncodableMap> events;
  {
    std::lock_guard<std::mutex> lock(event_mutex_);
    mpv_event_wake_posted_ = false;
    for (auto &entry : pending_property_events_) {
      events.push_back(std::move(entry.second));
    }
    pending_property_events_.clear();
    for (flutter::EncodableMap &event : pending_events_) {
      events.push_back(std::move(event));
    }
    pending_events_.clear();
  }
  if (channel_ == nullptr) {
    return;
  }
  for (flutter::EncodableMap &event : events) {
    const auto type = event.find(flutter::EncodableValue("type"));
    const std::string *type_name =
        type == event.end() ? nullptr : std::get_if<std::string>(&type->second);
    if (type_name != nullptr && *type_name == "smtc-command") {
      // SMTC buttons are delivered to Dart as their own method call, not as
      // an mpv event.
      const auto command = event.find(flutter::EncodableValue("command"));
      if (command == event.end()) {
        continue;
      }
      flutter::EncodableMap payload;
      payload[flutter::EncodableValue("command")] = command->second;
      channel_->InvokeMethod(
          "smtcCommand",
          std::make_unique<flutter::EncodableValue>(std::move(payload)));
      continue;
    }
    channel_->InvokeMethod(
        "mpvEvent",
        std::make_unique<flutter::EncodableValue>(std::move(event)));
  }
}

void ChoreiaPlugin::HandleMethodCall(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const std::string &method = method_call.method_name();
  if (method == "getPlatformVersion") {
    std::ostringstream version_stream;
    version_stream << "Windows ";
    if (IsWindows10OrGreater()) {
      version_stream << "10+";
    } else if (IsWindows8OrGreater()) {
      version_stream << "8";
    } else if (IsWindows7OrGreater()) {
      version_stream << "7";
    }
    result->Success(flutter::EncodableValue(version_stream.str()));
  } else if (method == "createD3dTextureSpike") {
    HandleCreateD3dTextureSpike(std::move(result));
  } else if (method == "disposeD3dTextureSpike") {
    HandleDisposeD3dTextureSpike(std::move(result));
  } else if (method == "getD3dTextureSpikeStats") {
    HandleD3dTextureSpikeStats(std::move(result));
  } else if (method == "createMpvTexture") {
    HandleCreateMpvTexture(std::move(result));
  } else if (method == "disposeMpvTexture") {
    HandleDisposeMpvTexture(std::move(result));
  } else if (method == "mpvOpen") {
    HandleMpvOpen(method_call, std::move(result));
  } else if (method == "mpvSeek") {
    HandleMpvSeek(method_call, std::move(result));
  } else if (method == "mpvSetVolume") {
    HandleMpvSetVolume(method_call, std::move(result));
  } else if (method == "mpvSetRate") {
    HandleMpvSetRate(method_call, std::move(result));
  } else if (method == "mpvSetProperty") {
    HandleMpvSetProperty(method_call, std::move(result));
  } else if (method == "getMpvStats") {
    HandleMpvStats(std::move(result));
  } else if (method == "smtcUpdate") {
    HandleSmtcUpdate(method_call, std::move(result));
  } else if (method == "initialMediaPath") {
    HandleInitialMediaPath(std::move(result));
  } else if (method == "mpvPlay") {
    result->Success(
        flutter::EncodableValue(mpv_spike_ != nullptr && mpv_spike_->Play()));
  } else if (method == "mpvPause") {
    result->Success(
        flutter::EncodableValue(mpv_spike_ != nullptr && mpv_spike_->Pause()));
  } else {
    result->NotImplemented();
  }
}

void ChoreiaPlugin::HandleCreateD3dTextureSpike(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  // Only one spike texture at a time: a stale one is disposed first.
  d3d_texture_spike_.reset();

  if (registrar_ == nullptr || registrar_->texture_registrar() == nullptr) {
    result->Success(flutter::EncodableValue());
    return;
  }

  Microsoft::WRL::ComPtr<IDXGIAdapter> adapter;
  registrar_->GetGraphicsAdapter(adapter.GetAddressOf());

  d3d_texture_spike_ =
      D3dTextureSpike::Create(registrar_->texture_registrar(), adapter.Get());
  if (d3d_texture_spike_ == nullptr || d3d_texture_spike_->texture_id() < 0) {
    d3d_texture_spike_.reset();
    result->Success(flutter::EncodableValue());
    return;
  }

  result->Success(flutter::EncodableValue(d3d_texture_spike_->texture_id()));
}

void ChoreiaPlugin::HandleDisposeD3dTextureSpike(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  d3d_texture_spike_.reset();
  result->Success();
}

void ChoreiaPlugin::HandleD3dTextureSpikeStats(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  if (d3d_texture_spike_ == nullptr) {
    result->Success(flutter::EncodableValue());
    return;
  }
  flutter::EncodableMap stats;
  stats[flutter::EncodableValue("renderedFrames")] = flutter::EncodableValue(
      d3d_texture_spike_->rendered_frames());
  stats[flutter::EncodableValue("copiedFrames")] = flutter::EncodableValue(
      d3d_texture_spike_->copied_frames());
  result->Success(flutter::EncodableValue(stats));
}

void ChoreiaPlugin::HandleCreateMpvTexture(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  mpv_spike_.reset();

  // The event thread posts its wake-up to this window, so it must exist
  // before mpv starts. HandleCreateMpvTexture runs on the platform thread.
  EnsureMessageWindow();

  if (registrar_ == nullptr || registrar_->texture_registrar() == nullptr) {
    result->Success(flutter::EncodableValue());
    return;
  }

  Microsoft::WRL::ComPtr<IDXGIAdapter> adapter;
  registrar_->GetGraphicsAdapter(adapter.GetAddressOf());

  mpv_spike_ = MpvSpike::Create(
      registrar_->texture_registrar(),
      [this](flutter::EncodableMap event) { OnMpvEvent(std::move(event)); },
      adapter.Get());
  if (mpv_spike_ == nullptr || mpv_spike_->texture_id() < 0) {
    mpv_spike_.reset();
    result->Success(flutter::EncodableValue());
    return;
  }

  result->Success(flutter::EncodableValue(mpv_spike_->texture_id()));
}

void ChoreiaPlugin::HandleDisposeMpvTexture(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  mpv_spike_.reset();
  result->Success();
}

void ChoreiaPlugin::HandleMpvOpen(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const std::string* path =
      GetStringArgument(method_call.arguments(), "path");
  if (mpv_spike_ == nullptr || path == nullptr) {
    result->Success(flutter::EncodableValue(false));
    return;
  }
  const double start =
      GetDoubleArgument(method_call.arguments(), "start", -1.0);
  // The gateway token travels as an HTTP header from the engine to the
  // loopback gateway (IF-6, SEC-3): mpv must send it on every request,
  // playlist and segment alike.
  const auto *arguments =
      std::get_if<flutter::EncodableMap>(method_call.arguments());
  if (arguments != nullptr) {
    const auto headers = arguments->find(flutter::EncodableValue("headers"));
    if (headers != arguments->end()) {
      const auto *fields =
          std::get_if<flutter::EncodableMap>(&headers->second);
      if (fields != nullptr) {
        std::string joined;
        for (const auto &field : *fields) {
          const auto *name = std::get_if<std::string>(&field.first);
          const auto *value = std::get_if<std::string>(&field.second);
          if (name == nullptr || value == nullptr) {
            continue;
          }
          if (!joined.empty()) {
            joined += ",";
          }
          joined += *name + ": " + *value;
        }
        if (!joined.empty()) {
          mpv_spike_->SetPropertyString("http-header-fields", joined);
        }
      }
    }
  }
  result->Success(flutter::EncodableValue(mpv_spike_->LoadFile(*path, start)));
}

void ChoreiaPlugin::HandleMpvSeek(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const double position =
      GetDoubleArgument(method_call.arguments(), "position", -1.0);
  if (mpv_spike_ == nullptr || position < 0.0) {
    result->Success(flutter::EncodableValue(false));
    return;
  }
  result->Success(
      flutter::EncodableValue(mpv_spike_->Seek(position)));
}

void ChoreiaPlugin::HandleMpvSetVolume(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const double volume =
      GetDoubleArgument(method_call.arguments(), "volume", -1.0);
  if (mpv_spike_ == nullptr || volume < 0.0) {
    result->Success(flutter::EncodableValue(false));
    return;
  }
  result->Success(
      flutter::EncodableValue(mpv_spike_->SetVolume(volume)));
}

void ChoreiaPlugin::HandleMpvSetRate(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const double rate = GetDoubleArgument(method_call.arguments(), "rate", -1.0);
  if (mpv_spike_ == nullptr || rate <= 0.0) {
    result->Success(flutter::EncodableValue(false));
    return;
  }
  result->Success(flutter::EncodableValue(mpv_spike_->SetRate(rate)));
}

void ChoreiaPlugin::HandleMpvSetProperty(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const std::string* name =
      GetStringArgument(method_call.arguments(), "name");
  const std::string* value =
      GetStringArgument(method_call.arguments(), "value");
  if (mpv_spike_ == nullptr || name == nullptr || value == nullptr) {
    result->Success(flutter::EncodableValue(false));
    return;
  }
  result->Success(flutter::EncodableValue(
      mpv_spike_->SetPropertyString(*name, *value)));
}

void ChoreiaPlugin::HandleMpvStats(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  if (mpv_spike_ == nullptr) {
    result->Success(flutter::EncodableValue());
    return;
  }
  flutter::EncodableMap stats;
  stats[flutter::EncodableValue("d3d11RenderApiError")] =
      flutter::EncodableValue(mpv_spike_->d3d11_render_api_error());
  stats[flutter::EncodableValue("renderApi")] =
      flutter::EncodableValue(mpv_spike_->render_api());
  stats[flutter::EncodableValue("hwdecCurrent")] =
      flutter::EncodableValue(mpv_spike_->HwdecCurrent());
  stats[flutter::EncodableValue("width")] =
      flutter::EncodableValue(mpv_spike_->Width());
  stats[flutter::EncodableValue("height")] =
      flutter::EncodableValue(mpv_spike_->Height());
  stats[flutter::EncodableValue("fps")] =
      flutter::EncodableValue(mpv_spike_->Fps());
  stats[flutter::EncodableValue("droppedFrames")] =
      flutter::EncodableValue(mpv_spike_->DroppedFrames());
  stats[flutter::EncodableValue("duration")] =
      flutter::EncodableValue(mpv_spike_->Duration());
  stats[flutter::EncodableValue("position")] =
      flutter::EncodableValue(mpv_spike_->Position());
  stats[flutter::EncodableValue("renderedFrames")] =
      flutter::EncodableValue(mpv_spike_->rendered_frames());
  stats[flutter::EncodableValue("presentedFrames")] =
      flutter::EncodableValue(mpv_spike_->presented_frames());
  result->Success(flutter::EncodableValue(stats));
}

void ChoreiaPlugin::HandleSmtcUpdate(
    const flutter::MethodCall<flutter::EncodableValue> &method_call,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  if (media_session_ == nullptr) {
    media_session_ = std::make_unique<MediaSession>(
        [this](std::string command) { OnSmtcCommand(std::move(command)); });
  }
  if (!media_session_->initialized()) {
    // Lazy window resolution: at registration time the Flutter view is not
    // yet parented to the runner window, so GA_ROOT would not reach it.
    EnsureMessageWindow();
    media_session_->Init(ResolveTopLevelWindow());
  }

  const std::string *title =
      GetStringArgument(method_call.arguments(), "title");
  const std::string *artist =
      GetStringArgument(method_call.arguments(), "artist");
  const double duration_ms =
      GetDoubleArgument(method_call.arguments(), "durationMs", 0.0);
  const double position_ms =
      GetDoubleArgument(method_call.arguments(), "positionMs", 0.0);
  const bool playing =
      GetBoolArgument(method_call.arguments(), "playing", false);

  const bool updated = media_session_->Update(
      title == nullptr ? std::string() : *title,
      artist == nullptr ? std::string("Choreia") : *artist,
      static_cast<int64_t>(duration_ms), static_cast<int64_t>(position_ms),
      playing);
  result->Success(flutter::EncodableValue(updated));
}

HWND ChoreiaPlugin::ResolveTopLevelWindow() {
  if (registrar_ == nullptr) {
    return nullptr;
  }
  flutter::FlutterView *view = registrar_->GetView();
  if (view == nullptr) {
    return nullptr;
  }
  HWND native_window = view->GetNativeWindow();
  if (native_window == nullptr) {
    return nullptr;
  }
  return ::GetAncestor(native_window, GA_ROOT);
}

void ChoreiaPlugin::HandleInitialMediaPath(
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  int argc = 0;
  LPWSTR *argv = ::CommandLineToArgvW(::GetCommandLineW(), &argc);
  if (argv == nullptr) {
    result->Success(flutter::EncodableValue());
    return;
  }
  std::optional<std::string> path;
  // argv[0] is the executable; the first argument that names an existing file
  // is the media the host asked us to open (file association or CLI).
  for (int i = 1; i < argc; ++i) {
    const DWORD attributes = ::GetFileAttributesW(argv[i]);
    if (attributes == INVALID_FILE_ATTRIBUTES ||
        (attributes & FILE_ATTRIBUTE_DIRECTORY) != 0) {
      continue;
    }
    std::string utf8 = Utf8FromWide(argv[i]);
    if (!utf8.empty()) {
      path = std::move(utf8);
      break;
    }
  }
  ::LocalFree(argv);
  if (!path.has_value()) {
    result->Success(flutter::EncodableValue());
    return;
  }
  // SEC-3: never log the path itself, only that one was found.
  std::fprintf(stderr,
               "[ChoreiaPlugin] initialMediaPath: found an existing file "
               "argument\n");
  std::fflush(stderr);
  result->Success(flutter::EncodableValue(*path));
}

void ChoreiaPlugin::OnMpvEvent(flutter::EncodableMap event) {
  // Called on the mpv event thread: MethodChannel messages must be sent from
  // the platform thread, so events are queued here and the channel is invoked
  // from DrainMpvEvents() (window proc delegate).
  //
  // KNOWN DEFECT: the WM_APP wake-up is posted to the top-level window, but
  // Flutter's plugin window-proc delegate does not receive it in this setup,
  // so queued events are not delivered to Dart yet. The Dart side polls
  // getMpvStats every 250 ms as a temporary workaround (see
  // lib/src/engine/mpv_engine.dart and example/README.md).
  //
  // The queues are bounded exactly for the undeliverable case: property events
  // are coalesced per property name (only the latest playback-time/paused/...
  // is kept) and other events are capped with drop-oldest, so a wake-up that
  // never runs cannot grow memory without limit.
  if (message_window_ == nullptr) {
    return;
  }

  bool post_wake = false;
  {
    std::lock_guard<std::mutex> lock(event_mutex_);
    const auto type = event.find(flutter::EncodableValue("type"));
    const std::string *type_name =
        type == event.end() ? nullptr : std::get_if<std::string>(&type->second);
    if (type_name != nullptr && *type_name == "property") {
      const auto name = event.find(flutter::EncodableValue("name"));
      const std::string *property_name =
          name == event.end()
              ? nullptr
              : std::get_if<std::string>(&name->second);
      pending_property_events_[property_name == nullptr ? std::string()
                                                        : *property_name] =
          std::move(event);
    } else {
      pending_events_.push_back(std::move(event));
      while (pending_events_.size() > kMaxPendingEvents) {
        pending_events_.pop_front();
      }
    }
    if (!mpv_event_wake_posted_) {
      mpv_event_wake_posted_ = true;
      post_wake = true;
    }
  }
  if (post_wake &&
      ::PostMessage(message_window_, kMpvEventMessage, 0, 0) == 0) {
    std::lock_guard<std::mutex> lock(event_mutex_);
    mpv_event_wake_posted_ = false;
  }
}

void ChoreiaPlugin::OnSmtcCommand(std::string command) {
  // Runs on the SMTC event thread. Reuse the mpv event queue: the platform
  // thread drains it and invokes "smtcCommand" on the channel.
  flutter::EncodableMap event;
  event[flutter::EncodableValue("type")] =
      flutter::EncodableValue("smtc-command");
  event[flutter::EncodableValue("command")] =
      flutter::EncodableValue(std::move(command));
  OnMpvEvent(std::move(event));
}

}  // namespace choreia
