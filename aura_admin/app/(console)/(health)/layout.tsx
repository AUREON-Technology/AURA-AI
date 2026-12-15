import { SectionFrame } from "@/components/section-tabs";

/** Health: the overview, the model monitor, the Engineer's activity and monitoring, as tabs. */
export default function HealthLayout({ children }: { children: React.ReactNode }) {
  return <SectionFrame section="/">{children}</SectionFrame>;
}
