import { palette, smallText } from '../theme';
import { cardBox, primaryButton } from '../ui/widgets';

// Native SDK only. Audio is held in memory until the user chooses to share it.
export function createMediaTools(beforeRecord: () => void) {
    const status = signal('Аудиозапись не начата');
    let recorder: AudioRecorder | null = null;
    let last: File | null = null;
    let player: AudioPlayer | null = null;
    let epoch = 0;
    let pending = false;
    const stopPlayback = () => { if (player) player.stop(); player = null; };
    const cancel = () => { epoch++; if (recorder) { recorder.cancel(); status.value = last ? 'Предыдущая запись доступна' : 'Запись отменена'; } recorder = null; pending = false; stopPlayback(); };
    const finish = async (r: AudioRecorder, token: number) => {
        if (recorder !== r || pending || token !== epoch) return;
        pending = true;
        try {
            const recording = await r.stop();
            if (token !== epoch) return;
            last = recording.file;
            status.value = last ? 'Записано: ' + Math.round(recording.duration) + ' сек.' : 'Нет аудиофайла';
        } catch (e) { if (token === epoch) status.value = 'Ошибка записи: ' + String(e); }
        finally { if (token === epoch) { recorder = null; pending = false; } }
    };
    const toggle = async () => {
        if (pending) return;
        if (recorder) { await finish(recorder, epoch); return; }
        if (!AudioRecorder.supported) { status.value = 'Запись звука недоступна на этом устройстве'; return; }
        beforeRecord(); stopPlayback();
        const r = new AudioRecorder(); recorder = r;
        const token = ++epoch;
        r.addEventListener('ended', () => { finish(r, token); });
        pending = true;
        try {
            await r.start({ maxDuration: 60000 });
            if (token !== epoch) { r.cancel(); return; }
            status.value = 'Запись звука… не более 60 секунд';
        } catch (e) { if (token === epoch) { recorder = null; status.value = 'Не удалось начать запись: ' + String(e); } }
        finally { if (token === epoch) pending = false; }
    };
    const pickVideo = async () => {
        if (recorder || pending) { toast('Сначала завершите аудиозапись'); return; }
        try {
            const file = await openFilePicker({ accept: 'video/*' });
            if (!file) return;
            const movie = new VideoPlayer(file);
            const screen = UIScreen(
                UIText('Просмотр видео').style({ color: palette.text, fontSize: 22 }),
                UIVideo(movie).style({ height: 260, width: '100%', objectFit: 'contain' }),
                primaryButton('Воспроизвести / пауза', () => { movie.playing = !movie.playing; }),
                primaryButton('Поделиться видео', async () => { try { await share(file); } catch (e) { toast(String(e)); } }),
                primaryButton('Назад', () => Router.pop())
            ).style({ bgColor: palette.bg, pt: 'comfort-top', p: 16, gap: 12 }).onClose(() => movie.stop());
            await Router.push(screen);
        } catch (e) { toast('Ошибка видео: ' + String(e)); }
    };
    const panel = cardBox(
        UIText('Медиа').style({ color: palette.text }),
        UIText(() => status.value).style(smallText),
        primaryButton('Запись звука / стоп', toggle),
        primaryButton('Прослушать запись', () => {
            if (!last || recorder || pending) { toast('Сначала завершите запись'); return; }
            try { stopPlayback(); player = new AudioPlayer(last); player.play(); } catch (e) { toast(String(e)); }
        }),
        primaryButton('Поделиться аудио', async () => { if (!last) { toast('Нет записи'); return; } try { await share(last); } catch (e) { toast(String(e)); } }),
        primaryButton('Выбрать готовое видео', pickVideo),
        UIText('Запись видео камерой в SDK не поддерживается. Можно снять ролик штатной камерой телефона и открыть его здесь.').style(smallText)
    );
    return { panel, cancel, busy: () => recorder !== null || pending, stopPlayback };
}
