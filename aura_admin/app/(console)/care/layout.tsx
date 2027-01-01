import { ControlGate } from "@/components/control-gate";
import { SectionFrame } from "@/components/section-tabs";

/** System care (ADR-093): runs, faults and the map. Every route behind it needs a Super Admin. */
export default function CareLayout({ children }: { children: React.ReactNode }) {
  return (
    <SectionFrame section="/care">
      <ControlGate title="nav.care" sub="care.sub">
        {children}
      </ControlGate>
    </SectionFrame>
  );
}
