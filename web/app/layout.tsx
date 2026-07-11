import type { Metadata } from "next";
import Link from "next/link";
import { ThemeToggle } from "@/app/theme-toggle";
import "./globals.css";

export const metadata: Metadata = {
  title: "Betbuilder2222",
  description: "Estadisticas de futbol y comparacion de cuotas justas vs mercado",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" suppressHydrationWarning>
      <body>
        <header className="border-b border-neutral-200 dark:border-neutral-800">
          <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-3">
            <Link href="/" className="font-semibold no-underline">
              Betbuilder2222
            </Link>
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto max-w-4xl px-4 py-6">{children}</main>
        <footer className="mx-auto max-w-4xl px-4 py-8 text-xs text-neutral-500">
          Herramienta analitica de apoyo a la decision. Ninguna cuota calculada garantiza resultados;
          las apuestas deportivas implican riesgo financiero real.
        </footer>
      </body>
    </html>
  );
}
