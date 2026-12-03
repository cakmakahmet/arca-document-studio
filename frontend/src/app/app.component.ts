import { CommonModule } from '@angular/common';
import { Component, OnInit, OnDestroy, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse, HttpEventType } from '@angular/common/http';
import { Subscription, timer, exhaustMap } from 'rxjs';
import { AnalysisComponent } from './analysis.component';
import { PromptComponent } from './prompt.component';
import { ButtonModule } from 'primeng/button';
import { TagModule } from 'primeng/tag';
import { ToastModule } from 'primeng/toast';
import { SliderModule } from 'primeng/slider';
import { AccordionModule } from 'primeng/accordion';
import { TextareaModule } from 'primeng/textarea';
import { ProgressSpinnerModule } from 'primeng/progressspinner';
import { MessageService } from 'primeng/api';
import { DocumentService, DocumentSource, IndexedDocument, IndexResponse, SearchResponse } from './document.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule, FormsModule, ButtonModule, TagModule, ToastModule,
    SliderModule, AccordionModule, TextareaModule, ProgressSpinnerModule, AnalysisComponent, PromptComponent
  ],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent implements OnInit, OnDestroy {
  private readonly documents = inject(DocumentService);
  private readonly notifications = inject(MessageService);
  collapsed = localStorage.getItem('arca-menu-collapsed') === 'true' || (!localStorage.getItem('arca-menu-collapsed') && window.innerWidth < 980);
  toggleMenu(): void { this.collapsed = !this.collapsed; localStorage.setItem('arca-menu-collapsed', String(this.collapsed)); }
  readonly icons: Record<string,string> = {studio:'pi-folder-open',search:'pi-search',prompt:'pi-file-edit',summary:'pi-align-left',report:'pi-file-pdf',guide:'pi-question-circle'};
  selectedNumbers: number[] = [];
  transferredSources: DocumentSource[] = [];
  searchDocuments: string[] = [];
  get selectedSources() { return this.searchResult?.sources.filter(s => this.selectedNumbers.includes(s.number)) ?? []; }
  toggleSource(number: number): void { this.selectedNumbers = this.selectedNumbers.includes(number) ? this.selectedNumbers.filter(n => n !== number) : [...this.selectedNumbers, number]; }
  transferToPrompt(): void { this.transferredSources = this.selectedSources; this.activePage = 'prompt'; }
  toggleSearchDocument(name:string):void {this.searchDocuments=this.searchDocuments.includes(name)?this.searchDocuments.filter(d=>d!==name):[...this.searchDocuments,name];this.clearSearch();}
  questionChanged(): void { this.clearSearch(); }
  get processingErrorCount(): number {return (this.indexed?.failed.length ?? 0) + (this.indexed?.warnings.filter(w=>/çalışmadı|tanıyamadı|okunamadı|bulunamadı|hata/i.test(w)).length ?? 0);}
  get processingWarnings(): {text:string;count:number;severity:string}[] {
    const groups = new Map<string,number>();
    for (const warning of this.indexed?.warnings ?? []) {
      const text = warning.replace(/(?:Sayfa|sayfa|Page)\s+\d+/g, 'Sayfa');
      groups.set(text, (groups.get(text) ?? 0) + 1);
    }
    return [...groups].map(([text,count]) => ({text,count,severity:/çalışmadı|tanıyamadı|okunamadı|bulunamadı|hata/i.test(text)?'error':/çevrimdışı OCR/i.test(text)?'info':'warning'}));
  }
  private searchRequest?: Subscription;

  activePage: 'studio' | 'search' | 'prompt' | 'summary' | 'report' | 'guide' = 'studio';
  readonly pages = [{id:'studio' as const,label:'Belgelerim'},{id:'search' as const,label:'Belge Arama'},{id:'summary' as const,label:'Belge Özetleme'},{id:'report' as const,label:'Rapor Oluşturucu'},{id:'prompt' as const,label:'Prompt Oluşturucu'},{id:'guide' as const,label:'Kullanım Rehberi'}];
  get pageTitle(): string { return this.pages.find(p => p.id === this.activePage)?.label ?? ''; }
  processingStatus = '';
  private indexRequest?: Subscription;
  private jobRequest?: Subscription;
  private latestRequest?: Subscription;
  jobId: string | null = null;
  private uploadAccepted = false;
  selectedFiles: File[] = [];
  isDragging = false;
  isIndexing = false;
  isSearching = false;
  isOnline = false;
  indexed: IndexResponse | null = null;
  sessionId: string | null = null;
  question = '';
  topK = 8;
  contextLimit = 26000;
  searchResult: SearchResponse | null = null;
  hasSearched = false;

  ngOnInit(): void {
    if (['#prompt', '#/prompt'].includes(location.hash)) this.activePage = 'prompt';
    this.checkApi();
    const pending = sessionStorage.getItem('arca-index-job');
    if (pending) { this.jobId = pending; this.uploadAccepted = true; this.isIndexing = true; this.watchIndex(pending); }
    this.latestRequest = this.documents.latest().subscribe({next: result => {if (result && !this.selectedFiles.length && !this.sessionId) {this.indexed = result; this.sessionId = result.session_id;this.searchDocuments=result.documents.map(d=>d.name);}}, error: () => { /* Upload remains available if no usable cache exists. */ }});
  }

  ngOnDestroy(): void { this.indexRequest?.unsubscribe(); this.jobRequest?.unsubscribe(); this.latestRequest?.unsubscribe(); this.searchRequest?.unsubscribe(); }

  checkApi(): void {
    this.documents.health().subscribe({
      next: () => this.isOnline = true,
      error: () => this.isOnline = false
    });
  }

  onFileInput(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.addFiles(Array.from(input.files ?? []));
    input.value = '';
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isDragging = true;
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    const target = event.currentTarget as HTMLElement;
    if (target.contains(event.relatedTarget as Node)) return;
    this.isDragging = false;
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.isDragging = false;
    this.addFiles(Array.from(event.dataTransfer?.files ?? []));
  }

  addFiles(files: File[]): void {
    if (this.isIndexing) return;
    const allowed = ['pdf', 'docx', 'txt', 'md'];
    const next = [...this.selectedFiles];
    let rejected = 0;
    for (const file of files) {
      const extension = file.name.split('.').pop()?.toLowerCase() ?? '';
      if (!allowed.includes(extension) || file.size > 500 * 1024 * 1024 || next.length >= 20 ||
          next.some(existing => existing.name.toLowerCase() === file.name.toLowerCase())) {
        rejected++;
        continue;
      }
      if (next.reduce((total, item) => total + item.size, 0) + file.size > 1024 * 1024 * 1024) {
        rejected++;
        continue;
      }
      next.push(file);
    }
    if (rejected) {
      this.notifications.add({ severity: 'warn', summary: 'Bazı dosyalar eklenmedi',
        detail: 'Desteklenen türler PDF, DOCX, TXT, MD. Sınırlar: dosya başına 500 MB, toplam 1 GB, en fazla 20 belge; aynı isimli dosyalar tekrar eklenmez.' });
    }
    if (next.length !== this.selectedFiles.length) {
      this.clearSearch();
      this.selectedFiles = next;
    }
  }

  removeFile(index: number): void {
    if (this.isIndexing) return;
    this.clearSearch();
    this.selectedFiles.splice(index, 1);
  }

  private invalidateIndex(): void {
    this.sessionId = null;
    this.indexed = null; this.searchDocuments=[]; this.transferredSources=[];
    this.clearSearch();
  }

  resetAll(): void {
    if (this.isIndexing || this.isSearching) return;
    if (this.sessionId) this.documents.removeSession(this.sessionId).subscribe({error:e => this.notifyError(e, "Seçim kapatılamadı")});
    this.invalidateIndex();
    this.selectedFiles = [];
    this.question = '';
    this.notifications.add({severity: 'info', summary: 'Çalışma alanı temizlendi'});
  }

  indexFiles(): void {
    if (!this.selectedFiles.length || this.isIndexing || !this.isOnline) return;
    this.clearSearch();
    this.isIndexing = true;
    this.processingStatus = 'Dosyalar yükleniyor…';
    this.jobId = crypto.randomUUID();
    this.uploadAccepted = false;
    this.indexRequest = this.documents.index(this.selectedFiles, this.jobId).subscribe({
      next: event => {
        if (event.type === HttpEventType.UploadProgress) {
          this.processingStatus = event.total ? `Yükleniyor: %${Math.round(100 * event.loaded / event.total)}` : 'Dosyalar yükleniyor…';
          if (event.total && event.loaded === event.total) this.processingStatus = 'Yükleme işleniyor…';
        } else if (event.type === HttpEventType.Response && event.body) {
          this.uploadAccepted = true;
          this.jobId = event.body.job_id;
          sessionStorage.setItem('arca-index-job', this.jobId);
          this.watchIndex(this.jobId);
        }
      }, error: e => {this.finishIndex();this.notifyError(e, 'Belgeler yüklenemedi');}
    });
  }

  private watchIndex(id: string): void {
    this.jobRequest?.unsubscribe();
    this.jobRequest = timer(0, 1500).pipe(exhaustMap(() => this.documents.job(id))).subscribe({
            next: job => {
              const names: Record<string,string> = {uploading:'Dosyalar kabul ediliyor',queued:'İşlem sırasında bekliyor',extracting:'Metin çıkarılıyor',ocr:'Türkçe/İngilizce OCR çalışıyor',indexing:'Arama indeksi hazırlanıyor'};
              this.processingStatus = `${names[job.stage] ?? job.stage}${job.document ? ' · ' + job.document : ''}${job.page ? ' · Sayfa ' + job.page + ' / ' + job.pages : ''}`;
              if (job.stage === 'completed' && job.result) {
                this.indexed = job.result; this.sessionId = job.result.session_id;
                this.searchDocuments=job.result.documents.map((d: IndexedDocument)=>d.name);
                this.finishIndex();
                this.notifications.add({severity:'success',summary:'Belgeler hazır',detail:job.result.cached ? 'Kaydedilmiş indeks yeniden kullanıldı.' : `${job.result.documents.length} belge indekslendi.`});
              } else if (job.stage === 'failed' || job.stage === 'cancelled') {
                this.finishIndex(); this.notifications.add({severity:job.stage === 'failed' ? 'error' : 'info',summary:job.stage === 'failed' ? 'İşlem tamamlanamadı' : 'İşlem iptal edildi',detail:job.error});
              }
            }, error: e => {this.finishIndex();this.notifyError(e, 'İşlem durumu alınamadı');}
    });
  }

  private finishIndex(): void { this.isIndexing = false; this.jobRequest?.unsubscribe(); this.jobId = null; sessionStorage.removeItem('arca-index-job'); }

  cancelIndex(): void {
    if (!this.jobId) return;
    if (!this.uploadAccepted) {
      const id = this.jobId; this.indexRequest?.unsubscribe(); this.finishIndex();
      this.documents.cancel(id).subscribe({error: () => { /* Aborted requests may never reach the server. */ }});
      this.notifications.add({severity:'info',summary:'Yükleme iptal edildi'}); return;
    }
    this.documents.cancel(this.jobId).subscribe({next: () => this.processingStatus = 'İptal isteniyor; çalışan sayfa/indeks adımı tamamlanınca geçici dosyalar temizlenecek.',error:e => this.notifyError(e,'İptal edilemedi')});
  }

  clearSearch(): void {
    this.searchRequest?.unsubscribe();
    this.searchRequest = undefined;
    this.isSearching = false;
    this.searchResult = null;
    this.hasSearched = false;
    this.selectedNumbers = [];
  }

  search(): void {
    if (!this.sessionId || !this.question.trim() || this.isSearching || !this.searchDocuments.length) return;
    this.clearSearch();
    this.isSearching = true;
    this.searchRequest = this.documents.search(this.sessionId, this.question.trim(), this.topK, this.contextLimit, this.searchDocuments).subscribe({
      next: response => {
        this.isSearching = false;
        this.searchResult = response;
        this.hasSearched = true;
        this.selectedNumbers = response.sources.map(s => s.number);
      },
      error: (error: HttpErrorResponse) => {
        this.isSearching = false;
        this.notifyError(error, 'Arama gerçekleştirilemedi');
        if (error.status === 404) this.invalidateIndex();
      }
    });
  }

  handleQuestionKeydown(event: KeyboardEvent): void {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      this.search();
    }
  }

  formatSize(bytes: number): string {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  get totalSize(): number {
    return this.selectedFiles.reduce((sum, file) => sum + file.size, 0);
  }

  get indexedSize(): number {
    return this.indexed?.documents.reduce((sum, file) => sum + file.size, 0) ?? 0;
  }

  private notifyError(error: HttpErrorResponse, title: string): void {
    const detail = typeof error.error?.detail === 'string'
      ? error.error.detail
      : error.status === 0 ? 'Yerel uygulama yanıt vermiyor. Sistem tepsisindeki ARCA simgesini kontrol et.' : 'İşlem sırasında bir hata oluştu.';
    this.notifications.add({severity: 'error', summary: title, detail});
  }
}
