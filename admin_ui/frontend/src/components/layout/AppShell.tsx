// Developed By Ernest Manamela
import type { ReactNode } from 'react';
import Sidebar from './Sidebar';
import Header from './Header';

export default function AppShell({ children }: { children: ReactNode }) {
    return (
        <div className="flex h-screen overflow-hidden bg-background font-sans text-foreground">
            <a
                href="#main-content"
                className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-card focus:px-4 focus:py-2 focus:text-sm focus:shadow"
            >
                Skip to main content
            </a>
            <Sidebar />
            <div className="flex min-w-0 flex-1 flex-col">
                <Header />
                <main id="main-content" tabIndex={-1} className="flex-1 overflow-auto p-6 focus:outline-none">
                    <div className="mx-auto max-w-5xl">{children}</div>
                </main>
            </div>
        </div>
    );
}