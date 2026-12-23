---
name: SQL helper
name_ar: مساعد SQL
description: Write, fix or explain an SQL query for the person's database, and check it for errors, slow parts and risky writes.
description_ar: كتابة أو تصليح أو شرح استعلام SQL لقاعدة البيانات، ومراجعته من الأخطاء والبطء والتعديلات الخطيرة.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: sql, query, select, join, postgres, mysql, sqlite, database query, index, group by, slow query
tags_ar: استعلام, قاعدة بيانات, داتابيز
---

# SQL helper

1. Find the database (PostgreSQL, MySQL, SQLite, SQL Server ...) and the tables and columns. Use
   the schema the person gave; if a name is a guess, say so.
2. Write the query clearly: one clause per line, explicit JOIN conditions, table aliases, and no
   SELECT * in code that others will run.
3. Explain what it returns in one or two sentences, then any non-obvious part.
4. Check it: NULL handling, duplicate rows from joins, time zones on dates, integer division, and
   whether an index would help a slow filter or join.
5. For UPDATE, DELETE, DROP or ALTER: show how many rows it would touch first (a SELECT with the
   same WHERE), wrap it in a transaction, and warn plainly before anything that cannot be undone.

Never run a write against a live database; the person decides and runs it.
