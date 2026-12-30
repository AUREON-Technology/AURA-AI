# Blind test: does AURA need its own Egyptian Arabic model?

Stage 1 of `docs/plans/own-egyptian-model_plan.md`. The team writes 300 questions the way Egyptians ask them. AURA's model today and three open models answer all of them. Two or three Egyptians choose the better answer without knowing which model wrote it, and the rules at the end say what to do next.

**Status: built, never run with a real model.** The tests (`aura_backend/tests/unit/test_blind_test_kit.py`) use stand-in answers. Nothing here is part of the live app. It needs Python 3.10 or newer and no other package.

| Who | Does | About |
|---|---|---|
| 2 or 3 Egyptians, not only developers | write the questions, and later score the answers | 25 hours of writing between them, then 7 to 10 hours of scoring each |
| One person who does not score | runs the commands below and keeps the key file | 1 hour |

## 1. Write the questions

Copy `questions.example.csv` to `questions.csv` and fill it in Excel or Google Sheets (save as **CSV UTF-8**). Four columns: `id`, `kind`, `question`, `author`. About 50 of each kind:

| Kind | What it is |
|---|---|
| `everyday` | advice for daily life |
| `writing` | write or fix a message, an email or a post |
| `explain` | explain an idea simply |
| `egypt` | facts about Egypt: places, papers, customs, food |
| `work` | work and study |
| `chat` | ordinary talk, jokes and feelings |

- Write from your own head, the way you would type it on your phone. **Never copy a question from a real person's chat.**
- No names of private people, phone numbers, emails or links.
- Each question has to make sense by itself, with no file, picture or news of the day.
- Keep the file private. The same questions are the locked exam for any training later, and this repository is public. Git ignores every `.csv` in this folder except the example.

```bash
python blind_test.py check questions.csv
```

It lists everything to fix: a wrong kind, a near copy, a phone number, too few authors.

## 2. Ask the models (this is the paid step)

This says the most it can cost and sends nothing:

```bash
python blind_test.py ask questions.csv
```

To send, use your own keys and a limit in dollars. It refuses to start when the worst case is over the limit, and stops when the limit is reached. At the prices of 2026-12-30 the worst case for 300 questions is under $5, and about $1.20 is likely.

```bash
export BLIND_TEST_GROQ_KEY=...
export BLIND_TEST_OPENROUTER_KEY=...
python blind_test.py ask questions.csv --max-usd 5
```

- Try it first with a file of 10 questions, `--count 10`, `--work trial` and `--max-usd 0.20`.
- Check the names and prices in `models.json` against the two sites on the day. OpenRouter is told never to go above the prices written there, and to use only companies that say they do not keep the text. If it finds none, it answers with an error and that answer costs nothing.
- Use keys made for this test and delete them afterwards. The kit never writes them down.
- If it stops halfway, run the same command again. It asks only for what is missing.

All four get the same words AURA itself sends for an Arabic reply (`system_prompt.txt`), with no memory, files or web search.

## 3. Score

```bash
python blind_test.py page mona omar
```

One page for each person, `work/scoring-mona.html`. It opens in any browser, works without internet and is in Arabic. Each person scores alone, 900 comparisons, stopping whenever they like. The last button downloads `scores-mona.json`, which they send back.

Keep `work/key.json` and `work/answers.jsonl` away from the scorers: they say which model wrote what.

## 4. The result

```bash
python blind_test.py result scores-mona.json scores-omar.json
```

It writes `work/result.md`, by rules set before the test:

| Result | When |
|---|---|
| **Switch** by settings | people prefer an open model in at least 57 of 100 clear choices |
| **Stop** | no model does that, and fewer than 20 of 100 of today's answers are marked wrong or unnatural |
| **Go on** to writing examples | anything else |

- A clear choice is one where more than half of the scorers chose the same answer. One question is one vote, however many people scored it.
- With few clear choices, 57 of 100 can be luck. The result counts as a win only when two equal models would do that well in at most 25 of 1,000 tests.
- "Both bad" counts against both answers.
- With one scorer, or a page that is not finished, it decides nothing.
