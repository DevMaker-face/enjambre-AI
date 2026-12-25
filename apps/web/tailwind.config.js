/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        mur: {
          fondo: "#0b1020", // fondo principal (tema oscuro)
          exterior: "#04060d", // fondo fuera del contenedor en desktop
          panel: "#121a33", // tarjetas
          campo: "#0e1528", // campos de formulario
          borde: "#24304f", // bordes sutiles
          accent: "#22d3ee", // cian
          violeta: "#8b5cf6", // violeta
          apagado: "#8b96b3", // texto secundario
        },
      },
      fontFamily: {
        sans: [
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
      },
    },
  },
  plugins: [],
};