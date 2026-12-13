// SPDX-License-Identifier: MIT

#include "d3d_texture_spike.h"

#include <d3dcompiler.h>

#include <chrono>
#include <condition_variable>
#include <cstring>
#include <mutex>
#include <utility>

namespace choreia {

namespace {

using Microsoft::WRL::ComPtr;

// Matches the cbuffer in the pixel shader below (HLSL packs it into 16 bytes).
struct ShaderParams {
  float time;
  float width;
  float height;
  float padding;
};

// Full-screen triangle generated from SV_VertexID: no vertex buffer needed.
constexpr char kVertexShaderSource[] = R"(
struct VSOutput {
  float4 position : SV_Position;
};

VSOutput main(uint vertex_id : SV_VertexID) {
  VSOutput output;
  float2 uv = float2((vertex_id << 1) & 2, vertex_id & 2);
  output.position = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
  return output;
}
)";

// Animated gradient + moving bar + R/G/B probes along the top edge (the probes
// make a channel swap immediately visible).
constexpr char kPixelShaderSource[] = R"(
cbuffer Params : register(b0) {
  float time;
  float2 resolution;
  float padding;
};

float4 main(float4 position : SV_Position) : SV_Target {
  float2 uv = position.xy / resolution;
  float3 color = 0.5 + 0.5 * cos(time + float3(0.0, 2.0, 4.0) + uv.xyx * 4.0);
  float bar = frac(uv.x * 2.0 - time * 0.25);
  float stripe = smoothstep(0.0, 0.02, bar) * (1.0 - smoothstep(0.06, 0.08, bar));
  color = lerp(color, float3(1.0, 1.0, 1.0), stripe);
  if (uv.y < 0.12) {
    if (uv.x < 0.33) {
      color = float3(1.0, 0.0, 0.0);
    } else if (uv.x < 0.66) {
      color = float3(0.0, 1.0, 0.0);
    } else {
      color = float3(0.0, 0.0, 1.0);
    }
  }
  return float4(color, 1.0);
}
)";

}  // namespace

// static
std::unique_ptr<D3dTextureSpike> D3dTextureSpike::Create(
    flutter::TextureRegistrar* texture_registrar,
    IDXGIAdapter* adapter) {
  if (texture_registrar == nullptr) {
    return nullptr;
  }
  std::unique_ptr<D3dTextureSpike> spike(new D3dTextureSpike());
  if (!spike->Init(texture_registrar, adapter)) {
    return nullptr;
  }
  return spike;
}

D3dTextureSpike::D3dTextureSpike() = default;

D3dTextureSpike::~D3dTextureSpike() {
  StopRenderThread();

  if (texture_id_ >= 0 && texture_registrar_ != nullptr) {
    // The engine may invoke the descriptor callback until the unregister task
    // has run on the raster thread, so wait for it before releasing anything.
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
    sync->condition.wait(lock, [&sync]() { return sync->done; });
    texture_id_ = -1;
  }

  texture_variant_.reset();
  // The remaining ComPtr members release the D3D11 resources.
}

bool D3dTextureSpike::Init(flutter::TextureRegistrar* texture_registrar,
                           IDXGIAdapter* adapter) {
  texture_registrar_ = texture_registrar;

  if (!CreateDevice(adapter) || !CreateTextures() || !CreateShaders()) {
    return false;
  }

  descriptor_ = {};
  descriptor_.struct_size = sizeof(FlutterDesktopGpuSurfaceDescriptor);
  descriptor_.handle = shared_handle_;
  descriptor_.width = kWidth;
  descriptor_.height = kHeight;
  descriptor_.visible_width = kWidth;
  descriptor_.visible_height = kHeight;
  descriptor_.format = kFlutterDesktopPixelFormatBGRA8888;

  texture_variant_ = std::make_unique<flutter::TextureVariant>(
      std::in_place_index<1>, flutter::GpuSurfaceTexture(
                                 kFlutterDesktopGpuSurfaceTypeDxgiSharedHandle,
                                 [this](size_t width, size_t height) {
                                   return ObtainDescriptor(width, height);
                                 }));

  texture_id_ = texture_registrar_->RegisterTexture(texture_variant_.get());
  if (texture_id_ < 0) {
    texture_variant_.reset();
    texture_id_ = -1;
    return false;
  }

  StartRenderThread();
  return true;
}

bool D3dTextureSpike::CreateDevice(IDXGIAdapter* adapter) {
  UINT flags = D3D11_CREATE_DEVICE_BGRA_SUPPORT;
  D3D_FEATURE_LEVEL feature_levels[] = {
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
      device_.GetAddressOf(), &feature_level, context_.GetAddressOf());
  return SUCCEEDED(result) && device_ != nullptr && context_ != nullptr;
}

bool D3dTextureSpike::CreateTextures() {
  D3D11_TEXTURE2D_DESC description = {};
  description.Width = kWidth;
  description.Height = kHeight;
  description.MipLevels = 1;
  description.ArraySize = 1;
  description.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
  description.SampleDesc.Count = 1;
  description.Usage = D3D11_USAGE_DEFAULT;
  description.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;

  // Private render target for the animated pattern.
  if (FAILED(device_->CreateTexture2D(
          &description, nullptr, render_texture_.GetAddressOf()))) {
    return false;
  }
  if (FAILED(device_->CreateRenderTargetView(
          render_texture_.Get(), nullptr,
          render_target_view_.GetAddressOf()))) {
    return false;
  }

  // Shared texture that Flutter opens through ANGLE. The final CopyResource
  // into it happens in the descriptor callback.
  description.MiscFlags = D3D11_RESOURCE_MISC_SHARED;
  if (FAILED(device_->CreateTexture2D(
          &description, nullptr, shared_texture_.GetAddressOf()))) {
    return false;
  }

  ComPtr<IDXGIResource> dxgi_resource;
  if (FAILED(shared_texture_.As(&dxgi_resource))) {
    return false;
  }
  if (FAILED(dxgi_resource->GetSharedHandle(&shared_handle_))) {
    return false;
  }
  return shared_handle_ != nullptr;
}

