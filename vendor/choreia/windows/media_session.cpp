// SPDX-License-Identifier: MIT

#include "media_session.h"

#include <windows.h>
// Classic COM interop interface: GetForWindow returns an SMTC bound to a
// desktop HWND. Include it before the C++/WinRT projection headers so that
// unknwn.h is in place when they are processed.
#include <systemmediatransportcontrolsinterop.h>

#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Media.h>

#include <chrono>
#include <cstdio>
#include <memory>
#include <mutex>
#include <utility>

namespace choreia {

namespace {

using winrt::Windows::Foundation::TimeSpan;
using winrt::Windows::Media::MediaPlaybackStatus;
using winrt::Windows::Media::MediaPlaybackType;
using winrt::Windows::Media::SystemMediaTransportControls;
using winrt::Windows::Media::SystemMediaTransportControlsButton;
using winrt::Windows::Media::SystemMediaTransportControlsButtonPressedEventArgs;
using winrt::Windows::Media::SystemMediaTransportControlsTimelineProperties;

// TimeSpan is a std::chrono duration in 100 ns ticks, so milliseconds convert
// exactly (1 ms = 10 000 ticks).
TimeSpan MillisecondsToTimeSpan(int64_t milliseconds) {
  return TimeSpan{std::chrono::milliseconds(milliseconds)};
}

std::string CommandForButton(SystemMediaTransportControlsButton button) {
  switch (button) {
    case SystemMediaTransportControlsButton::Play:
      return "play";
    case SystemMediaTransportControlsButton::Pause:
      return "pause";
    case SystemMediaTransportControlsButton::Stop:
      return "stop";
    case SystemMediaTransportControlsButton::Next:
      return "next";
    case SystemMediaTransportControlsButton::Previous:
      return "previous";
    case SystemMediaTransportControlsButton::FastForward:
      return "seekForward";
    case SystemMediaTransportControlsButton::Rewind:
      return "seekBackward";
    default:
      return std::string();
  }
}

void Trace(const char *message, int32_t hr) {
  if (hr == 0) {
    std::fprintf(stderr, "[MediaSession] %s\n", message);
  } else {
    std::fprintf(stderr, "[MediaSession] %s hr=0x%08X\n", message,
                 static_cast<unsigned int>(hr));
  }
  std::fflush(stderr);
}

// Shared between the session and the SMTC button handler. The handler can run
// on a background thread and may outlive the MediaSession, so it must not
// capture the session; it holds this state instead. The callback is invoked
// under |mutex|, so Shutdown() waits for an in-flight command and no command
// runs after it returns.
struct HandlerState {
  std::mutex mutex;
  MediaSession::CommandCallback command_callback;
  bool active = true;
};

}  // namespace

struct MediaSession::Impl {
  std::shared_ptr<HandlerState> handler_state;
  SystemMediaTransportControls controls{nullptr};
  winrt::event_token button_token{};
  bool button_subscribed = false;
  bool initialized = false;
  bool init_failure_reported = false;
  bool update_failure_reported = false;
};

MediaSession::MediaSession(CommandCallback command_callback)
    : impl_(std::make_unique<Impl>()) {
  impl_->handler_state = std::make_shared<HandlerState>();
  impl_->handler_state->command_callback = std::move(command_callback);
}

MediaSession::~MediaSession() { Shutdown(); }

bool MediaSession::initialized() const {
  return impl_ != nullptr && impl_->initialized;
}

bool MediaSession::Init(HWND top_level_window) {
  if (impl_ == nullptr) {
    return false;
  }
  if (impl_->initialized) {
    return true;
  }
  if (top_level_window == nullptr) {
    return false;
  }

  try {
    // The runner initializes the UI thread as STA; tolerate any other
    // apartment (RPC_E_CHANGED_MODE) because SMTC works from all of them.
    try {
      winrt::init_apartment(winrt::apartment_type::single_threaded);
    } catch (const winrt::hresult_error &) {
    }

    auto interop =
        winrt::get_activation_factory<SystemMediaTransportControls,
                                      ISystemMediaTransportControlsInterop>();
    winrt::check_hresult(interop->GetForWindow(
        top_level_window, winrt::guid_of<SystemMediaTransportControls>(),
        winrt::put_abi(impl_->controls)));

    SystemMediaTransportControls controls = impl_->controls;
    controls.IsEnabled(true);
    controls.IsPlayEnabled(true);
    controls.IsPauseEnabled(true);
    controls.IsStopEnabled(true);
    controls.IsNextEnabled(true);
    controls.IsPreviousEnabled(true);
    controls.IsFastForwardEnabled(true);
    controls.IsRewindEnabled(true);

    auto updater = controls.DisplayUpdater();
    updater.Type(MediaPlaybackType::Video);

    std::shared_ptr<HandlerState> state = impl_->handler_state;
    impl_->button_token = controls.ButtonPressed(
        [state](const SystemMediaTransportControls &,
                const SystemMediaTransportControlsButtonPressedEventArgs &args) {
          try {
            std::string command = CommandForButton(args.Button());
            if (command.empty()) {
              return;
            }
            std::lock_guard<std::mutex> lock(state->mutex);
            if (!state->active || !state->command_callback) {
              return;
            }
            state->command_callback(std::move(command));
          } catch (...) {
            // The handler runs on a system thread: nothing may escape.
          }
        });
    impl_->button_subscribed = true;
    impl_->initialized = true;
    Trace("SMTC initialized", 0);
    return true;
  } catch (const winrt::hresult_error &error) {
    if (!impl_->init_failure_reported) {
      impl_->init_failure_reported = true;
      Trace("SMTC init failed", static_cast<int32_t>(error.code()));
    }
    return false;
  } catch (...) {
    if (!impl_->init_failure_reported) {
      impl_->init_failure_reported = true;
      Trace("SMTC init failed", E_FAIL);
    }
    return false;
  }
}

bool MediaSession::Update(const std::string &title, const std::string &artist,
                          int64_t duration_ms, int64_t position_ms,
                          bool playing) {
  if (impl_ == nullptr || !impl_->initialized) {
    return false;
  }

  try {
    SystemMediaTransportControls controls = impl_->controls;

    auto updater = controls.DisplayUpdater();
    updater.Type(MediaPlaybackType::Video);
    updater.VideoProperties().Title(winrt::to_hstring(title));
    if (!artist.empty()) {
      updater.VideoProperties().Subtitle(winrt::to_hstring(artist));
      updater.MusicProperties().Artist(winrt::to_hstring(artist));
    }
    updater.Update();

    controls.PlaybackStatus(playing ? MediaPlaybackStatus::Playing
                                    : MediaPlaybackStatus::Paused);

    if (duration_ms > 0) {
      int64_t clamped_position = position_ms < 0 ? 0 : position_ms;
      if (clamped_position > duration_ms) {
        clamped_position = duration_ms;
      }
      SystemMediaTransportControlsTimelineProperties timeline;
      timeline.StartTime(MillisecondsToTimeSpan(0));
      timeline.EndTime(MillisecondsToTimeSpan(duration_ms));
      timeline.MinSeekTime(MillisecondsToTimeSpan(0));
      timeline.MaxSeekTime(MillisecondsToTimeSpan(duration_ms));
      timeline.Position(MillisecondsToTimeSpan(clamped_position));
      controls.UpdateTimelineProperties(timeline);
    }
    return true;
  } catch (const winrt::hresult_error &error) {
    if (!impl_->update_failure_reported) {
      impl_->update_failure_reported = true;
      Trace("SMTC update failed", static_cast<int32_t>(error.code()));
    }
    return false;
  } catch (...) {
    if (!impl_->update_failure_reported) {
      impl_->update_failure_reported = true;
      Trace("SMTC update failed", E_FAIL);
    }
    return false;
  }
}

void MediaSession::Shutdown() {
  if (impl_ == nullptr) {
    return;
  }

  {
    // Waits for an in-flight handler: after this no command can reach the
    // callback, even from a button event already being dispatched.
    std::lock_guard<std::mutex> lock(impl_->handler_state->mutex);
    impl_->handler_state->active = false;
    impl_->handler_state->command_callback = nullptr;
  }

  if (impl_->button_subscribed) {
    impl_->button_subscribed = false;
    try {
      impl_->controls.ButtonPressed(impl_->button_token);
    } catch (...) {
    }
  }
  if (impl_->initialized) {
    impl_->initialized = false;
    try {
      impl_->controls.IsEnabled(false);
    } catch (...) {
    }
  }
}

}  // namespace choreia
