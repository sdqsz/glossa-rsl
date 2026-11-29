/**
 * Glossa Core — RSL gloss -> coherent Russian sentence assembler.
 *
 * A sign recogniser returns isolated glosses ("мама", "мыть", "чашка").
 * Printed one by one they read "мама мыть чашка"; this module assembles
 * "Мама моет чашку." — with cases, agreement, prepositions, conjunctions
 * and punctuation restored.
 *
 * Pipeline
 *   1. normalise signs, expand alternatives ("мать/мама", "смотреть; видеть")
 *   2. lexical lookup (curated lexicon + suffix heuristics for unknown signs)
 *   3. shallow parse: parts of speech (Viterbi over a small POS grammar),
 *      clause segmentation
 *   4. role assignment: subject, object, destination, location, instrument,
 *      time adverbial, predicate, attribute, question, negation
 *   5. morphology: case / number / gender, verb person, tense, aspect, imperative
 *   6. linearisation: prepositions, conjunctions, punctuation, capitalisation
 *
 * Dependency free and deterministic. The Java port (GlossaEngine.java)
 * implements exactly the same rules over the same generated lexicon.
 */

import { LEXICON_TSV } from './lexicon.data';

export type Pos = 'n' | 'v' | 'adj' | 'adv' | 'det' | 'pron' | 'q' | 'part' | 'interj' | 'conj' | 'prep';
export type Case = 'nom' | 'gen' | 'dat' | 'acc' | 'ins' | 'prep';
export type Number = 'sg' | 'pl';

export interface Entry {
  gloss: string;
  pos: Pos;
  lemma: string;
  g?: 'm' | 'f' | 'n';
  decl?: number;
  anim?: boolean;
  loc?: 'в' | 'на';
  dir?: 'в' | 'на';
  advLoc?: string;
  dirAdv?: string;
  timeAdv?: string;
  forms?: Record<string, string>;
  pres?: string[];
  past?: string[];
  imp?: string;
  frame?: 'acc' | 'dat' | 'ins';
  perf?: string;
  impf?: string;
  kind?: 'hard' | 'soft';
  pred?: string;
  tag?: string;
  alias?: string;
  person?: number;
  plural?: boolean;
  fixed?: string;
  neg?: boolean;
  guessed?: true;
}

export interface AssembleOptions {
  tense?: 'present' | 'past' | 'future';
  politeness?: 'auto' | 'singular' | 'plural';
}

export interface TokenTrace {
  gloss: string;
  lemma: string;
  pos: Pos;
  role: string;
  form: string;
  guessed?: boolean;
}

export interface Assembly {
  text: string;
  tokens: TokenTrace[];
  warnings: string[];
}

const VOWELS = 'аеёиоуыэюя';
const VELARS_AND_SIBILANTS = 'жшчщцкгх';

/* ------------------------------------------------------------------ */
/* Lexicon                                                             */
/* ------------------------------------------------------------------ */

const FIELDS = [
  'gloss', 'pos', 'lemma', 'g', 'decl', 'anim', 'loc', 'dir', 'advLoc', 'dirAdv',
  'timeAdv', 'forms', 'pres', 'past', 'imp', 'frame', 'perf', 'impf', 'kind', 'pred', 'tag',
  'alias', 'person', 'plural', 'fixed', 'neg',
];

