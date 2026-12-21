---
name: Explain code
name_ar: شرح الكود
description: Walk through what a file, function or snippet does, how data moves through it, and what to watch out for.
description_ar: شرح الملف أو الدالة أو الجزء ده بيعمل إيه، والبيانات بتمشي فيه إزاي، وإيه اللي محتاج تاخد بالك منه.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: explain code, what does this code do, how does this work, walk me through, understand this function, read this file
tags_ar: اشرح الكود, الكود ده بيعمل إيه, افهم الدالة
---

# Explain code

1. Start with one or two sentences on what the code is for, in plain words.
2. Walk through it in the order it runs, not line by line: the inputs, the main steps, the outputs
   and side effects (files, network, database, state it changes).
3. Explain any non-obvious part: a tricky condition, a pattern, a library call, a performance or
   concurrency concern.
4. Point out risks you notice: unhandled errors, edge cases, security issues, hidden coupling.
5. Match the person's level; define terms the first time.

When the code calls something you cannot see, say what it probably does and mark it as a guess.
