# A model of AURA's own for Egyptian Arabic

Owner request 2026-12-31 (Cairo): compare AURA's outside models with building its own, then plan the upgrade. The owner picked "Plan the mix", then "Build both drafts" (drafts 1 and 2 below). Nothing else here is approved.

## Owner's decisions (do not re-ask)

1. A mix: outside models keep coding, general chat and pictures. AURA gets one model of its own, for plain chats in Egyptian Arabic.
2. Drafts 1 and 2 are built now, as two draft pull requests. Merges are the owner's. Merging draft 1 deletes any training file made from rated chats that the server still holds.
3. Every payment, account and setting waits for its own yes. So do drafts 3 and 4.

Open, and only the owner's: who writes and scores the test, whether Fireworks may run the model (asked at draft 3), and whether private chats may ever reach it (after a lawyer's answer).

## The five stages

| Stage | Passes when | Way back |
|---|---|---|
| 1. Blind test: 300 questions written by the team, four models, two or three Egyptians choosing without seeing the names | Stop if fewer than 1 in 5 of today's answers sound unnatural or wrong and no model beats it. Switch by settings if an open model is preferred in at least 57 of 100 clear choices. Otherwise go on | Nothing in AURA changes |
| 2. Examples: 5,000 questions and answers, each corrected by a person | Every example names its author and licence, the checker finds no personal data, a second reader rejects fewer than 5 in 100 of a sample | The examples stay useful |
| 3. Training, up to five rounds | On 300 locked questions: preferred in at least 57 of 100 clear choices, loses at most 5 points on general questions, answers at least 95 of 100 Arabic questions in Arabic, no weaker on the safety cases | A failed round never reaches AURA |
| 4. Trial: test accounts, then half of the people, then everyone | Fails no more often than Groq, starts within 5 seconds, rated no lower | One switch back to Groq |
| 5. A server of its own | Only for about 1.4 million messages a month, a paying customer who needs it, or a lawyer's answer that chats may not leave Egypt | The private copy of the model moves |

## Draft 1: people's chats stay out of training

The live privacy page says "we do not use your content to train AI models". Opening the console's Learning page read every person's rated chats and wrote them to a training file, and a button exported it. No model was trained from one. The live server has no volume (read on Railway, 2026-12-31), so each deploy already empties the folder and a file could only date from the current deploy; a server that keeps its disk would keep them all.

| What | Where |
|---|---|
| Nothing reads chats across people: `list_for_curation` is gone, `rating_counts` returns three numbers | `learning/feedback.py`, `adapters/postgres_feedback.py` |
| Only an example that names its author and licence can be trained on; a rated chat is refused | `TeamExample`, `DatasetCurator` in `learning/curation.py` |
| A dataset says `"source": "team"` or it is never stored and never read | `learning/datasets.py` |
| The files left behind are deleted when the server starts | `FileDatasetStore.remove_rated_chat_files`, called in `Container.startup` |
| `GET /admin/learning/ratings` replaces the recommendation, approval request and dataset export routes | `api/admin.py` |
| The Learning page shows good and bad ratings of the last 30 days, and nothing else | `aura_admin/app/(console)/ai/learning/page.tsx` |

**What is deleted, and when.** Each time the server starts, in `AURA_LEARNING_DATASET_DIR` only: regular files named with 32 hex characters and `.jsonl` or `.meta.json`, whose metadata does not say `"source": "team"`. Files with any other name, other folders and links stay. The ratings and the chats in the database stay. A deletion cannot be undone; the log says how many files went, never what was in them. A copy that someone exported to their own computer is out of reach: delete those by hand.

**Not changed.** The older admin-only routes under `/api/v3/learning/` (`api/learning.py`) take records an administrator types in and can build a file from those. No screen calls them and AURA does not send chats to them, but they do not check for an author or a licence.

No migration. The approval gate of ADR-008 is unchanged. `LEARNING_FINETUNE_MIN_USERS` now counts authors, and its default falls from 5 to 2.

### Test it

1. Open the console, AI stack, Learning. Expected: "Ratings, last 30 days" with Good and Bad, and no button or table.
2. Rate an answer with five stars in the app and reload the page. Expected: Good goes up by one.
3. In Arabic, the same page reads right to left.
4. In the server's log after the deploy, look for "deleted training files made from rated chats". Expected: the line with a count if a file was there, no line if none was.

## Draft 2: the blind test kit

A new folder beside the old training kit, `deploy/finetune/aura-egy/`: it checks the questions, asks the models with the owner's own keys, makes the scoring page and works out the result by the rules of stage 1. Nothing in the live app. Its README is the guide.

## Drafts 3 and 4 (not approved)

Draft 3 lets AURA use its own model for a chosen group of people, with the 5-second rule and a daily limit, off when it lands (ADR-093, migration 0074). Draft 4 adds its card to the console and names the company that runs it on the privacy page.
