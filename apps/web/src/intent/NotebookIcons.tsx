const paths={
 create:'M13 20H5a3 3 0 0 1-3-3V6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v3m-3 2v8m-4-4h8',
 edit:'M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7M10 11l9-9 3 3-9 9-4 1z',
 back:'M15 4 7 12l8 8',arr:'m9 5 7 7-7 7',list:'M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13',
 tiles:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 note:'M6 2.5h9l5 5v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2ZM14 3v6h6M8 13h8m-8 4h6',
 pin:'M15 3l6 6-2 1-4 4-1 5-9-9 5-1 4-4zM9 15l-6 6',
 wave:'M3 10v4M7.5 6v12M12 3v18M16.5 7v10M21 10v4',
 hide:'M3 3l18 18M4 8q-2 2-2 4 6 9 14 6M9 5q8-2 13 7l-2 3M9 9q-2 6 6 6',
};
export function Glyph({name}:{name:keyof typeof paths}){
 return <svg className={'icon nb-'+name} aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" fill="none"><path d={paths[name]}/></svg>;
}

// Palette indices are persisted with the category.
export const colors=['#337bfa','#14b59e','#f29928','#9164ef','#e95774','#3ca7d7'];

const symbols=new Map([
 ['工作','M8 7V5.3A2.3 2.3 0 0 1 10.3 3h3.4A2.3 2.3 0 0 1 16 5.3V7M5 7h14a2.5 2.5 0 0 1 2.5 2.5v8A2.5 2.5 0 0 1 19 20H5a2.5 2.5 0 0 1-2.5-2.5v-8A2.5 2.5 0 0 1 5 7ZM2.5 11Q12 16 21.5 11M12 12.5V15'],
 ['日常','M3.5 10.6q0-1.1.9-1.8l6-5a2.5 2.5 0 0 1 3.2 0l6 5q.9.7.9 1.8v7.6a2.5 2.5 0 0 1-2.5 2.5h-3.4v-5.8q0-1.4-1.4-1.4h-2.4q-1.4 0-1.4 1.4v5.8H6a2.5 2.5 0 0 1-2.5-2.5Z'],
 ['旅行','M9 6V3.5q0-1.3 1.3-1.3h3.4Q15 2.2 15 3.5V6M7 6h10q3 0 3 3v8q0 3-3 3H7q-3 0-3-3V9q0-3 3-3ZM9 10v6m6-6v6m-8 4v2m10-2v2'],
 ['学习','M12 6Q8 3.5 2.5 4.6v14Q8 17.5 12 20q4-2.5 9.5-1.4v-14Q16 3.5 12 6Zm0 0v14'],
 ['社交','M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM2 20v-1.2c0-3 3.1-4.8 7-4.8s7 1.8 7 4.8V20ZM16 4.5a3.7 3.7 0 0 1 0 7.1m2 2.8q4 1.3 4 5.1'],
 ['兴趣','M9 17V6l11-3v11M9 17a3.5 3 0 1 1-7 0 3.5 3 0 0 1 7 0M20 14a3.5 3 0 1 1-7 0 3.5 3 0 0 1 7 0M9 10l11-3'],
 ['健康','M12 21 3 12a5.7 5.7 0 0 1 9-7 5.7 5.7 0 0 1 9 7z'],
 ['公共事务','M2 9 12 3l10 6H2ZM5 12v6m7-6v6m7-6v6M3 21h18'],
]);
const folder='M3 6.5A2.5 2.5 0 0 1 5.5 4H10l2.6 3H19a2 2 0 0 1 2 2v8.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5ZM3 10h18';

export function Folder({name='',color,cover=false}:{name?:string;color?:number|null;cover?:boolean}){
 const symbol=symbols.get(name==='旅游'?'旅行':name);
 const tint=color==null?undefined:colors[color];
 return <span className="nb-folder" aria-hidden="true" style={{color:tint}}>
  {cover?<svg viewBox="0 0 64 52" fill="currentColor">
   <path d="M2 10a7 7 0 0 1 7-7h14c4 0 5 1 8 4l2 2h22a7 7 0 0 1 7 7v23a8 8 0 0 1-8 8H10a8 8 0 0 1-8-8Z"/>
   <path fill="#fff" opacity=".16" d="M2 10a7 7 0 0 1 7-7h14c4 0 5 1 8 4l2 2h22a7 7 0 0 1 7 7v12H2Z"/>
   <rect x="6.5" y="12" width="51" height="18" rx="4" fill="white"/>
   <path className="nb-cover" d="M2 21q0-5 5-5h50q5 0 5 5v21a7 7 0 0 1-7 7H9a7 7 0 0 1-7-7Z"/>
   {symbol&&<path transform="translate(20 20.5)" d={symbol} stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" fill="none"/>}
  </svg>:<svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" fill="currentColor" fillOpacity=".08">
   <path d={symbol??folder}/>
  </svg>}
 </span>;
}
