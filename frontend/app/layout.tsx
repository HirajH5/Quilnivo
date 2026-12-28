import type { Metadata } from "next";
import "@fontsource-variable/space-grotesk";
import "@fontsource-variable/dm-sans";
import "./styles.css";

export const metadata: Metadata = {
  title: "Quillnivo · Document Analyzer",
  description: "Read, summarize and compare documents with source references.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
