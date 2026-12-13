// SPDX-License-Identifier: MIT

#include "include/choreia/choreia_plugin_c_api.h"

#include <flutter/plugin_registrar_windows.h>

#include "choreia_plugin.h"

void ChoreiaPluginCApiRegisterWithRegistrar(
    FlutterDesktopPluginRegistrarRef registrar) {
  choreia::ChoreiaPlugin::RegisterWithRegistrar(
      flutter::PluginRegistrarManager::GetInstance()
          ->GetRegistrar<flutter::PluginRegistrarWindows>(registrar));
}
