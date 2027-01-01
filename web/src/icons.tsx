const PATHS = {
  home: 'M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z',
  servers: 'M4 5h16v5H4zM4 14h16v5H4zM8 7.5h.01M8 16.500h.01',
  backups: 'M4 7h16v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1zM3 4h18v3H3zM12 10.500v6M9.500 14l2.500 2.500 2.500-2.500',
  send: 'M21 4L3 11l6 2.500L11.500 20zM9 13.500L21 4',
  settings: 'M5 7h8M17 7h2M5 12h2M11 12h8M5 17h8M17 17h2M15 5v4M9 10v4M15 15v4',
  plus: 'M12 5v14M5 12h14',
  agent: 'M12 3l8 4v5c0 5-3.500 8-8 9-4.500-1-8-4-8-9V7zM8.500 12l2.500 2.500 4.500-5',
  terminal: 'M4 5h16v14H4zM7.500 9.500L10 12l-2.500 2.500M12.500 15H16',
  link: 'M10 14a4 4 0 0 0 5.700 0l3-3a4 4 0 0 0-5.700-5.700l-1 1M14 10a4 4 0 0 0-5.700 0l-3 3a4 4 0 0 0 5.700 5.700l1-1',
  clock: 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z',
  disk: 'M4 6c0-1.700 3.600-3 8-3s8 1.300 8 3-3.600 3-8 3-8-1.300-8-3zM4 6v12c0 1.700 3.600 3 8 3s8-1.300 8-3V6M4 12c0 1.700 3.600 3 8 3s8-1.300 8-3',
  pin: 'M9 4h6l-1 6 3 3H7l3-3zM12 13v7',
} as const;

export function Icon({ name, size = 'md' }: { name: keyof typeof PATHS; size?: 'md' | 'lg' }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"
      strokeLinejoin="round" className={size === 'lg' ? 'size-10 shrink-0' : 'size-5 shrink-0'} aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  );
}
