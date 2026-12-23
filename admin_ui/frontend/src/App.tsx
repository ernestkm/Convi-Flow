// Developed By Ernest Manamela
import { Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './auth';
import { RequireAuth } from './components/RequireAuth';
import AppShell from './components/layout/AppShell';
import CallHistoryPage from './pages/CallHistoryPage';
import ConfigPage from './pages/ConfigPage';
import DashboardPage from './pages/DashboardPage';
import LoginPage from './pages/LoginPage';
import LogsPage from './pages/LogsPage';

function ProtectedShell() {
    return (
        <RequireAuth>
            <AppShell>
                <Outlet />
            </AppShell>
        </RequireAuth>
    );
}

export default function App() {
    return (
        <AuthProvider>
            <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route element={<ProtectedShell />}>
                    <Route path="/" element={<DashboardPage />} />
                    <Route path="/calls" element={<CallHistoryPage />} />
                    <Route path="/config" element={<ConfigPage />} />
                    <Route path="/logs" element={<LogsPage />} />
                    <Route path="*" element={<Navigate to="/" replace />} />
                </Route>
            </Routes>
        </AuthProvider>
    );
}
