function highlightPattern(terms:string[],flags:string){
 const candidates=[...new Set(terms.filter(t=>t.trim()).map(t=>t.trim()))].sort((a,b)=>b.length-a.length);
 if(!candidates.length)return null;
 const escaped=candidates.map(t=>t.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
 return new RegExp('(?<![\\p{L}\\p{N}_])('+escaped.join('|')+')(?![\\p{L}\\p{N}_])',flags);
}
export function containsHighlight(text:string,terms:string[]){
 return highlightPattern(terms,'iu')?.test(text)??false;
}
/** Render text nodes only. Quotes from validated references also support inflected phrases. */
export function HighlightedText({text,terms=[]}:{text:string;terms?:string[]}){
 const regex=highlightPattern(terms,'giu');
 if(!regex)return <>{text}</>;
 const pieces=[];let last=0;
 for(const match of text.matchAll(regex)){const at=match.index!;pieces.push(text.slice(last,at),<mark className="word-emphasis" key={at}>{match[0]}</mark>);last=at+match[0].length}
 pieces.push(text.slice(last));return <>{pieces}</>;
}
