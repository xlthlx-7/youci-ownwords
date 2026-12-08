interface Span { start: number; end: number }
interface InlineText { text: string; strong: Span[] }

const STAR_PAIR = /(?:\\\*\\\*|\\\*\*|\*\\\*|\*\*)/.source;
const CODE = /(?<!`)(?<ticks>`+)(?!`)(?<code>.*?)(?<!`)\k<ticks>(?!`)/.source;
const ESCAPE = /\\(?<escaped>[\p{P}\p{S}])/u.source;
const SOFT_CONTENT = /(?:[^\n]|\n(?![\t ]*(?:>[\t ]*)*(?:$|\n|#{1,6}[\t ]|(?:[-+*]|[0-9]+[.)])[\t ]|(?:English(?: answer)?|Chinese(?: translation)?|EN|ZH|中文(?:对照|翻译|回答)?|英文(?:回答|原文)?|英语|汉语)[\t ]*[:：])))+?/.source;

function inlinePattern(content: string) {
  const strong = String.raw`(?<![\\*])${STAR_PAIR}(?![\s*])(?<strongStar>${content})(?<![\\\s])${STAR_PAIR}(?!\*)`;
  const padded = String.raw`(?<![\\*])${STAR_PAIR}[\t ]*(?![\s*])(?<paddedStar>${content})${STAR_PAIR}(?![\p{L}\p{N}*])`;
  const star = String.raw`(?<![A-Za-z0-9*])(?<star>\*{1,3})(?![\s*])(?<starText>${content})(?<![\\\s])\k<star>(?![A-Za-z0-9*])`;
  const underscore = String.raw`(?<![A-Za-z0-9_])(?<underscore>_{1,3})(?![\s_])(?<underscoreText>${content})(?<![\\\s])\k<underscore>(?![A-Za-z0-9_])`;
  return new RegExp([CODE, strong, padded, ESCAPE, star, underscore].join('|'), 'giu');
}

const INLINE = inlinePattern('.+?');
const SOFT_INLINE = inlinePattern(SOFT_CONTENT);
const THEMATIC_BREAK=/^(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/u;
const FENCE=/^(?:`{3,}|~{3,})(?:\s*[\w+-]+)?\s*$/u;

export function readBatchMarkdownInline(value: string): InlineText {
  const lines=value.replace(/\r\n?/gu,'\n').split('\n');
  return inlineText(lines.length===1?value:joinBatchMarkdownSoftLines(lines).join('\n'));
}

function inlineText(value: string): InlineText {
  const spans: Span[] = [];
  let text = '';
  let cursor = 0;
  for (const match of value.matchAll(INLINE)) {
    text += value.slice(cursor, match.index);
    cursor = match.index + match[0].length;
    const {escaped,code,strongStar,paddedStar,star,starText,underscore,underscoreText} = match.groups!;
    if (escaped!==undefined || code!==undefined) {
      text += escaped ?? code;
      continue;
    }
    const strong = strongStar ?? paddedStar;
    const start = text.length;
    const inside = inlineText(strong?.trim() ?? starText ?? underscoreText);
    text += inside.text;
    if (strong !== undefined || (star ?? underscore).length>=2) spans.push({start,end:text.length});
    else spans.push(...inside.strong.map(span=>({start:start+span.start,end:start+span.end})));
  }
  return {text:text+value.slice(cursor),strong:spans};
}

export function joinBatchMarkdownSoftLines(lines: string[]): string[] {
  const source = lines.join('\n');
  let text = '';
  let cursor = 0;
  for (const match of source.matchAll(SOFT_INLINE)) {
    const {strongStar,paddedStar,star,underscore} = match.groups!;
    if (!match[0].includes('\n') || strongStar === undefined && paddedStar === undefined && (star ?? underscore ?? '').length<2) continue;
    text += source.slice(cursor, match.index) + match[0].replace(/[\t ]*\n[\t ]*(?:>[\t ]*)*/gu, ' ');
    cursor = match.index + match[0].length;
  }
  return (text+source.slice(cursor)).split('\n');
}

export function readBatchMarkdownLine(line: string, keepOrdered = false) {
  const raw = line.trim();
  const unquoted = raw.replace(/^(?:>\s*)+/u, '');
  const unbulleted = unquoted.replace(/^[-+*][\t ]+/u, '');
  const heading = unbulleted.match(/^(#{1,6})(?:\s+|$)/u);
  const content = heading ? unbulleted.slice(heading[0].length).replace(/\s+#+$/u, '') : unbulleted;
  const visible = keepOrdered ? content : content.replace(/^[0-9]{1,9}[.)][\t ]+/u, '');
  const inline = THEMATIC_BREAK.test(unquoted)||FENCE.test(unquoted) ? {text:'',strong:[]} : inlineText(visible);
  return {...inline,depth:heading?.[1].length,wrappedInList:raw!==unquoted||unquoted!==unbulleted};
}

export function stripBatchMarkdown(text: string): string {
  const lines = joinBatchMarkdownSoftLines(text.replace(/\r\n?/gu,'\n').split('\n'));
  return lines.map(line=>readBatchMarkdownLine(line).text).join('\n').trim();
}
