/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        ide: {
          bg: "#0d1117",
          panel: "#161b22",
          border: "#30363d",
          accent: "#58a6ff",
          text: "#e6edf3",
          muted: "#8b949e",
        },
      },
    },
  },
  plugins: [],
};
