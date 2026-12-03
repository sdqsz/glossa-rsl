import { assemble } from '../core/glossa-core';
import { naiveText } from '../app/glosses';
import { Fusion } from '../app/fusion';
import { addHistory, settings } from '../app/store';
import { GESTURES } from '../data/gestures';
import { suggestGestureSequence, recognizeViaBackend } from '../../vision.server';
import { Rsl } from '../../../plugins/glossa-rsl/sdk/glossa-rsl.gen';
import { recordRecognition } from '../app/telemetry';
import { palette, smallText } from '../theme';
import { heading, cardBox, primaryButton, chip } from '../ui/widgets';
import { tabBar } from '../ui/nav';

const packFrames = async (photos: File[]): Promise<Uint8Array> => {
    const chunks: Uint8Array[] = [];
    let total = 0;
    for (const photo of photos) {
        const bytes = new Uint8Array(await photo.arrayBuffer());
        const header = new Uint8Array(4);
        new DataView(header.buffer).setUint32(0, bytes.length, true);
        chunks.push(header, bytes);
        total += 4 + bytes.length;
    }
    const out = new Uint8Array(total);
    let at = 0;
    for (const chunk of chunks) { out.set(chunk, at); at += chunk.length; }
    return out;
};

export function translatorScreen(screens: Record<string, any>) {
    const mode = signal<'sign' | 'speech'>('sign');
    const status = signal('Готово');
    const result = signal('');
    const partial = signal('');
    const fusion = new Fusion();
    let start = 0;
    let sessionActive = false;

    const update = () => {
        result.value = mode.value === 'speech'
            ? fusion.speechEvents.map(x => x.text).join(' ')
            : fusion.signs.length ? assemble(fusion.groups()).text : '';
    };
    const begin = () => { fusion.clear(); start = Date.now(); sessionActive = true; partial.value = ''; result.value = ''; };
    const save = () => {
        if (!sessionActive) return;
        sessionActive = false;
        if (result.value.trim()) {
            addHistory({
                duration: Math.round((Date.now() - start) / 1000),
                mode: mode.value === 'speech' ? 'Речь → текст' : 'Жесты → текст',
                text: result.value,
                signs: naiveText(fusion.groups()),
                speech: fusion.speechEvents.map(x => x.text).join(' '),
                threshold: settings.value.threshold,
            });
        }
    };

    // ---------- Gestures: camera on/off, one gesture ----------
    const camOn = signal(false);
    const camHint = signal('Камера выключена');
    const found = signal('');
    const busy = signal(false);
    let cam: ReturnType<typeof UICameraNode> | null = null;

    const camStop = () => { cam = null; camOn.value = false; found.value = ''; camHint.value = 'Камера выключена'; };
    const camStart = async () => {
        if (camOn.value) return;
        if (!UICameraNode.supported) { camHint.value = 'Камера недоступна на этом устройстве'; return; }
        try {
            const p = await permissions.request('camera');
            if (p !== 'granted') { camHint.value = 'Нет доступа к камере. Включите его в настройках.'; permissions.openSettings(); return; }
        } catch (e) { camHint.value = String(e); return; }
        found.value = '';
        camOn.value = true;
        camHint.value = 'Покажите один жест и нажмите «Распознать жест»';
    };
    const viewport = UIColumn(() => {
        if (!camOn.value) return [UIColumn(
            UIText('Здесь будет видео').style({ color: palette.textMuted, fontSize: 14 }),
            UIText('Нажмите «Включить»').style({ color: palette.textMuted, fontSize: 12 }),
        ).style({ width: '100%', aspectRatio: 0.75, bgColor: palette.bg, border: `3px solid ${palette.accent}`, borderRadius: 20, alignItems: 'center', justifyContent: 'center', gap: 4 })];
        const node = UICameraNode({ facingMode: settings.value.front ? 'front' : 'back' }).style({ width: '100%', flexGrow: 1 });
        node.onError(e => { camHint.value = e.message; });
        cam = node;
        const frame = UIColumn(
            UIText('Покажите жест в рамке').style({ position: 'absolute', top: -1, left: 12, px: 8, py: 3, fontSize: 12, color: 'white', bgColor: palette.accent, borderRadius: 8 }),
        ).style({ position: 'absolute', top: '12%', bottom: '12%', left: '10%', right: '10%', border: `3px solid ${palette.accent}`, borderRadius: 20, overflow: 'visible' });
        return [UIColumn(node, frame).style({ width: '100%', aspectRatio: 0.75, borderRadius: 20, overflow: 'hidden', bgColor: palette.bg, border: `3px solid ${palette.accent}` })];
    });
    const detect = async () => {
        const c = cam;
        if (!c || busy.value) { if (!c) camHint.value = 'Сначала включите камеру'; return; }
        if (!device.online) { camHint.value = 'Нужен интернет'; return; }
        busy.value = true; found.value = '';
        const model = settings.value.model || 'claude';
        const local = settings.value.local && Rsl.supported && (model === 'ours' || model === 'bukva');
        if (!local && !device.online) { busy.value = false; camHint.value = 'Нужен интернет'; return; }
        const count = local ? (model === 'bukva' ? 16 : 24) : model === 'claude' ? 3 : model === 'slovo' ? 32 : 16;
        const delay = model === 'claude' ? 600 : 120;
        const wait = (ms = delay) => new Promise<void>(resolve => { setTimeout(resolve, ms); });
        const startedAt = Date.now();
        try {
            const photos: File[] = [];
            for (let i = 0; i < count; i++) {
                camHint.value = `Кадр ${i + 1} из ${count}`;
                photos.push(await c.takePhoto());
                if (i + 1 < count) await wait();
            }
            camHint.value = 'Анализ…';
            if (local) {
                const res = await Rsl.recognize(await packFrames(photos), model);
                found.value = res.text || '';
                camHint.value = `Локально · ${res.text || '—'}`;
            } else if (model === 'claude') {
                const word = await suggestGestureSequence(photos[0], photos[1], photos[2], Object.keys(GESTURES));
                if (Object.keys(GESTURES).includes(word)) { found.value = word; camHint.value = 'Проверьте жест и добавьте в результат'; }
                else camHint.value = 'Жест не распознан. Повторите.';
            } else {
                const res = await recognizeViaBackend(photos, model, settings.value.apiUrl);
                if (!res.ok) {
                    camHint.value = 'Сервер недоступен: ' + (res.error || 'ошибка');
                } else {
                    found.value = res.text || '';
                    camHint.value = `Модель ${model} · ${res.text || '—'}`;
                }
            }
        } catch (e) { camHint.value = 'Ошибка: ' + String(e); }
        finally {
            recordRecognition(model, count, Date.now() - startedAt, !!found.value, local ? 'local' : model === 'claude' ? 'claude' : 'server');
            busy.value = false;
        }
    };
    const addFound = () => {
        const w = found.value;
        if (!w) { camHint.value = 'Нет жеста для добавления'; return; }
        if (!sessionActive) begin();
        fusion.sign(w, Date.now());
        update();
        found.value = '';
        camHint.value = 'Добавлено: ' + w;
    };

    // ---------- Speech: start / stop ----------
    let recognizer: SpeechRecognizer | null = null;
    let voiceStart = 0;
    const micOn = signal(false);
    const micStart = async () => {
        if (micOn.value) return;
        if (!SpeechRecognizer.supported) { status.value = 'Распознавание речи недоступно на этом устройстве'; return; }
        begin();
        const r = new SpeechRecognizer();
        recognizer = r;
        voiceStart = Date.now();
        r.addEventListener('speechStart', () => { if (recognizer === r) voiceStart = Date.now(); });
        r.addEventListener('result', v => {
            if (recognizer !== r) return;
            if (v.isFinal) { fusion.speech(v.transcript, voiceStart, Date.now(), v.confidence ?? 1); partial.value = ''; update(); }
            else partial.value = v.transcript;
        });
        r.addEventListener('end', () => { if (recognizer === r) { micOn.value = false; partial.value = ''; status.value = 'Остановлено'; } });
        r.addEventListener('error', (_c, message) => { if (recognizer === r) status.value = message; });
        try {
            await r.start({ language: 'ru-RU', continuous: true, interimResults: true });
            micOn.value = true; status.value = 'Слушаю…';
        } catch (e) { recognizer = null; status.value = String(e); }
    };
    const micStop = () => {
        const r = recognizer;
        if (r && partial.value.trim()) fusion.speech(partial.value, voiceStart, Date.now(), .45);
        recognizer = null;
        if (r) r.abort();
        micOn.value = false; partial.value = '';
        update(); save();
        status.value = 'Остановлено';
    };

    const setMode = (m: 'sign' | 'speech') => {
        if (mode.value === m) return;
        if (micOn.value) micStop();
        camStop();
        save();
        mode.value = m;
        result.value = ''; status.value = 'Готово';
    };

    const resultCard = cardBox(
        UIText('РЕЗУЛЬТАТ').style({ fontSize: 12, fontWeight: 700, color: palette.textMuted }),
        UIText(() => result.value || '—').style({ fontSize: 24, fontWeight: 700, color: palette.text }),
        UIText(() => partial.value).style({ ...smallText, display: 'flex' }),
        UIText(() => mode.value === 'sign' ? '' : status.value).style(smallText),
    );

    const signPanel = cardBox(
        UIText('Камера · один жест').style({ color: palette.text, fontSize: 14 }),
        viewport,
        UIText(() => camHint.value).style(smallText),
        UIRow(
            primaryButton('Включить', camStart).named('cam-on').style({ flex: 1 }),
            primaryButton('Выключить', camStop).named('cam-off').style({ flex: 1 }),
        ).style({ gap: 8 }),
        primaryButton('Распознать жест', detect).named('detect'),
        UIText(() => found.value || '—').style({ fontSize: 20, color: palette.text }),
        primaryButton('Добавить в результат', addFound).named('add-gesture'),
    ).style({ display: () => mode.value === 'sign' ? 'flex' : 'none' });

    const speechPanel = cardBox(
        UIRow(
            primaryButton('Начать', micStart).named('mic-start').style({ flex: 1 }),
            primaryButton('Стоп', micStop).named('mic-stop').style({ flex: 1 }),
        ).style({ gap: 8 }),
    ).style({ display: () => mode.value === 'speech' ? 'flex' : 'none' });

    const body = UIScrollable(
        heading('Переводчик', 'Жесты и речь → текст'),
        resultCard,
        UIRow(
            chip('Жесты', () => setMode('sign'), () => mode.value === 'sign'),
            chip('Речь', () => setMode('speech'), () => mode.value === 'speech'),
        ).style({ gap: 8 }),
        signPanel,
        speechPanel,
    ).style({ flexGrow: 1, px: 'comfort-x', pt: 8, pb: 24, gap: 12 });

    return UIScreen(body, tabBar('translator', screens)).style({ bgColor: palette.bg, pt: 'comfort-top' });
}
