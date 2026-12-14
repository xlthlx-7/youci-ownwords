import type {ReactNode} from 'react';
import type {WordMatch} from '../training-api';
import {VisibleTarget} from '../review/VisibleTarget';
import {HighlightedText} from '../HighlightedText';

export function ReferenceComparison({text,words=[],terms,links=[]}:{text:string;words?:WordMatch[];terms:string[];links?:string[]}){
 if(!text&&!words.length)return null;
 const original=text||words.map(word=>word.text).join(' ');
 const tokens=Array.from(original.matchAll(/[\p{L}\p{N}]+(?:['’‘][\p{L}\p{N}]+)*/gu));
 const aligned=tokens.length===words.length&&tokens.every(([token],i)=>token.normalize('NFKC')===words[i].text);
 let cursor=0;
 const parts:ReactNode[]=[];
 if(aligned)for(const [index,match] of tokens.entries()){
  if(words[index].spoken)continue;
  const offset=match.index;
  parts.push(original.slice(cursor,offset),<span key={offset} className="comparison-missing"><span className="sr-only">未说到 </span>{match[0]}</span>);
  cursor=offset+match[0].length;
 }
 parts.push(original.slice(cursor));
 return <details className="review-comparison" open><summary>原文对照</summary><p className="english">
  <VisibleTarget ids={links} source="sentence">{cursor>0?parts:<HighlightedText text={original} terms={terms}/>}</VisibleTarget>
 </p></details>;
}
