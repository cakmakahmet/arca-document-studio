import { Component, OnInit, inject } from '@angular/core';
import { ApiService } from './api.service';
import { Page, STAGES, StateService, jobDocCount, jobPercent } from './state.service';
import { OverviewComponent } from './overview.component';
import { LibraryComponent } from './library.component';
import { SelectorComponent } from './selector.component';
import { AnalysisComponent } from './analysis.component';
import { HelpComponent } from './help.component';
import { SettingsComponent } from './settings.component';
import { KeysComponent } from './keys.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [OverviewComponent, LibraryComponent, SelectorComponent, AnalysisComponent, HelpComponent, SettingsComponent, KeysComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent implements OnInit {
  state = inject(StateService);
  private api = inject(ApiService);
  docCount = jobDocCount;
  percent = jobPercent;
  stage(stage: string) { return STAGES[stage] ?? stage; }
  pages: { id: Page; label: string }[] = [
    { id: 'overview', label: 'Genel Bakış' },
    { id: 'library', label: 'Kütüphane' },
    { id: 'analysis', label: 'Analiz' },
    { id: 'settings', label: 'Ayarlar' },
    { id: 'help', label: 'Yardım' }
  ];

  ngOnInit() {
    this.api.health().subscribe({ next: () => this.state.online.set(true), error: () => this.state.online.set(false) });
    this.state.restoreLatest();
  }

  retry() { this.ngOnInit(); }
}
