const dialog=document.querySelector('#video-dialog');
const video=document.querySelector('#intro-video');
let videoTrigger=null;
document.querySelectorAll('[data-watch]').forEach(button=>button.addEventListener('click',()=>{
  videoTrigger=button;
  if(!dialog.open)dialog.showModal();
  document.body.classList.add('modal-open');
  video.play().catch(()=>{/* Native controls remain available if autoplay is blocked. */});
}));
document.querySelector('#close-video').addEventListener('click',()=>dialog.close());
dialog.addEventListener('click',event=>{
  if(event.target!==dialog)return;
  const r=dialog.getBoundingClientRect();
  if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close();
});
dialog.addEventListener('close',()=>{
  video.pause();document.body.classList.remove('modal-open');videoTrigger?.focus();
});
const tabs=[...document.querySelectorAll('[data-tab]')];
function selectTab(name,focus=false){
  tabs.forEach(tab=>{
    const active=tab.dataset.tab===name;
    tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;
    document.querySelector(`#panel-${tab.dataset.tab}`).hidden=!active;
    if(active&&focus)tab.focus();
  });
}
tabs.forEach((tab,index)=>{
  tab.addEventListener('click',()=>selectTab(tab.dataset.tab));
  tab.addEventListener('keydown',event=>{
    let next;
    if(event.key==='ArrowRight')next=(index+1)%tabs.length;
    if(event.key==='ArrowLeft')next=(index-1+tabs.length)%tabs.length;
    if(event.key==='Home')next=0;
    if(event.key==='End')next=tabs.length-1;
    if(next!==undefined){event.preventDefault();selectTab(tabs[next].dataset.tab,true);}
  });
});
document.querySelectorAll('[data-next]').forEach(button=>button.addEventListener('click',()=>selectTab(button.dataset.next,true)));
document.querySelectorAll('[data-mode]').forEach(button=>button.addEventListener('click',()=>{
  const english=button.dataset.mode==='en';
  document.querySelectorAll('[data-mode]').forEach(other=>other.setAttribute('aria-pressed',String(other===button)));
  document.querySelector('#practice-label').textContent=english?'看问题自由回答':'看中文说英文';
  const prompt=document.querySelector('#practice-prompt');
  prompt.textContent=english?'How do you like to unwind?':'我在沙发上放松，摸摸我的猫。';
  prompt.lang=english?'en':'zh-CN';
}));
