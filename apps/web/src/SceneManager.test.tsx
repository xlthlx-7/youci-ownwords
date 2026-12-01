// @vitest-environment jsdom
import {afterEach,describe,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {SceneManager,scenePaths} from './SceneManager';
import {api} from './api';
vi.mock('./api',()=>({api:{changeScene:vi.fn()}}));
afterEach(()=>{cleanup();vi.resetAllMocks()});
function setup(current='') {
  const onChanged=vi.fn();
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{mutations:{retry:false}}})}><SceneManager paths={scenePaths(['工作 / 项目 / 问题','学习'])} version={'v'.repeat(64)} current={current} onChanged={onChanged}/></QueryClientProvider>);
  return onChanged;
}
describe('scene management',()=>{
  it('includes implicit parents once',()=>{
    expect(scenePaths(['工作 / 项目 / 问题','工作 / 项目'])).toHaveLength(3);
    expect(scenePaths(['工作 / 项目 / 问题'])).toContain('工作');
  });
  it('creates an empty child in the current category',async()=>{
    vi.mocked(api.changeScene).mockResolvedValue({path:'工作 / 周会'});
    const onChanged=setup('工作');
    fireEvent.click(screen.getByRole('button',{name:'新增分类'}));
    fireEvent.change(screen.getByLabelText('分类名称'),{target:{value:'周会'}});
    expect((screen.getByLabelText('上级分类') as HTMLSelectElement).value).toBe('工作');
    fireEvent.click(screen.getByRole('button',{name:'保存分类'}));
    await waitFor(()=>expect(onChanged).toHaveBeenCalledWith('工作 / 周会'));
    expect(api.changeScene).toHaveBeenCalledWith({name:'周会',parent_path:'工作',expected_version:'v'.repeat(64)});
  });
  it('excludes itself and descendants as parents and allows promotion to root',async()=>{
    vi.mocked(api.changeScene).mockResolvedValue({path:'协作'});
    const onChanged=setup('工作 / 项目');
    fireEvent.click(screen.getByRole('button',{name:'重命名 / 调整上级'}));
    expect(screen.queryByRole('option',{name:'工作 / 项目'})).toBeNull();
    expect(screen.queryByRole('option',{name:'工作 / 项目 / 问题'})).toBeNull();
    fireEvent.change(screen.getByLabelText('分类名称'),{target:{value:'协作'}});
    fireEvent.change(screen.getByLabelText('上级分类'),{target:{value:''}});
    fireEvent.click(screen.getByRole('button',{name:'保存分类'}));
    await waitFor(()=>expect(onChanged).toHaveBeenCalledWith('协作'));
    expect(api.changeScene).toHaveBeenCalledWith({name:'协作',parent_path:'',source_path:'工作 / 项目',expected_version:'v'.repeat(64)});
  });
  it('preserves input on a conflict and allows cancellation',async()=>{
    vi.mocked(api.changeScene).mockRejectedValue(new Error('同一上级下已有这个分类'));
    setup();fireEvent.click(screen.getByRole('button',{name:'新增分类'}));
    fireEvent.change(screen.getByLabelText('分类名称'),{target:{value:'学习'}});
    fireEvent.click(screen.getByRole('button',{name:'保存分类'}));
    await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('同一上级'));
    expect((screen.getByLabelText('分类名称') as HTMLInputElement).value).toBe('学习');
    fireEvent.click(screen.getByRole('button',{name:'取消'}));
    expect(screen.queryByLabelText('分类名称')).toBeNull();
  });
});
