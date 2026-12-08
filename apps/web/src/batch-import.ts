export interface BatchDraft {
  title: string;
  task: string;
  original_text: string;
  sentences: {en: string; zh: string}[];
  issues?: string[];
}

export const BATCH_IMPORT_CHARACTERS = 50_000;
const MAX_ITEMS = 50;
const MAX_SOURCE_PER_ITEM = 5_000;
const MAX_SENTENCES_PER_ITEM = 100;
const MAX_SENTENCES_PER_BATCH = 200;
const NUMBERED = /^(?:[0-9０-９]{1,3}[.．、)）:：](?![0-9０-９])|[一二三四五六七八九十百]+[.．、]|[（(][0-9０-９一二三四五六七八九十百]+[)）]|第\s*[0-9０-９一二三四五六七八九十百]+\s*[题題][.．、:：]?)\s*/u;
const LANGUAGE_LABEL = /^(English(?: answer)?|EN|中文(?:对照|翻译|回答)?|汉语|英文(?:回答|原文)?|英语|Chinese(?: translation)?|ZH)(?:\s*[:：]\s*|\s*$)/iu;
const FINAL_NOTE = /^(?:[#*_\s]*)(?:先练熟第|(?:练习建议|温馨提示|练习提示)(?:\s*[:：]|[*_]*\s*$))/u;
const ENGLISH_SENTENCES = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('en', {granularity: 'sentence'}) : undefined;

interface Heading {index: number; title: string; numbered: boolean; depth?: number}
interface LanguageBlock {language: 'en'|'zh'; text: string}

function headingAt(line: string, index: number): Heading | undefined {
  const plain = line.trim();
  if (!plain || plain.startsWith('>') || FINAL_NOTE.test(plain)) return;
  const depth = plain.match(/^(#{1,6})\s+/u)?.[1].length;
  const bold = /^(?:\*\*.+\*\*|__.+__)$/u.test(plain);
  const cleaned = plain.replace(/^#{1,6}\s+/u, '').replace(/^(?:\*\*|__)(.*)(?:\*\*|__)$/u, '$1').trim();
  const numbered = NUMBERED.test(cleaned);
  const bilingualTitle = /^.{1,60}[｜|]\s*[A-Za-z].{1,130}$/u.test(cleaned);
  const title = cleaned.replace(NUMBERED, '').trim();
  if (!title || LANGUAGE_LABEL.test(title) || (!numbered && !depth && !bold && !bilingualTitle)) return;
  return {index, title, numbered, depth};
}

function blocksFrom(lines: string[]): LanguageBlock[] {
  const blocks: LanguageBlock[] = [];
  let labeled: LanguageBlock['language']|undefined;
  for (const line of lines) {
    let text = line.trim().replace(/^>\s?/u, '');
    const plain = text.replace(/\*\*/gu, '');
    const label = plain.match(LANGUAGE_LABEL);
    if (label) {
      labeled = /^(?:English|EN\b|英)/iu.test(label[1]) ? 'en' : 'zh';
      text = plain.slice(label[0].length).trim();
    }
    if (!text) continue;
    const han = text.match(/\p{Script=Han}/gu)?.length ?? 0;
    const latin = text.match(/[A-Za-z]/gu)?.length ?? 0;
    const language: LanguageBlock['language'] = labeled ?? (han > 0 && han * 4 >= latin ? 'zh' : 'en');
    labeled = undefined;
    const current = blocks.at(-1);
    if (current?.language === language) current.text += '\n' + text;
    else blocks.push({language, text});
  }
  return blocks;
}

function englishSentences(text: string): string[] {
  if (!text.trim()) return [];
  if (ENGLISH_SENTENCES) return Array.from(ENGLISH_SENTENCES.segment(text), part => part.segment.trim()).filter(Boolean);
  return text.split(/(?<=[.!?])\s+(?=[A-Z“"'])/u).map(part => part.trim()).filter(Boolean);
}

function splitAt(text: string, boundaries: number[]): string[] {
  let start = 0;
  return [...boundaries, text.length].map(end => {
    const piece = text.slice(start, end).trim();
    start = end;
    return piece;
  });
}

function chineseSentences(text: string, english: string[]): {pieces: string[]; inferred: boolean} | undefined {
  if (!text) return;
  if (english.length === 1) return {pieces: [text], inferred: false};

  // Pick ordered boundaries near proportional English lengths. Prefer periods to commas and list separators.
  const bounds = Array.from(text.matchAll(/[。！？!?；;：:，,、]+[”’」』）)]*/gu), part => ({
    end: part.index + part[0].length,
    penalty: /[。！？!?]/u.test(part[0]) ? 0 : /[、]/u.test(part[0]) ? 14 : /[，,]/u.test(part[0]) ? 8 : 4,
  })).filter(part => part.end < text.length && /[\p{L}\p{N}]/u.test(text.slice(part.end)));
  const whole = bounds.filter(bound => bound.penalty === 0).map(bound => bound.end);
  if (whole.length === english.length - 1) return {pieces: splitAt(text, whole), inferred: false};
  if (bounds.length < english.length - 1) return;
  const lengths = english.map(sentence => sentence.match(/[\p{L}\p{N}]+/gu)?.length || 1);
  const total = lengths.reduce((sum, length) => sum + length, 0);
  const previousLayers: number[][] = [];
  let costs: number[] | undefined;
  let spoken = 0;
  for (let split = 0; split < english.length - 1; split++) {
    spoken += lengths[split];
    const target = text.length * spoken / total;
    let bestEarlier = -1;
    const previous: number[] = [];
    const next: number[] = [];
    for (const [index, boundary] of bounds.entries()) {
      if (costs && index > 0 && Number.isFinite(costs[index - 1])
          && (bestEarlier === -1 || costs[index - 1] < costs[bestEarlier])) bestEarlier = index - 1;
      const earlierCost = costs ? (bestEarlier === -1 ? Infinity : costs[bestEarlier]) : 0;
      next.push(earlierCost + Math.abs(boundary.end - target) + boundary.penalty);
      previous.push(bestEarlier);
    }
    previousLayers.push(previous);
    costs = next;
  }
  if (!costs) return;
  const finalCosts = costs;
  let position = finalCosts.reduce((best, cost, index) => cost < finalCosts[best] ? index : best, 0);
  const endpoints: number[] = [];
  for (let layer = previousLayers.length - 1; layer >= 0; layer--) {
    endpoints.push(bounds[position].end);
    position = previousLayers[layer][position];
  }
  return {pieces: splitAt(text, endpoints.reverse()), inferred: true};
}

function draftFrom(heading: Heading, lines: string[]): BatchDraft {
  const original = lines.join('\n').trim();
  if (Array.from(original).length > MAX_SOURCE_PER_ITEM) {
    throw new Error(`「${heading.title}」超过 5,000 字符，请先分成两道题。`);
  }
  const blocks = blocksFrom(lines.slice(1));
  const issues = new Set<string>();
  const sentences: BatchDraft['sentences'] = [];
  for (let index = 0; index < blocks.length; index++) {
    const first = blocks[index];
    const second = blocks[index + 1];
    const english = englishSentences(first.language === 'en' ? first.text : second?.text ?? '');
    if (sentences.length + Math.max(1, english.length) > MAX_SENTENCES_PER_ITEM) {
      throw new Error(`「${heading.title}」超过 100 句，请先分成两道题。`);
    }
    const chinese = first.language === 'zh' ? first.text : second?.text ?? '';
    if (second) index++;
    if (!english.length || !chinese) issues.add('有一段缺少中英文对照，请补齐。');
    if (!english.length) {
      sentences.push({en: '', zh: chinese});
      continue;
    }
    const paired = chineseSentences(chinese, english);
    if (chinese && !paired) issues.add('有一段无法按标点逐句配对，中文原段落保留在第一句，请调整。');
    else if (paired?.inferred) {
      issues.add('中英句数不同，已按中文标点分配，请核对每句对照。');
    }
    sentences.push(...english.map((en, position) => ({en, zh: paired?.pieces[position] ?? (position === 0 ? chinese : '')})));
  }
  if (!sentences.length) {
    issues.add('这道题缺少回答，请补齐。');
    sentences.push({en: '', zh: ''});
  }
  const task = heading.title.split(/[｜|]/u).at(-1)?.trim() || heading.title;
  return {title: heading.title, task, original_text: original, sentences, issues: [...issues]};
}

export function parseBatchImport(text: string): {items: BatchDraft[]; warning?: string} {
  if (Array.from(text).length > BATCH_IMPORT_CHARACTERS) throw new Error('原稿超过 50,000 字符，请分两次导入。');
  const lines = text.replace(/\r\n?/gu, '\n').split('\n');
  const headings = lines.map(headingAt).filter((value): value is Heading => !!value);
  if (!headings.length) throw new Error('请用编号或 Markdown 标题分开每道题，例如「1. 自我介绍」。');

  const items: BatchDraft[] = [];
  let skipped = lines.slice(0, headings[0].index).some(line => line.trim());
  let totalSentences = 0;
  for (const [index, heading] of headings.entries()) {
    const next = headings[index + 1];
    let section = lines.slice(heading.index, next?.index ?? lines.length);
    const note = section.findIndex((line, position) => position > 0 && FINAL_NOTE.test(line));
    if (note >= 0) {
      skipped = true;
      section = section.slice(0, note);
    }
    const outerTitle = index === 0 && heading.depth && !heading.numbered
      && (next?.numbered || (next?.depth ?? 0) > heading.depth);
    if (outerTitle && !blocksFrom(section.slice(1)).some(block => block.language === 'en')) {
      skipped = true;
      continue;
    }
    const item = draftFrom(heading, section);
    items.push(item);
    totalSentences += item.sentences.length;
    if (items.length > MAX_ITEMS) throw new Error('一次最多导入 50 道题，请分批导入。');
    if (totalSentences > MAX_SENTENCES_PER_BATCH) throw new Error('一次最多保存 200 句，请分批导入。');
  }
  if (!items.length) throw new Error('未找到带回答的题目，请检查原稿。');
  return {items, warning: skipped ? '已略过题目外的总标题或说明。' : undefined};
}
