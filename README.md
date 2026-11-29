# Распознавание русского жестового языка на датасете Slovo

Практический проект: видео → ключевые точки → Transformer → русское слово.
Всё уже разложено по папкам, обучение запускается одной командой.

> **Статус и точка продолжения:** [PROGRESS.md](PROGRESS.md). Там записано,
> что уже обучено, какие метрики получены и с какой команды продолжить.
>
> **Интеграция в приложение le.codes:** [APP_INTEGRATION.md](APP_INTEGRATION.md).
>
> **Локальный APK на телефоне:** [LOCAL_MOBILE.md](LOCAL_MOBILE.md).

> **Главное, что нужно понять сразу:** это датасет **изолированных жестов**
> (одно видео = одно слово), а не непрерывной речи. Модель, которую мы здесь
> строим, — это распознаватель 998 слов/букв, а не полноценный переводчик
> предложений. Как дойти до настоящего перевода — в разделе 11.

---

## 0. TL;DR — что делать прямо сейчас

```powershell
cd C:\Users\User\Desktop\slovo_dataset
$PY = "C:\python\python.exe"          # Python 3.12 + torch CUDA, НЕ "python" (это 3.14)

# 1. проверить окружение (опционально)
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# 2. скачать две модели MediaPipe (~15 МБ)
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1

# 3. манифесты уже готовы (data\), но можно пересобрать
& $PY tools\prepare_data.py

# 4. извлечь ключевые точки (~1 час, можно прерывать и продолжать)
& $PY tools\extract_keypoints.py --workers 14

# 5. проверить качество ключей
& $PY tools\check_keypoints.py

# 6. обучение (~30–60 минут на GTX 1660 SUPER)
& $PY -m slovo.train --out runs\baseline --epochs 40

# 7. оценка на официальном тесте
& $PY -m slovo.evaluate --checkpoint runs\baseline\best.pt --split test

# 8. демо на видео
& $PY -m slovo.infer --checkpoint runs\baseline\best.pt --video test\0000f6de-ba06-43fc-9cc7-3a93f4350b04.mp4
```

Если хочется проверить, что код обучения вообще работает, **не дожидаясь
извлечения ключей**:

```powershell
& $PY tools\make_synthetic.py --classes 20 --per-class 12
& $PY -m slovo.train --data data_smoke --kp data_smoke\keypoints --out runs\smoke `
    --epochs 40 --lr 0.001 --workers 0 --batch-size 16
