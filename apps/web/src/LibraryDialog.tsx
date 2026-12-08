import {useEffect,useRef} from 'react';
import type {ReactNode} from 'react';
import {Icon} from './Icon';

export function LibraryDialog({title,onClose,children,busy=false,className=''}:{
 title:string;
 onClose:()=>void;
 children:ReactNode;
 busy?:boolean;
 className?:string;
}){
 const ref=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  const dialog=ref.current,previous=document.activeElement as HTMLElement|null;
  const overflow=document.body.style.overflow;
  document.body.style.overflow='hidden';
  dialog?.showModal();
  return ()=>{
   dialog?.close();
   document.body.style.overflow=overflow;
   if(previous?.isConnected)previous.focus();
  };
 },[]);
 return <dialog ref={ref} className={`library-dialog ${className}`} aria-label={title}
  onCancel={event=>{event.preventDefault();if(!busy)onClose()}}>
  <div className="row"><h2>{title}</h2><button type="button" autoFocus className="library-dialog-close" disabled={busy} aria-label="关闭" onClick={onClose}><Icon name="close"/></button></div>
  {children}
 </dialog>;
}
