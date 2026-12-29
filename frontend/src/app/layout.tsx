import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Bookhearth — read and listen to your books',
  description: 'Upload a PDF or EPUB, read it like a book and listen to it.',
  icons: {
    // The logo (components/EchoLogo.tsx) with fewer lines, for a small place.
    icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M48.3 94C27 84 19 67 23 50C25.5 39 34 32 33.5 16C43 24 48.3 34 48.3 47ZM51.7 94C73 84 81 67 77 50C74.5 39 66 32 66.5 16C57 24 51.7 34 51.7 47Z" fill="%23FBEBCB" stroke="%238A5A22" stroke-width="3" stroke-linejoin="round"/><path d="M13 38C8 54 13 71 25 84M87 38C92 54 87 71 75 84" fill="none" stroke="%23D9A04A" stroke-width="8" stroke-linecap="round"/><path d="M50 46C52 58 62 63 62 74A12 12 0 0 1 38 74C38 65 47 60 50 46Z" fill="%23DD7A35"/></svg>',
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
