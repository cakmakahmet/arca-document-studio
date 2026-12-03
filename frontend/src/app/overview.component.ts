import { Component, computed, effect, inject, signal } from '@angular/core';
import { ApiService, LibraryStats, errorText, formatSize } from './api.service';
import { StateService } from './state.service';

const R = 54, C = 2 * Math.PI * R;

@Component({
  selector: 'app-overview',
  standalone: true,
  template: `
  <div class="page">
    @if (!state.howToHidden()) {
      <section class="info how" aria-label="Nasıl çalışır">
        <strong>ARCA nasıl çalışır?</strong>
        <span><b>1</b> Belgeleri kütüphaneye ekleyin</span>
        <span><b>2</b> Çalışacaklarınızı seçin, aranabilir hale gelsin</span>
        <span><b>3</b> Konu yazın; ilgili cümleler konumuyla gelsin</span>
        <span class="spacer"></span>
        <button type="button" class="btn ghost sm" (click)="state.go('help')">Daha fazla bilgi</button>
        <button type="button" class="icon-btn" aria-label="Bu bilgiyi gizle" (click)="state.hideHowTo()">✕</button>
      </section>
    }

    <header class="page-head">
      <div><h1>Genel Bakış</h1><p>Kütüphanenizin güncel durumu</p></div>
      <div class="row">
        <button type="button" class="btn" (click)="state.go('library')">Belge yükle</button>
        <button type="button" class="btn primary" (click)="state.openSelector()" [disabled]="!stats()?.documents">Belgede aramaya başla</button>
      </div>
    </header>

    @if (error()) { <div class="errbox">{{ error() }}</div> }

    @if (stats(); as s) {
      @if (!s.documents) {
        <section class="card empty">
          <h2>Kütüphaneniz boş</h2>
          <p class="small muted">Başlamak için PDF, Word veya metin belgelerinizi ekleyin. Belgeler bu bilgisayarda saklanır.</p>
          <button type="button" class="btn primary" (click)="state.go('library')">İlk belgemi ekle</button>
        </section>
      } @else {
        <section class="grid-4" aria-label="Özet sayılar">
          <div class="card kpi"><span>Belge</span><strong>{{ s.documents }}</strong><small>{{ typeLine() }}</small></div>
          <div class="card kpi"><span>Toplam boyut</span><strong>{{ size(s.size_bytes) }}</strong><small>{{ folderCount() }}</small></div>
          <div class="card kpi"><span>Sayfa</span><strong>{{ s.pages.toLocaleString('tr-TR') }}</strong><small>PDF belgelerde</small></div>
          <div class="card kpi"><span>Aranabilir</span><strong>{{ s.searchable }} / {{ s.documents }}</strong>
            <small>{{ s.states.not_indexed ? 'Kalan ' + s.states.not_indexed + ' belge ilk seçildiğinde indekslenir' : 'Tüm belgeler aramaya hazır' }}</small></div>
        </section>

        <section class="grid-2">
          <div class="card">
            <div><h2>Arama durumu</h2><p class="small muted">Aranabilir belgeler analizde beklemeden açılır. İndekslenmemiş olanlar ilk seçildiklerinde hazırlanır.</p></div>
            <div class="row donut-row">
              <svg width="132" height="132" viewBox="0 0 140 140" role="img" [attr.aria-label]="donutLabel()">
                <circle cx="70" cy="70" r="54" fill="none" stroke="#EEF1F5" stroke-width="18" />
                @for (d of donut(); track d.label) {
                  <circle cx="70" cy="70" r="54" fill="none" [attr.stroke]="d.color" stroke-width="18"
                          [attr.stroke-dasharray]="d.dash" [attr.stroke-dashoffset]="d.offset" transform="rotate(-90 70 70)" />
                }
                <text x="70" y="68" text-anchor="middle" font-size="24" font-weight="700" fill="#0F172A">{{ s.searchable }}/{{ s.documents }}</text>
                <text x="70" y="88" text-anchor="middle" font-size="12" fill="#5B6474">aranabilir</text>
              </svg>
              <ul class="legend">
                @for (d of donut(); track d.label) { <li><span class="sw" [style.background]="d.color"></span>{{ d.label }} <strong>{{ d.count }}</strong></li> }
              </ul>
            </div>
          </div>
          <div class="card">
            <h2>Klasörlere göre belge sayısı</h2>
            @for (f of folders(); track f.name) {
              <div class="bar-row">
                <span class="name">{{ f.name }}</span>
                <div class="bar"><div [style.width.%]="f.pct" [style.background]="f.system ? '#94A3B8' : '#1D4ED8'"></div></div>
                <span class="small muted num">{{ f.count }} · {{ size(f.size_bytes) }}</span>
              </div>
            }
          </div>
        </section>

        <section class="grid-2">
          <div class="card">
            <h2>En büyük belgeler</h2>
            @for (d of s.largest; track d.id) {
              <div class="line"><span class="ellipsis">{{ d.name }}</span><span class="small muted">{{ size(d.size_bytes) }}{{ d.pages ? ' · ' + d.pages + ' sf' : '' }}</span></div>
            }
          </div>
          <div class="card">
            <div><h2>Dikkat isteyenler</h2>
              <p class="small muted">Bu belgelerin bazı sayfaları taranmış ya da okunamadı. Aramada bu sayfalardaki bilgi eksik veya hatalı çıkabilir.</p></div>
            @for (a of s.attention; track a.id) {
              <div class="warnbox"><strong class="ellipsis block">{{ a.name }}</strong>@for (n of a.notes; track n) { <span class="block">{{ n }}</span> }</div>
            } @empty { <p class="small muted">Şu an dikkat isteyen belge yok. Belgeler indekslendikçe burada görünür.</p> }
          </div>
        </section>
      }
    } @else if (!error()) {
      <div class="progress indeterminate" aria-label="Yükleniyor"><div></div></div>
    }
  </div>`,
  styles: [`
    .how { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 22px; }
    .how b { display: inline-flex; width: 22px; height: 22px; border-radius: 11px; background: #fff; color: var(--accent); align-items: center; justify-content: center; font-size: 12px; margin-right: 6px; }
    .empty { align-items: flex-start; }
    .donut-row { gap: 28px; }
    .legend { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; font-size: 14px; }
    .legend li { display: flex; align-items: center; gap: 10px; }
    .sw { width: 12px; height: 12px; border-radius: 3px; }
    .bar-row { display: grid; grid-template-columns: 120px minmax(0, 1fr) 110px; align-items: center; gap: 12px; font-size: 14px; }
    .bar-row .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .bar { height: 10px; background: #EEF1F5; border-radius: 5px; }
    .bar div { height: 10px; border-radius: 5px; min-width: 4px; }
    .num { text-align: right; }
    .line { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-top: 1px solid var(--soft); font-size: 14px; }
    .ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .block { display: block; }
  `]
})
export class OverviewComponent {
  state = inject(StateService);
  private api = inject(ApiService);
  stats = signal<LibraryStats | null>(null);
  error = signal('');
  size = formatSize;

