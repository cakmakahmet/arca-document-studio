import { Component, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpEventType } from '@angular/common/http';
import { ApiService, Folder, LibraryDoc, UploadResult, errorText, formatSize } from './api.service';
import { StateService } from './state.service';

@Component({
  selector: 'app-library',
  standalone: true,
  imports: [FormsModule],
  template: `
  <div class="page" (dragover)="dragOver($event)" (dragleave)="dragging.set(false)" (drop)="drop($event)">
    <header class="page-head">
      <div><h1>Kütüphane</h1><p>{{ documents().length }} belge · {{ size(totalSize()) }} · {{ searchableCount() }}'i aranabilir</p></div>
      <div class="row">
        <label class="sr-only" for="lib-search">Belge adıyla ara</label>
        <input id="lib-search" class="input search" type="search" placeholder="Belge adıyla ara" [ngModel]="query()" (ngModelChange)="query.set($event)" />
        <div class="toggle" role="group" aria-label="Görünüm">
          <button type="button" [attr.aria-pressed]="view() === 'shelf'" (click)="setView('shelf')">Raf</button>
          <button type="button" [attr.aria-pressed]="view() === 'list'" (click)="setView('list')">Liste</button>
        </div>
        <button type="button" class="btn primary" (click)="picker.click()" [disabled]="uploading()">+ Belge yükle</button>
        <input #picker type="file" multiple hidden accept=".pdf,.docx,.txt,.md" (change)="pick($event)" />
      </div>
    </header>

    <div class="legend card tight">
      <span><span class="dot ok"></span> <b>Aranabilir:</b> indekslendi, analizde hemen kullanılır</span>
      <span><span class="dot idle"></span> <b>İndekslenmedi:</b> analiz için seçildiğinde bir kez hazırlanır</span>
      <span><span class="dot warn"></span> <b>Uyarı:</b> bazı sayfalar taranmış ya da okunamadı</span>
      <span class="spacer"></span>
      <label class="small"><input type="checkbox" [(ngModel)]="indexOnUpload" /> Yükledikten sonra hemen aramaya hazırla</label>
    </div>

    @if (uploading()) {
      <div class="card tight" role="status"><span class="small">{{ uploadText() }}</span><div class="progress"><div [style.width.%]="uploadPct()"></div></div></div>
    }
    @if (dragging()) { <div class="dropzone">Dosyaları bırakın — {{ currentFolderName() }} klasörüne eklenecek</div> }

    <div class="layout">
      <nav class="folders" aria-label="Klasörler">
        <button type="button" class="folder" [attr.aria-current]="folder() === 'all' ? 'true' : null" (click)="folder.set('all')"><span>Tümü</span><span class="muted">{{ allCount() }}</span></button>
        @for (f of folders(); track f.name) {
          <button type="button" class="folder" [attr.aria-current]="folder() === key(f) ? 'true' : null" (click)="folder.set(key(f))"><span class="ellipsis">{{ f.name }}</span><span class="muted">{{ f.count }}</span></button>
        }
        @if (newFolder() !== null) {
          <form class="new-folder" (submit)="createFolder(); $event.preventDefault()">
            <label class="sr-only" for="nf">Yeni klasör adı</label>
            <input id="nf" class="input" [ngModel]="newFolder()" (ngModelChange)="newFolder.set($event)" name="nf" maxlength="80" placeholder="Klasör adı" autofocus />
            <div class="row"><button class="btn sm primary" type="submit">Oluştur</button><button class="btn sm ghost" type="button" (click)="newFolder.set(null)">Vazgeç</button></div>
          </form>
        } @else {
          <button type="button" class="btn sm add" (click)="newFolder.set('')">+ Yeni klasör</button>
        }
        @if (selectedFolder(); as f) {
          <div class="folder-actions">
            <button type="button" class="btn ghost sm" (click)="renameFolder(f)">Yeniden adlandır</button>
            <button type="button" class="btn ghost sm danger" (click)="deleteFolder(f)">Klasörü sil</button>
          </div>
        }
      </nav>

      <section class="docs" aria-label="Belgeler">
        @if (!visible().length) {
          <div class="card empty">
            <h2>{{ documents().length ? 'Bu görünümde belge yok' : 'Kütüphaneniz boş' }}</h2>
            <p class="small muted">Belge eklemek için “Belge yükle” düğmesini kullanın ya da dosyaları bu alana sürükleyin. PDF (taranmış PDF için OCR), DOCX, TXT ve MD desteklenir.</p>
          </div>
        } @else if (view() === 'shelf') {
          <div class="shelf">
            @for (d of visible(); track d.id) {
              <div class="item">
                <div class="cover" [class.picked]="picked().has(d.id)">
                  <div class="band" [class.txt]="d.type !== 'pdf'">{{ d.type.toUpperCase() }}</div>
                  <div class="lines"><i></i><i></i><i></i><i></i></div>
                  @if (d.warnings.length) { <span class="warn-dot" [title]="d.warnings.join(' · ')"></span> }
                  <label class="check"><input type="checkbox" [checked]="picked().has(d.id)" (change)="toggle(d.id)" [attr.aria-label]="d.name + ' seç'" /></label>
                </div>
                <div class="board" aria-hidden="true"></div>
                <div class="meta">
                  <span class="title" [title]="d.name">{{ d.name }}</span>
                  <span class="xs muted">{{ d.folder }} · {{ size(d.size_bytes) }}</span>
                  <span class="state xs" [class.ok]="d.state === 'searchable'"><span class="dot" [class.ok]="d.state === 'searchable'" [class.idle]="d.state !== 'searchable'"></span>{{ stateLabel(d) }}</span>
                </div>
              </div>
            }
          </div>
        } @else {
          <div class="card table-wrap">
            <table class="data">
              <thead><tr><th scope="col"><span class="sr-only">Seç</span></th><th scope="col">Belge</th><th scope="col">Klasör</th><th scope="col">Boyut</th><th scope="col">Sayfa</th><th scope="col">Durum</th></tr></thead>
              <tbody>
                @for (d of visible(); track d.id) {
                  <tr [class.picked]="picked().has(d.id)">
                    <td><input type="checkbox" [checked]="picked().has(d.id)" (change)="toggle(d.id)" [attr.aria-label]="d.name + ' seç'" /></td>
                    <td class="ellipsis name">{{ d.name }}</td><td class="muted">{{ d.folder }}</td>
                    <td class="muted">{{ size(d.size_bytes) }}</td><td class="muted">{{ d.pages ?? '–' }}</td>
                    <td><span class="badge" [class.ok]="d.state === 'searchable'" [class.idle]="d.state === 'not_indexed'" [class.bad]="d.state === 'error'">{{ stateLabel(d) }}</span>
                      @if (d.warnings.length) { <span class="badge warn" [title]="d.warnings.join(' · ')">Uyarı</span> }</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>

    @if (picked().size) {
      <div class="selbar" role="region" aria-label="Seçim işlemleri">
        <span>{{ picked().size }} belge seçili @if (pickedNew()) { <span class="dim">· {{ pickedNew() }}'i ilk kez indekslenecek</span> }</span>
        <label class="sr-only" for="move-to">Taşınacak klasör</label>
        <select id="move-to" class="select dark" [ngModel]="moveTarget()" (ngModelChange)="moveTo($event)">
          <option value="">Taşı…</option>
          @for (f of folders(); track f.name) { <option [value]="key(f)">{{ f.name }}</option> }
        </select>
        <button type="button" class="btn sm darkbtn" (click)="remove()">Sil</button>
        <button type="button" class="btn sm" (click)="clear()">Seçimi kaldır</button>
        <button type="button" class="btn sm primary" (click)="searchPicked()">Seçilenlerde ara</button>
      </div>
    }
  </div>`,
  styles: [`
    .search { width: 220px; }
    .toggle { display: inline-flex; border: 1px solid var(--border-strong); border-radius: 8px; overflow: hidden; }
    .toggle button { min-height: 42px; padding: 0 14px; border: 0; background: #fff; cursor: pointer; }
    .toggle button + button { border-left: 1px solid var(--border-strong); }
    .toggle button[aria-pressed="true"] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
    .legend { flex-direction: row; flex-wrap: wrap; align-items: center; gap: 8px 20px; font-size: 13px; color: var(--text-2); }
    .legend b { font-weight: 600; }
    .dropzone { border: 2px dashed var(--accent); border-radius: 10px; padding: 18px; text-align: center; color: var(--accent); background: var(--accent-softer); }
    .layout { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
    .folders { flex: 1 1 180px; max-width: 210px; display: flex; flex-direction: column; gap: 2px; }
    .folder { display: flex; justify-content: space-between; gap: 8px; align-items: center; min-height: 40px; padding: 0 12px; border-radius: 8px; border: 0; background: transparent; font-size: 14px; cursor: pointer; text-align: left; }
    .folder:hover { background: var(--soft); }
    .folder[aria-current="true"] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
    .add { margin-top: 8px; border-style: dashed; justify-content: flex-start; }
    .new-folder { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
    .folder-actions { display: flex; flex-direction: column; align-items: flex-start; margin-top: 8px; }
    .docs { flex: 999 1 520px; min-width: 0; }
    .empty { align-items: flex-start; }
    .shelf { display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 26px 20px; }
    .item { display: flex; flex-direction: column; align-items: center; }
    .cover { position: relative; width: 92px; height: 120px; background: #fff; border: 1px solid #DDE2E9; border-radius: 4px 4px 2px 2px; overflow: hidden; }
    .cover.picked { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
    .band { height: 24px; background: var(--accent); color: #fff; font-size: 10px; font-weight: 700; letter-spacing: .08em; display: flex; align-items: center; padding: 0 8px; }
    .band.txt { background: #64748B; }
    .lines { padding: 8px; display: flex; flex-direction: column; gap: 5px; }
    .lines i { display: block; height: 4px; background: #E2E8F0; border-radius: 2px; }
    .lines i:nth-child(1) { width: 80%; } .lines i:nth-child(2) { width: 92%; } .lines i:nth-child(3) { width: 64%; } .lines i:nth-child(4) { width: 86%; }
    .warn-dot { position: absolute; top: 31px; right: 7px; width: 9px; height: 9px; border-radius: 5px; background: var(--warn-dot); border: 2px solid #fff; }
    .check { position: absolute; right: 4px; bottom: 4px; width: 26px; height: 26px; display: flex; align-items: center; justify-content: center; background: #fff; border-radius: 6px; cursor: pointer; }
    .check input { width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
    .board { width: 100%; height: 3px; background: #CBD2DC; border-radius: 2px; box-shadow: 0 7px 9px -5px rgba(15, 23, 42, .35); }
    .meta { margin-top: 10px; width: 100%; display: flex; flex-direction: column; gap: 2px; text-align: center; }
    .title { font-size: 12.5px; font-weight: 500; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
    .state { display: flex; justify-content: center; align-items: center; gap: 5px; color: var(--muted); }
    .state.ok { color: var(--ok); }
    .ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    td.name { max-width: 340px; font-weight: 500; }
    .selbar { position: sticky; bottom: 16px; align-self: center; display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 10px 10px 18px; background: #0F172A; color: #fff; border-radius: 12px; box-shadow: 0 8px 24px rgba(15,23,42,.25); }
    .selbar .dim { color: #94A3B8; }
    .select.dark { width: auto; min-height: 36px; background: #1E293B; color: #fff; border-color: #334155; }
    .darkbtn { background: transparent; color: #fff; border-color: #334155; }
    .darkbtn:hover { background: #1E293B; color: #fff; }
  `]
})
export class LibraryComponent {
  state = inject(StateService);
  private api = inject(ApiService);
  size = formatSize;
  documents = signal<LibraryDoc[]>([]);
  folders = signal<Folder[]>([]);
  folder = signal<string>('all');
  query = signal('');
  view = signal<'shelf' | 'list'>(readView());
  picked = signal<Set<string>>(new Set());
  newFolder = signal<string | null>(null);
  moveTarget = signal('');
  dragging = signal(false);
  uploading = signal(false);
  uploadPct = signal(0);
  uploadText = signal('');
  indexOnUpload = false;

