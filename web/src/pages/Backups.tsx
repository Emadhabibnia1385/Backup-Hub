import {
  Chip, ConfirmDialog, type DataColumn, formatNumber, KeyValueList, LinkButton, ListPage, type ListPageFilter, Notice, PageHeader,
  RowActions, SidePanel, StatusChip, type StatusTone,
} from '@nyxon/nasim';
import { type ListOptions, useListUrlState } from '@nyxon/nasim/list';
import { useState } from 'react';
import { api, useAction, useCatalog, useGet, type Backup, type Delivery, type Destination, type Server } from '../api';
import { ago, fullMoment, moment, size } from '../format';
import { PanelName } from '../parts';
import { t } from '../strings';

const LIST: ListOptions = { pageSize: 20, pageSizes: [20, 50, 100], filters: { server: null, panel: null } };
const TONES: Record<string, StatusTone> = { ok: 'success', pending: 'info', failed: 'danger' };

const counts = (backup: Backup) =>
  Object.entries(t.backups.counts).filter(([key]) => backup.counts[key] !== undefined)
    .map(([key, say]) => say(formatNumber(backup.counts[key] ?? 0))).join(t.common.comma);

const Sent = ({ deliveries }: { deliveries: Delivery[] }) =>
  deliveries.length ? (
    <span className="flex flex-wrap gap-1">
      {deliveries.map((item) => (
        <StatusChip key={item.name} size="sm" tone={TONES[item.status] ?? 'neutral'}
          label={`${item.name}: ${t.backups.delivery[item.status] ?? item.status}`} />
      ))}
    </span>
  ) : <span className="text-muted">{t.backups.notSent}</span>;

const COLUMNS: DataColumn<Backup>[] = [
  {
    id: 'server', header: t.backups.server, isRowHeader: true,
    cell: (row) => (
      <span className="inline-flex items-center gap-2 font-medium">
        {row.server}
        {row.pinned && <Chip size="sm" variant="soft">{t.backups.pinned}</Chip>}
      </span>
    ),
  },
  { id: 'panel', header: t.backups.panel, cell: (row) => <PanelName panel={row} /> },
  { id: 'time', header: t.backups.time, cardSummary: true, priority: 'high', cell: (row) => moment(row.created_at) },
  { id: 'size', header: t.backups.size, align: 'end', cell: (row) => size(row.size) },
  { id: 'content', header: t.backups.content, priority: 'low', cell: (row) => counts(row) || t.backups.engines[row.engine] || row.engine },
  { id: 'sent', header: t.backups.sent, cell: (row) => <Sent deliveries={row.deliveries} /> },
];

export function Backups() {
  const list = useListUrlState(LIST);
  const servers = useGet<Server[]>('/servers').data ?? [];
  const catalog = useCatalog().data?.panels ?? [];
  const filters: ListPageFilter[] = [
    { id: 'server', label: t.backups.server, selectionMode: 'single', options: servers.map((s) => ({ id: String(s.id), label: s.name })) },
    { id: 'panel', label: t.backups.panel, selectionMode: 'single', options: catalog.map((p) => ({ id: p.id, label: p.title })) },
  ];
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title={t.backups.title} description={t.backups.hint} />
      <BackupList list={list} filters={filters} search={t.backups.search} />
    </div>
  );
}