```

Это синтетика, нужна только для проверки пайплайна.

### Быстрый реальный прогон на 50 классах

Если не хочется ждать полного извлечения, можно за несколько минут прогнать
настоящий (не синтетический) мини-датасет:

```powershell
& $PY tools\make_subset.py --classes 50 --train-per-class 10 --test-per-class 2
& $PY tools\extract_keypoints.py --data data_mini --workers 4
& $PY -m slovo.train --data data_mini --out runs\mini --epochs 30 --batch-size 32
& $PY -m slovo.evaluate --data data_mini --checkpoint runs\mini\best.pt --split test
```

Проверено на этой машине: 50 классов × 10 видео, val top-1 0.58 / top-5 0.90,
test top-1 0.45 / top-5 0.83 (2 видео на класс, 94 из 100 — незнакомые
подписанты). Это не финальный результат, а проверка, что весь пайплайн
работает на реальных ключах.

---

## 1. Что реально лежит в датасете (я проверил)

| Параметр | Значение |
|---|---|
| Видео | **20 400** mp4, 10.7 ГБ |
| Train / test | 15 300 / 5 100 |
| Разметка | `annotations.csv`, TSV, UTF-8 |
| Классов | **1 000** жестов + `no_event` (400 видео) |
| После склейки дублей букв | **998** классов |
| Примеров на класс | 20 всего (≈14 train, 1 val, 5 test) |
| Подписантов | **194** (в train 111, в test 174, пересечение 92) |
| Тест от незнакомых подписантов | **1 610 видео (32.2%)** |
| Длительность | 0.57–9.0 с, медиана 1.57 с |
| FPS | 30 |
| Колонка `length` | это **число кадров**, а не миллисекунды |
| Разрешения | 1080×1920 (10 101), 720×1280 (4 922), 1280×720 (1 756), 822×1920 (1 599), 1920×1080 (680), 1440×1440 (257), … |
| `no_event` | 300 train / 100 test, по умолчанию **исключён** |

Что важно знать:

1. **Это изолированные жесты.** Один клип — одно слово/буква. Никаких
   предложений и временных границ внутри клипа.
2. **Разметка — русские слова и фразы**, в том числе буквы (`А`, `Б`, …),
   числа (`7:45`), фразы (`время от 0 ночи до 12 дня`), латиница
   (`MakDonalds`). 33 буквы + два дубля в нижнем регистре (`с`, `я`) —
   поэтому 1000 → 998 классов.
3. **Сплит не независим по подписантам.** 92 человека есть и в train, и в
   test. Более того, 5 подписантов дают ~93% train. Поэтому высокая accuracy
   на test может быть обманом; в `slovo.evaluate` отдельно считается
   `unseen_signers_top1` — метрика на 1 610 видео от людей, которых в train
   не было.
4. **Видео — бытовые селфи**, фон и ракурс разные, руки иногда выходят из
   кадра. Это реальный источник ошибок, а не «шум датасета».
5. **Ориентация разная**: есть вертикальные 1080×1920 и горизонтальные
   1280×720. Ключевые точки нормализуются по плечам, поэтому ориентация
   не критична, но детектор на горизонтальных кадрах может работать хуже.

---

## 2. Постановка задачи: что именно мы строим

Есть три разных задачи, их постоянно путают:

| Задача | Вход | Выход | Нужны данные |
|---|---|---|---|
| **Изолированное распознавание** (этот датасет) | клип 1–3 с | одно слово | 20 примеров/класс — есть |
| **Непрерывное распознавание** (CSLR) | длинное видео | последовательность глосс | границы жестов + глоссы |
| **Перевод (SLT)** | длинное видео | русское предложение | параллельный корпус видео↔предложение |

Slovo позволяет качественно сделать **первую** задачу. Из неё можно собрать
「распознавание по окнам + склейка」, но это будет последовательность слов,
а не грамотное русское предложение. Настоящий SLT требует другого корпуса
(раздел 11).

Почему это всё равно полезно: 998 классов — это уже рабочий словарь для
демо, прототипа, субтитров отдельными словами и сбора собственного
корпуса.

---

## 3. Архитектура пайплайна

```
mp4 (30 fps, 1080×1920)
   │
   ├─ MediaPipe PoseLandmarker + HandLandmarker   (15 fps, сторона ≤ 640)
   │       └─ 75 точек × (x, y, confidence)
   │
   ├─ keypoints/train/<id>.npz     (T, 75, 3), float16
   │
   ├─ нормализация: центр и масштаб по плечам, поворот по линии плеч
   ├─ аугментации: скорость, поворот ±8°, масштаб ±10°, сдвиг, шум,
   │               drop кадров, drop одной руки
   │
   ├─ PoseTransformer
   │       per-frame MLP (75×3 → 256)
   │       + temporal positional encoding
   │       4 × TransformerEncoder (d=256, 8 heads, ff=512)
   │       attention pooling
   │       Linear → 998 классов
   │
   └─ "пчела" / "А" / "7:45"
