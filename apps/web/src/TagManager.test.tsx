// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {TagManager} from './TagManager';
import {api} from './api';
vi.mock('./api',()=>({api:{saveTag:vi.fn()}}));
afterEach(()=>{cleanup();vi.resetAllMocks()});
const tag={id:'t1',name:'主动担责',expression_count:2};
function setup(){const select=vi.fn();render(<QueryClientProvider client={new QueryClient()}><TagManager items={[tag]} onSelect={select}/></QueryClientProvider>);return select}
it('selects a shared tag for material filtering',()=>{const select=setup();fireEvent.click(screen.getByRole('button',{name:'主动担责'}));expect(select).toHaveBeenCalledWith('t1')});
it('creates a tag without needing a material',async()=>{vi.mocked(api.saveTag).mockResolvedValue({});setup();fireEvent.click(screen.getByRole('button',{name:'新增标签'}));fireEvent.change(screen.getByLabelText('新标签名称'),{target:{value:'解释原因'}});fireEvent.click(screen.getByRole('button',{name:'保存标签'}));await waitFor(()=>expect(api.saveTag).toHaveBeenCalledWith('解释原因',undefined));await waitFor(()=>expect(screen.queryByLabelText('新标签名称')).toBeNull())});
it('renames while retaining the expected old name and keeps input on conflict',async()=>{vi.mocked(api.saveTag).mockRejectedValue(new Error('已有同名标签'));setup();fireEvent.click(screen.getByRole('button',{name:'重命名主动担责'}));fireEvent.change(screen.getByLabelText('重命名标签'),{target:{value:'承担责任'}});fireEvent.click(screen.getByRole('button',{name:'保存标签'}));await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('同名'));expect(api.saveTag).toHaveBeenCalledWith('承担责任',tag);expect((screen.getByLabelText('重命名标签') as HTMLInputElement).value).toBe('承担责任')});
