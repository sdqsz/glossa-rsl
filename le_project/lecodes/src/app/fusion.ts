// Port of Android Fusion.java and SignSequence.java. Times in milliseconds.
type Sample = {
    start: number;
    end: number;
    text: string;
    confidence: number;
};
const confidence = (n: number) => Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : 0;
export class Fusion {
    signs: Sample[] = [];
    speechEvents: Sample[] = [];
    clear() { this.signs = []; this.speechEvents = []; }
    sign(text: string, at: number, c = 1) { if (text.trim())
        this.signs.push({ start: at, end: at, text: text.trim(), confidence: confidence(c) }); }
    speech(text: string, start: number, end: number, c = 1) { text = text.replace(/\[неразборчиво\]/g, '').trim(); if (text)
        this.speechEvents.push({ start, end: Math.max(start, end), text, confidence: confidence(c) }); }
    groups() { return this.signs.map(s => [s.text]); }
    render(split = false) {
        const join = (xs: Sample[]) => xs.map(x => x.text).join(' ');
        if (split || !this.speechEvents.length)
            return join(this.signs);
        if (!this.signs.length)
            return join(this.speechEvents);
        const matches: (Sample | null)[] = this.speechEvents.map(() => null);
        const combined: Sample[] = [];
        for (const g of this.signs) {
            let match = -1, best = Infinity;
            this.speechEvents.forEach((s, i) => { if (g.start < s.start - 2500 || g.start > s.end + 2500)
                return; const dist = Math.max(s.start - g.start, g.start - s.end, 0); if (dist < best) {
                best = dist;
                match = i;
            } });
            if (match < 0)
                combined.push(g);
            else if (!matches[match] || g.confidence > matches[match]!.confidence)
                matches[match] = g;
        }
        this.speechEvents.forEach((s, i) => { const g = matches[i]; combined.push(!g || s.text.includes(' ') || .8 * s.confidence >= .2 * g.confidence ? s : g); });
        return join(combined.sort((a, b) => a.start - b.start));
    }
}
export class SignSequence {
    private pending = '';
    private last = '';
    private at = 0;
    private gap = -1;
    private hits = 0;
    reset() { this.pending = ''; this.last = ''; this.at = 0; this.gap = -1; this.hits = 0; }
    observe(prediction: string, c: number, threshold: number, now: number) { const word = (prediction || '').trim().toLowerCase().replace(/ё/g, 'е'); if (!word || ['no', '---', 'unknown'].includes(word) || !Number.isFinite(c) || c < threshold) {
        this.pending = '';
        this.hits = 0;
        if (this.gap < 0)
            this.gap = now;
        if (now - this.gap >= 1200)
            this.last = '';
        return false;
    } this.gap = -1; if (word !== this.pending || now - this.at > 2300) {
        this.pending = word;
        this.hits = 1;
    }
    else
        this.hits++; this.at = now; if (this.hits < 2 || word === this.last)
        return false; this.last = word; return true; }
}
