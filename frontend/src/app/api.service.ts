import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpEvent } from '@angular/common/http';
import { Observable, exhaustMap, retry, throwError, timer } from 'rxjs';

export type DocState = 'searchable' | 'not_indexed' | 'indexing' | 'error';
export interface Folder { id: string | null; name: string; count: number; system: boolean; }
export interface LibraryDoc {
  id: string; name: string; folder_id: string | null; folder: string; type: string;
  size_bytes: number; pages: number | null; added: number; state: DocState; warnings: string[];
}
export interface LibraryStats {
  documents: number; size_bytes: number; pages: number; searchable: number;
  states: { searchable: number; searchable_with_warnings: number; not_indexed: number; error: number };
  by_type: { type: string; count: number; size_bytes: number }[];
  by_folder: (Folder & { size_bytes: number })[];
  largest: { id: string; name: string; size_bytes: number; pages: number | null }[];
  attention: { id: string; name: string; notes: string[] }[];
  recent: { id: string; name: string; added: number }[];
}
export interface UploadResult { added: LibraryDoc[]; existing: LibraryDoc[]; failed: string[]; job_id?: string; }
export interface IndexResult {
  session_id: string; documents: { name: string; size: number; chunks: number }[];
  chunk_count: number; warnings: string[]; failed: string[]; cached?: boolean;
}
export interface Job {
  id: string; kind?: string; stage: string; document?: string; page?: number | null; pages?: number | null;
  error?: string; result?: any; documents?: string[];
}
export interface Source {
  ordinal: number; source: string; location: string; text: string; score: number; number: number;
  section?: string; section_span?: string;
}
export interface SearchResponse { sources: Source[]; matched_count: number; weak_match: boolean; omitted_count: number; mode?: 'overview'; }
export interface Finding {
  text: string; source: string; location: string; category?: string; section?: string; subsection?: string;
  references?: { source: string; location: string; quote: string }[];
}
export interface Summary {
  notice: string; coverage: string; findings: Finding[]; warnings: string[];
  sections: { title: string; findings: Finding[] }[]; overview?: Finding[]; keywords?: string[];
  chapters?: { title: string; span: string; keywords: string[]; subsections: { title: string; findings: Finding[] }[] }[];
}
export interface ReportItem {
  text: string; source: string; location: string; original: string; origin: 'source' | 'user' | 'system';
  references?: { source: string; location: string; quote: string }[]; author?: string; role?: string; when?: string; value?: string;
}
export interface ReportSection { title: string; kind?: string; items: ReportItem[]; }
export interface Report { title: string; date: string; documents: string[]; sections: ReportSection[]; template?: string; author?: string; }

export type SentenceStatus = 'dayanakli' | 'zayif' | 'kaynaksiz' | 'bilgi';
export interface AskSentence { text: string; citations: number[]; status: SentenceStatus; support: number; }
export interface AskAttempt { provider: string; outcome: string; }
export interface AskResponse {
  question: string; answer: string | null; sentences?: AskSentence[]; provider?: string; model?: string; seconds?: number;
  attempts: AskAttempt[]; unsupported?: number; sources: Source[]; weak_match: boolean; reason?: string;
}
export interface ModelProvider {
  id: string; name: string; base_url: string; model: string; has_key: boolean; key_origin: 'kullanici' | 'kurulum' | '';
  key_hint: string; paused_seconds: number; pause_reason: string;
}
export interface ModelSettings { enabled: boolean; providers: ModelProvider[]; }
export interface ModelSettingsChange {
  enabled?: boolean; order?: string[]; providers?: Record<string, { key?: string | null; model?: string | null; base_url?: string | null }>;
}

