import type { Metadata } from "next";
import { LegalPage } from "@/components/Legal";

export const metadata: Metadata = { title: "Delete your account | BachatBol" };

export default function Page() {
  return <LegalPage doc="delete-account" />;
}
