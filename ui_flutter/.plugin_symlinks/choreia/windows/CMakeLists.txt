# SPDX-License-Identifier: MIT

# The Flutter tooling requires that developers have a version of Visual Studio
# installed that includes CMake 3.14 or later. You should not increase this
# version, as doing so will cause the plugin to fail to compile for some
# customers of the plugin.
cmake_minimum_required(VERSION 3.14)

# Project-level configuration.
set(PROJECT_NAME "choreia")
project(${PROJECT_NAME} LANGUAGES CXX)

# Explicitly opt in to modern CMake behaviors to avoid warnings with recent
# versions of CMake.
cmake_policy(VERSION 3.14...3.25)

# This value is used when generating builds using this plugin, so it must
# not be changed
set(PLUGIN_NAME "choreia_plugin")

# Any new source files that you add to the plugin should be added here.
list(APPEND PLUGIN_SOURCES
  "choreia_plugin.cpp"
  "choreia_plugin.h"
  "d3d_texture_spike.cpp"
  "d3d_texture_spike.h"
  "media_session.cpp"
  "media_session.h"
  "mpv_spike.cpp"
  "mpv_spike.h"
)

# Define the plugin library target. Its name must not be changed (see comment
# on PLUGIN_NAME above).
add_library(${PLUGIN_NAME} SHARED
  "include/choreia/choreia_plugin_c_api.h"
  "choreia_plugin_c_api.cpp"
  ${PLUGIN_SOURCES}
)

# Apply a standard set of build settings that are configured in the
# application-level CMakeLists.txt. This can be removed for plugins that want
# full control over build settings.
apply_standard_settings(${PLUGIN_NAME})

# Symbols are hidden by default to reduce the chance of accidental conflicts
# between plugins. This should not be removed; any symbols that should be
# exported should be explicitly exported with the FLUTTER_PLUGIN_EXPORT macro.
set_target_properties(${PLUGIN_NAME} PROPERTIES
  CXX_VISIBILITY_PRESET hidden)
target_compile_definitions(${PLUGIN_NAME} PRIVATE FLUTTER_PLUGIN_IMPL)
# MSVC 14.52: <experimental/coroutine> из C++/WinRT помечен deprecated и с
# /W4 /WX даёт ошибку C2338. Макрос глушит ровно это предупреждение
# (патч Omnistash, см. vendor/choreia/VENDOR.md).
target_compile_definitions(${PLUGIN_NAME} PRIVATE
  _SILENCE_EXPERIMENTAL_COROUTINE_DEPRECATION_WARNINGS)

# Source include directories and library dependencies. Add any plugin-specific
# dependencies here.
target_include_directories(${PLUGIN_NAME} INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_link_libraries(${PLUGIN_NAME} PRIVATE flutter flutter_wrapper_plugin)
# D3D11 interop for the external texture spike; user32 for the display mode
# query (display refresh rate passed to mpv). windowsapp.lib is the WinRT
# umbrella (SMTC in media_session) and shell32 provides CommandLineToArgvW
# (initialMediaPath).
target_link_libraries(${PLUGIN_NAME} PRIVATE d3d11 dxgi d3dcompiler user32
  windowsapp.lib shell32)

# C++/WinRT headers ship with the Windows SDK under Include/<version>/cppwinrt;
# the default SDK include path only has the ABI-level winrt headers.
if(DEFINED ENV{WindowsSdkDir})
  file(GLOB _cppwinrt_candidates
    "$ENV{WindowsSdkDir}Include/*/cppwinrt/winrt/Windows.Foundation.h")
else()
  file(GLOB _cppwinrt_candidates
    "C:/Program Files (x86)/Windows Kits/10/Include/*/cppwinrt/winrt/Windows.Foundation.h")
endif()
if(NOT _cppwinrt_candidates)
  message(FATAL_ERROR
    "C++/WinRT headers (winrt/Windows.Foundation.h) not found in the Windows SDK")
endif()
list(SORT _cppwinrt_candidates)
list(REVERSE _cppwinrt_candidates)
list(GET _cppwinrt_candidates 0 _cppwinrt_foundation)
get_filename_component(_cppwinrt_include "${_cppwinrt_foundation}" DIRECTORY)
get_filename_component(_cppwinrt_include "${_cppwinrt_include}" DIRECTORY)
target_include_directories(${PLUGIN_NAME} PRIVATE "${_cppwinrt_include}")

# libmpv (LGPL build). MPV_ROOT points to a directory with the libmpv DLL,
# mpv.lib and include/mpv. The DLL is named mpv-2.dll in the older peschuster
# build and libmpv-2.dll in the self-built MSYS2 build. The D3D11 render API
# build in .deps/libmpv-native is preferred when present; .deps/libmpv keeps
# the older SW-only build.
# VENDOR-патч (vendor/choreia/VENDOR.md): MPV_ROOT переносимый, а не только
# абсолютный путь каталога источника. Порядок: окружение -> <vendor>/mpv ->
# легаси .deps на машине разработчика -> именованный отказ.
if(DEFINED ENV{MPV_ROOT})
  set(MPV_ROOT "$ENV{MPV_ROOT}" CACHE PATH "libmpv root directory")
elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../mpv/libmpv-2.dll")
  set(MPV_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../mpv" CACHE PATH "libmpv root directory")
elseif(EXISTS "D:/projs/Choreia/.deps/libmpv-native/libmpv-2.dll")
  set(MPV_ROOT "D:/projs/Choreia/.deps/libmpv-native" CACHE PATH "libmpv root directory")
elseif(EXISTS "D:/projs/Choreia/.deps/libmpv/mpv-2.dll")
  set(MPV_ROOT "D:/projs/Choreia/.deps/libmpv" CACHE PATH "libmpv root directory")
else()
  message(FATAL_ERROR
    "libmpv (LGPL) не найден: задайте MPV_ROOT (каталог с libmpv-2.dll/mpv-2.dll, mpv.lib, include/mpv/) "
    "или положите сборку в vendor/choreia/mpv. Текст лицензии - в notices/.")
endif()
if(EXISTS "${MPV_ROOT}/libmpv-2.dll")
  set(MPV_DLL "${MPV_ROOT}/libmpv-2.dll")
elseif(EXISTS "${MPV_ROOT}/mpv-2.dll")
  set(MPV_DLL "${MPV_ROOT}/mpv-2.dll")
else()
  message(FATAL_ERROR "MPV_ROOT=${MPV_ROOT}: DLL libmpv/mpv не найдена в каталоге")
endif()
if(NOT EXISTS "${MPV_ROOT}/mpv.lib")
  message(FATAL_ERROR "MPV_ROOT=${MPV_ROOT}: mpv.lib не найдена (нужен import library для линковки)")
endif()
target_include_directories(${PLUGIN_NAME} PRIVATE "${MPV_ROOT}/include")
target_link_libraries(${PLUGIN_NAME} PRIVATE "${MPV_ROOT}/mpv.lib")

# List of absolute paths to libraries that should be bundled with the plugin.
# This list could contain prebuilt libraries, or libraries created by an
# external build triggered from this build file.
set(choreia_bundled_libraries
  "${MPV_DLL}"
  PARENT_SCOPE
)
