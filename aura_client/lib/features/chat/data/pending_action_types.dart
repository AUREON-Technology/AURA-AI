/// The suggested-action types whose records the app has no screen for, so an approved one would be
/// saved where the person can never see, change or delete it.
///
/// Calendar, finance and health have had no screen since Life Hub was hidden (owner decision
/// 2026-11-17, `docs/plans/mobile-desktop-split_plan.md`). Their actions are no longer offered or
/// run here, and the server no longer proposes them (`AURA_PERSONAL_OS_HIDDEN_KINDS`). `add_task`
/// is not listed: the owner brought the Tasks screen back for this release (F-8, 2026-12-10). Data
/// already saved is untouched. To show a kind again, take its types out of this set and its kind
/// out of the server setting.
const Set<String> kActionTypesWithoutScreen = {
  'add_event',
  'add_expense',
  'add_income',
  'log_health',
};

/// Whether a suggested action of [type] may be offered and run (see [kActionTypesWithoutScreen]).
bool pendingActionHasScreen(dynamic type) => !kActionTypesWithoutScreen.contains(type?.toString());

/// [actions] without the ones whose type has no screen. Anything else is kept as it came, so an
/// unknown action is still reported as one when the person approves the card.
List<dynamic> actionsWithScreen(List<dynamic> actions) =>
    actions.where((a) => a is! Map || pendingActionHasScreen(a['type'])).toList();
