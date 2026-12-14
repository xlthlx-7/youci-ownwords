import type {PracticeSummary} from './api';
export function PracticeStatus({summary,compact=false}:{summary?:PracticeSummary|null;compact?:boolean}){
 if(summary===null)return null;
 const value=summary||{level:1,chinese_count:0,english_count:0};
 return <div className={'practice-summary '+(compact?'compact-summary':'')}><div className="practice-level-row">{!compact&&<span>熟练度</span>}<span className={'level-badge level-'+value.level} role="img" aria-label={'熟练度 '+value.level+' 档，共 3 档'}><svg viewBox="0 0 24 20" className="level-icon" aria-hidden="true">{[0,1,2].map(i=><rect key={i} x={2+i*8} y={12-i*5} width={5} height={6+i*5} rx="1.4" fill="currentColor" opacity={i<value.level?1:.18}/>)}</svg><strong>{value.level}</strong></span></div><p className="practice-counts">中-英 {value.chinese_count} 次 · 英-英 {value.english_count} 次</p></div>
}
