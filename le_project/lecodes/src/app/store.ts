export type HistoryRow = {
    id: string;
    date: number;
    duration: number;
    mode: string;
    text: string;
    signs: string;
    speech: string;
    threshold: number;
};
function load<T>(key: string, fallback: T): T { try {
    const raw = localStorage.getItem('glossa.' + key);
    return raw ? JSON.parse(raw) : fallback;
}
catch {
    return fallback;
} }
function save(key: string, value: unknown) { try {
    localStorage.setItem('glossa.' + key, JSON.stringify(value));
}
catch {
    toast('Не удалось сохранить данные');
} }
export const history = signal<HistoryRow[]>(load('history', []));
export const progress = signal<string[]>(load('progress', []));
export const settings = signal(load('settings', { front: true, coherent: true, split: false, threshold: 40, large: false, model: 'claude', apiUrl: 'http://127.0.0.1:8010', local: false }));
export function updateSettings(value: Partial<typeof settings.value>) { settings.value = { ...settings.value, ...value }; save('settings', settings.value); }
export function addHistory(row: Omit<HistoryRow, 'id' | 'date'>) { if (!row.text.trim())
    return; const date = Date.now(); history.value = [{ ...row, date, id: String(date) + '-' + Math.random() }, ...history.value].slice(0, 100); save('history', history.value); }
export function removeHistory(id: string) { history.value = history.value.filter(x => x.id !== id); save('history', history.value); }
export function clearHistory() { history.value = []; save('history', []); }
export function completeLesson(id: string) { if (!progress.value.includes(id)) {
    progress.value = [...progress.value, id];
    save('progress', progress.value);
} }
