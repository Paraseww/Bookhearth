import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Booktold — read and listen to your books',
  description: 'Upload a PDF or EPUB, read it like a book and listen to it.',
  icons: {
    // The logo (components/EchoLogo.tsx) with fewer lines, for a small place.
    icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><path id="b" d="M46.5 23C41 14 32 11 22 13C20 40 28 67 46.5 92ZM53.5 23C59 14 68 11 78 13C80 40 72 67 53.5 92Z"/><path id="e" d="M10 24C7 45 15 68 30 86M90 24C93 45 85 68 70 86" fill="none" stroke-linecap="round"/></defs><g stroke="%230E0F11" stroke-linejoin="round"><use href="%23b" stroke-width="7"/><use href="%23e" stroke-width="14"/></g><use href="%23b" fill="%23F1E9DC"/><use href="%23e" stroke="%23D9A04A" stroke-width="8"/></svg>',
  },
};

// Runs before first paint so the saved theme never flashes; with none saved, a dark device starts in Night (same rule
// as parseSavedSettings). Keep the key in step with SETTINGS_KEY.
const THEME_SCRIPT = `try{var t=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'cream';var r=localStorage.getItem('echo_reader_settings_v2');if(r){var o=JSON.parse(r),v=o.sameAsWindows===true?t:o.theme;if(v==='cream'||v==='sepia'||v==='dark')t=v;else if(v==='light')t='cream';}document.documentElement.dataset.theme=t;}catch(e){document.documentElement.dataset.theme='cream';}`;

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="min-h-screen antialiased selection:bg-accent selection:text-paper">
        {children}
      </body>
    </html>
  );
}
