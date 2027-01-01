import { Button, Card, TextField } from '@nyxon/nasim';
import { useState } from 'react';
import { api, formError, useAction } from '../api';
import { Icon } from '../icons';
import { FormError } from '../parts';
import { otherLanguage, switchLanguage } from '../language';
import { t } from '../strings';

export function Login() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const login = useAction(() => api('/login', 'POST', { username, password }), { quiet: true });
  return (
    <main className="grid min-h-dvh place-items-center p-page">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="text-accent"><Icon name="backups" size="lg" /></span>
          <h1 className="text-xl font-semibold">{t.login.title}</h1>
          <p className="text-sm text-muted">{t.login.hint}</p>
        </div>
        <Card>
          <Card.Content>
            <form
              className="flex flex-col gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                if (!login.isPending) login.mutate();
              }}
            >
              <FormError message={formError(login.error, [])} />
              <TextField label={t.login.username} name="username" autoComplete="username" dir="ltr" value={username}
                onChange={setUsername} isRequired autoFocus />
              <TextField label={t.login.password} name="password" type="password" autoComplete="current-password" dir="ltr"
                value={password} onChange={setPassword} isRequired />
              <Button type="submit" fullWidth isPending={login.isPending} isDisabled={!username.trim() || !password}>
                {t.login.submit}
              </Button>
            </form>
          </Card.Content>
        </Card>
        <Button variant="ghost" size="sm" className="self-center" onPress={switchLanguage}>
          <span lang={otherLanguage}>{t.common.otherLanguage}</span>
        </Button>
      </div>
    </main>
  );
}
