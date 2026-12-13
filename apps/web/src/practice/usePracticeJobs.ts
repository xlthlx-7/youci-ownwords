import {useQuery} from '@tanstack/react-query';
import {request} from '../api';
import type {Job} from '../api';
import {trainingApi} from '../training-api';

export function usePracticeJobs(attemptId:string){
 const attemptQuery=useQuery({queryKey:['attempt',attemptId],queryFn:()=>trainingApi.attempt(attemptId),enabled:!!attemptId,refetchInterval:q=>['draft','transcribing','awaiting_review','queued','evaluating'].includes(q.state.data?.status||'')?1000:false});
 const attempt=attemptQuery.data;
 const transcriptId=attempt?.transcription_job_id,feedbackId=attempt?.evaluation_job_id;
 const transcript=useQuery({queryKey:['job',transcriptId],queryFn:()=>request<Job>(`/api/v1/jobs/${transcriptId}`),enabled:!!transcriptId,refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1000});
 const evaluation=useQuery({queryKey:['job',feedbackId],queryFn:()=>request<Job>(`/api/v1/jobs/${feedbackId}`),enabled:!!feedbackId&&!['succeeded','uncertain'].includes(attempt?.status||''),refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1000});
 return {attemptQuery,attempt,transcriptId,feedbackId,transcript,evaluation};
}