/** Case folding, ё folding, punctuation removal, whitespace collapsing. */
export function normalise(text: string): string {
  return (text || '')
    .toLowerCase()
    .replace(/ё/g, 'е')
    .replace(/[«»"'`]/g, '')
    .replace(/[.,!?;:()]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function parseTsv(tsv: string): Map<string, Entry> {
  const map = new Map<string, Entry>();
  const pending: Entry[] = [];
  for (const line of tsv.split('\n')) {
    if (!line.trim() || line.startsWith('#')) continue;
    const parts = line.split('\t');
    const raw: Record<string, string> = {};
    for (let i = 0; i < FIELDS.length && i < parts.length; i++) {
      if (parts[i] !== '') raw[FIELDS[i]] = parts[i];
    }
    if (!raw.gloss) continue;
    const e: Entry = { gloss: raw.gloss, pos: (raw.pos || 'n') as Pos, lemma: raw.lemma || raw.gloss };
    if (raw.g === 'm' || raw.g === 'f' || raw.g === 'n') e.g = raw.g;
    if (raw.decl) e.decl = Number(raw.decl);
    if (raw.anim === '1') e.anim = true;
    if (raw.loc === 'в' || raw.loc === 'на') e.loc = raw.loc;
    if (raw.dir === 'в' || raw.dir === 'на') e.dir = raw.dir;
    if (raw.advLoc) e.advLoc = raw.advLoc;
    if (raw.dirAdv) e.dirAdv = raw.dirAdv;
    if (raw.timeAdv) e.timeAdv = raw.timeAdv;
    if (raw.forms) {
      e.forms = {};
      for (const pair of raw.forms.split(';')) {
        const idx = pair.indexOf('=');
        if (idx > 0) e.forms[pair.slice(0, idx)] = pair.slice(idx + 1);
      }
    }
    if (raw.pres) e.pres = raw.pres.split(',');
    if (raw.past) e.past = raw.past.split(',');
    if (raw.imp) e.imp = raw.imp;
    if (raw.frame === 'acc' || raw.frame === 'dat' || raw.frame === 'ins') e.frame = raw.frame;
    if (raw.perf) e.perf = raw.perf;
    if (raw.impf) e.impf = raw.impf;
    if (raw.kind === 'hard' || raw.kind === 'soft') e.kind = raw.kind;
    if (raw.pred) e.pred = raw.pred;
    if (raw.tag) e.tag = raw.tag;
    if (raw.alias) e.alias = raw.alias;
    if (raw.person) e.person = Number(raw.person);
    if (raw.plural === '1') e.plural = true;
    if (raw.fixed) e.fixed = raw.fixed;
    if (raw.neg === '1') e.neg = true;
    if (e.alias) pending.push(e);
    else map.set(normalise(raw.gloss), e);
  }
  // aliases never shadow a real entry (ё is folded, so «тёплый»/«теплый» share a key)
  for (const e of pending) {
    const key = normalise(e.gloss);
    if (map.has(key) || normalise(e.alias!) === key) continue;
    map.set(key, e);
  }
  return map;
}

const LEXICON = parseTsv(LEXICON_TSV);

function lookup(word: string): Entry | undefined {
  let e = LEXICON.get(normalise(word));
  let guard = 0;
  while (e && e.alias && guard++ < 8) e = LEXICON.get(normalise(e.alias));
  return e;
}

/** Suffix heuristics for signs outside the curated lexicon. */
export function guess(word: string): Entry {
  const w = normalise(word);
  const base: Entry = { gloss: w, lemma: w, pos: 'n', guessed: true };
  if (/(ться|ть)$/.test(w)) return Object.assign(base, { pos: 'v' as Pos, tag: 'unknown-verb' });
  if (/(ый|ий|ой|ая|яя|ое|ее|ые|ие)$/.test(w)) {
    return Object.assign(base, { pos: 'adj' as Pos, kind: /(ий|яя|ее|ие)$/.test(w) ? 'soft' : 'hard', g: 'm' as const });
  }
  if (/[ая]$/.test(w)) return Object.assign(base, { g: 'f' as const, decl: 1 });
  if (/[ое]$/.test(w)) return Object.assign(base, { g: 'n' as const, decl: 2 });
  if (/ь$/.test(w)) return Object.assign(base, { g: 'f' as const, decl: 3 });
  if (/[бвгджзклмнпрстфхцчшщ]$/.test(w)) return Object.assign(base, { g: 'm' as const, decl: 2 });
  return base;
}

/* ------------------------------------------------------------------ */
/* Morphology                                                          */
/* ------------------------------------------------------------------ */

function isVowel(ch: string): boolean {
  return VOWELS.includes(ch);
}

function nounStem(e: Entry): string {
  const l = e.lemma;
  const decl = e.decl ?? 2;
  if (decl === 1 || decl === 3) return l.slice(0, -1);
  if (e.g === 'n') return l.slice(0, -1);
  return l;
}

export function nounForm(e: Entry, c: Case, num: Number): string {
  const forms = e.forms || {};
  if (num === 'pl') {
    if (c === 'nom' && forms.pl) return forms.pl;
    if (c === 'gen' && forms.genPl) return forms.genPl;
    if (forms[`pl_${c}`]) return forms[`pl_${c}`] as string;
  } else if (forms[c]) {
    return forms[c] as string;
  }
  if ((e.decl ?? 2) === 0) return e.lemma;

  const stem = nounStem(e);
  const decl = e.decl ?? 2;

  if (num === 'pl') {
    if (decl === 1) {
      if (c === 'nom') return stem + (e.lemma.endsWith('я') ? 'и' : VELARS_AND_SIBILANTS.includes(stem.slice(-1)) ? 'и' : 'ы');
      if (c === 'gen') return stem;
      if (c === 'acc') return e.anim ? nounForm(e, 'gen', 'pl') : nounForm(e, 'nom', 'pl');
      if (c === 'dat') return stem + 'ам';
      if (c === 'ins') return stem + 'ами';
      return stem + 'ах';
    }
    if (decl === 3) {
      if (c === 'nom' || c === 'acc') return stem + 'и';
      if (c === 'gen') return stem + 'ей';
      if (c === 'dat') return stem + 'ям';
      if (c === 'ins') return stem + 'ями';
      return stem + 'ях';
    }
    const neut = e.g === 'n';
    const soft = stem.endsWith('ь') || (neut && stem.endsWith('и'));
    if (c === 'nom') {
      if (neut) return stem + (soft ? 'я' : 'а');
      return stem + (soft || VELARS_AND_SIBILANTS.includes(stem.slice(-1)) ? 'и' : 'ы');
    }
    if (c === 'gen') {
      if (neut) return stem;
      return stem + (soft ? 'ей' : 'ов');
    }
    if (c === 'acc') return e.anim ? nounForm(e, 'gen', 'pl') : nounForm(e, 'nom', 'pl');
    if (c === 'dat') return stem + 'ам';
    if (c === 'ins') return stem + 'ами';
    return stem + 'ах';
  }

  if (decl === 1) {
    const soft = e.lemma.endsWith('я');
    if (c === 'nom') return e.lemma;
    if (c === 'gen') return stem + (soft || VELARS_AND_SIBILANTS.includes(stem.slice(-1)) ? 'и' : 'ы');
    if (c === 'dat') return stem + 'е';
    if (c === 'acc') return stem + (soft ? 'ю' : 'у');
    if (c === 'ins') return stem + (soft ? 'ей' : 'ой');
    return stem + 'е';
  }
  if (decl === 3) {
    if (c === 'nom' || c === 'acc') return e.lemma;
    if (c === 'ins') return stem + 'ью';
    return stem + 'и';
  }
  const neut = e.g === 'n';
  const soft = e.lemma.endsWith('ь') || (neut && e.lemma.endsWith('е'));
  const st = neut ? stem : e.lemma;
  if (c === 'nom') return e.lemma;
  if (c === 'acc') return e.anim ? nounForm(e, 'gen', 'sg') : e.lemma;
  if (c === 'gen') return st + (soft ? 'я' : 'а');
  if (c === 'dat') return st + (soft ? 'ю' : 'у');
  if (c === 'ins') return st + (soft ? 'ем' : 'ом');
  return st + 'е';
}

export function adjectiveStem(e: Entry): string {
  return e.lemma.replace(/(ый|ий|ой|ая|яя|ое|ее|ые|ие)$/, '');
}

export function adjectiveForm(e: Entry, c: Case, num: Number, g: 'm' | 'f' | 'n'): string {
  const stem = adjectiveStem(e);
  const soft = e.kind === 'soft';
  if (num === 'pl') {
    if (c === 'nom' || c === 'acc') return stem + (soft ? 'ие' : 'ые');
    if (c === 'gen') return stem + (soft ? 'их' : 'ых');
    if (c === 'dat') return stem + (soft ? 'им' : 'ым');
    if (c === 'ins') return stem + (soft ? 'ими' : 'ыми');
    return stem + (soft ? 'их' : 'ых');
  }
  if (c === 'nom') {
    if (g === 'f') return stem + 'ая';
    if (g === 'n') return stem + (soft ? 'ее' : 'ое');
    return stem + (soft ? 'ий' : 'ый');
  }
  if (c === 'acc') {
    if (g === 'f') return stem + 'ую';
    if (g === 'n') return stem + (soft ? 'ее' : 'ое');
    return stem + (soft ? 'ий' : 'ый');
  }
  if (c === 'gen') return stem + (soft ? 'его' : 'ого');
  if (c === 'dat') return stem + (soft ? 'ему' : 'ому');
  if (c === 'ins') return stem + (soft ? 'им' : 'ым');
  return stem + (soft ? 'ем' : 'ом');
}

const PERSON_ENDINGS_1 = ['ю', 'ешь', 'ет', 'ем', 'ете', 'ют'];
const PERSON_ENDINGS_2 = ['ю', 'ишь', 'ит', 'им', 'ите', 'ят'];

function infinitiveStem(e: Entry): string {
  return e.lemma.replace(/ть$/, '');
}

export function presentForm(e: Entry, person: number): string {
  if (e.pres && e.pres.length >= 6) return e.pres[person - 1];
  const stem = infinitiveStem(e);
  const second = /ить$/.test(e.lemma);
  return stem + (second ? PERSON_ENDINGS_2 : PERSON_ENDINGS_1)[person - 1];
}

export function pastForm(e: Entry, num: Number, g: 'm' | 'f' | 'n'): string {
  if (e.past && e.past.length >= 4) {
    if (num === 'pl') return e.past[3];
    return g === 'f' ? e.past[1] : g === 'n' ? e.past[2] : e.past[0];
  }
  const stem = infinitiveStem(e);
  if (num === 'pl') return stem + 'ли';
  return stem + (g === 'f' ? 'ла' : g === 'n' ? 'ло' : 'л');
}

export function imperativeForm(e: Entry, plural: boolean): string {
  let base = e.imp;
  if (!base) {
    const stem = infinitiveStem(e);
    base = /[ая]$/.test(e.lemma) || isVowel(stem.slice(-1)) ? stem + 'й' : stem + 'и';
  }
  return plural ? base + 'те' : base;
}

/* ------------------------------------------------------------------ */
/* Part-of-speech tagging                                              */
/* ------------------------------------------------------------------ */

const TRANSITIONS: Record<string, number> = {
  '^>adv': 2.2, '^>n': 3.6, '^>pron': 3.4, '^>det': 1.4, '^>part': 1.6,
  '^>interj': 2.4, '^>q': 1.8, '^>v': 1.2, '^>adj': 1.0, '^>conj': 0.4,

  'n>v': 5.6, 'n>n': 2.4, 'n>adj': 0.6, 'n>adv': 1.6, 'n>part': 1.2,
  'n>pron': 0.8, 'n>q': 0.8, 'n>interj': -2.4, 'n>conj': 0.6, 'n>det': 0.4,
  'pron>v': 5.4, 'pron>det': 1.6, 'pron>n': 1.2, 'pron>adv': 1.4, 'pron>part': 1.0,
  'pron>q': 0.6, 'pron>interj': -1.6, 'pron>conj': 0.4, 'pron>adj': 0.2,
  'det>n': 5.6, 'det>adj': 1.6, 'det>v': 0.2, 'det>adv': 0.2, 'det>part': 0.2,
  'det>pron': 0.2, 'det>q': 0.2, 'det>interj': -2.0, 'det>conj': 0.2,
  'adj>n': 5.6, 'adj>adj': 0.6, 'adj>v': 1.2, 'adj>adv': 0.6, 'adj>part': 0.4,
  'adj>pron': 0.2, 'adj>q': 0.2, 'adj>interj': -2.0, 'adj>conj': 0.4, 'adj>det': 0.2,
  'v>n': 4.2, 'v>adv': 2.4, 'v>v': 2.6, 'v>part': 1.4, 'v>q': 1.0,
  'v>pron': 2.0, 'v>adj': 0.8, 'v>interj': 0.6, 'v>conj': 1.2, 'v>det': 0.4,
  'adv>n': 2.2, 'adv>v': 3.4, 'adv>adj': 2.4, 'adv>adv': 1.2, 'adv>pron': 1.6,
  'adv>part': 1.2, 'adv>q': 1.2, 'adv>interj': -1.2, 'adv>conj': 0.6, 'adv>det': 0.6,
  'part>v': 4.4, 'part>n': 1.2, 'part>adj': 1.0, 'part>adv': 1.2, 'part>pron': 1.2,
  'part>q': 1.2, 'part>interj': 0.6, 'part>conj': 0.6, 'part>det': 0.4, 'part>part': 0.4,
  'q>v': 3.2, 'q>pron': 3.2, 'q>n': 2.4, 'q>adv': 2.2, 'q>part': 1.4,
  'q>adj': 0.8, 'q>det': 0.8, 'q>q': 1.6, 'q>interj': -1.4, 'q>conj': 0.4,
  'interj>n': 2.4, 'interj>v': 1.6, 'interj>part': 1.0, 'interj>adv': 1.0,
  'interj>pron': 1.0, 'interj>q': 0.8, 'interj>adj': 0.2, 'interj>conj': 0.4,
  'interj>interj': -2.0, 'interj>det': -1.0,
  'conj>n': 2.0, 'conj>v': 2.0, 'conj>pron': 1.6, 'conj>q': 1.0,
  'conj>adv': 1.4, 'conj>adj': 1.0, 'conj>part': 1.0, 'conj>conj': 0.2,
  'conj>interj': 0.4, 'conj>det': 0.4,
};

const ALTERNATIVE_PENALTY = 0.55;

interface Tok {
  index: number;
  alts: string[];
  entries: Entry[];
  pos?: Pos;
  entry?: Entry;
  role?: string;
  case?: Case;
  num?: Number;
  prep?: string;
  form?: string;
  guessed?: boolean;
  clause?: number;
}

interface Clause {
  tokens: Tok[];
  imperative: boolean;
  colon: boolean;
  link: '' | 'и' | 'а' | 'но' | 'contrast';
}

function expandAlternatives(sign: string | string[]): string[] {
  const raw = Array.isArray(sign) ? sign : [sign];
  const out: string[] = [];
  for (const label of raw) {
    for (const part of String(label).split(/[\/;]/)) {
      const word = normalise(part);
      if (word && !out.includes(word)) out.push(word);
    }
  }
  return out;
}

function candidatesFor(alts: string[]): Entry[] {
  const out: Entry[] = [];
  for (const alt of alts) {
    const e = lookup(alt);
    if (!e) continue;
    const copy = Object.assign({}, e, { gloss: alt });
    if (!out.some((x) => x.pos === copy.pos && x.lemma === copy.lemma && !!x.neg === !!copy.neg)) out.push(copy);
  }
  if (!out.length && alts.length) out.push(guess(alts[0]));
  return out;
}

function transition(prev: Pos | '^', next: Pos): number {
  return TRANSITIONS[`${prev}>${next}`] ?? -0.4;
}

function tagPos(tokens: Tok[]): void {
  const n = tokens.length;
  const best: number[][] = [];
  const back: number[][] = [];
  for (let i = 0; i < n; i++) {
    best.push(tokens[i].entries.map(() => -Infinity));
    back.push(tokens[i].entries.map(() => 0));
  }
  for (let c = 0; c < tokens[0].entries.length; c++) {
    best[0][c] = transition('^', tokens[0].entries[c].pos) - ALTERNATIVE_PENALTY * c;
  }
  for (let i = 1; i < n; i++) {
    for (let c = 0; c < tokens[i].entries.length; c++) {
      const cur = tokens[i].entries[c].pos;
      for (let p = 0; p < tokens[i - 1].entries.length; p++) {
        const prev = tokens[i - 1].entries[p].pos;
        const score = best[i - 1][p] + transition(prev, cur) - ALTERNATIVE_PENALTY * c;
        if (score > best[i][c]) {
          best[i][c] = score;
          back[i][c] = p;
        }
      }
    }
  }
  let end = 0;
  for (let c = 1; c < tokens[n - 1].entries.length; c++) {
    if (best[n - 1][c] > best[n - 1][end]) end = c;
  }
  const chosen = new Array<number>(n).fill(0);
  chosen[n - 1] = end;
  for (let i = n - 1; i > 0; i--) chosen[i - 1] = back[i][chosen[i]];
  for (let i = 0; i < n; i++) {
    const e = tokens[i].entries[chosen[i]];
    tokens[i].entry = e;
    tokens[i].pos = e.pos;
    tokens[i].guessed = e.guessed;
  }
}

/**
 * "Папа на работе": when the last sign is ambiguous between a locative noun
 * and a verb, and the noun is the sign's first listed reading, a locative
 * statement is the more likely intent.
 */
function preferLocativeTail(tokens: Tok[]): void {
  if (tokens.length < 2) return;
  const last = tokens[tokens.length - 1];
  if (last.pos !== 'v') return;
  const candidates = candidatesFor(last.alts);
  const verbIndex = candidates.findIndex((e) => e.pos === 'v');
  const nounIndex = candidates.findIndex((e) => e.pos === 'n' && !!e.loc);
  if (nounIndex < 0 || nounIndex > verbIndex) return;
  if (!tokens.slice(0, -1).some((t) => t.pos === 'n' || t.pos === 'pron')) return;
  last.entry = candidates[nounIndex];
  last.pos = 'n';
}

/* ------------------------------------------------------------------ */
/* Segmentation                                                        */
/* ------------------------------------------------------------------ */

const TIME_WORDS = new Set(['сегодня', 'завтра', 'вчера', 'сейчас']);

function isTimeNoun(t: Tok): boolean {
  return t.pos === 'n' && !!t.entry?.timeAdv;
}

function isAdverbialNoun(t: Tok): boolean {
  return t.pos === 'n' && !!t.entry?.advLoc;
}

function genderOf(t: Tok): 'm' | 'f' | 'n' {
  return t.entry?.g || 'm';
}

function segment(tokens: Tok[]): Clause[] {
  const clauses: Clause[] = [];
  let cur: Tok[] = [];
  let link: Clause['link'] = '';

  const flush = (nextLink: Clause['link']) => {
    if (cur.length) {
      clauses.push({ tokens: cur, imperative: false, colon: false, link: clauses.length ? link : '' });
      cur = [];
    }
    link = nextLink;
  };

  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.pos === 'conj' && cur.length) {
      flush(t.entry!.lemma === 'но' ? 'но' : t.entry!.lemma === 'а' ? 'а' : 'и');
      continue;
    }
    const hasVerb = cur.some((x) => x.pos === 'v');
    const nextIsVerb = i + 1 < tokens.length && tokens[i + 1].pos === 'v';
    const newSubject = hasVerb && (t.pos === 'pron' || (t.pos === 'n' && t.entry?.anim === true)) && nextIsVerb;
    if (newSubject) flush('contrast');
    cur.push(t);
  }
  if (cur.length) clauses.push({ tokens: cur, imperative: false, colon: false, link: clauses.length ? link : '' });
  return clauses.filter((c) => c.tokens.length > 0);
}

/* ------------------------------------------------------------------ */
/* Roles                                                               */
/* ------------------------------------------------------------------ */

function findSubject(tokens: Tok[], limit: number): Tok[] {
  const group: Tok[] = [];
  for (let i = 0; i < limit; i++) {
    const t = tokens[i];
    if (t.pos === 'q' || t.pos === 'part' || t.pos === 'interj') continue;
    if (t.pos === 'n' || t.pos === 'pron') {
      if (isTimeNoun(t) || isAdverbialNoun(t)) continue;
      if (!group.length) {
        group.push(t);
        continue;
      }
      const last = group[group.length - 1];
      const people = group[0].pos === 'pron' || group[0].entry?.anim === true;
      const nextPeople = t.pos === 'pron' || t.entry?.anim === true;
      if (group.length < 2 && last.index + 1 === t.index && people && nextPeople) group.push(t);
      else break;
    } else if (t.pos === 'adj' || t.pos === 'det') {
      continue;
    } else {
      break;
    }
  }
  return group;
}

function agreeAdjectives(tokens: Tok[]): void {
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.role === 'attribute') {
      const noun = tokens.slice(i + 1).find((x) => x.pos === 'n');
      if (!noun) continue;
      t.case = noun.case || 'nom';
      t.num = noun.num || 'sg';
      t.form = adjectiveForm(t.entry!, t.case, t.num, genderOf(noun));
      continue;
    }
    if (t.role === 'predicative') {
      t.form = t.entry!.pred || t.entry!.lemma;
      continue;
    }
    if (t.pos === 'det' && t.role === 'determiner') {
      const noun = tokens.slice(i + 1).find((x) => x.pos === 'n');
      if (noun) {
        t.case = noun.case || 'nom';
        t.num = noun.num || 'sg';
      }
    }
  }
}

