import { AccountMenu, AppShell, Button, ErrorState, FormDialog, LoadingState, TextField, ThemeToggle } from '@nyxon/nasim';
import { useState } from 'react';
import { Route, Switch, useLocation } from 'wouter';
import { api, ApiError, changeLanguage, fieldError, formError, queryClient, reason, useAction, useGet, type Overview } from './api';
import { Icon } from './icons';
import { otherLanguage } from './language';
import { AddServer } from './pages/AddServer';
import { Backups } from './pages/Backups';
import { Destinations } from './pages/Destinations';
import { Home } from './pages/Home';
import { Login } from './pages/Login';
import { ServerPage } from './pages/ServerPage';
import { Servers } from './pages/Servers';
import { SettingsPage } from './pages/SettingsPage';
import { FormError } from './parts';
import { t } from './strings';

export function App() {
  const me = useGet<{ username: string }>('/me');
  if (me.isPending) return <LoadingState size="page" />;
  if (me.error instanceof ApiError && me.error.status === 401) return <Login />;
  if (me.error && !me.data)
    return (
      <main className="mx-auto max-w-md p-page">
        <ErrorState as="h1" message={reason(me.error)} onRetry={() => void me.refetch()} />
      </main>
    );
  return <Panel username={me.data?.username ?? ''} />;
}

function Panel({ username }: { username: string }) {
  const [path] = useLocation();
  const [isPasswordOpen, setPasswordOpen] = useState(false);
  const overview = useGet<Overview>('/overview', { every: 20 });
  const logout = useAction(() => api('/logout', 'POST'));
  const section = `/${path.split('/')[1] ?? ''}`;
  const bad = overview.data?.attention.length ?? 0;
  const entry = (href: string, label: string, icon: Parameters<typeof Icon>[0]['name'], badge?: number) => ({
    href, label, icon: <Icon name={icon} />, badge, isCurrent: section === href,
  });
  const nav = [
    entry('/', t.nav.home, 'home'),
    entry('/servers', t.nav.servers, 'servers', bad),
    entry('/backups', t.nav.backups, 'backups'),
    entry('/destinations', t.nav.destinations, 'send'),
    entry('/settings', t.nav.settings, 'settings'),
  ];
  return (
    <>
      <AppShell
        brand={
          <span className="flex items-center gap-2 font-semibold">
            <span className="text-accent"><Icon name="backups" /></span>
            {t.common.brand}
          </span>
        }
        navLabel={t.nav.label}
        tabsLabel={t.nav.tabs}
        nav={nav}
        tabs={nav}
        topbar={
          <>
            <Button variant="ghost" size="sm" onPress={changeLanguage}>
              <span lang={otherLanguage}>{t.common.otherLanguage}</span>
            </Button>
            <ThemeToggle lightLabel={t.common.light} darkLabel={t.common.dark} />
          </>
        }
        sidebarFooter={
          <AccountMenu
            name={username}
            description={t.nav.role}
            placement="top"
            items={[
              { id: 'password', label: t.nav.password },
              { id: 'logout', label: t.nav.logout, tone: 'danger' },
            ]}
            onAction={(id) => {
              if (id === 'password') setPasswordOpen(true);
              else logout.mutate(undefined, { onSuccess: () => queryClient.clear() });
            }}
          />
        }
      >
        <Switch>
          <Route path="/" component={Home} />
          <Route path="/servers" component={Servers} />
          <Route path="/servers/new" component={AddServer} />
          <Route path="/servers/:id">{({ id }) => <ServerPage key={id} id={Number(id)} />}</Route>
          <Route path="/backups" component={Backups} />
          <Route path="/destinations" component={Destinations} />
          <Route path="/settings" component={SettingsPage} />
          <Route>
            <ErrorState as="h1" title={t.common.notFound} message="" />
          </Route>
        </Switch>
      </AppShell>
      {isPasswordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
    </>
  );
}

function PasswordDialog({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const change = useAction(() => api('/password', 'POST', { current, password }), { done: t.password.done, quiet: true });
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => !open && onClose()}
      size="sm"
      title={t.password.title}
      description={t.password.hint}
      submitLabel={t.password.submit}
      isDirty={Boolean(current || password)}
      onSubmit={() => change.mutateAsync().then(onClose, () => false)}
    >
      <FormError message={formError(change.error, ['current', 'password'])} />
      <TextField label={t.password.current} type="password" dir="ltr" autoComplete="current-password" value={current}
        onChange={setCurrent} errorMessage={fieldError(change.error, 'current')} isRequired />
      <TextField label={t.password.next} type="password" dir="ltr" autoComplete="new-password" value={password}
        onChange={setPassword} description={t.password.nextHint} isRequired
        errorMessage={fieldError(change.error, 'password') && t.password.short} />
    </FormDialog>
  );
}
