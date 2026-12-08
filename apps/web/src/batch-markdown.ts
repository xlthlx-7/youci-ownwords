interface Span { start: number; end: number }
interface InlineText { text: string; strong: Span[] }

const INLINE = /\\(?<escaped>[\p{P}\p{S}])|(?<!`)(?<ticks>`+)(?!`)(?<code>.*?)(?<!`)\k<ticks>(?!`)|(?<![A-Za-z0-9*])(?<star>\*{1,3})(?![\s*])(?<starText>.+?)(?<![\\\s])\k<star>(?![A-Za-z0-9*])|(?<![A-Za-z0-9_])(?<underscore>_{1,3})(?![\s_])(?<underscoreText>.+?)(?<![\\\s])\k<underscore>(?![A-Za-z0-9_])/gu;
const THEMATIC_BREAK=/^(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/u;
const FENCE=/^(?:`{3,}|~{3,})(?:\s*[\w+-]+)?\s*$/u;

function inlineText(value: string): InlineText {
  const strong: Span[] = [];
  let text = '';
  let cursor = 0;
  for (const match of value.matchAll(INLINE)) {
    text += value.slice(cursor, match.index);
    cursor = match.index + match[0].length;
    const {escaped,code,star,starText,underscore,underscoreText} = match.groups!;
    if (escaped!==undefined || code!==undefined) {
      text += escaped ?? code;
      continue;
    }
    const start = text.length;
    const inside = inlineText(starText ?? underscoreText);
    text += inside.text;
    if ((star ?? underscore).length>=2) strong.push({start,end:text.length});
    else strong.push(...inside.strong.map(span=>({start:start+span.start,end:start+span.end})));
  }
  return {text:text+value.slice(cursor),strong};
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
  return text.replace(/\r\n?/gu,'\n').split('\n').map(line=>readBatchMarkdownLine(line).text).join('\n').trim();
}
