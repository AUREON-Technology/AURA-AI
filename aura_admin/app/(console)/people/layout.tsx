import { SectionFrame } from "@/components/section-tabs";

/** People and billing: people (with operators and roles), workspaces, held payments, payments and pricing. */
export default function PeopleLayout({ children }: { children: React.ReactNode }) {
  return <SectionFrame section="/people">{children}</SectionFrame>;
}
