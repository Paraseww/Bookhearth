import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Echo | Intelligent Audiobook Reader & Literary Sanctuary',
  description: 'A distraction-free reading and listening sanctuary with neural voice synthesis and cinematic full-cast drama.',
  icons: {
    icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="45" fill="%232C2621"/><path d="M35 50 Q50 30 65 50 Q50 70 35 50 Z" fill="%23FBF8F1"/></svg>',
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased selection:bg-amber-500/25 selection:text-amber-900 dark:selection:text-amber-200">
        {children}
      </body>
    </html>
  );
}
