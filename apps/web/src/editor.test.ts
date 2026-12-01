import { describe, expect, it } from 'vitest';
import { blankForm, parseForm } from './editor';
describe('manual material contract',()=>{
  const valid=()=>({...blankForm(),title:'My project',en:'I took ownership.\nI worked with engineers.',zh:'我主动承担责任。\n我与工程师合作。'});
  it('preserves bilingual alignment and phrases while deduplicating tags',()=>{const value=parseForm({...valid(),scenes:[' 求职面试 ','求职面试','工作会议'],tags:' 主动担责，解释原因\n主动担责',words:'take ownership，work with\nTAKE OWNERSHIP'});expect(value.tags).toEqual(['主动担责','解释原因']);expect(value.sentences).toHaveLength(2);expect(value.scenes).toEqual(['求职面试','工作会议']);expect(value.words).toEqual(['take ownership','work with'])});
  it('rejects mismatched or empty translations instead of pretending to generate them',()=>{expect(()=>parseForm({...valid(),zh:'仅一句'})).toThrow('行数不一致');expect(()=>parseForm({...valid(),zh:''})).toThrow('请填写英文和中文对照')});
  it('counts unicode codepoints consistently with the API',()=>{expect(()=>parseForm({...valid(),original_text:'😀'.repeat(5000)})).not.toThrow();expect(()=>parseForm({...valid(),original_text:'😀'.repeat(5001)})).toThrow('5000')});
});