  constructor() { effect(() => { this.state.libraryVersion(); this.load(); }); }

  load() {
    this.api.documents().subscribe({ next: r => {
      this.documents.set(r.documents);
      const ids = new Set(r.documents.map(d => d.id));
      this.picked.update(p => new Set([...p].filter(id => ids.has(id))));
    }, error: e => this.state.notify(errorText(e, 'Belgeler alınamadı.'), true) });
    this.api.folders().subscribe({ next: r => this.folders.set(r.folders) });
  }

  key(f: Folder) { return f.system ? 'other' : f.id!; }
  allCount = computed(() => this.documents().length);
  totalSize = computed(() => this.documents().reduce((s, d) => s + d.size_bytes, 0));
  searchableCount = computed(() => this.documents().filter(d => d.state === 'searchable').length);
  selectedFolder = computed(() => this.folders().find(f => !f.system && f.id === this.folder()) ?? null);
  currentFolderName = computed(() => this.folder() === 'all' || this.folder() === 'other' ? 'Diğer' : this.selectedFolder()?.name ?? 'Diğer');
  visible = computed(() => {
    const q = this.query().trim().toLocaleLowerCase('tr-TR');
    return this.documents().filter(d =>
      (this.folder() === 'all' || (this.folder() === 'other' ? d.folder_id === null : d.folder_id === this.folder()))
      && (!q || d.name.toLocaleLowerCase('tr-TR').includes(q)));
  });
  pickedNew = computed(() => this.documents().filter(d => this.picked().has(d.id) && d.state !== 'searchable').length);

