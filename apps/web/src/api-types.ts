export interface LearningSupport {
  outline_zh:string[]; keywords_en:string[]; question_en:string; paragraphs:number[][];
  chunks:{sentence_index:number;text:string;meaning_zh:string}[];
  target_usages:{word:string;sentence_index:number;quote:string}[];
}
export type Source = 'word' | 'scene' | 'custom';
export interface ConfirmedLink {
  scene:string; word:string; gloss_zh:string; intent_zh:string; sentence_index:number;
  unit_id?:string; quote:string; start_char:number; end_char:number;
}
export interface SavedLink extends ConfirmedLink {
  classification?:import('./intent/api').Reference;
  example_id?:string;
  link_id:string; unit_id:string; status:'pending'|'active'|'paused'|'archived'; due_on:string|null;
}
export interface LinkSummary {created:number; reused:number; examples_added:number}
export interface Sentence {unit_id?:string;practice_summary?:PracticeSummary|null;highlights?:string[]; id: string; position: number; en: string; zh: string }
export interface PracticeSummary {level:1|2|3;chinese_count:number;english_count:number}
export type ChunkOption={text:string;meaning:string;quote:string;sentence_index:number};
export interface Expression {
  notebook_phrases?:{sid:string;iid:string;label_zh:string;text:string;gloss_zh:string}[];
  optional_chunks?:ChunkOption[];
  confirmation?:import('./intent/api').Receipt;
  confirmed_links?:SavedLink[];
  link_summary?:LinkSummary;
  practice_summary?:PracticeSummary|null;
  id: string; title: string; source: Source; memory_anchor?:string;word_bank_id?:string;bank_word?:string; task: string; original_text: string; revision: number;
  tags?: {id:string;name:string}[]; scenes: { id: string; name: string }[]; words: { id: string; text: string }[];
  sentences: Sentence[]; created_at: string; updated_at: string; training_status: 'not_started'|null; training_summary:{stage:number;focus:string;target:string;total:number;independent:number;assisted:number;needs_practice:number}[]; learning_support:LearningSupport|null;
}
export interface ExpressionInput {
  notebook?:{scene:string;label?:string;classification?:import('./intent/api').Assignment;chunks?:ChunkOption[]};
  optional_chunks?:ChunkOption[];
  replace_example_ids?:string[];
  classification?:import('./intent/api').Assignment;
  confirmed_links?:ConfirmedLink[];
  title: string; source: Source; memory_anchor?:string;word_bank_id?:string;bank_word?:string; task: string; original_text: string; tags?:string[]; scenes: string[]; words: string[];
  sentences: { en: string; zh: string }[]; learning_support?:LearningSupport|null;
}
export type BatchEnrichmentInput = Pick<ExpressionInput,'title'|'task'|'original_text'|'sentences'>;
export interface BatchEnrichmentResult {
  sentences: BatchEnrichmentInput['sentences'];
  scenes: string[];
  tags: string[];
  words: string[];
  learning_support: LearningSupport|null;
  warnings: string[];
}
export interface Stats { expressions: number; scenes: number; words: number }
export interface SystemStatus {
  capabilities?:{scene_library_v32?:boolean;intent_confirmation?:boolean;intent_assist?:boolean;intent_practice?:boolean;learning_groups?:boolean;link_confirmation:boolean;link_training:boolean;link_review?:boolean;review_groups:boolean};
  mobile_access?:boolean; mobile_network?:'lan'|'tailscale'|'server'|null; app: string; stage: string; mode: string; data_persistent: boolean; transcription: {configured: boolean; provider:'local'|'cloud'; preview_available:boolean; worker_running: boolean;device_transcript_available?:boolean;draft_dictation?:boolean}; text_ai: {implemented: boolean; configured:boolean} }
export interface CollectedWord {id:string;text:string;meaning:string;expression_count:number;collected_at:string;banks:{id:string;name:string}[];tags?:{id:string;name:string}[];learning_bank_id?:string}
export interface NamedItem {scene_version?:string;id: string; name?: string; text?: string; expression_count: number;tags?:{id:string;name:string}[]}
export interface SelectedMaterial {id:string;revision:number}
export type BulkMaterialOperation = 'delete'|'scenes'|'tags';
export type BulkMaterialMode = 'add'|'remove'|'replace';
export type BulkMaterialInput =
  | {items:SelectedMaterial[];operation:'delete'}
  | {items:SelectedMaterial[];operation:'scenes'|'tags';mode:BulkMaterialMode;names:string[]};
export interface Job {id: string; status: 'queued'|'running'|'succeeded'|'failed'; text: string; elapsed_ms: number|null; error_code: string; error_message: string;audio_id?:string;metadata?:unknown}
