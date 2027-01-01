import {
  Card, Collapsible, type DataColumn, DataTable, EmptyState, formatNumber, LinkButton, LinkList, Notice, PageHeader, PageSkeleton,
  SectionCard,
} from '@nyxon/nasim';
import { useGet, type Backup, type Overview } from '../api';
import { ago, day, dayOfMonth, size } from '../format';
import { Icon } from '../icons';
import { DayStrip, LoadError, Mixed, ServerStatus } from '../parts';
import { t } from '../strings';

export function Home() {
  const query = useGet<Overview>('/overview', { every: 20 });
  const data = query.data;
  if (query.error && !data) return <LoadError error={query.error} retry={query.refetch} />;
  if (!data) return <PageSkeleton header stats={4} rows={4} />;
  if (!data.total_servers)
    return (
      <>
        <PageHeader title={t.overview.title} />
        <EmptyState icon={<Icon name="servers" />} title={t.overview.welcome} description={t.overview.welcomeHint}
          action={{ label: t.servers.add, href: '/servers/new' }} />
      </>
    );
  const bad = data.attention.length;
  const active = data.total_servers - data.servers.paused;
  const sum = (key: 'ok' | 'failed') => data.series.reduce((total, item) => total + item[key], 0);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t.overview.title}
        description={bad ? t.overview.someBad(formatNumber(bad)) : data.servers.waiting ? undefined : t.overview.allGood}
        actions={<LinkButton href="/servers/new">{t.servers.add}</LinkButton>}
      />
      {!data.destinations && (
        <Notice tone="warning" title={t.overview.connectBale}>
          <span className="flex flex-col items-start gap-3">
            {t.overview.connectBaleHint}
            <LinkButton size="sm" variant="secondary" href="/destinations">{t.overview.connectBaleAction}</LinkButton>
          </span>
        </Notice>
      )}
      <Card>
        <Card.Content>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
            <Figure label={t.overview.healthy} hint={t.overview.healthyHint}
              value={t.overview.healthyValue(formatNumber(data.servers.ok), formatNumber(active))} />
            <Figure label={t.overview.today} hint={t.overview.last24} value={formatNumber(data.backups_day)} />
            <Figure label={t.overview.sent} value={formatNumber(data.sent_day)}
              hint={data.send_failed_day ? t.overview.sentFailed(formatNumber(data.send_failed_day))
                : data.destinations ? t.overview.last24 : t.overview.noDestination} />
            <Figure label={t.overview.disk} value={size(data.storage.backups)} hint={t.overview.diskFree(size(data.storage.free))} />
          </dl>
        </Card.Content>
      </Card>
      {bad > 0 && (
        <SectionCard title={t.overview.attention}>
          <LinkList
            aria-label={t.overview.attention}
            items={data.attention.map((server) => ({
              id: String(server.id),
              label: server.name,
              href: `/servers/${server.id}`,
              description: server.last_error ?? t.overview.lastOk(server.last_ok_at ? ago(server.last_ok_at) : t.common.never),
              value: (
                <span className="flex items-center gap-4">
                  <span className="hidden sm:inline-flex"><DayStrip days={server.days} /></span>
                  <ServerStatus server={server} />
                </span>
              ),
            }))}
          />
        </SectionCard>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-5">
        <SectionCard title={t.overview.chart} className="lg:col-span-3"
          description={t.overview.chartSummary(formatNumber(sum('ok')), formatNumber(sum('failed')))}>
          <History series={data.series} />
        </SectionCard>
        <SectionCard title={t.overview.recent} className="lg:col-span-2"
          actions={<LinkButton size="sm" variant="ghost" href="/backups">{t.overview.recentAll}</LinkButton>}>
          <LinkList aria-label={t.overview.recent} emptyText={t.overview.chartEmpty} items={data.recent.map(recentRow)} />
        </SectionCard>
      </div>
    </div>
  );
}

const Figure = ({ label, value, hint }: { label: string; value: string; hint: string }) => (
  <div className="flex flex-col gap-1">
    <dt className="text-sm text-muted">{label}</dt>
    <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
    <dd className="text-sm text-muted">{hint}</dd>
  </div>
);

/** Good runs stay quiet, so the days with a failure are what the eye finds. */
function History({ series }: { series: Overview['series'] }) {
  const peak = Math.max(...series.map((item) => item.ok + item.failed));
  if (!peak) return <p className="text-sm text-muted">{t.overview.chartEmpty}</p>;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex h-56 items-stretch gap-1 sm:gap-2" aria-hidden>
        {series.map((item) => (
          <div key={item.day} className="flex min-w-0 flex-1 flex-col gap-2"
            title={t.overview.chartPoint(day(item.day), formatNumber(item.ok), formatNumber(item.failed))}>
            <div className="flex flex-1 flex-col justify-end gap-0.5 border-b border-separator">
              {item.failed > 0 && <span className="min-h-1 rounded-sm bg-danger" style={{ height: `${(item.failed / peak) * 100}%` }} />}
              {item.ok > 0 && <span className="min-h-1 rounded-sm bg-success/55" style={{ height: `${(item.ok / peak) * 100}%` }} />}
            </div>
            <span className="text-center text-xs text-muted tabular-nums">{dayOfMonth(item.day)}</span>
          </div>
        ))}
      </div>
      <div className="flex gap-4 text-sm text-muted" aria-hidden>
        <span className="flex items-center gap-2"><span className="size-2 rounded-xs bg-success/55" />{t.overview.chartOk}</span>
        <span className="flex items-center gap-2"><span className="size-2 rounded-xs bg-danger" />{t.overview.chartFailed}</span>
      </div>
      <Collapsible title={t.overview.chartTable}>
        <DataTable ariaLabel={t.overview.chart} status="ready" density="compact" rows={series} getRowId={(item) => item.day}
          empty={t.overview.chartEmpty} columns={DAYS} />
      </Collapsible>
    </div>
  );
}

const DAYS: DataColumn<Overview['series'][number]>[] = [
  { id: 'day', header: t.overview.chartDay, isRowHeader: true, cell: (item) => day(item.day) },
  { id: 'ok', header: t.overview.chartOk, align: 'end', cell: (item) => formatNumber(item.ok) },
  { id: 'failed', header: t.overview.chartFailed, align: 'end', cell: (item) => formatNumber(item.failed) },
];

const recentRow = (backup: Backup) => ({
  id: String(backup.id),
  label: backup.server,
  href: `/servers/${backup.server_id}`,
  description: <Mixed text={`${backup.title}${t.common.comma}${size(backup.size)}`} />,
  value: <span className="text-sm text-muted">{ago(backup.created_at)}</span>,
});
