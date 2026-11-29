/**
 * Human readable names for the syntactic roles the assembler assigns.
 * The role names come from glossa-core.ts (TokenTrace.role).
 */
const ROLE_LABELS: Record<string, string> = {
  subject: 'подлежащее',
  predicate: 'сказуемое',
  predicate2: 'сказуемое',
  imperative: 'побуждение',
  infinitive: 'инфинитив',
  object: 'дополнение',
  destination: 'куда',
  direction: 'направление',
  location: 'где',
  instrument: 'транспорт',
  time: 'время',
  adverbial: 'обстоятельство',
  attribute: 'определение',
  determiner: 'притяжательное',
  predicative: 'сказуемое-прилагательное',
  'predicative-adverb': 'сказуемое-наречие',
  'predicative-noun': 'именная часть',
  question: 'вопрос',
  negation: 'отрицание',
  particle: 'частица',
  interjection: 'междометие',
  topic: 'тема',
  experience: 'носитель состояния',
  experiencer: 'носитель состояния',
  gloss: 'словарная форма',
  idiom: 'устойчивое выражение',
  unknown: 'не разобрано',
};

const POS_LABELS: Record<string, string> = {
  n: 'сущ.',
  v: 'глаг.',
  adj: 'прил.',
  adv: 'нареч.',
  det: 'мест.',
  pron: 'мест.',
  q: 'вопрос',
  part: 'част.',
  interj: 'межд.',
  conj: 'союз',
  prep: 'предлог',
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] || role;
}

export function posLabel(pos: string): string {
  return POS_LABELS[pos] || pos;
}
