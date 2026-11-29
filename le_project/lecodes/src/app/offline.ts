import { palette, smallText } from '../theme';
import { heading, primaryButton } from '../ui/widgets';

// The companion listens only on this computer; no external inference endpoint.
export const OFFLINE_URL = 'http://127.0.0.1:8787/';
export type OfflineResult = { signs: string; speech: string };
export function openOfflineBrowser() { openURL(OFFLINE_URL); }
export function openOfflineTools(onResult: (value: OfflineResult) => void, initialText = '') {
  // SDK: UIWebViewNode is absent from some older hosts and the published web player.
  if (typeof UIWebViewNode === 'undefined' || !UIWebViewNode.supported) {
    openOfflineBrowser();
    toast(initialText ? 'Вставьте скопированный текст в поле «Речь» и нажмите «Озвучить».' : 'Локальные функции открыты в браузере. Скопируйте результат и вставьте в переводчик.');
    return;
  }
  const status = signal('Запустите START_OFFLINE.bat на этом компьютере. Если камера не работает в WebView, используйте браузер.');
  const page = UIWebViewNode({url: OFFLINE_URL, bridge: true, externalLinks: 'block'}).style({flex: 1});
  let received = false;
  page.onMessage(({data}) => {
    if (!data || typeof data !== 'object') return;
    const d = data as {type?: string; signs?: string; speech?: string};
    if (d.type === 'glossa.offline.ready') {
      status.value = 'Модуль подключён. Включите камеру или микрофон по кнопке.';
      if (initialText) page.postMessage({type: 'glossa.offline.init', text: initialText.slice(0,20000)}).catch(() => {
        status.value = 'Автопередача текста недоступна. Вставьте текст вручную.';
      });
    }
    if (d.type !== 'glossa.offline.result' || received || typeof d.signs !== 'string' || typeof d.speech !== 'string' || d.signs.length > 20000 || d.speech.length > 20000 || !(d.signs.trim() || d.speech.trim())) return;
    received = true;
    onResult({ signs: d.signs.trim(), speech: d.speech.trim() });
    status.value = 'Результат принят в переводчик.';
    Router.pop();
  });
  page.onError(({message}) => {status.value = 'Модуль недоступен: ' + message + '. Запустите START_OFFLINE.bat.';});
  const screen = UIScreen(
    UIColumn(heading('Локальные функции', 'ONNX · Vosk · TTS · видео'), UIText(() => status.value).style(smallText), UIRow(primaryButton('Назад', () => Router.pop()).style({flex: 1}), primaryButton('В браузере', openOfflineBrowser).style({flex: 1})).style({gap: 8})).style({p: 10, gap: 8}),
    page,
  ).style({bgColor: palette.bg, pt: 'safe-top', pb: 'safe-bottom'}).onClose(() => {page.postMessage({type:'glossa.offline.stop'}).catch(() => {});});
  Router.push(screen);
}
