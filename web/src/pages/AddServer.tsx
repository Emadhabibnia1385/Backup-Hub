import {
  Button, CopyField, LinkButton, LoadingState, Notice, OptionCards, PageHeader, RadioGroupField, ResultState, SelectField,
  SwitchField, TextAreaField, TextField, Wizard,
} from '@nyxon/nasim';
import { useEffect, useState } from 'react';
import {
  api, ApiError, fieldError, formError, useAction, useCatalog, useGet, type Enrollment, type Mode, type PanelInfo, type Server,
  type ServerDetail, type Settings,
} from '../api';
import { Icon } from '../icons';
import { FormError, IntervalField, PanelNames } from '../parts';
import { t } from '../strings';

type NewMode = Exclude<Mode, 'legacy'>;
const ICONS = { agent: 'agent', ssh: 'terminal', api: 'link' } as const;
const MODES: NewMode[] = ['agent', 'ssh', 'api'];

export const EMPTY_ACCESS = {
  auth: 'password', username: '', password: '', private_key: '', token: '', two_factor: '', insecure: false,
};
export type Access = typeof EMPTY_ACCESS;

/** Only what belongs to the chosen way in, so a value typed under another choice is never sent. */
export function secretsOf(mode: Mode, panel: string, access: Access) {
  if (mode === 'ssh') {
    const { username, password, private_key } = access;
    return { username, password, ...(access.auth === 'key' ? { private_key } : {}) };
  }
  const isToken = panel === 'sui' || access.auth === 'token';
  return {
    insecure: access.insecure,
    ...(isToken ? { token: access.token } : { username: access.username, password: access.password, two_factor: access.two_factor }),
  };
}

export const ACCESS_FIELDS = ['address', 'username', 'password', 'private_key', 'token', 'two_factor'];

export function AccessFields({ mode, panel, address, onAddress, access, onAccess, error, stored = [] }: {
  mode: Mode; panel: string; address: string; onAddress: (value: string) => void; access: Access;
  onAccess: (value: Access) => void; error: unknown; stored?: string[];
}) {
  const set = (key: keyof Access) => (value: string | boolean | null) => onAccess({ ...access, [key]: value ?? '' });
  const kept = (key: string) => (stored.includes(key) ? t.detail.keepSecret : undefined);
  if (mode === 'ssh')
    return (
      <>
        <TextField label={t.add.sshAddress} description={t.add.sshAddressHint} dir="ltr" value={address} onChange={onAddress}
          errorMessage={fieldError(error, 'address')} isRequired />
        <TextField label={t.add.sshUser} dir="ltr" placeholder={t.add.sshUserExample} value={access.username} onChange={set('username')} />
        <RadioGroupField label={t.add.sshAuth} value={access.auth} onChange={set('auth')}
          options={[{ value: 'password', label: t.add.sshPassword }, { value: 'key', label: t.add.sshKey }]} />
        {access.auth === 'key' && (
          <TextAreaField label={t.add.sshKey} dir="ltr" rows={5} value={access.private_key} onChange={set('private_key')}
            description={kept('private_key')} errorMessage={fieldError(error, 'private_key')} />
        )}
        <TextField label={access.auth === 'key' ? t.add.keyPassword : t.add.sshPassword} type="password" dir="ltr"
          autoComplete="off" value={access.password} onChange={set('password')} description={kept('password')}
          errorMessage={fieldError(error, 'password')} />
      </>
    );
  const isToken = panel === 'sui' || access.auth === 'token';
  return (
    <>
      <TextField label={t.add.apiAddress} description={t.add.apiAddressHint} placeholder={t.add.apiAddressExample} dir="ltr" value={address} onChange={onAddress}
        errorMessage={fieldError(error, 'address')} isRequired />
      {panel !== 'sui' && (
        <RadioGroupField label={t.add.apiAuth} value={isToken ? 'token' : 'password'} onChange={set('auth')}
          options={[{ value: 'token', label: t.add.apiToken }, { value: 'password', label: t.add.apiUser }]} />
      )}
      {isToken ? (
        <TextField label={t.add.apiToken} type="password" autoComplete="off" dir="ltr" value={access.token}
          onChange={set('token')} description={kept('token') ?? t.add.apiTokenHint} errorMessage={fieldError(error, 'token')} />
      ) : (
        <>
          <TextField label={t.add.username} dir="ltr" autoComplete="off" value={access.username} onChange={set('username')} />
          <TextField label={t.add.password} type="password" autoComplete="off" dir="ltr" value={access.password}
            onChange={set('password')} description={kept('password')} errorMessage={fieldError(error, 'token')} />
          <TextField label={t.add.twoFactor} dir="ltr" autoComplete="off" value={access.two_factor} onChange={set('two_factor')}
            description={kept('two_factor')} />
        </>
      )}
      <SwitchField label={t.add.insecure} description={t.add.insecureHint} value={access.insecure} onChange={set('insecure')} />
    </>
  );
}