```

Почему ключевые точки, а не RGB сразу:

* на GTX 1660 SUPER (6 ГБ) видео-модель на 20k клипов — это долго и рискованно
  по памяти;
* keypoint-модель обучается за десятки минут и работает в реальном времени;
* она устойчива к фону и одежде;
* RGB-ветку всегда можно добавить позже и сделать fusion (раздел 10).

Минус: 21 точка на кисть теряет мелкую мимику и форму пальцев. Для жестов,
где всё решает тонкая конфигурация пальцев, RGB даст заметный прирост.

---

## 4. Окружение

### 4.1. На этой машине всё уже стоит

Проверено:

```
C:\python\python.exe    Python 3.12.3
torch 2.7.1+cu128       cuda True, GTX 1660 SUPER, 6 ГБ
mediapipe 0.10.35
opencv 4.13.0
numpy 2.2.6
```

> **Не используйте `python` без пути.** В PATH первым стоит Python 3.14, для
> которого нет wheel-ов PyTorch. Все команды ниже — через
> `C:\python\python.exe`.

Если хочется отдельное окружение:

```powershell
uv venv --python 3.12 .venv
.\.venv\Scripts\Activate.ps1
uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
uv pip install -r requirements.txt
```

`requirements.txt` не содержит torch: CUDA-колесо ставится отдельно, иначе
pip поставит CPU-версию.

### 4.2. Модели MediaPipe

В MediaPipe 0.10.35 **удалили старый API** `mp.solutions.holistic`, поэтому
код использует новый Tasks API и требует два файла:

```
models\pose_landmarker_full.task   ~6.5 МБ
models\hand_landmarker.task        ~7.8 МБ
```

Скачать:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1
```

Если скрипт не может достучаться, скачайте вручную:

* https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task
* https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task

