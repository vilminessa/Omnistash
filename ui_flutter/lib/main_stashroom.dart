/// Точка входа Stashroom (W3d): второй клиент к серверу Omnistash.
///
/// Окно клиента, а не сервера: серверных вкладок нет (`stashroom_app.dart`).
/// Профиль клиента - `%APPDATA%\Stashroom` (docs/FLUTTER-TRANSITION.md §2),
/// ключ лежит запечатанным DPAPI (`stashroom_connect.dart`). Адрес, код
/// привязки и пин вводятся на экране подключения; сохранённый ключ
/// проверяется через /whoami при старте.

library;

import 'dart:io';

import 'package:flutter/material.dart';

import 'stashroom_app.dart';
import 'stashroom_connect.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final StashroomStore store = FileStashroomStore(
    path: stashroomSessionPath(Platform.environment),
    codec: const DpapiSecretCodec(),
  );
  runApp(StashroomApp(
    store: store,
    gateway: const ApiStashroomGateway(),
  ));
}
