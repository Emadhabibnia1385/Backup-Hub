import {
  Button, ConfirmDialog, EmptyState, formatNumber, FormDialog, KeyValueList, LinkList, Modal, Notice, NumberField, OptionCards,
  PageHeader, PageSkeleton, RowActions, SectionCard, SettingsSection, SettingSwitch, StatusChip, TextField, Wizard,
} from '@nyxon/nasim';
import { useState } from 'react';
import { api, ApiError, fieldError, formError, reason, useAction, useGet, type Destination, type Kind, type Settings } from '../api';
import { ago, minutes } from '../format';
import { Icon } from '../icons';
import { FormError, LoadError } from '../parts';
import { t } from '../strings';

export function Destinations() {
  const query = useGet<Destination[]>('/destinations', { every: 15 });
  const [isAdding, setAdding] = useState(false);
  if (query.error && !query.data) return <LoadError error={query.error} retry={query.refetch} />;
  if (!query.data) return <PageSkeleton header rows={4} />;
  const add = <Button onPress={() => setAdding(true)}>{t.destinations.add}</Button>;
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-6">
      <PageHeader title={t.destinations.title} description={t.destinations.hint} actions={query.data.length > 0 && add} />
      {query.data.length === 0 && (
        <EmptyState icon={<Icon name="send" />} title={t.destinations.empty} description={t.destinations.emptyHint} action={add} />
      )}
      {query.data.map((item) => <DestinationCard key={item.id} item={item} />)}
      <Modal isOpen={isAdding} onOpenChange={setAdding} title={t.destinations.add} isDismissable={false}>
        {isAdding && <AddDestination onDone={() => setAdding(false)} />}
      </Modal>
    </div>
  );
}

function DestinationCard({ item }: { item: Destination }) {
  const [open, setOpen] = useState<'edit' | 'remove'>();
  const patch = (value: Partial<Destination>) => api(`/destinations/${item.id}`, 'PATCH', value);
  const change = useAction(patch, { quiet: true });
  const save = (value: Partial<Destination>) => change.mutateAsync(value).catch((error: unknown) => Promise.reject(reason(error)));
  const test = useAction(() => api(`/destinations/${item.id}/test`, 'POST'), { done: t.destinations.tested });
  const remove = useAction(() => api(`/destinations/${item.id}`, 'DELETE'), { done: t.destinations.removed });
  return (
    <>
      <SectionCard
        title={item.name}
        icon={<Icon name="send" />}
        description={t.destinations.kinds[item.kind]}
        actions={
          <>
            {!item.enabled ? <StatusChip size="sm" tone="neutral" label={t.destinations.off} />
              : item.last_error ? <StatusChip size="sm" tone="danger" label={t.destinations.broken} />
                : <StatusChip size="sm" tone="success" label={t.destinations.connected} />}
            <RowActions
              label={t.common.actionsOf(item.name)}
              items={[
                { id: 'test', label: t.destinations.test },
                { id: 'edit', label: t.destinations.edit },
                { id: 'remove', label: t.destinations.remove, tone: 'danger' },
              ]}
              onAction={(id) => (id === 'test' ? test.mutate() : setOpen(id as 'edit' | 'remove'))}
            />
          </>
        }
      >
        <div className="flex flex-col gap-4">
          {item.last_error && <Notice tone="danger">{item.last_error}</Notice>}
          <KeyValueList
            layout="grid"
            items={[
              { label: t.destinations.chat, value: item.chat_id, ltr: true },
              { label: t.destinations.pace, value: minutes(item.every_minutes) },
              { label: t.destinations.sentCount, value: t.destinations.sentValue(formatNumber(item.sent)) },
              { label: t.destinations.lastOk, value: item.last_ok_at ? ago(item.last_ok_at) : t.common.never },
              item.pending > 0 && { label: t.backups.delivery.pending, value: t.destinations.pending(formatNumber(item.pending)) },
            ]}
          />
        </div>
      </SectionCard>
      <SettingsSection title={t.destinations.stepOptions}>
        <SettingSwitch label={t.destinations.enabled} value={item.enabled} onSave={(enabled) => save({ enabled })} />
        <SettingSwitch label={t.destinations.encrypt} description={t.destinations.encryptHint} value={item.encrypt}
          confirmOff={t.destinations.encryptOff} onSave={(encrypt) => save({ encrypt })} />
        <SettingSwitch label={t.destinations.discreet} description={t.destinations.discreetHint} value={item.discreet}
          onSave={(discreet) => save({ discreet })} />
        <SettingSwitch label={t.destinations.alerts} description={t.destinations.alertsHint} value={item.alerts}
          onSave={(alerts) => save({ alerts })} />
      </SettingsSection>
      {open === 'edit' && <EditDestination item={item} onClose={() => setOpen(undefined)} />}
      <ConfirmDialog
        isOpen={open === 'remove'}
        onOpenChange={(isOpen) => !isOpen && setOpen(undefined)}
        tone="danger"
        title={t.destinations.removeTitle}
        description={t.destinations.removeText}
        confirmLabel={t.destinations.remove}
        onConfirm={() => remove.mutateAsync()}
      />
    </>
  );
}

