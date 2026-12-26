import type { Metadata } from "next";
import { LegalPage } from "@/components/Legal";

export const metadata: Metadata = { title: "Privacy policy | BachatBol" };

export default function Page() {
  return <LegalPage doc="privacy" />;
}
