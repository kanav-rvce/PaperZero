/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: { 50: '#f3f6fb', 100: '#e4eaf4', 200: '#c4d0e4', 300: '#94a8c8', 400: '#5f7aa6', 500: '#3c5883', 600: '#2a416a', 700: '#1c3055', 800: '#122444', 900: '#0b1f3a', 950: '#071428' },
        brand: { 50: '#ecfdf5', 100: '#d1fae5', 200: '#a7f3d0', 400: '#34d399', 500: '#10b981', 600: '#059669', 700: '#047857' },
      },
      fontFamily: { sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'], mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'] },
      boxShadow: { card: '0 1px 2px rgba(11,31,58,.06), 0 1px 3px rgba(11,31,58,.04)' },
    },
  },
  plugins: [],
}