и положите в `models\`.

---

## 5. Шаг 1. Манифесты и классы

```powershell
& $PY tools\prepare_data.py
```

Что делает:

* читает `annotations.csv`;
* склеивает `с`/`С` и `я`/`Я` (одна и та же дактильная буква);
* исключает `no_event` (можно включить флагом `--include-no-event`);
* делит train на train/val стратифицированно: по 1 видео на класс в val;
* пишет `data\classes.json`, `data\train.csv`, `data\val.csv`, `data\test.csv`,
  `data\dataset_stats.json`.

Результат на этом датасете:

```
classes 998
train 14 002   val 998   test 5 000
per-class in train: min=14 median=14 max=29
test from unseen signers: 1 610 (32.2%)
```

`max=29` — это склеенные `С`/`с` и `Я`/`я`, у них по 40 видео.

Манифест — обычный CSV:

```
video_id,gloss,label,user_id,num_frames,path
b48923f7-...,2 часа,0,185bd3a...,46,train/b48923f7-....mp4
```

`path` всегда указывает на исходный mp4; ключи ищутся заменой расширения на
`.npz` в папке `keypoints\`.

---

## 6. Шаг 2. Извлечение ключевых точек

```powershell
& $PY tools\extract_keypoints.py --workers 14
```

Что происходит:

* видео декодируется через OpenCV;
* кадры берутся с частотой 15 fps (stride от исходных 30);
* сторона кадра ужимается до 640 px — этого хватает MediaPipe;
* на каждом кадре запускаются pose + hand landmarker;
* результат: `(T, 75, 3)` float16 в `keypoints\<split>\<id>.npz`.

Раскладка 75 точек:

```
0..32    поза (x, y, visibility)
33..53   левая кисть (x, y, 1 если найдена)
54..74   правая кисть
```

Сколько это займёт:

* ~660 тыс. кадров всего;
* на 14 воркерах (i7-14700KF, 20 потоков) — **~25–30 минут** при 91% CPU;
  на этой машине 10.8 видео/с; на 4 воркерах было ~5.4 видео/с и 30% CPU;
* число воркеров подбирайте по CPU: примерно `потоки / 1.5`, максимум 16;
* можно прерывать: при повторном запуске существующие `.npz` пропускаются;
* после падения/перезагрузки сначала проверьте файлы:
  `& $PY tools\validate_keypoints.py --delete-bad`, затем снова запустите
  извлечение — битые `.npz` будут пересозданы;
* полностью автоматическое восстановление:
  `powershell -ExecutionPolicy Bypass -File scripts\resume.ps1`
  (проверка → извлечение → обучение → оценка);
* `--overwrite` — пересчитать заново;
* ошибки пишутся в `keypoints\_errors.csv`;
* `--limit 100` — быстрый тест на сотне видео.

Проверка качества:

```powershell
& $PY tools\check_keypoints.py
```

Смотрите на `pose detected`, `left hand`, `right hand`. Если рука находится
меньше чем в ~50% кадров, модель будет видеть «обрубки». Худшие клипы
попадут в `keypoints\_quality.csv` — их можно исключить или переразметить.

> **Важно:** если видео снято так, что рука выходит за кадр (такое есть),
> никакая модель это не исправит. Это ограничение данных, а не кода.

---

## 7. Шаг 3. Обучение

```powershell
& $PY -m slovo.train --out runs\baseline --epochs 40
```

По умолчанию:

| Параметр | Значение |
|---|---|
| Кадров на клип `T` | 32 |
| Batch | 64 |
| LR | 3e-4, warmup 3 эпохи, cosine |
| Weight decay | 0.05 |
| Label smoothing | 0.1 |
| AMP | включён |
| Early stopping | 12 эпох без улучшения |
| Модель | 4 слоя, d=256, 8 голов, ~2.5 млн параметров |

Что увидите:

```
device=cuda  classes=998  params=2,583,xxx  train=14002  val=998
epoch 01/40  train_loss 6.7  train_top1 0.01  val_loss 6.6  val_top1 0.01  val_top5 0.05
...
```

Ориентировочное время на 1660 SUPER: **30–60 минут** на 40 эпох. Узкое место —
чтение npz и аугментации, а не GPU.

Чекпоинты:

```
runs\baseline\best.pt     лучший по val top-1
runs\baseline\last.pt     последний (с optimizer/scheduler)
runs\baseline\config.json
runs\baseline\history.csv
```

Продолжить обучение:

```powershell
& $PY -m slovo.train --out runs\baseline --epochs 80 --resume runs\baseline\last.pt
```

Если CUDA OOM (маловероятно для этой модели):

```powershell
& $PY -m slovo.train --out runs\baseline --batch-size 32
```

Если мало RAM / виснет на Windows:

```powershell
& $PY -m slovo.train --out runs\baseline --workers 2
```

---

## 8. Шаг 4. Оценка

```powershell
& $PY -m slovo.evaluate --checkpoint runs\baseline\best.pt --split test
```

Выводит:

```json
{
  "n": 5000,
  "top1": 0.42,
  "top5": 0.73,
  "macro_top1": 0.40,
  "seen_signers_top1": 0.48,
  "unseen_signers_top1": 0.29,
  "unseen_signers_n": 1610
}
```

Что смотреть:

* **`top1`** — обычная accuracy;
* **`macro_top1`** — средняя по классам, честнее при дисбалансе;
* **`unseen_signers_top1`** — главный показатель обобщения. Если он сильно
  ниже `seen_signers_top1`, модель запомнила людей, а не жесты. Именно так
  и будет на реальном пользователе;
* `per_class.csv` — какие классы провалились;
* `confusions.csv` — топ-100 пар «истинный → предсказанный». Часто это
  визуально похожие жесты; их можно склеить или добавить данных.

Реалистичный ориентир для первой keypoint-модели на этом сплите:
**30–50% top-1, 55–70% top-5**. Это не финал, а база для улучшений. Если
получилось 10–20% — почти всегда проблема в ключах (раздел 6) или в том,
что обучение ещё не сошлось.

### Результаты baseline на этом датасете

Обучение: 40 эпох, ~10 минут на GTX 1660 SUPER, 2,57 млн параметров.
Лучший чекпоинт по val — эпоха 31.

| Метрика | Значение |
|---|---:|
| val top-1 | 0.638 |
| val top-5 | 0.890 |
| **test top-1** | **0.422** |
| **test top-5** | **0.697** |
| test macro top-1 | 0.423 |
| test, seen signers | 0.429 (3 390 видео) |
| test, unseen signers | 0.409 (1 610 видео) |

Val заметно оптимистичнее test: val — случайные видео тех же подписантов,
а test — 174 человека и 32% полностью незнакомых. Поэтому ориентироваться
нужно на test и особенно на `unseen_signers_top1`.

42% top-1 на 998 классов — нормальный старт для keypoint-модели при 14
примерах на класс.

### Ансамбль и TTA — лучший результат

Обучили 6 keypoint-моделей с разными seed и T (16/20/24/32) и усреднили
вероятности с весами, подобранными на val. Для T≤20 усредняются 3 временных
окна.

| Метрика | Значение |
|---|---:|
| **test top-1** | **0.4918** |
| **test top-5** | **0.7668** |
| test, seen signers | 0.5015 |
| test, unseen signers | 0.4714 |
| val top-1 | 0.7184 |
| val top-5 | 0.9399 |

Прирост к одиночной baseline-модели: **+6,9 п.п. top-1**. Чекпоинты:
`runs/ensemble6_tta/`, отдельные модели — `runs/kp_*`. Подробный разбор
экспериментов и того, что не сработало (RGB), — в [REPORT.md](REPORT.md).

> Test нельзя использовать для подбора гиперпараметров. Все решения
> принимайте по `val`, а test трогайте в конце.

---

## 9. Шаг 5. Инференс

Одно видео:

```powershell
& $PY -m slovo.infer --checkpoint runs\baseline\best.pt `
    --video test\0000f6de-ba06-43fc-9cc7-3a93f4350b04.mp4
```

