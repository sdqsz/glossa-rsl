/**
 * Coverage statistics computed at runtime: how many of the 160 reference
 * sentences the assembler reproduces word for word.
 */
import { LESSONS } from '../data/lessons';
import { assemble } from '../core/glossa-core';
import { matchesReference } from './glosses';

export interface Stats {
  exact: number;
  total: number;
  percent: number;
}

let cached: Stats | null = null;

export function corpusStats(): Stats {
  if (!cached) {
    let exact = 0;
    for (const lesson of LESSONS) {
      if (matchesReference(assemble(lesson.tokens).text, lesson.title)) exact++;
    }
    cached = {
      exact,
      total: LESSONS.length,
      percent: Math.round((exact / LESSONS.length) * 1000) / 10,
    };
  }
  return cached;
}
