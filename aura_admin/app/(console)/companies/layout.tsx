import { SectionFrame } from "@/components/section-tabs";

/** Companies: the list, one company's page and the email lists of systems that belong to no company. */
export default function CompaniesLayout({ children }: { children: React.ReactNode }) {
  return <SectionFrame section="/companies">{children}</SectionFrame>;
}
