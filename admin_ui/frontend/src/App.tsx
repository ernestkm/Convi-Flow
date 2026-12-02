// Developed By Ernest Manamela
import { Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './auth';
import { RequireAuth } from './components/RequireAuth';
import AppShell from './components/layout/AppShell';
import DashboardPage from './pages/DashboardPage';
import LoginPage from './pages/LoginPage';

export default function App() {
    return (
        <AuthProvider>
            <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route
                    path="/"
                    element={
                        <RequireAuth>
                            <AppShell>
                                <DashboardPage />
                            </AppShell>
                        </RequireAuth>
                    }
                />
                <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
        </AuthProvider>
    );
}