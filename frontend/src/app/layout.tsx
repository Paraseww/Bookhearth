import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Echo | Intelligent PDF-to-Audiobook Platform',
  description: 'Turn any PDF book into a cinematic multi-voice audiobook with universal AI intelligence and neural speech synthesis.',
  icons: {
    icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="45" fill="%236366f1"/><path d="M35 50 Q50 30 65 50 Q50 70 35 50 Z" fill="white"/></svg>',
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#0B0F17] text-slate-100 antialiased selection:bg-indigo-500/30 selection:text-indigo-200">
        {children}
      </body>
    </html>
  );
}

