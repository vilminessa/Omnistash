// SPDX-License-Identifier: MIT

#include "mpv_spike.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <utility>

namespace choreia {

namespace {

using flutter::EncodableList;
using flutter::EncodableMap;
using flutter::EncodableValue;
using Microsoft::WRL::ComPtr;

constexpr const char* kEventType = "type";
constexpr const char* kEventName = "name";
constexpr const char* kEventValue = "value";

void Trace(const char* message) {
  std::fprintf(stderr, "[MpvSpike] %s\n", message);
  std::fflush(stderr);
}

template <typename... Args>
void Tracef(const char* format, Args... args) {
  std::fprintf(stderr, "[MpvSpike] ");
  std::fprintf(stderr, format, args...);
  std::fprintf(stderr, "\n");
  std::fflush(stderr);
}

EncodableValue MakeString(const char* value) {
  return EncodableValue(std::string(value == nullptr ? "" : value));
}

// Value stored under |key| in a NODE_MAP, or nullptr when absent.
const mpv_node* MapValue(const mpv_node& map, const char* key) {
  if (map.format != MPV_FORMAT_NODE_MAP || map.u.list == nullptr) {
    return nullptr;
  }
  for (int index = 0; index < map.u.list->num; ++index) {
    const char* entry_key =
        map.u.list->keys == nullptr ? nullptr : map.u.list->keys[index];
    if (entry_key != nullptr && std::strcmp(entry_key, key) == 0) {
      return &map.u.list->values[index];
    }
  }
  return nullptr;
}

std::string NodeString(const mpv_node* node) {
  if (node == nullptr || node->format != MPV_FORMAT_STRING ||
      node->u.string == nullptr) {
    return std::string();
  }
  return std::string(node->u.string);
}

bool NodeFlag(const mpv_node* node) {
  return node != nullptr && node->format == MPV_FORMAT_FLAG &&
         node->u.flag != 0;
}

// Compact track-list for Dart (FR-9): one map per track with only the fields
// the track menu needs - id, type, title, lang, codec, selected, external.
// The full mpv node tree stays native.
EncodableValue TrackListToEncodable(const mpv_node& node) {
  EncodableList tracks;
  if (node.format != MPV_FORMAT_NODE_ARRAY || node.u.list == nullptr) {
    return EncodableValue(std::move(tracks));
  }
  for (int index = 0; index < node.u.list->num; ++index) {
    const mpv_node& entry = node.u.list->values[index];
    const mpv_node* id = MapValue(entry, "id");
    const mpv_node* type = MapValue(entry, "type");
    if (id == nullptr || id->format != MPV_FORMAT_INT64 || type == nullptr ||
        type->format != MPV_FORMAT_STRING || type->u.string == nullptr) {
      continue;
    }
    EncodableMap track;
    track[EncodableValue("id")] = EncodableValue(id->u.int64);
    track[EncodableValue("type")] =
        EncodableValue(std::string(type->u.string));
    track[EncodableValue("title")] =
        EncodableValue(NodeString(MapValue(entry, "title")));
    track[EncodableValue("lang")] =
        EncodableValue(NodeString(MapValue(entry, "lang")));
    track[EncodableValue("codec")] =
        EncodableValue(NodeString(MapValue(entry, "codec")));
    track[EncodableValue("selected")] =
        EncodableValue(NodeFlag(MapValue(entry, "selected")));
    track[EncodableValue("external")] =
        EncodableValue(NodeFlag(MapValue(entry, "external")));
    tracks.push_back(EncodableValue(std::move(track)));
  }
  return EncodableValue(std::move(tracks));
}

// Packs a target size into one atomic value: (width << 32) | height. A single
// atomic keeps width and height consistent when the event thread updates both.
uint64_t PackSize(int width, int height) {
  return (static_cast<uint64_t>(static_cast<uint32_t>(width)) << 32) |
         static_cast<uint32_t>(height);
}

// Refresh rate of the adapter's first output, or 0 when unknown. mpv uses it
// (display-fps-override) to drop frames that cannot be shown at the display
// rate instead of queueing them.
double QueryDisplayFps(IDXGIAdapter* adapter) {
  if (adapter == nullptr) {
    return 0.0;
  }
  ComPtr<IDXGIOutput> output;
  if (FAILED(adapter->EnumOutputs(0, output.GetAddressOf())) ||
      output == nullptr) {
    return 0.0;
  }
  DXGI_OUTPUT_DESC description = {};
  if (FAILED(output->GetDesc(&description))) {
    return 0.0;
  }
  DEVMODEW mode = {};
  mode.dmSize = sizeof(mode);
  if (!EnumDisplaySettingsW(description.DeviceName, ENUM_CURRENT_SETTINGS,
                            &mode) ||
      mode.dmDisplayFrequency <= 1) {
    return 0.0;
  }
  // Windows reports 59 for 59.94 Hz; the small correction keeps mpv from
  // accumulating drift on NTSC-rate content.
  const DWORD frequency = mode.dmDisplayFrequency;
  return frequency == 59 || frequency == 29 || frequency == 23
             ? static_cast<double>(frequency) * 1000.0 / 1001.0
             : static_cast<double>(frequency);
}

}  // namespace

// Buffers handed to Flutter. The engine may still invoke the texture callback
// while the spike is being torn down, so the callback owns a shared_ptr copy of
// this state instead of referencing MpvSpike.
struct MpvSpike::PixelBufferState {
  std::array<std::vector<uint8_t>, 3> buffers;
  // Index of the last published (complete) frame, or -1.
  int pending = -1;
  // Index currently owned by Flutter (between callback and release), or -1.
  int in_flight = -1;
  std::mutex mutex;
  FlutterDesktopPixelBuffer pixel_buffer = {};
  std::atomic<int64_t> presented_frames{0};
};

// Shared with the GPU-surface callback: the callback copies the latest
// rendered frame into the shared texture and returns its DXGI handle. Keeping
// the D3D objects here (instead of in MpvSpike) makes the callback safe even
// if the texture unregister does not complete before destruction.
struct MpvSpike::GpuSurfaceState {
  ComPtr<ID3D11DeviceContext> context;
  ComPtr<ID3D11Texture2D> render_texture;
  ComPtr<ID3D11Texture2D> shared_texture;
  // One descriptor per texture generation. The engine reads a descriptor
  // after the callback returns and may still hold an older pointer when a
  // resize replaces it, so generations are never freed before destruction.
  std::vector<std::unique_ptr<FlutterDesktopGpuSurfaceDescriptor>> descriptors;
  FlutterDesktopGpuSurfaceDescriptor* descriptor = nullptr;
  int width = 0;
  int height = 0;
  std::mutex mutex;
  std::atomic<int64_t> copied_frames{0};
  // True between MarkTextureFrameAvailable and the engine's release callback:
  // keeps at most one frame in Flutter's pipeline.
  std::atomic<bool> frame_in_flight{false};
};

// static
std::unique_ptr<MpvSpike> MpvSpike::Create(
    flutter::TextureRegistrar* texture_registrar,
    EventCallback event_callback,
    IDXGIAdapter* adapter) {
  if (texture_registrar == nullptr) {
    return nullptr;
  }
  std::unique_ptr<MpvSpike> spike(new MpvSpike());
  if (!spike->Init(texture_registrar, std::move(event_callback), adapter)) {
    return nullptr;
  }
  return spike;
}

MpvSpike::MpvSpike()
    : buffer_state_(std::make_shared<PixelBufferState>()),
      gpu_state_(std::make_shared<GpuSurfaceState>()) {
  for (std::vector<uint8_t>& buffer : buffer_state_->buffers) {
    buffer.resize(static_cast<size_t>(kWidth) * static_cast<size_t>(kHeight) *
                  4);
  }
}

MpvSpike::~MpvSpike() {
  StopThreads();

  bool unregistered = texture_id_ < 0;
  if (texture_id_ >= 0 && texture_registrar_ != nullptr) {
    // The engine may invoke the texture callback until the unregister task has
    // run on the raster thread. The wait is bounded: during engine teardown the
    // raster thread may already be gone, and blocking the platform thread
    // forever would hang process exit.
    struct UnregisterSync {
      std::mutex mutex;
      std::condition_variable condition;
      bool done = false;
    };
    auto sync = std::make_shared<UnregisterSync>();
    texture_registrar_->UnregisterTexture(texture_id_, [sync]() {
      {
        std::lock_guard<std::mutex> lock(sync->mutex);
        sync->done = true;
      }
      sync->condition.notify_all();
    });
    std::unique_lock<std::mutex> lock(sync->mutex);
    unregistered = sync->condition.wait_for(
        lock, std::chrono::seconds(2), [&sync]() { return sync->done; });
    texture_id_ = -1;
  }

  if (texture_variant_ != nullptr) {
    if (unregistered) {
      texture_variant_.reset();
    } else {
      // Deliberate one-time leak: the engine may still call into the texture
      // variant after this destructor returns. Its callbacks only reference the
      // shared state objects, which stay alive through the callback's own
      // shared_ptr copy, so nothing dangles.
      Trace("~MpvSpike: unregister timed out, keeping texture alive");
      texture_variant_.release();
    }
  }

  if (render_context_ != nullptr) {
    mpv_render_context_free(render_context_);
    render_context_ = nullptr;
  }
  if (mpv_ != nullptr) {
    mpv_terminate_destroy(mpv_);
    mpv_ = nullptr;
  }
  // The D3D11 device is released after mpv (mpv holds its own reference).
}

bool MpvSpike::Init(flutter::TextureRegistrar* texture_registrar,
                    EventCallback event_callback,
                    IDXGIAdapter* adapter) {
  texture_registrar_ = texture_registrar;
  event_callback_ = std::move(event_callback);

  // Must be known before mpv_initialize: display-fps-override is an option.
  display_fps_ = QueryDisplayFps(adapter);
  if (display_fps_ > 0.0) {
    Tracef("Init: display refresh %.3f Hz", display_fps_);
  } else {
    Trace("Init: display refresh unknown");
  }

  Trace("Init: creating mpv");
  if (!CreateMpv()) {
    Trace("Init: CreateMpv failed");
    return false;
  }

  bool gpu = false;
  if (adapter != nullptr) {
    gpu = CreateGpuPath(adapter);
  } else {
    Trace("Init: no DXGI adapter, skipping D3D11 render API");
  }
  if (!gpu) {
    Trace("Init: falling back to software render API");
    if (!CreateSoftwarePath()) {
      Trace("Init: software render context failed");
      return false;
    }
  }

  ObserveProperties();
  StartThreads();
  Trace("Init: threads started");
  return true;
}

bool MpvSpike::CreateMpv() {
  mpv_ = mpv_create();
  if (mpv_ == nullptr) {
    return false;
  }

  mpv_set_option_string(mpv_, "config", "no");
  mpv_set_option_string(mpv_, "vo", "libmpv");
  mpv_set_option_string(mpv_, "idle", "yes");
  mpv_set_option_string(mpv_, "keep-open", "yes");
  mpv_set_option_string(mpv_, "terminal", "no");
  mpv_set_option_string(mpv_, "osc", "no");
  mpv_set_option_string(mpv_, "input-default-bindings", "no");
  mpv_set_option_string(mpv_, "input-vo-keyboard", "no");
  mpv_set_option_string(mpv_, "video-timing-offset", "0");

  // Hardware decoding policy (NFR-3): auto-safe probes d3d11va, dxva2 and
  // their copy variants before falling back to software, so a codec without
  // a hardware decoder simply decodes on the CPU. A host can override the
  // option at runtime through mpvSetProperty.
  mpv_set_option_string(mpv_, "hwdec", "auto-safe");

  // Bounded caches for the 250 MB RSS budget (NFR-2). The demuxer cache is
  // the dominant controllable allocation: 48 MiB forward (about 100 s of
  // 4 Mbps HLS, far more than readahead needs) and 12 MiB back for short
  // backward seeks instead of mpv's 150/50 MiB defaults.
  mpv_set_option_string(mpv_, "cache", "auto");
  mpv_set_option_string(mpv_, "demuxer-max-bytes", "32MiB");
  mpv_set_option_string(mpv_, "demuxer-max-back-bytes", "8MiB");
  mpv_set_option_string(mpv_, "demuxer-readahead-secs", "10");
  // Decoder queue bound: a few 1080p frames are enough to keep the GPU fed,
  // and the default queue can hold tens of MB at 8K.
  mpv_set_option_string(mpv_, "vd-queue-max-bytes", "8MiB");
  mpv_set_option_string(mpv_, "vd-queue-max-samples", "8");
  // A/V sync on the audio clock. The render API has no window or vsync of its
  // own - Flutter presents the texture - so display-resample would only
  // misbehave.
  mpv_set_option_string(mpv_, "video-sync", "audio");

  if (display_fps_ > 0.0) {
    char fps[32] = {};
    std::snprintf(fps, sizeof(fps), "%.3f", display_fps_);
    if (mpv_set_option_string(mpv_, "display-fps-override", fps) < 0) {
      // Older mpv releases spell the same option differently.
      mpv_set_option_string(mpv_, "override-display-fps", fps);
    }
  }

  if (mpv_initialize(mpv_) < 0) {
    Trace("CreateMpv: mpv_initialize failed");
    return false;
  }
  Trace("CreateMpv: initialized");
  return true;
}

bool MpvSpike::PrepareGpuTargets(
    int width,
    int height,
    Microsoft::WRL::ComPtr<ID3D11Texture2D>* render_texture,
    Microsoft::WRL::ComPtr<ID3D11Texture2D>* shared_texture,
    std::unique_ptr<FlutterDesktopGpuSurfaceDescriptor>* descriptor) {
  if (d3d_device_ == nullptr || width <= 0 || height <= 0) {
    return false;
  }
  D3D11_TEXTURE2D_DESC description = {};
  description.Width = static_cast<UINT>(width);
  description.Height = static_cast<UINT>(height);
  description.MipLevels = 1;
  description.ArraySize = 1;
  description.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
  description.SampleDesc.Count = 1;
  description.Usage = D3D11_USAGE_DEFAULT;
  description.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;

  // Private render target that mpv renders into.
  if (FAILED(d3d_device_->CreateTexture2D(
          &description, nullptr, render_texture->GetAddressOf())) ||
      *render_texture == nullptr) {
    Tracef("PrepareGpuTargets: %dx%d render texture creation failed", width,
           height);
    return false;
  }

  // Shared texture whose DXGI handle Flutter opens through ANGLE.
  description.MiscFlags = D3D11_RESOURCE_MISC_SHARED;
  if (FAILED(d3d_device_->CreateTexture2D(
          &description, nullptr, shared_texture->GetAddressOf())) ||
      *shared_texture == nullptr) {
    Tracef("PrepareGpuTargets: %dx%d shared texture creation failed", width,
           height);
    return false;
  }

  ComPtr<IDXGIResource> dxgi_resource;
  HANDLE shared_handle = nullptr;
  if (FAILED((*shared_texture).As(&dxgi_resource)) ||
      FAILED(dxgi_resource->GetSharedHandle(&shared_handle)) ||
      shared_handle == nullptr) {
    Tracef("PrepareGpuTargets: %dx%d GetSharedHandle failed", width, height);
    return false;
  }

  *descriptor = std::make_unique<FlutterDesktopGpuSurfaceDescriptor>();
  FlutterDesktopGpuSurfaceDescriptor& value = **descriptor;
  value = {};
  value.struct_size = sizeof(FlutterDesktopGpuSurfaceDescriptor);
  value.handle = shared_handle;
  value.width = static_cast<size_t>(width);
  value.height = static_cast<size_t>(height);
  value.visible_width = static_cast<size_t>(width);
  value.visible_height = static_cast<size_t>(height);
  value.format = kFlutterDesktopPixelFormatBGRA8888;
  value.release_callback = &MpvSpike::ReleaseGpuFrame;
  value.release_context = gpu_state_.get();
  return true;
}

bool MpvSpike::CreateGpuPath(IDXGIAdapter* adapter) {
  // Device: BGRA for the Flutter interop, VIDEO_SUPPORT for d3d11va. mpv
  // enables multithread protection itself before decoding (render_d3d11.h),
  // so the device must not be SINGLETHREADED (it is not).
  UINT flags = D3D11_CREATE_DEVICE_BGRA_SUPPORT |
               D3D11_CREATE_DEVICE_VIDEO_SUPPORT;
  D3D_FEATURE_LEVEL feature_levels[] = {
      D3D_FEATURE_LEVEL_11_1,
      D3D_FEATURE_LEVEL_11_0,
      D3D_FEATURE_LEVEL_10_1,
      D3D_FEATURE_LEVEL_10_0,
  };
  D3D_FEATURE_LEVEL feature_level = D3D_FEATURE_LEVEL_11_0;
  HRESULT result = D3D11CreateDevice(
      adapter,
      adapter != nullptr ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE,
      nullptr, flags, feature_levels,
      static_cast<UINT>(ARRAYSIZE(feature_levels)), D3D11_SDK_VERSION,
      d3d_device_.GetAddressOf(), &feature_level,
      d3d_context_.GetAddressOf());
  if (FAILED(result) || d3d_device_ == nullptr || d3d_context_ == nullptr) {
    Tracef("CreateGpuPath: D3D11CreateDevice failed 0x%08lx",
           static_cast<unsigned long>(result));
    return false;
  }
  Tracef("CreateGpuPath: D3D11 device feature level 0x%x",
         static_cast<unsigned int>(feature_level));

  ComPtr<ID3D11Texture2D> render_texture;
  ComPtr<ID3D11Texture2D> shared_texture;
  std::unique_ptr<FlutterDesktopGpuSurfaceDescriptor> descriptor;
  if (!PrepareGpuTargets(kInitialGpuWidth, kInitialGpuHeight, &render_texture,
                         &shared_texture, &descriptor)) {
    return false;
  }
  {
    std::lock_guard<std::mutex> lock(gpu_state_->mutex);
    gpu_state_->context = d3d_context_;
    gpu_state_->render_texture = std::move(render_texture);
    gpu_state_->shared_texture = std::move(shared_texture);
    gpu_state_->descriptor = descriptor.get();
    gpu_state_->descriptors.push_back(std::move(descriptor));
    gpu_state_->width = kInitialGpuWidth;
    gpu_state_->height = kInitialGpuHeight;
  }

#if !CHOREIA_HAVE_RENDER_D3D11
  Trace("CreateGpuPath: this libmpv build has no D3D11 render API");
  return false;
#else
  // mpv D3D11 render API on our device. The "gpu" renderer is requested
  // explicitly: it is the backend implemented on mpv's own D3D11 RA, while
  // gpu-next would additionally need libplacebo built with D3D11 support.
  mpv_d3d11_init_params init_params = {};
  init_params.device = d3d_device_.Get();
  char api[] = MPV_RENDER_API_TYPE_D3D11;
  char renderer[] = "gpu";
  mpv_render_param params[] = {
      {MPV_RENDER_PARAM_API_TYPE, api},
      {MPV_RENDER_PARAM_D3D11_INIT_PARAMS, &init_params},
      {MPV_RENDER_PARAM_RENDERER, renderer},
      {MPV_RENDER_PARAM_INVALID, nullptr},
  };
  d3d11_render_api_error_ = mpv_render_context_create(
      &render_context_, mpv_, params);
  if (d3d11_render_api_error_ < 0) {
    Tracef("CreateGpuPath: D3D11 render context failed: %d (%s)",
           d3d11_render_api_error_,
           mpv_error_string(d3d11_render_api_error_));
    render_context_ = nullptr;
    return false;
  }

  render_api_ = "d3d11";
  gpu_path_ = true;

  texture_variant_ = std::make_unique<flutter::TextureVariant>(
      std::in_place_index<1>,
      flutter::GpuSurfaceTexture(
          kFlutterDesktopGpuSurfaceTypeDxgiSharedHandle,
          [state = gpu_state_](size_t width, size_t height) {
            return ObtainGpuDescriptor(state.get(), width, height);
          }));

  texture_id_ = texture_registrar_->RegisterTexture(texture_variant_.get());
  if (texture_id_ < 0) {
    Trace("CreateGpuPath: RegisterTexture failed");
    texture_variant_.reset();
    mpv_render_context_free(render_context_);
    render_context_ = nullptr;
    gpu_path_ = false;
    render_api_ = "none";
    return false;
  }
  Tracef("CreateGpuPath: D3D11 render API active, texture %lld",
         static_cast<long long>(texture_id_));

  mpv_render_context_set_update_callback(render_context_,
                                        &MpvSpike::OnRenderUpdate, this);
  return true;
#endif  // CHOREIA_HAVE_RENDER_D3D11
}

bool MpvSpike::CreateSoftwarePath() {
  // The software renderer needs system-memory frames: allow hardware
  // decoding only through a download (copy) step.
  mpv_set_property_string(mpv_, "hwdec", "auto-copy-safe");
  char api[] = MPV_RENDER_API_TYPE_SW;
  mpv_render_param params[] = {
      {MPV_RENDER_PARAM_API_TYPE, api},
      {MPV_RENDER_PARAM_INVALID, nullptr},
  };
  if (mpv_render_context_create(&render_context_, mpv_, params) < 0) {
    render_context_ = nullptr;
    return false;
  }
  render_api_ = "sw";
  gpu_path_ = false;

  texture_variant_ = std::make_unique<flutter::TextureVariant>(
      std::in_place_index<0>,
      flutter::PixelBufferTexture(
          [state = buffer_state_](size_t width, size_t height) {
            return ObtainPixelBuffer(state.get(), width, height);
          }));

  texture_id_ = texture_registrar_->RegisterTexture(texture_variant_.get());
  if (texture_id_ < 0) {
    texture_variant_.reset();
    return false;
  }
  Tracef("CreateSoftwarePath: software render API active, texture %lld",
         static_cast<long long>(texture_id_));

  mpv_render_context_set_update_callback(render_context_,
                                        &MpvSpike::OnRenderUpdate, this);
  return true;
}

void MpvSpike::ObserveProperties() {
  mpv_observe_property(mpv_, 0, "playback-time", MPV_FORMAT_DOUBLE);
  mpv_observe_property(mpv_, 0, "duration", MPV_FORMAT_DOUBLE);
  mpv_observe_property(mpv_, 0, "paused", MPV_FORMAT_FLAG);
  mpv_observe_property(mpv_, 0, "eof-reached", MPV_FORMAT_FLAG);
  mpv_observe_property(mpv_, 0, "hwdec-current", MPV_FORMAT_STRING);
  // Video size: dwidth/dheight is the display size (aspect ratio and rotation
  // applied); width/height is the raw decoded size used as a fallback. 8K
  // sources report 7680x4320 here and resize the GPU targets.
  mpv_observe_property(mpv_, 0, "dwidth", MPV_FORMAT_INT64);
  mpv_observe_property(mpv_, 0, "dheight", MPV_FORMAT_INT64);
  mpv_observe_property(mpv_, 0, "width", MPV_FORMAT_INT64);
  mpv_observe_property(mpv_, 0, "height", MPV_FORMAT_INT64);
  // Track list (FR-9): the selected flags of aid/vid/sid change inside it, so
  // one observed property covers audio, subtitle and video-variant selection.
  mpv_observe_property(mpv_, 0, "track-list", MPV_FORMAT_NODE);
}

void MpvSpike::StartThreads() {
  running_.store(true);
  event_thread_ = std::thread(&MpvSpike::EventThreadMain, this);
  render_thread_ = std::thread(&MpvSpike::RenderThreadMain, this);
}

void MpvSpike::StopThreads() {
  running_.store(false);
  {
    std::lock_guard<std::mutex> lock(render_mutex_);
    render_pending_ = true;
  }
  render_cv_.notify_all();
  if (mpv_ != nullptr) {
    mpv_wakeup(mpv_);
  }
  if (render_thread_.joinable()) {
    render_thread_.join();
  }
  if (event_thread_.joinable()) {
    event_thread_.join();
  }
}

void MpvSpike::UpdateVideoSize(int width, int height) {
  if (width <= 0 || height <= 0) {
    return;
  }
  // Explicit comparisons: windows.h defines min/max as macros.
  if (width > kMaxGpuDimension) {
    width = kMaxGpuDimension;
  }
  if (height > kMaxGpuDimension) {
    height = kMaxGpuDimension;
  }
  const int old_width = video_width_.exchange(width);
  const int old_height = video_height_.exchange(height);
  if (old_width == width && old_height == height) {
    return;
  }
  pending_size_.store(PackSize(width, height));
  Tracef("video size: %dx%d (was %dx%d)", width, height, old_width,
         old_height);
}

void MpvSpike::EventThreadMain() {
  int64_t position_events = 0;
  while (running_.load()) {
    mpv_event* event = mpv_wait_event(mpv_, -1);
    if (event == nullptr) {
      continue;
    }
    switch (event->event_id) {
      case MPV_EVENT_NONE:
        break;
      case MPV_EVENT_SHUTDOWN:
        return;
      case MPV_EVENT_PROPERTY_CHANGE: {
        auto* property = static_cast<mpv_event_property*>(event->data);
        if (property == nullptr || property->name == nullptr ||
            property->data == nullptr) {
          break;
        }
        switch (property->format) {
          case MPV_FORMAT_DOUBLE: {
            const double value = *static_cast<double*>(property->data);
            if (std::strcmp(property->name, "duration") == 0) {
              Tracef("property duration = %.3f", value);
            } else if (std::strcmp(property->name, "playback-time") == 0 &&
                       ++position_events % 30 == 0) {
              Tracef("property playback-time = %.3f (duration %.3f, hwdec '%s')",
                     value, GetPropertyDouble("duration"),
                     GetPropertyString("hwdec-current").c_str());
            }
            if (std::strcmp(property->name, "playback-time") == 0 &&
                seek_pending_ && value >= seek_target_ - 0.3) {
              seek_pending_ = false;
              const double milliseconds =
                  std::chrono::duration<double, std::milli>(
                      std::chrono::steady_clock::now() - seek_start_)
                      .count();
              Tracef("seek to %.1f reached %.1f in %.0f ms", seek_target_,
                     value, milliseconds);
            }
            SendPropertyEvent(property->name, EncodableValue(value));
            break;
          }
          case MPV_FORMAT_FLAG: {
            const bool flag = *static_cast<int*>(property->data) != 0;
            if (std::strcmp(property->name, "paused") == 0) {
              Tracef("property paused = %d", flag ? 1 : 0);
            }
            SendPropertyEvent(property->name, EncodableValue(flag));
            break;
          }
          case MPV_FORMAT_STRING: {
            const std::string value(*static_cast<char**>(property->data));
            if (std::strcmp(property->name, "hwdec-current") == 0) {
              Tracef("property hwdec-current = '%s'", value.c_str());
            }
            SendPropertyEvent(property->name, EncodableValue(value));
            break;
          }
          case MPV_FORMAT_INT64: {
            const int64_t value = *static_cast<int64_t*>(property->data);
            if (std::strcmp(property->name, "dwidth") == 0 ||
                std::strcmp(property->name, "dheight") == 0 ||
                std::strcmp(property->name, "width") == 0 ||
                std::strcmp(property->name, "height") == 0) {
              int width = static_cast<int>(GetPropertyInt64("dwidth"));
              int height = static_cast<int>(GetPropertyInt64("dheight"));
              if (width <= 0 || height <= 0) {
                width = static_cast<int>(GetPropertyInt64("width"));
                height = static_cast<int>(GetPropertyInt64("height"));
              }
              UpdateVideoSize(width, height);
            }
            SendPropertyEvent(property->name, EncodableValue(value));
            break;
          }
          case MPV_FORMAT_NODE: {
            if (std::strcmp(property->name, "track-list") == 0) {
              const auto* node = static_cast<mpv_node*>(property->data);
              SendPropertyEvent(property->name,
                                TrackListToEncodable(*node));
            }
            break;
          }
          default:
            break;
        }
        break;
      }
      case MPV_EVENT_FILE_LOADED: {
        int width = static_cast<int>(GetPropertyInt64("dwidth"));
        int height = static_cast<int>(GetPropertyInt64("dheight"));
        if (width <= 0 || height <= 0) {
          width = static_cast<int>(GetPropertyInt64("width"));
          height = static_cast<int>(GetPropertyInt64("height"));
        }
        UpdateVideoSize(width, height);
        Tracef("event file-loaded (duration %.3f, video %dx%d, hwdec '%s')",
               GetPropertyDouble("duration"), width, height,
               GetPropertyString("hwdec-current").c_str());
        EncodableMap message;
        message[EncodableValue(kEventType)] = EncodableValue("file-loaded");
        SendEvent(std::move(message));
        break;
      }
      case MPV_EVENT_END_FILE: {
        auto* end_file = static_cast<mpv_event_end_file*>(event->data);
        EncodableMap message;
        message[EncodableValue(kEventType)] = EncodableValue("end-file");
        message[EncodableValue("reason")] =
            EncodableValue(end_file == nullptr ? -1 : end_file->reason);
        message[EncodableValue("error")] =
            EncodableValue(end_file == nullptr ? 0 : end_file->error);
        SendEvent(std::move(message));
        break;
      }
      default:
        break;
    }
  }
}

void MpvSpike::RenderThreadMain() {
  while (true) {
    {
      std::unique_lock<std::mutex> lock(render_mutex_);
      render_cv_.wait(lock,
                      [this]() { return render_pending_ || !running_.load(); });
      if (!running_.load()) {
        return;
      }
      render_pending_ = false;
    }
    RenderFrame();
  }
}

void MpvSpike::RenderFrame() {
  if (render_context_ == nullptr) {
    return;
  }
  if (gpu_path_) {
    RenderFrameGpu();
  } else {
    RenderFrameSoftware();
  }
}

int MpvSpike::RenderInto(ID3D11Texture2D* target) {
#if !CHOREIA_HAVE_RENDER_D3D11
  (void)target;
  return MPV_ERROR_UNSUPPORTED;
#else
  if (render_context_ == nullptr || target == nullptr) {
    return MPV_ERROR_INVALID_PARAMETER;
  }
  mpv_d3d11_fbo fbo = {};
  fbo.tex = target;
  mpv_render_param params[] = {
      {MPV_RENDER_PARAM_D3D11_FBO, &fbo},
      {MPV_RENDER_PARAM_INVALID, nullptr},
  };
  return mpv_render_context_render(render_context_, params);
#endif
}

void MpvSpike::RenderFrameGpu() {
#if !CHOREIA_HAVE_RENDER_D3D11
  // Unreachable: the GPU path cannot be enabled without the render API.
  return;
#else
  // A new video size (first frame, HLS variant switch, rotation) is applied
  // before rendering: build the new targets outside the lock, render into
  // them, then publish them atomically so a concurrent Flutter callback always
  // sees a complete generation (texture + descriptor + size).
  const uint64_t packed = pending_size_.exchange(0);
  int new_width = 0;
  int new_height = 0;
  if (packed != 0) {
    new_width = static_cast<int>(packed >> 32);
    new_height = static_cast<int>(packed & 0xffffffffu);
  }

  ComPtr<ID3D11Texture2D> new_render_texture;
  ComPtr<ID3D11Texture2D> new_shared_texture;
  std::unique_ptr<FlutterDesktopGpuSurfaceDescriptor> new_descriptor;
  if (new_width > 0 && new_height > 0 &&
      !PrepareGpuTargets(new_width, new_height, &new_render_texture,
                         &new_shared_texture, &new_descriptor)) {
    // Keep the previous generation: a failed resize must not lose frames.
    int old_width = 0;
    int old_height = 0;
    {
      std::lock_guard<std::mutex> lock(gpu_state_->mutex);
      old_width = gpu_state_->width;
      old_height = gpu_state_->height;
    }
    Tracef("RenderFrameGpu: cannot create %dx%d targets, keeping %dx%d",
           new_width, new_height, old_width, old_height);
    new_width = 0;
    new_height = 0;
    new_render_texture.Reset();
    new_shared_texture.Reset();
    new_descriptor.reset();
  }

  bool resized = false;
  int result = 0;
  {
    // The immediate context is shared with the Flutter texture callback.
    std::lock_guard<std::mutex> lock(gpu_state_->mutex);
    ID3D11Texture2D* target = new_render_texture.Get() != nullptr
                                  ? new_render_texture.Get()
                                  : gpu_state_->render_texture.Get();
    result = RenderInto(target);
    if (result >= 0 && new_render_texture.Get() != nullptr) {
      gpu_state_->render_texture = std::move(new_render_texture);
      gpu_state_->shared_texture = std::move(new_shared_texture);
      gpu_state_->descriptor = new_descriptor.get();
      gpu_state_->descriptors.push_back(std::move(new_descriptor));
      gpu_state_->width = new_width;
      gpu_state_->height = new_height;
      resized = true;
    }
  }
  if (result < 0) {
    const int64_t count = rendered_frames_.load();
    if (count < 3) {
      Tracef("RenderFrameGpu: mpv_render_context_render failed: %d (%s)",
             result, mpv_error_string(result));
    }
    return;
  }
  if (resized) {
    Tracef("resize: GPU output now %dx%d", new_width, new_height);
  }

  rendered_frames_.fetch_add(1);
  const int64_t rendered = rendered_frames_.load();
  if (rendered == 1) {
    render_start_ = std::chrono::steady_clock::now();
    last_stats_log_ = render_start_;
  }
  const auto now = std::chrono::steady_clock::now();
  if (now - last_stats_log_ >= std::chrono::seconds(2)) {
    last_stats_log_ = now;
    int texture_width = 0;
    int texture_height = 0;
    {
      std::lock_guard<std::mutex> lock(gpu_state_->mutex);
      texture_width = gpu_state_->width;
      texture_height = gpu_state_->height;
    }
    const double seconds =
        std::chrono::duration<double>(now - render_start_).count();
    Tracef(
        "stats: video %dx%d texture %dx%d fps %.2f (render %.1f) dropped %lld "
        "(vo %lld, dec %lld) hwdec '%s' rendered %lld presented %lld",
        Width(), Height(), texture_width, texture_height, Fps(),
        seconds > 0.0 ? (rendered - 1) / seconds : 0.0,
        static_cast<long long>(DroppedFrames()),
        static_cast<long long>(GetPropertyInt64("frame-drop-count")),
        static_cast<long long>(GetPropertyInt64("decoder-frame-drop-count")),
        HwdecCurrent().c_str(), static_cast<long long>(rendered),
        static_cast<long long>(presented_frames()));
  }
  MarkFrameAvailable();
#endif  // CHOREIA_HAVE_RENDER_D3D11
}

void MpvSpike::RenderFrameSoftware() {
  std::vector<uint8_t>& target =
      buffer_state_->buffers[static_cast<size_t>(write_index_)];

  int size[2] = {kWidth, kHeight};
  char format[] = "rgb0";
  size_t stride = static_cast<size_t>(kWidth) * 4;
  void* pointer = target.data();
  int block_for_target_time = 0;
  mpv_render_param params[] = {
      {MPV_RENDER_PARAM_SW_SIZE, size},
      {MPV_RENDER_PARAM_SW_FORMAT, format},
      {MPV_RENDER_PARAM_SW_STRIDE, &stride},
      {MPV_RENDER_PARAM_SW_POINTER, pointer},
      {MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, &block_for_target_time},
      {MPV_RENDER_PARAM_INVALID, nullptr},
  };
  if (mpv_render_context_render(render_context_, params) < 0) {
    const int64_t count = rendered_frames_.load();
    if (count < 3) {
      Tracef("RenderFrameSoftware: mpv_render_context_render failed (frame %lld)",
             static_cast<long long>(count));
    }
    return;
  }

  // "rgb0" leaves the fourth byte uninitialized/zero; Flutter expects opaque
  // RGBA, otherwise the whole frame is fully transparent.
  for (size_t index = 3; index < target.size(); index += 4) {
    target[index] = 255;
  }

  PublishFrame();
}

void MpvSpike::PublishFrame() {
  {
    std::lock_guard<std::mutex> lock(buffer_state_->mutex);
    buffer_state_->pending = write_index_;
    // Pick any buffer that is neither waiting for Flutter nor in Flutter's
    // hands. With three buffers and at most two excluded one is always free.
    for (int index = 0; index < static_cast<int>(buffer_state_->buffers.size());
         ++index) {
      if (index != buffer_state_->pending && index != buffer_state_->in_flight) {
        write_index_ = index;
        break;
      }
    }
  }
  rendered_frames_.fetch_add(1);
  const int64_t rendered = rendered_frames_.load();
  if (rendered == 1) {
    render_start_ = std::chrono::steady_clock::now();
  } else if (rendered % 60 == 0) {
    const double seconds = std::chrono::duration<double>(
                               std::chrono::steady_clock::now() - render_start_)
                               .count();
    Tracef("PublishFrame: rendered %lld, %.1f fps",
           static_cast<long long>(rendered),
           seconds > 0.0 ? (rendered - 1) / seconds : 0.0);
  }
  if (texture_id_ >= 0) {
    texture_registrar_->MarkTextureFrameAvailable(texture_id_);
  }
}

void MpvSpike::MarkFrameAvailable() {
  if (texture_id_ < 0 || texture_registrar_ == nullptr ||
      gpu_state_ == nullptr) {
    return;
  }
  bool expected = false;
  if (gpu_state_->frame_in_flight.compare_exchange_strong(expected, true)) {
    texture_registrar_->MarkTextureFrameAvailable(texture_id_);
  }
  // Otherwise the previous frame has not been consumed by Flutter yet; this
  // one supersedes it and the next render marks again after the release
  // callback (the engine always calls it after binding).
}

// static
void MpvSpike::OnRenderUpdate(void* context) {
  auto* self = static_cast<MpvSpike*>(context);
  {
    std::lock_guard<std::mutex> lock(self->render_mutex_);
    self->render_pending_ = true;
  }
  self->render_cv_.notify_one();
}

// static
void MpvSpike::ReleasePixelBuffer(void* context) {
  auto* state = static_cast<PixelBufferState*>(context);
  std::lock_guard<std::mutex> lock(state->mutex);
  state->in_flight = -1;
}

// static
void MpvSpike::ReleaseGpuFrame(void* context) {
  auto* state = static_cast<GpuSurfaceState*>(context);
  state->frame_in_flight.store(false);
}

// static
const FlutterDesktopPixelBuffer* MpvSpike::ObtainPixelBuffer(
    PixelBufferState* state,
    size_t width,
    size_t height) {
  (void)width;
  (void)height;
  std::lock_guard<std::mutex> lock(state->mutex);
  // The previous buffer is still owned by Flutter (release callback has not run
  // yet). Returning it again - or overwriting in_flight - could let the render
  // thread write the memory Flutter is reading, so no frame is handed out until
  // the release callback returns the buffer to the pool. The widget keeps
  // showing the last uploaded image meanwhile.
  if (state->pending < 0 || state->in_flight >= 0) {
    return nullptr;
  }
  state->in_flight = state->pending;
  state->pending = -1;
  state->pixel_buffer.buffer =
      state->buffers[static_cast<size_t>(state->in_flight)].data();
  state->pixel_buffer.width = static_cast<size_t>(kWidth);
  state->pixel_buffer.height = static_cast<size_t>(kHeight);
  state->pixel_buffer.release_callback = &MpvSpike::ReleasePixelBuffer;
  state->pixel_buffer.release_context = state;
  state->presented_frames.fetch_add(1);
  const int64_t presented = state->presented_frames.load();
  if (presented <= 3 || presented % 60 == 0) {
    Tracef("ObtainPixelBuffer: presented %lld",
           static_cast<long long>(presented));
  }
  return &state->pixel_buffer;
}

// static
const FlutterDesktopGpuSurfaceDescriptor* MpvSpike::ObtainGpuDescriptor(
    GpuSurfaceState* state,
    size_t width,
    size_t height) {
  (void)width;
  (void)height;
  std::lock_guard<std::mutex> lock(state->mutex);
  if (state->context == nullptr || state->render_texture == nullptr ||
      state->shared_texture == nullptr || state->descriptor == nullptr) {
    return nullptr;
  }
  // Final GPU copy into the shared texture, inside the engine callback (a keyed
  // mutex is incompatible with D3D11_RESOURCE_MISC_SHARED). Flush submits the
  // command buffer so the consumer sees the completed copy.
  state->context->CopyResource(state->shared_texture.Get(),
                               state->render_texture.Get());
  state->context->Flush();
  const int64_t copied = state->copied_frames.fetch_add(1) + 1;
  if (copied <= 3 || copied % 60 == 0) {
    Tracef("ObtainGpuDescriptor: copied %lld (%dx%d)",
           static_cast<long long>(copied), state->width, state->height);
  }
  return state->descriptor;
}

int64_t MpvSpike::presented_frames() const {
  if (gpu_path_) {
    return gpu_state_ == nullptr ? 0 : gpu_state_->copied_frames.load();
  }
  return buffer_state_ == nullptr ? 0 : buffer_state_->presented_frames.load();
}

bool MpvSpike::LoadFile(const std::string& path, double start_seconds) {
  if (mpv_ == nullptr) {
    return false;
  }
  // Always set "start" (including 0): a previous load may have left a non-zero
  // value that would otherwise apply to this file too.
  const double effective_start = start_seconds > 0.0 ? start_seconds : 0.0;
  const std::string start = std::to_string(effective_start);
  mpv_set_property_string(mpv_, "start", start.c_str());
  const char* args[] = {"loadfile", path.c_str(), nullptr};
  return mpv_command(mpv_, args) >= 0;
}

bool MpvSpike::Play() {
  return mpv_ != nullptr && mpv_set_property_string(mpv_, "pause", "no") >= 0;
}

bool MpvSpike::Pause() {
  return mpv_ != nullptr && mpv_set_property_string(mpv_, "pause", "yes") >= 0;
}

bool MpvSpike::Seek(double seconds) {
  if (mpv_ == nullptr) {
    return false;
  }
  const std::string position = std::to_string(seconds);
  const char* args[] = {"seek", position.c_str(), "absolute+exact", nullptr};
  if (mpv_command(mpv_, args) < 0) {
    return false;
  }
  seek_target_ = seconds;
  seek_start_ = std::chrono::steady_clock::now();
  seek_pending_ = true;
  return true;
}

bool MpvSpike::SetVolume(double volume) {
  if (mpv_ == nullptr) {
    return false;
  }
  double mpv_volume = volume * 100.0;
  return mpv_set_property(mpv_, "volume", MPV_FORMAT_DOUBLE, &mpv_volume) >= 0;
}

bool MpvSpike::SetRate(double rate) {
  if (mpv_ == nullptr) {
    return false;
  }
  return mpv_set_property(mpv_, "speed", MPV_FORMAT_DOUBLE, &rate) >= 0;
}

bool MpvSpike::SetPropertyString(const std::string& name,
                                 const std::string& value) {
  if (mpv_ == nullptr) {
    return false;
  }
  return mpv_set_property_string(mpv_, name.c_str(), value.c_str()) >= 0;
}

std::string MpvSpike::GetPropertyString(const char* name) const {
  if (mpv_ == nullptr) {
    return {};
  }
  char* value = mpv_get_property_string(mpv_, name);
  if (value == nullptr) {
    return {};
  }
  std::string result(value);
  mpv_free(value);
  return result;
}

double MpvSpike::GetPropertyDouble(const char* name) const {
  if (mpv_ == nullptr) {
    return 0.0;
  }
  double value = 0.0;
  if (mpv_get_property(mpv_, name, MPV_FORMAT_DOUBLE, &value) < 0) {
    return 0.0;
  }
  return value;
}

int64_t MpvSpike::GetPropertyInt64(const char* name) const {
  if (mpv_ == nullptr) {
    return 0;
  }
  int64_t value = 0;
  if (mpv_get_property(mpv_, name, MPV_FORMAT_INT64, &value) < 0) {
    return 0;
  }
  return value;
}

std::string MpvSpike::HwdecCurrent() const {
  return GetPropertyString("hwdec-current");
}

double MpvSpike::Duration() const { return GetPropertyDouble("duration"); }

double MpvSpike::Position() const {
  return GetPropertyDouble("playback-time");
}

int MpvSpike::Width() const {
  int width = static_cast<int>(GetPropertyInt64("dwidth"));
  if (width <= 0) {
    width = static_cast<int>(GetPropertyInt64("width"));
  }
  return width > 0 ? width : video_width_.load();
}

int MpvSpike::Height() const {
  int height = static_cast<int>(GetPropertyInt64("dheight"));
  if (height <= 0) {
    height = static_cast<int>(GetPropertyInt64("height"));
  }
  return height > 0 ? height : video_height_.load();
}

double MpvSpike::Fps() const {
  double fps = GetPropertyDouble("estimated-vf-fps");
  if (fps <= 0.0) {
    fps = GetPropertyDouble("container-fps");
  }
  return fps;
}

int64_t MpvSpike::DroppedFrames() const {
  return GetPropertyInt64("frame-drop-count") +
         GetPropertyInt64("decoder-frame-drop-count");
}

void MpvSpike::SendPropertyEvent(const char* name, EncodableValue value) {
  EncodableMap message;
  message[EncodableValue(kEventType)] = EncodableValue("property");
  message[EncodableValue(kEventName)] = MakeString(name);
  message[EncodableValue(kEventValue)] = std::move(value);
  SendEvent(std::move(message));
}

void MpvSpike::SendEvent(EncodableMap event) {
  if (event_callback_) {
    event_callback_(std::move(event));
  }
}

}  // namespace choreia
