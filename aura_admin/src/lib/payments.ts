// WP-11: how the Customers pages show a payment (the history and the held-payments queue).
import type { MessageKey } from "@/lib/i18n";
import type { PaymentRow } from "@/lib/types";

export function day(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : "—";
}

export function paymentTone(payment: Pick<PaymentRow, "status" | "held">) {
  if (payment.held) return "bad" as const;
  if (payment.status === "paid") return "ok" as const;
  if (payment.status === "pending" || payment.status === "received") return "warn" as const;
  return "neutral" as const;
}

/** `OFFLINE:<kind>` in the console's language; Fawry's and the stores' own names as they are. */
export function methodText(method: string, t: (key: MessageKey) => string): string {
  return method.startsWith("OFFLINE:") ? t(`customers.rec.method.${method.slice(8)}` as MessageKey) : method;
}

/** The history page of one workspace. */
export function paymentsHref(workspaceId: string): string {
  return `/customers/payments?workspace=${encodeURIComponent(workspaceId)}`;
}
