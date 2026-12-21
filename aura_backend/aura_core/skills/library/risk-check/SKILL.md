---
name: Risk check
name_ar: فحص المخاطر
description: Imagine a plan has failed and work out why, then rank the risks and give a cheap check or fallback for each.
description_ar: تخيّل إن الخطة فشلت واعرف ليه، وبعدين رتب المخاطر وحط لكل واحدة اختبار بسيط أو خطة بديلة.
group: decisions
agents: [decision_agent, orchestrator, analyst]
tags: risk, risks, what could go wrong, pre-mortem, premortem, risk assessment, failure modes, red team my plan
tags_ar: مخاطر, إيه اللي ممكن يبوظ, تقييم المخاطر
---

# Risk check

1. Restate the plan and its goal in two lines.
2. Imagine it is six months later and the plan failed. List the most plausible reasons, across
   people, money, time, technology, customers, rules and outside events.
3. Rate each risk for likelihood and impact (low, medium, high) and sort by the two together.
4. For the top risks give: an early warning sign, a cheap way to test or reduce it now, and a
   fallback if it happens.
5. End with the one or two actions that remove the most risk for the least effort.

Be specific to this plan, not generic. Keep it constructive: the point is to make the plan work.
