import {expect, it} from 'vitest';
import {localWordChecks} from './local-word-checks';

it('compares whole words and expanded contractions after normalization', () => {
  expect(localWordChecks('I can’t book the flight today.', 'Ｉ CAN NOT bookmark the flight, today!')).toEqual([
    {text:'I', spoken:true}, {text:'can’t', spoken:true}, {text:'book', spoken:false},
    {text:'the', spoken:true}, {text:'flight', spoken:true}, {text:'today', spoken:true},
  ]);
});

it('uses one token per occurrence and does not consume an incomplete contraction', () => {
  expect(localWordChecks('I won’t, but I will call.', 'I will call.')).toEqual([
    {text:'I', spoken:true}, {text:'won’t', spoken:false}, {text:'but', spoken:false},
    {text:'I', spoken:false}, {text:'will', spoken:true}, {text:'call', spoken:true},
  ]);
});

it('waits for a transcript with words before marking missing words', () => {
  expect(localWordChecks('I can help.', '…')).toEqual([]);
});
