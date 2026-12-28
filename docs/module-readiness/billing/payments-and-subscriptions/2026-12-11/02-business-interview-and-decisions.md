# 02 — Business decisions and interview log

## Already decided (existing approved sources; not re-asked)

| ID | Decision | Source |
|---|---|---|
| E-1 | Phase 1 serves individuals and small teams in Egypt and charges in EGP only. | spec `docs/superpowers/specs/2026-11-16-saas-phase1-design.md` lines 18-19, 44 |
| E-2 | The web uses Fawry (card, wallet, cash reference). The mobile apps use Apple and Google in-app purchase. AURA owns the subscription state. Fawry was chosen over Paymob. | spec line 111; ADR-034 §8-9 |
| E-3 | A plan belongs to the workspace, not the person. The plans are Free, Pro (personal) and Team (per seat, minimum 2). | spec line 224; ADR-034 §7 |
| E-4 | Money is stored as integer piastres. A paid amount different from the amount asked activates nothing. | spec line 300; ADR-034 §8 |
| E-5 | Refunds are made only in the Fawry or store dashboards. A store refund or revoke means Free at once. | spec line 304; `docs/deployment/billing-stores.md:13` |
| E-6 | Team is sold on the web only. The apps do not steer customers elsewhere. The Mac App Store build sells nothing. | `billing-stores.md:121-131,155` |
| E-7 | Renewal opens 3 days before the period ends. Grace lasts 7 days with full access. A reference code lasts 72 hours. Expiry moves the workspace to Free and deletes nothing. Cancel keeps access until the period ends. | `docs/deployment/billing-fawry.md:3-11` (values are configurable) |
| E-8 | A streamed message counts once its first token is sent. | spec line 235 (audit F6, 2026-11-18) |

## Open owner decisions (from spec §8; status OPEN unless the owner answers below)

| ID | Decision | Blocks release? |
|---|---|---|
| O-1 | Real prices and limits (the current values are placeholders) | Yes |
| O-2 | Whether Pro gets a trial | No (only if a trial is wanted) |
| O-3 | VAT and Egyptian ETA e-invoicing for receipts | Yes (legal) |
| O-4 | Whether in-app prices match web prices | Yes, for the store listing |
| O-5 | Terms, privacy and refund policy URLs | Yes |
| O-6 | Email provider for receipts and renewal codes | Yes |
| O-7 | Minimum Team seats and grace length (confirm the defaults) | No |

## Interview log (this review)

### Q1 — An old unpaid reference is paid after a newer checkout (finding F-01 / F-02)

- **What I found:** a new checkout leaves earlier unpaid checkout references payable. Whichever one is paid last sets
  the plan.
