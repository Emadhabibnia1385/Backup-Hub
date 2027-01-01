import {
  ColumnChart, EmptyState, formatNumber, LinkButton, LinkList, Notice, PageHeader, PageSkeleton, SectionCard, StatCard,
} from '@nyxon/nasim';
import { useGet, type Backup, type Overview } from '../api';
import { ago, day, dayOfMonth, size } from '../format';
import { Icon } from '../icons';
import { LoadError, ServerStatus } from '../parts';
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
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label={t.overview.healthy} icon={<Icon name="agent" />} hint={t.overview.healthyHint}
          value={t.overview.healthyValue(formatNumber(data.servers.ok), formatNumber(active))} />
        <StatCard label={t.overview.today} icon={<Icon name="clock" />} hint={t.overview.last24}
          value={formatNumber(data.backups_day)} />
        <StatCard label={t.overview.sent} icon={<Icon name="send" />} value={formatNumber(data.sent_day)}
          hint={data.send_failed_day ? t.overview.sentFailed(formatNumber(data.send_failed_day))
            : data.destinations ? t.overview.last24 : t.overview.noDestination} />
        <StatCard label={t.overview.disk} icon={<Icon name="disk" />} value={size(data.storage.backups)}
          hint={t.overview.diskFree(size(data.storage.free))} />
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {bad > 0 && (
          <SectionCard title={t.overview.attention} className="lg:col-span-2">
            <LinkList
              aria-label={t.overview.attention}
              items={data.attention.map((server) => ({
                id: String(server.id),
                label: server.name,
                href: `/servers/${server.id}`,
                description: server.last_error ?? t.overview.lastOk(server.last_ok_at ? ago(server.last_ok_at) : t.common.never),
                value: <ServerStatus server={server} />,
              }))}
            />
          </SectionCard>
        )}
        <SectionCard title={t.overview.recent}
          actions={<LinkButton size="sm" variant="ghost" href="/backups">{t.overview.recentAll}</LinkButton>}>
          <LinkList aria-label={t.overview.recent} emptyText={t.overview.chartEmpty} items={data.recent.map(recentRow)} />
        </SectionCard>
        <SectionCard title={t.overview.chart}>
          <ColumnChart
            title={t.overview.chartSummary(formatNumber(sum('ok')), formatNumber(sum('failed')))}
            summary={t.overview.chartSummary(formatNumber(sum('ok')), formatNumber(sum('failed')))}
            empty={t.overview.chartEmpty}
            points={data.series.map((item) => ({
              key: item.day,
              label: dayOfMonth(item.day),
              value: item.ok,
              tooltip: t.overview.chartPoint(day(item.day), formatNumber(item.ok), formatNumber(item.failed)),
            }))}
            table={{
              showLabel: t.overview.chartTable,
              label: t.overview.chart,
              columns: t.overview.chartColumns,
              rows: data.series.map((item) => ({
                key: item.day, cells: [day(item.day), formatNumber(item.ok), formatNumber(item.failed)],
              })),
            }}
          />
        </SectionCard>
      </div>
    </div>
  );
}

const recentRow = (backup: Backup) => ({
  id: String(backup.id),
  label: backup.server,
  href: `/servers/${backup.server_id}`,
  icon: <Icon name="backups" />,
  description: `${backup.title} · ${size(backup.size)}`,
  value: <span className="text-sm text-muted">{ago(backup.created_at)}</span>,
});
