import { NasimApp, type NasimNavigateOptions } from '@nyxon/nasim';
import { QueryClientProvider } from '@tanstack/react-query';
import { createRoot } from 'react-dom/client';
import { navigate as go } from 'wouter/use-browser-location';
import { queryClient } from './api';
import { App } from './App';
import './index.css';

// Module scope, so it is stable: React Aria rebuilds every link when it changes.
const navigate = (href: string, options?: NasimNavigateOptions) => go(href, { replace: options?.replace });

createRoot(document.getElementById('root') as HTMLElement).render(
  <NasimApp navigate={navigate} accent="#0f766e">
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </NasimApp>,
);
