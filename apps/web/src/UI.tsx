import type React from 'react';
import {ApiError,sourceNames} from './api';
import type {Expression} from './api';
import {Icon} from './Icon';
import {isIOSApp} from './native-session';
export function ErrorBox({error}:{error:unknown}){return error?<div className="error" role="alert">{error instanceof Error?error.message:'出了点问题，请重试。'}{!isIOSApp&&error instanceof ApiError&&error.code==='AUTH_REQUIRED'&&<a href="/mobile/login">重新连接</a>}</div>:null}
export function StateTag({expression}:{expression:Expression}){return <span className="small muted">{expression.sentences.length} 句</span>}
interface PageTitleProps {
  title: string;
  description?: string;
  action?: React.ReactNode;
  mobileAction?: React.ReactNode;
  backHref?: string;
  backLabel?: string;
  onBack?: () => void;
  mobileOnly?: boolean;
}
export function PageTitle({title,description,action,mobileAction,backHref,backLabel='返回',onBack,mobileOnly=false}:PageTitleProps){
  const back=<><Icon name="back"/><span>{backLabel}</span></>;
  return <>
    <header className={mobileOnly?'screen-header screen-header-mobile-only':'screen-header'}>
      <div className="screen-header-back">{onBack?<button type="button" className="screen-back" aria-label={backLabel} onClick={onBack}>{back}</button>:
        backHref&&<a href={backHref} className="screen-back" aria-label={backLabel}>{back}</a>}</div>
      <h1 title={title}>{title}</h1>
      <div className={action&&mobileAction?'screen-actions screen-actions-mobile':'screen-actions'}>{mobileAction}</div>
    </header>
    {(description||action)&&<div className={action&&mobileAction&&!description?'screen-intro screen-intro-desktop':'screen-intro'}>
      {description&&<p>{description}</p>}
      {action&&<div className={mobileAction?'screen-intro-desktop':'screen-intro-actions'}>{action}</div>}
    </div>}
  </>;
}
export function Empty({title,children}:{title:string;children?:React.ReactNode}){return <div className="empty"><span className="empty-mark" aria-hidden>◌</span><h3>{title}</h3>{children}</div>}
export function ExpressionCard({expression:e}:{expression:Expression}){return <article className="expression-card"><div className="row card-meta"><div className="tags"><span className="tag">{sourceNames[e.source]}</span><StateTag expression={e}/></div><span className="small muted">{new Date(e.updated_at).toLocaleDateString('zh-CN')}</span></div><h3><a href={`#expression/${e.id}`}>{e.title}</a></h3><p className="snippet english">{e.sentences.map(s=>s.en).join(' ')}</p><div className="row card-footer"><div className="tags">{e.scenes.map(s=><a className="tag quiet" key={s.id} href={`#library/scenes/${s.id}`}><Icon name="folder"/>{s.name}</a>)}{e.tags?.map(t=><span className="tag" key={t.id}><Icon name="tag"/>{t.name}</span>)}</div><a className="text-link" href={`#expression/${e.id}`}><Icon name="arrow"/><span>查看</span><span className="sr-only">材料：{e.title}</span></a></div></article>}
