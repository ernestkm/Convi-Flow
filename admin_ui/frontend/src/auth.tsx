// Developed By Ernest Manamela
import { createContext, useCallback, useContext, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { clearSession, loadSession, login as apiLogin } from './api';

interface AuthContextValue {
    user: string | null;
    isAuthenticated: boolean;
    login: (user: string, password: string) => Promise<void>;
    logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<string | null>(() => loadSession()?.user ?? null);

    const login = useCallback(async (nextUser: string, password: string) => {
        await apiLogin(nextUser, password);
        setUser(nextUser);
    }, []);

    const logout = useCallback(() => {
        clearSession();
        setUser(null);
    }, []);

    const value = useMemo<AuthContextValue>(
        () => ({ user, isAuthenticated: user !== null, login, logout }),
        [user, login, logout]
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