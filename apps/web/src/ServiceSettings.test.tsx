// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ServiceSettings,servicesApi} from './ServiceSettings';
import type {ServiceConfiguration} from './ServiceSettings';
const config:ServiceConfiguration={revision:'r1',source:'environment',text:{base_url:'https://text.example/v1',model:'example-model',has_api_key:true,configured:true,timeout_seconds:90,json_mode:true},transcription:{provider:'local',base_url:'',model:'',has_api_key:false,configured:true,local_available:true,preview_available:true,timeout_seconds:120}};
afterEach(()=>{cleanup();vi.restoreAllMocks();localStorage.clear()});
async function mount(){
 vi.spyOn(servicesApi,'read').mockResolvedValue(config);
 const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
 render(<QueryClientProvider client={client}><ServiceSettings/></QueryClientProvider>);
 await screen.findByLabelText('文本 AI API 根地址');return client;
}
it('loads service settings without putting saved secrets in the input or browser storage',async()=>{
 await mount();const input=screen.getByLabelText('文本 AI API Key') as HTMLInputElement;
 expect(input.type).toBe('password');expect(input.value).toBe('');expect(input.placeholder).toBe('留空保留原密钥');
 expect(screen.getByText('本地模型已就绪')).toBeTruthy();expect(localStorage.length).toBe(0);
 expect((screen.getByRole('button',{name:'保存配置'}) as HTMLButtonElement).disabled).toBe(true);
});
it('keeps unchanged keys and clears newly submitted credentials after successful saving',async()=>{
 const save=vi.spyOn(servicesApi,'save').mockResolvedValue({...config,source:'settings',revision:'r2',text:{...config.text,model:'new-model'}});
 await mount();fireEvent.change(screen.getByLabelText('文本 AI模型名称'),{target:{value:'new-model'}});
 fireEvent.change(screen.getByLabelText('文本 AI API Key'),{target:{value:'new-private-key'}});
 fireEvent.click(screen.getByRole('button',{name:'保存配置'}));
 await waitFor(()=>expect(save).toHaveBeenCalledWith(expect.objectContaining({expected_revision:'r1',text:expect.objectContaining({model:'new-model',api_key:'new-private-key'}),transcription:expect.objectContaining({api_key:null,provider:'local'})})));
 await screen.findByText('配置已保存，新请求将使用最新设置。');
 expect((screen.getByLabelText('文本 AI API Key') as HTMLInputElement).value).toBe('');
 expect(localStorage.length).toBe(0);
});
it('preserves form input on a conflict and prevents testing unsaved settings',async()=>{
 vi.spyOn(servicesApi,'save').mockRejectedValue(new Error('配置已在其他页面修改'));
 const test=vi.spyOn(servicesApi,'test').mockResolvedValue({ok:true,message:'文本 AI 连接正常'});
 await mount();fireEvent.change(screen.getByLabelText('文本 AI模型名称'),{target:{value:'draft-model'}});
 const check=screen.getByRole('button',{name:'测试已保存配置'}) as HTMLButtonElement;
 expect(check.disabled).toBe(true);fireEvent.click(check);expect(test).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'保存配置'}));await screen.findByRole('alert');
 expect((screen.getByLabelText('文本 AI模型名称') as HTMLInputElement).value).toBe('draft-model');
});
it('supports cloud transcription and explicit removal instead of exposing stored keys',async()=>{
 const save=vi.spyOn(servicesApi,'save').mockResolvedValue({...config,revision:'r2'});
 await mount();fireEvent.change(screen.getByLabelText('识别方式'),{target:{value:'cloud'}});
 fireEvent.change(screen.getByLabelText('云端转写 API 根地址'),{target:{value:'https://speech.example/v1'}});
 fireEvent.change(screen.getByLabelText('云端转写模型名称'),{target:{value:'speech-model'}});
 fireEvent.change(screen.getByLabelText('云端转写 API Key'),{target:{value:'speech-private-key'}});
 fireEvent.click(screen.getByLabelText('保存时清除文本 AI密钥'));
 fireEvent.click(screen.getByRole('button',{name:'保存配置'}));
 await waitFor(()=>expect(save).toHaveBeenCalledWith(expect.objectContaining({text:expect.objectContaining({api_key:null,clear_api_key:true}),transcription:expect.objectContaining({provider:'cloud',model:'speech-model',api_key:'speech-private-key'})})));
});
