// Developed By Ernest Manamela
import { NavLink } from 'react-router-dom';
import { LayoutDashboard, LogOut, PhoneCall, ScrollText, Settings2, Users, Wrench } from 'lucide-react';
import { useAuth } from '../../auth';

const NAV_ITEMS = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard },
    { to: '/calls', label: 'Call History', icon: PhoneCall },
    { to: '/agents', label: 'Agents', icon: Users },
    { to: '/tools', label: 'Tools', icon: Wrench },
    { to: '/config', label: 'Configuration', icon: Settings2 },
    { to: '/logs', label: 'Logs', icon: ScrollText },
];

export default function Sidebar() {
    const { user, logout } = useAuth();
    return (
        <aside className="flex w-60 shrink-0 flex-col border-r border-border bg-card">
            <div className="border-b border-border px-4 py-4">
                <p className="text-base font-semibold text-foreground">Convi-Flow</p>
                <p className="text-xs text-muted-foreground">Administration</p>
            </div>
            <nav className="flex-1 space-y-1 p-2" aria-label="Main">
                {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
                    <NavLink
                        key={to}
                        to={to}
                        end
                        className={({ isActive }) =>
                            `flex items-center gap-2 rounded-md px-3 py-2 text-sm ${
                                isActive
                                    ? 'bg-primary/10 font-medium text-primary'
                                    : 'text-foreground hover:bg-muted'
                            }`
                        }
                    >
                        <Icon className="h-4 w-4" aria-hidden />
                        {label}
                    </NavLink>
                ))}
            </nav>
            <div className="border-t border-border p-2">
                <p className="px-3 pb-2 text-xs text-muted-foreground">Signed in as {user}</p>
                <button
                    type="button"
                    onClick={logout}
                    className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm text-foreground hover:bg-muted focus:outline-none focus:ring-2 focus:ring-primary"
                >
                    <LogOut className="h-4 w-4" aria-hidden />
                    Sign out
                </button>
            </div>
        </aside>
    );
}
