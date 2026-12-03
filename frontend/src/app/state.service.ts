import { Injectable, computed, inject, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { ApiService, IndexResult, Job, Report, Source, errorText } from './api.service';

export type Page = 'overview' | 'library' | 'analysis' | 'settings' | 'keys' | 'help';

/** Uygulama genelindeki durum: sayfa, çalışma seti, indeksleme işi ve bildirimler. */
@Injectable({ providedIn: 'root' })
export class StateService {
  private api = inject(ApiService);

  reportDraft = signal<Report | null>(null);
  page = signal<Page>('overview');
  online = signal(true);
  /** Arama yapılan belgeler: oturum ve içindeki belge adları. */
  workset = signal<IndexResult | null>(null);
  worksetNames = computed(() => this.workset()?.documents.map(d => d.name) ?? []);
  selectorOpen = signal(false);
  selectorPreselect = signal<string[]>([]);
  indexJob = signal<Job | null>(null);
  libraryVersion = signal(0);  // kütüphane değişince artar; ekranlar yeniden yükler
  toast = signal<{ text: string; error: boolean } | null>(null);
  /** Aramada bulunup Prompt sekmesine aktarılan kaynaklar. */
  promptSources = signal<Source[]>([]);
  onboarding = signal(readFlag('arca-ilk-acilis') !== 'goruldu');
  howToHidden = signal(readFlag('arca-nasil-gizli') === '1');
  private watching?: Subscription;
  private toastTimer?: ReturnType<typeof setTimeout>;

  go(page: Page) { this.page.set(page); }

  notify(text: string, error = false) {
    this.toast.set({ text, error });
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => this.toast.set(null), error ? 7000 : 4000);
  }

  openSelector(preselect: string[] = []) {
    this.selectorPreselect.set(preselect);
    this.selectorOpen.set(true);
  }

  finishOnboarding() { writeFlag('arca-ilk-acilis', 'goruldu'); this.onboarding.set(false); }
  hideHowTo() { writeFlag('arca-nasil-gizli', '1'); this.howToHidden.set(true); }

  restoreLatest() {
    this.api.latest().subscribe({ next: r => { if (r) this.workset.set(r); }, error: () => {} });
  }

  /** Kütüphane belgelerinden çalışma seti hazırlar; bitince Analiz'e geçer. */
  prepare(ids: string[], then?: () => void) {
    this.api.indexLibrary(ids).subscribe({
      next: started => this.track(started.job_id, then),
      error: e => this.notify(errorText(e, 'Belgeler hazırlanamadı.'), true)
    });
  }

  track(jobId: string, then?: () => void) {
    this.watching?.unsubscribe();
    this.indexJob.set({ id: jobId, stage: 'queued' });
    this.watching = this.api.watch(jobId).subscribe({
      next: job => {
        this.indexJob.set(job);
        if (job.stage === 'completed') {
          this.workset.set(job.result as IndexResult);
          this.indexJob.set(null);
          this.libraryVersion.update(v => v + 1);
          const failed = (job.result as IndexResult).failed;
          this.notify(failed.length ? `Hazır; ${failed.length} belge işlenemedi.` : 'Belgeler aramaya hazır.', failed.length > 0);
          then?.();
        } else if (job.stage === 'failed' || job.stage === 'cancelled') {
          this.indexJob.set(null);
          this.libraryVersion.update(v => v + 1);
          if (job.stage === 'failed') this.notify(job.error || 'Belgeler hazırlanamadı.', true);
        }
      },
      error: e => { this.indexJob.set(null); this.notify(errorText(e, 'İşlem durumu alınamadı.'), true); }
    });
  }

  cancelIndex() {
    const job = this.indexJob();
    if (job) this.api.cancel(job.id).subscribe({ error: () => {} });
  }
}

function readFlag(key: string): string | null { try { return localStorage.getItem(key); } catch { return null; } }
function writeFlag(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* özel pencere */ } }

export const STAGES: Record<string, string> = {
  uploading: 'Yükleniyor', queued: 'Sırada', extracting: 'Metin okunuyor', ocr: 'Taranmış sayfa metne çevriliyor (OCR)',
  indexing: 'Arama dizini hazırlanıyor', completed: 'Tamamlandı', failed: 'Başarısız', cancelled: 'İptal edildi',
  loading: 'Belge hazırlanıyor', summarizing: 'Cümleler taranıyor', validating: 'Kaynaklar doğrulanıyor', reporting: 'Rapor düzenleniyor'
};

export function jobLine(job: Job): string {
  const stage = STAGES[job.stage] ?? job.stage;
  const where = job.document ? ` · ${job.document}` : '';
  const page = job.page && job.pages ? ` · sayfa ${job.page} / ${job.pages}` : '';
  return stage + where + page;
}

/** Çok belgeli işte kaçıncı belgede olunduğu: "2 / 5 belge". */
export function jobDocCount(job: Job): string {
  const docs = job.documents ?? [];
  const index = docs.indexOf(job.document ?? '');
  return docs.length > 1 && index >= 0 ? `${index + 1} / ${docs.length} belge` : '';
}

/** Toplam ilerleme yüzdesi; sayfa bilgisi yoksa null (belirsiz çubuk). */
export function jobPercent(job: Job): number | null {
  if (job.stage === 'indexing') return 100;
  if (!job.page || !job.pages) return null;
  const docs = job.documents ?? [];
  const count = Math.max(docs.length, 1);
  const index = Math.max(docs.indexOf(job.document ?? ''), 0);
  return Math.min(99, Math.round(100 * (index + job.page / job.pages) / count));
}