  constructor() {
    effect(() => { this.state.libraryVersion(); this.load(); });
  }

  load() {
    this.api.stats().subscribe({ next: s => { this.stats.set(s); this.error.set(''); },
      error: e => this.error.set(errorText(e, 'Kütüphane bilgisi alınamadı.')) });
  }

  typeLine = computed(() => (this.stats()?.by_type ?? []).map(t => `${t.count} ${t.type.toUpperCase()}`).join(' · '));
  folderCount = computed(() => {
    const folders = (this.stats()?.by_folder ?? []).filter(f => !f.system);
    return folders.length ? `${folders.length} klasör ve Diğer` : 'Klasör yok';
  });
  folders = computed(() => {
    const list = (this.stats()?.by_folder ?? []).filter(f => f.count > 0 || !f.system);
    const max = Math.max(1, ...list.map(f => f.count));
    return list.map(f => ({ ...f, pct: (f.count / max) * 100 }));
  });
  donut = computed(() => {
    const s = this.stats();
    if (!s || !s.documents) return [];
    const parts = [
      { label: 'Aranabilir', count: s.states.searchable, color: '#1D4ED8' },
      { label: 'Aranabilir, uyarılı', count: s.states.searchable_with_warnings, color: '#F59E0B' },
      { label: 'Henüz indekslenmedi', count: s.states.not_indexed, color: '#CBD5E1' },
      { label: 'İşlenemedi', count: s.states.error, color: '#B91C1C' }
    ].filter(p => p.count > 0);
    let used = 0;
    return parts.map(p => {
      const len = C * p.count / s.documents;
      const item = { ...p, dash: `${len.toFixed(2)} ${(C - len).toFixed(2)}`, offset: (-used).toFixed(2) };
      used += len;
      return item;
    });
  });
  donutLabel = computed(() => this.donut().map(d => `${d.label}: ${d.count}`).join(', '));
}
