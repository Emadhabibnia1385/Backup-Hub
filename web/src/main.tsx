import { NasimApp, type NasimNavigateOptions } from '@nyxon/nasim';
import { QueryClientProvider } from '@tanstack/react-query';
import { createRoot } from 'react-dom/client';
import { navigate as go } from 'wouter/use-browser-location';
import { queryClient } from './api';
import { App } from './App';
import { language } from './language';
import { t } from './strings';
import './index.css';

// Module scope, so it is stable: React Aria rebuilds every link when it changes.
const navigate = (href: string, options?: NasimNavigateOptions) => go(href, { replace: options?.replace });

document.title = t.common.brand;
createRoot(document.getElementById('root') as HTMLElement).render(
  <NasimApp locale={language === 'fa' ? 'fa-IR' : 'en-US'} navigate={navigate} accent="#0f766e">
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </NasimApp>,
);
