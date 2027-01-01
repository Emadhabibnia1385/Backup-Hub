import {
  Button, CheckboxGroupField, ConfirmDialog, CopyField, type DataColumn, DataTable, formatNumber, KeyValueList, Link, Modal, Notice,
  NumberField, PageHeader, PageSkeleton, SectionCard, StatusChip, type StatusTone, Tabs, TextField,
} from '@nyxon/nasim';
import { useListState } from '@nyxon/nasim/list';
import { useState } from 'react';
import { useLocation } from 'wouter';
import {
  api, fieldError, formError, useAction, useCatalog, useGet, type Destination, type Enrollment, type Run, type ServerDetail,
} from '../api';
import { ago, minutes, moment, size } from '../format';
import { DayStrip, FormError, IntervalField, LoadError, Mixed, PanelNames, ServerStatus } from '../parts';
import { t } from '../strings';
import { ACCESS_FIELDS, type Access, AccessFields, EMPTY_ACCESS, Install, PanelFields, secretsOf, splitPaths } from './AddServer';
import { BackupList } from './Backups';

export function ServerPage({ id }: { id: number }) {
  const [, go] = useLocation();
  const query = useGet<ServerDetail>(`/servers/${id}`, { every: 5 });
  const [enrollment, setEnrollment] = useState<Enrollment>();
  const [isRemoving, setRemoving] = useState(false);
  const backup = useAction(() => api(`/servers/${id}/backup`, 'POST'), { done: t.servers.queued });
  const enable = useAction((enabled: boolean) => api(`/servers/${id}`, 'PATCH', { enabled }));
  const enroll = useAction(() => api<Enrollment>(`/servers/${id}/enroll`, 'POST'));
  const remove = useAction(() => api(`/servers/${id}`, 'DELETE'), { done: t.detail.removed });
  const list = useListState({ pageSize: 10, filters: { panel: null } });
  const server = query.data;
  if (!server) return query.error ? <LoadError error={query.error} retry={query.refetch} /> : <PageSkeleton header rows={6} />;

  const showCommand = () => enroll.mutate(undefined, { onSuccess: setEnrollment });
  const canInstall = server.mode === 'agent' || server.mode === 'legacy';
  const installLabel = server.mode === 'legacy' ? t.detail.upgrade : t.detail.reinstall;
  const canBackup = server.enabled && server.connected && server.mode !== 'legacy';
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={server.name}
        backHref="/servers"
        description={<PanelNames panels={server.panels} />}
        meta={<ServerStatus server={server} size="md" />}
        actions={canBackup && (
          <Button isPending={backup.isPending || server.running} onPress={() => backup.mutate()}>{t.detail.backup}</Button>
        )}
        moreActions={[
          { id: 'enabled', label: server.enabled ? t.detail.pause : t.detail.resume, onPress: () => enable.mutate(!server.enabled) },
          ...(canInstall ? [{ id: 'install', label: installLabel, onPress: showCommand }] : []),
          { id: 'remove', label: t.detail.remove, tone: 'danger' as const, onPress: () => setRemoving(true) },
        ]}
      />
      {canInstall && (server.mode === 'legacy' || !server.connected) && (
        <Notice tone="info" title={server.mode === 'legacy' ? t.detail.legacy : t.detail.notInstalled}>
          <span className="flex flex-col items-start gap-3">
            {server.mode === 'legacy' ? t.detail.legacyHint : t.detail.notInstalledHint}
            <Button size="sm" variant="secondary" isPending={enroll.isPending} onPress={showCommand}>{installLabel}</Button>
          </span>
        </Notice>
      )}
      {server.last_error && <Notice tone="danger" title={t.detail.lastError}>{server.last_error}</Notice>}
      <SectionCard title={t.detail.state}>
        <KeyValueList
          layout="grid"
          items={[
            { label: t.detail.last, value: server.last_ok_at ? ago(server.last_ok_at) : t.common.never },
            server.enabled && server.mode !== 'legacy' && server.connected && {
              label: t.detail.next,
              value: server.next_run_at * 1000 < Date.now() + 60_000 ? t.detail.soon : moment(server.next_run_at),
            },
            { label: t.days.title, value: <DayStrip days={server.days} /> },
            { label: t.detail.every, value: minutes(server.interval_minutes) },
            { label: t.detail.stored, value: t.detail.storedValue(formatNumber(server.backups), size(server.size)) },
            { label: t.servers.mode, value: t.mode[server.mode] },
            server.last_seen !== null && { label: t.detail.seen, value: ago(server.last_seen) },
            Boolean(server.hostname || server.address) && { label: t.detail.host, value: server.hostname || server.address, ltr: true },
          ]}
        />
      </SectionCard>
      <Tabs
        label={t.detail.tabs}
        isFlush
        items={[
          { id: 'backups', label: t.detail.tabBackups, content: <BackupList list={list} server={id} search={false} /> },
          { id: 'runs', label: t.detail.tabRuns, content: <Runs runs={server.runs} /> },
          { id: 'restore', label: t.detail.tabRestore, content: <Restore server={server} /> },
          { id: 'settings', label: t.detail.tabSettings, content: <ServerSettings server={server} /> },
        ]}
      />
      <Modal isOpen={enrollment !== undefined} onOpenChange={(open) => !open && setEnrollment(undefined)} title={installLabel} size="lg">
        {enrollment && <Install id={id} enrollment={enrollment} />}
      </Modal>
      <ConfirmDialog
        isOpen={isRemoving}
        onOpenChange={setRemoving}
        tone="danger"
        title={t.detail.removeTitle}
        description={t.detail.removeText}
        impact={server.backups ? t.detail.removeImpact(formatNumber(server.backups)) : undefined}
        confirmText={server.backups ? server.name : undefined}
        confirmTextLabel={t.detail.removeType}
        confirmLabel={t.detail.remove}
        onConfirm={() => remove.mutateAsync().then(() => go('/servers'))}
      />
    </div>
  );
}

