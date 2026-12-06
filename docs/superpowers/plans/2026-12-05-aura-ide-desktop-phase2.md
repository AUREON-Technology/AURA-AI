# AURA IDE desktop phase 2: plan

Spec: `../specs/2026-12-05-aura-ide-desktop-phase2-design.md`. One commit per step, tests green each.

1. hostd `output_blocks.dart` + `run` result `blocks`; tests (`dart test`, `dart analyze --fatal-infos`).
2. Client `RemoteControlClient`: heartbeat, idle timeout, project, session, events, commands; `LinkedPhone` status.
3. `RemoteSessionPublisher` + fake-client tests (no approve path, idle cadence, batching, cursor).
4. Project helpers: stable id, bounded file count; tests.
5. `RemoteSessionBridge` in the shell; command -> chat; Settings idle selector + idle row state; l10n en+ar.
6. Verify: `flutter analyze`, `flutter test`, `dart test`; push; draft PR (see session notes if GitHub access allows).
