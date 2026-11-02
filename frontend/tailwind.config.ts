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
      colors: {
        background: '#0B0F17',
        surface: {
          50: '#1e2433',
          100: '#161B26',
          200: '#111520',
          300: '#0e121b',
        },
        echo: {
          primary: '#6366f1',
          cyan: '#06b6d4',
          violet: '#8b5cf6',
          pink: '#ec4899',
        }
      },
    },
  },
  plugins: [],
};

export default config;

