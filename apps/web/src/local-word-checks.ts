import type {WordMatch} from './training-api';

const WORD = /[\p{L}\p{N}]+(?:['’‘][\p{L}\p{N}]+)*/gu;
const CONTRACTIONS = new Map([
  ["can't", ['can', 'not']],
  ["won't", ['will', 'not']],
  ["shan't", ['shall', 'not']],
]);
const SUFFIXES = [["n't", 'not'], ["'m", 'am'], ["'re", 'are'], ["'ve", 'have'], ["'ll", 'will']];

function words(text: string): string[] {
  return text.normalize('NFKC').match(WORD) ?? [];
}

function parts(word: string): string[] {
  const value = word.toLowerCase().replace(/[’‘]/gu, "'").replace(/ß/gu, 'ss').replace(/ς/gu, 'σ');
  const contraction = CONTRACTIONS.get(value);
  if (contraction) return contraction;
  for (const [suffix, expansion] of SUFFIXES) {
    if (value.length > suffix.length && value.endsWith(suffix)) {
      return [value.slice(0, -suffix.length), expansion];
    }
  }
  return [value];
}

function countParts(parts: string[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const part of parts) counts.set(part, (counts.get(part) ?? 0) + 1);
  return counts;
}

/** Compare locally using the same word-count and contraction rules as sentence feedback. */
export function localWordChecks(reference: string, answer: string): WordMatch[] {
  const available = countParts(words(answer).flatMap(parts));
  if (!available.size) return [];

  return words(reference).map(text => {
    const required = [...countParts(parts(text))];
    const spoken = required.every(([part, count]) => (available.get(part) ?? 0) >= count);
    if (spoken) {
      for (const [part, count] of required) available.set(part, available.get(part)! - count);
    }
    return {text, spoken};
  });
}
