# Choreia

Встраиваемый медиаплеер для Flutter-приложений (первая цель - Omnistash).
Статус: скелет пакета `0.1.0-dev`; публичный API пока заглушка - маркер
`Choreia`, платформенный шов `ChoreiaPlatform` и виджет `ChoreiaPlayer`.

## Что это

`choreia` - Flutter-плагин-пакет с нативной частью для Windows. Плеер
встраивается как обычный виджет в окно хоста и не забирает у приложения
жизненный цикл, навигацию и глобальное состояние. Полные требования -
в [REQUIREMENTS.md](REQUIREMENTS.md).

## Установка

```yaml
dependencies:
  choreia:
    path: ../Choreia
```

Поддерживаемый тулчейн: Flutter 3.47.9 / Dart 3.13.7
(`sdk: ^3.13.7`, `flutter: ">=3.47.9"`).

## Пример встраивания

```dart
import 'package:choreia/choreia.dart';
import 'package:flutter/material.dart';

class PlayerPage extends StatelessWidget {
  const PlayerPage({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: ChoreiaPlayer(),
    );
  }
}
```

Рабочий пример-приложение - в каталоге [example/](example/):

```powershell
cd example
flutter run -d windows
```

## Матрица поддержки

| Платформа | Статус |
|---|---|
| Windows 10/11 x64 | скелет плагина, сборка проверена |
| Linux / macOS | не входит в первую версию (архитектурная готовность) |
| Web | не поддерживается |

## Лицензии

Код проекта распространяется по лицензии MIT (см. [LICENSE](LICENSE)).
Каждый собственный исходный файл несёт SPDX-заголовок. Сторонние
компоненты и их лицензии перечислены в
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); SBOM в поставке пока нет -
релизов ещё нет.
