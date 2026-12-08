import {describe,expect,it} from 'vitest';
import {parseBatchImport} from './batch-import';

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