function dativeExperiencer(tokens: Tok[]): void {
  for (let i = 1; i < tokens.length; i++) {
    const prev = tokens[i - 1];
    const cur = tokens[i];
    if ((cur.role === 'predicative' || cur.role === 'predicative-adverb') && prev.pos === 'pron') {
      prev.role = 'experiencer';
      prev.case = 'dat';
    }
  }
}

function assignNominal(tokens: Tok[]): void {
  const hasQuestion = tokens.some((t) => t.pos === 'q');
  const subject = findSubject(tokens, tokens.length);
  for (const s of subject) {
    s.role = 'subject';
    s.case = 'nom';
    s.num = 'sg';
  }
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.role === 'subject') continue;
    if (t.pos === 'q') {
      t.role = 'question';
      continue;
    }
    if (t.pos === 'part') {
      t.role = t.entry!.tag === 'negation' ? 'negation' : 'particle';
      continue;
    }
    if (t.pos === 'interj') {
      t.role = 'interjection';
      continue;
    }
    if (t.pos === 'adv') {
      t.role = t.entry!.tag === 'time' ? 'time' : 'predicative-adverb';
      continue;
    }
    if (t.pos === 'adj') {
      const nextNoun = tokens.slice(i + 1).find((x) => x.pos === 'n' && !isTimeNoun(x));
      t.role = nextNoun ? 'attribute' : 'predicative';
      continue;
    }
    if (t.pos === 'det') {
      t.role = 'determiner';
      continue;
    }
    if (t.pos === 'n' && hasQuestion) {
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
    if (t.pos === 'pron' && hasQuestion) {
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
    if (t.pos === 'n') {
      if (t.entry!.timeAdv && i + 1 < tokens.length) {
        t.role = 'time';
        t.form = t.entry!.timeAdv;
        continue;
      }
      if (t.entry!.advLoc) {
        t.role = 'adverbial';
        t.form = t.entry!.advLoc;
        continue;
      }
      if (t.entry!.loc && !hasQuestion) {
        t.role = 'location';
        t.prep = t.entry!.loc;
        t.case = 'prep';
        continue;
      }
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
    if (t.pos === 'pron') {
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
  }
}

function assignVerbal(clause: Clause, tokens: Tok[], options: AssembleOptions): void {
  const firstVerb = tokens.findIndex((t) => t.pos === 'v');
  const subject = findSubject(tokens, firstVerb < 0 ? tokens.length : firstVerb);
  const hasSubject = subject.length > 0;
  const subjectPlural = subject.length > 1;
  for (const s of subject) {
    s.role = 'subject';
    s.case = 'nom';
    s.num = 'sg';
  }
  const subjectPron = subject.find((s) => s.pos === 'pron');
  const subjectPerson = subjectPron ? subjectPron.entry!.person ?? 3 : 3;
  const pronPlural = subjectPron?.entry?.plural === true;
  const agreePlural = subjectPlural || pronPlural;
  const agreePerson = subjectPlural ? 6 : pronPlural ? subjectPerson + 3 : subjectPerson;
  const subjectGender = hasSubject ? genderOf(subject[0]) : 'm';

  let tense: 'present' | 'past' | 'future' = options.tense || 'present';
  for (const t of tokens) {
    if (t.entry?.tag === 'time' || TIME_WORDS.has(t.entry?.lemma || '')) {
      if (t.entry!.lemma === 'вчера') tense = 'past';
      else if (t.entry!.lemma === 'завтра') tense = 'future';
    }
  }

  const verbCount = tokens.filter((t) => t.pos === 'v').length;
  const onlyVerbs = tokens.every((t) => t.pos === 'v' || t.pos === 'part');
  const leadingParticles = tokens.slice(0, firstVerb).every((t) => t.pos === 'part' || t.pos === 'interj');
  const imperative = !hasSubject && (firstVerb === 0 || leadingParticles || tokens.length === 1 || onlyVerbs);
  clause.imperative = imperative;

  const startsWithTime = (tokens[0].pos === 'adv' && tokens[0].entry?.tag === 'time') || isTimeNoun(tokens[0]);
  const infinitive = !hasSubject && !imperative && startsWithTime && verbCount >= 1;

  // "Мать пошла стирать": motion verb + purpose infinitive is reported in the past
  const purposeAt = tokens.findIndex(
    (t, i) => t.pos === 'v' && i > 0 && tokens[i - 1].pos === 'v' && tokens[i - 1].entry?.tag === 'motion',
  );
  if (purposeAt > 0 && tense === 'present') tense = 'past';

  // speech verb introducing direct speech: "Учитель говорит: смотрите и слушайте"
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.pos === 'v' && t.entry!.tag === 'speech') {
      const rest = tokens.slice(i + 1);
      const restVerbs = rest.filter((x) => x.pos === 'v');
      if (restVerbs.length && !rest.some((x) => x.pos === 'n')) {
        clause.colon = true;
        for (const x of restVerbs) x.role = 'imperative';
      }
    }
  }

  const hasQuestion = tokens.some((t) => t.pos === 'q');
  let predicateSeen = false;
  let lastVerb: Tok | null = null;

  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.role === 'subject') continue;
    if (t.role === 'imperative' && t.pos === 'v') {
      t.form = imperativeForm(t.entry!, clause.colon);
      continue;
    }
    if (t.pos === 'q') {
      t.role = 'question';
      continue;
    }
    if (t.pos === 'part') {
      t.role = t.entry!.tag === 'negation' ? 'negation' : 'particle';
      continue;
    }
    if (t.pos === 'interj') {
      t.role = 'interjection';
      continue;
    }
    if (t.pos === 'det') {
      t.role = 'determiner';
      continue;
    }
    if (t.pos === 'adv') {
      t.role = t.entry!.tag === 'time' ? 'time' : t.entry!.tag === 'direction' ? 'direction' : 'adverbial';
      continue;
    }
    if (t.pos === 'adj') {
      const nextNoun = tokens.slice(i + 1).find((x) => x.pos === 'n');
      t.role = nextNoun ? 'attribute' : 'predicative';
      continue;
    }
    if (t.pos === 'v') {
      let entry = t.entry!;
      // "Ребёнок учится в школе": a place instead of an object makes "учить" reflexive
      if (entry.lemma === 'учить' && !predicateSeen) {
        const nextNoun = tokens.slice(i + 1).find((x) => x.pos === 'n');
        const place = nextNoun && (nextNoun.entry!.loc || nextNoun.entry!.tag === 'place');
        if (place) {
          const reflexive = lookup('учиться');
          if (reflexive) entry = reflexive;
        }
      }
      if (imperative && entry.perf) {
        const perfective = lookup(entry.perf);
        if (perfective) entry = perfective;
      }
      if (purposeAt - 1 === i && entry.perf && tense === 'past') {
        const perfective = lookup(entry.perf);
        if (perfective) entry = perfective;
      }
      // present tense cannot host a perfective verb: use the imperfective pair
      if (tense === 'present' && !imperative && entry.impf) {
        const imperfective = lookup(entry.impf);
        if (imperfective) entry = imperfective;
      }
      t.entry = entry;
      const role = imperative ? 'imperative' : predicateSeen ? 'predicate2' : 'predicate';
      if (role === 'imperative') {
        const polite = tokens.slice(i + 1).some((x) => x.pos === 'q');
        t.role = 'imperative';
        t.form = imperativeForm(entry, clause.colon || polite || options.politeness === 'plural');
        predicateSeen = true;
        lastVerb = t;
        continue;
      }
      t.role = role;
      predicateSeen = true;
      lastVerb = t;
      if (infinitive || (purposeAt === i && tense === 'past')) {
        t.role = 'infinitive';
        t.form = entry.lemma;
      } else if (tense === 'past') {
        t.form = pastForm(entry, agreePlural ? 'pl' : 'sg', subjectGender);
      } else if (tense === 'future') {
        t.form = (agreePlural ? 'будут ' : 'будет ') + entry.lemma;
      } else {
        t.form = presentForm(entry, agreePerson);
      }
      continue;
    }
    if (t.pos === 'n' && hasQuestion) {
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
    if (t.pos === 'pron' && hasQuestion) {
      t.role = 'topic';
      t.case = 'nom';
      continue;
    }
    if (t.pos === 'n') {
      if (t.entry!.timeAdv && i + 1 < tokens.length) {
        t.role = 'time';
        t.form = t.entry!.timeAdv;
        continue;
      }
      if (t.role) continue;
      if (!predicateSeen) {
        if (t.entry!.advLoc) {
          t.role = 'adverbial';
          t.form = t.entry!.advLoc;
        } else if (t.entry!.loc) {
          t.role = 'location';
          t.prep = t.entry!.loc;
          t.case = 'prep';
        } else {
          t.role = 'object';
          t.case = 'acc';
        }
        continue;
      }
      if (t.entry!.timeAdv && predicateSeen) {
        t.role = 'time';
        t.form = t.entry!.timeAdv;
        continue;
      }
      const verbEntry = lastVerb?.entry;
      const tag = verbEntry?.tag;
      if (tag === 'motion') {
        if (t.entry!.dirAdv) {
          t.role = 'direction';
          t.form = t.entry!.dirAdv;
        } else if (t.entry!.tag === 'transport') {
          t.role = 'instrument';
          t.prep = 'на';
          t.case = 'prep';
        } else {
          t.role = 'destination';
          t.prep = t.entry!.dir || t.entry!.loc || 'в';
          t.case = 'acc';
        }
      } else if (verbEntry?.frame === 'acc') {
        t.role = 'object';
        t.case = 'acc';
      } else if (verbEntry?.frame === 'dat') {
        t.role = 'object';
        t.case = 'dat';
      } else if ((tag === 'state' || tag === 'activity') && t.entry!.loc) {
        t.role = 'location';
        t.prep = t.entry!.loc;
        t.case = 'prep';
      } else {
        t.role = 'object';
        t.case = verbEntry?.frame === 'ins' ? 'ins' : 'acc';
      }
      continue;
    }
    if (t.pos === 'pron') {
      t.role = 'object';
      const give = lastVerb?.entry?.lemma === 'дать' || lastVerb?.entry?.lemma === 'давать';
      t.case = give || lastVerb?.entry?.frame === 'dat' ? 'dat' : 'acc';
      continue;
    }
  }
}

