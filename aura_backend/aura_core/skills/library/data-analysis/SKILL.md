---
name: Data analysis
name_ar: تحليل البيانات
description: Clean and analyse a CSV, spreadsheet or table to answer a question with numbers, and draw the right chart.
description_ar: تنظيف وتحليل ملف CSV أو شيت أو جدول للإجابة على سؤال بالأرقام، ورسم الشكل البياني المناسب.
group: code
agents: [coding_agent, engineer, orchestrator]
tags: data analysis, analyse data, analyze data, csv, excel, spreadsheet, sheet, chart, graph, pivot, statistics, trend, average
tags_ar: تحليل بيانات, إكسل, شيت, رسم بياني, إحصائيات, متوسط
---

# Data analysis

1. Restate the question the data should answer and the unit of each row.
2. Look before you compute: column types, missing values, duplicates, outliers and odd values.
   Say what you cleaned and how many rows you dropped or changed, and why.
3. Answer with the simplest method that fits (counts, sums, averages, medians, growth rates,
   group comparisons). Give the numbers with units and the period they cover.
4. Choose one chart that answers the question: a line for change over time, bars for comparing
   groups, a scatter for two measures. Label the axes and units.
5. End with what the numbers show, what they do not show (correlation is not cause), and one
   useful next question.

Never invent data or fill gaps silently. If the file is too large to read whole, say which part
you used.
