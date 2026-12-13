// SPDX-License-Identifier: MIT

#ifndef FLUTTER_PLUGIN_CHOREIA_MPV_SPIKE_H_
#define FLUTTER_PLUGIN_CHOREIA_MPV_SPIKE_H_

#include <d3d11.h>
#include <dxgi.h>
#include <flutter/encodable_value.h>
#include <flutter/texture_registrar.h>
#include <mpv/client.h>
#include <mpv/render.h>
// The D3D11 render API exists only in mpv builds with -Dd3d11=enabled. The
// plugin still compiles against older LGPL builds (software renderer only).
#if __has_include(<mpv/render_d3d11.h>)
#include <mpv/render_d3d11.h>
#define CHOREIA_HAVE_RENDER_D3D11 1
#else
#define CHOREIA_HAVE_RENDER_D3D11 0
#endif
#include <wrl/client.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace choreia {

// Spike: plays media with libmpv and displays the video through a Flutter
// external texture.
//
// Two output paths, chosen at runtime:
//  - D3D11 render API (preferred): mpv renders into a private D3D11 render
//    target on the render thread; the Flutter GpuSurfaceTexture callback copies
//    it into a shared BGRA8 texture whose DXGI handle the Windows embedder binds
//    through ANGLE. Hardware decoding (auto-safe: d3d11va, dxva2, copies) uses
//    the same device. The target follows the video size reported by mpv
//    (dwidth/dheight), so 8K (7680x4320) runs on the same path as 1080p.
//  - Software render API (fallback): mpv renders RGBA frames on the render
//    thread into a triple-buffered pool that a PixelBufferTexture hands to
//    Flutter. This forces software decoding.
//
// Threading follows the libmpv render API rules: all mpv_render_* calls happen
// on the render thread, normal libmpv calls happen on the platform thread or
// the event thread, and the update callback only signals the render thread.
class MpvSpike {
 public:
  // Receives one map per mpv event; called on the mpv event thread.
  using EventCallback = std::function<void(flutter::EncodableMap event)>;

  // Software fallback output size.
  static constexpr int kWidth = 854;
  static constexpr int kHeight = 480;
  // GPU target limits: D3D11 feature level 11 allows 2D textures up to 16384
  // pixels per side, so 8K (7680x4320) fits. Larger videos are clamped.
  static constexpr int kMaxGpuDimension = 16384;
  // Placeholder GPU target used until the first video frame reports its size.
  static constexpr int kInitialGpuWidth = 16;
  static constexpr int kInitialGpuHeight = 16;

  // Creates the mpv instance and registers the texture. |adapter| may be null
  // (then the D3D11 path is skipped and the software renderer is used).
  // Returns nullptr on failure.
  static std::unique_ptr<MpvSpike> Create(
      flutter::TextureRegistrar* texture_registrar,
      EventCallback event_callback,
      IDXGIAdapter* adapter);

  ~MpvSpike();

  MpvSpike(const MpvSpike&) = delete;
  MpvSpike& operator=(const MpvSpike&) = delete;

  // Flutter texture identifier, or -1 when registration failed.
  int64_t texture_id() const { return texture_id_; }

  // Loads |path| (a file path or URL); |start_seconds| < 0 starts at 0.
  bool LoadFile(const std::string& path, double start_seconds);
  bool Play();
  bool Pause();
  bool Seek(double seconds);
  bool SetVolume(double volume);
  bool SetRate(double rate);
  bool SetPropertyString(const std::string& name, const std::string& value);

  // Snapshot of mpv properties and spike counters.
  std::string HwdecCurrent() const;
  double Duration() const;
  double Position() const;
  // Video size in display pixels (0 before the first video frame).
  int Width() const;
  int Height() const;
  // Playback fps (estimated-vf-fps, falling back to container-fps).
  double Fps() const;
  // Frames dropped by the video output plus frames dropped by the decoder.
  int64_t DroppedFrames() const;

  // Error code returned when creating a D3D11 render context (0 = success,
  // negative = MPV_ERROR_*), recorded once during Create.
  int d3d11_render_api_error() const { return d3d11_render_api_error_; }

  // Render API that is actually in use ("d3d11" or "sw").
  const std::string& render_api() const { return render_api_; }

  int64_t rendered_frames() const { return rendered_frames_.load(); }
  int64_t presented_frames() const;

 private:
  // Shared between the spike and the Flutter pixel-buffer callback. The
  // callback keeps a shared_ptr copy, so the buffers outlive this object even
  // when the engine unregister never completes (see the destructor).
  struct PixelBufferState;
  // Shared with the Flutter GPU-surface callback for the same reason.
  struct GpuSurfaceState;

