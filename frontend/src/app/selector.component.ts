import { Component, HostListener, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, Folder, LibraryDoc, errorText, formatSize } from './api.service';
import { StateService } from './state.service';

@Component({
  selector: 'app-selector',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="overlay" (click)="close()">
    <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="sel-title" (click)="$event.stopPropagation()">
      <header>
        <div class="row">
          <h2 id="sel-title" class="title">Hangi belgelerde arama yapılsın?</h2>
          <span class="spacer"></span>
          <button type="button" class="icon-btn" aria-label="Kapat" (click)="close()">✕</button>
        </div>
        <p class="small muted">Seçtiğiniz belgeler çalışma setini oluşturur. Arama, öne çıkanlar, rapor ve prompt yalnızca bu belgelerden yapılır.</p>
      </header>
      <div class="content">
        <details class="info">
          <summary><strong>İndeksleme nedir, neden bekliyorum?</strong></summary>
          <p class="explain">ARCA bir belgeyi ilk kez kullanırken baştan sona okur ve kitabın arkasındaki dizin gibi, hangi bilginin nerede geçtiğini kaydeder. Bu bir kez yapılır; sonraki aramalarda belge yeniden okunmaz. Taranmış PDF'lerde sayfaların önce metne çevrilmesi gerektiği için bu adım daha uzun sürer.</p>
        </details>
        <div class="row">
          <label class="sr-only" for="sel-search">Belge adıyla ara</label>
          <input id="sel-search" class="input grow" type="search" placeholder="Belge adıyla ara" [ngModel]="query()" (ngModelChange)="query.set($event)" />
          <button type="button" class="btn" (click)="all()">{{ allPicked() ? 'Seçimi temizle' : 'Görünenlerin hepsini seç' }}</button>
        </div>
        <div class="row" role="group" aria-label="Klasöre göre süz">
          <button type="button" class="chip" [attr.aria-pressed]="folder() === 'all'" (click)="folder.set('all')">Tümü</button>
          @for (f of folders(); track f.name) {
            @if (f.count) { <button type="button" class="chip" [attr.aria-pressed]="folder() === key(f)" (click)="folder.set(key(f))">{{ f.name }}</button> }
          }
        </div>
        @if (!documents().length) {
          <p class="small muted">Kütüphanede belge yok. Önce Kütüphane'den belge ekleyin.</p>
        } @else {
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th scope="col"><span class="sr-only">Seç</span></th><th scope="col">Belge</th><th scope="col">Klasör</th><th scope="col">Boyut</th><th scope="col">Durum</th></tr></thead>
              <tbody>
                @for (d of visible(); track d.id) {
                  <tr [class.picked]="picked().has(d.id)" (click)="toggle(d.id)">
                    <td><input type="checkbox" [checked]="picked().has(d.id)" (click)="$event.stopPropagation()" (change)="toggle(d.id)" [attr.aria-label]="d.name + ' seç'" /></td>
                    <td class="name">{{ d.name }}</td>
                    <td class="muted">{{ d.folder }}</td>
                    <td class="muted">{{ size(d.size_bytes) }}</td>
                    <td>
                      @if (d.state === 'searchable') { <span class="badge ok">Aranabilir</span> }
                      @else if (picked().has(d.id)) { <span class="badge new">İlk kez indekslenecek</span> }
                      @else if (d.state === 'error') { <span class="badge bad">İşlenemedi</span> }
                      @else { <span class="badge idle">İndekslenmedi</span> }
                      @if (d.warnings.length) { <span class="badge warn" [title]="d.warnings.join(' · ')">Uyarı</span> }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </div>
      <footer>
        <div class="summary">
          <strong>{{ picked().size }} belge seçildi</strong>
          <span class="small muted">{{ footerLine() }}</span>
        </div>
        <button type="button" class="btn" (click)="close()">Vazgeç</button>
        <button type="button" class="btn primary" [disabled]="!picked().size || picked().size > 20 || busy()" (click)="start()">
          {{ fresh().length ? 'Hazırla ve aramaya başla' : 'Aramaya başla' }}</button>
      </footer>
    </section>
  </div>`,
  styles: [`
    .title { font-size: 20px; font-weight: 700; }
    .grow { flex: 1 1 260px; width: auto; }
    .explain { margin-top: 8px; line-height: 1.6; }
    summary { cursor: pointer; }
    tr { cursor: pointer; }
    td.name { max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }
    .summary { display: flex; flex-direction: column; gap: 2px; margin-right: auto; max-width: 460px; }
  `]
})
export class SelectorComponent {
  private api = inject(ApiService);
  private state = inject(StateService);
  size = formatSize;
  documents = signal<LibraryDoc[]>([]);
  folders = signal<Folder[]>([]);
  folder = signal('all');
  query = signal('');
  picked = signal<Set<string>>(new Set(this.state.selectorPreselect()));
  busy = signal(false);

  constructor() {
    this.api.documents().subscribe({ next: r => {
      this.documents.set(r.documents);
      if (!this.picked().size) {  // varsayılan: mevcut çalışma setindeki belgeler
        const names = new Set(this.state.worksetNames());
        this.picked.set(new Set(r.documents.filter(d => names.has(d.name)).map(d => d.id)));
      }
    }, error: e => this.state.notify(errorText(e, 'Belgeler alınamadı.'), true) });
    this.api.folders().subscribe({ next: r => this.folders.set(r.folders) });
  }

  key(f: Folder) { return f.system ? 'other' : f.id!; }
  visible = computed(() => {
    const q = this.query().trim().toLocaleLowerCase('tr-TR');
    return this.documents().filter(d =>
      (this.folder() === 'all' || (this.folder() === 'other' ? d.folder_id === null : d.folder_id === this.folder()))
      && (!q || d.name.toLocaleLowerCase('tr-TR').includes(q)));
  });
  pickedDocs = computed(() => this.documents().filter(d => this.picked().has(d.id)));
  fresh = computed(() => this.pickedDocs().filter(d => d.state !== 'searchable'));
  allPicked = computed(() => this.visible().length > 0 && this.visible().every(d => this.picked().has(d.id)));
  footerLine = computed(() => {
    const n = this.picked().size;
    if (!n) return 'Arama yapılacak belgeleri işaretleyin.';
    if (n > 20) return 'Bir çalışma setinde en fazla 20 belge olabilir.';
    const fresh = this.fresh();
    if (!fresh.length) return 'Hepsi aranabilir; beklemeden açılır.';
    const scanned = fresh.some(d => d.type === 'pdf' && (d.pages ?? 0) > 50);
    return `${n - fresh.length}'i aranabilir. ${fresh.length} belge bir kez indekslenecek; ${scanned ? 'büyük PDF\'ler birkaç dakika sürebilir.' : 'genellikle birkaç saniye sürer.'}`;
  });

  toggle(id: string) { this.picked.update(p => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; }); }
  all() {
    const ids = this.visible().map(d => d.id);
    this.picked.update(p => { const n = new Set(p); this.allPicked() ? ids.forEach(i => n.delete(i)) : ids.forEach(i => n.add(i)); return n; });
  }
  @HostListener('document:keydown.escape') close() { this.state.selectorOpen.set(false); }
  start() {
    this.busy.set(true);
    this.state.prepare([...this.picked()], () => this.state.go('analysis'));
    this.close();
  }
}
