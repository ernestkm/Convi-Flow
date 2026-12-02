// Developed By Ernest Manamela
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api, login as apiLogin, logout as apiLogout } from './api';

interface AuthContextValue {
    user: string | null;
    isAuthenticated: boolean;
    initializing: boolean;
    login: (user: string, password: string) => Promise<void>;
    logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<string | null>(null);
    const [initializing, setInitializing] = useState(true);

    useEffect(() => {
        let cancelled = false;
        const bootstrap = async () => {
            try {
                const session = await api.session();
                if (!cancelled) {
                    setUser(session.authenticated ? session.user ?? null : null);
                }
            } catch {
                if (!cancelled) setUser(null);
            } finally {
                if (!cancelled) setInitializing(false);
            }
        };
        void bootstrap();
        return () => {
            cancelled = true;
        };
    }, []);

    const login = useCallback(async (nextUser: string, password: string) => {
        await apiLogin(nextUser, password);
        setUser(nextUser);
    }, []);

    const logout = useCallback(async () => {
        try {
            await apiLogout();
        } finally {
            setUser(null);
        }
    }, []);

    const value = useMemo<AuthContextValue>(
        () => ({ user, isAuthenticated: user !== null, initializing, login, logout }),
        [user, initializing, login, logout]
    );

    return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
    const context = useContext(AuthContext);
    if (!context) {
        throw new Error('useAuth must be used inside AuthProvider');
    }
    return context;
}
