/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        carbon: {
          950: 'rgb(var(--c-950) / <alpha-value>)',
          900: 'rgb(var(--c-900) / <alpha-value>)',
          800: 'rgb(var(--c-800) / <alpha-value>)',
          700: 'rgb(var(--c-700) / <alpha-value>)',
          600: 'rgb(var(--c-600) / <alpha-value>)',
        },
        cyan: {
          200: 'rgb(var(--accent-200) / <alpha-value>)',
          300: 'rgb(var(--accent-300) / <alpha-value>)',
          400: 'rgb(var(--accent-400) / <alpha-value>)',
          500: 'rgb(var(--accent-500) / <alpha-value>)',
        },
      },
      fontFamily: {
        mono: ['JetBrains Mono', 'Cascadia Code', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
}