- **Why it matters:** a customer can be charged for a plan they replaced, or can lose an upgrade they paid for.
- **Options:**
  - A. Void older references on checkout. If a voided one is paid anyway, hold it as `needs_review` for a manual
    refund in Fawry. No plan change.
  - B. Void older references on checkout. If a voided one is paid anyway, apply it as credit (extend the current
    plan's period by its value).
  - C. Keep a single pending checkout per workspace and refuse a new one until it expires or is paid.
- **Recommendation:** A. It matches how voided renewals are already handled (`needs_review`) and needs no credit
  ledger.
- **Answer (USER, 2026-12-11): B.**
  - Older unpaid checkout references are voided when a new checkout starts.
  - A voided reference that is paid anyway becomes credit that extends the current plan's period. It does not change
    the plan or the seat count.
- **Decision ID:** D-BILL-1.
- **Affects:**
  - `BillingService.checkout` (void all pending initial payments, not only renewals)
  - `_settle` / `apply_payment` (a voided initial payment that is paid becomes a credit extension)
  - the audit event, the receipt email wording, and tests
- **Follow-up:** how the credit converts to time (Q2).

### Q2 — How a late paid reference converts to extra time (follows D-BILL-1)

- **What I found:** the domain already has value-to-time arithmetic. Proration uses the remaining fraction of the
  period × the price difference (`domain/billing.py:132-149`). Periods are calendar months (`add_month`).
- **What is unclear:** the late payment may be for a different plan or seat count than the current one. It may also
  arrive when the subscription has already expired.
- **Options:**
  - A. Value-equivalent days: amount paid ÷ the current plan's monthly price × days in the current month, rounded down
    to whole days. The plan and seats stay the same. If the subscription has expired, the credit starts now on the
    plan that was paid for.
  - B. Always exactly one calendar month of the current plan, whatever was paid.
  - C. Value-equivalent days, but an expired subscription is held for review instead of being reactivated.
- **Recommendation:** A. It is exact in value and reuses the proration arithmetic.
- **Answer (USER, 2026-12-11): A.** Decision ID **D-BILL-2**.
  - **Live subscription** (active, past_due, grace or canceled-but-paid-through): extend the period end by
    `floor(amount_paid ÷ current monthly price × days in the current period)` days. The plan and seats do not change.
    If the subscription was in past_due or grace, it returns to active and `grace_until` is cleared.
  - **Expired or no subscription:** treat it as a normal activation on the plan and seats that were paid for (a full
    period starting now, as `apply_payment` does today).
  - **Audited** as `billing.late_payment_credited`, recording the days granted and the source payment id.
  - **Customer notice:** the receipt email states "applied as N extra days".
- **Tests owed:** a late Pro reference paid on Team×5 gives `floor(15000/60000 × days)`; the same reference paid after
  expiry activates Pro; the same callback twice credits once.

### Q3 — Deleting a workspace that has a live app-store subscription (finding F-12)

- **What I found:**
  - Erasing a workspace cascades away its `aura_subscriptions` row and its store bindings (migrations 0025/0026).
  - Only the store can stop a store renewal: `cancel` refuses it (`billing/service.py:125-128`).
  - Apple or Google would keep charging the customer with nothing left to apply the payment to.
- **Options:**
  - A. Block deletion while a store subscription is active, past_due or grace, with a message saying to cancel in the
    store first. Allow it once the subscription is canceled or expired.
  - B. Allow deletion, but show a confirmation that says the store will keep charging until they cancel there, and
    email them the same.
  - C. Allow it silently (today's behaviour).
- **Recommendation:** A. Customers being charged for a deleted workspace is the worst support and chargeback case.
  The equivalent rule already exists for Fawry-versus-store conflicts (409).
- **Answer (USER, 2026-12-11): B.** Decision ID **D-BILL-3**. The user did not take the recommendation (A).
  - **Deletion is allowed.** When the workspace has an Apple or Google subscription in active, past_due or grace, the
    delete confirmation in every client must say:
    - the store will keep charging until it is cancelled there;
    - where to cancel it (App Store or Google Play).
  - **Same message by email.** It goes to the billing contact.
  - **Implementation notes (agent):**
    - The email must be sent before the cascade removes `aura_billing_contacts` (migration 0027).
    - The delete API should return, or pre-flight, the store-subscription state so the client can show the warning.
    - Deletion is audited with a `store_subscription_live` flag, so support can answer later chargebacks.
  - **Accepted risk (owner: user):** customers who ignore the warning keep being charged by the store, and refunds go
    through the store's process (E-5).

### Q4 — Cancelling a Fawry subscription: the saved card and pending renewals (finding F-10)

- **What I found:**
  - `cancel` only flips the status to `canceled` (`billing/service.py:116-132`).
  - A renewal reference already issued, or a card charge in flight, can still be paid. That payment reactivates the
    subscription through `apply_payment`.
  - The saved card token stays stored after cancel.
- **Agent position (technical, not asked):** pending renewals are voided on cancel. A renewal that is paid anyway is
  handled as credit under D-BILL-2. Encrypting the card token (F-11) is also technical.
- **What is unclear:** the business rule for the saved card once the customer cancels.
- **Options:**
  - A. Delete the saved card on cancel. If they re-subscribe, they enter the card again.
  - B. Keep the card until the paid period ends, then delete it at expiry. A "resume" before the period ends can still
    use it.
  - C. Keep the card indefinitely, and offer a separate "remove card" action.
- **Recommendation:** B. It allows an undo-cancel within the paid period without holding payment data for people who
  have left.
- **Answer (USER, 2026-12-11): B.** Decision ID **D-BILL-4**.
  - **Cancel** voids pending renewals and keeps the card.
  - **At expiry** of a canceled subscription, the cycle clears `card_token` (audited as `billing.card_forgotten`, with
    reason `canceled_expired`).
  - **New capability implied: resume.** An Owner can undo a cancel before `period_end`. Status goes back to active and
    renewals resume, charging the kept card. No resume route exists today (`api/billing.py` has checkout, cancel and
    store-token only), so it is new work: a backend route, a client button and tests.

### Q5 — Downgrade to Free when the workspace is over Free limits (finding F-23)

- **What I found:**
  - On expiry or refund, a workspace drops to Free: 3 seats, 25 MiB, 50 messages.
  - Existing members and stored documents are kept. Only new invites and uploads are blocked (`tenancy/service.py:84`;
    `admit_storage`).
  - The message cap applies at once to everyone.
  - E-7 already says expiry "deletes nothing".
- **What is unclear:** what members beyond the 3-seat Free limit may do while over the limit.
- **Options:**
  - A. Everyone keeps access under the shared Free message cap. Only adding people or data is blocked (today's
    behaviour, documented).
  - B. The Owner plus the 2 longest-standing members keep access. The rest become read-only until the plan is renewed
    or the Owner removes people.
  - C. Everyone becomes read-only until the Owner either renews or reduces the team to 3.
- **Recommendation:** A. It matches "expiry deletes nothing". The 50-message pooled cap already removes most of the
  value of free-riding, and it needs no new access-control rules.
- **Answer (USER, 2026-12-11): C.** Decision ID **D-BILL-5**. The user did not take the recommendation (A).
  - **Trigger.** A workspace on Free whose member count is over the Free seat limit enters an **over-limit
    (read-only)** state.
  - **Allowed in that state.** Every member can read conversations, documents and history.
  - **Refused in that state.** Nobody can start chat or agent turns, upload documents, or pair the Engineer.
  - **What the Owner can still do.** Renew or buy a plan through the billing routes, remove members, and cancel or
    revoke invites, so they can always get out of the state.
  - **Exit.** Paying, or reducing members to the seat limit or fewer, ends the state immediately.
  - **Implementation notes (agent):**
    - It is enforced server-side in `admit_turn` / `admit_storage`, with HTTP 402 `plan_limit` and a new
      `reason: "over_seats"`.
    - It is derived at request time from the member count against the seat limit, not stored, so it cannot drift.
    - Clients show a banner with the Owner's next step.
    - It applies to manual (`source=manual`) Free plans as well.
  - **Conflict to note:** E-7's "expiry deletes nothing" still holds. No data is deleted; it becomes read-only.
- **Follow-up:** storage over the Free limit (Q6).

### Q6 — Storage still over 25 MiB after the team is cut to 3 (follows D-BILL-5)

- **What is unclear:** D-BILL-5 ends read-only once seats fit. A workspace can still hold, say, 2 GiB of documents
  against a 25 MiB Free limit.
- **Options:**
  - A. Seats alone decide read-only. Over-limit storage only blocks new uploads (today's rule).
  - B. Storage counts too. The workspace stays read-only until storage is at or under the Free limit, so the Owner
    must delete documents or pay.
- **Recommendation:** A. Storage that is kept costs AURA little, and forcing deletion contradicts "expiry deletes
  nothing" in practice.
- **Answer (USER, 2026-12-11): B.** Decision ID **D-BILL-6**. The user did not take the recommendation (A).
  **Replaced 2026-12-28** by A, with the merge of [`usable-plan-limits_plan.md`](../../../../plans/usable-plan-limits_plan.md):
  storage over the limit only pauses uploads. The text below is the earlier decision.
  - **Two conditions.** The over-limit (read-only) state of D-BILL-5 applies while **either** members exceed the seat
    limit **or** stored bytes exceed the storage limit.
  - **What the Owner can still do.** Delete documents, as well as remove members and pay.
  - **Exit.** It ends when both are within the limits, or on payment.
- **Implementation notes (agent):**
  - Document deletion must stay allowed in read-only. It is the way out.
  - The banner names which limit is exceeded, and by how much.
  - The 402 body carries `reason: "over_seats" | "over_storage"`.
- **Conflict to note.** E-7 "expiry deletes nothing" still holds: AURA deletes nothing. The workspace stays read-only
  until the Owner deletes, removes members or pays.
- **Edge to test.** A Pro workspace (personal, 1 GiB) that expires with more than 25 MiB stored becomes read-only for
  its single user. That user must delete down to 25 MiB or renew.

### Q7 — `/chat/plan-feedback` skips plan metering (finding F-15)

- **What I found:**
  - When a user corrects a plan the agent proposed, `/chat/plan-feedback` re-plans with an LLM call.
  - It never calls `admit_turn` (`api/v3.py:1042-1069`), so it uses no message unit and no tokens from the plan, and it
    also bypasses D-BILL-5/6's read-only state.
- **Options:**
  - A. Meter it like a chat turn: one message unit, plus tokens. It is refused when over the limit or read-only.
  - B. Count tokens only, with no message unit, since it continues the same request. It is still refused when
    read-only.
  - C. Keep it free, and only refuse it when read-only.
- **Recommendation:** B. A user refining one request should not pay twice in messages, but the model work is real and
  the token cap bounds abuse.
- **Answer (USER, 2026-12-11): B.** Decision ID **D-BILL-7**.
  - `/chat/plan-feedback` is admitted through the token check and the read-only check of D-BILL-5/6. It takes no
    message unit.
  - The tokens it actually uses are recorded against the person's monthly tokens.
  - When over the token limit or read-only, it is refused with 402 `plan_limit`.
  - **Tests owed:**
    - it takes no message unit;
    - its tokens are counted;
    - it is refused when tokens are used up;
    - it is refused in read-only.

### Q8 — Concurrent turns can overshoot the monthly token limit (finding F-14)

- **What I found:**
  - The token limit is checked before a turn, and the tokens actually used are added after it
    (`plans/service.py:101-120`).
  - Several turns started together, or one long turn, can each pass the check and finish above the limit. Message
    units, in contrast, are taken atomically.
- **Options:**
  - A. Accept a bounded overshoot, documented as: "a turn that starts under the limit finishes". Worst case per person
    is about (concurrent turns × max output tokens).
  - B. Reserve an estimated token budget atomically before each turn, and refund the unused part afterwards. This is
    exact, but adds a write per turn and refusals based on estimates.
  - C. Like A, but also cap concurrent turns per person (for example 2), which bounds the overshoot tightly.
- **Recommendation:** A. The overshoot is small next to a 3M-token allowance, the message cap is already exact, and B
  adds complexity and false refusals.
- **Answer (USER, 2026-12-11): A.** Decision ID **D-BILL-8**.
  - **Accepted:** a bounded overshoot of the token limit.
  - **Rule:** a turn that starts under the limit is allowed to finish.
  - **Documentation:** record this in `docs/deployment/plans-and-limits.md` and in the 402 help text.
  - **No code change.** Finding F-14 is closed as **accepted risk** (owner: user).

### Q9 — Real prices and limits (open owner decision O-1)

- **What I found:**
  - Prices are placeholders: Pro 150 EGP a month, Team 120 EGP per seat a month (`domain/billing.py:44`).
  - Limits are placeholders too (`domain/plans.py:75-80`).
  - Both are environment overrides (`AURA_PLAN_PRICES`, `AURA_PLAN_CATALOGUE`), so changing them needs no code change.
  - The client will show prices from `/plans` once F-08 is fixed.
- **Why it matters:** the store listings, the pricing page (F-17), proration and the D-BILL-2 credit arithmetic all
  read these values. They cannot be charged to real customers as placeholders.
- **Options:**
  - A. Give the final prices and limits now.
  - B. Keep the placeholders and record O-1 as DEFERRED. It is a release blocker, but it does not block implementing
    the fixes.
- **Recommendation:** B, unless the numbers are already settled. Nothing in the engineering plan depends on the actual
  values.
- **Answer (USER, 2026-12-11): B.** O-1 is **DEFERRED**.
  - The placeholders stay.
  - It is a **release blocker** (billing must not be enabled for real customers until it is set).
  - It is not an implementation blocker.
  - Owner: user.

### Q10 — The remaining commercial decisions (O-2…O-7)

- **The decisions:**
  - O-2: Pro trial.
  - O-3: VAT and ETA e-invoicing.
  - O-4: in-app prices versus web prices.
  - O-5: legal URLs.
  - O-6: email provider.
  - O-7: Team minimum seats and grace length.
- **How they relate to the engineering plan:**
  - None of them changes the plan, except O-2 (a trial would add a `trialing` state) and O-3 (e-invoicing would add an
    integration).
  - O-3, O-4, O-5 and O-6 block release.
- **Options:**
  - A. Go through them one at a time now.
  - B. Defer all of them, as release blockers owned by the user. The engineering plan assumes **no trial** and **plain
    receipts** (no e-invoice) until decided.
- **Recommendation:** B. These need business and legal input (an accountant for ETA and VAT), not code reading.
- **Answer (USER, 2026-12-11): A.** The user answered each decision directly.

| ID | Answer | Decision ID | Status and follow-up |
|---|---|---|---|
| O-2 | Pro gets a **7-day free trial**. | D-BILL-9 | Decided in principle. **Needs Q12:** card-up-front or not, platforms, one trial per whom. Adds the `trialing` state (already in the spec) to the engine. |
| O-3 | **Apply VAT at 14%**, with Egyptian ETA e-invoicing. | D-BILL-10 | Decided. **New work:** VAT on Fawry charges and receipts, plus an ETA e-receipt/e-invoice integration. **Owner steps:** ETA registration, tax ID, signing certificate. Still open: whether listed prices include VAT (Q13). |
| O-4 | **In-app prices match web prices.** | D-BILL-11 | Decided. **Notes:** Apple and Google take a 15–30% commission, so in-app margin is lower. Store price tiers may not hit exact EGP amounts, so the nearest tier is used, and the owner sets them in the store consoles. Whether the stores collect Egyptian VAT on their own sales is **to verify** in each console. |
| O-5 | **Add terms, privacy and refund-policy pages.** | D-BILL-12 | Decided. **New work:** pages on `aura_web`, linked from checkout, the store listings, and `TERMS_URL`/`PRIVACY_URL`/`REFUND_URL`. The agent can draft a structure; **the legal text needs review by a lawyer**. |
| O-6 | **Firebase** sends receipts and renewal codes. | — | **CONFLICT, not recorded as decided (Q11).** Firebase cannot send these emails. Firebase Auth sends only its own sign-in emails. The Firebase "Trigger Email" extension still needs an SMTP provider behind it. AURA sends by SMTP (`adapters/email.py:43` `SmtpEmailSender`; `AURA_SMTP_HOST`). |
| O-7 | **Approved:** Team minimum 2 seats, grace 7 days. | D-BILL-13 | Decided. These match the current defaults; no change. |

### Q11 — Email provider (O-6 conflict)

- **What I found:**
  - AURA already sends email through any SMTP server (`SmtpEmailSender`, settings `AURA_SMTP_HOST`, `AURA_EMAIL_FROM`).
  - Firebase has no general email-sending service.
- **Options:**
  - A. A transactional SMTP provider (for example Brevo, Mailgun, Amazon SES or SendGrid). Only settings are needed,
    with no code change. The domain needs SPF/DKIM.
  - B. Google Workspace SMTP relay on the `aureon-ai.tech` mailbox. It is simple, but has low daily sending limits.
  - C. The Hostinger mailbox SMTP for the domain. It is simple, with similar limits.
- **Recommendation:** A. It is built for receipts and has bounce handling and deliverability. The provider brand is the
  owner's choice.
- **Answer (USER, 2026-12-11): B — Google Workspace SMTP relay** on an `aureon-ai.tech` mailbox. Decision ID
  **D-BILL-14**. The user did not take the recommendation (A).
  - **Code:** no change needed. `SmtpEmailSender` is used with the `AURA_SMTP_*` and `AURA_EMAIL_FROM` settings.
  - **Owner steps:**
    - a Google Workspace subscription on the domain;
    - enable the SMTP relay service in the Workspace Admin console, with authentication required;
    - SPF and DKIM records on `aureon-ai.tech`;
    - set the SMTP settings on Railway.
  - **Accepted risk (owner: user):** Workspace sending limits cap the daily volume of receipts and renewal codes.
    Revisit if the number of paying customers grows. Switching later means changing settings only.

### Q12 — How the 7-day Pro trial works (follows D-BILL-9)

- **What I found:**
  - Apple and Google offer native free-trial introductory offers. The store enforces one per account and starts billing
    automatically at day 7.
  - Fawry has no "authorize now, charge later" step for reference codes. Only a saved card can be charged
    automatically, and first card capture is not built yet (F-04).
- **Options:**
  - A. **No payment details up front, on every platform.** AURA grants 7 days of Pro, then the workspace returns to
    Free unless the user buys. One trial per person (Firebase account), only for a workspace that has never paid. On
    the stores this is an AURA-granted trial, not a store intro offer.
  - B. **Store intro offer on mobile** (it charges at day 7 unless the user cancels in the store), plus option A on
    web/desktop.
  - C. **Card required up front everywhere.** On the web this needs Fawry card capture, which is not built.
- **Recommendation:** A. It works the same everywhere with existing building blocks, it charges nobody unexpectedly,
  and conversion is just the normal purchase flow.
- **Answer (USER, 2026-12-11): C — card required up front everywhere.** Decision ID **D-BILL-15**. The user did not
  take the recommendation (A).
  - **Mobile.** Uses the store's free-trial introductory offer, configured by the owner in App Store Connect and the
    Play Console: 7 days, Pro product only. The store holds the payment method and enforces one trial per store account.
    AURA reads the trial from the store event and stores it as `trialing`.
  - **Web and desktop (Fawry).** A trial needs a **saved card**, so it depends on building **first-time Fawry card
    capture**, which is not built (F-04, CB-48). Cash and wallet reference codes cannot start a trial; those users buy
    directly.
  - **New engine work:**
    - a `trialing` subscription state;
    - one trial per person and per workspace that has never paid;
    - the trial-end transition;
    - client UI that states the charge date and amount before confirming.
  - **Release dependency.** The web trial cannot ship until card capture is proven in Fawry staging. Until then, the web
    either offers no trial, or ships after the trial.
- **Follow-up:** what happens at day 7 (Q12b).

### Q12b — End of the trial (follows D-BILL-15)

- **Options:**
  - A. **Auto-charge at day 7** unless cancelled, with a reminder email/notification 2 days before showing the amount
    and date. Cancelling during the trial means no charge and Free at day 7. This is the store behaviour, applied the
    same way on the web.
  - B. **Ask at day 7.** The card is saved but charged only after the user confirms; otherwise the workspace drops to
    Free. This does not match the stores, which auto-charge.
- **Recommendation:** A. It is consistent across platforms. The pre-charge reminder is good practice and helps prevent
  disputes.
- **Answer (USER, 2026-12-11): A.** Decision ID **D-BILL-16**.
  - **Day 7:** the saved card is charged automatically.
  - **Day 5:** a reminder goes out by email and in-app notification, showing the amount, including VAT, and the date.
  - **Cancel during the trial:** no charge, and the workspace returns to Free at day 7. If the workspace is over the Free
    limits then, the D-BILL-5/6 read-only rule applies.
  - **A failed day-7 charge** follows the normal past_due → grace → expired path.
  - **On the stores**, the store does the charging and AURA only sends its own reminder.

### Q13 — Do listed prices include VAT? (follows D-BILL-10)

- **What I found:**
  - Fawry is asked for `amount_piastres` exactly (`adapters/fawry.py:89-120`).
  - The amount check compares against that same number (`fawry.py:166-168`).
  - Store prices are shown to Egyptian consumers by the store.
- **Options:**
  - A. **Prices include VAT.** For example, 150 EGP is what the customer pays. The receipt and ETA e-receipt show
    `net = round(150 ÷ 1.14)` plus VAT. This matches consumer pricing and store prices.
  - B. **Prices exclude VAT.** For example, 150 EGP + 14% = 171 EGP charged. Common for business (B2B) pricing, but it
    makes web and store totals differ, which conflicts with D-BILL-11.
- **Recommendation:** A. It is required in practice for D-BILL-11 (web price = store price) and is clearer for
  individuals, AURA's Phase-1 audience.
- **Answer (USER, 2026-12-11): A.** Decision ID **D-BILL-17**.
  - Listed prices **include** 14% VAT, and the amount charged equals the listed price.
  - For receipts and ETA, all amounts are integer piastres:
    - `net = round_half_up(gross × 100 / 114)`
    - `vat = gross − net`
  - VAT is computed only on receipts and e-invoices. The amount check on the Fawry callback is unchanged.

## Follow-up interview: editable pricing, discounts and VAT in the Admin console (2026-12-11)

The user asked for prices, discounts and VAT to be editable in the console. The agent's defaults, which the user did
not object to:

- only SuperAdmin can edit them;
- every change is audited;
- `AURA_PLAN_PRICES` remains the fallback;
- VAT is one stored rate, defaulting to 14%.

| ID | Decision (USER) | Notes |
|---|---|---|
| D-BILL-18 | **Discount kinds:** plan-wide time-limited **sales** (percentage off, start/end), and **per-workspace discounts** (percentage, set by a SuperAdmin). **No promo codes.** | |
| D-BILL-19 | **Discounts apply to every payment they cover.** A sale applies to checkouts **and renewals** created within its window. A workspace discount applies to every payment until it is removed. Each payment stores the discount it got. | Receipts and refunds stay exact. |
| D-BILL-20 | **Sale and workspace discount together: the larger wins, with no stacking.** | |
| D-BILL-21 | **Price change.** New checkouts pay the new price immediately. Existing subscribers pay an increase from their first renewal ≥30 days after the change, with an email and in-app notice at change time. Decreases apply at the next renewal for everyone. | |
| D-BILL-22 | **VAT rate change: the net price stays the same and the customer total changes.** The console stores **net** (ex-VAT) prices, and customers are charged `net + VAT`. A VAT change therefore changes the total paid and follows D-BILL-21's 30-day notice for increases. **The user did not take the recommendation (A).** | Refines D-BILL-17: customers still see and pay VAT-inclusive prices, but the configured price is net. Store prices must be updated by the owner after a VAT change (D-BILL-11); the console shows a reminder. |

| D-BILL-23 | **Rounding:** the VAT-inclusive total is rounded to the nearest piastre (half up) and shown exactly. | `gross = round_half_up(net × (100 + rate) / 100)`; `vat = gross − net`. |
| D-BILL-24 | **Sales and workspace discounts reduce Fawry payments only.** Store purchases stay at store prices. This is an **accepted exception to D-BILL-11** while a sale runs. | When a sale starts, the console warns that store prices differ until matching store offers are set. E-6 (apps never mention other ways to pay) still holds, so the apps do not advertise a web sale. |
| D-BILL-25 | **Discount bounds: 1–90%.** Anything larger, including free, is done with the existing manual plan set (`PUT /admin/workspaces/{id}/plan`, audited). | Fawry cannot take a zero amount; the cap also guards against typos. |

The follow-up interview is complete. Its work is WP-17 in `05-implementation-plan.md`.

## Interview status

All material decisions are **resolved**, except:

- **O-1, prices and limits: DEFERRED.** It is a release blocker owned by the user.

The decisions D-BILL-1 to D-BILL-17 feed `03-requirements-and-acceptance-criteria.md` and `05-implementation-plan.md`.
