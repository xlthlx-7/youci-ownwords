export type IconName='cards'|'pin'|'down'|'home'|'book'|'folder'|'tag'|'plus'|'search'|'mic'|'arrow'|'edit'|'sort'|'words'|'settings'|'back'|'refresh'|'stop'|'eye'|'swap'|'check'|'more'|'trash'|'talk'|'close'|'bookmark';
const paths:Record<IconName,string>={
  cards:'M4 18 2.1 6.5Q2 5 3.4 4.7L15.1 2.6Q17 2.2 17.5 4.6M8 9Q8 7 10 7H20Q22 7 22 9V19Q22 21 20 21H10Q8 21 8 19ZM12 12h6m-6 4h4',
  pin:'M20 10Q20 15 12 22Q4 15 4 10A8 8 0 0 1 20 10ZM15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  down:'M6 9l6 6 6-6',
  back:'M20 12H4m6-6-6 6 6 6',refresh:'M4 10a8 8 0 1 1 1 8M4 4v6h6',stop:'M6 6h12v12H6Z',eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0',swap:'M4 7h16m-4-4 4 4-4 4M20 17H4m4-4-4 4 4 4',check:'m5 12 4 4L19 6',
  settings:'M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0',
  home:'M3 10 12 3l9 7M5 9v12h5v-7h4v7h5V9',
  book:'M12 5v16M3 4h5a4 4 0 0 1 4 2 4 4 0 0 1 4-2h5v15h-5a4 4 0 0 0-4 2 4 4 0 0 0-4-2H3Z',
  folder:'M3 7V4h6l3 3h9v13H3Z',tag:'M3 3h8l10 10-8 8L3 11ZM7 7h.01',
  plus:'M12 5v14M5 12h14',search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8',
  arrow:'M5 12h14M13 6l6 6-6 6',edit:'m15 4 5 5M4 16 16 4a3 3 0 0 1 4 4L8 20l-5 1Z',
  sort:'M5 4v16M2 17l3 3 3-3M12 5h9M12 11h6M12 17h3',
  words:'M3 19 8 5l5 14M5 14h6M16 12h5M19 12v7M16 19h6',
  more:'M5 12h.01M12 12h.01M19 12h.01',
  trash:'M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5',
  talk:'M4 4h16v13h-9l-5 4v-4H4zM8 9h8m-8 4h5',
  close:'m6 6 12 12M18 6 6 18',
  bookmark:'M6 4h12v16l-6-4-6 4z',
};
export function Icon({name}:{name:IconName}){return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={paths[name]}/></svg>}
