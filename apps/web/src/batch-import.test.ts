import {describe,expect,it} from 'vitest';
import {batchExpressionInput,batchHighlightTerms,batchMetadataError,mergeBatchEnrichment,parseBatchImport,withBatchSentences} from './batch-import';
import type {BatchEnrichmentResult} from './api';

describe('batch material import',()=>{
  it('keeps ordered headings and exact source, excluding the introduction and practice note',()=>{
    const first='**1. 自我介绍｜Tell me about yourself**\n\n> I study design. I work in a small studio.\n\n我学设计，在一家小型工作室工作。';
    const second='**2. 面试反问｜Any questions for us?**\n\n> What does the team do?\n\n团队负责什么？\n\n> How would I get started?\n\n我该如何开始？';
    const {items,warning}=parseBatchImport(`这是一份练习稿。\n\n${first}\n\n${second}\n\n**先练熟第1段。**`);
    expect(warning).toContain('略过');
    expect(items.map(item=>item.original_text)).toEqual([first,second]);
    expect(items.map(item=>item.task)).toEqual(['Tell me about yourself','Any questions for us?']);
    expect(items[0].sentences).toEqual([
      {en:'I study design.',zh:'我学设计，'}, {en:'I work in a small studio.',zh:'在一家小型工作室工作。'},
    ]);
    expect(items[0].issues?.join()).toContain('请核对');
    expect(items[1].sentences).toEqual([
      {en:'What does the team do?',zh:'团队负责什么？'}, {en:'How would I get started?',zh:'我该如何开始？'},
    ]);
  });

  it('recognizes headings, language labels, Chinese-first pairs and English decimals',()=>{
    const {items}=parseBatchImport('# 面试练习\n这是一份草稿。\n## 工作经验\n中文：我工作了1.5年。\nEnglish: I worked for 1.5 years.\n## 当前安排\nEN: I start on Monday.\nZH: 我周一开始。');
    expect(items.map(item=>item.title)).toEqual(['工作经验','当前安排']);
    expect(items[0].sentences).toEqual([{en:'I worked for 1.5 years.',zh:'我工作了1.5年。'}]);
    expect(items[1].sentences).toEqual([{en:'I start on Monday.',zh:'我周一开始。'}]);
  });

  it('extracts only strong English terms and removes formatting before pairing sentences',()=>{
    const source=[
      '## **团队协作**',
      '* **English:** We **follow up** in C#. We __collect feedback__ and **Follow Up** *quickly*.',
      '* **中文：** 我们用 C# **跟进**。我们收集反馈并迅速跟进。',
    ].join('\n');
    const {items:[draft]}=parseBatchImport(source);
    expect(draft.title).toBe('团队协作');
    expect(draft.words).toEqual(['follow up','collect feedback']);
    expect(draft.sentences).toEqual([
      {en:'We follow up in C#.',zh:'我们用 C# 跟进。'},
      {en:'We collect feedback and Follow Up quickly.',zh:'我们收集反馈并迅速跟进。'},
    ]);
    expect(batchExpressionInput(draft).original_text).toBe([
      '团队协作',
      'English: We follow up in C#. We collect feedback and Follow Up quickly.',
      '中文： 我们用 C# 跟进。我们收集反馈并迅速跟进。',
    ].join('\n'));
  });

  it('preserves bold phrases copied with escapes, spaces or a soft line break',()=>{
    const source=String.raw`## 协作
We \*\*take ownership\*\* and ** collect feedback ** to support **continuous
improvement** in C#.
我们主动担责并收集反馈，以持续改进 C# 项目。`;
    const {items:[draft]}=parseBatchImport(source);
    expect(draft.words).toEqual(['take ownership','collect feedback','continuous improvement']);
    expect(draft.sentences).toEqual([{
      en:'We take ownership and collect feedback to support continuous improvement in C#.',
      zh:'我们主动担责并收集反馈，以持续改进 C# 项目。',
    }]);
    expect(batchExpressionInput(draft).original_text).not.toMatch(/\*\*|\\\*/);
  });

  it('keeps a fully bold answer distinct from legacy bold section headings',()=>{
    const {items}=parseBatchImport('1. 复盘\n**We followed up.**\n我们跟进了。\n\n**行动计划**\nWe called the client.\n我们给客户打了电话。');
    expect(items.map(item=>item.title)).toEqual(['复盘','行动计划']);
    expect(items[0].sentences).toEqual([{en:'We followed up.',zh:'我们跟进了。'}]);
  });

  it('keeps an unpaired section or source paragraph visible for correction',()=>{
    const {items}=parseBatchImport('## 身份\n> I work here. I like it.\n我在这里工作。\n## 背景\n我学设计。\n## 计划\n> I start now.\n我现在开始。');
    expect(items[0].sentences).toEqual([{en:'I work here.',zh:'我在这里工作。'}, {en:'I like it.',zh:''}]);
    expect(items[0].issues?.join()).toContain('无法按标点逐句配对');
    expect(items[1].sentences).toEqual([{en:'',zh:'我学设计。'}]);
    expect(items[1].issues?.join()).toContain('补齐');
  });

  it('leaves closing Chinese quotes in the preceding sentence and keeps authored numbering order',()=>{
    const {items}=parseBatchImport('三、结尾\n> She said “go.” I stayed.\n她说：“走吧。”我留了下来。\n一、开始\n> I said hello.\n我打了招呼。');
    expect(items.map(item=>item.title)).toEqual(['结尾','开始']);
    expect(items[0].sentences.map(sentence=>sentence.zh)).toEqual(['她说：“走吧。”','我留了下来。']);
  });

  it('rejects an unstructured paste and oversized individual topics',()=>{
    expect(()=>parseBatchImport('这里是正文。\nI have no headings.')).toThrow('编号或 Markdown 标题');
    expect(()=>parseBatchImport(`1. 题目\n${'句'.repeat(5_001)}`)).toThrow('超过 5,000 字符');
  });
});