export function BackupList({ list, filters, server, search }: {
  list: ReturnType<typeof useListUrlState>; filters?: ListPageFilter[]; server?: number; search: string | false;
}) {
  const { q, page, size: rows, filters: chosen } = list.params;
  const query = new URLSearchParams({ page: String(page), size: String(rows) });
  if (q) query.set('q', q);
  const only = server ?? chosen.server?.[0];
  if (only) query.set('server', String(only));
  if (chosen.panel?.[0]) query.set('panel', chosen.panel[0]);
  const result = useGet<{ rows: Backup[]; total: number }>(`/backups?${query}`, { every: 15, enabled: list.isReady });
  const targets = (useGet<Destination[]>('/destinations').data ?? []).filter((item) => item.enabled);
  const [opened, setOpened] = useState<string>();
  const [removing, setRemoving] = useState<Backup>();
  const verify = useAction((id: number) => api(`/backups/${id}/verify`, 'POST'), { done: t.backups.verified });
  const pin = useAction((id: number) => api(`/backups/${id}`, 'PATCH', { pinned: true }), { done: t.backups.pinnedDone });
  const unpin = useAction((id: number) => api(`/backups/${id}`, 'PATCH', { pinned: false }), { done: t.backups.unpinnedDone });
  const send = useAction((value: { id: number; target: number }) =>
    api(`/backups/${value.id}/send`, 'POST', { destination_id: value.target }), { done: t.backups.sending });
  const remove = useAction((id: number) => api(`/backups/${id}`, 'DELETE'), { done: t.backups.removed });
  const shown = result.data?.rows.find((row) => String(row.id) === opened);
  const link = (row: Backup, part: string) => `/api/backups/${row.id}/download?part=${part}`;
  const hasDatabase = (row: Backup) => row.engine !== 'files' && row.engine !== '';

  const act = (row: Backup, id: string) => {
    if (id === 'all' || id === 'db') window.location.assign(link(row, id));
    else if (id === 'verify') verify.mutate(row.id);
    else if (id === 'pin') (row.pinned ? unpin : pin).mutate(row.id);
    else if (id === 'remove') setRemoving(row);
    else if (id.startsWith('send-')) send.mutate({ id: row.id, target: Number(id.slice(5)) });
  };
  return (
    <>
      <ListPage
        list={list}
        label={t.backups.title}
        search={search}
        columns={server ? COLUMNS.map((c) => (c.id === 'server' ? { ...c, isRowHeader: false, hideOnCard: true } : c))
          .filter((c) => c.id !== 'server').map((c) => (c.id === 'time' ? { ...c, isRowHeader: true } : c)) : COLUMNS}
        rows={result.data?.rows}
        total={result.data?.total}
        getRowId={(row) => String(row.id)}
        isError={result.isError}
        refetch={result.refetch}
        filters={filters}
        emptyTitle={t.backups.empty}
        empty={t.backups.emptyHint}
        emptyAction={server ? undefined : <LinkButton href="/servers">{t.servers.title}</LinkButton>}
        onRowAction={setOpened}
        rowActions={(row) => (
          <RowActions
            label={t.common.actionsOf(`${row.server}${t.common.comma}${moment(row.created_at)}`)}
            items={[
              { id: 'all', label: t.backups.download },
              ...(hasDatabase(row) ? [{ id: 'db', label: t.backups.downloadDb }] : []),
              { id: 'verify', label: t.backups.verify },
              { id: 'pin', label: row.pinned ? t.backups.unpin : t.backups.pin },
              ...targets.map((item) => ({ id: `send-${item.id}`, label: t.backups.sendTo(item.name) })),
              { id: 'remove', label: t.backups.remove, tone: 'danger' as const },
            ]}
            onAction={(id) => act(row, id)}
          />
        )}
      />
      <SidePanel
        isOpen={shown !== undefined}
        onOpenChange={(open) => !open && setOpened(undefined)}
        title={shown?.server ?? t.backups.detail}
        description={shown && fullMoment(shown.created_at)}
        footer={shown && (
          <>
            {hasDatabase(shown) && <LinkButton variant="secondary" href={link(shown, 'db')} download>{t.backups.downloadDb}</LinkButton>}
            <LinkButton href={link(shown, 'all')} download>{t.backups.download}</LinkButton>
          </>
        )}
      >
        {shown && (
          <div className="flex flex-col gap-4">
            <KeyValueList
              items={[
                { label: t.backups.panel, value: <PanelName panel={shown} /> },
                { label: t.backups.engine, value: t.backups.engines[shown.engine] ?? shown.engine },
                counts(shown) !== '' && { label: t.backups.content, value: counts(shown) },
                { label: t.backups.size, value: size(shown.size) },
                { label: t.backups.sent, value: <Sent deliveries={shown.deliveries} /> },
                { label: t.backups.checked, value: shown.checked_at ? ago(shown.checked_at) : t.common.never },
                { label: t.backups.checksum, value: <span className="break-all">{shown.sha256}</span>, ltr: true },
              ]}
            />
            {shown.deliveries.filter((item) => item.error).map((item) => (
              <Notice key={item.name} tone="danger" title={item.name}>{item.error}</Notice>
            ))}
            {shown.notes.length > 0 && <Notice tone="warning" title={t.backups.notes}>{shown.notes.join(' ')}</Notice>}
          </div>
        )}
      </SidePanel>
      <ConfirmDialog
        isOpen={removing !== undefined}
        onOpenChange={(open) => !open && setRemoving(undefined)}
        tone="danger"
        title={t.backups.removeTitle}
        description={removing && t.backups.removeText(removing.server, moment(removing.created_at))}
        impact={t.backups.removeImpact}
        confirmLabel={t.backups.remove}
        onConfirm={() => (removing ? remove.mutateAsync(removing.id).then(() => setOpened(undefined)) : undefined)}
      />
    </>
  );
}