const RUN_TONES: Record<Run['status'], StatusTone> = {
  running: 'info', ok: 'success', unchanged: 'neutral', partial: 'warning', failed: 'danger',
};
const RUN_COLUMNS: DataColumn<Run>[] = [
  { id: 'time', header: t.detail.runTime, isRowHeader: true, cell: (run) => moment(run.started_at) },
  {
    id: 'status', header: t.detail.runResult, cardSummary: true,
    cell: (run) => <StatusChip size="sm" tone={RUN_TONES[run.status]} label={t.detail.run[run.status]} />,
  },
  { id: 'cause', header: t.detail.runCause, cell: (run) => t.detail.cause[run.cause] ?? run.cause },
  {
    id: 'took', header: t.detail.runTook,
    cell: (run) => (run.finished_at ? t.detail.seconds(formatNumber(Math.max(1, run.finished_at - run.started_at))) : ''),
  },
  { id: 'error', header: t.detail.runError, cell: (run) => <span className="text-sm break-words text-muted">{run.error}</span> },
];

const Runs = ({ runs }: { runs: Run[] }) => (
  <DataTable ariaLabel={t.detail.tabRuns} columns={RUN_COLUMNS} rows={runs} getRowId={(run) => String(run.id)} status="ready"
    cards="md" density="compact" empty={t.detail.noRuns} />
);

function Restore({ server }: { server: ServerDetail }) {
  const catalog = useCatalog();
  return (
    <div className="flex flex-col gap-6">
      <Notice tone="info">{t.detail.restoreHint}</Notice>
      {server.restore.map((guide) => (
        <SectionCard key={guide.panel} title={<Mixed text={t.detail.restoreTitle(guide.title)} />}>
          <ol className="list-decimal space-y-2 ps-5">
            {guide.steps.map((step) => <li key={step}><Mixed text={step} /></li>)}
          </ol>
        </SectionCard>
      ))}
      <SectionCard title={t.detail.decrypt} description={t.detail.decryptHint}>
        <div className="flex flex-col gap-4">
          <CopyField label={t.detail.join} value="cat FILE.tar.gz.enc.part* > FILE.tar.gz.enc" />
          {catalog.data && <CopyField label={t.detail.decryptCommand} value={catalog.data.decrypt} />}
        </div>
      </SectionCard>
    </div>
  );
}