  MpvSpike();

  bool Init(flutter::TextureRegistrar* texture_registrar,
            EventCallback event_callback,
            IDXGIAdapter* adapter);
  bool CreateMpv();
  bool CreateGpuPath(IDXGIAdapter* adapter);
  bool CreateSoftwarePath();
  void ObserveProperties();
  void StartThreads();
  void StopThreads();

  void EventThreadMain();
  void RenderThreadMain();
  void RenderFrame();
  void RenderFrameGpu();
  void RenderFrameSoftware();
  void PublishFrame();

  // Creates the GPU render target and the shared texture at |width|x|height|.
  // Render thread only.
  bool PrepareGpuTargets(int width, int height,
                         Microsoft::WRL::ComPtr<ID3D11Texture2D>* render_texture,
                         Microsoft::WRL::ComPtr<ID3D11Texture2D>* shared_texture,
                         std::unique_ptr<FlutterDesktopGpuSurfaceDescriptor>*
                             descriptor);
  // Renders one frame into |target|; returns the mpv error code.
  int RenderInto(ID3D11Texture2D* target);
  // Marks a new frame for Flutter unless the previous one has not been consumed
  // yet (the engine calls the descriptor release callback after binding).
  void MarkFrameAvailable();
  // Records the video size from mpv properties; event thread (and file-loaded).
  void UpdateVideoSize(int width, int height);

  static void OnRenderUpdate(void* context);
  static void ReleasePixelBuffer(void* context);
  static void ReleaseGpuFrame(void* context);
  static const FlutterDesktopPixelBuffer* ObtainPixelBuffer(
      PixelBufferState* state,
      size_t width,
      size_t height);
  static const FlutterDesktopGpuSurfaceDescriptor* ObtainGpuDescriptor(
      GpuSurfaceState* state,
      size_t width,
      size_t height);

  void SendEvent(flutter::EncodableMap event);
  void SendPropertyEvent(const char* name, flutter::EncodableValue value);

  std::string GetPropertyString(const char* name) const;
  double GetPropertyDouble(const char* name) const;
  int64_t GetPropertyInt64(const char* name) const;

  flutter::TextureRegistrar* texture_registrar_ = nullptr;
  int64_t texture_id_ = -1;
  EventCallback event_callback_;

  mpv_handle* mpv_ = nullptr;
  mpv_render_context* render_context_ = nullptr;
  int d3d11_render_api_error_ = 0;
  std::string render_api_ = "none";
  bool gpu_path_ = false;

  // Refresh rate of the first DXGI output, if the adapter reported one. It is
  // passed to mpv as display-fps-override so frame dropping targets the real
  // display rate (240 Hz video on a 60 Hz panel drops instead of queueing).
  double display_fps_ = 0.0;

  // D3D11 device and immediate context shared by mpv and the Flutter texture
  // callback. |d3d_context_| is serialized by |gpu_state_->mutex|.
  Microsoft::WRL::ComPtr<ID3D11Device> d3d_device_;
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> d3d_context_;
  std::shared_ptr<GpuSurfaceState> gpu_state_;

  // Video size reported by mpv (display pixels, aspect and rotation applied).
  std::atomic<int> video_width_{0};
  std::atomic<int> video_height_{0};
  // Size the render thread still has to apply to the GPU targets, packed as
  // (width << 32) | height; 0 means nothing pending. A single atomic keeps
  // width/height consistent when the event thread updates both.
  std::atomic<uint64_t> pending_size_{0};

  // Triple-buffered RGBA output shared with the texture callback (software
  // path). The render thread fills the buffer at write_index_ and publishes
  // it; the callback hands one buffer at a time to Flutter.
  std::shared_ptr<PixelBufferState> buffer_state_;
  int write_index_ = 0;

  std::unique_ptr<flutter::TextureVariant> texture_variant_;

  std::thread event_thread_;
  std::thread render_thread_;
  std::atomic<bool> running_{false};
  std::mutex render_mutex_;
  std::condition_variable render_cv_;
  bool render_pending_ = false;

  std::atomic<int64_t> rendered_frames_{0};
  std::atomic<int64_t> presented_frames_{0};

  // Spike diagnostics: fps since the first rendered frame and seek latency.
  std::chrono::steady_clock::time_point render_start_{};
  std::chrono::steady_clock::time_point last_stats_log_{};
  std::chrono::steady_clock::time_point seek_start_{};
  double seek_target_ = 0.0;
  bool seek_pending_ = false;
};

}  // namespace choreia

#endif  // FLUTTER_PLUGIN_CHOREIA_MPV_SPIKE_H_
