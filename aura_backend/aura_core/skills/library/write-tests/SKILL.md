---
name: Write tests
name_ar: كتابة اختبارات
description: Add automated tests for a function, class or change, covering the main behaviour and its edge cases.
description_ar: إضافة اختبارات آلية لدالة أو كلاس أو تعديل، تغطي السلوك الأساسي والحالات الطرفية.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: tests, unit test, write tests, test cases, pytest, jest, junit, flutter test, coverage, tdd
tags_ar: اختبارات, تيست, اختبار وحدة
---

# Write tests

1. Use the project's own test framework, file layout and naming; copy the style of a nearby test.
2. List the behaviours to cover before writing: the normal case, the boundaries (empty, zero, one,
   maximum), invalid input, and the error paths.
3. One behaviour per test, named after what it proves. Arrange, act, assert, with no logic in the
   test itself.
4. Test real behaviour through the public interface. Use fakes only at the edges (network, clock,
   database) and never assert only that a mock was called.
5. Each test must fail if the code it covers were wrong; say which change would make each fail.
6. Give the command to run them.

If the code has a bug the tests reveal, say so; do not write a test that pins the wrong behaviour.
