import catalog from '../../../api/ownwords/scene_catalog.json';

export {catalog};
export type Scene={id:string;name:string};
export const normalizeScene=(s:string)=>s.split(/[／/]/).map(v=>v.trim().replace(/\s+/g,' ')).join(' / ');
const aliases:Record<string,string>=catalog.aliases;
export const pathKey=(s:string)=>normalizeScene(s).toLocaleLowerCase();
export function displayScene(value:string){
 const [root,...rest]=normalizeScene(value).split(' / ');
 return [Object.hasOwn(aliases,root)?aliases[root]:root,...rest].join(' / ');
}
export const categoryKey=(s:string)=>pathKey(displayScene(s));
export const isMode=(path:string)=>['默认',catalog.auto,'default'].includes(pathKey(path).split(' / ')[0]);
export function validScene(path:string){
 const name=normalizeScene(path);
 const parts=name.split(' / ');
 return !isMode(name)&&parts.length<=2&&parts.every(Boolean)&&Array.from(name).length<=40;
}
export function matchScene<T extends Scene>(scenes:T[]|undefined,choice:Scene){
 if(choice.id)return scenes?.find(s=>s.id===choice.id);
 if(!choice.name||isMode(choice.name))return;
 return scenes?.find(s=>pathKey(s.name)===pathKey(choice.name))??
  scenes?.find(s=>categoryKey(s.name)===categoryKey(choice.name));
}
export function displayChoice(name:string,scenes:Scene[]=[]){
 const label=displayScene(name);
 if(name!==label&&label.includes(' / ')&&scenes.some(s=>pathKey(s.name)===pathKey(label)))
  return label+'（原'+name.split(' / ')[0]+'）';
 return label;
}
// Root totals already include both spellings. Keep separate IDs for child paths.
export function uniqueRoots<T extends Scene>(scenes:T[],selected?:string){
 const roots=new Map<string,T>();
 for(const scene of scenes){
  const k=scene.name.includes(' / ')?'child:'+(scene.id||pathKey(scene.name)):'root:'+categoryKey(scene.name);
  const prev=roots.get(k);
  if(!prev||scene.id===selected||(prev.id!==selected&&scene.name===displayScene(scene.name)))roots.set(k,scene);
 }
 return [...roots.values()];
}
export function sceneTopics(name:string){
 const root=displayScene(name).split(' / ')[0] as keyof typeof catalog.topics;
 if(Object.hasOwn(catalog.topics,root))return catalog.topics[root];
 if(/工作|会议|上班|同事|周会/.test(name))return catalog.topics.工作;
 if(/旅游|旅行|机场|酒店/.test(name))return catalog.topics.旅行;
 return ['约个时间','介绍近况','说说自己的喜好','请朋友帮忙','分享计划','解释原因'];
}