  stateLabel(d: LibraryDoc) { return d.state === 'searchable' ? 'Aranabilir' : d.state === 'error' ? 'İşlenemedi' : 'İndekslenmedi'; }
  setView(v: 'shelf' | 'list') { this.view.set(v); try { localStorage.setItem('arca-kutuphane-gorunum', v); } catch { } }
  toggle(id: string) { this.picked.update(p => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; }); }
  clear() { this.picked.set(new Set()); }

  dragOver(e: DragEvent) { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); this.dragging.set(true); } }
  drop(e: DragEvent) { e.preventDefault(); this.dragging.set(false); this.upload(Array.from(e.dataTransfer?.files ?? [])); }
  pick(e: Event) { const input = e.target as HTMLInputElement; this.upload(Array.from(input.files ?? [])); input.value = ''; }

  upload(files: File[]) {
    if (!files.length || this.uploading()) return;
    if (files.length > 20) { this.state.notify('Bir seferde en fazla 20 belge yükleyin.', true); return; }
    const folderId = this.folder() === 'all' || this.folder() === 'other' ? null : this.folder();
    this.uploading.set(true); this.uploadPct.set(0); this.uploadText.set(`${files.length} belge yükleniyor…`);
    this.api.upload(files, folderId, this.indexOnUpload).subscribe({
      next: event => {
        if (event.type === HttpEventType.UploadProgress && event.total) {
          this.uploadPct.set(Math.round(100 * event.loaded / event.total));
          if (event.loaded === event.total) this.uploadText.set('Belgeler kütüphaneye kaydediliyor…');
        }
        if (event.type === HttpEventType.Response) this.uploaded(event.body!);
      },
      error: e => { this.uploading.set(false); this.state.notify(errorText(e, 'Yükleme tamamlanamadı.'), true); }
    });
  }

  private uploaded(r: UploadResult) {
    this.uploading.set(false);
    const parts = [];
    if (r.added.length) parts.push(`${r.added.length} belge eklendi`);
    if (r.existing.length) parts.push(`${r.existing.length} belge zaten kütüphanedeydi`);
    if (r.failed.length) parts.push(`${r.failed.length} dosya eklenemedi: ${r.failed.join('; ')}`);
    this.state.notify(parts.join(' · ') || 'Değişiklik yok.', r.failed.length > 0);
    this.state.libraryVersion.update(v => v + 1);
    if (r.job_id) this.state.track(r.job_id, () => this.state.go('analysis'));
  }

  createFolder() {
    const name = (this.newFolder() ?? '').trim();
    if (!name) return;
    this.api.createFolder(name).subscribe({
      next: f => { this.newFolder.set(null); this.state.libraryVersion.update(v => v + 1); this.folder.set(f.id!); },
      error: e => this.state.notify(errorText(e, 'Klasör oluşturulamadı.'), true)
    });
  }
  renameFolder(f: Folder) {
    const name = prompt('Klasörün yeni adı', f.name)?.trim();
    if (!name || name === f.name) return;
    this.api.renameFolder(f.id!, name).subscribe({ next: () => this.state.libraryVersion.update(v => v + 1),
      error: e => this.state.notify(errorText(e, 'Klasör adı değiştirilemedi.'), true) });
  }
  deleteFolder(f: Folder) {
    if (!confirm(`“${f.name}” klasörü silinsin mi? İçindeki ${f.count} belge silinmez, Diğer'e taşınır.`)) return;
    this.api.deleteFolder(f.id!).subscribe({ next: () => { this.folder.set('all'); this.state.libraryVersion.update(v => v + 1); },
      error: e => this.state.notify(errorText(e, 'Klasör silinemedi.'), true) });
  }

  moveTo(target: string) {
    if (!target) return;
    const folderId = target === 'other' ? null : target;
    const ids = [...this.picked()];
    let left = ids.length;
    ids.forEach(id => this.api.move(id, folderId).subscribe({
      next: () => { if (--left === 0) { this.state.notify(`${ids.length} belge taşındı.`); this.state.libraryVersion.update(v => v + 1); this.moveTarget.set(''); } },
      error: e => this.state.notify(errorText(e, 'Belge taşınamadı.'), true)
    }));
  }
  remove() {
    const ids = [...this.picked()];
    if (!confirm(`${ids.length} belge kütüphaneden silinsin mi? Bu işlem geri alınamaz; özgün dosyalarınız etkilenmez.`)) return;
    let left = ids.length;
    ids.forEach(id => this.api.deleteDocument(id).subscribe({
      next: () => { if (--left === 0) { this.clear(); this.state.notify(`${ids.length} belge silindi.`); this.state.libraryVersion.update(v => v + 1); } },
      error: e => this.state.notify(errorText(e, 'Belge silinemedi.'), true)
    }));
  }
  searchPicked() { this.state.openSelector([...this.picked()]); }
}

function readView(): 'shelf' | 'list' { try { return localStorage.getItem('arca-kutuphane-gorunum') === 'list' ? 'list' : 'shelf'; } catch { return 'shelf'; } }
