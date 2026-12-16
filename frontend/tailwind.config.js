/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        academic: {
          50: "#f4f7fb",
          100: "#e6edf7",
          600: "#2454a4",
          700: "#1b4080",
          800: "#153264",
          900: "#0f2347",
        },
      },
    },
  },
  plugins: [],
};
