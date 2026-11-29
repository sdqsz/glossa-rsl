/** Native TXT export on hosts with a filesystem; clipboard on all other hosts. */
export async function exportText(text: string) {
    if (!text.trim()) {
        toast('Нет текста для экспорта');
        return;
    }
    if (files.supported) {
        try {
            const path = 'exports/glossa-' + Date.now() + '.txt';
            await files.write(path, text);
            toast('Сохранено в ' + path);
            return;
        }
        catch (e) {
            toast('Ошибка файла: ' + String(e));
        }
    }
    clipboard.write(text);
    toast('TXT недоступен на этом устройстве. Текст скопирован.');
}