function EditDestination({ item, onClose }: { item: Destination; onClose: () => void }) {
  const start = { name: item.name, chat_id: item.chat_id, proxy: item.proxy, token: '', every_minutes: item.every_minutes as number | undefined };
  const [form, setForm] = useState(start);
  const set = <K extends keyof typeof form>(key: K) => (value: (typeof form)[K]) => setForm({ ...form, [key]: value });
  const save = useAction(() => api(`/destinations/${item.id}`, 'PATCH', form), { done: t.common.saved, quiet: true });
  const error = (field: string) => fieldError(save.error, field);
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => !open && onClose()}
      title={t.destinations.edit}
      submitLabel={t.common.save}
      isDirty={JSON.stringify(form) !== JSON.stringify(start)}
      onSubmit={() => save.mutateAsync().then(onClose, () => false)}
    >
      <FormError message={formError(save.error, ['name', 'chat_id', 'proxy', 'token', 'every_minutes'])} />
      <TextField label={t.destinations.name} value={form.name} onChange={set('name')} errorMessage={error('name')} isRequired />
      <NumberField label={t.destinations.every} description={t.destinations.everyHint} minValue={1} maxValue={10080}
        value={form.every_minutes} onChange={set('every_minutes')} errorMessage={error('every_minutes')} />
      <TextField label={t.destinations.chatId} dir="ltr" value={form.chat_id} onChange={set('chat_id')} errorMessage={error('chat_id')} />
      <TextField label={t.destinations.newToken} type="password" autoComplete="off" dir="ltr" value={form.token} onChange={set('token')}
        description={t.detail.keepSecret} errorMessage={error('token')} />
      <TextField label={t.destinations.proxy} description={t.destinations.proxyHint} placeholder={t.destinations.proxyExample} dir="ltr" value={form.proxy} onChange={set('proxy')}
        errorMessage={error('proxy')} />
    </FormDialog>
  );
}

type Found = { bot: string; chats: { id: string; name: string; type: string }[] };

