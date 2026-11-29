ФОТО И ВИДЕО ЖЕСТОВ SLOVO (НЕ ФОТОГРАФИИ ЗНАЧЕНИЙ СЛОВ)

Неподходящие бытовые фотографии удалены. В gestures.json попадают только записи,
сопоставленные по точному слову из annotations.csv официального SLOVO.

1. Скачайте официальный slovo.zip (около 16 ГБ):
https://rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru/datasets/slovo/slovo.zip
2. На ПК установите Python 3.9+, FFmpeg (в PATH).
3. Поместите slovo.zip рядом с IMPORT_SLOVO.bat и запустите его либо в консоли:
   python tools/import_slovo.py slovo.zip --variants 2 --overwrite
4. В assets/gestures/ появятся JPG (кадры реальных жестов) и MP4 (движение).
5. В gestures.json будут записаны варианты по меткам из SLOVO.
6. Соберите Android-приложение заново. Без запуска импорта в ZIP проекта
   нет жестовых видео и фотографий. Подделки жестов не используются.

Скрипт не угадывает слова по смыслу и не заменяет «дом» на «семья».
В предложении картинки привязываются к отдельным жестам в порядке шагов.
Одним набором отдельных жестов нельзя достоверно воспроизвести грамматику РЖЯ.
Варианты берутся по разным исполнителям, если они представлены.

Для проверки точных совпадений без извлечения MP4:
   python tools/import_slovo.py slovo.zip --dry-run
Для только статичных кадров:
   python tools/import_slovo.py slovo.zip --images-only --overwrite
Если в ZIP нет annotations.csv, передайте его отдельно:
   python tools/import_slovo.py slovo.zip --annotations annotations.csv --overwrite

Источник и авторы: https://github.com/ai-forever/slovo
Лицензия: https://github.com/ai-forever/slovo/tree/main/license

Для использования материалов ознакомьтесь с лицензией на сайте правообладателя.
