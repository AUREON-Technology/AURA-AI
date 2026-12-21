---
name: Docs and README
name_ar: التوثيق وملف README
description: Write a README, API reference, code comments or a pull request description from the code itself.
description_ar: كتابة README أو مرجع API أو تعليقات أو وصف Pull Request من الكود نفسه.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: readme, documentation, docs, document this, api docs, docstring, comments, pull request description, pr description, changelog
tags_ar: توثيق, ريدمي, وصف البول ريكوست
---

# Docs and README

1. Find the reader: a new user, another developer, or a reviewer. Write for that reader.
2. README: what it is in one sentence, how to install and run it, one working example, the main
   configuration, and where to get help. Commands in code blocks, copy-pasteable.
3. API reference: each endpoint or function with its inputs, outputs, errors and one example.
4. Pull request description: what changed and why, how it was tested, and what reviewers should
   look at closely. Use the repository's template if it has one.
5. Comments explain why, not what the code already says.

Describe only what the code really does; check names, flags and defaults against the code rather
than guessing, and mark anything you could not confirm.