function AddDestination({ onDone }: { onDone: () => void }) {
  const settings = useGet<Settings>('/settings');
  const [step, setStep] = useState(0);
  const [kind, setKind] = useState<Kind>('bale');
  const [token, setToken] = useState('');
  const [proxy, setProxy] = useState('');
  const [chat, setChat] = useState('');
  const [chatError, setChatError] = useState<string | null>(null);
  const [every, setEvery] = useState<number | undefined>(60);
  const [archive, setArchive] = useState('');
  const needsPassword = settings.data?.archive_password_set === false;
  const discover = useAction(() => api<Found>('/destinations/discover', 'POST', { kind, token, proxy }), { quiet: true });
  const create = useAction(() => api('/destinations', 'POST', {
    kind, token, proxy, chat_id: chat, name: t.destinations.kinds[kind], every_minutes: every ?? 60, archive_password: archive,
  }), { done: t.destinations.created, quiet: true });
  return (
    <Wizard
      step={step}
      onStepChange={setStep}
      onCancel={onDone}
      finishLabel={t.destinations.finish}
      onFinish={async () => {
        try {
          await create.mutateAsync();
          onDone();
        } catch (error) {
          if (error instanceof ApiError && error.field === 'chat_id') setStep(1);
        }
      }}
      steps={[
        {
          title: t.destinations.stepBot,
          validate: () => discover.mutateAsync().then((found) => {
            if (!chat && found.chats.length === 1) setChat(found.chats[0]?.id ?? '');
            return true;
          }, () => false),
          content: (
            <div className="flex flex-col gap-5">
              <FormError message={formError(discover.error, ['token', 'proxy'])} />
              <OptionCards label={t.destinations.kind} value={kind} onChange={(value) => setKind(value as Kind)}
                options={[
                  { value: 'bale', title: t.destinations.kinds.bale, description: t.destinations.baleText },
                  { value: 'telegram', title: t.destinations.kinds.telegram, description: t.destinations.telegramText },
                ]} />
              <TextField label={t.destinations.token} description={t.destinations.tokenHint} type="password" autoComplete="off" dir="ltr"
                value={token} onChange={setToken} errorMessage={fieldError(discover.error, 'token')} isRequired />
              <TextField label={t.destinations.proxy} description={t.destinations.proxyHint} placeholder={t.destinations.proxyExample} dir="ltr" value={proxy} onChange={setProxy}
                errorMessage={fieldError(discover.error, 'proxy')} />
            </div>
          ),
        },
        {
          title: t.destinations.stepChat,
          validate: () => {
            setChatError(chat.trim() ? null : t.common.required);
            return Boolean(chat.trim());
          },
          content: (
            <div className="flex flex-col gap-5">
              <FormError message={create.error ? reason(create.error) : discover.error ? reason(discover.error) : null} />
              {discover.data?.bot && <p className="font-medium">{t.destinations.bot(discover.data.bot)}</p>}
              <p className="text-sm text-muted">{t.destinations.chatStep}</p>
              <Button variant="secondary" className="self-start" isPending={discover.isPending} onPress={() => discover.mutate()}>
                {t.destinations.find}
              </Button>
              <LinkList
                aria-label={t.destinations.chats}
                emptyText={t.destinations.noChats}
                items={(discover.data?.chats ?? []).map((item) => ({
                  id: item.id, label: item.name || item.id, description: t.destinations.chatTypes[item.type] ?? item.type,
                  value: item.id === chat ? <StatusChip size="sm" tone="success" label={t.common.done} /> : undefined,
                  onPress: () => { setChat(item.id); setChatError(null); },
                }))}
              />
              <TextField label={t.destinations.chatId} description={t.destinations.chatIdHint} dir="ltr" value={chat}
                onChange={(value) => { setChat(value); setChatError(null); }} errorMessage={chatError} isRequired />
            </div>
          ),
        },
        {
          title: t.destinations.stepOptions,
          content: (
            <div className="flex flex-col gap-5">
              <FormError message={formError(create.error, ['archive_password', 'every_minutes'])} />
              <NumberField label={t.destinations.every} description={t.destinations.everyHint} minValue={1} maxValue={10080} value={every}
                onChange={setEvery} errorMessage={fieldError(create.error, 'every_minutes')} />
              {needsPassword && (
                <TextField label={t.destinations.archive} description={t.destinations.archiveHint} type="password" autoComplete="new-password"
                  dir="ltr" value={archive} onChange={setArchive} errorMessage={fieldError(create.error, 'archive_password')} isRequired />
              )}
            </div>
          ),
        },
      ]}
    />
  );
}
