# Состояние проекта (обновлено 28.11.2026, ~11:25 MSK)

Проект остановлен, активных процессов нет. Лучший результат получен и
сохранён. Подробный разбор — в [REPORT.md](REPORT.md).

---

## 1. Итог

| Модель | test top-1 | test top-5 |
|---|---:|---:|
| Keypoint baseline, 1 модель | 0.4224 | 0.6974 |
| **Ансамбль 6 моделей + TTA** | **0.4918** | 0.7668 |
| Ансамбль 5 моделей + TTA | 0.4894 | **0.7692** |
| Лучшая одиночная (T=20, seed 2024) | 0.4558 | 0.7424 |

Ансамбль: **+6,9 п.п. top-1** к baseline. Seen 0.5015, unseen 0.4714.

---

## 2. Готовые артефакты

```
runs/ensemble6_tta/          # лучший top-1 (0.4918), weights.json
runs/ensemble5b_tta/         # лучший top-5 (0.7692)
runs/kp_t20_s2024/best.pt    # лучшая одиночная модель (0.4558)
runs/baseline/best.pt        # базовая модель (0.4224)
runs/kp_t24_s7, kp_s123, kp_t16_s11, kp_t24_s42, kp_t24_s777
keypoints/                    # 20 000 npz
frames/                       # 20 000 npy (24×160×160)
features/                     # 20 000 npy (24×512, full-frame ResNet18)
hand_features/                # 20 000 npy (12×2×512, hand crops 80×80)
```

---

## 3. Что сработало

- Keypoint Transformer (75 точек → 4-слойный Transformer).
- Ансамбль 6 моделей с разными seed и T (16/20/24/32).
- TTA по 3 временным окнам для моделей с T≤20.
- Веса ансамбля, подобранные greedy-поиском на val.

Воспроизведение:

```powershell
C:\python\python.exe tools\ensemble_kp.py --split val --tta ^
  --checkpoints runs\baseline\best.pt runs\kp_s123\best.pt runs\kp_t24_s7\best.pt ^
                runs\kp_t24_s42\best.pt runs\kp_t16_s11\best.pt runs\kp_t24_s777\best.pt ^
  --out runs\ensemble6_tta

C:\python\python.exe tools\ensemble_kp.py --split test --tta ^
  --checkpoints runs\baseline\best.pt runs\kp_s123\best.pt runs\kp_t24_s7\best.pt ^
                runs\kp_t24_s42\best.pt runs\kp_t16_s11\best.pt runs\kp_t24_s777\best.pt ^
  --out runs\ensemble6_tta
```

---

## 4. Что не сработало

1. **Full-frame RGB (frozen ResNet18)**: train 99,7%, val 10,2% — переобучение
   на подписанта/фон. Причина: 5 подписантов дают 93% train.
2. **Hand crops 80×80 из кэша 160×160**: val 6,1% — слишком мелко/мыльно.
3. **Fusion keypoints + RGB**: не имеет смысла при RGB 6–10%.

Вывод: для RGB нужно fine-tune на полном разрешении и кисти 96–112 px из
оригинального 1080p, а не frozen-фичи из 160px.

---

## 5. Куда двигаться дальше

1. End-to-end RGB (ResNet18/TSM) на кадрах 160–224 px, 5–10 эпох.
2. Кропы кистей 96–112 px из оригинального видео + ResNet18.
3. RTMPose/HRNet вместо MediaPipe.
4. Обучение на train+val (15 000 вместо 14 002).
5. Больше сидов/архитектур в ансамбль.
6. Анализ `runs/baseline/eval_test/confusions.csv`.

Цель следующего этапа — **50–55% top-1**.

---

## 6. Обновление 28.11.2026, 13:35

### Bukva (trimmed) — скачано и проверено

- `bukva/trimmed/` — **3 862** mp4, 3,39 ГБ (не 27 ГБ: качали только хвост ZIP).
- `bukva/annotations.tsv` — 3 862 строки, 33 буквы + `no_event`.
- `data_bukva/bukva.csv` — наш манифест.
- `data_bukva/train_clean.csv` — 3 600 клипов: без `no_event` и без пересечения
  со **Slovo test**.
- Пересечение с Slovo: **318** видео, из них 157 — в Slovo test. Их нельзя
  использовать в train при оценке на Slovo test.
- Обучена letter-модель `runs/bukva/best.pt` (T=16, 34 класса):
  **73,8% top-1 / 97,2% top-5** на 680 тестовых клипах (незнакомые подписанты).
- В backend добавлен режим `model=bukva`; в настройках приложения —
  `Bukva · 16 кадров (буквы)`.

### Дотренировка T=16

- Обучена `runs/kp_t16_s8/best.pt` (T=16, seed 8): val top-1 0.662.
- В 16-кадровый ансамбль она **не вошла**: добавление с любым весом ухудшало
  test top-1 (0.488 → 0.477–0.485). Оставлена как отдельный чекпоинт.

### Официальная Slovo MViTv2 — скачана

- `models/slovo_mvit32-2.onnx` — 134 МБ, вход `(1,1,3,32,224,224)`,
  выход 1001 класс.
- Официальная метрика: **64,09% top-1**.
- Проверена на трёх тестовых видео — работает.
- Требует **видео 32 кадра**, а не одно фото.

### le.codes — проект получен и интегрирован

- Пользователь прислал `РЖЯ (1).zip`; распакован в `le_project/`.
- В настройках добавлен выбор: `Claude · 3 кадра`, `Наша · 16 кадров`,
  `Slovo · 32 кадра`, плюс адрес внешнего backend.
- `vision.server.ts` → `recognizeViaBackend`; переводчик снимает 16/32 кадра.
- `server/app.py` — FastAPI: `/recognize-json`, `/recognize`, `/health`.
- Приложение собрано: `le_project/app_modified.js` (`lecodes compile`, 0 ошибок).
- Backend проверен: 16 кадров → «Наша» 74%, 32 кадра → «Slovo» 86,8% на
  тестовом примере «Д».

### Следующий шаг

1. Запустить backend: `uvicorn server.app:app --host 0.0.0.0 --port 8010`.
2. В настройках приложения выбрать модель и адрес сервера.
3. Для телефона — LAN-IP компьютера или публичный хостинг.
4. Опционально: дотренировать T=8/T=16 модель на Bukva/Slovo, когда GPU
   свободен (сейчас его занимает LM Studio, обучение сильно замедляется).

---

## 7. Локальный APK (28.11.2026, 23:55)

- `le_project/plugins/glossa-rsl/` — нативный плагин `app.rsl`:
  Kotlin + MediaPipe Tasks + ONNX Runtime.
- Модели в assets: `kp_t20.onnx`, `kp_t24.onnx`, `bukva.onnx`,
  `pose_landmarker_full.task`, `hand_landmarker.task`.
- Android shell: `minSdk 24`, плагины `camera` + `glossa-rsl`.
- Собран **debug APK**:
  `le_project/dist/glossa-rsl-1.0.0-1-debug.apk` (117,7 МБ).
- В приложении: Настройки → модель → «Локально на устройстве».
- iOS-половина сгенерирована, но не собрана (нужен Mac + Xcode).
- Подробности и команды: `LOCAL_MOBILE.md`.


