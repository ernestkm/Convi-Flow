// Developed By Ernest Manamela
import { Navigate, useLocation } from 'react-router-dom';
import type { ReactNode } from 'react';
import { useAuth } from '../auth';

export function RequireAuth({ children }: { children: ReactNode }) {
    const { isAuthenticated, initializing } = useAuth();
    const location = useLocation();

    if (initializing) {
        return (
            <div role="status" className="flex min-h-screen items-center justify-center bg-background text-sm text-muted-foreground">
                Checking session…
            </div>
        );
    }

    if (!isAuthenticated) {
        return <Navigate to="/login" state={{ from: location }} replace />;
    }
    return <>{children}</>;
}
