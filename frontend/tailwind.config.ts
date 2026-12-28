import type { Config } from 'tailwindcss';

const config: Config = {
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        // Menus, buttons and small texts; what comes from a book, and the titles, are serif (user, 2026-12-28).
        sans: ['Nunito Sans Variable', 'Segoe UI', 'system-ui', 'sans-serif'],
        serif: ['Literata', 'Georgia', 'Times New Roman', 'serif'],
      },
      colors: {
        page: 'var(--page)',
        paper: 'var(--paper)',
        ink: 'var(--ink)',
        muted: 'var(--muted)',
        line: 'var(--line)',
        hairline: 'var(--hairline)',
        accent: 'var(--accent)',
        fixed: 'var(--fixed)',
      },
    },
  },
  plugins: [],
};

export default config;

