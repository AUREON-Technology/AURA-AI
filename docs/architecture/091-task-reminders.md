# ADR-091 — Task reminders: the server keeps the time and sends the alert

**Status:** Proposed 2026-12-30 (built, not seen on a real phone; the owner accepts) · **Reads with:** ADR-032 (the synced tables), ADR-060 (alerts carry no content), ADR-087 (agent schedules) · **Plan:** [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md), step 7

## Context

A task could have a day and a time, and nothing happened when it came. "Remind me at 9" in a chat saved a task and never
reminded anyone. Step 1 of the simpler app changed the words to say so; this is the reminder.

## Decisions

1. **The server sends it, not an alarm set on the phone.** A reminder made in a chat, on the website or on another phone
   reaches every phone that has alerts on, and it still arrives if the app is never opened. The cost is that a phone with no
   connection at that minute gets it when it is back.
2. **Four nullable columns on `tasks`** (migration 0073). `remind_at` and `repeat_rule` (`daily`, `weekly`, `monthly`) are
   the person's: a device pushes and pulls them like the due date. `reminded_at` and `next_remind_at` are the server's own
   marks: no payload can set them, no device receives them, and writing them is not a sync change, so marking a reminder can
   never win over an edit made offline.
3. **The gateway looks every 30 seconds** (`aura_core/notifications/task_reminders.py`), like the agent schedules, because
   it is the process that holds the key for alerts. Rows are taken with `FOR UPDATE SKIP LOCKED`, so any number of processes
   can look. `AURA_TASK_REMINDERS_ENABLED=false` turns it off.
4. **At most once.** A reminder is marked, then sent. A process that dies in between loses that one alert; it is never sent
   twice. One that could not be sent for 12 hours is dropped, because the task already shows as late.
5. **A repeat keeps the clock on the wall**, in the zone the person's app last reported (`X-Client-Timezone`, now also kept
   by the sync route). A month too short for the day uses its last one. The app and the server hold the rule separately and
   are checked against one list of cases (`aura_client/test/fixtures/task_repeat_cases.json`).
6. **A repeating task that is ticked moves to its next day** instead of ending. Until it is ticked its alert keeps coming on
   each of its days.
7. **The alert names no task** (ADR-060): "You have a reminder. Open Tasks to see it." The line in Notifications does, because
   the app finds the title on the device by the task's id.
8. **Quiet hours and the alerts switch hold it back** like every other alert. The line in Notifications is still written.
9. **The planner is told the person's date and time** when it is offered a tool that takes one. Without it, "tomorrow at 9"
   was a guess.

## Consequences

* An older app keeps working and shows no reminder. If it ticks a repeating task, that task ends.
* A task made while the phone is offline has its reminder once it has synced.
* Downgrading the migration deletes the reminders, so the destructive-downgrade guard applies.
* Reminders reach a phone only when alerts do: the server's switch for alerts must be on, and the person must have allowed
  them on that phone. The app asks when the first reminder is set.