const TERMINAL = ['completed', 'failed', 'cancelled'];

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  health() { return this.http.get<{ status: string; version: string }>('/api/health'); }

  // Kütüphane
  stats() { return this.http.get<LibraryStats>('/api/library/stats'); }
  folders() { return this.http.get<{ folders: Folder[] }>('/api/library/folders'); }
  createFolder(name: string) { return this.http.post<Folder>('/api/library/folders', { name }); }
  renameFolder(id: string, name: string) { return this.http.patch<Folder>(`/api/library/folders/${id}`, { name }); }
  deleteFolder(id: string) { return this.http.delete(`/api/library/folders/${id}`); }
  documents(folder: string = 'all', q = '') {
    return this.http.get<{ documents: LibraryDoc[] }>('/api/library/documents', { params: { folder, q } });
  }
  upload(files: File[], folderId: string | null, index = false): Observable<HttpEvent<UploadResult>> {
    const body = new FormData();
    files.forEach(f => body.append('files', f, f.name));
    if (folderId) body.append('folder_id', folderId);
    return this.http.post<UploadResult>(`/api/library/documents?index=${index}`, body, { observe: 'events', reportProgress: true });
  }
  move(id: string, folderId: string | null) { return this.http.patch<LibraryDoc>(`/api/library/documents/${id}`, { folder_id: folderId }); }
  deleteDocument(id: string) { return this.http.delete(`/api/library/documents/${id}`); }
  indexLibrary(ids: string[]) { return this.http.post<{ job_id: string; documents: string[] }>('/api/library/index', { document_ids: ids }); }

  // İşler
  job(id: string) {
    return this.http.get<Job>(`/api/jobs/${id}`).pipe(retry({
      count: 3, delay: (error, attempt) => error.status === 429 ? timer(Math.min(1000 * 2 ** attempt, 8000)) : throwError(() => error)
    }));
  }
  cancel(id: string) { return this.http.delete(`/api/jobs/${id}`); }
  /** İşi bitene kadar izler; her durum güncellemesini yayar, son yayın terminal durumdur. */
  watch(id: string, every = 800): Observable<Job> {
    return timer(0, every).pipe(exhaustMap(() => this.job(id)),
      takeUntilInclusive(job => TERMINAL.includes(job.stage)));
  }
  latest() { return this.http.get<IndexResult | null>('/api/sessions/latest'); }

  // Analiz
  search(sessionId: string, question: string, topK: number, documents?: string[]) {
    return this.http.post<SearchResponse>('/api/search', {
      session_id: sessionId, question, top_k: topK, prepare_prompt: false, documents, mode: 'search'
    });
  }
  summaryJob(sessionId: string, documents: string[], length: string) {
    return this.http.post<{ job_id: string }>('/api/summary/jobs', { session_id: sessionId, documents, length });
  }
  reportJob(sessionId: string, documents: string[], template: string, topic: string) {
    return this.http.post<{ job_id: string }>('/api/reports/jobs', { session_id: sessionId, documents, template, topic, length: 'detailed' });
  }
  exportReport(report: Report, format: 'pdf' | 'html' | 'docx') {
    return this.http.post(`/api/reports/export/${format}`, report, { responseType: 'blob' });
  }
  previewReport(report: Report) {
    return this.http.post('/api/reports/export/html', report, { responseType: 'text' });
  }
  // Yapay zekâ ile soru sorma
  ask(sessionId: string, question: string) {
    return this.http.post<AskResponse>('/api/ask', { session_id: sessionId, question });
  }
  modelSettings() { return this.http.get<ModelSettings>('/api/model/settings'); }
  saveModelSettings(change: ModelSettingsChange) { return this.http.put<ModelSettings>('/api/model/settings', change); }
  testModel(providerId: string) { return this.http.post<{ ok: boolean; message: string }>(`/api/model/test/${providerId}`, {}); }
  prompt(sessionId: string, question: string, sources: { source: string; ordinal: number }[]) {
    return this.http.post<{ prompt: string; omitted_count: number; task?: string }>('/api/prompts', {
      session_id: sessionId, question, sources, mode: 'search'
    });
  }
}

/** takeWhile(..., true) eşdeğeri; okunurluk için. */
function takeUntilInclusive<T>(done: (value: T) => boolean) {
  return (source: Observable<T>) => new Observable<T>(subscriber => source.subscribe({
    next: value => { subscriber.next(value); if (done(value)) subscriber.complete(); },
    error: e => subscriber.error(e), complete: () => subscriber.complete()
  }));
}

export function errorText(e: any, fallback: string): string {
  const detail = e?.error?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return fallback;
  return e?.status === 0 ? 'ARCA yerel servisine ulaşılamıyor. Uygulamanın açık olduğundan emin olun.' : fallback;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 / 1024).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} MB`;
  return `${(bytes / 1024 ** 3).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} GB`;
}

export async function downloadBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
