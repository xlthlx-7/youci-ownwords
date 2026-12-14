// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {PracticeFeedback} from './PracticeFeedback';
import {NextReview} from './NextReview';
import {SemanticPreference} from './SemanticPreference';
import {reviewApi} from './api';
import type {Feedback} from './api';

afterEach(()=>{cleanup();vi.restoreAllMocks()});
const base:Feedback={study_day:'2026-12-01',version:2,revision:2,source:'web',meaning_result:'covered',chunk_result:'used',
 outcome:'independent',due_on:'2026-12-04',settled:true,independent_streak:1,target:'unwind',reference:'I unwind after work.'};
function show(changes:Partial<Feedback>){
 const decide=vi.fn();
 render(<PracticeFeedback linkId="l" result={{...base,...changes}} busy={false} decide={decide} again={vi.fn()}/>);
 return decide;
}

it('keeps the target hidden before the user explains a paraphrase',()=>{
 const decide=show({outcome:'ask_alternative_reason',chunk_result:'absent',comment:'unwind',actions:['alternative','forgot','unsuitable']});
 expect(screen.queryByText(/unwind/)).toBeNull();
 expect(screen.getByText('达意')).toBeTruthy();
 fireEvent.click(screen.getByText('我换了说法'));
 expect(decide).toHaveBeenCalledWith('respond','alternative');
});
it('shows two dimensions and requires confirmation before withdrawal',()=>{
 const decide=show({can_correct:true});
 expect(screen.getByText('用法正确')).toBeTruthy();
 expect(screen.getByText(/2026-12-04/)).toBeTruthy();
 fireEvent.click(screen.getByText('识别或判定有误'));
 expect(decide).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText('确认撤回'));
 expect(decide).toHaveBeenCalledWith('correct');
});
it('displays both dates after a correction',()=>{
 show({outcome:'withdrawn',previous_due_on:'2026-12-07',settled:false});
 expect(screen.getByText(/纠正前.*2026-12-07/)).toBeTruthy();
 expect(screen.getByText(/纠正后.*2026-12-04/)).toBeTruthy();
});
it('explains quota fallback and records a self report only on request',()=>{
 const decide=show({outcome:'self_check',unavailable_reason:'AI_QUOTA_EXCEEDED',actions:['self_success','needs_practice']});
 expect(screen.getByText(/额度不足/)).toBeTruthy();
 fireEvent.click(screen.getByText('我说清了'));
 expect(decide).toHaveBeenCalledWith('respond','self_success');
});
it('offers optional three-day deferral only when the server allows it',()=>{
 const decide=show({outcome:'self_success',can_defer:true});
 fireEvent.click(screen.getByText('改为 3 天后复习'));
 expect(decide).toHaveBeenCalledWith('manual_review');
});
it('opens the next use by opaque id only',async()=>{
 vi.spyOn(reviewApi,'next').mockResolvedValue({link_id:'one'});
 render(<QueryClientProvider client={new QueryClient()}><NextReview/></QueryClientProvider>);
 expect((await screen.findByRole('link')).getAttribute('href')).toBe('#usage/one');
});
it('describes semantic data and cost before enabling for this account',async()=>{
 vi.spyOn(reviewApi,'preferences').mockResolvedValue({available:true,semantic_enabled:false,revision:0});
 const save=vi.spyOn(reviewApi,'consent').mockResolvedValue({available:true,semantic_enabled:true,revision:1});
 render(<QueryClientProvider client={new QueryClient()}><SemanticPreference/></QueryClientProvider>);
 const button=await screen.findByText('开启语义核验');
 expect(screen.getByText(/消耗 AI 额度/)).toBeTruthy();
 expect(save).not.toHaveBeenCalled();
 fireEvent.click(button);
 expect(await screen.findByText('关闭语义核验')).toBeTruthy();
 expect(save).toHaveBeenCalledWith(true,0);
});
