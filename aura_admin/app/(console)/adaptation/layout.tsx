import { CompanyGate } from "@/components/company-switcher";
import { SectionFrame } from "@/components/section-tabs";

/**
 * Project Factory: sources, blueprints, the drift inbox, members and companies, as tabs. Every tab
 * but Companies works on the company chosen in the sidebar (`CompanyGate`).
 */
export default function ProjectFactoryLayout({ children }: { children: React.ReactNode }) {
  return (
    <SectionFrame section="/adaptation">
      <CompanyGate>{children}</CompanyGate>
    </SectionFrame>
  );
}
