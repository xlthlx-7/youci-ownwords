import {describe,expect,it} from 'vitest';
import {chooseInitial} from './training-api';
import type {TrainingData} from './training-api';
const data:TrainingData={expression_id:'e',title:'交接',source:'word',task:'说明贡献',words:['take ownership'],units:[{id:'s1',kind:'sentence',position:0,zh:'背景',targets:[],cues_ready:false,cues:{}},{id:'s2',kind:'sentence',position:1,zh:'行动',targets:['take ownership'],cues_ready:false,cues:{}},{id:'p1',kind:'paragraph',position:0,zh:'',targets:['take ownership'],cues_ready:true,cues:{}}],progress:[],attempts:[]};
describe('training recovery and unit scope',()=>{
  it('word focus starts on a unit with an explicit target usage',()=>{expect(chooseInitial(data)).toMatchObject({unitId:'s2',stage:1,focus:'word',target:'take ownership'})});
  it('scene focus does not invent a required word',()=>{expect(chooseInitial({...data,source:'custom'})).toMatchObject({unitId:'s1',focus:'scene',target:''})});
  it('does not restore an attempt on a removed sentence',()=>{expect(chooseInitial(data,{unitId:'deleted',attemptId:'old',stage:1,focus:'scene'}).attemptId).toBe('')});
  it('later stages use paragraph units',()=>{expect(chooseInitial(data,{stage:4,unitId:'s1',focus:'scene'}).unitId).toBe('p1')});
});