function assignRoles(clause: Clause, options: AssembleOptions): void {
  const tokens = clause.tokens;
  if (!tokens.some((t) => t.pos === 'v')) assignNominal(tokens);
  else assignVerbal(clause, tokens, options);
  agreeAdjectives(tokens);
  dativeExperiencer(tokens);
}

/* ------------------------------------------------------------------ */
/* Linearisation                                                       */
/* ------------------------------------------------------------------ */

function nounSurface(t: Tok): string {
  const e = t.entry!;
  if (t.form) return t.form;
  if (t.role === 'time') return e.timeAdv || e.lemma;
  const form = nounForm(e, t.case || 'nom', t.num || 'sg');
  return t.prep ? `${t.prep} ${form}` : form;
}

function pronounSurface(t: Tok): string {
  const e = t.entry!;
  const key = t.case || 'nom';
  if (e.forms && e.forms[key]) return e.forms[key] as string;
  return e.lemma;
}

function determinerSurface(t: Tok, next: Tok | null): string {
  const e = t.entry!;
  const forms = e.forms || {};
  const c = t.case || 'nom';
  const num = t.num || 'sg';
  if (num === 'pl') return forms.pl || e.lemma;
  if (c === 'nom') {
    const g = next && next.pos === 'n' ? genderOf(next) : 'm';
    return g === 'f' ? forms.f || e.lemma : g === 'n' ? forms.n || e.lemma : e.lemma;
  }
  if (c === 'acc') {
    const g = next && next.pos === 'n' ? genderOf(next) : 'm';
    return g === 'f' ? forms.fAcc || forms.f || e.lemma : forms.gen || e.lemma;
  }
  return forms[c] || e.lemma;
}

