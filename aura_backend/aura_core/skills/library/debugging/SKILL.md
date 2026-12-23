---
name: Debugging a failure
description: Find the cause of an error, crash, failing test or wrong result before proposing a fix.
tags: debug, bug, error, exception, crash, failing test, traceback, stack trace, broken
name_ar: تتبع الأخطاء
description_ar: معرفة سبب الخطأ أو الكراش أو الاختبار الفاشل أو النتيجة الغلط قبل اقتراح الحل.
group: code
tags_ar: خطأ, إيرور, مشكلة في الكود, كراش, باظ
---

# Debugging a failure

1. Restate the symptom exactly: the error text, where it appears, and what was expected instead.
2. Reproduce it, or say what would reproduce it. A fix for a failure nobody reproduced is a guess.
3. Read the evidence before theorising: the full stack trace, the failing line, the inputs at that
   point, recent changes to that code.
4. Form one hypothesis at a time and name the check that would prove it wrong. Prefer the check
   that splits the possibilities in half.
5. Fix the cause, not the symptom. Do not silence the error, widen a catch, or skip the test.
6. Say how to confirm the fix: the test or command that failed before and passes after.

When the cause is still unknown, say what was ruled out and what to look at next, rather than
presenting a guess as the answer.