export const splitPaths = (text: string) => text.split('\n').map((line) => line.trim()).filter(Boolean);

export function PanelFields({ mode, panel, onPanel, paths, onPaths, error }: {
  mode: Mode; panel: string; onPanel: (value: string) => void; paths: string; onPaths: (value: string) => void; error: unknown;
}) {
  const catalog = useCatalog();
  const choices = (catalog.data?.panels ?? []).filter((item) => mode !== 'api' || item.api)
    .map((item) => ({ value: item.id, label: item.title }));
  return (
    <>
      <SelectField label={t.add.panel} value={panel} onChange={(value) => value && onPanel(value)}
        description={mode === 'api' ? undefined : t.add.panelHint} errorMessage={fieldError(error, 'panel')}
        options={mode === 'api' ? choices : [{ value: 'auto', label: t.panel.auto }, ...choices]} />
      {panel === 'custom' && (
        <TextAreaField label={t.add.paths} description={t.add.pathsHint} dir="ltr" rows={4} value={paths} onChange={onPaths}
          errorMessage={fieldError(error, 'paths')} />
      )}
    </>
  );
}

export function AddServer() {
  const settings = useGet<Settings>('/settings');
  const [step, setStep] = useState(0);
  const [mode, setMode] = useState<NewMode>('agent');
  const [name, setName] = useState('');
  const [panel, setPanel] = useState('auto');
  const [paths, setPaths] = useState('');
  const [address, setAddress] = useState('');
  const [access, setAccess] = useState<Access>(EMPTY_ACCESS);
  const [interval, setInterval] = useState<number | undefined>();
  const [nameError, setNameError] = useState<string | null>(null);
  const [made, setMade] = useState<(Server & Partial<Enrollment>) | null>(null);
  const every = interval ?? settings.data?.interval_minutes ?? 60;

  const body = () => ({
    name: name.trim() || address || '-', mode, panel, paths: panel === 'custom' ? splitPaths(paths) : [], interval_minutes: every,
    ...(mode === 'agent' ? {} : { address, secrets: secretsOf(mode, panel, access) }),
  });
  const test = useAction(() => api<{ panels: PanelInfo[] }>('/servers/test', 'POST', body()), { quiet: true });
  const create = useAction(() => api<Server & Partial<Enrollment>>('/servers', 'POST', body()), { quiet: true });
  const error = create.error ?? test.error;
  // A result belongs to the values it was made with.
  const changed = <V,>(set: (value: V) => void) => (value: V) => {
    set(value);
    if (test.data || test.error) test.reset();
    if (create.error) create.reset();
  };

  if (made)
    return (
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6">
        <PageHeader title={made.name} backHref="/servers" />
        {made.command ? <Install id={made.id} enrollment={made as Enrollment} /> : <FirstBackup id={made.id} />}
      </div>
    );
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-6">
      <PageHeader title={t.add.title} backHref="/servers" />
      <Wizard
        step={step}
        onStepChange={setStep}
        finishLabel={mode === 'agent' ? t.add.finishAgent : t.add.finish}
        onFinish={async () => {
          try {
            setMade(await create.mutateAsync());
          } catch (failure) {
            // The field the server refused is on the step before.
            if (failure instanceof ApiError && failure.field && failure.field !== 'interval_minutes') setStep(1);
          }
        }}
        steps={[
          {
            title: t.add.stepMode,
            content: (
              <OptionCards
                label={t.add.modeLabel}
                value={mode}
                onChange={(value) => {
                  changed(setMode)(value as NewMode);
                  setPanel(value === 'api' ? 'xui' : 'auto');
                  setAccess({ ...EMPTY_ACCESS, auth: value === 'api' ? 'token' : 'password' });
                }}
                options={MODES.map((value) => ({
                  value, title: t.add.modes[value].title, description: t.add.modes[value].text, meta: t.add.modes[value].meta,
                  icon: <Icon name={ICONS[value]} />,
                }))}
              />
            ),
          },
          {
            title: t.add.stepInfo,
            validate: () => {
              setNameError(name.trim() ? null : t.common.required);
              return Boolean(name.trim());
            },
            content: (
              <div className="flex flex-col gap-5">
                <FormError message={formError(error, ['name', 'panel', 'paths', ...ACCESS_FIELDS])} />
                <TextField label={t.add.name} description={t.add.nameHint} value={name} isRequired maxLength={80}
                  onChange={(value) => { setName(value); setNameError(null); }} errorMessage={nameError ?? fieldError(error, 'name')} />
                <PanelFields mode={mode} panel={panel} onPanel={changed(setPanel)} paths={paths} onPaths={changed(setPaths)} error={error} />
                {mode !== 'agent' && (
                  <>
                    <AccessFields mode={mode} panel={panel} address={address} onAddress={changed(setAddress)} access={access}
                      onAccess={changed(setAccess)} error={error} />
                    <div className="flex flex-col items-start gap-3">
                      <Button variant="secondary" isPending={test.isPending} onPress={() => test.mutate()}>{t.add.test}</Button>
                      {test.data && (test.data.panels.length
                        ? <Notice tone="success" role="status" title={t.add.testFound}><PanelNames panels={test.data.panels} /></Notice>
                        : <Notice tone="warning" role="status">{t.add.testNothing}</Notice>)}
                    </div>
                  </>
                )}
              </div>
            ),
          },
          {
            title: t.add.stepPlan,
            content: (
              <div className="flex flex-col gap-5">
                <FormError message={formError(create.error, [])} />
                <IntervalField label={t.add.interval} hint={t.add.intervalHint} value={every} onChange={setInterval} />
              </div>
            ),
          },
        ]}
      />
    </div>
  );
}

