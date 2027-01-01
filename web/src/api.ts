import { toast } from '@nyxon/nasim';
import { QueryClient, useMutation, useQuery } from '@tanstack/react-query';
import { language, otherLanguage, switchLanguage } from './language';
import { t } from './strings';

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly field?: string,
  ) {
    super(message);
  }
}

type Detail = { message?: string; field?: string } | { loc?: (string | number)[] }[] | string | undefined;

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(`/api${path}`, {
      method,
      headers: { 'X-Hub': '1', 'X-Language': language, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(t.common.offline, 0);
  }
  const data = (await answer.json().catch(() => ({}))) as { detail?: Detail };
  if (answer.ok) return data as T;
  if (answer.status === 401 && path !== '/me') void queryClient.invalidateQueries({ queryKey: ['/me'] });
  const detail = data.detail;
  if (Array.isArray(detail)) {
    const field = detail[0]?.loc?.filter((part) => typeof part === 'string').at(-1) as string | undefined;
    throw new ApiError(t.common.invalid, answer.status, field);
  }
  const shaped = typeof detail === 'object' ? detail : undefined;
  throw new ApiError(shaped?.message ?? t.common.failed, answer.status, shaped?.field);
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

/** The hub's alerts and captions follow the panel's language. */
export const changeLanguage = () =>
  void api('/settings', 'PATCH', { language: otherLanguage }).catch(() => undefined).then(switchLanguage);

export const reason = (error: unknown) => (error instanceof Error ? error.message : t.common.failed);

/** What a field of a form shows: only its own error. */
export const fieldError = (error: unknown, field: string) =>
  error instanceof ApiError && error.field === field ? error.message : null;

/** What belongs to none of the fields on screen. */
export const formError = (error: unknown, fields: readonly string[]) =>
  error && !(error instanceof ApiError && error.field && fields.includes(error.field)) ? reason(error) : null;

/** A change on the server. Every list is read again after it; a failure is a toast unless the form shows it. */
export function useAction<T, V = void>(run: (value: V) => Promise<T>, options: { done?: string; quiet?: boolean } = {}) {
  return useMutation({
    mutationFn: run,
    onSuccess: () => {
      if (options.done) toast.success(options.done);
      void queryClient.invalidateQueries();
    },
    onError: (error) => {
      if (!options.quiet) toast.danger(reason(error));
    },
  });
}

export type PanelInfo = { panel: string; title: string; version: string; generation: string };
export type Status = 'ok' | 'late' | 'failing' | 'waiting' | 'paused';
export type Mode = 'agent' | 'ssh' | 'api' | 'legacy';

export type Server = {
  id: number;
  name: string;
  mode: Mode;
  panel: string;
  address: string;
  interval_minutes: number;
  last_seen: number | null;
  last_ok_at: number | null;
  last_error: string | null;
  next_run_at: number;
  agent_version: string | null;
  hostname: string | null;
  created_at: number;
  enabled: boolean;
  status: Status;
  panels: PanelInfo[];
  running: boolean;
  backups: number;
  size: number;
  last_backup_at: number | null;
  connected: boolean;
  /** The last 14 days, oldest first. */
  days: Day[];
};
export type Day = 'ok' | 'mixed' | 'failed' | 'none';

export type Run = {
  id: number;
  cause: string;
  status: 'running' | 'ok' | 'unchanged' | 'partial' | 'failed';
  started_at: number;
  finished_at: number | null;
  saved: number;
  error: string | null;
};

export type ServerDetail = Server & {
  paths: string[];
  host_key: string | null;
  keep_last: number | null;
  keep_daily: number | null;
  keep_weekly: number | null;
  destinations: number[] | null;
  username: string;
  insecure: boolean;
  secrets_set: string[];
  restore: { panel: string; title: string; steps: string[] }[];
  runs: Run[];
};

export type Enrollment = { command: string; expires_at: number; insecure: boolean };

export type Delivery = {
  name: string;
  kind: string;
  status: 'pending' | 'ok' | 'failed' | string;
  error: string | null;
  finished_at: number | null;
  parts_done: number;
  parts_total: number;
};

export type Backup = PanelInfo & {
  id: number;
  server_id: number;
  server: string;
  engine: string;
  size: number;
  sha256: string;
  created_at: number;
  checked_at: number | null;
  pinned: boolean;
  counts: Record<string, number>;
  notes: string[];
  deliveries: Delivery[];
};

export type Kind = 'bale' | 'telegram';
export type Destination = {
  id: number;
  kind: Kind;
  name: string;
  chat_id: string;
  proxy: string;
  every_minutes: number;
  last_ok_at: number | null;
  last_error: string | null;
  enabled: boolean;
  encrypt: boolean;
  discreet: boolean;
  alerts: boolean;
  sent: number;
  pending: number;
};

export type Overview = {
  servers: Record<Status, number>;
  total_servers: number;
  attention: Server[];
  backups_day: number;
  backups_total: number;
  sent_day: number;
  send_failed_day: number;
  destinations: number;
  storage: { backups: number; free: number; total: number };
  series: { day: string; ok: number; failed: number }[];
  recent: Backup[];
};

export type Settings = {
  interval_minutes: number;
  keep_last: number;
  keep_daily: number;
  keep_weekly: number;
  public_url: string;
  legacy_enabled: boolean;
  legacy_ready: boolean;
  archive_password_set: boolean;
  version: string;
  tls: 'self' | 'files' | 'none';
};

export type Catalog = { panels: { id: string; title: string; api: boolean }[]; decrypt: string };

/** Reads an address and, where the screen is live, reads it again every few seconds. */
export const useGet = <T>(path: string, options: { every?: number; enabled?: boolean } = {}) =>
  useQuery<T>({
    queryKey: [path],
    queryFn: () => api<T>(path),
    refetchInterval: options.every ? options.every * 1000 : false,
    enabled: options.enabled,
    placeholderData: (before) => (path.includes('?') ? before : undefined),
  });

export const useCatalog = () =>
  useQuery<Catalog>({ queryKey: ['/catalog'], queryFn: () => api<Catalog>('/catalog'), staleTime: Infinity });
