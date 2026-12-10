import {useEffect,useRef} from 'react';
import type {ReactNode} from 'react';
import {Icon} from '../Icon';

export function BankSheet({title,children,onClose,busy}:{title:string;children:ReactNode;onClose:()=>void;busy:boolean}){
 const ref=useRef<HTMLDialogElement>(null);
 const closeControl=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  const dialog=ref.current!;
  const opener=document.activeElement as HTMLElement|null;
  const oldOverflow=document.body.style.overflow;
  dialog.showModal();
  closeControl.current?.focus();
  document.body.style.overflow='hidden';
  return ()=>{
   dialog.close();
   document.body.style.overflow=oldOverflow;
   if(opener?.isConnected)opener.focus({preventScroll:true});
   else document.querySelector<HTMLElement>('.wordbank-filters [aria-pressed="true"]')?.focus({preventScroll:true});
  };
 },[]);
 return <dialog ref={ref} className="wordbank-sheet" aria-label={title} onCancel={event=>{event.preventDefault();if(!busy)onClose()}} onClick={event=>{
  if(!busy&&event.target===event.currentTarget)onClose();
 }}>
  <div className="wordbank-sheet-panel">
   <div className="wordbank-sheet-heading"><h2>{title}</h2><button ref={closeControl} type="button" className="wordbank-icon" aria-label="关闭" disabled={busy} onClick={onClose}><Icon name="close"/></button></div>
   <div className="wordbank-sheet-body">{children}</div>
  </div>
 </dialog>;
}

