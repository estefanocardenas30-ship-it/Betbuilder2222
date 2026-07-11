import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ev: {
          positive: "#16a34a",
          negative: "#dc2626",
        },
      },
    },
  },
  plugins: [],
};

export default config;