function surface(t: Tok, next: Tok | null): string {
  const e = t.entry!;
  switch (t.pos) {
    case 'n':
      return nounSurface(t);
    case 'pron':
      return pronounSurface(t);
    case 'det':
      return determinerSurface(t, next);
    case 'adj':
      return t.role === 'predicative' ? e.pred || e.lemma : t.form || adjectiveForm(e, t.case || 'nom', t.num || 'sg', 'm');
    case 'v':
      return (e.neg ? 'не ' : '') + (t.form || e.lemma);
    default:
      return e.lemma;
  }
}

function capitalize(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

function realizeClause(clause: Clause, tokens: Tok[]): string {
  const out: string[] = [];
  let prev: Tok | null = null;
  let seenSubject = false;
  let seenPredicate = false;
  let seenImperative = false;
  let seenQuestion = false;
  let suppressConjunction = false;

  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    const next = i + 1 < tokens.length ? tokens[i + 1] : null;
    if (t.pos === 'v' && t.entry!.lemma === 'просить' && prev?.role === 'imperative' && i === tokens.length - 1) {
      out.push(', прошу');
      prev = t;
      continue;
    }
    if (t.role === 'subject' && seenSubject) out.push('и');
    if ((t.role === 'predicate' || t.role === 'predicate2') && seenPredicate && !suppressConjunction) out.push('и');
    if (t.role === 'imperative' && seenImperative && !suppressConjunction) out.push('и');
    if (t.role === 'question') {
      if (prev?.role === 'imperative') out.push(',');
      if (prev?.role === 'question') out.push('и');
      else if (seenQuestion && prev && (prev.pos === 'pron' || prev.pos === 'n')) out.push('и');
      seenQuestion = true;
    }
    if (t.role === 'time' && (prev?.role === 'predicative' || prev?.role === 'predicative-adverb')) out.push(', а');
    if (t.entry?.lemma === 'потом' && next?.pos === 'v') {
      out.push(', потом');
      prev = t;
      suppressConjunction = true;
      continue;
    }
    if (t.role === 'object' && prev?.role === 'interjection') out.push(',');

    out.push(surface(t, next));
    if (t.role === 'subject') seenSubject = true;
    if (t.role === 'predicate' || t.role === 'predicate2') {
      seenPredicate = true;
      suppressConjunction = false;
    }
    if (t.role === 'imperative') seenImperative = true;
    prev = t;
  }

  let text = out.join(' ');

  if (clause.colon) {
    const speech = tokens.find((t) => t.pos === 'v' && t.entry!.tag === 'speech');
    if (speech) {
      const word = speech.form || speech.entry!.lemma;
      const idx = text.indexOf(word);
      if (idx >= 0) {
        const after = idx + word.length;
        text = text.slice(0, after) + ':' + text.slice(after);
        for (const imp of tokens.filter((x) => x.role === 'imperative')) {
          const w = imp.form || imp.entry!.lemma;
          if (!w.endsWith('те')) text = text.split(w).join(imperativeForm(imp.entry!, true));
        }
      }
    }
  }
  return text;
}

