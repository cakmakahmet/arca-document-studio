import { ApplicationConfig } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { provideAnimationsAsync } from '@angular/platform-browser/animations/async';
import { providePrimeNG } from 'primeng/config';
import { MessageService } from 'primeng/api';
import Aura from '@primeuix/themes/aura';
import { definePreset } from '@primeuix/themes';

const ArcaTheme = definePreset(Aura, {
  semantic: {
    primary: {
      50: '#eef9ff', 100: '#d5effd', 200: '#a7dcf7', 300: '#6fc5ef',
      400: '#39abe2', 500: '#168fcf', 600: '#0774b5', 700: '#0c5e94',
      800: '#164f78', 900: '#1a4365', 950: '#122d45'
    },
    colorScheme: {
      light: {
        primary: {
          color: '{primary.600}', inverseColor: '#ffffff',
          hoverColor: '{primary.700}', activeColor: '{primary.800}'
        }
      }
    }
  }
});

export const appConfig: ApplicationConfig = {
  providers: [
    provideHttpClient(),
    provideAnimationsAsync(),
    providePrimeNG({theme: {preset: ArcaTheme, options: {darkModeSelector: 'none'}}}),
    MessageService
  ]
};
