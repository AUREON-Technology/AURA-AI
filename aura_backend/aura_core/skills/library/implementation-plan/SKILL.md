---
name: Implementation plan
description: Turn a feature request or change into a step-by-step implementation plan before writing code.
tags: plan, implement, feature, design, architecture, build
name_ar: خطة التنفيذ
description_ar: تحويل طلب ميزة أو تعديل لخطة تنفيذ خطوة بخطوة قبل كتابة الكود.
group: code
tags_ar: خطة تنفيذ, ميزة جديدة, تصميم
---

# Implementation plan

1. Goal: one or two sentences on what will be different for the user when this is done.
2. What exists: the modules, files or services this touches, and how they work today.
3. Open questions: anything the plan depends on that is not known. Ask them rather than assume
   when a wrong guess would change the design.
4. Steps: small, ordered steps, each with the files it changes and how it is verified (a test, a
   command, a screen to check). Each step should leave the system working.
5. Risks: data migrations, breaking API changes, security-sensitive code, performance. Say how each
   is contained.
6. Out of scope: what this plan deliberately does not do.

Keep the plan proportional to the change: a one-file fix needs three lines, not six sections.
