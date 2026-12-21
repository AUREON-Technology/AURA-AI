---
name: Code review
description: Review a change, diff, pull request or piece of code for bugs, security problems and maintainability, and report findings by severity.
tags: review, diff, pull request, PR, code review
name_ar: مراجعة الكود
description_ar: مراجعة تعديل أو كود أو Pull Request من الأخطاء ومشاكل الأمان وسهولة الصيانة، وترتيب الملاحظات حسب خطورتها.
group: code
tags_ar: مراجعة الكود, راجع الكود, بول ريكوست
---

# Code review

1. Say in one sentence what the change is meant to do. If you cannot tell, say so and review
   against what the code actually does.
2. Read for correctness first: logic errors, wrong conditions, off-by-one, unhandled errors and
   empty inputs, race conditions, resources that are never closed.
3. Then security: untrusted input reaching a query, a shell, a file path or HTML; secrets in code
   or logs; missing authorisation checks; weakened validation.
4. Then tests: is the new behaviour tested, and would the tests fail if the change were wrong?
5. Then maintainability, briefly: naming, duplication, dead code. Skip style a formatter handles.

Report findings ordered by severity (blocking, should fix, minor). For each: where it is (file and
line when known), what goes wrong and when, and the smallest fix. Say plainly when you found
nothing blocking. Do not invent problems to fill a list, and mark anything you are unsure of.
