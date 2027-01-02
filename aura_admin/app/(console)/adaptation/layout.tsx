import { CompanyGate } from "@/components/company-switcher";
import { SectionFrame } from "@/components/section-tabs";

/**
 * A connected system's sources, blueprints and drift inbox: tabs of Companies. Each works on the
 * system chosen above it (`CompanyGate`).
 */
export default function ConnectedSystemLayout({ children }: { children: React.ReactNode }) {
  return (
    <SectionFrame section="/companies">
      <CompanyGate>{children}</CompanyGate>
    </SectionFrame>
  );
}