function ServerSettings({ server }: { server: ServerDetail }) {
  const targets = useGet<Destination[]>('/destinations').data;
  const [name, setName] = useState(server.name);
  const [interval, setInterval] = useState<number | undefined>(server.interval_minutes);
  const [panel, setPanel] = useState(server.panel);
  const [paths, setPaths] = useState(server.paths.join('\n'));
  const [address, setAddress] = useState(server.address);
  const [access, setAccess] = useState<Access>({
    ...EMPTY_ACCESS, username: server.username, insecure: server.insecure,
    auth: server.secrets_set.includes('private_key') ? 'key' : server.secrets_set.includes('token') ? 'token' : 'password',
  });
  const [keep, setKeep] = useState({ last: server.keep_last, daily: server.keep_daily, weekly: server.keep_weekly });
  const patch = (value: object) => api<ServerDetail>(`/servers/${server.id}`, 'PATCH', value);
  const general = useAction(() => patch({
    name, interval_minutes: interval, panel, paths: panel === 'custom' ? splitPaths(paths) : [],
  }), { done: t.common.saved, quiet: true });
  const login = useAction(() => patch({ address, secrets: secretsOf(server.mode, panel, access) }), { done: t.common.saved, quiet: true });
  const retention = useAction(() => patch({ keep_last: keep.last, keep_daily: keep.daily, keep_weekly: keep.weekly }), { done: t.common.saved });
  const choose = useAction((ids: string[]) => patch({
    // All of them chosen is stored as «all», so a destination added later is included.
    destinations: ids.length === targets?.length ? null : ids.map(Number),
  }), { done: t.common.saved });
  const forget = useAction(() => patch({ forget_host_key: true }), { done: t.detail.forgotten });
  const isPull = server.mode === 'ssh' || server.mode === 'api';
  const number = (key: keyof typeof keep, label: string, hint: string, least: number) => (
    <NumberField label={label} description={hint} minValue={least} value={keep[key] ?? undefined}
      onChange={(value) => setKeep({ ...keep, [key]: value ?? null })} />
  );
  return (
    <div className="grid items-start gap-6 lg:grid-cols-2">
      <SectionCard title={t.detail.general} description={t.detail.generalHint}>
        <div className="flex flex-col items-stretch gap-5">
          <FormError message={formError(general.error, ['name', 'panel', 'paths', 'interval_minutes'])} />
          <TextField label={t.add.name} value={name} onChange={setName} maxLength={80} isRequired errorMessage={fieldError(general.error, 'name')} />
          {server.mode !== 'legacy' && (
            <>
              <PanelFields mode={server.mode} panel={panel} onPanel={setPanel} paths={paths} onPaths={setPaths} error={general.error} />
              <IntervalField label={t.add.interval} hint={t.add.intervalHint} value={interval} onChange={setInterval}
                error={fieldError(general.error, 'interval_minutes')} />
            </>
          )}
          <Button className="self-start" isPending={general.isPending} isDisabled={!name.trim() || !interval} onPress={() => general.mutate()}>
            {t.common.save}
          </Button>
        </div>
      </SectionCard>
      <div className="flex flex-col gap-6">
        {isPull && (
          <SectionCard title={t.detail.access} description={t.detail.accessHint}>
            <div className="flex flex-col gap-5">
              <FormError message={formError(login.error, ACCESS_FIELDS)} />
              <AccessFields mode={server.mode} panel={server.panel} address={address} onAddress={setAddress} access={access}
                onAccess={setAccess} error={login.error} stored={server.secrets_set} />
              <Button className="self-start" isPending={login.isPending} onPress={() => login.mutate()}>{t.common.save}</Button>
              {server.host_key && (
                <div className="flex flex-col items-start gap-3 border-t border-separator pt-4">
                  <CopyField label={t.detail.hostKey} value={server.host_key} />
                  <p className="text-sm text-muted">{t.detail.forgetKeyHint}</p>
                  <Button size="sm" variant="secondary" isPending={forget.isPending} onPress={() => forget.mutate()}>{t.detail.forgetKey}</Button>
                </div>
              )}
            </div>
          </SectionCard>
        )}
        <SectionCard title={t.detail.retention} description={t.detail.retentionHint}>
          <div className="flex flex-col gap-5">
            {number('last', t.keep.last, t.keep.lastHint, 1)}
            {number('daily', t.keep.daily, t.keep.dailyHint, 0)}
            {number('weekly', t.keep.weekly, t.keep.weeklyHint, 0)}
            <Button className="self-start" isPending={retention.isPending} onPress={() => retention.mutate()}>{t.common.save}</Button>
          </div>
        </SectionCard>
        <SectionCard title={t.detail.targets}>
          {targets?.length ? (
            <CheckboxGroupField label={t.detail.targetsHint} isDisabled={choose.isPending}
              value={(server.destinations ?? targets.map((item) => item.id)).map(String)} onChange={(ids) => choose.mutate(ids)}
              options={targets.map((item) => ({ value: String(item.id), label: item.name }))} />
          ) : (
            <p className="text-sm text-muted">{t.detail.targetsNone} <Link href="/destinations">{t.destinations.add}</Link></p>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
