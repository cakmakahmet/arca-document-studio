import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpEvent } from '@angular/common/http';
import { Observable, retry, throwError, timer } from 'rxjs';

export interface IndexedDocument {
  name: string;
  size: number;
  chunks: number;
}
export interface IndexResponse {
  session_id: string;
  documents: IndexedDocument[];
  chunk_count: number;
  warnings: string[];
  failed: string[];
  cached?: boolean;
}
export interface DocumentSource {
  ordinal: number;
  source: string;
  location: string;
  text: string;
  score: number;
  number: number;
  section?: string;
  section_span?: string;
}
export interface CoverageSection { source: string; title: string; span: string; auxiliary: boolean; selected: number; }
export interface Coverage {
  method: string;
  sections: CoverageSection[];
  content_sections: number;
  covered_sections: number;
  excluded: string[];
}
export type SearchMode = 'auto' | 'search' | 'overview';
export interface SearchResponse {
  prompt: string;
  sources: DocumentSource[];
  matched_count: number;
  weak_match: boolean;
  omitted_count: number;
  mode?: 'overview';
  coverage?: Coverage;
}

@Injectable({ providedIn: 'root' })
export class DocumentService {
  private readonly http = inject(HttpClient);

  health(): Observable<{status: string}> {
    return this.http.get<{status: string}>('/api/health');
  }

  latest(): Observable<IndexResponse | null> { return this.http.get<IndexResponse | null>('/api/sessions/latest'); }

  job(id: string): Observable<any> {
    return this.http.get<any>(`/api/jobs/${id}`).pipe(retry({count:3, delay:(error, attempt) => {
      if (error.status !== 429) return throwError(() => error);
      const seconds = Number(error.headers?.get('Retry-After'));
      return timer(Number.isFinite(seconds) && seconds > 0 ? Math.min(seconds * 1000, 15000) : Math.min(1000 * 2 ** attempt, 8000));
    }}));
  }
  cancel(id: string): Observable<unknown> { return this.http.delete(`/api/jobs/${id}`); }

  index(files: File[], jobId: string): Observable<HttpEvent<{job_id:string}>> {
    const body = new FormData();
    files.forEach(file => body.append('files', file, file.name));
    return this.http.post<{job_id:string}>(`/api/index/jobs?job_id=${jobId}`, body, {observe:'events', reportProgress:true});
  }

  search(sessionId: string, question: string, topK: number, contextLimit: number, documents?:string[], mode: SearchMode = 'auto'): Observable<SearchResponse> {
    return this.http.post<SearchResponse>('/api/search', {
      mode,
      session_id: sessionId,
      question,
      top_k: topK,
      context_limit: contextLimit,
      prepare_prompt: false,
      documents
    });
  }

  removeSession(sessionId: string): Observable<unknown> {
    return this.http.delete(`/api/sessions/${encodeURIComponent(sessionId)}`);
  }
}