describe('batch AI enrichment preview',()=>{
  const source='1. 突发情况｜What did you do?\n> I took ownership. I checked the report.\n我主动负责。';
  const original=()=>parseBatchImport(source).items[0];
  const enrichment:BatchEnrichmentResult={
    sentences:[{en:'I led the whole project.',zh:'我负责了整个项目。'},{en:'I checked the report.',zh:'我核对了报告。'}],
    scenes:['工作 / 项目讨论'],tags:['主动担责'],words:['take ownership','check the report'],
    learning_support:{
      outline_zh:['主动承担责任，核对报告'],keywords_en:['ownership'],question_en:'What did you do?',
      paragraphs:[[0,1]],chunks:[{sentence_index:0,text:'took ownership',meaning_zh:'主动负责'},{sentence_index:1,text:'checked the report',meaning_zh:'核对报告'}],
      target_usages:[{sentence_index:0,word:'take ownership',quote:'took ownership'},{sentence_index:1,word:'check the report',quote:'checked the report'}],
    },
    warnings:['请核对第二句。'],
  };

  it('only fills blank translations and keeps the title, source, and manually selected metadata',()=>{
    const draft=mergeBatchEnrichment({...original(),tags:['自己的标签'],scenes:[]},enrichment);
    expect(draft.sentences).toEqual([
      {en:'I took ownership.',zh:'我主动负责。'},{en:'I checked the report.',zh:'我核对了报告。'},
    ]);
    expect(draft.original_text).toBe(source);
    expect(draft.title).toBe('突发情况｜What did you do?');
    expect(draft.scenes).toEqual([]);
    expect(draft.tags).toEqual(['自己的标签']);
    expect(draft.aiWarnings).toEqual(enrichment.warnings);
    expect(batchHighlightTerms(draft,0)).toContain('took ownership');
    expect(()=>mergeBatchEnrichment(draft,{...enrichment,sentences:[]})).toThrow('句数');
  });

  it('cleans Markdown returned in a missing translation before previewing or saving it',()=>{
    const draft=mergeBatchEnrichment(original(),{
      ...enrichment,sentences:[enrichment.sentences[0],{...enrichment.sentences[1],zh:'我**核对了报告**。'}],
    });
    expect(draft.sentences[1].zh).toBe('我核对了报告。');
    expect(batchExpressionInput(draft).sentences[1].zh).toBe('我核对了报告。');
  });

  it('updates highlight references after row removal and drops references to a removed word',()=>{
    const draft=mergeBatchEnrichment(original(),enrichment);
    const edited=withBatchSentences(draft,[draft.sentences[1]]);
    expect(batchExpressionInput(edited).learning_support?.paragraphs).toEqual([[0]]);
    expect(batchExpressionInput(edited).learning_support?.target_usages).toEqual([
      {sentence_index:0,word:'check the report',quote:'checked the report'},
    ]);
    expect(batchExpressionInput({...edited,words:[]}).learning_support?.target_usages).toEqual([]);
    expect(batchHighlightTerms({...edited,words:[]},0)).toEqual([]);
  });

  it('normalizes edited labels and validates the two-level scene rule before saving',()=>{
    const edited={...original(),scenes:[' 工作 ／  项目讨论', '工作 / 项目讨论'],tags:[' 主动担责 ','主动担责'],words:['Take Ownership','take ownership']};
    expect(batchMetadataError(edited)).toBe('');
    expect(batchMetadataError({...edited,scenes:['工作 / 会议 / 进度']})).toContain('两层');
    expect(batchExpressionInput(edited)).toMatchObject({
      scenes:['工作 / 项目讨论'],tags:['主动担责'],words:['Take Ownership'],
    });
  });
});
