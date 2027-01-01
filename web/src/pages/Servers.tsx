import { type DataColumn, LinkButton, ListPage, PageHeader, RowActions } from '@nyxon/nasim';
import { type ListOptions, useListUrlState, useLocalList } from '@nyxon/nasim/list';
import { useLocation } from 'wouter';
import { api, useAction, useGet, type Server, type Status } from '../api';
import { ago, minutes } from '../format';
import { DayStrip, PanelNames, ServerStatus } from '../parts';
import { t } from '../strings';

const LIST: ListOptions = { pageSize: 20, pageSizes: [20, 50, 100], filters: { status: null } };
const STATES: Status[] = ['ok', 'late', 'failing', 'waiting', 'paused'];

const COLUMNS: DataColumn<Server>[] = [
  { id: 'name', header: t.servers.name, isRowHeader: true, cell: (row) => <span className="font-medium">{row.name}</span> },
  { id: 'status', header: t.servers.status, cardSummary: true, priority: 'high', cell: (row) => <ServerStatus server={row} /> },
  { id: 'days', header: t.days.title, cardSummary: true, cell: (row) => <DayStrip days={row.days} /> },
  { id: 'panels', header: t.servers.panel, cell: (row) => <PanelNames panels={row.panels} /> },
  { id: 'last', header: t.servers.last, cell: (row) => (row.last_ok_at ? ago(row.last_ok_at) : t.common.never) },
  { id: 'interval', header: t.servers.every, cell: (row) => minutes(row.interval_minutes), priority: 'low' },
  { id: 'mode', header: t.servers.mode, cell: (row) => t.mode[row.mode], priority: 'low' },
];

export function Servers() {
  const [, go] = useLocation();
  const list = useListUrlState(LIST);
  const query = useGet<Server[]>('/servers', { every: 10 });
  const all = query.data ?? [];
  const { rows, total } = useLocalList(all, list.params);
  const backup = useAction((id: number) => api(`/servers/${id}/backup`, 'POST'), { done: t.servers.queued });
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title={t.servers.title} description={t.servers.hint} />
      <ListPage
        list={list}
        label={t.servers.title}
        columns={COLUMNS}
        rows={query.data && rows}
        total={total}
        getRowId={(row) => String(row.id)}
        isError={query.isError}
        refetch={query.refetch}
        tabs={all.length > 1 ? [
          { id: 'all', label: t.servers.all, count: all.length },
          ...STATES.map((id) => ({ id, label: t.status[id], count: all.filter((row) => row.status === id).length }))
            .filter((tab) => tab.count),
        ] : undefined}
        actions={<LinkButton href="/servers/new">{t.servers.add}</LinkButton>}
        emptyTitle={t.servers.empty}
        empty={t.servers.emptyHint}
        emptyAction={<LinkButton href="/servers/new">{t.servers.add}</LinkButton>}
        onRowAction={(id) => go(`/servers/${id}`)}
        rowActions={(row) => (
          <RowActions
            label={t.common.actionsOf(row.name)}
            items={[
              { id: 'open', label: t.servers.open },
              ...(row.mode === 'legacy' || !row.enabled || !row.connected ? [] : [{ id: 'backup', label: t.servers.backupNow }]),
            ]}
            onAction={(id) => (id === 'open' ? go(`/servers/${row.id}`) : backup.mutate(row.id))}
          />
        )}
      />
    </div>
  );
}
