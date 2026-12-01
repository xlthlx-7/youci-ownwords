import {SceneLibrary} from './SceneLibrary';
import {WordLibrary} from './WordLibrary';
export function Library({tab,filterId,direct}:{tab:string;filterId?:string;direct?:boolean}){
 return tab==='scenes'?<SceneLibrary filterId={filterId} direct={direct}/>:<WordLibrary filterId={filterId}/>;
}