Вывод:

```
frames=35  fps=15.0
  1. пчела                          62.31%
  2. оса                            11.02%
  3. муха                            7.44%
```

Готовые ключи (без MediaPipe):

```powershell
& $PY -m slovo.infer --checkpoint runs\baseline\best.pt --npz keypoints\test\xxx.npz
```

Веб-камера (демо, не полноценный перевод):

```powershell
& $PY -m slovo.infer --checkpoint runs\baseline\best.pt --camera 0
```

Демо берёт скользящее окно 32 кадра и показывает top-3 раз в 5 кадров.
Кириллицу OpenCV на видео не рисует (только индексы классов), слово
печатается в консоль. Для красивого UI нужен отдельный фронт.

---

## 10. Что улучшать дальше (по приоритету)

1. **RGB-ветка + fusion.** Сэмплировать 16 кадров, 160–192 px, ResNet18 /
   TSM / EfficientNet, обучать с AMP. Затем late fusion с keypoint-моделью
   (усреднение вероятностей или маленький MLP по конкатенации эмбеддингов).
   Обычно даёт +5–10 п.п. на тонких жестах. На 6 ГБ это реально при
   batch 8–16 и 16 кадрах.

   Инфраструктура уже готова (кадры и фичи посчитаны):

   ```powershell
   & $PY -m slovo.train_rgb --out runs\rgb --epochs 50 --batch-size 64
   & $PY tools\fuse_models.py --split val  --out runs\fusion
   & $PY tools\fuse_models.py --split test --out runs\fusion
   ```
2. **Лучше ключи.** RTMPose/HRNet вместо MediaPipe, лицо и губы (мимика),
   3D-координаты. Проверьте `check_keypoints`: если кисти часто теряются,
   сначала лечите это.
3. **Аугментации и регуляризация.** EMA весов, mixup, random erasing,
   больше эпох, cosine, TTA по времени. Для 14 примеров на класс это
   важнее, чем размер модели.
4. **Честная валидация.** GroupKFold по `user_id` внутри train. Но
   осторожно: 5 подписантов дают 93% данных, поэтому «честный» fold
   может быть крошечным. Альтернатива — тренироваться на всех, кроме
   одного-двух крупных подписантов, и смотреть на них.
5. **Чистка классов.** 998 классов включают буквы, числа, фразы и
   латиницу. Для реального приложения часто лучше 2–3 отдельные головы:
   буквы / слова / числа, либо иерархическая классификация.
6. **Балансировка.** Сейчас 14–29 примеров на класс. Для редких классов —
   больше аугментаций или focal loss.

---

## 11. Если нужен настоящий перевод на русский

Текущий датасет этого не позволяет. Нужны:

1. **Непрерывные видео** (10–60 с) с разметкой:
   * границы жестов + глоссы (для CSLR);
   * русский перевод предложения (для SLT).
2. **Модель:**
   * CSLR: video encoder + CTC/Transducer по глоссам;
   * SLT: video encoder + текстовый decoder (mBART, ByT5, LLM) на парах
     «видео → предложение».
