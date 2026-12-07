import type { ReactNode } from "react";
import "./globals.css";
import { AnalysisProvider } from "@/components/AnalysisContext";
import { AdminProvider } from "@/components/AdminContext";
import Header from "@/components/Header";

export const metadata = { title: "TRACE", description: "Follow the money. Expose the network." };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AnalysisProvider>
          <AdminProvider>
            <div className="shell">
              <Header />
              <div className="main">{children}</div>
            </div>
          </AdminProvider>
        </AnalysisProvider>
      </body>
    </html>
  );
}
