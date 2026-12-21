---
name: Refactor safely
name_ar: إعادة هيكلة الكود بأمان
description: Restructure code in small steps that keep its behaviour the same, with tests to show nothing changed.
description_ar: إعادة تنظيم الكود على خطوات صغيرة من غير ما سلوكه يتغير، مع اختبارات تثبت كده.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: refactor, refactoring, clean up code, restructure, simplify code, technical debt, extract function, rename
tags_ar: ريفاكتور, تنظيف الكود, إعادة هيكلة
---

# Refactor safely

1. Say what is hard about the code now and what the refactor should make easier.
2. Make sure tests cover the behaviour first. If they do not, add characterisation tests that
   record what the code does today, before changing it.
3. Change in small steps, each one complete and testable: rename, extract a function, move code,
   remove duplication, simplify a condition. One kind of change per step.
4. Keep the public interface the same unless the person agreed to change it; if callers must
   change, list them.
5. After each step the tests must still pass. Keep refactoring and behaviour changes separate.
6. Summarise the steps and anything left for later.

Do not change behaviour silently, even to fix a bug you find: report it separately.