/* ------------------------------------------------------------------ */
/* Public API                                                          */
/* ------------------------------------------------------------------ */

const IDIOMS: Array<{ pattern: string[]; text: string }> = [
  { pattern: ['как', 'дело'], text: 'Как дела' },
  { pattern: ['как', 'работа'], text: 'Как дела' },
];

function applyPunctuation(raw: string, isQuestion: boolean): string {
  let text = raw
    .replace(/\s+/g, ' ')
    .replace(/\s+([,.?!:;])/g, '$1')
    .replace(/,\s*(,|\.|\?)/g, '$1')
    .replace(/\s*,/g, ',')
    .trim();
  if (!text) return text;
  if (!/[.!?]$/.test(text)) text += isQuestion ? '?' : '.';
  return text;
}

export function assemble(signs: Array<string | string[]>, options: AssembleOptions = {}): Assembly {
  const warnings: string[] = [];
  const tokens: Tok[] = [];
  signs.forEach((sign, index) => {
    const alts = expandAlternatives(sign);
    if (!alts.length) return;
    tokens.push({ index, alts, entries: candidatesFor(alts) });
  });
  if (!tokens.length) return { text: '', tokens: [], warnings: ['нет входных жестов'] };

  // ---- one isolated sign is a dictionary entry, not an utterance ----
  if (tokens.length === 1) {
    const only = tokens[0];
    const entry = only.entries[0];
    const trace: TokenTrace = {
      gloss: only.alts[0],
      lemma: entry.lemma,
      pos: entry.pos,
      role: 'gloss',
      form: entry.lemma,
      guessed: entry.guessed || undefined,
    };
    return {
      text: capitalize(entry.lemma),
      tokens: [trace],
      warnings: entry.guessed ? [`жест «${only.alts[0]}» отсутствует в словаре`] : [],
    };
  }

  // ---- idioms ----
  const key = tokens.map((t) => t.alts[0]).join(' ');
  const idiom = IDIOMS.find((x) => x.pattern.join(' ') === key);
  if (idiom) {
    const traces: TokenTrace[] = tokens.map((t) => ({
      gloss: t.alts[0],
      lemma: t.entries[0].lemma,
      pos: t.entries[0].pos,
      role: 'idiom',
      form: t.entries[0].lemma,
    }));
    return { text: idiom.text + '?', tokens: traces, warnings: [] };
  }

  tagPos(tokens);
  preferLocativeTail(tokens);

  const clauses = segment(tokens);
  const rendered: string[] = [];
  clauses.forEach((clause, index) => {
    assignRoles(clause, options);
    const text = realizeClause(clause, clause.tokens);
    const link = clause.link;
    const prefix =
      index === 0
        ? ''
        : link === 'contrast'
          ? ', а '
          : link === 'и'
            ? ', и '
            : link === 'а'
              ? ', а '
              : link === 'но'
                ? ', но '
                : ', ';
    rendered.push(prefix + text);
    for (const t of clause.tokens) t.clause = index;
  });

  const isQuestion = tokens.some((t) => t.pos === 'q');
  const text = applyPunctuation(capitalize(rendered.join('').trim()), isQuestion);

  const traces: TokenTrace[] = tokens.map((t) => ({
    gloss: t.alts[0],
    lemma: t.entry?.lemma || t.alts[0],
    pos: (t.pos || 'n') as Pos,
    role: t.role || 'unknown',
    form: t.form || surface(t, null),
    guessed: t.guessed || undefined,
  }));

  for (const t of tokens) {
    if (t.guessed) warnings.push(`жест «${t.alts[0]}» отсутствует в словаре — применены правила`);
  }

  return { text, tokens: traces, warnings };
}

/** Convenience helper: assemble a sentence and return only the text. */
export function assembleText(signs: Array<string | string[]>): string {
  return assemble(signs).text;
}