bool D3dTextureSpike::CreateShaders() {
  UINT compile_flags = D3DCOMPILE_ENABLE_STRICTNESS;
#ifdef _DEBUG
  compile_flags |= D3DCOMPILE_DEBUG | D3DCOMPILE_SKIP_OPTIMIZATION;
#endif

  ComPtr<ID3DBlob> vertex_blob;
  ComPtr<ID3DBlob> error_blob;
  HRESULT result = D3DCompile(
      kVertexShaderSource, sizeof(kVertexShaderSource) - 1, nullptr, nullptr,
      nullptr, "main", "vs_4_0", compile_flags, 0, vertex_blob.GetAddressOf(),
      error_blob.GetAddressOf());
  if (FAILED(result)) {
    if (error_blob != nullptr) {
      OutputDebugStringA(
          static_cast<const char*>(error_blob->GetBufferPointer()));
    }
    return false;
  }

  ComPtr<ID3DBlob> pixel_blob;
  error_blob.Reset();
  result = D3DCompile(
      kPixelShaderSource, sizeof(kPixelShaderSource) - 1, nullptr, nullptr,
      nullptr, "main", "ps_4_0", compile_flags, 0, pixel_blob.GetAddressOf(),
      error_blob.GetAddressOf());
  if (FAILED(result)) {
    if (error_blob != nullptr) {
      OutputDebugStringA(
          static_cast<const char*>(error_blob->GetBufferPointer()));
    }
    return false;
  }

  if (FAILED(device_->CreateVertexShader(vertex_blob->GetBufferPointer(),
                                        vertex_blob->GetBufferSize(), nullptr,
                                        vertex_shader_.GetAddressOf()))) {
    return false;
  }
  if (FAILED(device_->CreatePixelShader(pixel_blob->GetBufferPointer(),
                                       pixel_blob->GetBufferSize(), nullptr,
                                       pixel_shader_.GetAddressOf()))) {
    return false;
  }

  D3D11_BUFFER_DESC buffer_description = {};
  buffer_description.ByteWidth = sizeof(ShaderParams);
  buffer_description.Usage = D3D11_USAGE_DEFAULT;
  buffer_description.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
  return SUCCEEDED(device_->CreateBuffer(&buffer_description, nullptr,
                                        constant_buffer_.GetAddressOf()));
}

void D3dTextureSpike::StartRenderThread() {
  render_thread_running_.store(true);
  render_thread_ = std::thread(&D3dTextureSpike::RenderThreadMain, this);
}

void D3dTextureSpike::StopRenderThread() {
  render_thread_running_.store(false);
  if (render_thread_.joinable()) {
    render_thread_.join();
  }
}

void D3dTextureSpike::RenderThreadMain() {
  using Clock = std::chrono::steady_clock;
  const Clock::time_point start = Clock::now();

  while (render_thread_running_.load()) {
    const float seconds =
        std::chrono::duration<float>(Clock::now() - start).count();
    {
      std::lock_guard<std::mutex> lock(context_mutex_);
      RenderFrame(seconds);
    }
    rendered_frames_.fetch_add(1);

    texture_registrar_->MarkTextureFrameAvailable(texture_id_);

    std::this_thread::sleep_for(std::chrono::milliseconds(16));
  }
}

void D3dTextureSpike::RenderFrame(float seconds) {
  ID3D11RenderTargetView* render_target_view = render_target_view_.Get();
  context_->OMSetRenderTargets(1, &render_target_view, nullptr);

  D3D11_VIEWPORT viewport = {};
  viewport.Width = static_cast<float>(kWidth);
  viewport.Height = static_cast<float>(kHeight);
  viewport.MaxDepth = 1.0f;
  context_->RSSetViewports(1, &viewport);

  ShaderParams parameters = {seconds, static_cast<float>(kWidth),
                             static_cast<float>(kHeight), 0.0f};
  context_->UpdateSubresource(constant_buffer_.Get(), 0, nullptr, &parameters,
                              0, 0);

  context_->VSSetShader(vertex_shader_.Get(), nullptr, 0);
  context_->PSSetShader(pixel_shader_.Get(), nullptr, 0);
  ID3D11Buffer* constant_buffer = constant_buffer_.Get();
  context_->PSSetConstantBuffers(0, 1, &constant_buffer);
  context_->IASetInputLayout(nullptr);
  context_->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  context_->Draw(3, 0);
}

const FlutterDesktopGpuSurfaceDescriptor* D3dTextureSpike::ObtainDescriptor(
    size_t width,
    size_t height) {
  std::lock_guard<std::mutex> lock(context_mutex_);
  if (shared_texture_ == nullptr) {
    return nullptr;
  }

  // Final GPU copy into the shared texture, inside the engine callback (see
  // the class comment for why there is no keyed mutex). Flush submits the
  // command buffer so the consumer sees the completed copy.
  context_->CopyResource(shared_texture_.Get(), render_texture_.Get());
  context_->Flush();
  copied_frames_.fetch_add(1);

  return &descriptor_;
}

}  // namespace choreia
