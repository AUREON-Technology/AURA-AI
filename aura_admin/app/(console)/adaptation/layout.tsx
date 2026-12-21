import { SectionFrame } from "@/components/section-tabs";

/** Project Factory: sources, blueprints and the drift inbox, as tabs. */
export default function ProjectFactoryLayout({ children }: { children: React.ReactNode }) {
  return <SectionFrame section="/adaptation">{children}</SectionFrame>;
}
