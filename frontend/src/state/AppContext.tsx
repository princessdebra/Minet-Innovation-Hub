import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { Reference, User } from '../api/types';
import { ChangePasswordScreen, Login } from '../pages/Login';

interface AppState {
  user: User;
  reference: Reference;
  /** True for Super admins only. */
  isAdmin: boolean;
  can: (permission: string) => boolean;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

type Status = 'loading' | 'anon' | 'forced' | 'ready' | 'error';
const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>('loading');
  const [user, setUser] = useState<User | null>(null);
  const [reference, setReference] = useState<Reference | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const me = await api.get<User>('/auth/me');
      setUser(me);
      if (me.must_change_password) { setStatus('forced'); return; }
      setReference(await api.get<Reference>('/reference'));
      setStatus('ready');
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { setUser(null); setStatus('anon'); }
      else { setError((e as Error).message); setStatus('error'); }
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const expired = () => { setUser(null); setReference(null); setStatus('anon'); };
    window.addEventListener('auth:expired', expired);
    return () => window.removeEventListener('auth:expired', expired);
  }, []);

  const logout = useCallback(async () => {
    await api.post('/auth/logout').catch(() => undefined);
    setUser(null); setReference(null); setStatus('anon');
  }, []);

  if (status === 'error') {
    return (
      <div className="boot">
        <h1>Innovation Hub</h1>
        <p>{error}</p>
        <p className="boot__hint">Start the backend from the <code>backend</code> folder:<br />
          <code>uvicorn app.main:app --port 8000</code></p>
      </div>
    );
  }
  if (status === 'loading') return <div className="boot"><p>Loading...</p></div>;
  if (status === 'anon') return <Login onSignedIn={load} />;
  if (status === 'forced' && user) return <ChangePasswordScreen user={user} onDone={load} onLogout={logout} />;
  if (!user || !reference) return null;

  const perms = user.permissions ?? [];
  const value: AppState = {
    user, reference, isAdmin: user.role === 'SuperAdmin', logout, refresh: load,
    can: (p) => perms.includes('*') || perms.includes(p),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useApp must be used inside AppProvider');
  return v;
}
