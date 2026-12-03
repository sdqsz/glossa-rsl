/**
 * Anonymous usage telemetry for Glossa.
 *
 * This does not depend on le.codes analytics: the app talks to our own
 * backend at TELEMETRY_URL, so we can count unique installs and measure real
 * time in the app even if the platform dashboard counts differently.
 *
 * Privacy: only a random install id, a random session id, timestamps, app
 * version, platform and event names. No name, phone, email or images.
 */

const TELEMETRY_URL = 'https://193-233-248-218.sslip.io';
const CLIENT_KEY = 'glossa.client_id';
const APP_VERSION = '1.0.0';

const randomId = (prefix: string): string => {
    try {
        if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return prefix + crypto.randomUUID();
    } catch {}
    let out = prefix;
    for (let i = 0; i < 4; i++) out += Math.floor(Math.random() * 0x100000000).toString(16).padStart(8, '0');
    return out;
};

const loadClientId = (): string => {
    try {
        const saved = localStorage.getItem(CLIENT_KEY);
        if (saved) return saved;
        const id = randomId('c_');
        localStorage.setItem(CLIENT_KEY, id);
        return id;
    } catch {
        return randomId('c_');
    }
};

export const clientId = loadClientId();
export const sessionId = randomId('s_');
const startedAt = Date.now();
let started = false;
let ended = false;
let lastScreen = '';

const platform = (): string => {
    try {
        const ua = navigator.userAgent || '';
        if (/Android/i.test(ua)) return 'android';
        if (/iPhone|iPad|iPod/i.test(ua)) return 'ios';
        return 'web';
    } catch {
        return 'unknown';
    }
};

const currentScreen = (): string => {
    try {
        return (globalThis as any).location?.pathname || lastScreen || 'app';
    } catch {
        return 'app';
    }
};

const post = (body: Record<string, any>, beacon = false): void => {
    const payload = JSON.stringify(body);
    try {
        if (beacon && typeof navigator !== 'undefined' && 'sendBeacon' in navigator) {
            navigator.sendBeacon(TELEMETRY_URL + '/session', new Blob([payload], { type: 'application/json' }));
            return;
        }
        void fetch(TELEMETRY_URL + '/session', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: payload,
            keepalive: true,
        }).catch(() => {});
    } catch {}
};

const event = (name: string, extra: Record<string, any> = {}, beacon = false): void => {
    if (ended) return;
    post({
        client: clientId,
        session: sessionId,
        event: name,
        ts: Date.now(),
        screen: currentScreen(),
        platform: platform(),
        version: APP_VERSION,
        ...extra,
    }, beacon);
};

export const recordRecognition = (model: string, frames: number, durationMs: number, ok: boolean, worker = 'unknown'): void => {
    event('recognize', { model, frames, duration_ms: Math.round(durationMs), ok, worker });
};

export const startTelemetry = (): void => {
    if (started) return;
    started = true;
    event('start', { duration_ms: 0 });
    const beat = () => {
        if (!ended && typeof document !== 'undefined' && document.visibilityState === 'visible') {
            event('heartbeat');
        }
    };
    try {
        setInterval(beat, 30000);
    } catch {}
    try {
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'hidden') event('pause', { duration_ms: Date.now() - startedAt }, true);
            else event('resume', { duration_ms: Date.now() - startedAt });
        });
        addEventListener('pagehide', () => {
            event('end', { duration_ms: Date.now() - startedAt }, true);
            ended = true;
        });
    } catch {}
};
