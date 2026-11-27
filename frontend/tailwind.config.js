/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0A0A0B",
        panel: "#121214",
        raised: "#18181B",
        line: "#26262B",
        ivory: "#F2EEE6",
        muted: "#8B877E",
        amber: {
          DEFAULT: "#E9A13B",
          soft: "#F2C27E",
        },
        sage: "#8FC7A8",
        ember: "#E0705A",
      },
      fontFamily: {
        display: ['"Instrument Serif"', "Georgia", "serif"],
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      boxShadow: {
        glow: "0 0 60px -20px rgba(233, 161, 59, 0.35)",
      },
    },
  },
  plugins: [],
};
