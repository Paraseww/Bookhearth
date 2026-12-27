import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Echo — read and listen to your books',
  description: 'Upload a PDF or EPUB, read it like a book and listen to it.',
  icons: {
    icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="45" fill="%232C2621"/><path d="M35 50 Q50 30 65 50 Q50 70 35 50 Z" fill="%23FBF8F1"/></svg>',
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
