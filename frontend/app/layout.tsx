import type { ReactNode } from "react";
import "./globals.css";
import { AnalysisProvider } from "@/components/AnalysisContext";
import Header from "@/components/Header";

export const metadata = { title: "TRACE", description: "Follow the money. Expose the network." };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AnalysisProvider>
          <Header />
          {children}
        </AnalysisProvider>
      </body>
    </html>
  );
}
