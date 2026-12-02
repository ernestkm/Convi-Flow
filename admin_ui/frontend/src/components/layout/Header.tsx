// Developed By Ernest Manamela
import { Moon, Sun } from 'lucide-react';
import { useEffect, useState } from 'react';

function currentTheme(): 'light' | 'dark' {
    return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
}

export default function Header() {
    const [theme, setTheme] = useState<'light' | 'dark'>(currentTheme);

    useEffect(() => {
        document.documentElement.classList.toggle('dark', theme === 'dark');
        localStorage.setItem('convi-flow-theme', theme);
    }, [theme]);

    return (
        <header className="flex items-center justify-end border-b border-border bg-card px-6 py-3">
            <button
                type="button"
                aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
                onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
                className="rounded-md border border-border p-2 text-foreground hover:bg-muted focus:outline-none focus:ring-2 focus:ring-primary"
            >
                {theme === 'dark' ? <Sun className="h-4 w-4" aria-hidden /> : <Moon className="h-4 w-4" aria-hidden />}
            </button>
        </header>
    );
}