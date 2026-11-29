/**
 * Input helpers: turn a typed line of glosses into signs, and show what the
 * old word-by-word rendering would have produced.
 */
import { normalise } from '../core/glossa-core';

/**
 * "мать/мама мыть чашка" -> [["мать","мама"], ["мыть"], ["чашка"]]
 * Alternatives of one sign are separated by "/", signs by spaces or commas.
 */
export function parseGlossLine(text: string): string[][] {
  const cleaned = (text || '').replace(/[\n\r]+/g, ' ');
  const words = cleaned.split(/[\s,.;:!?]+/).filter(Boolean);
  const signs: string[][] = [];
  for (const word of words) {
    const alts = word
      .split(/[\/|]/)
      .map((part) => part.trim())
      .filter(Boolean);
    if (alts.length) signs.push(alts);
  }
  return signs;
}

/** The naive rendering the app used before: glosses joined by spaces. */
export function naiveText(signs: string[][]): string {
  return signs.map((alts) => alts[0]).join(' ');
}

/** Comparison key: case, ё, punctuation and extra spaces are ignored. */
export function comparable(text: string): string {
  return normalise(text).replace(/\s+/g, ' ').trim();
}

export function matchesReference(assembled: string, reference: string): boolean {
  return comparable(assembled) === comparable(reference);
}
