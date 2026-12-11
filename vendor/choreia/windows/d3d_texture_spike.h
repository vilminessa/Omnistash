// SPDX-License-Identifier: MIT

#ifndef FLUTTER_PLUGIN_CHOREIA_D3D_TEXTURE_SPIKE_H_
#define FLUTTER_PLUGIN_CHOREIA_D3D_TEXTURE_SPIKE_H_

#include <windows.h>

#include <d3d11.h>
#include <dxgi.h>
#include <flutter/texture_registrar.h>
#include <wrl/client.h>

#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <thread>

namespace choreia {

// Spike: proves that a D3D11 texture rendered by the plugin can be shown
// inside the Flutter widget tree as an external GPU-surface texture.
//
// The texture exposed to Flutter is a shared ID3D11Texture2D (BGRA8,
// D3D11_RESOURCE_MISC_SHARED). A render thread draws an animated test pattern
// into a private render target; the descriptor callback that the engine
// invokes on its raster thread copies the latest frame into the shared texture
// (the synchronization strategy used by media_kit/fvp, as a keyed mutex is
// incompatible with D3D11_RESOURCE_MISC_SHARED), then returns the DXGI shared
// handle.
class D3dTextureSpike {
 public:
  static constexpr UINT kWidth = 1280;
  static constexpr UINT kHeight = 720;

  // Creates the shared texture, registers it with |texture_registrar| and
  // starts the render thread. Returns nullptr on failure.
  static std::unique_ptr<D3dTextureSpike> Create(
      flutter::TextureRegistrar* texture_registrar,
      IDXGIAdapter* adapter);

  ~D3dTextureSpike();

  D3dTextureSpike(const D3dTextureSpike&) = delete;
  D3dTextureSpike& operator=(const D3dTextureSpike&) = delete;

  // Flutter texture identifier, or -1 when registration failed.
  int64_t texture_id() const { return texture_id_; }

  // Number of frames rendered into the private render target.
  int64_t rendered_frames() const { return rendered_frames_.load(); }

  // Number of frames copied into the shared texture from the descriptor
  // callback.
  int64_t copied_frames() const { return copied_frames_.load(); }

 private:
  D3dTextureSpike();

  bool Init(flutter::TextureRegistrar* texture_registrar, IDXGIAdapter* adapter);
  bool CreateDevice(IDXGIAdapter* adapter);
  bool CreateTextures();
  bool CreateShaders();
  void StartRenderThread();
  void StopRenderThread();
  void RenderThreadMain();
  void RenderFrame(float seconds);

  // Called by the engine on its raster thread. Returns the descriptor of the
  // shared texture after copying the latest rendered frame into it.
  const FlutterDesktopGpuSurfaceDescriptor* ObtainDescriptor(size_t width,
                                                             size_t height);

  flutter::TextureRegistrar* texture_registrar_ = nullptr;
  int64_t texture_id_ = -1;

  Microsoft::WRL::ComPtr<ID3D11Device> device_;
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> context_;

  // Private render target that the render thread draws into.
  Microsoft::WRL::ComPtr<ID3D11Texture2D> render_texture_;
  Microsoft::WRL::ComPtr<ID3D11RenderTargetView> render_target_view_;

  // Shared texture whose DXGI handle is handed to Flutter.
  Microsoft::WRL::ComPtr<ID3D11Texture2D> shared_texture_;
  HANDLE shared_handle_ = nullptr;

  Microsoft::WRL::ComPtr<ID3D11VertexShader> vertex_shader_;
  Microsoft::WRL::ComPtr<ID3D11PixelShader> pixel_shader_;
  Microsoft::WRL::ComPtr<ID3D11Buffer> constant_buffer_;

  std::unique_ptr<flutter::TextureVariant> texture_variant_;
  FlutterDesktopGpuSurfaceDescriptor descriptor_ = {};

  std::mutex context_mutex_;
  std::thread render_thread_;
  std::atomic<bool> render_thread_running_{false};
  std::atomic<int64_t> rendered_frames_{0};
  std::atomic<int64_t> copied_frames_{0};
};

}  // namespace choreia

#endif  // FLUTTER_PLUGIN_CHOREIA_D3D_TEXTURE_SPIKE_H_
