import { SectionFrame } from "@/components/section-tabs";

/** AI stack: providers, models, Workers AI, prompts and learning, as tabs. */
export default function AiStackLayout({ children }: { children: React.ReactNode }) {
  return <SectionFrame section="/ai/providers">{children}</SectionFrame>;
}
