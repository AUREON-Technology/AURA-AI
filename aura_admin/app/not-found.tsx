import Link from "next/link";
import { cookies } from "next/headers";

import { Brand } from "@/components/brand";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LANG_COOKIE, parseLang, translate } from "@/lib/i18n";

// ADM-14: an unknown console address showed Next's default English 404. This one speaks the
// operator's language, looks like the console and leads back to Overview (which sends a signed-out
// visitor to the login page as usual). Rendered inside the root layout, so outside the session gate
// of app/(console)/layout.tsx: it shows nothing but this message.
export default async function NotFound() {
  const lang = parseLang((await cookies()).get(LANG_COOKIE)?.value);
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <Card data-testid="not-found" className="w-full max-w-[440px] rounded-lg p-8 shadow-raised">
        <Brand title="AURA" className="mb-6" />
        <p className="mb-1 text-[13px] font-semibold tracking-[0.06em] text-accent uppercase">404</p>
        <h1 className="mb-2 text-[22px] leading-tight font-bold tracking-[-0.01em]">
          {translate(lang, "notFound.title")}
        </h1>
        <p className="mb-6 text-[13.5px] text-muted">{translate(lang, "notFound.body")}</p>
        <Link href="/" className={buttonVariants({ variant: "primary", size: "lg" })}>
          {translate(lang, "route.home")}
        </Link>
      </Card>
    </main>
  );
}
