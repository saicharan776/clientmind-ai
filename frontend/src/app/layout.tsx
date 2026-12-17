import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/hooks/useAuthSession";
import { ClientMindProvider } from "@/hooks/useClientMindStore";
import { AppShell } from "@/components/layout/AppShell";

export const metadata: Metadata = {
  title: "ClientMind AI — Client Management",
  description:
    "Manage client profiles and contact details in your business workspace.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <ClientMindProvider>
            <AppShell>{children}</AppShell>
          </ClientMindProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
