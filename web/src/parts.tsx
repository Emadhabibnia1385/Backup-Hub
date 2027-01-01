import { Chip, ErrorState, FilterChips, formatNumber, LtrText, Notice, NumberField, StatusChip, type StatusTone, Spinner } from '@nyxon/nasim';
import type { Day, PanelInfo, Server, Status } from './api';
import { reason } from './api';
import { minutes } from './format';
import { language } from './language';
import { t } from './strings';

const TONES: Record<Status, StatusTone> = {
  ok: 'success', late: 'warning', failing: 'danger', waiting: 'info', paused: 'neutral',
};

export function ServerStatus({ server, size = 'sm' }: { server: Server; size?: 'sm' | 'md' }) {
  if (server.running) return <StatusChip size={size} tone="info" label={t.running} icon={<Spinner size="sm" color="current" />} />;
  return <StatusChip size={size} tone={TONES[server.status]} label={t.status[server.status]} />;
}

/** Persian with names, paths and commands in it. Each of those keeps its own direction and its Latin digits. */
export const Mixed = ({ text }: { text: string }) => language === 'en' ? <span>{text}</span> : (
  <span>
    {text.split(/([\w/~.-](?:[ -~]*[\w/*])?)/).map((part, index) => (index % 2 ? <LtrText key={index}>{part}</LtrText> : part))}
  </span>
);

export function PanelName({ panel }: { panel: PanelInfo }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <Mixed text={panel.title} />
      {panel.version && <LtrText className="text-sm text-muted">{panel.version}</LtrText>}
      {panel.generation && <Chip size="sm" variant="soft">{panel.generation}</Chip>}
    </span>
  );
}

export function PanelNames({ panels }: { panels: PanelInfo[] }) {
  if (!panels.length) return <span className="text-muted">{t.panel.unknown}</span>;
  return (
    <span className="flex flex-col gap-1">
      {panels.map((panel) => <PanelName key={panel.panel} panel={panel} />)}
    </span>
  );
}

export const FormError = ({ message }: { message: string | null }) =>
  message ? <Notice tone="danger" role="alert">{message}</Notice> : null;

export const LoadError = ({ error, retry }: { error: unknown; retry: () => unknown }) => (
  <ErrorState message={reason(error)} onRetry={() => void retry()} />
);

const PRESETS = [5, 15, 30, 60, 360, 1440];

/** Minutes, typed or picked. */
export function IntervalField({ label, hint, value, onChange, error }: {
  label: string; hint: string; value: number | undefined; onChange: (value: number | undefined) => void; error?: string | null;
}) {
  return (
    <div className="flex flex-col gap-3">
      <NumberField label={label} description={hint} value={value} onChange={onChange} minValue={1} maxValue={10080}
        errorMessage={error} isRequired />
      <FilterChips label={t.add.presets} value={String(value ?? '')} onChange={(next) => onChange(Number(next))}
        options={PRESETS.map((item) => ({ value: String(item), label: minutes(item) }))} />
    </div>
  );
}

/** Height says the same as colour, for eyes that do not tell red from green. */
const DAY: Record<Day, string> = {
  ok: 'h-4 bg-success/55', mixed: 'h-3 bg-warning', failed: 'h-2 bg-danger', none: 'h-0.5 bg-separator',
};

/** One mark for each of the last 14 days of a server. */
export function DayStrip({ days }: { days: Day[] }) {
  const count = (...kinds: Day[]) => formatNumber(days.filter((day) => kinds.includes(day)).length);
  const label = t.days.summary(count('ok'), count('mixed', 'failed'), count('none'));
  return (
    <span role="img" aria-label={label} title={label} className="inline-flex h-4 items-end gap-0.5 align-middle">
      {days.map((day, index) => <span key={index} className={`w-1.5 rounded-xs ${DAY[day]}`} />)}
    </span>
  );
}
