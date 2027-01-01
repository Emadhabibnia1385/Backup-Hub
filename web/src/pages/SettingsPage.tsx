import {
  Button, FormDialog, NumberField, PageHeader, PageSkeleton, SettingLink, SettingRow, SettingsSection, SettingSwitch, StatusChip, TextField,
} from '@nyxon/nasim';
import { useState } from 'react';
import { api, fieldError, formError, reason, useAction, useGet, type Settings } from '../api';
import { FormError, LoadError } from '../parts';
import { t } from '../strings';

export function SettingsPage() {
  const query = useGet<Settings>('/settings');
  const change = useAction((value: object) => api('/settings', 'PATCH', value), { quiet: true });
  const save = (value: object) => change.mutateAsync(value).catch((error: unknown) => Promise.reject(reason(error)));
  const [isOpen, setOpen] = useState(false);
  const data = query.data;
  if (!data) return query.error ? <LoadError error={query.error} retry={query.refetch} /> : <PageSkeleton header rows={6} />;
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-6">
      <PageHeader title={t.settings.title} description={t.settings.hint} />
      <SettingsSection title={t.settings.plan} description={t.settings.planHint} onSave={save}>
        <NumberField name="interval_minutes" label={t.settings.interval} defaultValue={data.interval_minutes} minValue={1} maxValue={10080} />
        <NumberField name="keep_last" label={t.keep.last} description={t.keep.lastHint} defaultValue={data.keep_last} minValue={1} maxValue={10000} />
        <NumberField name="keep_daily" label={t.keep.daily} description={t.keep.dailyHint} defaultValue={data.keep_daily} minValue={0} maxValue={3650} />
        <NumberField name="keep_weekly" label={t.keep.weekly} description={t.keep.weeklyHint} defaultValue={data.keep_weekly} minValue={0} maxValue={520} />
      </SettingsSection>
      <SettingsSection title={t.settings.archive} description={t.settings.archiveHint}>
        <SettingRow label={t.settings.archive} description={t.destinations.archiveHint}>
          <span className="flex flex-wrap items-center gap-3">
            <StatusChip size="sm" tone={data.archive_password_set ? 'success' : 'warning'}
              label={data.archive_password_set ? t.settings.archiveSet : t.settings.archiveUnset} />
            <Button size="sm" variant="secondary" onPress={() => setOpen(true)}>{t.settings.archiveChange}</Button>
          </span>
        </SettingRow>
        <SettingLink label={t.destinations.title} href="/destinations" />
      </SettingsSection>
      <SettingsSection title={t.settings.network} description={t.settings.networkHint} onSave={save}>
        <TextField name="public_url" label={t.settings.url} description={t.settings.urlHint} dir="ltr" defaultValue={data.public_url} />
        <SettingSwitch label={t.settings.legacy} description={t.settings.legacyHint} value={data.legacy_enabled}
          isDisabled={!data.legacy_ready} disabledReason={data.legacy_ready ? undefined : t.settings.legacyNone}
          confirmOff={t.settings.legacyOff} onSave={(legacy_enabled) => save({ legacy_enabled })} />
      </SettingsSection>
      <SettingsSection title={t.settings.about}>
        <SettingRow label={t.settings.version}><span dir="ltr">{data.version}</span></SettingRow>
        <SettingRow label={t.settings.tls}>{t.settings.tlsKinds[data.tls]}</SettingRow>
      </SettingsSection>
      {isOpen && <ArchivePassword onClose={() => setOpen(false)} />}
    </div>
  );
}

function ArchivePassword({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState('');
  const save = useAction(() => api('/settings', 'PATCH', { archive_password: password }), { done: t.settings.archiveDone, quiet: true });
  return (
    <FormDialog isOpen size="sm" onOpenChange={(open) => !open && onClose()} title={t.settings.archiveChange}
      description={t.settings.archiveWarn} submitLabel={t.common.save} isDirty={Boolean(password)}
      onSubmit={() => save.mutateAsync().then(onClose, () => false)}>
      <FormError message={formError(save.error, ['archive_password'])} />
      <TextField label={t.settings.archiveNew} description={t.destinations.archiveHint} type="password" autoComplete="new-password"
        dir="ltr" value={password} onChange={setPassword} errorMessage={fieldError(save.error, 'archive_password')} isRequired />
    </FormDialog>
  );
}