/** The command, and what the server does after it, as it happens. */
export function Install({ id, enrollment }: { id: number; enrollment: Enrollment }) {
  const server = useGet<ServerDetail>(`/servers/${id}`, { every: 3 }).data;
  const since = enrollment.expires_at - 3600; // when the command was made, by the hub's own clock
  // A server that gets its agent again was connected before: only what happens from now on counts.
  const isConnected = Boolean(server?.mode === 'agent' && server.connected && (server.last_seen ?? 0) >= since);
  const isDone = isConnected && (server?.last_ok_at ?? 0) >= since;
  if (isDone) return <Arrived id={id} title={t.add.connected} />;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-bold">{t.add.installTitle}</h2>
        <p className="text-sm text-muted">{t.add.installHint}</p>
      </div>
      {enrollment.insecure && <Notice tone="warning">{t.add.insecureUrl}</Notice>}
      <CopyField label={t.add.command} value={enrollment.command} multiline />
      {isConnected && server?.runs[0]?.status === 'failed'
        ? <Notice tone="danger" role="alert" title={t.add.pullFailed}>{server.runs[0].error}</Notice>
        : <LoadingState size="inline" label={isConnected ? t.add.waitingBackup : t.add.waitingAgent} />}
    </div>
  );
}

function FirstBackup({ id }: { id: number }) {
  const [isOver, setOver] = useState(false);
  const run = useGet<ServerDetail>(`/servers/${id}`, { every: isOver ? 0 : 2 }).data?.runs.at(-1);
  const ended = Boolean(run && run.status !== 'running');
  useEffect(() => setOver(ended), [ended]);
  if (!run || !ended) return <LoadingState label={t.add.pulling} />;
  if (run.status === 'failed')
    return <ResultState status="failure" title={t.add.pullFailed} description={run.error ?? undefined}
      action={{ label: t.add.openServer, href: `/servers/${id}` }} />;
  return <Arrived id={id} title={t.add.pulled} />;
}

const Arrived = ({ id, title }: { id: number; title: string }) => (
  <div className="flex flex-col items-center gap-3">
    <ResultState status="success" title={title} action={{ label: t.add.openServer, href: `/servers/${id}` }} />
    <LinkButton variant="ghost" href="/servers">{t.servers.title}</LinkButton>
  </div>
);