3. **Данные:** 500–2 000 размеченных фраз от 5–10 носителей RSL — уже
   позволят сделать прототип. Разметка — самая дорогая часть.

Практический компромисс без нового корпуса:

```
скользящее окно 1–2 с
  → наша модель выдаёт распределение по 998 словам
  → CTC / Viterbi / beam search склеивает повторы и выбирает порядок
  → получается последовательность глосс
  → LLM/правила приводят к более естественному русскому
```

Это будет «перевод» уровня «отдельные слова + языковая модель», а не
полноценный SLT. Честно называйте это распознаванием, иначе ожидания
не совпадут с результатом.

---

## 12. Troubleshooting

| Симптом | Причина / решение |
|---|---|
| `ModuleNotFoundError: torch` | запущен Python 3.14. Используйте `C:\python\python.exe` |
| `FileNotFoundError: ...pose_landmarker_full.task` | не скачаны модели, см. 4.2 |
| `module 'mediapipe' has no attribute 'solutions'` | в 0.10.35 старый API удалён; код уже на Tasks API |
| `enable_nested_tensor ...` warning | безвредно, это оптимизация PyTorch |
| CUDA out of memory | `--batch-size 32`, `--T 24` |
| Обучение виснет / BrokenProcessPool | `--workers 0` или `--workers 2` |
| Кракозябры в консоли | `$env:PYTHONIOENCODING="utf-8"; chcp 65001` |
| Извлечение очень медленное | уменьшите `--max-side` до 480, `--target-fps` до 12, проверьте число ядер |
| `val_top1` не растёт | проверьте `check_keypoints`, уменьшите LR, проверьте, что метки не сдвинуты |
| На test сильно хуже val | разные подписанты; смотрите `unseen_signers_top1`, добавляйте аугментации |
| Кисти не детектируются | руки в кадре мелкие/за краем; поднимите `--max-side` до 960 (медленнее) |
| После жёсткого выключения часть `.npz` битая | `tools\validate_keypoints.py --delete-bad`, затем снова `extract_keypoints.py` |

---

## 13. Структура проекта

```
slovo_dataset\
├── annotations.csv
├── train\  test\                 # исходные mp4
├── data\                         # манифесты (генерируются)
│   ├── classes.json
│   ├── train.csv  val.csv  test.csv
│   └── dataset_stats.json
├── data_mini\                    # быстрый поднабор для проверок
├── keypoints\                    # (T, 75, 3) npz (генерируются)
├── models\                       # .task модели MediaPipe
├── runs\                         # чекпоинты и метрики
├── slovo\
│   ├── labels.py                 # разметка, классы, манифесты
│   ├── kp.py                     # MediaPipe → ключи
│   ├── dataset.py                # нормализация, аугментации, Dataset
│   ├── model.py                  # PoseTransformer
│   ├── train.py                  # обучение
│   ├── evaluate.py               # метрики
│   └── infer.py                  # видео / камера
├── tools\
│   ├── prepare_data.py
│   ├── extract_keypoints.py
│   ├── check_keypoints.py
│   ├── validate_keypoints.py
│   ├── make_subset.py
│   └── make_synthetic.py
├── scripts\
│   ├── setup.ps1
│   ├── download_models.ps1
│   └── resume.ps1
├── requirements.txt
└── README.md
```

---

## 14. Чек-лист запуска

- [ ] `scripts\setup.ps1` — torch видит CUDA
- [ ] `scripts\download_models.ps1` — два `.task` в `models\`
- [ ] `tools\prepare_data.py` — 998 классов, 14 002 / 998 / 5 000
- [ ] `tools\extract_keypoints.py` — без ошибок, 20k `.npz`
- [ ] `tools\check_keypoints.py` — pose/hands > 70–80% кадров
- [ ] `slovo.train` — val top-1 растёт, `best.pt` сохраняется
- [ ] `slovo.evaluate` — top-1/top-5 и `unseen_signers_top1`
- [ ] `slovo.infer` — на тестовом видео выдаёт осмысленный top-5

После этого можно строить демо (FastAPI + веб-камера) и думать про
RGB-ветку и continuous-режим.
