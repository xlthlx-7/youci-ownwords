import type {BatchEnrichmentResult,ExpressionInput,LearningSupport} from './api';
import {joinBatchMarkdownSoftLines,readBatchMarkdownInline,readBatchMarkdownLine,stripBatchMarkdown} from './batch-markdown';

export interface BatchDraft {
  title: string;
  task: string;
  original_text: string;
  plain_original_text?: string;
  sentences: {en: string; zh: string}[];
  issues?: string[];
  scenes?: string[];
  tags?: string[];
  words?: string[];
  learning_support?: LearningSupport|null;
  aiWarnings?: string[];
}

export const BATCH_IMPORT_CHARACTERS = 50_000;
const MAX_ITEMS = 50;
const MAX_SOURCE_PER_ITEM = 5_000;
const MAX_SENTENCES_PER_ITEM = 100;
const MAX_SENTENCES_PER_BATCH = 200;
const MISSING_TRANSLATION = '有一段缺少中英文对照，请补齐。';
const MISSING_ANSWER = '这道题缺少回答，请补齐。';
const NUMBERED = /^(?:[0-9０-９]{1,3}[.．、)）:：](?![0-9０-９])|[一二三四五六七八九十百]+[.．、]|[（(][0-9０-９一二三四五六七八九十百]+[)）]|第\s*[0-9０-９一二三四五六七八九十百]+\s*[题題][.．、:：]?)\s*/u;
const LANGUAGE_LABEL = /^(English(?: answer)?|EN|中文(?:对照|翻译|回答)?|汉语|英文(?:回答|原文)?|英语|Chinese(?: translation)?|ZH)(?:\s*[:：]\s*|\s*$)/iu;
const FINAL_NOTE = /^(?:[#*_\s]*)(?:先练熟第|(?:练习建议|温馨提示|练习提示)(?:\s*[:：]|[*_]*\s*$))/u;
const ENGLISH_SENTENCES = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('en', {granularity: 'sentence'}) : undefined;

interface Heading {index: number; title: string; numbered: boolean; depth?: number; standaloneStrong: boolean}
interface LanguageBlock {language: 'en'|'zh'; text: string; words: string[]}

function strongTerms({text,strong}: ReturnType<typeof readBatchMarkdownInline>, start = 0) {
  return strong.filter(span=>span.end>start)
    .map(span=>text.slice(Math.max(start,span.start),span.end).trim())
    .filter(word=>/[\p{L}\p{N}]/u.test(word));
}

function headingAt(line: string, index: number): Heading | undefined {
  const plain = line.trim();
  if (!plain || FINAL_NOTE.test(plain)) return;
  const {text:cleaned,depth,strong,wrappedInList}=readBatchMarkdownLine(plain,true);
  if (wrappedInList) return;
  const bold=strong.some(span=>span.start===0&&span.end===cleaned.length);
  const numbered = NUMBERED.test(cleaned);
  const bilingualTitle = /^.{1,60}[｜|]\s*[A-Za-z].{1,130}$/u.test(cleaned);
  const title = cleaned.replace(NUMBERED, '').trim();
  if (!title || LANGUAGE_LABEL.test(title) || (!numbered && !depth && !bold && !bilingualTitle)) return;
  return {index,title,numbered,depth,standaloneStrong:!numbered&&!depth&&!bilingualTitle};
}

function blocksFrom(lines: string[]): LanguageBlock[] {
  const blocks: LanguageBlock[] = [];
  let labeled: LanguageBlock['language']|undefined;
  for (const line of joinBatchMarkdownSoftLines(lines)) {
    const formatted=readBatchMarkdownLine(line);
    const label=formatted.text.match(LANGUAGE_LABEL);
    const start=label?.[0].length??0;
    if (label) {
      labeled = /^(?:English|EN\b|英)/iu.test(label[1]) ? 'en' : 'zh';
    }
    const text=formatted.text.slice(start).trim();
    if (!text) continue;
    const han = text.match(/\p{Script=Han}/gu)?.length ?? 0;
    const latin = text.match(/[A-Za-z]/gu)?.length ?? 0;
    const language: LanguageBlock['language'] = labeled ?? (han > 0 && han * 4 >= latin ? 'zh' : 'en');
    labeled = undefined;
    const words=language==='en'?strongTerms(formatted,start):[];
    const current = blocks.at(-1);
    if (current?.language === language) {
      current.text += '\n' + text;
      current.words.push(...words);
    } else blocks.push({language,text,words});
  }
  return blocks;
}

function looksLikeBoldAnswer(title:string) {
  return /[。.!！;；][”’"')）]*$/u.test(title);
}

function findHeadings(lines:string[]) {
  const headings=lines.map(headingAt).filter((value):value is Heading=>!!value);
  return headings.filter((heading,index)=>index===0||!heading.standaloneStrong||!looksLikeBoldAnswer(heading.title));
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
    if (!english.length || !chinese) issues.add(MISSING_TRANSLATION);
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
    issues.add(MISSING_ANSWER);
    sentences.push({en: '', zh: ''});
  }
  const task = heading.title.split(/[｜|]/u).at(-1)?.trim() || heading.title;
  const words=distinctNames(blocks.flatMap(block=>block.words));
  const plain=stripBatchMarkdown(original);
  return {title:heading.title,task,original_text:original,sentences,issues:[...issues],
    ...(plain===original?{}:{plain_original_text:plain}),...(words.length?{words}:{})};
}

export function parseBatchImport(text: string): {items: BatchDraft[]; warning?: string} {
  if (Array.from(text).length > BATCH_IMPORT_CHARACTERS) throw new Error('原稿超过 50,000 字符，请分两次导入。');
  const lines = text.replace(/\r\n?/gu, '\n').split('\n');
  const headings = findHeadings(lines);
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
      && (next?.numbered || next?.standaloneStrong && heading.depth===1 || (next?.depth ?? 0) > heading.depth);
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

export function batchParsingIssues(item: BatchDraft): string[] {
  const missingTranslation=item.sentences.some(({en,zh})=>!en.trim()||!zh.trim());
  const hasAnswer=item.sentences.some(({en,zh})=>en.trim()||zh.trim());
  return (item.issues||[]).filter(issue=>{
    if (issue===MISSING_TRANSLATION) return missingTranslation;
    if (issue===MISSING_ANSWER) return !hasAnswer;
    return true;
  });
}

function distinctNames(values: string[] = [], normalize = (value: string) => value.trim()) {
  const result = new Map<string,string>();
  for (const value of values) {
    const name = normalize(value);
    const key = name.toLowerCase();
    if (name && !result.has(key)) result.set(key,name);
  }
  return [...result.values()];
}

function sceneParts(value: string) {
  return value.split(/[/／]/).map(part=>part.trim());
}

const nameLimits = [
  {key:'scenes',label:'场景',maxItems:10,maxLength:40},
  {key:'tags',label:'表达标签',maxItems:10,maxLength:30},
  {key:'words',label:'高亮词 / 词组',maxItems:20,maxLength:80},
] as const;

export function batchMetadataError(item: BatchDraft): string {
  for (const {key,label,maxItems,maxLength} of nameLimits) {
    const names = distinctNames(item[key],key==='scenes'?name=>sceneParts(name).join(' / '):undefined);
    if (names.length>maxItems || names.some(name=>Array.from(name).length>maxLength)) {
      return `${label}最多 ${maxItems} 项，每项不超过 ${maxLength} 字符。`;
    }
    if (key==='scenes' && names.some(name=>{
      const parts=sceneParts(name);
      return parts.length>2 || parts.some(part=>!part);
    })) return '场景最多两层，请用「/」分隔非空名称。';
  }
  return '';
}

type TargetUsage = LearningSupport['target_usages'][number];
function visibleUsages(item: BatchDraft): TargetUsage[] {
  const words = new Map(distinctNames(item.words).map(word=>[word.toLowerCase(), word]));
  return (item.learning_support?.target_usages||[]).flatMap(usage=>{
    const word = words.get(usage.word.toLowerCase());
    const sentence = item.sentences[usage.sentence_index];
    return word && sentence?.en.trim().includes(usage.quote) ? [{...usage,word}] : [];
  });
}

export function batchHighlightTerms(item: BatchDraft, index: number): string[] {
  const quotes = visibleUsages(item).filter(usage=>usage.sentence_index===index).map(usage=>usage.quote);
  return distinctNames([...(item.words||[]), ...quotes]);
}

export function mergeBatchEnrichment(item: BatchDraft, result: BatchEnrichmentResult): BatchDraft {
  if (!result || !Array.isArray(result.sentences) || result.sentences.length!==item.sentences.length) {
    throw new Error('AI 返回的句数和原稿不一致，请重试这份材料。');
  }
  return normalizeBatchDraftText({
    ...item,
    sentences: item.sentences.map(({en,zh},index)=>({
      en: en.trim()?en:result.sentences[index].en,
      zh: zh.trim()?zh:result.sentences[index].zh,
    })),
    scenes: item.scenes ?? result.scenes,
    tags: item.tags ?? result.tags,
    words: item.words ?? result.words,
    learning_support: result.learning_support,
    aiWarnings: result.warnings,
  });
}

export function withBatchSentences(item: BatchDraft, sentences: BatchDraft['sentences']): BatchDraft {
  const draft={...item,sentences};
  const support=item.learning_support;
  if (!support || !sentences.length) return {...draft,learning_support:null};
  if (sentences.length===item.sentences.length && sentences.every((sentence,index)=>
    sentence.en===item.sentences[index].en && sentence.zh===item.sentences[index].zh)) return draft;

  function currentIndex(previousIndex: number) {
    const sameRow=sentences.indexOf(item.sentences[previousIndex]);
    // The editor keeps untouched row objects. With the same row count, a new object is an edit in place.
    return sameRow>=0?sameRow:sentences.length===item.sentences.length?previousIndex:-1;
  }
  const targetUsages=support.target_usages.flatMap(usage=>{
    const sentence_index=currentIndex(usage.sentence_index);
    return sentences[sentence_index]?.en.trim().includes(usage.quote)?[{...usage,sentence_index}]:[];
  });
  const chunks=support.chunks.flatMap(chunk=>{
    const sentence_index=currentIndex(chunk.sentence_index);
    return sentences[sentence_index]?.en.trim().includes(chunk.text)?[{...chunk,sentence_index}]:[];
  });
  const outline_zh=sentences.map(sentence=>sentence.zh.trim()).filter(Boolean).slice(0,30).map(text=>Array.from(text).slice(0,500).join(''));
  if (!chunks.length && targetUsages.length) {
    const usage=targetUsages[0];
    const sentence=sentences[usage.sentence_index];
    if (sentence.zh.trim()) chunks.push({
      sentence_index:usage.sentence_index,text:usage.quote,meaning_zh:Array.from(sentence.zh.trim()).slice(0,1000).join(''),
    });
  }
  return {
    ...draft,
    learning_support: chunks.length&&outline_zh.length ? {
      ...support,outline_zh,paragraphs:[sentences.map((_,index)=>index)],
      chunks,target_usages:targetUsages,
    } : null,
  };
}

export function normalizeBatchDraftText<T extends BatchDraft>(item: T): T {
  const plainInline=(text:string)=>readBatchMarkdownInline(text).text.trim();
  const words=(item.words??[]).map(plainInline);
  const sentences=item.sentences.map(sentence=>{
    const english=readBatchMarkdownInline(sentence.en);
    words.push(...strongTerms(english));
    const en=english.text.trim(),zh=plainInline(sentence.zh);
    return en===sentence.en&&zh===sentence.zh?sentence:{en,zh};
  });
  return {
    ...item,...withBatchSentences(item,sentences),
    title:readBatchMarkdownLine(item.title,true).text.trim(),task:plainInline(item.task),
    plain_original_text:stripBatchMarkdown(item.original_text),
    ...(item.words!==undefined||words.length?{words:distinctNames(words)}:{}),
  };
}

export function batchExpressionInput(item: BatchDraft): ExpressionInput {
  const learning_support=item.learning_support?{
    ...item.learning_support,target_usages:visibleUsages(item),
  }:null;
  return {
    source:'custom',title:item.title.trim(),task:item.task.trim(),original_text:(item.plain_original_text??item.original_text).trim(),
    scenes:distinctNames(item.scenes,name=>sceneParts(name).join(' / ')),tags:distinctNames(item.tags),words:distinctNames(item.words),
    sentences:item.sentences.map(({en,zh})=>({en:en.trim(),zh:zh.trim()})),
    ...(learning_support?{learning_support}:{}),
  };
}
