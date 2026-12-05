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
        serif: ['Lora', 'Georgia', 'Times New Roman', 'serif'],
        cover: ['Inter', 'Helvetica Neue', 'Arial', 'sans-serif'],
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

