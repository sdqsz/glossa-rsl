# Glossa RSL — bundles for the le.codes agent

Агент читает не больше ~12 000 символов с одного файла, поэтому патч разбит
на 7 маленьких файлов. Отправляй их **по одному сообщению**, по порядку.

| Файл | Размер | Что внутри |
|---|---:|---|
| BUNDLE_01.md | 5,2 КБ | `app.json`, `lecodes/vision.server.ts`, `lecodes/src/app/store.ts` |
| BUNDLE_02.md | 9,9 КБ | `lecodes/src/screens/extras.ts` |
| BUNDLE_03.md | 11,1 КБ | `lecodes/src/screens/translator.ts` |
| BUNDLE_04.md | 8,8 КБ | contract, manifest, SDK, `Rsl.gen.kt` |
| BUNDLE_05.md | 9,1 КБ | `GlossaRSLPlugin.kt` |
| BUNDLE_06.md | 4,6 КБ | `Rsl.gen.swift`, `bukva_classes.json` |
| BUNDLE_07.md | 10,7 КБ | `classes.json` (компактный) |

Все пути в маркерах — **от корня проекта** и уже включают `lecodes/` и
`plugins/`. Базовая структура агента (`lecodes/main.ts`,
`lecodes/src/core/glossa-core.ts`, …) совпадает с маркерами.

## Порядок

1. Отправь BUNDLE_01 … BUNDLE_07 по одному.
2. После BUNDLE_04–06 появится папка `plugins/glossa-rsl/`.
3. Затем отправь 5 файлов моделей:
   - `kp_t20.onnx`
   - `kp_t24.onnx`
   - `bukva.onnx`
   - `pose_landmarker_full.task`
   - `hand_landmarker.task`
4. Попроси положить их в
   `plugins/glossa-rsl/android/src/main/assets/`.

## Текст для первого сообщения

```text
Это часть 1/7 патча Glossa RSL. Не распаковывай файл. Создай/замени только
файлы по маркерам ===== FILE: путь =====; пути от корня проекта, уже с lecodes/.
Ничего остального не трогай. После записи ответь, какие файлы созданы.
```

Для частей 2–7 меняй только номер: «часть 2/7» … «часть 7/7».

## Модели

Модели — отдельные бинарные вложения, не текст. Их можно отправить после
частей 4–6, когда папка плагина уже существует. Если платформа не принимает
`.onnx`/`.task`, скажи — тогда останется только серверный/APK-вариант.
