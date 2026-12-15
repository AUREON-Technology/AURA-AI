import { ControlGate } from "@/components/control-gate";
import { SectionFrame } from "@/components/section-tabs";

/**
 * Platform, the control center's frame (ADR-037; it was Settings until 2026-12-13). Only a Super
 * Admin gets past the gate: anyone else sees one line and no tab renders, so no page even calls
 * the gateway (which would refuse it anyway). The layout stays mounted across its tabs.
 */
export default function PlatformLayout({ children }: { children: React.ReactNode }) {
  return (
    <SectionFrame section="/platform">
      <ControlGate title="nav.platform" sub="platform.sub">
        {children}
      </ControlGate>
    </SectionFrame>
  );
}
