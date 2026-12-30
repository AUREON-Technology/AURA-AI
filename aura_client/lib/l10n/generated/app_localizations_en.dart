// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get chatArchive => 'Archive';

  @override
  String get chatUnarchive => 'Unarchive';

  @override
  String get chatConversationArchived => 'Chat archived';

  @override
  String chatArchivedHeader(int count) {
    return 'ARCHIVED ($count)';
  }

  @override
  String get chatConversationActions => 'Chat actions';

  @override
  String get chatRename => 'Rename';

  @override
  String get chatPin => 'Pin';

  @override
  String get chatUnpin => 'Unpin';

  @override
  String get chatPinnedHeader => 'PINNED';

  @override
  String get chatRenameTitle => 'Rename chat';

  @override
  String get chatRenameHint => 'Leave empty to name it after its first message';

  @override
  String get chatSearchConversations => 'Search chats';

  @override
  String get chatNoConversationMatches => 'No chats match your search';

  @override
  String get chatSourcesAndTools => 'Knowledge, memory and tools';

  @override
  String get chatRetryAnswer => 'Retry this answer';

  @override
  String get chatRetryOnlyLatestTurn =>
      'Later messages followed this one, so it can\'t be retried here. Send it again if you still need an answer.';

  @override
  String get chatImageCapabilityCheckFailed =>
      'Couldn\'t check whether images can be attached. Tap to try again.';

  @override
  String get memorySaveQueued =>
      'Saved on this device. AURA will remember it once it can reach the server.';

  @override
  String memorySaveRefused(String fact) {
    return 'The server didn\'t accept this memory: $fact';
  }

  @override
  String shareTruncatedOlder(int count, int omitted) {
    return 'Only the latest $count messages fit in a shared chat, so the $omitted older ones won\'t be included.';
  }

  @override
  String get greetingMorning => 'Good morning';

  @override
  String get greetingAfternoon => 'Good afternoon';

  @override
  String get greetingEvening => 'Good evening';

  @override
  String get captureBarHint => 'Ask AURA anything, or capture a task…';

  @override
  String get dueToday => 'Due today';

  @override
  String get viewAll => 'View all';

  @override
  String get nothingDueToday => 'Nothing due today';

  @override
  String get allCaughtUp => 'You\'re all caught up.';

  @override
  String get couldNotLoadDueToday => 'Couldn\'t load today\'s items';

  @override
  String get activeTasks => 'Active tasks';

  @override
  String get waterToday => 'Water today';

  @override
  String get spentThisPeriod => 'Spent this period';

  @override
  String get aiSystemStatus => 'AI system status';

  @override
  String get serverInference => 'AURA AI service';

  @override
  String get statusReady => 'Ready';

  @override
  String get statusUnavailable => 'Unavailable';

  @override
  String get localData => 'Local data';

  @override
  String get encryptedAesGcm => 'Encrypted (AES-256-GCM)';

  @override
  String get settingsTooltip => 'You';

  @override
  String get navToday => 'Today';

  @override
  String get navCopilot => 'Copilot';

  @override
  String get navLifeHub => 'Life Hub';

  @override
  String get navYou => 'You';

  @override
  String get lifeHubTitle => 'Life Hub';

  @override
  String get youTitle => 'You';

  @override
  String get knowledgeTitle => 'Knowledge';

  @override
  String get feedbackTitle => 'Feedback';

  @override
  String get appearanceTitle => 'Appearance';

  @override
  String get engineStatusTitle => 'Engine status';

  @override
  String get onboardingNext => 'Next';

  @override
  String get onboardingCopilotTitle => 'AURA is your copilot';

  @override
  String get onboardingCopilotBody =>
      'Talk to it. It remembers, searches your documents, and proposes actions — you confirm the writes.';

  @override
  String get onboardingPrivacyTitle => 'Where your requests are processed';

  @override
  String get onboardingPrivacyBody =>
      'Nothing is processed on this device. AURA works with more than one AI model, and other companies run them. To answer you, AURA sends them your message and what the answer needs, which can include your documents, memories and files. Once you agree in the app, the Engineer sends what it reads and runs to Claude, by Anthropic. The Privacy Policy says who receives what.';

  @override
  String get onboardingTourTitle => 'Everything in one menu';

  @override
  String get onboardingTourBody =>
      'The menu holds your chats, with a search on top, and Code, Tasks and Library. The bell shows what needs you. Tap your name for your account and settings.';

  @override
  String get onboardingSkip => 'Skip';

  @override
  String get onboardingGetStarted => 'Get started';

  @override
  String get notificationsTooltip => 'Notifications';

  @override
  String unreadNotifications(int count) {
    return '$count unread notifications';
  }

  @override
  String get settingsSectionAccount => 'Account';

  @override
  String get settingsSectionDesktop => 'Desktop';

  @override
  String get settingsSectionYourAura => 'Your AURA';

  @override
  String get settingsSectionEngineer => 'Engineer';

  @override
  String get settingsSectionAbout => 'About';

  @override
  String get settingsProfileTitle => 'Profile';

  @override
  String get settingsProfileSubtitle => 'Signed-in account and security';

  @override
  String get settingsAppearanceSubtitle => 'System, light, or dark';

  @override
  String get serverEnvironmentTitle => 'Server environment';

  @override
  String get settingsServerEnvironmentSubtitle =>
      'Production or development backend';

  @override
  String devicesPairedOn(String date) {
    return 'since $date';
  }

  @override
  String get settingsEngineerTitle => 'Engineer';

  @override
  String get settingsGithubTitle => 'GitHub Connection';

  @override
  String get settingsGithubSubtitle => 'Connect your own GitHub account';

  @override
  String get settingsAutomationsTitle => 'Automations';

  @override
  String get settingsAutomationsSubtitle => 'Gmail, GitHub, and Drive helpers';

  @override
  String get settingsDesktopIdeTitle => 'Desktop IDE';

  @override
  String get settingsDesktopIdeOn => 'AURA opens the IDE shell on this machine';

  @override
  String get settingsDesktopIdeOff =>
      'AURA opens the regular Home screen on this machine';

  @override
  String get settingsAboutTitle => 'Where AURA runs';

  @override
  String get settingsAboutBody =>
      'Requests are handled by AURA’s servers, never on this device. AURA works with more than one AI model, and other companies run them. They receive what an answer needs: your message and, when the answer uses them, your documents, memories, files and tool results. Once you agree in the app, the Engineer sends what it reads and runs to Claude, by Anthropic. The Privacy Policy says who receives what.';

  @override
  String get themeSystem => 'System';

  @override
  String get themeLight => 'Light';

  @override
  String get themeDark => 'Dark';

  @override
  String get themeSystemSubtitle => 'Match the device setting';

  @override
  String get themeLightSubtitle => 'Always light';

  @override
  String get themeDarkSubtitle => 'Always dark';

  @override
  String get serverSwitchedSignInAgain => 'Sign in again to continue.';

  @override
  String get serverCurrent => 'Current server';

  @override
  String get serverReachable => 'Reachable';

  @override
  String get serverUnreachable => 'Unreachable';

  @override
  String get serverChecking => 'Checking…';

  @override
  String get serverReachabilityError => 'Could not check reachability';

  @override
  String get deleteAccountTitle => 'Delete account';

  @override
  String get deleteAccountSubtitle =>
      'Permanently erase your account and its data';

  @override
  String get deleteAccountConfirmTitle => 'Delete your account?';

  @override
  String get deleteAccountConfirmBody =>
      'This permanently erases your AURA account from the server: memories, documents, tasks and other synced records, conversations, and every signed-in device. It cannot be undone. AURA then signs you out and clears its data from this device. To leave without deleting anything, sign out instead.';

  @override
  String get deleteAccountConfirm => 'Delete';

  @override
  String get deleteAccountDone => 'Your account has been deleted.';

  @override
  String get deleteAccountPartial =>
      'Your sessions were ended, but part of your account could not be erased yet. Sign in and choose Delete account again to finish.';

  @override
  String get deleteAccountFailed => 'Your account was not deleted.';

  @override
  String get serverSwitchConfirmTitle => 'Switch server?';

  @override
  String get serverSwitchConfirmBody =>
      'Your account and data live on the server you are leaving. AURA uploads unsynced changes there first when it can, signs you out, and clears its data from this device. Sign in again on the new server.';

  @override
  String get serverSwitchConfirm => 'Switch';

  @override
  String get serverSwitchExplainer =>
      'Switching servers clears your session on this device. Sign in again after changing environments.';

  @override
  String get appName => 'AURA AI';

  @override
  String get appNameIde => 'AURA AI IDE';

  @override
  String get cancel => 'Cancel';

  @override
  String get signOut => 'Sign out';

  @override
  String get signOutConfirmTitle => 'Sign out?';

  @override
  String get signOutConfirmBody =>
      'AURA uploads unsynced changes first when it can reach the server, then clears its data from this device. Changes it cannot upload are lost.';

  @override
  String get loginBiometricReason => 'Confirm it\'s you to open AURA';

  @override
  String get loginTagline => 'Personal AI Operating System';

  @override
  String get loginWelcomeBack => 'Welcome back';

  @override
  String get loginSubtitle =>
      'Sign in to sync your schedules, studies, workspace, and agents.';

  @override
  String get loginSessionExpired =>
      'Your session expired. Sign in again to pick up where you left off — everything on this device is still here.';

  @override
  String get loginSessionEndedPlanRequired =>
      'You\'ve been signed out: your plan no longer includes the Engineer on your computer. Upgrade to Pro or Team, then sign in again — everything on this device is still here.';

  @override
  String get loginSignOutWipeFailed =>
      'You\'re signed out, but this device could not erase its saved data. It will be removed the next time you sign in.';

  @override
  String get loginGoogle => 'Sign in with Google';

  @override
  String get loginGoogleBrowser => 'Sign in with Google (browser)';

  @override
  String get loginUnlockBiometrics => 'Unlock AURA';

  @override
  String get loginShowDeveloperPanel => 'Developer / offline access';

  @override
  String get loginHideDeveloperPanel => 'Hide developer panel';

  @override
  String get loginDeveloperName => 'Developer name';

  @override
  String get loginDeveloperNameHint => 'Enter name';

  @override
  String get loginDeveloperEmail => 'Developer email';

  @override
  String get loginDeveloperEmailHint => 'Enter email';

  @override
  String get loginDeveloperAccess => 'Access developer environment';

  @override
  String get profileTitle => 'Profile and security';

  @override
  String get profileNotSignedIn => 'Not signed in';

  @override
  String get add => 'Add';

  @override
  String get close => 'Close';

  @override
  String get retry => 'Retry';

  @override
  String get failureTryingAgain => 'Trying again by itself…';

  @override
  String get moreOptions => 'More';

  @override
  String get chatLoadEarlier => 'Load earlier messages';

  @override
  String get chatToggleKnowledge => 'Knowledge';

  @override
  String get chatToggleMemory => 'Memory';

  @override
  String get chatToggleTools => 'Tools';

  @override
  String chatComposerWaiting(String persona) {
    return 'Waiting for $persona...';
  }

  @override
  String chatComposerHintShort(String persona) {
    return 'Ask $persona...';
  }

  @override
  String chatComposerHint(String persona) {
    return 'Ask $persona anything...';
  }

  @override
  String get chatStopGenerating => 'Stop generating';

  @override
  String get chatSend => 'Send';

  @override
  String get chatLiveVoice => 'Live voice';

  @override
  String get chatImageLimitReached => 'Image limit reached';

  @override
  String get chatAttachImage => 'Attach image';

  @override
  String chatAttachedImageLabel(int index, int count, String name) {
    return 'Attached image $index of $count: $name';
  }

  @override
  String chatRemoveImage(int index) {
    return 'Remove image $index';
  }

  @override
  String chatSentImageLabel(int index, int count, String name) {
    return 'Sent image $index of $count: $name. Open preview';
  }

  @override
  String get chatClosePreview => 'Close preview';

  @override
  String get chatNewSession => 'New Session';

  @override
  String get chatSessionsHeader => 'CHAT SESSIONS';

  @override
  String get chatDefaultSession => 'Default Workspace';

  @override
  String chatSessionLabel(String id) {
    return 'Session $id';
  }

  @override
  String get chatDeleteConversation => 'Delete conversation';

  @override
  String get chatConversationDeleted => 'Conversation deleted';

  @override
  String get chatNoReplyTitle => 'No reply this turn';

  @override
  String get chatNoReplyBody =>
      'AURA finished without an answer. Retry to send your last message again.';

  @override
  String get chatEmptyTitle => 'What can I help with?';

  @override
  String get chatRateAnswer => 'Rate this answer';

  @override
  String chatRatingStar(int value, int max) {
    return '$value of $max';
  }

  @override
  String get chatFeedbackCorrection => 'Optional correction';

  @override
  String get chatFeedbackSend => 'Send feedback';

  @override
  String get chatFeedbackSent => 'Thanks — feedback sent.';

  @override
  String get memoryBankTitle => 'User Memory Bank';

  @override
  String get memoryBankExplainer =>
      'These are facts and preferences AURA has learned about you. They are injected as system prompts to personalize reasoning.';

  @override
  String get memoryBankAddHint => 'Add a custom fact manually...';

  @override
  String get memoryBankEmpty =>
      'No memories stored yet. AURA extracts them automatically from conversations, or you can add one above.';

  @override
  String get memoryBankDelete => 'Delete memory';

  @override
  String get chatCloudUnavailableTitle => 'Cloud AI is currently unavailable';

  @override
  String get chatCloudUnavailableBody =>
      'AURA could not connect to the cloud assistant. You can retry or report this issue.';

  @override
  String get chatLimitTitle => 'AURA is at its limit for now';

  @override
  String chatLimitBody(String time) {
    return 'Too many requests reached the AI service. Your message is saved, and you can try again at $time.';
  }

  @override
  String chatLimitBodyOn(String day, String time) {
    return 'Too many requests reached the AI service. Your message is saved, and you can try again on $day at $time.';
  }

  @override
  String get chatLimitBodyReady =>
      'Too many requests reached the AI service. Your message is saved, and you can try again now.';

  @override
  String chatLimitTryAgainAt(String time) {
    return 'Try again at $time';
  }

  @override
  String get chatSmallBackupAnswering =>
      'AURA\'s small backup model is answering. It can take a minute or two, and it can\'t look things up online.';

  @override
  String get chatReportIssue => 'Report Issue';

  @override
  String get pendingActionsTitle => 'AURA Proposes Actions';

  @override
  String get pendingActionsReject => 'Reject';

  @override
  String get pendingActionsApprove => 'Approve Actions';

  @override
  String get pendingActionsAllSucceeded =>
      'Proposed actions successfully executed!';

  @override
  String pendingActionsAllFailed(String labels) {
    return 'All actions failed: $labels';
  }

  @override
  String pendingActionsSomeFailed(int count, String labels) {
    return '$count action(s) failed: $labels';
  }

  @override
  String get voiceMicPermission =>
      'Microphone permission is needed to record a voice note.';

  @override
  String get voiceRecordingUnavailable =>
      'Voice recording is not available on this device.';

  @override
  String get voiceTranscribeFailed => 'Could not transcribe that voice note.';

  @override
  String get voiceReadFailed => 'Could not read that recording.';

  @override
  String get voiceStopRecording => 'Stop recording';

  @override
  String get voiceRecordNote => 'Record a voice note';

  @override
  String get voiceStopPlayback => 'Stop';

  @override
  String get voiceListen => 'Listen to this reply';

  @override
  String get engineerTaskHistory => 'Engineer Task History';

  @override
  String get sandboxNoChanges => '(no changes)';

  @override
  String get stateToneError => 'Error';

  @override
  String get stateToneWarning => 'Warning';

  @override
  String get stateToneOffline => 'Offline';

  @override
  String get commandPaletteLabel => 'Command palette';

  @override
  String get commandPaletteHint => 'Type a command...';

  @override
  String get commandPaletteNoMatchesTitle => 'No matching commands';

  @override
  String commandPaletteNoMatchesBody(String query) {
    return 'Nothing here matches \"$query\". Try a shorter word, or clear the search to see everything.';
  }

  @override
  String get commandPaletteClearSearch => 'Clear search';

  @override
  String get refresh => 'Refresh';

  @override
  String get changeDate => 'Change date';

  @override
  String get clearDueDate => 'Clear due date';

  @override
  String get taskMarkDone => 'Mark as done';

  @override
  String get taskMarkNotDone => 'Mark as not done';

  @override
  String get hostdBrowseExecutable => 'Browse for the daemon executable';

  @override
  String get hostdSaveExecutable => 'Save executable path';

  @override
  String hostdPairedToOtherServer(String appBackendUrl) {
    return 'This app is signed in to $appBackendUrl. Pair again to move file access there.';
  }

  @override
  String get liveVoiceEnd => 'End live voice';

  @override
  String get voiceLanguageLabel => 'Voice language';

  @override
  String get voiceLiveArabicUnavailable =>
      'Arabic live voice isn\'t available on this server yet, so this session continues in English.';

  @override
  String get eventChangeStart => 'Change start time';

  @override
  String get eventChangeEnd => 'Change end time';

  @override
  String get eventAdd => 'Add event';

  @override
  String get eventDelete => 'Delete event';

  @override
  String get calendarPreviousMonth => 'Previous month';

  @override
  String get calendarNextMonth => 'Next month';

  @override
  String get githubImportSubtask => 'Import as coding task';

  @override
  String get chatActivePersonaHeader => 'ACTIVE PERSONA';

  @override
  String get chatRoutingHeader => 'AI ROUTING';

  @override
  String get chatAiEngine => 'AI engine';

  @override
  String get chatIssueRecorded => 'Issue recorded in local telemetry.';

  @override
  String chatPersonaFallback(String resolved, String requested) {
    return 'This request was handled by $resolved, not $requested -- your account may not have access to $requested.';
  }

  @override
  String get chatAwaitingConfirmation =>
      'Confirm the action below to continue.';

  @override
  String get personaPickerTitle => 'Choose a persona';

  @override
  String get loginDeveloperTip =>
      'Tip: Google Sign-In failed. To test locally without registering SHA-1 fingerprints in the Google Console, use the \"Access Developer Environment\" bypass option above.';

  @override
  String planIncompleteHeadline(int total, int gaps) {
    String _temp0 = intl.Intl.pluralLogic(
      gaps,
      locale: localeName,
      other: 'AURA planned $total steps and $gaps did not complete.',
      one: 'AURA planned $total steps and one did not complete.',
    );
    return '$_temp0';
  }

  @override
  String get planIncompleteAnnouncement =>
      'This answer was given without them.';

  @override
  String planStepWithStatus(String step, String status) {
    return '$step — $status';
  }

  @override
  String get languageSectionTitle => 'Language';

  @override
  String get languageSystem => 'System';

  @override
  String get languageSystemSubtitle => 'Use your device\'s language';

  @override
  String get deviceUnverifiedBanner =>
      'AURA can\'t verify this phone yet, so new chats, sync and alerts are off.';

  @override
  String get deviceUnverifiedTryAgain => 'Try again';

  @override
  String get deviceUnverifiedChecking => 'Checking…';

  @override
  String get failureDeviceUnverifiedTitle =>
      'AURA can\'t verify this phone yet';

  @override
  String get failureDeviceUnverifiedMessage =>
      'This will work once AURA can verify this phone. Signing out won\'t fix it, and changes that haven\'t synced would be lost.';

  @override
  String get accountDetailsWaitTitle => 'Your details can\'t load yet';

  @override
  String get accountDetailsWaitBody =>
      'They\'ll show once AURA can verify this phone. Signing out won\'t fix it, and changes that haven\'t synced would be lost.';

  @override
  String get commonSave => 'Save';

  @override
  String get commonDelete => 'Delete';

  @override
  String get commonEdit => 'Edit';

  @override
  String get commonAdd => 'Add';

  @override
  String get commonOk => 'OK';

  @override
  String get commonConfirm => 'Confirm';

  @override
  String get commonUndo => 'Undo';

  @override
  String get commonBack => 'Back';

  @override
  String get commonNext => 'Next';

  @override
  String get commonDone => 'Done';

  @override
  String get commonCopy => 'Copy';

  @override
  String get commonCopied => 'Copied';

  @override
  String get commonRefresh => 'Refresh';

  @override
  String get commonSearch => 'Search';

  @override
  String get commonLoading => 'Loading…';

  @override
  String get commonSomethingWentWrong => 'Something went wrong';

  @override
  String get commonNone => 'None';

  @override
  String get commonYes => 'Yes';

  @override
  String get commonNo => 'No';

  @override
  String get healthPageTitle => 'Health Monitor';

  @override
  String get healthPageSubtitle =>
      'Track fitness parameters, log water, sleep, and review logs';

  @override
  String get healthDailyGoalsTitle => 'Daily Goals Progress';

  @override
  String healthWeightBadge(String weight) {
    return 'Weight: $weight kg';
  }

  @override
  String get healthWaterIntake => 'Water Intake';

  @override
  String get healthUnitMl => 'ml';

  @override
  String get healthSleepDuration => 'Sleep Duration';

  @override
  String get healthUnitMins => 'mins';

  @override
  String healthSleepHoursProgress(String hours) {
    return '$hours / 8.0 hrs';
  }

  @override
  String get healthExerciseDuration => 'Exercise Duration';

  @override
  String get healthCaloriesConsumed => 'Calories Consumed';

  @override
  String get healthUnitKcal => 'kcal';

  @override
  String get healthQuickLoggerTitle => 'Quick Logger Panel';

  @override
  String get healthAddWater250 => '+250ml Water';

  @override
  String get healthAddWater500 => '+500ml Water';

  @override
  String get healthLogSleepTitle => 'Log Sleep Duration';

  @override
  String get healthSleepMinutesLabel => 'Sleep Minutes';

  @override
  String get healthSleepMinutesHint => 'e.g. 480 for 8 hours';

  @override
  String get healthLogSleep => 'Log Sleep';

  @override
  String get healthLogExerciseTitle => 'Log Exercise Duration';

  @override
  String get healthExerciseMinutesLabel => 'Exercise Minutes';

  @override
  String healthExampleHint(String example) {
    return 'e.g. $example';
  }

  @override
  String get healthLogExercise => 'Log Exercise';

  @override
  String get healthLogCaloriesTitle => 'Log Calories';

  @override
  String get healthKcalConsumedLabel => 'Kcal Consumed';

  @override
  String get healthLogCalories => 'Log Calories';

  @override
  String get healthLogWeightTitle => 'Log Current Weight';

  @override
  String get healthWeightKgLabel => 'Weight (kg)';

  @override
  String get healthLogWeight => 'Log Weight';

  @override
  String get healthWeeklyTrendsTitle => 'Weekly Health Trends';

  @override
  String get healthWeeklyTrendsEmpty => 'Log metrics to populate weekly graphs';

  @override
  String get healthWaterChartTitle => 'Water Intake (ml)';

  @override
  String get healthWeightChartTitle => 'Weight Trends (kg)';

  @override
  String get healthWeightChartEmpty => 'Log weight to display trend line';

  @override
  String get knowledgeFileReadFailed => 'Could not read that file.';

  @override
  String get knowledgeAddDocument => 'Add a document';

  @override
  String get knowledgeTitleLabel => 'Title';

  @override
  String get knowledgeContentLabel => 'Content';

  @override
  String get knowledgeTitleContentRequired => 'Title and content are required.';

  @override
  String get knowledgeUploading => 'Uploading…';

  @override
  String get knowledgeUploadPdfInstead => 'Upload a PDF instead';

  @override
  String get knowledgeSearchLabel => 'Look up a passage';

  @override
  String knowledgeSearchFailed(String reason) {
    return 'Search didn\'t run: $reason';
  }

  @override
  String get knowledgeSearchUnreachable =>
      'Search didn\'t run: AURA\'s server couldn\'t be reached. Check your connection and try again.';

  @override
  String get notificationsServerUnreachable =>
      'Couldn\'t reach the server, so only this device\'s notifications are shown.';

  @override
  String get knowledgeSearchEmpty =>
      'Searched your library — nothing relevant turned up.';

  @override
  String get knowledgeCagTitle => 'Always in context (CAG)';

  @override
  String knowledgeCagBudget(int tokens, int budget) {
    return 'Budget $tokens / $budget tokens';
  }

  @override
  String get knowledgeCagNothingPinned => 'nothing pinned yet';

  @override
  String get knowledgeCagHandbook => 'handbook';

  @override
  String get knowledgeCagYours => 'yours';

  @override
  String knowledgeCagDocTokens(String tokens) {
    return '$tokens tok';
  }

  @override
  String get knowledgeLibrary => 'Library';

  @override
  String get knowledgeLoadFailed => 'Could not load documents';

  @override
  String get knowledgeEmptyTitle => 'No documents yet';

  @override
  String get knowledgeEmptyMessage =>
      'Save a title and some text to build your library.';

  @override
  String get knowledgeAlwaysInContext => 'Always in context';

  @override
  String get knowledgeUnpinTooltip => 'Remove from always-in-context';

  @override
  String get knowledgePinTooltip => 'Keep always in context';

  @override
  String get knowledgeAddFailed => 'Could not add this document.';

  @override
  String knowledgePassagesHeldBack(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count passages were held back.',
      one: '1 passage was held back.',
    );
    return '$_temp0';
  }

  @override
  String get knowledgeSaved => 'Saved.';

  @override
  String get knowledgeNotSearchableYet =>
      'Search can\'t find it yet: knowledge search is being updated, and this will show up once that finishes.';

  @override
  String get knowledgePdfUploadFailed => 'Could not upload this PDF.';

  @override
  String get knowledgeUploaded => 'Uploaded.';

  @override
  String get goalsWelcomeBack => 'Welcome back,';

  @override
  String get goalsDefaultUserName => 'Aura User';

  @override
  String get goalsPageTitle => 'Goals';

  @override
  String get goalsPageSubtitle => 'Track your aspirations and progress';

  @override
  String get goalsNewGoal => 'New Goal';

  @override
  String get goalsEmptyTitle => 'No goals yet';

  @override
  String get goalsEmptyMessage => 'Create your first goal to get started';

  @override
  String get goalsCreateGoalTitle => 'Create Goal';

  @override
  String get goalsTitleRequiredLabel => 'Title *';

  @override
  String get goalsDescriptionLabel => 'Description';

  @override
  String get goalsStatusLabel => 'Status';

  @override
  String get goalsPriorityLabel => 'Priority';

  @override
  String get goalsSetTargetDate => 'Set target date (optional)';

  @override
  String goalsTargetDate(String date) {
    return 'Target: $date';
  }

  @override
  String goalsProgressPercent(int percent) {
    return 'Progress: $percent%';
  }

  @override
  String get goalsCreate => 'Create';

  @override
  String get goalsStatusActive => 'active';

  @override
  String get goalsStatusAchieved => 'achieved';

  @override
  String get goalsStatusAbandoned => 'abandoned';

  @override
  String get goalsPriorityLow => 'low';

  @override
  String get goalsPriorityMedium => 'medium';

  @override
  String get goalsPriorityHigh => 'high';

  @override
  String get tasksWelcomeBack => 'Welcome back,';

  @override
  String get tasksDefaultUserName => 'Aura User';

  @override
  String get tasksPageTitle => 'Task Workspace';

  @override
  String get tasksPageSubtitle => 'Prioritize and manage your goals';

  @override
  String get tasksViewSyncLogs => 'View Sync Logs';

  @override
  String get tasksSyncing => 'Syncing...';

  @override
  String get tasksSyncFailed => 'Tasks sync encountered errors.';

  @override
  String get tasksSyncSucceeded => 'Google Tasks sync completed successfully!';

  @override
  String get tasksSyncButton => 'Sync Tasks';

  @override
  String get tasksAddTask => 'Add Task';

  @override
  String get tasksAddNewTaskTitle => 'Add New Task';

  @override
  String get tasksTitleLabel => 'Task Title';

  @override
  String get tasksTitleHint => 'What needs to be done?';

  @override
  String get tasksTitleRequired => 'Please enter a title';

  @override
  String get tasksDescriptionLabel => 'Description';

  @override
  String get tasksDescriptionHint => 'Add details (optional)';

  @override
  String get tasksCategoryLabel => 'Category';

  @override
  String get tasksPriorityLabel => 'Priority';

  @override
  String get tasksNoDueDate => 'No Due Date Selected';

  @override
  String get tasksSaveTask => 'Save Task';

  @override
  String get tasksCategoryAll => 'All';

  @override
  String get tasksCategoryPersonal => 'Personal';

  @override
  String get tasksCategoryAcademic => 'Academic';

  @override
  String get tasksCategoryClient => 'Client';

  @override
  String get tasksCategoryProject => 'Project';

  @override
  String get tasksPriorityLow => 'Low';

  @override
  String get tasksPriorityMedium => 'Medium';

  @override
  String get tasksPriorityHigh => 'High';

  @override
  String get tasksEmptyTitle => 'All caught up!';

  @override
  String get tasksEmptyMessage =>
      'Enjoy your day or create a new task to stay organized.';

  @override
  String get tasksSyncLogTitle => 'Tasks Sync Activity Log';

  @override
  String get tasksSyncLogEmpty => 'No logs recorded yet. Press sync to begin.';

  @override
  String get tasksDeleteTask => 'Delete task';

  @override
  String get tasksTaskDeleted => 'Task deleted';

  @override
  String get calendarSyncFailed => 'Calendar sync encountered errors.';

  @override
  String get calendarSyncSucceeded =>
      'Google Calendar sync completed successfully!';

  @override
  String get calendarPageTitle => 'Calendar';

  @override
  String get calendarPageSubtitle =>
      'Manage local schedules and sync with Google';

  @override
  String get calendarViewSyncLogs => 'View Sync Logs';

  @override
  String get calendarSyncing => 'Syncing...';

  @override
  String get calendarSyncButton => 'Sync Calendar';

  @override
  String get calendarSyncLogTitle => 'Sync Activity Log';

  @override
  String get calendarSyncLogEmpty =>
      'No logs recorded yet. Press sync to begin.';

  @override
  String get calendarCreateEventTitle => 'Create Calendar Event';

  @override
  String get calendarEventTitleLabel => 'Event Title';

  @override
  String get calendarEventTitleHint => 'e.g. Team Standup';

  @override
  String get calendarEventDescriptionLabel => 'Description (Optional)';

  @override
  String get calendarEventDescriptionHint => 'Enter event details';

  @override
  String get calendarStartTime => 'Start Time';

  @override
  String get calendarEndTime => 'End Time';

  @override
  String get calendarEventCreated => 'Event created successfully!';

  @override
  String get calendarCreate => 'Create';

  @override
  String get calendarNoEvents => 'No events scheduled for today';

  @override
  String get calendarCloudSynced => 'Cloud Synced';

  @override
  String get calendarDeleteEventTitle => 'Delete Event';

  @override
  String calendarDeleteEventConfirm(String title) {
    return 'Are you sure you want to delete \'$title\'?';
  }

  @override
  String get calendarEventDeleted => 'Event deleted successfully.';

  @override
  String get hostPanelTitle => 'File access';

  @override
  String get hostFullSettings => 'Full Settings';

  @override
  String hostStatusError(String error) {
    return 'Error: $error';
  }

  @override
  String get hostStatusGaveUp => 'Stopped after repeated crashes';

  @override
  String hostStatusRestarting(int seconds) {
    return 'Crashed, restarting in ${seconds}s...';
  }

  @override
  String get hostStatusNotRunning => 'File access is off';

  @override
  String get hostStatusRunningNotPaired => 'On, not paired';

  @override
  String get hostStatusRunningOtherServer => 'On, paired to a different server';

  @override
  String get hostStatusRunningPaired => 'On';

  @override
  String get hostStatusReconnecting => 'On, reconnecting...';

  @override
  String get hostStatusPairedUpdateDaemon =>
      'On, but too old to say whether it is connected. Update AURA.';

  @override
  String hostBackendLabel(String url) {
    return 'Backend: $url';
  }

  @override
  String hostOrphanedCommandsNotice(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          '$count commands from a dropped connection are still running on this computer. Their output will not reach the Engineer.',
      one:
          'A command from a dropped connection is still running on this computer. Its output will not reach the Engineer.',
    );
    return '$_temp0';
  }

  @override
  String get hostStopOrphanedCommands => 'Stop them';

  @override
  String hostOrphanedCommandsStopped(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Stopped $count commands.',
      one: 'Stopped 1 command.',
      zero: 'No commands were still running.',
    );
    return '$_temp0';
  }

  @override
  String hostOtherServerNotice(String url) {
    return 'This app is signed in to $url. Pair again to move file access there.';
  }

  @override
  String get hostStarting => 'Starting...';

  @override
  String get hostStartNow => 'Start now';

  @override
  String get hostRequiredNotRunning =>
      'File access is off. Start it so AURA can reach this folder.';

  @override
  String get hostRequiredNotPaired =>
      'File access is on but isn\'t linked to your account. Pair it to continue.';

  @override
  String get agentHostNotRunning =>
      'File access is off. AURA can\'t read or change files until you start it.';

  @override
  String get agentHostNotPaired =>
      'File access isn\'t linked to your account. AURA can\'t read or change files until you pair it.';

  @override
  String get hostStart => 'Start';

  @override
  String get hostCancelRestart => 'Cancel restart';

  @override
  String get hostStop => 'Stop';

  @override
  String get hostPairing => 'Pairing...';

  @override
  String get hostRepair => 'Re-pair';

  @override
  String get hostPair => 'Pair';

  @override
  String get hostGrantedRoots => 'Shared folders';

  @override
  String get hostTrusted => 'Trusted';

  @override
  String get hostSetExecutableFirst =>
      'This AURA came without its file access program. Choose one in Full Settings first.';

  @override
  String hostCouldNotStart(String error) {
    return 'Could not start file access: $error';
  }

  @override
  String hostCouldNotStop(String error) {
    return 'Could not stop file access: $error';
  }

  @override
  String get hostPairDialogTitle => 'Pair this device';

  @override
  String get hostPairApproving =>
      'Approving with your signed-in AURA session...';

  @override
  String get hostPairWaiting => 'Waiting for approval...';

  @override
  String get hostPairSignInFirst =>
      'Sign in to AURA first -- pairing needs a valid session to approve with.';

  @override
  String get hostPaired => 'Paired.';

  @override
  String hostPairingFailed(String reason) {
    return 'Pairing failed: $reason';
  }

  @override
  String get hostPairingExpired => 'Pairing code expired.';

  @override
  String hostCouldNotStartPairing(String error) {
    return 'Could not start pairing: $error';
  }

  @override
  String get debugOpenWorkspace => 'Open a workspace to use the Debug Console.';

  @override
  String get debugScriptHint => 'script.py (relative to workspace root)';

  @override
  String get debugStart => 'Start';

  @override
  String get debugContinue => 'Continue';

  @override
  String get debugStepOver => 'Step Over';

  @override
  String get debugStepInto => 'Step Into';

  @override
  String get debugStepOut => 'Step Out';

  @override
  String get debugStop => 'Stop';

  @override
  String get debugStatusIdle => 'Idle';

  @override
  String get debugStatusStarting => 'Starting...';

  @override
  String debugStatusRunningPid(int pid) {
    return 'Running (pid $pid)';
  }

  @override
  String get debugStatusRunning => 'Running';

  @override
  String get debugStatusPaused => 'Paused';

  @override
  String get debugStatusStopped => 'Stopped';

  @override
  String get debugBreakpointsLabel => 'Breakpoints:';

  @override
  String get debugLineHint => 'line #';

  @override
  String get debugCallStack => 'CALL STACK';

  @override
  String get debugVariables => 'VARIABLES';

  @override
  String get controlCenterDiscardTitle => 'Discard this task?';

  @override
  String controlCenterDiscardBody(String branch, String path) {
    return 'This permanently deletes the \"$branch\" branch and its worktree at $path. Any unmerged work in it is lost. This cannot be undone.';
  }

  @override
  String get controlCenterDiscard => 'Discard';

  @override
  String get controlCenterMergedTitle => 'Merged';

  @override
  String controlCenterMergedBody(String branch) {
    return '\"$branch\" was merged locally. Discard its now-merged worktree?';
  }

  @override
  String get controlCenterKeepIt => 'Keep it';

  @override
  String get controlCenterTitle => 'Agent tasks';

  @override
  String get controlCenterEmpty =>
      'No Engineer tasks to review yet. Each Engineer chat works in its own copy of the folder, on a branch named aura/task-…, and shows up here for you to review and merge.';

  @override
  String get controlCenterNoChanges => '(no changes)';

  @override
  String controlCenterDiffStatError(String message) {
    return 'error: $message';
  }

  @override
  String get controlCenterBaseBranchUnknown =>
      'Could not determine the base branch to diff against.';

  @override
  String get controlCenterMergeConflict =>
      'Merge conflict -- resolve in the main worktree, then commit there directly.';

  @override
  String get controlCenterHideDiff => 'Hide diff';

  @override
  String get controlCenterViewDiff => 'View diff';

  @override
  String get controlCenterSquashMerge => 'Squash merge';

  @override
  String get controlCenterWorking => 'Working...';

  @override
  String get controlCenterMerge => 'Merge';

  @override
  String get terminalOpenWorkspace => 'Open a workspace to use the terminal.';

  @override
  String get terminalGrantWorkspace =>
      'Share this folder with AURA to use the terminal.';

  @override
  String get terminalUntrusted =>
      'This folder isn\'t trusted. Trust it in the file access settings to use the terminal.';

  @override
  String get terminalStarting => 'Starting terminal...';

  @override
  String terminalSessionEndedWithCode(int code) {
    return 'Session ended (exit code $code).';
  }

  @override
  String get terminalSessionEnded => 'Session ended.';

  @override
  String get terminalCouldNotStart => 'Couldn\'t start the terminal.';

  @override
  String get terminalRestart => 'Restart';

  @override
  String get terminalNew => 'New terminal';

  @override
  String get terminalClose => 'Close terminal';

  @override
  String terminalTabLabel(int number) {
    return 'Terminal $number';
  }

  @override
  String get terminalNoneOpen => 'No terminal is open in this workspace.';

  @override
  String get outputFilterAll => 'All';

  @override
  String get outputChannelAgent => 'Agent';

  @override
  String get outputChannelHost => 'Host';

  @override
  String get outputChannelTasks => 'Tasks';

  @override
  String get outputChannelDiagnostics => 'Diagnostics';

  @override
  String get outputClear => 'Clear Output';

  @override
  String get outputEmpty => 'No output yet';

  @override
  String get diagnosticsOpenWorkspace => 'Open a workspace to see problems.';

  @override
  String get diagnosticsDetecting => 'Detecting diagnostics tool...';

  @override
  String get diagnosticsNoTool =>
      'No diagnostics tool detected for this workspace.';

  @override
  String get diagnosticsRerun => 'Rerun';

  @override
  String get diagnosticsNoProblems => 'No problems detected';

  @override
  String diagnosticsToolNotFound(String tool) {
    return '\"$tool\" is not installed or not on PATH.';
  }

  @override
  String get editorNoFileOpen => 'No file open';

  @override
  String get editorNoFileOpenHint =>
      'Open a file from the Explorer or press Ctrl+P';

  @override
  String editorCouldNotRead(String path, String error) {
    return 'Could not read $path: $error';
  }

  @override
  String get editorNoActiveWorkspace => 'No active workspace';

  @override
  String get editorRestoredNotice =>
      'Restored unsaved changes from your last session.';

  @override
  String get editorRestoredOverChange =>
      'Restored unsaved changes from your last session. The file has changed on disk since; saving will overwrite that change.';

  @override
  String get editorUnsavedTitle => 'Unsaved changes';

  @override
  String editorUnsavedBody(String title) {
    return '\"$title\" has unsaved changes.';
  }

  @override
  String get editorDiscard => 'Discard';

  @override
  String get editorDiskChangedTitle => 'File changed on disk';

  @override
  String editorDiskChangedBody(String title) {
    return '\"$title\" was changed outside the editor since you opened it. Saving now would overwrite those changes.';
  }

  @override
  String get editorOverwrite => 'Overwrite';

  @override
  String get editorReloadFromDisk => 'Reload from disk';

  @override
  String editorSaveFailed(String title, String error) {
    return 'Could not save $title: $error';
  }

  @override
  String get editorNotEditable =>
      'This file can\'t be edited because it could not be opened.';

  @override
  String get editorQuickOpenHint => 'Type to search files...';

  @override
  String get editorNoFilesFound => 'No files found';

  @override
  String get editorNoMatches => 'No matches';

  @override
  String agentWorkspaceLabel(String path) {
    return 'Workspace: $path';
  }

  @override
  String get agentLockedTitle => 'Engineer is not available on this account';

  @override
  String get agentLockedMessage =>
      'The Engineer isn\'t part of this workspace. It comes with the Pro and Team plans. Until then, messages from here would be answered by the general assistant instead.';

  @override
  String get agentLockedElsewhereTitle =>
      'The Engineer is in another workspace';

  @override
  String agentLockedElsewhereMessage(String workspace) {
    return 'This workspace\'s plan doesn\'t include the Engineer, but $workspace does. Switch to it to use the Engineer here.';
  }

  @override
  String agentLockedSwitchTo(String workspace) {
    return 'Switch to $workspace';
  }

  @override
  String get agentEmptyTitle => 'No messages yet';

  @override
  String get agentEmptyMessage =>
      'Ask Engineer about this workspace — it can read your files, run commands and propose changes for you to review before anything is applied.';

  @override
  String get agentTaskDefault => 'Default';

  @override
  String agentTaskLabel(String id) {
    return 'Task $id';
  }

  @override
  String get agentSwitchTask => 'Switch task';

  @override
  String get agentNewTask => '+ New Task';

  @override
  String get engineeringDaemonSaved => 'Saved.';

  @override
  String get engineeringDaemonPathMissing =>
      'Choose the file access program first.';

  @override
  String engineeringDaemonStartFailed(String error) {
    return 'Could not start file access: $error';
  }

  @override
  String engineeringDaemonStopFailed(String error) {
    return 'Could not stop file access: $error';
  }

  @override
  String get engineeringPairThisDevice => 'Pair this device';

  @override
  String get engineeringPairApproving =>
      'Approving with your signed-in AURA session...';

  @override
  String get engineeringPairWaiting => 'Waiting for approval...';

  @override
  String get engineeringPairSignInFirst =>
      'Sign in to AURA first -- pairing needs a valid session to approve with.';

  @override
  String get engineeringPaired => 'Paired.';

  @override
  String engineeringPairedNamed(String name) {
    return 'Paired $name.';
  }

  @override
  String engineeringPairingFailed(String reason) {
    return 'Pairing failed: $reason';
  }

  @override
  String get engineeringPairingExpired => 'Pairing code expired.';

  @override
  String engineeringPairingStartFailed(String error) {
    return 'Could not start pairing: $error';
  }

  @override
  String engineeringGrantRootFailed(String path, String error) {
    return 'Could not share $path: $error';
  }

  @override
  String get engineeringRevokeRootTitle => 'Revoke workspace root?';

  @override
  String engineeringRevokeRootBody(String path) {
    return 'The agent will no longer be able to read or write anything under $path.';
  }

  @override
  String get engineeringRevoke => 'Revoke';

  @override
  String get engineeringDaemonTitle => 'File access settings';

  @override
  String engineeringDaemonStatusFailed(String error) {
    return 'Could not check status: $error';
  }

  @override
  String get engineeringExecutableTitle => 'aura_hostd executable';

  @override
  String get engineeringExecutableHelp =>
      'Installed builds use the aura_hostd that ships with this app. To use another one, point this at it (see aura_hostd/README.md); clear it to go back to the bundled one.';

  @override
  String get engineeringDaemonNotRunning => 'File access is off';

  @override
  String get engineeringDaemonRunningNotPaired => 'On, not paired';

  @override
  String get engineeringDaemonRunningOtherServer =>
      'On, paired to a different server';

  @override
  String get engineeringDaemonRunningPaired => 'On';

  @override
  String get engineeringDaemonReconnecting => 'On, reconnecting...';

  @override
  String get engineeringDaemonPairedUpdateNeeded =>
      'On, but too old to say whether it is connected. Update AURA.';

  @override
  String engineeringDaemonBackend(String url) {
    return 'Backend: $url';
  }

  @override
  String engineeringDaemonOtherServerNote(String url) {
    return 'This app is signed in to $url. Pair again to move the daemon there.';
  }

  @override
  String get engineeringDaemonStart => 'Start';

  @override
  String get engineeringDaemonStop => 'Stop';

  @override
  String get engineeringPairAgain => 'Pair again';

  @override
  String get engineeringWorkspaceRoots => 'Workspace roots';

  @override
  String get engineeringNoRoots =>
      'No folders shared yet. AURA can\'t read or write anything on this computer until you add one.';

  @override
  String get engineeringRootTrusted =>
      'Trusted -- the agent\'s commands run without asking, as you, and can reach anything your account can. Paths outside this folder, any git push, and code run from a string (sh -c, eval, python -c, piping into a shell) ask first.';

  @override
  String get engineeringRootUntrusted =>
      'Untrusted -- read-only commands run; anything else asks you first';

  @override
  String get engineeringBrowse => 'Browse';

  @override
  String get engineeringDaemonOutput => 'Daemon output';

  @override
  String get engineeringNoLogsNote =>
      'Live output is only available for a daemon this app started -- pointing at one already running elsewhere still works for everything else on this page.';

  @override
  String get engineeringBackToFileList => 'Back to file list';

  @override
  String get engineeringFileTruncated =>
      'File is larger than this preview shows.';

  @override
  String engineeringReadDirFailed(String error) {
    return 'Could not read this directory: $error';
  }

  @override
  String get engineeringFolderEmpty => 'This folder is empty.';

  @override
  String get engineeringGithubBrowserFailed =>
      'Could not open the browser to connect GitHub.';

  @override
  String get engineeringGithubDisconnected => 'GitHub disconnected.';

  @override
  String get engineeringGithubConnectedUnknown =>
      'Connected as a GitHub account';

  @override
  String engineeringGithubConnectedAs(String login) {
    return 'Connected as $login';
  }

  @override
  String get engineeringGithubNotConnected => 'No GitHub account connected';

  @override
  String engineeringGithubConnectedAt(String date) {
    return 'Connected $date';
  }

  @override
  String get engineeringGithubConnectedBody =>
      'The engineer agent can read and write exactly the repositories you granted when you installed the GitHub App. Disconnecting only removes what AURA can use -- it does not revoke the app on github.com.';

  @override
  String get engineeringGithubDisconnectedBody =>
      'Connect your own GitHub account so the engineer agent (opening PRs, reading issues, committing files) acts on the repositories you choose.';

  @override
  String get engineeringGithubDisconnect => 'Disconnect GitHub';

  @override
  String get engineeringGithubConnect => 'Connect GitHub';

  @override
  String get engineeringDesktopDaemonTooltip => 'Desktop daemon';

  @override
  String get engineeringNoRunsTitle => 'No engineer runs yet';

  @override
  String get engineeringNoRunsMessage =>
      'Ask the Engineer agent to open a PR or run a command, and it will show up here.';

  @override
  String get engineeringToolOpenedDraftPr => 'Opened draft PR';

  @override
  String get engineeringToolCommittedFiles => 'Committed files';

  @override
  String get engineeringToolCreatedBranch => 'Created branch';

  @override
  String get engineeringToolWroteFile => 'Wrote file';

  @override
  String get engineeringToolEditedFile => 'Edited file';

  @override
  String get engineeringToolRanCommand => 'Ran command';

  @override
  String get engineeringToolCommitted => 'Committed';

  @override
  String get engineeringToolSwitchedBranch => 'Switched branch';

  @override
  String get engineeringToolDiffedSandbox => 'Diffed sandbox';

  @override
  String get engineeringRunStatusPending => 'pending';

  @override
  String get engineeringRunStatusSucceeded => 'succeeded';

  @override
  String get engineeringRunStatusFailed => 'failed';

  @override
  String engineeringRunStatus(String status) {
    return 'Status: $status';
  }

  @override
  String engineeringRunBranch(String branch) {
    return 'Branch: $branch';
  }

  @override
  String engineeringRunCommit(String sha) {
    return 'Commit: $sha';
  }

  @override
  String get engineeringCopyLink => 'Copy link';

  @override
  String get engineeringLinkCopied => 'Link copied';

  @override
  String get engineeringRunOutput => 'Output';

  @override
  String get automationsTitle => 'AURA Automations';

  @override
  String get automationsSubtitle =>
      'Extract tasks from emails and issues, generate workspace structures';

  @override
  String get automationsTabGmail => 'Gmail Inbox Analyzer';

  @override
  String get automationsTabGithub => 'GitHub Issue Importer';

  @override
  String get automationsTabDrive => 'Drive Workspace Builder';

  @override
  String get automationsGmailUnavailableTitle =>
      'Live Gmail Integration Unavailable';

  @override
  String get automationsGmailUnavailableBody =>
      'You are signed in via a mock developer profile. Real unread emails can only be fetched when logged in with a real Google Account.';

  @override
  String get automationsGmailRecentUnread => 'Recent Unread Emails';

  @override
  String get automationsGmailFetchUnread => 'Fetch Unread';

  @override
  String get automationsGmailFetching => 'Fetching...';

  @override
  String get automationsGmailEmpty => 'No unread emails loaded. Click Fetch.';

  @override
  String automationsGmailFrom(String sender) {
    return 'From: $sender';
  }

  @override
  String get automationsGmailAnalyze => 'AI Analyze';

  @override
  String automationsGmailCategory(String category) {
    return 'Category: $category';
  }

  @override
  String get automationsGmailUrgent => 'URGENT';

  @override
  String get automationsGmailLowUrgency => 'Low Urgency';

  @override
  String get automationsGmailAiSummary => 'AI Summary';

  @override
  String get automationsGmailActionItems => 'Action Items Extracted';

  @override
  String automationsGmailSuggestedDeadline(String date) {
    return 'Suggested Deadline: $date';
  }

  @override
  String get automationsGmailImportTask => 'Import as AURA Task';

  @override
  String automationsGmailImportedTask(String title) {
    return 'Imported task: $title';
  }

  @override
  String automationsGmailFetchError(String error) {
    return 'Gmail Fetch Error: $error';
  }

  @override
  String automationsGmailAnalysisFailed(String error) {
    return 'Analysis failed: $error';
  }

  @override
  String get automationsGmailNoSubject => 'No Subject';

  @override
  String get automationsGmailUnknownSender => 'Unknown Sender';

  @override
  String get automationsGithubSetup => 'GitHub Integration Setup';

  @override
  String get automationsGithubPatLabel => 'GitHub PAT (Personal Access Token)';

  @override
  String get automationsGithubRepoLabel => 'Repository Path';

  @override
  String get automationsGithubLoadIssues => 'Load Repo Issues';

  @override
  String get automationsGithubLoading => 'Loading GitHub Board...';

  @override
  String get automationsGithubEmpty => 'No open issues loaded.';

  @override
  String get automationsGithubExtractSubtasks => 'Extract Subtasks';

  @override
  String automationsGithubComplexity(String complexity) {
    return 'Complexity: $complexity';
  }

  @override
  String automationsGithubPriority(String priority) {
    return 'Priority: $priority';
  }

  @override
  String get automationsGithubIssueSummary => 'Issue Summary';

  @override
  String get automationsGithubCodingTasks => 'Extracted Coding Tasks';

  @override
  String get automationsGithubImported => 'Imported coding task!';

  @override
  String get automationsGithubMissingInput =>
      'Please provide both GitHub PAT and Repository Path.';

  @override
  String get automationsGithubRepoFormat =>
      'Repository Path must be in \'owner/repo\' format (e.g., owner/AURA-AI).';

  @override
  String automationsGithubFetchFailed(String error) {
    return 'GitHub fetch failed: $error';
  }

  @override
  String automationsGithubAnalysisFailed(String error) {
    return 'Issue analysis failed: $error';
  }

  @override
  String get automationsDriveUnavailableTitle =>
      'Google Drive Workspace Creation Unavailable';

  @override
  String get automationsDriveUnavailableBody =>
      'You are signed in via a mock developer profile. Drive workspace directories can only be generated when logged in with a real Google Account.';

  @override
  String get automationsDriveGeneratorTitle =>
      'Drive Project Workspace Generator';

  @override
  String get automationsDriveGeneratorBody =>
      'Enter project details. AURA will generate a Google Drive folder and populate it with a structured Markdown project outline document.';

  @override
  String get automationsDriveProjectName => 'Project Name';

  @override
  String get automationsDriveProjectNameHint => 'e.g. Freelance Mobile App';

  @override
  String get automationsDriveProjectDescription =>
      'Project Description / Outline';

  @override
  String get automationsDriveProjectDescriptionHint =>
      'Describe details to generate template plan';

  @override
  String get automationsDriveGenerate => 'Generate Drive Workspace';

  @override
  String get automationsDriveConsole => 'Automation Activity Console';

  @override
  String get automationsDriveInitializing =>
      'Initializing project workspace folders...';

  @override
  String automationsDriveFailed(String error) {
    return 'Workspace creation failed: $error';
  }

  @override
  String get automationsDriveRequestingPermissions =>
      'Requesting Drive storage permissions...';

  @override
  String get automationsDriveConnected =>
      'Established connection with Google Drive.';

  @override
  String automationsDriveCreatedFolder(String name) {
    return 'Created Folder: $name';
  }

  @override
  String automationsDriveCreatedDocument(String name) {
    return 'Created document: $name';
  }

  @override
  String get automationsDriveDone => 'Drive Workspace generated successfully!';

  @override
  String get financeTitle => 'Finance Ledger';

  @override
  String get financeSubtitle =>
      'Track incomes, expenses, and analyze financial distributions';

  @override
  String get financeBalance => 'Balance';

  @override
  String get financeIncome => 'Income';

  @override
  String get financeExpenses => 'Expenses';

  @override
  String get financeExpensesByCategory => 'Expenses by Category';

  @override
  String get financeNoExpenses => 'No expenses logged';

  @override
  String get financeIncomeVsExpense => 'Income vs Expense';

  @override
  String get financeExpense => 'Expense';

  @override
  String get financeLogTransaction => 'Log Transaction';

  @override
  String financeAmountLabel(String currency) {
    return 'Amount ($currency)';
  }

  @override
  String get financeCategory => 'Category';

  @override
  String get financeCategoryFood => 'Food';

  @override
  String get financeCategoryStudies => 'Studies';

  @override
  String get financeCategoryFreelance => 'Freelance';

  @override
  String get financeCategoryHousing => 'Housing';

  @override
  String get financeCategoryEntertainment => 'Entertainment';

  @override
  String get financeCategoryUtilities => 'Utilities';

  @override
  String get financeCategoryTransport => 'Transport';

  @override
  String get financeCategoryOther => 'Other';

  @override
  String get financeDescriptionLabel => 'Description (Optional)';

  @override
  String get financeDescriptionHint => 'e.g. Weekly grocery shopping';

  @override
  String get financeDate => 'Date';

  @override
  String get financeLogged => 'Transaction logged successfully!';

  @override
  String get financeSubmit => 'Submit Ledger Entry';

  @override
  String get financeInvalidAmount => 'Please enter a valid positive amount.';

  @override
  String get financeChooseCategory => 'Please choose a category.';

  @override
  String get financeRecentActivities => 'Recent Activities';

  @override
  String get financeNoActivities => 'No activities recorded yet';

  @override
  String financeDeletedEntry(String entry) {
    return 'Deleted entry: $entry';
  }

  @override
  String get ideClosePanel => 'Close panel';

  @override
  String get ideActivityExplorer => 'Explorer';

  @override
  String get ideActivityExplorerTooltip => 'Explorer (Ctrl+B)';

  @override
  String get ideActivitySourceControl => 'Source Control';

  @override
  String get ideActivitySettings => 'Settings and sign out';

  @override
  String get ideActivityConnectors => 'Connectors';

  @override
  String get ideActivityTestAndDebug => 'Test & Debug';

  @override
  String get ideActivitySearch => 'Search';

  @override
  String get ideActivityRemoteExplorer => 'Remote Explorer';

  @override
  String get ideActivityExtensions => 'Extensions';

  @override
  String get ideActivityTasks => 'Tasks';

  @override
  String get ideCmdShowTasks => 'Show Tasks';

  @override
  String get ideMenuTasks => 'Tasks';

  @override
  String get ideTasksTitle => 'Tasks';

  @override
  String get ideTasksNew => 'New project';

  @override
  String get ideTasksOpenAll => 'Open all tasks';

  @override
  String get ideTasksRefresh => 'Refresh tasks';

  @override
  String get ideTasksEmpty => 'No tasks yet. Start one with New project.';

  @override
  String ideActivityTasksBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count waiting for you',
      one: '1 waiting for you',
    );
    return 'Tasks, $_temp0';
  }

  @override
  String ideTasksUnsent(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count tasks are waiting to send.',
      one: '1 task is waiting to send.',
    );
    return '$_temp0 Open all tasks to see them.';
  }

  @override
  String ideActivitySourceControlBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count pending items',
      one: '1 pending item',
    );
    return 'Source Control, $_temp0';
  }

  @override
  String get ideExplorerOutline => 'Outline';

  @override
  String get ideExplorerTimeline => 'Timeline';

  @override
  String get ideBottomPorts => 'Ports';

  @override
  String get ideBottomComments => 'Comments';

  @override
  String get ideEmptyCodeWithAgent => 'Code with Agent';

  @override
  String get ideBottomTerminal => 'Terminal';

  @override
  String get ideBottomOutput => 'Output';

  @override
  String ideBottomProblemsCount(int count) {
    return 'Problems ($count)';
  }

  @override
  String get ideBottomProblems => 'Problems';

  @override
  String get ideBottomDebugConsole => 'Debug Console';

  @override
  String get ideCmdNoWorkspace => 'No workspace is open';

  @override
  String get ideCmdNoFileOpen => 'No file is open';

  @override
  String get ideCmdGroupFile => 'File';

  @override
  String get ideCmdGroupView => 'View';

  @override
  String get ideCmdGoToFile => 'Go to File...';

  @override
  String get ideCmdSaveFile => 'Save File';

  @override
  String get ideCmdNoUnsavedChanges => 'No unsaved changes';

  @override
  String get ideCmdCloseEditor => 'Close Editor';

  @override
  String get ideCmdShowExplorer => 'Show Explorer';

  @override
  String get ideCmdShowSourceControl => 'Show Source Control';

  @override
  String get ideCmdShowAgentTasks => 'Show Agent Tasks';

  @override
  String get ideNotAvailableYet => 'Not available yet';

  @override
  String get ideCmdOpenSettings => 'Open Settings';

  @override
  String get ideCmdHideSidebar => 'Hide Side Bar';

  @override
  String get ideCmdShowSidebar => 'Show Side Bar';

  @override
  String get ideCmdHidePanel => 'Hide Panel';

  @override
  String get ideCmdShowPanel => 'Show Panel';

  @override
  String get ideCmdFocusTerminal => 'Focus Terminal';

  @override
  String get ideCmdHideAgent => 'Hide AURA Agent';

  @override
  String get ideCmdShowAgent => 'Show AURA Agent';

  @override
  String get ideCmdInlineCompletion => 'Request Inline Completion';

  @override
  String get ideCmdRefreshSourceControl => 'Refresh Source Control';

  @override
  String get ideCmdLeaveIde => 'Leave IDE (Open Today)';

  @override
  String get ideStatusNoBranch => 'No branch';

  @override
  String get ideStatusHostNotRunning => 'File access is off';

  @override
  String get ideStatusHostNotPaired => 'File access not paired';

  @override
  String get ideStatusHostOtherServer =>
      'File access is paired to a different server. Pair it again.';

  @override
  String get ideStatusHostConnected => 'File access is on';

  @override
  String get ideStatusReconnecting => 'Reconnecting to server...';

  @override
  String get ideStatusHostUnknown =>
      'File access is on, but too old to say more. Update AURA.';

  @override
  String ideStatusPendingApprovals(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count pending approvals',
      one: '1 pending approval',
    );
    return '$_temp0';
  }

  @override
  String ideStatusRolledBackTooltip(String version) {
    return 'This version was rolled back to $version';
  }

  @override
  String ideStatusUpdateAvailableTooltip(String version) {
    return 'AURA $version is available';
  }

  @override
  String ideStatusRollBackTo(String version) {
    return 'Roll back to $version';
  }

  @override
  String get ideStatusUpdateCheckFailed => 'Update check failed';

  @override
  String ideStatusUpdateCheckFailedTooltip(String reason) {
    return 'AURA could not check for updates: $reason. Tap to try again.';
  }

  @override
  String ideStatusUpdateTo(String version) {
    return 'Update to $version';
  }

  @override
  String ideStatusLineColumn(int line, int column) {
    return 'Ln $line, Col $column';
  }

  @override
  String get ideStatusLineEndingMixed => 'Mixed';

  @override
  String ideStatusBranchTooltip(String branch) {
    return '$branch, open Source Control';
  }

  @override
  String ideStatusProblems(int errors, int warnings) {
    String _temp0 = intl.Intl.pluralLogic(
      errors,
      locale: localeName,
      other: '$errors errors',
      one: '1 error',
    );
    String _temp1 = intl.Intl.pluralLogic(
      warnings,
      locale: localeName,
      other: '$warnings warnings',
      one: '1 warning',
    );
    return '$_temp0, $_temp1';
  }

  @override
  String get ideStatusProblemsUnchecked => 'Not checked yet';

  @override
  String get ideStatusTabSettings => 'Tab Settings';

  @override
  String get ideStatusPlainText => 'Plain Text';

  @override
  String get ideStatusAccount => 'AURA';

  @override
  String get ideStatusNotifications => 'Notifications';

  @override
  String get ideStatusNoNotifications => 'No new notifications';

  @override
  String ideUpdateRollbackTitle(String version) {
    return 'Roll back to AURA $version?';
  }

  @override
  String ideUpdateTitle(String version) {
    return 'Update to AURA $version?';
  }

  @override
  String ideUpdateWindowsRollbackBody(String version) {
    return 'This version has been rolled back. AURA will close, install $version and reopen. Unsaved changes are kept and restored.';
  }

  @override
  String ideUpdateWindowsBody(String version) {
    return 'AURA will close, install $version and reopen. Unsaved changes are kept and restored.';
  }

  @override
  String ideUpdateLinuxBody(String version) {
    return 'Download AURA $version for Linux in your browser.';
  }

  @override
  String get ideNotNow => 'Not now';

  @override
  String get ideUpdateInstallRestart => 'Install and restart';

  @override
  String get ideUpdateDownload => 'Download';

  @override
  String get ideUpdateDownloading => 'Downloading the update...';

  @override
  String get ideUpdateChecksumFailed =>
      'The download did not match the release checksum and was deleted. Nothing was installed.';

  @override
  String ideUpdateFailed(String error) {
    return 'Could not update: $error';
  }

  @override
  String get idePendingApprovalsTitle => 'Pending Approvals';

  @override
  String ideApprovalFilesInRoot(int count, String root) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files in $root',
      one: '1 file in $root',
    );
    return '$_temp0';
  }

  @override
  String ideApprovalFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return '$_temp0';
  }

  @override
  String get ideApprove => 'Approve';

  @override
  String get explorerGrantTitle => 'Share this folder with AURA?';

  @override
  String explorerGrantBody(String root) {
    return 'AURA will be able to read and write files in \"$root\".';
  }

  @override
  String get explorerGrant => 'Share';

  @override
  String get explorerAccessGranted => 'Folder shared';

  @override
  String explorerGrantFailed(String error) {
    return 'Could not share the folder: $error';
  }

  @override
  String get explorerHostOffline => 'File access is off';

  @override
  String get explorerNoWorkspaceTitle => 'No workspace open';

  @override
  String get explorerNoWorkspaceMessage =>
      'Open a folder from the welcome page to browse its files here.';

  @override
  String get explorerAccessRequiredTitle => 'Workspace access required';

  @override
  String get explorerLoadFailedTitle => 'Failed to load directory';

  @override
  String get explorerAccessRequiredBody =>
      'This folder isn\'t shared with AURA yet. Share it to browse it here and let AURA work in it.';

  @override
  String get explorerGrantAccess => 'Share this folder';

  @override
  String get explorerOutsideGrantedRoots =>
      'This folder isn\'t shared with AURA.';

  @override
  String get explorerHostUnreachable => 'File access is off.';

  @override
  String get explorerDirectoryNotFound => 'Directory not found';

  @override
  String get explorerDeleteFolderTitle => 'Delete folder?';

  @override
  String get explorerDeleteFileTitle => 'Delete file?';

  @override
  String explorerDeleteFolderBody(String name) {
    return '\"$name\" and everything inside it will be permanently deleted.';
  }

  @override
  String explorerDeleteFileBody(String name) {
    return '\"$name\" will be permanently deleted.';
  }

  @override
  String get explorerRenameFolderTitle => 'Rename folder';

  @override
  String get explorerRenameFileTitle => 'Rename file';

  @override
  String get explorerNewName => 'New name';

  @override
  String get explorerRename => 'Rename';

  @override
  String explorerRenameFailed(String error) {
    return 'Could not rename: $error';
  }

  @override
  String explorerDeleteFailed(String error) {
    return 'Could not delete: $error';
  }

  @override
  String get explorerNewFileTitle => 'New file';

  @override
  String get explorerFileName => 'File name';

  @override
  String get explorerCreate => 'Create';

  @override
  String explorerCreateFileFailed(String error) {
    return 'Could not create file: $error';
  }

  @override
  String get explorerNewFolderTitle => 'New folder';

  @override
  String get explorerFolderName => 'Folder name';

  @override
  String explorerCreateFolderFailed(String error) {
    return 'Could not create folder: $error';
  }

  @override
  String get explorerMenuOpen => 'Open';

  @override
  String get explorerMenuCopyPath => 'Copy path';

  @override
  String get explorerMenuCopyRelativePath => 'Copy relative path';

  @override
  String get explorerMenuReveal => 'Reveal in filesystem';

  @override
  String get explorerMenuOpenInTerminal => 'Open in Terminal';

  @override
  String get explorerMenuCollapse => 'Collapse';

  @override
  String get explorerMenuExpand => 'Expand';

  @override
  String get explorerMenuNewFile => 'New File';

  @override
  String get explorerMenuNewFolder => 'New Folder';

  @override
  String get explorerAccessRequired => 'Access required';

  @override
  String get explorerLoadFailed => 'Failed to load';

  @override
  String get explorerEmpty => 'Empty';

  @override
  String get explorerPathCopied => 'Path copied';

  @override
  String get explorerRevealUnsupported =>
      'Reveal in filesystem is not supported on this platform';

  @override
  String explorerRevealFailed(String error) {
    return 'Could not open filesystem: $error';
  }

  @override
  String get gitDiffTruncated =>
      'Diff truncated -- view the full diff in a terminal.';

  @override
  String get gitMergeDialogTitle => 'Merge branch into current';

  @override
  String gitRemoteBranch(String name) {
    return '$name (remote)';
  }

  @override
  String get gitCreateBranchTitle => 'Create branch';

  @override
  String get gitBranchNameHint => 'Branch name';

  @override
  String get gitNoWorkspace => 'Open a workspace to use Source Control.';

  @override
  String get gitGrantRequired =>
      'Share this folder with AURA to use Source Control.';

  @override
  String get gitFetchTooltip => 'Fetch from all remotes';

  @override
  String get gitPullTooltip => 'Pull (fast-forward only)';

  @override
  String get gitPushTooltip => 'Push (follows your git configuration)';

  @override
  String get gitMerge => 'Merge';

  @override
  String get gitBranch => 'Branch';

  @override
  String get gitCommitMessageHint => 'Commit message';

  @override
  String get gitWorking => 'Working...';

  @override
  String get gitCommit => 'Commit';

  @override
  String get gitHistory => 'History';

  @override
  String get gitNoCommits => 'No commits loaded.';

  @override
  String get gitStagedChanges => 'Staged Changes';

  @override
  String get gitUnstageAll => 'Unstage All';

  @override
  String get gitUnstage => 'Unstage';

  @override
  String get gitChanges => 'Changes';

  @override
  String get gitStageAll => 'Stage All';

  @override
  String get gitStage => 'Stage';

  @override
  String get gitNoChanges => 'No changes.';

  @override
  String get gitDetachedHead => '(detached HEAD)';

  @override
  String gitConflictCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files have merge conflicts',
      one: '1 file has merge conflicts',
    );
    return '$_temp0';
  }

  @override
  String get gitAbortMerge => 'Abort Merge';

  @override
  String get gitMarkResolved => 'Mark Resolved';

  @override
  String get gitNothingStaged => 'Nothing is staged to commit.';

  @override
  String gitBranchExists(String branch) {
    return 'A branch named \"$branch\" already exists. Choose another name, or switch to it from the branch list.';
  }

  @override
  String get gitCheckoutOverwrite =>
      'Switching branches would overwrite local changes.';

  @override
  String gitCheckoutOverwriteIn(String files) {
    return 'Switching branches would overwrite local changes in: $files';
  }

  @override
  String get gitNoUpstream =>
      'The current branch has no upstream set. Use Publish branch to push it.';

  @override
  String get gitDiverged =>
      'The branch has diverged -- pull (or push) cannot fast-forward.';

  @override
  String get gitLocalChangesOverwritten =>
      'Local changes would be overwritten.';

  @override
  String gitLocalChangesOverwrittenIn(String files) {
    return 'Local changes would be overwritten in: $files';
  }

  @override
  String get gitRemoteSyncFailed => 'Remote sync failed.';

  @override
  String get gitAuthFailed =>
      'Signing in to the remote failed. Sign in to this remote in your terminal or credential manager, then try again.';

  @override
  String get gitPublishBranch => 'Publish branch';

  @override
  String get gitPublishTooltip =>
      'Push this branch to a remote and set it as the upstream';

  @override
  String get gitPublishDialogTitle => 'Publish branch';

  @override
  String gitPublishConfirm(String branch, String remote) {
    return 'Publish \"$branch\" to \"$remote\" and use it as this branch\'s upstream?';
  }

  @override
  String gitPublishChooseRemote(String branch) {
    return 'Publish \"$branch\" to which remote? It will become this branch\'s upstream.';
  }

  @override
  String get gitPublishAction => 'Publish';

  @override
  String get gitNoRemote =>
      'This repository has no remote to publish to. Add one first (git remote add).';

  @override
  String get gitPublishUnknownRemote => 'That remote is no longer configured.';

  @override
  String get gitPublishDetachedHead =>
      'Check out a branch first; a detached HEAD cannot be published.';

  @override
  String get gitPublishNoCommits =>
      'Make a first commit before publishing this branch.';

  @override
  String get gitPublishDiverged =>
      'The remote already has a different branch with this name.';

  @override
  String get workspaceWelcomeSubtitle =>
      'Open a folder to start coding with AURA';

  @override
  String get workspaceOpenFolder => 'Open Folder';

  @override
  String get workspaceRecent => 'Recent';

  @override
  String workspaceGrantBody(String path) {
    return 'This allows the AURA agent to read/write files in \"$path\".';
  }

  @override
  String get workspaceNotNow => 'Not now';

  @override
  String get brokenPartTitle => 'This part couldn\'t be shown';

  @override
  String get brokenPartMessage =>
      'The rest of AURA still works. Go back and open it again.';

  @override
  String get workspaceNoRecent => 'No recent workspaces';

  @override
  String get workspaceNoRecentHint => 'Open a folder to get started';

  @override
  String get workspaceRemoveFromRecent => 'Remove from recent';

  @override
  String get workspaceManagerTitle => 'Workspaces';

  @override
  String get workspaceRecentWorkspaces => 'Recent Workspaces';

  @override
  String get workspaceActive => 'Active';

  @override
  String workspaceLastOpened(String date) {
    return 'Last opened: $date';
  }

  @override
  String get workspaceOpen => 'Open';

  @override
  String get workspaceRemoveTitle => 'Remove workspace?';

  @override
  String workspaceRemoveBody(String name) {
    return 'This will remove \"$name\" from your recent workspaces.';
  }

  @override
  String get workspaceRemove => 'Remove';

  @override
  String get workspaceEmptyTitle => 'No workspaces yet';

  @override
  String get workspaceEmptyMessage =>
      'Open a folder to create your first workspace';

  @override
  String relativeTodayAt(String time) {
    return 'Today $time';
  }

  @override
  String get relativeYesterday => 'Yesterday';

  @override
  String relativeDaysAgo(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: '$days days ago',
      one: '1 day ago',
    );
    return '$_temp0';
  }

  @override
  String get coreEngineerWorkspacesUnavailableTitle => 'Workspaces unavailable';

  @override
  String get coreEngineerWorkspacesUnavailableMessage =>
      'Could not reach the server. Your work is not lost -- try again shortly.';

  @override
  String get coreEngineerWorkspacesDisabledTitle =>
      'Workspaces are not enabled';

  @override
  String get coreEngineerWorkspacesDisabledMessage =>
      'This server does not run the engineer agent’s sandboxes.';

  @override
  String get coreEngineerWorkspacesEmptyTitle => 'No workspaces yet';

  @override
  String coreEngineerWorkspacesEmptyMessage(int hours) {
    return 'Ask the engineer agent to clone a repository and one will appear here. Workspaces are removed after $hours hours without activity.';
  }

  @override
  String get coreEngineerWorkspacesHeader => 'Engineer workspaces';

  @override
  String coreEngineerWorkspaceSemanticLabel(String repo) {
    return 'Workspace for $repo';
  }

  @override
  String coreEngineerWorkspaceBranch(String branch) {
    return 'Branch $branch';
  }

  @override
  String get coreEngineerWorkspaceDeleteTitle => 'Delete this workspace?';

  @override
  String get coreEngineerWorkspaceKeep => 'Keep';

  @override
  String coreEngineerWorkspaceDeleteBody(String repo) {
    return 'The checkout of $repo and any uncommitted changes in it will be removed. Anything already pushed is unaffected.';
  }

  @override
  String get coreEngineerWorkspaceDeleted => 'Workspace deleted.';

  @override
  String get coreEngineerWorkspaceDeleteFailed =>
      'Could not delete that workspace.';

  @override
  String get coreEngineerWorkspaceExpiryOverdue => 'Due to be removed';

  @override
  String get coreEngineerWorkspaceExpiryUnderHour =>
      'Removed in under an hour unless used';

  @override
  String coreEngineerWorkspaceExpiryHours(int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      hours,
      locale: localeName,
      other: 'Removed in ${hours}h unless used',
    );
    return '$_temp0';
  }

  @override
  String coreEngineerWorkspaceExpiryDays(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'Removed in ${days}d unless used',
    );
    return '$_temp0';
  }

  @override
  String get coreEngineerWorkspaceRunning => 'Running';

  @override
  String get coreEngineerWorkspaceIdle => 'Idle';

  @override
  String get voiceClientNothingToRead => 'Nothing to read in this reply.';

  @override
  String get voiceClientSpeechFailed =>
      'Could not generate speech for this reply.';

  @override
  String get voiceClientUnreachable =>
      'Could not reach AURA to generate speech.';

  @override
  String get voiceClientSignInAgain => 'Sign in again to continue.';

  @override
  String get voiceClientSpeakNotAvailable =>
      'Speech playback is not available on this server.';

  @override
  String get voiceClientReplyTooLong => 'This reply is too long to read aloud.';

  @override
  String get voiceClientRateLimited =>
      'Too many speech requests. Try again shortly.';

  @override
  String get voiceClientNoSpeechEngine =>
      'This server has no speech engine configured.';

  @override
  String get voiceSocketSessionExpired =>
      'Live voice ended because your sign-in needs renewing. Start it again.';

  @override
  String get voiceSocketDisconnected =>
      'Live voice was disconnected. Start it again.';

  @override
  String get coreBackendEnvironmentProduction => 'Production';

  @override
  String get coreBackendEnvironmentDevelopment => 'Development';

  @override
  String get coreDesktopSignInBrowserFailed =>
      'Could not open the system browser.';

  @override
  String get coreDesktopSignInTimedOut =>
      'Timed out waiting for the browser sign-in to complete.';

  @override
  String coreDesktopSignInPageCancelled(String error) {
    return 'Sign-in was cancelled ($error).';
  }

  @override
  String coreDesktopSignInGoogleError(String error) {
    return 'Google returned an error: $error';
  }

  @override
  String get coreDesktopSignInPageInvalidResponse =>
      'Sign-in failed: invalid response.';

  @override
  String get coreDesktopSignInInvalidRedirect =>
      'Missing authorization code or a state mismatch (possible CSRF).';

  @override
  String get coreDesktopSignInPageSuccess =>
      'Signed in -- you can close this tab.';

  @override
  String get coreDesktopSignInServerUnreachable =>
      'Could not reach the AURA server to finish signing in. Check your connection and try again.';

  @override
  String get coreDesktopSignInServerInsecure =>
      'Could not make a secure connection to the AURA server to finish signing in.';

  @override
  String get coreDesktopSignInServerBadAnswer =>
      'The AURA server did not answer properly while finishing sign-in. Try again.';

  @override
  String get coreDesktopSignInServerTimedOut =>
      'The AURA server took too long to finish signing in. Try again.';

  @override
  String coreDesktopSignInServerFailed(int status) {
    return 'The AURA server could not finish signing in (HTTP $status).';
  }

  @override
  String get coreDesktopSignInNoIdentityToken =>
      'The AURA server returned no identity token.';

  @override
  String get coreDesktopSignInPageSignedIn => 'Signed in';

  @override
  String get coreDesktopSignInPageFailed => 'Sign-in failed';

  @override
  String get failureFeatureUnavailableTitle =>
      'This needs a feature that isn\'t available yet';

  @override
  String get failureFeatureUnavailableMessage =>
      'AURA can answer plain questions right now. Answers that use your memory, documents, tools or images are coming soon.';

  @override
  String get failureSignInRefusedTitle => 'AURA did not accept this sign-in';

  @override
  String get failureSignInRefusedMessage =>
      'The server refused this account, so you have not been signed in. Try another account, or ask whoever runs this AURA server to check this one.';

  @override
  String get failureDesktopPlanRequiredTitle =>
      'The desktop app needs a Pro or Team plan';

  @override
  String get failureDesktopPlanRequiredMessage =>
      'The Engineer on your computer is part of the Pro and Team plans. Upgrade your plan, then sign in again.';

  @override
  String get failureSignInIncompleteTitle => 'Couldn\'t finish signing in';

  @override
  String get failureUnclassifiedMessage =>
      'AURA hit an error it could not classify. Your work is unaffected.';

  @override
  String get failureUnreachableTitle => 'Couldn\'t reach AURA';

  @override
  String get failureUnreachableMessage =>
      'Nothing answered — this may be your connection or the server. Anything you have already saved is safe on this device.';

  @override
  String get failureInferenceUnavailableTitle =>
      'AURA reached the server, but the model is not answering';

  @override
  String get failureInferenceUnavailableMessage =>
      'The Control Plane is up; inference is not. Your workspace and conversations are untouched.';

  @override
  String get failureBusyTitle => 'AURA is busy';

  @override
  String get failureBusyMessage =>
      'Too much is running at once. Waiting a moment usually clears it.';

  @override
  String get failureRateLimitedTitle => 'Too many requests';

  @override
  String get failureRateLimitedMessage =>
      'You have hit the request limit. Try again shortly.';

  @override
  String get failureTurnInFlightTitle =>
      'AURA is still working on your last request';

  @override
  String get failureTurnInFlightMessage =>
      'Only one turn runs at a time. Wait for it to finish, or stop it first.';

  @override
  String get failureAuthRequiredTitle => 'Sign in again';

  @override
  String get failureAuthRequiredMessage =>
      'Your session expired. Signing in again picks up exactly where you left off.';

  @override
  String get failureForbiddenTitle => 'Not allowed';

  @override
  String get failureForbiddenMessage =>
      'Your account does not have permission for this. Retrying will not change that.';

  @override
  String get failureBudgetTitle => 'Budget reached';

  @override
  String get failureBudgetMessage =>
      'This request would go over the configured spend limit.';

  @override
  String get failureBlockedTitle => 'AURA declined this request';

  @override
  String get failureBlockedMessage =>
      'It was refused on safety grounds. Sending the same thing again will be refused the same way — rephrasing is what changes the outcome.';

  @override
  String get failureIndexingTitle => 'Still indexing';

  @override
  String get failureIndexingMessage =>
      'AURA is building the search index for this content. It will work once that finishes.';

  @override
  String get failureDegradedTitle => 'AURA is degraded';

  @override
  String get failureDegradedMessage =>
      'Part of the system did not respond in time. Your data is unaffected.';

  @override
  String get failureServerErrorTitle => 'AURA had a problem';

  @override
  String get failureServerErrorMessage =>
      'The server failed to complete this. Your data is unaffected.';

  @override
  String get failureUnknownMessage =>
      'AURA could not complete this request. Your work is unaffected.';

  @override
  String failureRateLimitedWaitSeconds(int seconds) {
    String _temp0 = intl.Intl.pluralLogic(
      seconds,
      locale: localeName,
      other: '$seconds seconds',
      one: '1 second',
    );
    return 'You have hit the request limit. Try again in $_temp0.';
  }

  @override
  String failureRateLimitedWaitMinutes(int minutes) {
    String _temp0 = intl.Intl.pluralLogic(
      minutes,
      locale: localeName,
      other: '$minutes minutes',
      one: '1 minute',
    );
    return 'You have hit the request limit. Try again in about $_temp0.';
  }

  @override
  String get coreApiErrorUnreachable => 'Could not reach AURA.';

  @override
  String coreApiErrorUnreachableCause(String cause) {
    return 'Could not reach AURA: $cause';
  }

  @override
  String get coreApiErrorBlocked => 'AURA blocked this turn.';

  @override
  String get coreApiErrorSignInAgain => 'Sign in again to continue.';

  @override
  String get coreApiErrorForbidden =>
      'You do not have permission for this action.';

  @override
  String get coreApiErrorRateLimited => 'Too many requests. Try again shortly.';

  @override
  String get coreApiErrorStartingUp =>
      'AURA is starting up. Try again in a moment.';

  @override
  String coreApiErrorRequestFailed(int status) {
    return 'Request failed ($status).';
  }

  @override
  String get coreSyncSynced => 'Synced';

  @override
  String get coreSyncSyncing => 'Syncing';

  @override
  String get coreSyncOffline => 'Offline';

  @override
  String get coreSyncFailed => 'Sync failed';

  @override
  String coreSyncPendingRefused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count changes not synced',
      one: '1 change not synced',
    );
    return '$_temp0';
  }

  @override
  String coreSyncStatusSemantic(String label) {
    return 'Sync status: $label';
  }

  @override
  String coreSyncParkedBanner(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          '$count changes haven\'t reached the server. They\'re saved on this device.',
      one: '1 change hasn\'t reached the server. It\'s saved on this device.',
    );
    return '$_temp0';
  }

  @override
  String coreSyncParkedBannerSemantic(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          '$count changes have not reached the server. They are saved on this device.',
      one: '1 change has not reached the server. It is saved on this device.',
    );
    return '$_temp0';
  }

  @override
  String get coreHostdNotRunning => 'File access is off.';

  @override
  String get coreHostdNotRunningTerminal =>
      'File access is not running. Start it from the File access panel, then press Restart.';

  @override
  String coreHostdUnreachable(String error) {
    return 'Could not reach file access: $error';
  }

  @override
  String get coreHostdOutOfDate =>
      'File access doesn\'t recognize this request; it may be out of date. Update AURA, then stop and start file access.';

  @override
  String get coreHostdNotRunningStartIt =>
      'File access is off. Start it and try again.';

  @override
  String get coreHostdNotOnWeb =>
      'The desktop Engineer daemon is not available on web.';

  @override
  String get coreHostdRejectedArguments =>
      'aura_hostd rejected its arguments (exit 64) -- check the configured executable';

  @override
  String coreHostdCrashedRepeatedly(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'File access crashed $count times in a row; see the log above',
    );
    return '$_temp0';
  }

  @override
  String coreHostdRestartFailed(String error) {
    return 'could not restart file access: $error';
  }

  @override
  String coreCommandItemUnavailable(String title, String reason) {
    return '$title, unavailable: $reason';
  }

  @override
  String chatActionCreateTask(String title) {
    return 'Create Task: $title';
  }

  @override
  String chatActionScheduleEvent(String title) {
    return 'Schedule Event: $title';
  }

  @override
  String chatActionLogExpense(String amount) {
    return 'Log Expense: \$$amount';
  }

  @override
  String chatActionLogIncome(String amount) {
    return 'Log Income: \$$amount';
  }

  @override
  String get chatActionLogHealth => 'Log Health';

  @override
  String chatActionUnknownNamed(String type) {
    return 'Unknown Action: $type';
  }

  @override
  String get chatActionUnknown => 'Unknown Action';

  @override
  String get chatSpeechGenerateFailed =>
      'Could not generate speech for this reply.';

  @override
  String get chatSpeechPlayFailed => 'Could not play the generated speech.';

  @override
  String get chatDefaultImageQuestion => 'What is in this image?';

  @override
  String get chatEngineUnreachable => 'AURA (unreachable)';

  @override
  String get chatEngineServer => 'AURA server';

  @override
  String chatCreateBranchOnRepo(String repo) {
    return 'Create branch on $repo';
  }

  @override
  String get chatCreateBranch => 'Create branch';

  @override
  String get chatConfirmActions => 'Confirm actions';

  @override
  String get chatConfirmAction => 'Confirm action';

  @override
  String get chatConfirmSelected => 'Confirm selected';

  @override
  String get chatConfirmSwitchBranch => 'Switch to branch';

  @override
  String get chatConfirmOpenDraftPr => 'Open draft pull request';

  @override
  String chatConfirmCommitFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return 'Commit $_temp0';
  }

  @override
  String chatConfirmCommitFilesToBranch(int count, String branch) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return 'Commit $_temp0 to $branch';
  }

  @override
  String get chatConfirmWriteFile => 'Write file';

  @override
  String chatConfirmWriteFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return 'Change $_temp0';
  }

  @override
  String chatConfirmEditFile(String path) {
    return 'Edit $path';
  }

  @override
  String get chatConfirmEditFileUnnamed => 'Edit file';

  @override
  String get chatConfirmRunCommand => 'Run a command';

  @override
  String get chatConfirmCommitSandbox => 'Commit sandbox changes';

  @override
  String get chatTurnQuarantined =>
      'AURA treated the content it read as untrusted, so nothing with side effects can run without your confirmation.';

  @override
  String get chatTurnInterrupted => 'Interrupted — this answer is incomplete.';

  @override
  String get chatTurnRedacted => 'This answer was redacted by a safety check.';

  @override
  String chatTurnLowConfidence(int percent) {
    return 'Low confidence ($percent%).';
  }

  @override
  String get chatTurnReducedMode => 'AURA ran this turn in a reduced mode.';

  @override
  String get chatTurnNoActionTaken =>
      'No action was taken — nothing was created, changed or sent.';

  @override
  String get chatTurnToolsUnavailable =>
      'AURA couldn\'t use its tools for this turn, so nothing was done.';

  @override
  String get chatTurnToolFailed => 'A tool AURA used failed during this turn.';

  @override
  String get chatTurnEmptyReply => 'The model returned no reply for this turn.';

  @override
  String get chatTurnToolOutputTrimmed =>
      'A tool\'s result was too long to use in full.';

  @override
  String get chatTurnKnowledgeUnavailable =>
      'Knowledge search is being updated, so this answer doesn\'t use your documents or the shared library.';

  @override
  String get chatServerApprovalsTitle => 'Waiting for your approval';

  @override
  String chatServerApprovalsBody(String tools) {
    return 'AURA paused before running $tools in this chat, on another device or before this one was set up. Approve to run it as it was proposed.';
  }

  @override
  String get chatServerApprovalsApprove => 'Approve and run';

  @override
  String get chatServerApprovalsReject => 'Reject';

  @override
  String get chatServerApprovalsNotSent =>
      'Couldn\'t send your approval. Wait for the current reply to finish or check your connection, then try again.';

  @override
  String get chatTurnPrivateContextSkipped =>
      'This answer didn\'t use your documents or memories: this server can\'t send them to its model yet.';

  @override
  String get chatTurnBackupWithoutPrivateContext =>
      'A backup AI model wrote this answer, without your documents or memories.';

  @override
  String chatMoreLines(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count more lines',
      one: '1 more line',
    );
    return '… $_temp0';
  }

  @override
  String chatImageReadFailed(String name) {
    return 'Could not read $name.';
  }

  @override
  String chatImageTooMany(int max) {
    return 'You can attach up to $max images to one message.';
  }

  @override
  String chatImageTooLarge(String name, String mb) {
    return '$name is larger than $mb MB.';
  }

  @override
  String chatImagesAttached(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count images attached',
      one: '1 image attached',
    );
    return '$_temp0';
  }

  @override
  String chatActionCreateTaskDetail(
    String title,
    String priority,
    String category,
  ) {
    return 'Create Task: $title ($priority priority, $category)';
  }

  @override
  String chatActionScheduleEventAt(String title, String start) {
    return 'Schedule Event: $title at $start';
  }

  @override
  String chatActionLogExpenseFor(String amount, String category) {
    return 'Log Expense: \$$amount for $category';
  }

  @override
  String chatActionLogIncomeFor(String amount, String category) {
    return 'Log Income: \$$amount for $category';
  }

  @override
  String chatHealthWater(String ml) {
    return '${ml}ml water';
  }

  @override
  String chatHealthSleep(String minutes) {
    return '${minutes}m sleep';
  }

  @override
  String chatHealthExercise(String minutes) {
    return '${minutes}m exercise';
  }

  @override
  String chatActionLogHealthDetail(String metrics) {
    return 'Log Health: $metrics';
  }

  @override
  String get chatListSeparator => ', ';

  @override
  String get chatStepFallback => 'step';

  @override
  String get chatStepWaitingForOk => 'Waiting for your OK';

  @override
  String get chatStepApprovedBelow => 'Approved, made below';

  @override
  String chatStepBlocked(String detail) {
    return 'Blocked: $detail';
  }

  @override
  String get chatLoopStuck => 'AURA stopped because it was repeating itself.';

  @override
  String chatLoopCritic(int count) {
    return 'A self-check flagged $count issue(s) during this run.';
  }

  @override
  String chatLoopContextPressure(int percent) {
    return 'The conversation filled $percent% of the model\'s context.';
  }

  @override
  String get chatLoopPauseTimeout =>
      'A paused step timed out while waiting for you.';

  @override
  String get chatLoopRedirected =>
      'This run was redirected by your new instructions.';

  @override
  String get approvalsTitle => 'Approvals';

  @override
  String get approvalsTileSubtitle =>
      'What AURA asked to do, and what you decided';

  @override
  String get approvalsEmpty => 'Nothing here yet.';

  @override
  String get approvalsFilterAll => 'All';

  @override
  String get approvalsLoadMore => 'Load more';

  @override
  String get approvalsUnknownTool => 'An action';

  @override
  String toolActionName(String tool) {
    String _temp0 = intl.Intl.selectLogic(tool, {
      'run_command': 'Run a command',
      'start_background_command': 'Start a background command',
      'stop_background_command': 'Stop a background command',
      'write_file': 'Write a file',
      'write_files': 'Write files',
      'edit_file': 'Edit a file',
      'rename_file': 'Rename a file',
      'delete_file': 'Delete a file',
      'undo_file_change': 'Undo a file change',
      'git_commit': 'Commit changes',
      'git_push': 'Push changes',
      'git_checkout_branch': 'Switch branch',
      'clone_repository': 'Clone a repository',
      'github_commit_files': 'Commit files on GitHub',
      'github_create_branch': 'Create a branch on GitHub',
      'github_create_draft_pull_request': 'Open a draft pull request',
      'deploy_release': 'Deploy a release',
      'rollback_release': 'Roll back a release',
      'open_workspace': 'Open a workspace',
      'destroy_workspace': 'Delete a workspace',
      'workspace_snapshot': 'Save a copy of the workspace',
      'workspace_restore': 'Restore the workspace',
      'delegate_to_agent': 'Hand work to another agent',
      'cancel_agent_task': 'Cancel an agent’s task',
      'remember_fact': 'Remember something about you',
      'propose_task': 'Add a task',
      'propose_event': 'Add an event',
      'propose_expense': 'Add an expense',
      'propose_income': 'Add income',
      'propose_health_log': 'Add a health entry',
      'create_image': 'Create an image',
      'other': '$tool',
    });
    return '$_temp0';
  }

  @override
  String get approvalsStatusPending => 'Waiting for you';

  @override
  String get approvalsStatusApproved => 'Approved';

  @override
  String get approvalsStatusRejected => 'Refused';

  @override
  String get approvalsStatusSuperseded => 'Replaced';

  @override
  String get approvalsStatusExpired => 'Expired';

  @override
  String get approvalsStatusUnknown => 'Unknown';

  @override
  String get chatCapabilityEngineer => 'the Engineer capability';

  @override
  String get chatCapabilityAdditional => 'an additional capability';

  @override
  String chatPersonaRequires(String capability) {
    return 'Requires $capability -- not available on this account';
  }

  @override
  String chatPersonaSwitchToUse(String workspace) {
    return 'Included in $workspace -- tap to switch to it and use the Engineer';
  }

  @override
  String get chatWithheldNotice =>
      'This response was withheld by a safety check.';

  @override
  String get chatBlockedNotice =>
      'AURA did not answer this request: it was stopped by a safety check.';

  @override
  String get engineerUnservableTitle =>
      'The Engineer can\'t run on this server yet';

  @override
  String get engineerUnavailableTitle =>
      'The Engineer isn\'t available to your account';

  @override
  String get engineerUnavailableMessage =>
      'Your role or your workspace\'s plan doesn\'t include the Engineer. Ask your workspace owner or administrator if you need it.';

  @override
  String get engineerUnavailableNotice =>
      'I can\'t read your repository yet, because no model on this server is allowed to see private code. The server owner can allow one in the model settings, and then this will work.';

  @override
  String get chatPrivateContentUnavailableNotice =>
      'I can\'t use your documents, memories or tools yet, because no model on this server is allowed to see private content. The server owner can allow one. You can still ask with Knowledge, Memory and Tools off.';

  @override
  String get chatFeatureUnavailableNotice =>
      'This needs a feature that isn\'t available yet. AURA can answer plain questions right now. Answers that use your memory, documents, tools or images are coming soon.';

  @override
  String get chatPersonaOrchestrator => 'Orchestrator';

  @override
  String get chatPersonaTaskPlanner => 'Task Planner';

  @override
  String get chatPersonaFinanceAdvisor => 'Finance Advisor';

  @override
  String get chatPersonaHealthCompanion => 'Health Companion';

  @override
  String get chatPersonaResearchAgent => 'Research Agent';

  @override
  String get chatPersonaCodingAgent => 'Coding Agent';

  @override
  String get chatPersonaDecisionAgent => 'Decision Agent';

  @override
  String get chatPersonaEngineer => 'Engineer';

  @override
  String chatHeaderStatus(String model, String status, String latency) {
    return 'Active • $model ($status) • ${latency}ms';
  }

  @override
  String get memoryForgotten => 'Memory forgotten';

  @override
  String get memoryForgottenLocally =>
      'Forgotten on this device. AURA will finish removing it from the server the next time it can reach it.';

  @override
  String memoryForgetFailed(String reason) {
    return 'Could not forget this memory. $reason';
  }

  @override
  String get memoryAddTitle => 'Remember this';

  @override
  String get projectsWelcomeBack => 'Welcome back,';

  @override
  String get projectsDefaultUserName => 'Aura User';

  @override
  String get projectsTitle => 'Projects';

  @override
  String get projectsSubtitle => 'Organize your work into projects';

  @override
  String get projectsNew => 'New Project';

  @override
  String get projectsEmptyTitle => 'No projects yet';

  @override
  String get projectsEmptyMessage => 'Create your first project to get started';

  @override
  String get projectsCreateTitle => 'Create Project';

  @override
  String get projectsTitleField => 'Title *';

  @override
  String get projectsDescriptionField => 'Description';

  @override
  String get projectsStatusField => 'Status';

  @override
  String get projectsSetTargetDate => 'Set target date (optional)';

  @override
  String projectsTarget(String date) {
    return 'Target: $date';
  }

  @override
  String get projectsCreate => 'Create';

  @override
  String projectsDue(String date) {
    return 'Due: $date';
  }

  @override
  String get projectsStatusActive => 'active';

  @override
  String get projectsStatusCompleted => 'completed';

  @override
  String get projectsStatusArchived => 'archived';

  @override
  String get projectsStatusOnHold => 'on hold';

  @override
  String get lifeHubFilterAll => 'All';

  @override
  String get lifeHubFilterTasks => 'Tasks';

  @override
  String get lifeHubFilterCalendar => 'Calendar';

  @override
  String get lifeHubFilterFinance => 'Finance';

  @override
  String get lifeHubFilterHealth => 'Health';

  @override
  String get lifeHubFilterProjects => 'Projects';

  @override
  String get lifeHubFilterGoals => 'Goals';

  @override
  String get lifeHubAgendaEmptyTitle => 'Nothing on the board';

  @override
  String get lifeHubAgendaEmptyMessage =>
      'Add a task, event, or log to see this week in one place.';

  @override
  String get lifeHubHealthLogTitle => 'Today’s health log';

  @override
  String lifeHubHealthLogWater(int ml) {
    return '$ml ml water';
  }

  @override
  String get lifeHubNoUpcomingEvents => 'No upcoming events';

  @override
  String get lifeHubProjectsEmptyMessage =>
      'Create a project to organize your work.';

  @override
  String get lifeHubGoalsEmptyTitle => 'No goals yet';

  @override
  String get lifeHubGoalsEmptyMessage =>
      'Create a goal to track your aspirations.';

  @override
  String lifeHubGoalProgress(int percent) {
    return '$percent% complete';
  }

  @override
  String get voiceLiveTranscript => 'Transcript';

  @override
  String get voiceLiveInterrupt => 'Interrupt';

  @override
  String get voiceLiveEndShort => 'End';

  @override
  String get voiceLiveUnsupported =>
      'Live voice is available on Android and iOS only';

  @override
  String get voiceLiveAudioUnavailable =>
      'Audio playback is unavailable on this device. Replies are shown as text only.';

  @override
  String get homeAskAuraLabel => 'Ask AURA anything';

  @override
  String get homeSendToAura => 'Send to AURA';

  @override
  String get homeInsightsLoadFailed => 'Could not load insights';

  @override
  String get homeInsightsLoadFailedMessage =>
      'Pull to refresh when you are back online.';

  @override
  String get homeRefreshInsights => 'Refresh insights';

  @override
  String get homeDismissInsight => 'Dismiss insight';

  @override
  String homeDueTask(String title) {
    return 'Task: $title';
  }

  @override
  String homeDueEvent(String title) {
    return 'Event: $title';
  }

  @override
  String homeDueOverdue(String item) {
    return '$item, overdue';
  }

  @override
  String get notificationsFailoverTitle => 'Server inference failover';

  @override
  String notificationsFailoverMessage(String model) {
    return 'AURA could not complete the request on $model and recorded a failover.';
  }

  @override
  String get notificationsRequestFailedTitle => 'Request failed';

  @override
  String notificationsRequestFailedMessage(String model) {
    return 'An AI request failed on $model.';
  }

  @override
  String get notificationsEmptyTitle => 'Nothing to report';

  @override
  String get notificationsEmptyMessage =>
      'You\'ll see AI failovers and request errors here.';

  @override
  String get notificationsLoadFailed => 'Couldn\'t load notifications';

  @override
  String get feedbackEmptyTitle => 'No corrections yet';

  @override
  String get feedbackEmptyMessage =>
      'Rate a Copilot answer to help AURA learn what you prefer.';

  @override
  String feedbackRated(int rating, String date) {
    return 'Rated $rating/5 · $date';
  }

  @override
  String modelsLastResponse(String ms) {
    return 'Last response in $ms ms';
  }

  @override
  String get modelsNoRequestsYet => 'No requests yet this session';

  @override
  String get modelsCheckAgain => 'Check again';

  @override
  String get modelsServerNote =>
      'Requests are processed on AURA’s servers. There is nothing to download or configure on this device.';

  @override
  String get paletteOpenDesktopIde => 'Open Desktop IDE';

  @override
  String get paletteSearchHint => 'Search AURA, or jump to a screen…';

  @override
  String get paletteGoTo => 'Go to';

  @override
  String get paletteNoMatches => 'No matches';

  @override
  String get hostdCodeCommandHardDenied =>
      'This command is blocked in every workspace because it could cause serious damage.';

  @override
  String get hostdCodeDestructivePathOutsideWorkspace =>
      'This command deletes or changes files outside the workspace, so it was refused, even though the workspace is trusted.';

  @override
  String get hostdCodeDestructiveAfterLeavingWorkspace =>
      'This command leaves the workspace folder and then deletes or changes files, so it was refused, even though the workspace is trusted.';

  @override
  String get hostdCodeUntrustedShellSyntax =>
      'An untrusted workspace only runs one simple read-only command: no chaining (&&, ;, |), redirection or substitution.';

  @override
  String get hostdCodeCommandNeedsApproval =>
      'This workspace isn\'t trusted, so this command is waiting for your approval.';

  @override
  String get hostdCodeCommandNotAllowlisted =>
      'This workspace isn\'t trusted and this command isn\'t a read-only one. Trust the workspace, or open the Desktop IDE to approve it.';

  @override
  String get hostdCodeWriteNeedsApproval =>
      'This workspace isn\'t trusted, so this file change is waiting for your approval.';

  @override
  String get hostdCodeProtectedGitHooks =>
      'Writing under .git/hooks is never allowed: a hook is a program Git runs on the next commit, checkout or push.';

  @override
  String get hostdCodeProtectedGitConfig =>
      'Writing to .git/config is never allowed: it can make Git run another program.';

  @override
  String get hostdCodeRootNotADirectory =>
      'That folder doesn\'t exist, or it isn\'t a folder.';

  @override
  String get hostdCodeRootIsFilesystemRoot =>
      'A whole drive can\'t be a workspace. Choose a project folder inside it instead.';

  @override
  String get hostdCodeRootDenylisted =>
      'This system folder can never be a workspace. Choose a project folder inside it instead.';

  @override
  String get hostdCodeOutsideWorkspace =>
      'That path is outside the workspace. Add it as its own workspace to use it.';

  @override
  String get hostdCodeUnauthorized =>
      'File access refused the request because its key didn\'t match. Stop it, start it again, and retry.';

  @override
  String hostdCodeInternalError(String detail) {
    return 'File access ran into a problem: $detail';
  }

  @override
  String get hostdCodeMissingParameter =>
      'The request to file access was missing something it needs. Update the app and try again.';

  @override
  String get hostdCodeUnknownAction =>
      'File access doesn\'t know this action. It may be out of date.';

  @override
  String get hostdCodeRootNotGranted =>
      'This folder isn\'t one of your workspaces anymore. Add it again and try again.';

  @override
  String get hostdCodePathNotFound => 'That file or folder doesn\'t exist.';

  @override
  String get hostdCodeFileNotUtf8 =>
      'This file isn\'t text, so it can\'t be shown here.';

  @override
  String get hostdCodeOperatorSecretRequired =>
      'Only the AURA window that started file access can do this. Press Stop, then Start from this window, and try again.';

  @override
  String get hostdCodeNotARegularFile =>
      'This isn\'t a regular file (it\'s a folder, pipe or device), so it can\'t be read or written here.';

  @override
  String get hostdCodeApprovalNotFound =>
      'This request was already answered or has expired.';

  @override
  String get hostdCodeNotAGitRepository =>
      'This folder isn\'t a Git repository.';

  @override
  String get hostdCodeGitOutputNotUtf8 =>
      'Git returned something that isn\'t text, so it can\'t be shown here.';

  @override
  String hostdCodeGitCommandFailed(String detail) {
    return 'Git failed: $detail';
  }

  @override
  String get hostdCodeUnknownDiagnosticsTool =>
      'File access doesn\'t know this diagnostics tool.';

  @override
  String get hostdCodeTaskNotFound =>
      'This agent task\'s workspace no longer exists.';

  @override
  String hostdCodePairingFailed(String detail) {
    return 'Couldn\'t start pairing with the server: $detail';
  }

  @override
  String get hostdCodeNoPairingSession =>
      'No pairing is in progress. Start pairing again.';

  @override
  String get hostdCodePairingEnded => 'Pairing ended before it was approved.';

  @override
  String get hostdCodeWorkspaceNotTrusted =>
      'This workspace isn\'t trusted. Trust it first to open a terminal or debugger here.';

  @override
  String hostdCodeTerminalStartFailed(String detail) {
    return 'Couldn\'t start the terminal: $detail';
  }

  @override
  String get hostdCodeTerminalHelperMissing =>
      'The terminal needs perl, which isn\'t installed or isn\'t on your PATH. Install the \"perl\" package, then restart the terminal.';

  @override
  String get hostdCodeTerminalLimitReached =>
      'This workspace already has as many terminals open as it can hold. Close one, then try again.';

  @override
  String hostdCodeDebugStartFailed(String detail) {
    return 'Couldn\'t start the debugger (debugpy): $detail';
  }

  @override
  String hostdCodeDebugUnreachable(String detail) {
    return 'The debugger (debugpy) started but couldn\'t be reached: $detail';
  }

  @override
  String get coreEngineerWorkspacesLoadFailed =>
      'Could not load your workspaces. Your work is not lost -- try again shortly.';

  @override
  String get voiceSocketUnavailable =>
      'Live voice is not available on this server.';

  @override
  String get voiceSocketTooMany =>
      'Live voice is already open on another device, or you have started it too often. Close it elsewhere or wait a few minutes, then try again.';

  @override
  String get voiceSocketBadRequest =>
      'The server could not start live voice with these settings.';

  @override
  String get voiceClientNothingSpeakable =>
      'Nothing in this reply can be read aloud.';

  @override
  String get voiceClientCouldNotRead => 'Could not read this reply aloud.';

  @override
  String get hostStatusRepairRequired => 'Re-pair required';

  @override
  String get engineeringDaemonRepairRequired =>
      'Re-pair required: the server no longer accepts this device';

  @override
  String knowledgeErrTooLarge(String kind, String limit) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'This PDF',
      'other': 'This document',
    });
    return '$_temp0 is larger than the server\'s $limit limit.';
  }

  @override
  String get knowledgeErrRateLimited =>
      'Too many uploads right now. Wait a minute, then try again.';

  @override
  String get knowledgeErrUnavailable =>
      'The knowledge library is unavailable right now. Try again later.';

  @override
  String knowledgeErrInProgress(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'this PDF',
      'other': 'this document',
    });
    return 'AURA is still saving $_temp0. Refresh in a moment before trying again.';
  }

  @override
  String knowledgeErrTimeout(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'this PDF',
      'other': 'this document',
    });
    return 'AURA is taking a long time with $_temp0. It may still be saved: refresh to check. Trying again will not add it twice.';
  }

  @override
  String get knowledgeErrNetwork =>
      'Could not reach AURA. Trying again will not add it twice.';

  @override
  String get knowledgeErrSignIn => 'Sign in again to continue.';

  @override
  String get knowledgeErrForbidden =>
      'You do not have permission to add documents.';

  @override
  String knowledgeErrServer(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'this PDF',
      'other': 'this document',
    });
    return 'AURA could not save $_temp0. Trying again will not add it twice.';
  }

  @override
  String knowledgeErrRejected(String kind, String reason) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'this PDF',
      'other': 'this document',
    });
    return 'Could not add $_temp0: $reason';
  }

  @override
  String get knowledgeAlreadyUnchanged =>
      'Already in your library, unchanged. Nothing new was saved.';

  @override
  String get knowledgeNotSavedQuarantined =>
      'Not saved: every passage was held back by the safety check.';

  @override
  String knowledgeNotSavedReason(String reason) {
    return 'Not saved ($reason).';
  }

  @override
  String get hostRepairExplanation =>
      'The server no longer accepts this device (expired, revoked, or your account lacks Engineer access). Pair again to reconnect.';

  @override
  String knowledgeDeleteFailedReason(String reason) {
    return 'Could not delete this document: $reason';
  }

  @override
  String get knowledgeDeleteUnreachable =>
      'Could not reach AURA to delete this document.';

  @override
  String get homeInsightDismissFailed =>
      'Could not dismiss this insight. Try again shortly.';

  @override
  String get engineerConsentTitle => 'The Engineer uses Claude, by Anthropic';

  @override
  String get engineerConsentBodyWhat =>
      'To work on your code, the Engineer sends what it reads and runs to Claude, an AI model run by Anthropic, a company outside AURA.';

  @override
  String get engineerConsentBodyIncludes =>
      'That includes the messages you send the Engineer, the contents of files it opens in folders you granted or repositories you connected, and the output of commands it runs — which can include anything those commands print.';

  @override
  String get engineerConsentBodyChoice =>
      'Nothing is sent until you agree. You can withdraw in Settings → Permissions at any time; the Engineer then stops until you agree again. Other AURA features are not affected.';

  @override
  String get engineerConsentAgree => 'Agree and continue';

  @override
  String get engineerConsentNotNow => 'Not now';

  @override
  String engineerConsentSaveFailed(String reason) {
    return 'Couldn’t save your answer. $reason';
  }

  @override
  String get engineerConsentUpdateTitle => 'Update AURA to use the Engineer';

  @override
  String get engineerConsentUpdateBody =>
      'The notice about what the Engineer sends to Anthropic has changed, and this version of the app can’t show the new one. Update the app to read it and continue.';

  @override
  String get engineerConsentUpdateOk => 'OK';

  @override
  String get engineerConsentNeededNotice =>
      'The Engineer didn’t run this: it needs your agreement before it sends anything to Anthropic. Nothing was sent to Anthropic.';

  @override
  String engineerLimitReached(String time) {
    return 'You’ve reached today’s Engineer limit. It resets at $time.';
  }

  @override
  String get engineerLimitReachedNoTime =>
      'You’ve reached today’s Engineer limit. Try again after it resets.';

  @override
  String get engineerConsentStatusTitle => 'Sharing code with Anthropic';

  @override
  String engineerConsentStatusOn(String date) {
    return 'Sharing code with Anthropic: on since $date';
  }

  @override
  String get engineerConsentStatusOnNoDate => 'Sharing code with Anthropic: on';

  @override
  String get engineerConsentStatusOff => 'Sharing code with Anthropic: off';

  @override
  String get engineerConsentStatusOnSubtitle =>
      'The Engineer sends what it reads and runs to Claude';

  @override
  String get engineerConsentStatusOffSubtitle =>
      'The Engineer asks before it sends anything';

  @override
  String get engineerConsentStatusLoading => 'Checking…';

  @override
  String get engineerConsentStatusError => 'Couldn’t check. Tap to try again.';

  @override
  String get engineerConsentWithdraw => 'Withdraw';

  @override
  String get engineerConsentWithdrawTitle =>
      'Stop sharing code with Anthropic?';

  @override
  String get engineerConsentWithdrawBody =>
      'The Engineer stops until you agree again. Other AURA features are not affected.';

  @override
  String get engineerConsentWithdrawn =>
      'Withdrawn. The Engineer will ask before it sends anything again.';

  @override
  String engineerConsentWithdrawFailed(String reason) {
    return 'Couldn’t withdraw. $reason';
  }

  @override
  String get desktopIdeUnavailableTitle =>
      'The desktop IDE isn\'t available on this platform yet';

  @override
  String get desktopIdeUnavailableBody =>
      'It runs in AURA on Windows and Linux. Everything else in AURA works here as usual.';

  @override
  String get desktopIdeUnavailableGoHome => 'Go to Home';

  @override
  String get hostdRemoteControlTitle =>
      'Allow control from my phone and the web';

  @override
  String get hostdRemoteControlExplanation =>
      'When on, the Engineer can work on this computer\'s granted folders from your phone or the web. Every change and command waits for your approval first, on that device or here. Turn it off here any time.';

  @override
  String get hostdRemoteControlConfirmTitle =>
      'Allow control from your phone and the web?';

  @override
  String get hostdRemoteControlConfirmBody =>
      'Anyone signed in to your AURA account on a phone or in a browser will be able to ask the Engineer to read, change and run commands in this computer\'s granted folders. Each change and command still waits for your approval, on that device or here. You can turn this off here at any time.';

  @override
  String get hostdRemoteControlConfirmAllow => 'Allow';

  @override
  String hostdRemoteControlFailed(String error) {
    return 'Could not change remote control: $error';
  }

  @override
  String get engineerDesktopFolderLabel => 'Folder on your computer';

  @override
  String get engineerDesktopCheckFailed => 'Couldn\'t check your computer';

  @override
  String get engineerDesktopRefresh => 'Check again';

  @override
  String get fileAccessTitle => 'File access';

  @override
  String get fileAccessOn => 'On';

  @override
  String get fileAccessOnWithApp => 'On, starts with AURA';

  @override
  String get fileAccessOff => 'Off';

  @override
  String get fileAccessAskTitle => 'Start file access when AURA opens?';

  @override
  String get fileAccessAskBody =>
      'AURA can then read and change files in the folders you shared, without you pressing Start each time. What needs your approval stays the same.\n\nYou can change this in Settings, Remote Control.';

  @override
  String get fileAccessAskAlways => 'Always';

  @override
  String get fileAccessAskOnce => 'Just this time';

  @override
  String get fileAccessWithAppTitle => 'Start file access when AURA opens';

  @override
  String get fileAccessWithAppNote =>
      'Closing AURA doesn\'t stop file access. Press Stop to turn it off: it then stays off until you press Start.';

  @override
  String fileAccessEndTurnedOff(String when) {
    return 'You turned it off on $when.';
  }

  @override
  String fileAccessEndClosed(String when) {
    return 'It closed on $when, and not from this app.';
  }

  @override
  String fileAccessEndCrashed(String when, int code) {
    return 'It crashed on $when (code $code).';
  }

  @override
  String fileAccessOtherCopy(String path) {
    return 'File access runs an older or different copy, which app updates don\'t replace: $path';
  }

  @override
  String get fileAccessUseBundled => 'Use the one that came with AURA';

  @override
  String get fileAccessUseBundledDone =>
      'File access now uses the copy that came with AURA.';

  @override
  String get phoneReadyIntro =>
      'Three things let your phone start sessions here.';

  @override
  String get phoneReadyDone => 'Your phone can start sessions here.';

  @override
  String get phoneReadyFolder => 'Shared folder';

  @override
  String phoneReadyFolderMore(String path, int count) {
    return '$path and $count more';
  }

  @override
  String get phoneReadyOpenFolder => 'Open a folder in AURA, then share it.';

  @override
  String get engineerComputerChecking => 'Checking…';

  @override
  String get engineerComputerReady => 'Ready';

  @override
  String get engineerComputerFileAccessOff => 'File access is off';

  @override
  String get engineerComputerControlOff => 'Phone control is off';

  @override
  String get engineerComputerNoFolder => 'No folder shared yet';

  @override
  String get engineerComputerIsOffline => 'Offline';

  @override
  String get engineerComputerStepStart =>
      'AURA is open on your computer. There, press Start next to “File access is off”.';

  @override
  String get engineerComputerStepControl =>
      'On your computer, open Settings, Remote Control and turn on “Allow control from my phone and the web”.';

  @override
  String get engineerComputerStepFolder =>
      'On your computer, open a folder in AURA and press “Share this folder”.';

  @override
  String get engineerComputerStepOpen =>
      'Open AURA on your computer, then check again.';

  @override
  String get engineerComputerStepPair =>
      'Pair your computer with this account to start sessions on it.';

  @override
  String get hostdCodeGitPushNeedsApproval =>
      'Any git push by the agent waits for your approval.';

  @override
  String get hostdCodeShellEscapeNeedsApproval =>
      'This command runs code from a string (like sh -c, eval or python -c), so even in a trusted folder it waits for your approval.';

  @override
  String get hostdCodePathOutsideTrustedFolder =>
      'This command reaches outside this trusted folder, so it waits for your approval.';

  @override
  String get hostdCodeRemoteCommandNeedsConfirmation =>
      'Commands sent from your phone or the web wait for your approval there first.';

  @override
  String get hostdCodeProtectedGitDirFile =>
      'Writing a .git file that points Git somewhere else is always refused.';

  @override
  String get hostdCodeRemoteControlDisabled =>
      'Remote control is off on this computer. Turn on \"Allow control from my phone and the web\" on the computer.';

  @override
  String get hostdCodeRemoteConfirmationRequired =>
      'Changes from your phone or the web must be approved there first.';

  @override
  String get hostdCodeInvalidTaskKey =>
      'File access didn\'t recognize this task. Update the app and try again.';

  @override
  String get hostdCodeIsolatedTaskUnresolved =>
      'Couldn\'t set up an isolated copy of the folder for this task.';

  @override
  String get hostdCodeInvalidOrigin =>
      'File access couldn\'t tell where this request came from, so it refused it. Update the app and try again.';

  @override
  String get hostdCodeSecretReadRemote =>
      'That looks like a file of secrets in a folder you haven\'t trusted, so it can\'t be read from your phone or the web. Read it from the desktop app, or trust the folder there.';

  @override
  String get hostdCodeUnknownTask =>
      'File access on this computer restarted during this task, so it no longer knows it. Ask again to start a new one.';

  @override
  String get hostdCodeDiagnosticsUntrusted =>
      'Problems runs only in trusted folders. Trust this folder to check it.';

  @override
  String get hostdCodeInvalidRequestBody =>
      'The request to file access wasn\'t in the form it expects. Update the app and try again.';

  @override
  String get gitInitBannerTitle => 'This folder isn\'t a git repository';

  @override
  String get gitInitBannerBody =>
      'The Engineer works in its own copy of the folder so every change can be reviewed and undone, and that needs git. Initialize git here to let it start.';

  @override
  String get gitInitButton => 'Initialize git here';

  @override
  String get gitInitButtonShort => 'Initialize git';

  @override
  String get gitInitConfirmTitle => 'Initialize git in this folder?';

  @override
  String gitInitConfirmBody(String path) {
    return 'This runs git init in $path and commits the folder\'s current files as a first commit, on this computer only. Files your .gitignore lists are left out; everything else — including files like .env — goes into that local commit, so add a .gitignore first if you need one.';
  }

  @override
  String get gitInitConfirmAction => 'Initialize';

  @override
  String get gitInitDone => 'Git is ready in this folder.';

  @override
  String gitInitFailed(String error) {
    return 'Couldn\'t initialize git: $error';
  }

  @override
  String get engineerDesktopNotGit =>
      'This folder isn\'t a git repository yet — the Engineer needs one to work on its own copy.';

  @override
  String get hostdCodeIsolationNeedsGit =>
      'This folder isn\'t a git repository, so the Engineer can\'t work on its own copy of it — use Initialize git here first.';

  @override
  String get hostdCodeAlreadyAGitRepo =>
      'This folder is already a git repository.';

  @override
  String hostdCodeGitInitFailed(String detail) {
    return 'Couldn\'t initialize git here: $detail';
  }

  @override
  String get hostdCodeApprovalQueueFull =>
      'Too many changes are waiting for your approval; answer some first.';

  @override
  String get chatApprovalAlreadyUsedNotice =>
      'You already approved this, and its answer was cut off. Check the result before asking again.';

  @override
  String get chatApprovalExpiredNotice => 'This approval expired. Ask again.';

  @override
  String get ideStatusRepairTooltip =>
      'The server no longer accepts this computer. Click to pair it again.';

  @override
  String get explorerRevealWindowsOnly =>
      'Reveal in filesystem is only supported on Windows for now';

  @override
  String get loginApple => 'Continue with Apple';

  @override
  String get loginEmail => 'Continue with email';

  @override
  String get emailFieldLabel => 'Email';

  @override
  String get passwordFieldLabel => 'Password';

  @override
  String get confirmPasswordFieldLabel => 'Confirm password';

  @override
  String get nameFieldLabel => 'Name';

  @override
  String get emailSignInAction => 'Sign in';

  @override
  String get emailCreateAccountAction => 'Create account';

  @override
  String get emailForgotPassword => 'Forgot password?';

  @override
  String get emailSwitchToRegister => 'New to AURA? Create an account';

  @override
  String get emailSwitchToSignIn => 'Already have an account? Sign in';

  @override
  String get emailSendReset => 'Send reset link';

  @override
  String get emailResetSent =>
      'If an account exists for that address, we\'ve sent a reset link.';

  @override
  String get emailInvalid => 'Enter a valid email address.';

  @override
  String get passwordTooShort => 'Use at least 8 characters.';

  @override
  String get passwordsDontMatch => 'The passwords don\'t match.';

  @override
  String get verifyEmailBanner =>
      'Check your inbox to verify your email. You\'ll need it to create or join a team.';

  @override
  String get verifyEmailResend => 'Resend';

  @override
  String get identityWrongCredentials =>
      'That email and password don\'t match an account.';

  @override
  String get identityEmailInUse =>
      'An account already uses this email. Sign in instead.';

  @override
  String get identityWeakPassword => 'Choose a stronger password.';

  @override
  String get identityInvalidEmail => 'That email address isn\'t valid.';

  @override
  String get identityNetwork =>
      'Couldn\'t reach the sign-in service. Check your connection.';

  @override
  String get identityDifferentMethod =>
      'This email already uses another sign-in method. Sign in with that method instead.';

  @override
  String get identityUnavailable =>
      'This sign-in method isn\'t available right now.';

  @override
  String get verifyEmailDone => 'I\'ve verified';

  @override
  String get workspaceTileTitle => 'Workspace';

  @override
  String get workspacePersonal => 'Personal';

  @override
  String get workspaceSwitcherTitle => 'Switch workspace';

  @override
  String get workspaceCreateTeam => 'Create a team';

  @override
  String get workspaceTeamSettings => 'Team settings';

  @override
  String get workspaceRoleOwner => 'Owner';

  @override
  String get workspaceRoleAdmin => 'Admin';

  @override
  String get workspaceRoleMember => 'Member';

  @override
  String get teamNameLabel => 'Team name';

  @override
  String get teamCreateAction => 'Create';

  @override
  String get teamMembersSection => 'Members';

  @override
  String get teamInvitesSection => 'Pending invites';

  @override
  String get teamYou => 'You';

  @override
  String get teamInviteAction => 'Invite';

  @override
  String get teamInviteEmailLabel => 'Email address';

  @override
  String get teamInviteSentTitle => 'Invite created';

  @override
  String teamInviteSentBody(String email) {
    return 'Send this link to $email. It works once and expires in a few days. If email is set up for AURA, we sent it too.';
  }

  @override
  String get teamCopyLink => 'Copy link';

  @override
  String get teamLinkCopied => 'Link copied';

  @override
  String get teamMakeAdmin => 'Make admin';

  @override
  String get teamMakeMember => 'Make member';

  @override
  String get teamMakeOwner => 'Make owner';

  @override
  String get teamRemove => 'Remove from team';

  @override
  String get teamRevokeInvite => 'Revoke';

  @override
  String teamMakeOwnerConfirm(String who) {
    return 'Make $who the owner? You\'ll become an admin, and only they can manage billing or delete the team.';
  }

  @override
  String teamRemoveConfirm(String who) {
    return 'Remove $who from the team?';
  }

  @override
  String get teamLeave => 'Leave team';

  @override
  String teamLeaveConfirm(String name) {
    return 'Leave $name? You\'ll lose access to its shared documents and chats.';
  }

  @override
  String get teamDelete => 'Delete team';

  @override
  String teamDeleteConfirm(String name) {
    return 'Delete $name for everyone? Its shared documents and chats are removed. This can\'t be undone.';
  }

  @override
  String get teamDeleteStoreWarningApple =>
      'This team\'s subscription was bought in the App Store. Deleting the team does not cancel it: Apple keeps charging you until you cancel it there. On your iPhone or iPad, open Settings, tap your name, then Subscriptions, and cancel AURA. We\'ll also email this to the team\'s billing address.';

  @override
  String get teamDeleteStoreWarningGoogle =>
      'This team\'s subscription was bought on Google Play. Deleting the team does not cancel it: Google keeps charging you until you cancel it there. In the Google Play app, tap your profile picture, then Payments & subscriptions, then Subscriptions, and cancel AURA. We\'ll also email this to the team\'s billing address.';

  @override
  String get teamReadOnlyNote =>
      'Only the owner and admins can invite or change members.';

  @override
  String get planTitle => 'Plan and usage';

  @override
  String planMessages(String used, String allowed) {
    return 'Messages this month: $used of $allowed';
  }

  @override
  String planResets(String date) {
    return 'Resets on $date';
  }

  @override
  String planSeats(String seats) {
    return 'Seats: $seats';
  }

  @override
  String planSubscriptionStatus(String status) {
    return 'Subscription: $status';
  }

  @override
  String planPaidThrough(String date) {
    return 'Paid through $date';
  }

  @override
  String planGraceUntil(String date) {
    return 'Full access until $date, then the Free plan';
  }

  @override
  String get planPaymentsSection => 'Payments';

  @override
  String get planUpgradeSection => 'Upgrade';

  @override
  String get planUpgradePro => 'Get Pro';

  @override
  String get planUpgradeTeam => 'Get Team';

  @override
  String get planSeatsLabel => 'Seats';

  @override
  String get planNameFree => 'Free';

  @override
  String get planNamePro => 'Pro';

  @override
  String get planNameTeam => 'Team';

  @override
  String get planSeatsInvalid => 'Enter a whole number of seats, 1 or more.';

  @override
  String get subscriptionStatusPending => 'Awaiting payment';

  @override
  String get subscriptionStatusActive => 'Active';

  @override
  String get subscriptionStatusPastDue => 'Payment overdue';

  @override
  String get subscriptionStatusGrace => 'In grace period';

  @override
  String get subscriptionStatusCanceled => 'Canceled';

  @override
  String get subscriptionStatusExpired => 'Expired';

  @override
  String get planTeamNotInApp => 'Team plans can\'t be bought in this app.';

  @override
  String planStoreBuy(String price) {
    return 'Upgrade to Pro · $price';
  }

  @override
  String get planStoreWaiting => 'Purchase received. Activating your plan…';

  @override
  String get planStorePending =>
      'Purchase received. Your plan will update in a few minutes.';

  @override
  String get planStoreManage => 'Manage subscription';

  @override
  String get planStoreOtherDevice =>
      'Your subscription is managed in your other device\'s app store.';

  @override
  String get planStoreElsewhere =>
      'This subscription is managed in the App Store or Google Play.';

  @override
  String get planFawryActive => 'You already have a subscription.';

  @override
  String get planStoreFailed => 'The purchase didn\'t go through.';

  @override
  String get planOwnerOnly => 'Only the workspace owner can change the plan.';

  @override
  String get planCancel => 'Cancel subscription';

  @override
  String get planCancelConfirm =>
      'Cancel the subscription? You keep your plan until the end of what you paid for.';

  @override
  String get checkoutTitle => 'Pay with Fawry';

  @override
  String checkoutReference(String reference) {
    return 'Reference number: $reference';
  }

  @override
  String checkoutAmount(String amount) {
    return 'Amount: $amount';
  }

  @override
  String checkoutExpires(String date) {
    return 'Pay before $date';
  }

  @override
  String get checkoutHowTo =>
      'Pay at any Fawry outlet, from your mobile wallet, or in the myFawry app using this reference number. Your plan starts as soon as the payment arrives.';

  @override
  String get checkoutCardTitle => 'Pay by card or wallet';

  @override
  String get checkoutCardHowTo =>
      'Open the secure payment page from Paymob to pay by bank card or mobile wallet. Your plan starts as soon as the payment arrives.';

  @override
  String get checkoutOpenPage => 'Open payment page';

  @override
  String get checkoutOpenFailed =>
      'The payment page could not be opened. Check your browser and try again.';

  @override
  String planPaymentWaiting(String amount) {
    return 'A payment of $amount is waiting to be completed.';
  }

  @override
  String get seePlans => 'See plans';

  @override
  String get inviteAcceptTitle => 'Join a team';

  @override
  String get inviteAcceptBody => 'You\'ve been invited to join a team on AURA.';

  @override
  String get inviteAcceptAction => 'Join';

  @override
  String inviteAccepted(String name) {
    return 'You joined $name';
  }

  @override
  String get inviteInvalid =>
      'This invite is no longer valid. Ask for a new one.';

  @override
  String get inviteNeedsVerifiedEmail =>
      'Verify your email address first, then open the link again.';

  @override
  String get shareWithTeam => 'Share with team';

  @override
  String sharedWithTeam(String name) {
    return 'Shared with $name';
  }

  @override
  String get teamChatsTitle => 'Team chats';

  @override
  String get teamChatsEmpty => 'No chats have been shared with this team yet.';

  @override
  String teamChatsSharedBy(String who) {
    return 'Shared by $who';
  }

  @override
  String get teamChatsUnshare => 'Unshare';

  @override
  String get teamChatsTooMany =>
      'You\'ve shared the most chats allowed. Unshare one first.';

  @override
  String get accountOnWebTitle => 'Managed in the web app';

  @override
  String get accountOnWebMessage =>
      'This app signs in through your browser. Manage sign-in methods and two-step verification in the web app or on your phone.';

  @override
  String get accountOnWebOpen => 'Open the web app';

  @override
  String get profileSignInMethods => 'Password and sign-in methods';

  @override
  String get signInMethodsTitle => 'Sign-in methods';

  @override
  String get signInMethodsSubtitle => 'Google, Apple, email';

  @override
  String get signInMethodLinked => 'Connected';

  @override
  String get signInMethodLink => 'Connect';

  @override
  String get signInMethodInUse =>
      'That sign-in already belongs to another AURA account.';

  @override
  String get signInMethodLinkedDone => 'Sign-in method connected';

  @override
  String get legalAgreePrefix => 'By continuing you agree to the';

  @override
  String get legalTerms => 'Terms of Service';

  @override
  String get legalPrivacy => 'Privacy Policy';

  @override
  String get legalRefund => 'Refund Policy';

  @override
  String get deleteBlockedTitle => 'You own a team';

  @override
  String get deleteBlockedBody =>
      'Before deleting your account, make someone else the owner of these teams, or delete them:';

  @override
  String get shareNothing => 'This chat has nothing to share yet.';

  @override
  String shareConfirm(String name) {
    return 'Share a copy of this chat with $name? Everyone in the team can read it.';
  }

  @override
  String get twoStepTitle => 'Two-step verification';

  @override
  String get twoStepSignInBody => 'Enter the code from your authenticator app.';

  @override
  String get twoStepCodeLabel => '6-digit code';

  @override
  String get twoStepVerify => 'Verify';

  @override
  String get twoStepWrongCode =>
      'That code didn\'t match. Use the newest code from your authenticator app.';

  @override
  String get twoStepUnsupported =>
      'This account\'s second sign-in step isn\'t supported in this app. Contact support to reset it.';

  @override
  String get identityReauthRequired =>
      'For your security, sign out and sign in again, then try once more.';

  @override
  String get identityWrongCode => 'That code didn\'t match.';

  @override
  String get twoStepIntro =>
      'Add a code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…) to every sign-in.';

  @override
  String get twoStepVerifyEmailFirst =>
      'Verify your email address first, then come back to turn this on.';

  @override
  String get twoStepSetUp => 'Set up';

  @override
  String get twoStepScanOrEnter =>
      'Add this key to your authenticator app, then type the 6-digit code it shows.';

  @override
  String get twoStepOpenApp => 'Open in authenticator app';

  @override
  String get twoStepCopyKey => 'Copy key';

  @override
  String get twoStepOn =>
      'On: sign-ins ask for a code from your authenticator app.';

  @override
  String get twoStepTurnOff => 'Turn off';

  @override
  String get twoStepTurnOffConfirm =>
      'Sign-ins will no longer ask for a code. Turn off two-step verification?';

  @override
  String get twoStepEnabled => 'Two-step verification is on.';

  @override
  String get twoStepNoApp =>
      'No authenticator app opened it. Copy the key into your authenticator app instead.';

  @override
  String get twoStepAuthenticatorApp => 'Authenticator app';

  @override
  String get loginBrowserHandoff =>
      'Continue in your browser — Google, Apple or email';

  @override
  String coreDesktopSignInBrowserError(String error) {
    return 'The browser sign-in reported an error: $error';
  }

  @override
  String get coreDesktopSignInNoSession =>
      'The AURA server did not return a session.';

  @override
  String get desktopSignInTitle => 'Sign in to the AURA desktop app';

  @override
  String get desktopSignInSubtitle =>
      'Choose how to sign in. When you\'re done, this tab hands the sign-in back to the desktop app.';

  @override
  String get desktopSignInSharedComputer =>
      'AURA signs you out of this browser again once the desktop app has your sign-in.';

  @override
  String get desktopSignInWorking => 'Finishing sign-in…';

  @override
  String get desktopSignInDone =>
      'Signed in. Returning you to the AURA desktop app…';

  @override
  String get desktopSignInDoneHint =>
      'If the desktop app did not pick it up, use the button above (it works once and expires in a minute), or start again from the desktop app. You can close this tab afterwards.';

  @override
  String get desktopSignInInvalidLink =>
      'This sign-in link isn\'t valid. Start again from the AURA desktop app: choose \"Continue in your browser\" on its sign-in screen.';

  @override
  String get desktopSignInWebOnly =>
      'This page is for a web browser. In the desktop app, choose \"Continue in your browser\" on the sign-in screen and it opens this page for you.';

  @override
  String get desktopSignInGoToLogin => 'Go to sign-in';

  @override
  String get desktopSignInServerUnreachable =>
      'Couldn\'t reach the AURA server. Check your connection and try again.';

  @override
  String desktopSignInServerFailed(int status) {
    return 'The AURA server couldn\'t hand this sign-in to the desktop app (HTTP $status).';
  }

  @override
  String get desktopSignInNoIdentityToken =>
      'The sign-in service returned no identity token for this account. Try again.';

  @override
  String get desktopSignInReturnFailed =>
      'Couldn\'t go back to the desktop app. Make sure it\'s still waiting for you, then start again from it.';

  @override
  String get chatToolAsksApproval => 'Asks for your approval before it runs';

  @override
  String get chatToolChangesThings =>
      'This action changes things outside the chat.';

  @override
  String get engineeringTasksTooltip => 'Builds';

  @override
  String get engineeringRunSearchTooltip => 'Search runs';

  @override
  String get engineeringUsageTooltip => 'Usage and cost';

  @override
  String get agentTasksTitle => 'Builds';

  @override
  String get agentTasksGoalHint => 'Describe the task for the agent';

  @override
  String get agentTasksSend => 'Send task';

  @override
  String get agentTasksWaiting => 'Waiting to send';

  @override
  String get agentTasksSending => 'Sending…';

  @override
  String get agentTasksNotSent => 'Not sent';

  @override
  String agentTasksRetryingIn(int count) {
    return 'Attempt $count failed. Will retry on its own.';
  }

  @override
  String get agentTasksQueuedOffline =>
      'Saved. It will be sent when you are back online.';

  @override
  String get agentTasksSentSnack => 'Task sent.';

  @override
  String get agentTasksAlreadySentSnack =>
      'That task had already been received. Nothing was run twice.';

  @override
  String get agentTasksNotSentSnack =>
      'The server refused this task. See the reason on the list.';

  @override
  String get agentTasksQueueFull =>
      'Too many unsent tasks. Wait for some to be sent or dismiss them.';

  @override
  String get agentTasksRetryNow => 'Retry now';

  @override
  String get agentTasksDismiss => 'Dismiss';

  @override
  String get agentTasksSendAgain => 'Send again as a new task';

  @override
  String get agentTasksSentTitle => 'Recent builds';

  @override
  String get agentTasksNoneYet => 'No tasks yet';

  @override
  String get agentTasksNoneYetMessage =>
      'Tasks you send show up here with their status.';

  @override
  String get agentTasksConflict =>
      'This request was already used with different contents, so it was not sent.';

  @override
  String get agentTaskStatusQueued => 'Queued';

  @override
  String get agentTaskStatusRunning => 'Running';

  @override
  String get agentTaskReview => 'Review and approve';

  @override
  String get agentTaskReviewTitle => 'This task is waiting for your approval';

  @override
  String get agentTaskReviewNothingPending =>
      'It is not waiting on anything any more.';

  @override
  String get agentTaskReviewLater => 'Not now';

  @override
  String get agentTaskApprove => 'Approve and run';

  @override
  String get agentTaskCancelTask => 'Cancel task';

  @override
  String get agentTaskStatusAwaitingApproval => 'Needs your approval';

  @override
  String get agentTaskStatusSucceeded => 'Done';

  @override
  String get agentTaskStatusFailed => 'Failed';

  @override
  String get agentTaskStatusCancelled => 'Cancelled';

  @override
  String get runSearchTitle => 'Run history';

  @override
  String get runSearchHint => 'Search by agent, status or tool';

  @override
  String get runSearchButton => 'Search';

  @override
  String runSearchResults(int count) {
    return '$count runs';
  }

  @override
  String get runSearchEmpty => 'No runs match';

  @override
  String get runSearchEmptyMessage =>
      'Try a different word, or clear the search to see the newest runs.';

  @override
  String get runStatusFailed => 'Failed';

  @override
  String get runStatusCompleted => 'Completed';

  @override
  String get runStatusPartial => 'Partly done';

  @override
  String get runStatusRunning => 'Running';

  @override
  String get runStatusAwaitingApproval => 'Needs approval';

  @override
  String get runStatusBudgetExhausted => 'Stopped at its limit';

  @override
  String runSummaryLine(int steps, int tools) {
    return '$steps plan steps, $tools tool calls';
  }

  @override
  String get runTimelineTitle => 'Run timeline';

  @override
  String get runTimelineNoSteps => 'No steps were recorded for this run.';

  @override
  String runTimelineIteration(int n) {
    return 'Pass $n';
  }

  @override
  String get runRetentionNote =>
      'Task records are kept for 7 days, run history for 90 days.';

  @override
  String get runTimelineStepFailed => 'Failed';

  @override
  String get runMetricElapsed => 'Elapsed';

  @override
  String get runMetricTokens => 'Tokens';

  @override
  String get runMetricToolCalls => 'Tool calls';

  @override
  String get runMetricIterations => 'Passes';

  @override
  String runStopReason(String reason) {
    return 'Stopped: $reason';
  }

  @override
  String runBudgetExhausted(String budget) {
    return 'Budget used up: $budget';
  }

  @override
  String runRetryOf(String run) {
    return 'Retry of run $run';
  }

  @override
  String runSeconds(String seconds) {
    return '$seconds s';
  }

  @override
  String usageCostValue(String amount) {
    return '$amount USD';
  }

  @override
  String get hostdCodeProtectedGitInternals =>
      'Writing inside .git (HEAD, the index, refs, objects) is never allowed: it can corrupt the repository. Use Git commands instead.';

  @override
  String get webDaemonUnavailableTitle => 'Pair a computer in the desktop app';

  @override
  String get webDaemonUnavailableMessage =>
      'A browser can\'t run the AURA desktop daemon. Install the desktop app on your computer and pair it there. Once it\'s paired, turn on remote control and the Engineer can use it from here.';

  @override
  String get phoneDaemonUnavailableMessage =>
      'A phone can\'t run the AURA desktop daemon. Install the desktop app on your computer and pair it there. Once it\'s paired, turn on remote control and the Engineer can use it from here.';

  @override
  String get webGetDesktopApp => 'Get the desktop app';

  @override
  String get webManageDevices => 'Manage paired devices';

  @override
  String get webYouPaneTitle => 'Choose a page';

  @override
  String get webYouPaneMessage =>
      'Pick a setting or tool from the list to open it here.';

  @override
  String get webEngineerPaneTitle => 'Choose a run';

  @override
  String get webEngineerPaneMessage =>
      'Pick a run from the list to see its status, branch and output.';

  @override
  String get chatConfirmDetails => 'Details';

  @override
  String get chatRiskAdvisory =>
      'Automatic check: a missing warning does not mean it is safe.';

  @override
  String get chatRiskLevelHigh => 'High risk';

  @override
  String get chatRiskLevelMedium => 'Medium risk';

  @override
  String get chatRiskLevelLow => 'Low risk';

  @override
  String get chatRiskCommand => 'Risky command';

  @override
  String get chatRiskSensitiveFile => 'Secret file';

  @override
  String get chatRiskMigration => 'Database schema';

  @override
  String get chatRiskPipeline => 'Build or deploy config';

  @override
  String get chatRiskDeployment => 'Deployment';

  @override
  String get chatRiskRemoteWrite => 'Writes to a remote';

  @override
  String get chatRiskLargeChange => 'Large change';

  @override
  String get agentStopAllTitle => 'Stop all agent activity';

  @override
  String get agentStopAllMessage =>
      'This stops everything your agent is doing right now, on this server and on your paired computer. Queued, scheduled and waiting tasks are cancelled too, including ones waiting for your approval. Nothing already finished is undone.';

  @override
  String get agentStopAllConfirm => 'Stop now';

  @override
  String agentStopAllDone(int turns, int sessions) {
    return 'Stopped $turns running turn(s) and closed $sessions computer session(s).';
  }

  @override
  String agentStopAllDoneTasks(int turns, int sessions, int tasks) {
    return 'Stopped $turns running turn(s), closed $sessions computer session(s) and cancelled $tasks task(s).';
  }

  @override
  String agentStopAllTasksFailed(int failed) {
    return '$failed task(s) could not be cancelled. Open the task list and cancel them one by one.';
  }

  @override
  String get agentStopAllNothing => 'Nothing was running.';

  @override
  String get agentPauseTooltip => 'Pause the agent';

  @override
  String get agentResumeTooltip => 'Resume the agent';

  @override
  String get agentRedirectTooltip => 'Send the agent a new instruction';

  @override
  String get agentRedirectTitle => 'Tell the agent something new';

  @override
  String get agentRedirectHint =>
      'e.g. leave the migrations alone and fix only the test';

  @override
  String get agentRedirectSend => 'Send';

  @override
  String get agentPauseDone =>
      'Paused. It holds before its next step; it carries on by itself after 15 minutes.';

  @override
  String get agentResumeDone => 'Resumed.';

  @override
  String get agentRedirectDone =>
      'Sent. The agent replans with it before its next step.';

  @override
  String get agentControlNothing => 'Nothing is running on this server.';

  @override
  String get agentStopAllSignalled =>
      'Nothing was running on the server that answered; the stop was also sent to the other server workers.';

  @override
  String get notifApprovalPendingTitle => 'Approval needed';

  @override
  String get notifApprovalPendingMessage =>
      'A tool call is waiting for your approval.';

  @override
  String get notifRunFailedTitle => 'An agent run didn\'t finish';

  @override
  String get notifRunFailedMessage =>
      'Open Engineer\'s run history to see what happened.';

  @override
  String get notifPaymentReceivedTitle => 'Payment received';

  @override
  String get notifPaymentReceivedMessage =>
      'Your subscription payment was applied.';

  @override
  String get notifRenewalDueTitle => 'Renewal coming up';

  @override
  String get notifRenewalDueMessage => 'Your plan renews soon.';

  @override
  String get notifPaymentPastDueTitle => 'Payment missed';

  @override
  String get notifPaymentPastDueMessage =>
      'Pay before the grace period ends to keep your plan.';

  @override
  String get notifUsageLimitReachedTitle => 'Plan limit reached';

  @override
  String get notifUsageLimitReachedMessage =>
      'You\'ve used your plan\'s allowance for now.';

  @override
  String get notifUnknownTitle => 'New notification';

  @override
  String get notifUnknownMessage => 'Update the app to see the details.';

  @override
  String get notifAgentPausedTitle => 'An agent was paused';

  @override
  String get notifAgentPausedMessage =>
      'It failed several times in a row, so it stopped running by itself.';

  @override
  String get notifChatReplyTitle => 'New reply';

  @override
  String get notifChatReplyMessage =>
      'AURA answered in a session on your computer.';

  @override
  String get notifSessionFinishedTitle => 'Session finished';

  @override
  String get notifSessionFinishedMessage => 'Open it to see what was done.';

  @override
  String get notifSessionFailedTitle => 'Session failed';

  @override
  String get notifSessionFailedMessage => 'Open it to see what went wrong.';

  @override
  String get notifMembershipEndedTitle => 'You are no longer in a team';

  @override
  String get notifMembershipEndedMessage =>
      'Your waiting tasks that used the team were cancelled.';

  @override
  String get alertsOff => 'Alerts are off on this phone.';

  @override
  String get alertsTurnOn => 'Turn on alerts';

  @override
  String get alertsOn => 'Alerts are on for this phone.';

  @override
  String get alertsSendTest => 'Send a test alert';

  @override
  String get alertsWaiting =>
      'This phone is ready, but AURA is not sending alerts yet. They appear in the app.';

  @override
  String get alertsNotRegistered =>
      'Alerts are allowed, but AURA could not be reached to set them up.';

  @override
  String get alertsTestSent => 'Test alert sent.';

  @override
  String get alertsTestTooSoon =>
      'One was sent a moment ago. Wait a few seconds.';

  @override
  String get alertsTestFailed => 'The test alert could not be sent. Try again.';

  @override
  String get alertsAll => 'All alerts on your phones';

  @override
  String get alertsAllHelp =>
      'Off keeps everything in the app and sends nothing to your phones.';

  @override
  String get alertsReplies => 'Replies';

  @override
  String get alertsRepliesHelp =>
      'AURA answered in a session on your computer.';

  @override
  String get alertsSwitchedOff =>
      'This phone is ready. You have switched all alerts off below.';

  @override
  String get coreEngineerWorkspaceStart => 'Start';

  @override
  String get coreEngineerWorkspaceStop => 'Stop';

  @override
  String get coreEngineerWorkspaceRestart => 'Restart';

  @override
  String get coreEngineerWorkspaceStarted => 'Workspace started.';

  @override
  String get coreEngineerWorkspaceStopped =>
      'Workspace stopped. Its files are kept.';

  @override
  String get coreEngineerWorkspaceAlready => 'It was already in that state.';

  @override
  String get coreEngineerWorkspaceCapacity =>
      'The server is at its limit for running workspaces. Try again in a moment, or stop another workspace.';

  @override
  String get coreEngineerWorkspaceActionFailed =>
      'Could not change that workspace.';

  @override
  String coreEngineerWorkspacePausedMine(String repos) {
    return 'Paused to make room: $repos';
  }

  @override
  String coreEngineerWorkspaceDisk(String used, String quota, String percent) {
    return 'Disk: $used of $quota ($percent%)';
  }

  @override
  String get coreEngineerWorkspaceDiskFull =>
      'Disk is full. Free space or delete the workspace.';

  @override
  String get knowledgeUploadFileInstead => 'Upload a file instead';

  @override
  String get knowledgeGraphTitle => 'Knowledge graph';

  @override
  String get knowledgeGraphOpen => 'Knowledge graph';

  @override
  String get knowledgeGraphSearchHint => 'Search people, places, things…';

  @override
  String get knowledgeGraphLoadFailed => 'Couldn\'t load the knowledge graph';

  @override
  String get knowledgeGraphOffTitle => 'The knowledge graph is off';

  @override
  String get knowledgeGraphOffMessage =>
      'This server isn\'t building a graph from your documents.';

  @override
  String get knowledgeGraphEmptyTitle => 'Nothing here yet';

  @override
  String get knowledgeGraphEmptyMessage =>
      'As AURA reads your documents, the people, places and things in them show up here.';

  @override
  String knowledgeGraphMentions(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count mentions',
      one: '1 mention',
    );
    return '$_temp0';
  }

  @override
  String knowledgeGraphLinks(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count links',
      one: '1 link',
    );
    return '$_temp0';
  }

  @override
  String knowledgeGraphAliases(String names) {
    return 'Also known as: $names';
  }

  @override
  String knowledgeGraphSources(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'From $count documents',
      one: 'From 1 document',
    );
    return '$_temp0';
  }

  @override
  String get knowledgeGraphNoRelations => 'No links to other things yet.';

  @override
  String get chatPlanFeedbackAction => 'Request changes';

  @override
  String get chatPlanFeedbackHint =>
      'What should change? e.g. “do the migration first, skip the docs step”';

  @override
  String get chatPlanFeedbackSend => 'Send';

  @override
  String get chatPlanFeedbackRevised =>
      'Plan updated. Review it, then confirm.';

  @override
  String get chatPlanFeedbackApproved =>
      'That reads as an approval. Press Confirm to run the plan.';

  @override
  String get chatPlanFeedbackUnchanged =>
      'Your note didn\'t change the plan. It is still waiting for you.';

  @override
  String get chatPlanFeedbackExpired =>
      'This plan has expired or was already used. Ask again to get a new one.';

  @override
  String get chatPlanFeedbackNotRevisable =>
      'The plan can\'t be revised any more. You can still confirm or cancel it.';

  @override
  String get chatPlanFeedbackFailed => 'Couldn\'t send your note. Try again.';

  @override
  String get chatAttachDocument => 'Add a document to Knowledge';

  @override
  String get chatDocumentUploading => 'Uploading document';

  @override
  String chatDocumentResult(String name, String message) {
    return '$name: $message';
  }

  @override
  String get accountDetailsTitle => 'Your details';

  @override
  String get accountDisplayNameLabel => 'Display name';

  @override
  String get accountSave => 'Save';

  @override
  String get accountSaved => 'Your details are saved.';

  @override
  String get accountChangePassword => 'Change password';

  @override
  String get accountPasswordCurrent => 'Current password';

  @override
  String get accountPasswordNew => 'New password';

  @override
  String get accountPasswordConfirm => 'Confirm new password';

  @override
  String get accountPasswordRules =>
      'At least 12 characters, with upper and lower case letters, a digit and a symbol.';

  @override
  String get accountPasswordMismatch => 'The new passwords do not match.';

  @override
  String get accountPasswordWeak =>
      'That password is too weak. It needs at least 12 characters, with upper and lower case letters, a digit and a symbol.';

  @override
  String get accountPasswordWrongCurrent =>
      'The current password is not right.';

  @override
  String get accountPasswordNotEnabled =>
      'This account signs in without a password, so there is none to change. Add one under Sign-in methods.';

  @override
  String get accountPasswordUnavailable =>
      'Password changes are not available on this server right now.';

  @override
  String get accountPasswordTooMany =>
      'Too many attempts. Try again in a few minutes.';

  @override
  String get accountPasswordFailed =>
      'The password was not changed. Try again in a minute.';

  @override
  String get accountPasswordChanged =>
      'Your password is changed. Sign in again on each of your devices.';

  @override
  String get modelPrefsTitle => 'Model preferences';

  @override
  String get modelPrefsExplainer =>
      'Choose how your chats are routed. Which model may see your content is still decided by how sensitive it is; these preferences work inside those limits.';

  @override
  String get modelPrefsPolicyLabel => 'Routing';

  @override
  String modelPrefsPolicyDefault(String policy) {
    return 'Server default ($policy)';
  }

  @override
  String get modelPolicyLocalFirst => 'Local first';

  @override
  String get modelPolicyCheapest => 'Cheapest';

  @override
  String get modelPolicyFastest => 'Fastest';

  @override
  String get modelPolicyQualityFirst => 'Best quality';

  @override
  String get modelPolicyBalanced => 'Balanced';

  @override
  String get modelPrefsRequireLocal =>
      'Only use models on this server\'s own hardware';

  @override
  String get modelPrefsRequireLocalNone =>
      'No local model is configured on this server, so this cannot be turned on.';

  @override
  String get modelPrefsReset => 'Reset to defaults';

  @override
  String get modelPrefsSaved => 'Preferences saved.';

  @override
  String get modelsCatalogTitle => 'Models on this server';

  @override
  String get modelsCatalogEmpty => 'This server lists no models.';

  @override
  String get modelLocal => 'Self-hosted';

  @override
  String get modelThirdParty => 'Hosted by a third party';

  @override
  String get modelUnavailable => 'Not answering right now';

  @override
  String get modelTrainsOnPrompts => 'May train on prompts';

  @override
  String get usageNotMetered => 'Your account has no usage limits.';

  @override
  String get accountDataTitle => 'Your data';

  @override
  String get accountDataExplainer =>
      'Download what this server keeps about you: your custom agents, settings, notifications, approvals, memories and the titles of your documents. Chat history is encrypted on your devices and is not in the file.';

  @override
  String get accountDataDownload => 'Download my data';

  @override
  String accountDataSaved(String fileName) {
    return 'Saved $fileName.';
  }

  @override
  String get accountDataTooSoon =>
      'You downloaded your data a moment ago. Try again later.';

  @override
  String get engineerPrefsTitle => 'Engineer preferences';

  @override
  String get settingsEngineerPrefsSubtitle =>
      'How much it asks, and lessons to review';

  @override
  String get reviewProfileTitle => 'How much the Engineer asks';

  @override
  String get reviewProfileExplainer =>
      'Choose when the Engineer stops to ask before it changes something. It always asks when what it read could be untrusted, and for tasks started from another device.';

  @override
  String get reviewProfileStrict => 'Strict';

  @override
  String get reviewProfileStrictHelp =>
      'Asks before every change, and never uses network tools.';

  @override
  String get reviewProfileStandard => 'Standard';

  @override
  String get reviewProfileStandardHelp =>
      'Asks before changes that write, send or delete.';

  @override
  String get reviewProfileAutonomous => 'Autonomous';

  @override
  String get reviewProfileAutonomousHelp =>
      'Acts without asking where that is safe. It still asks whenever a tool requires it.';

  @override
  String get reviewProfileAutonomousOff => 'Not enabled on this server.';

  @override
  String reviewProfileRunsAs(String chosen, String effective) {
    return 'You chose $chosen, which this server has not enabled, so the Engineer works as $effective.';
  }

  @override
  String get reviewProfileSaved => 'Saved. New Engineer turns use it.';

  @override
  String get lessonsTitle => 'Lessons waiting for you';

  @override
  String get lessonsExplainer =>
      'After a task, the Engineer notes what it learned. A lesson is used only after you approve it.';

  @override
  String get lessonsEmpty => 'No lessons are waiting.';

  @override
  String get lessonsUnavailable => 'Lessons are not available on this server.';

  @override
  String get lessonApprove => 'Approve';

  @override
  String get lessonReject => 'Discard';

  @override
  String get lessonApproved => 'Approved. The Engineer will remember it.';

  @override
  String get lessonRejected => 'Discarded.';

  @override
  String lessonExpires(String date) {
    return 'Discarded on $date unless you approve it.';
  }

  @override
  String get customAgentsTitle => 'Custom agents';

  @override
  String get customAgentsExplainer =>
      'Your own versions of AURA\'s assistants: a name, an extra instruction, and how far they may go. Each one runs on a built-in assistant and can only narrow it. Pick one in chat like any other assistant.';

  @override
  String get customAgentsEmpty => 'You have no custom agents yet.';

  @override
  String get customAgentNew => 'New agent';

  @override
  String get customAgentEditTitle => 'Edit agent';

  @override
  String get customAgentEdit => 'Edit';

  @override
  String get customAgentDuplicate => 'Duplicate';

  @override
  String get customAgentActions => 'Actions';

  @override
  String get customAgentName => 'Name';

  @override
  String get customAgentNameRequired => 'Give the agent a name.';

  @override
  String get customAgentNameTaken =>
      'You already have an agent with this name.';

  @override
  String get customAgentDescription => 'Description';

  @override
  String get customAgentBase => 'Built on';

  @override
  String customAgentBuiltOn(String base) {
    return 'Built on $base';
  }

  @override
  String get customAgentInstruction => 'Instructions';

  @override
  String get customAgentInstructionHint =>
      'For example: answer in short bullet points, and always cite the document you used.';

  @override
  String get customAgentRisk => 'Most sensitive data its tools may reach';

  @override
  String customAgentRiskSameAs(String base) {
    return 'Same as $base';
  }

  @override
  String customAgentToolsTitle(int on, int total) {
    return 'Tools ($on of $total on)';
  }

  @override
  String get customAgentToolsHint =>
      'Switch off tools this agent should not use. It can only use tools its base agent has.';

  @override
  String get customAgentToolsAllOn => 'Turn all on';

  @override
  String get customAgentToolNotSetUp => 'Not set up on this server';

  @override
  String get customAgentToolNotPermitted => 'Not included in your plan or role';

  @override
  String customAgentToolsTooMany(int max) {
    return 'An agent can keep at most $max tools. Switch more off.';
  }

  @override
  String get riskCeilingPublic => 'Public information only';

  @override
  String get riskCeilingPersonal => 'Up to your personal data';

  @override
  String get riskCeilingConfidential => 'Up to confidential data';

  @override
  String get riskCeilingSystem => 'Up to system actions';

  @override
  String get customAgentSaved => 'Agent saved.';

  @override
  String get customAgentDuplicated => 'Agent duplicated.';

  @override
  String get customAgentDeleted => 'Agent deleted.';

  @override
  String customAgentDeleteTitle(String name) {
    return 'Delete $name?';
  }

  @override
  String get customAgentDeleteBody =>
      'Chats that used it keep their messages. New messages in them go to the main assistant.';

  @override
  String customAgentLimit(int max) {
    return 'You have $max agents, the most allowed. Delete one to add another.';
  }

  @override
  String get customAgentFallbackName => 'Custom agent';

  @override
  String get agentTaskStatusPlanReady => 'Plan ready for review';

  @override
  String get agentTaskStatusPlanApproved => 'Plan approved';

  @override
  String get agentTaskStatusPlanRevised => 'Plan revised';

  @override
  String get agentTaskStatusPlanRejected => 'Plan rejected';

  @override
  String get agentTaskDetailTitle => 'Task';

  @override
  String get agentTaskPlanHeading => 'Plan';

  @override
  String get agentTaskResultHeading => 'Result';

  @override
  String get agentTaskPlanNote =>
      'Approving starts the Engineer. Each push, commit and pull request will still ask you first.';

  @override
  String get agentTaskApprovePlan => 'Approve plan';

  @override
  String get agentTaskRequestChanges => 'Request changes';

  @override
  String get agentTaskRejectPlan => 'Reject';

  @override
  String get agentTaskFeedbackHint => 'What should change?';

  @override
  String get agentTaskSendFeedback => 'Send changes';

  @override
  String get agentTaskRejectConfirmTitle => 'Reject this plan?';

  @override
  String get agentTaskRejectConfirmBody =>
      'Nothing will be built. You can submit the task again later.';

  @override
  String get agentTaskPlanApprovedSnack =>
      'Plan approved. The Engineer has started.';

  @override
  String get agentTaskPlanRevisingSnack => 'Asked for a revised plan.';

  @override
  String get agentTaskPlanRejectedSnack => 'Plan rejected. Nothing was built.';

  @override
  String get agentTaskOpenEngineerTask => 'Open the Engineer task';

  @override
  String get agentTaskOpenRevisedPlan => 'Open the revised plan';

  @override
  String get agentTaskOpenSourcePlan => 'Open the plan this came from';

  @override
  String get agentTaskNotFoundTitle => 'This task is no longer stored';

  @override
  String get agentTaskNotFoundMessage =>
      'Tasks are kept for a limited time. Submit it again if you still need it.';

  @override
  String agentTaskDeliveryPullRequest(String branch, String repo, String base) {
    return 'Draft pull request from $branch into $repo ($base)';
  }

  @override
  String get agentTaskDeliveryZip => 'Delivered as a ZIP download';

  @override
  String get agentTaskDeliveryFolder => 'Left in your folder on this computer';

  @override
  String get agentTaskDefaultBranch => 'default branch';

  @override
  String get agentTaskComplexityHigh =>
      'Complexity: high. The Engineer will use the strongest model available.';

  @override
  String get agentTaskComplexityMedium =>
      'Complexity: medium. The Engineer will use the standard coding model.';

  @override
  String get agentTaskComplexityLow =>
      'Complexity: low. The Engineer will use the standard coding model.';

  @override
  String get agentTaskWaitingHeading => 'Waiting for you';

  @override
  String get agentTaskWaitingNote =>
      'The Engineer stopped before doing this. Nothing happens until you approve it.';

  @override
  String get agentTaskApproveCall => 'Approve';

  @override
  String get agentTaskApprovedSnack => 'Approved. The Engineer continues.';

  @override
  String get agentTaskStopTask => 'Stop task';

  @override
  String get agentTaskStopConfirmTitle => 'Stop this task?';

  @override
  String get agentTaskStopConfirmBody =>
      'The Engineer stops, and nothing that is waiting for your approval runs.';

  @override
  String get agentTaskStoppedSnack => 'Task stopped.';

  @override
  String get agentTaskErrPlanActionTaken =>
      'This plan was already approved, revised or rejected. Refresh to see where it went.';

  @override
  String get agentTaskErrNotRetryable =>
      'This task can\'t be retried. Send it again as a new task.';

  @override
  String get agentTaskErrApprovalExpired =>
      'This approval expired. Open the task to see what it needs now.';

  @override
  String get agentTaskErrInProgress =>
      'This is still being sent. Try again in a moment.';

  @override
  String get agentTaskErrFollowUpTaken =>
      'This build already has a newer message. Open it to carry on from there.';

  @override
  String get agentTaskErrNotFollowable =>
      'You can message the Engineer again once this turn has ended.';

  @override
  String get agentTaskChatHeading => 'Message the Engineer';

  @override
  String get agentTaskChatNote =>
      'The Engineer carries on in this build with what was said so far. Each push, commit and pull request still asks you first.';

  @override
  String get agentTaskChatHint => 'Ask for a change, a fix or the next step';

  @override
  String get agentTaskChatSend => 'Send';

  @override
  String get agentTaskChatSentSnack => 'Sent. The Engineer is on it.';

  @override
  String get agentTaskChatWaitNote =>
      'You can message the Engineer once this turn ends.';

  @override
  String get agentTaskConversationHeading => 'Earlier in this build';

  @override
  String get agentTaskEngineerSaid => 'Engineer';

  @override
  String get agentTaskOpenNextMessage => 'Open the next message in this build';

  @override
  String get agentTaskOpenEarlierTurn => 'Open the turn this answers';

  @override
  String get agentTaskStoppingSnack =>
      'Stopping the task. It will stop in a few seconds.';

  @override
  String get agentTaskAlreadyFinishedSnack =>
      'That task had already finished, so nothing changed.';

  @override
  String agentTasksCutoffNote(int count) {
    return 'Showing your $count most recent tasks. Older ones are not listed here.';
  }

  @override
  String get agentTaskDeliveryHeading => 'Delivery';

  @override
  String agentTaskStepPush(String branch) {
    return 'Push the work to $branch';
  }

  @override
  String get agentTaskStepPullRequest => 'Open the draft pull request';

  @override
  String get agentTaskStepPackage => 'Package the project as a ZIP';

  @override
  String get agentTaskStepDone => 'Done';

  @override
  String get agentTaskStepWaiting => 'Waiting for you';

  @override
  String get agentTaskStepToDo => 'Not yet';

  @override
  String get agentTaskDeliveredHeading => 'Delivered';

  @override
  String get agentTaskOpenPullRequest => 'Open pull request';

  @override
  String get agentTaskDownloadZip => 'Download ZIP';

  @override
  String agentTaskZipDetails(int files, String size) {
    return '$files files, $size';
  }

  @override
  String agentTaskZipSkipped(String names) {
    return 'Not included (not text): $names';
  }

  @override
  String agentTaskZipSaved(String name) {
    return 'Saved $name.';
  }

  @override
  String get agentTaskZipExpired =>
      'This download has expired. Ask the Engineer to package the project again.';

  @override
  String get agentTaskFolderResult =>
      'The files are in the folder you chose on your computer.';

  @override
  String get agentTaskCouldNotOpen => 'Could not open the link.';

  @override
  String agentTaskCallRepo(String value) {
    return 'Repository: $value';
  }

  @override
  String agentTaskCallBranch(String value) {
    return 'Branch: $value';
  }

  @override
  String agentTaskCallBase(String value) {
    return 'Into: $value';
  }

  @override
  String agentTaskCallTitle(String value) {
    return 'Title: $value';
  }

  @override
  String agentTaskCallFiles(int count) {
    return 'Files: $count';
  }

  @override
  String agentTaskCallCommand(String value) {
    return 'Command: $value';
  }

  @override
  String agentTaskCallPath(String value) {
    return 'File: $value';
  }

  @override
  String get newProjectTitle => 'New build';

  @override
  String get newProjectSpecLabel => 'What should be built?';

  @override
  String get newProjectSpecHint =>
      'Describe what to build: what it does, who uses it, the features, any technology you want, and how you will know it is done.';

  @override
  String newProjectCounter(int count, int max) {
    return '$count / $max';
  }

  @override
  String newProjectTooLong(int max) {
    return 'The description is over the $max-character limit.';
  }

  @override
  String get newProjectFilesHeading => 'Files';

  @override
  String get newProjectAttach => 'Attach files';

  @override
  String get newProjectAttachNote =>
      'Any type. Documents, spreadsheets, PDFs, code, text and ZIPs are read in full for the analyst; other files are attached by name.';

  @override
  String get attachStatusRead => 'Read';

  @override
  String get attachStatusPartly => 'Partly read';

  @override
  String get attachStatusUnreadable => 'Attached, not readable';

  @override
  String get attachStatusUploading => 'Uploading…';

  @override
  String get attachStatusFailed => 'Upload failed';

  @override
  String attachTooLarge(String limit) {
    return 'This file is over the $limit limit for a project attachment. Attach a smaller one, or split it.';
  }

  @override
  String get attachRemove => 'Remove';

  @override
  String get attachRetry => 'Retry';

  @override
  String get newProjectDeliveryHeading => 'Delivery';

  @override
  String get newProjectUseRepo => 'Use a GitHub repository';

  @override
  String get newProjectUseRepoNote =>
      'The code arrives as a draft pull request from a branch the agents create.';

  @override
  String get newProjectNoRepoCloud =>
      'Without a repository, a cloud build is delivered as a ZIP you download.';

  @override
  String get newProjectNoRepoDesktop =>
      'Without a repository, the files are written into your folder on this computer.';

  @override
  String get newProjectRepoLabel => 'Repository';

  @override
  String get newProjectBaseLabel => 'Pull request into (branch)';

  @override
  String get newProjectBaseHint =>
      'Leave empty for the repository\'s default branch';

  @override
  String get newProjectBaseInvalid => 'That is not a valid branch name.';

  @override
  String get newProjectConnectGithub => 'Connect GitHub to choose a repository';

  @override
  String get newProjectNoRepos =>
      'Your GitHub account has no repositories you can push to.';

  @override
  String get newProjectRunsHeading => 'Where it runs';

  @override
  String get newProjectRunsCloud => 'Cloud';

  @override
  String get newProjectRunsDesktop => 'This computer';

  @override
  String get newProjectRunsDesktopNote =>
      'Needs AURA Desktop paired with your account.';

  @override
  String get newProjectSubmit => 'Ask the analyst for a plan';

  @override
  String get newProjectSubmitted => 'Sent. The analyst is writing the plan.';

  @override
  String get notifPlanReadyTitle => 'A plan is ready';

  @override
  String get notifPlanReadyMessage =>
      'The analyst\'s plan is waiting for your review.';

  @override
  String get notifTaskFinishedTitle => 'Build finished';

  @override
  String get notifTaskFinishedMessage =>
      'The Engineer has finished. Open it to see what was delivered.';

  @override
  String get notifTaskStoppedTitle => 'Build stopped';

  @override
  String get notifTaskStoppedMessage =>
      'The Engineer did not finish. Open it to see why.';

  @override
  String get agentTaskTryAgain => 'Try again';

  @override
  String get agentTaskRetriedSnack => 'Trying again.';

  @override
  String agentTaskRunningFor(int minutes) {
    return 'Running for $minutes min';
  }

  @override
  String agentTaskQueuedPosition(int position) {
    return 'Waiting to start (number $position in line)';
  }

  @override
  String get agentTaskLongNote =>
      'A build can take several minutes. You can leave this page; you will be notified when it needs you or is done.';

  @override
  String agentTaskStepOf(int step, int total, String current) {
    return 'Step $step of $total: $current';
  }

  @override
  String agentTaskStepsDone(int done, int total) {
    return '$done of $total steps done';
  }

  @override
  String get newProjectRunsDesktopOffline =>
      'No computer is connected. Open AURA Desktop and sign in to run the build there.';

  @override
  String get webTasksPaneTitle => 'Choose a task';

  @override
  String get webTasksPaneMessage =>
      'Pick a task from the list to see its plan, progress and result.';

  @override
  String get projectChainPlanned => 'Planned by the analyst';

  @override
  String projectChainRevised(int count) {
    return 'Plan revised $count times';
  }

  @override
  String get projectChainBuilt =>
      'Planned by the analyst, built by the Engineer';

  @override
  String get historyProjectsHeading => 'Builds in progress';

  @override
  String get historySeeAllProjects => 'See all builds';

  @override
  String get agentTaskPrivateContentUnavailable =>
      'No model on this server may read this task\'s private content (attached files, your documents or code) right now. Try again once the server\'s private model is back, or ask whoever runs your AURA server.';

  @override
  String get agentTaskModelUnavailable =>
      'No model on this server answered. Try again in a few minutes.';

  @override
  String get agentTaskAllowanceSpent =>
      'Today\'s model allowance for your account is used up. Try again after it resets.';

  @override
  String get planTokensTitle => 'Tokens per member';

  @override
  String planTokensPerMember(String allowed) {
    return 'Each member can use $allowed tokens a month in this workspace.';
  }

  @override
  String get planTokensUnlimited => 'This plan sets no token limit.';

  @override
  String planTokensOwnLimit(String allowed) {
    return 'Your own limit is $allowed.';
  }

  @override
  String get planTokensExplainer =>
      'Tokens are what the model reads and writes for each message. A member who reaches the limit can send again when the month resets; teammates keep their own share.';

  @override
  String get planTokensYou => 'You';

  @override
  String planTokensUsedOf(String used, String allowed) {
    return '$used of $allowed';
  }

  @override
  String planTokensUsed(String used) {
    return '$used used';
  }

  @override
  String get planTokensYouReached =>
      'You have used your tokens for this month.';

  @override
  String get planTokensMemberReached => 'Has used this month\'s tokens.';

  @override
  String get planTokensOnlyYours =>
      'Owners and admins see every member\'s usage.';

  @override
  String get engineeringGithubWaiting =>
      'Finish connecting in your browser. This page updates when you come back.';

  @override
  String get engineeringGithubCheckNow => 'Check now';

  @override
  String get ideSettingsTitle => 'Settings';

  @override
  String get ideSettingsClose => 'Close Settings';

  @override
  String get ideSettingsSearch => 'Search settings';

  @override
  String get ideSettingsCommonlyUsed => 'Commonly Used';

  @override
  String get ideSettingsTextEditor => 'Text Editor';

  @override
  String get ideSettingsWorkbench => 'Workbench';

  @override
  String get ideSettingsWindow => 'Window';

  @override
  String get ideSettingsFeatures => 'Features';

  @override
  String get ideSettingsAgent => 'Agent';

  @override
  String get ideSettingsRemoteControl => 'Remote Control';

  @override
  String get ideSettingsExtensions => 'Extensions';

  @override
  String get ideSettingsColorTheme => 'Color Theme';

  @override
  String get ideSettingsColorThemeDescription =>
      'Specifies the color theme used in the workbench.';

  @override
  String get ideSettingsProfileSubtitle =>
      'Signed-in account, security and sign out';

  @override
  String get ideSettingsAllAccount => 'All account settings';

  @override
  String get ideCmdSettingsCoversFile => 'Settings is covering the file';

  @override
  String get ideMenuFile => 'File';

  @override
  String get ideMenuEdit => 'Edit';

  @override
  String get ideMenuSelection => 'Selection';

  @override
  String get ideMenuView => 'View';

  @override
  String get ideMenuGo => 'Go';

  @override
  String get ideMenuRun => 'Run';

  @override
  String get ideMenuTerminal => 'Terminal';

  @override
  String get ideMenuHelp => 'Help';

  @override
  String get ideMenuApplication => 'Application menu';

  @override
  String get ideMenuNewFile => 'New File';

  @override
  String get ideMenuNewWindow => 'New Window';

  @override
  String get ideMenuOpenFile => 'Open File...';

  @override
  String get ideMenuOpenFolder => 'Open Folder...';

  @override
  String get ideMenuOpenRecent => 'Open Recent';

  @override
  String get ideMenuSave => 'Save';

  @override
  String get ideMenuSaveAs => 'Save As...';

  @override
  String get ideMenuSaveAll => 'Save All';

  @override
  String get ideMenuAutoSave => 'Auto Save';

  @override
  String get ideMenuPreferences => 'Preferences';

  @override
  String get ideMenuCloseFolder => 'Close Folder';

  @override
  String get ideMenuExit => 'Exit';

  @override
  String get ideMenuUndo => 'Undo';

  @override
  String get ideMenuRedo => 'Redo';

  @override
  String get ideMenuCut => 'Cut';

  @override
  String get ideMenuCopy => 'Copy';

  @override
  String get ideMenuPaste => 'Paste';

  @override
  String get ideMenuFind => 'Find';

  @override
  String get ideMenuReplace => 'Replace';

  @override
  String get ideMenuFindInFiles => 'Find in Files';

  @override
  String get ideMenuToggleLineComment => 'Toggle Line Comment';

  @override
  String get ideMenuToggleBlockComment => 'Toggle Block Comment';

  @override
  String get ideMenuSelectAll => 'Select All';

  @override
  String get ideMenuExpandSelection => 'Expand Selection';

  @override
  String get ideMenuShrinkSelection => 'Shrink Selection';

  @override
  String get ideMenuCopyLineUp => 'Copy Line Up';

  @override
  String get ideMenuCopyLineDown => 'Copy Line Down';

  @override
  String get ideMenuMoveLineUp => 'Move Line Up';

  @override
  String get ideMenuMoveLineDown => 'Move Line Down';

  @override
  String get ideMenuAddCursorAbove => 'Add Cursor Above';

  @override
  String get ideMenuAddCursorBelow => 'Add Cursor Below';

  @override
  String get ideMenuCommandPalette => 'Command Palette...';

  @override
  String get ideMenuOpenView => 'Open View...';

  @override
  String get ideMenuAppearance => 'Appearance';

  @override
  String get ideMenuEditorLayout => 'Editor Layout';

  @override
  String get ideMenuExplorer => 'Explorer';

  @override
  String get ideMenuSearch => 'Search';

  @override
  String get ideMenuSourceControl => 'Source Control';

  @override
  String get ideMenuAgentTasks => 'Agent Tasks';

  @override
  String get ideMenuChat => 'Chat';

  @override
  String get ideMenuExtensions => 'Extensions';

  @override
  String get ideMenuBack => 'Back';

  @override
  String get ideMenuForward => 'Forward';

  @override
  String get ideMenuGoToSymbol => 'Go to Symbol...';

  @override
  String get ideMenuGoToDefinition => 'Go to Definition';

  @override
  String get ideMenuGoToLine => 'Go to Line/Column...';

  @override
  String get ideMenuNextProblem => 'Next Problem';

  @override
  String get ideMenuPreviousProblem => 'Previous Problem';

  @override
  String get ideMenuStartDebugging => 'Start Debugging';

  @override
  String get ideMenuRunWithoutDebugging => 'Run Without Debugging';

  @override
  String get ideMenuStopDebugging => 'Stop Debugging';

  @override
  String get ideMenuRestartDebugging => 'Restart Debugging';

  @override
  String get ideMenuOpenConfigurations => 'Open Configurations';

  @override
  String get ideMenuAddConfiguration => 'Add Configuration...';

  @override
  String get ideMenuStepOver => 'Step Over';

  @override
  String get ideMenuStepInto => 'Step Into';

  @override
  String get ideMenuStepOut => 'Step Out';

  @override
  String get ideMenuToggleBreakpoint => 'Toggle Breakpoint';

  @override
  String get ideMenuNewTerminal => 'New Terminal';

  @override
  String get ideMenuSplitTerminal => 'Split Terminal';

  @override
  String get ideMenuRunTask => 'Run Task...';

  @override
  String get ideMenuRunBuildTask => 'Run Build Task...';

  @override
  String get ideMenuRunActiveFile => 'Run Active File';

  @override
  String get ideMenuConfigureTasks => 'Configure Tasks...';

  @override
  String get ideMenuWelcome => 'Welcome';

  @override
  String get ideMenuDocumentation => 'Documentation';

  @override
  String get ideMenuShowAllCommands => 'Show All Commands';

  @override
  String get ideMenuKeyboardShortcuts => 'Keyboard Shortcuts';

  @override
  String get ideMenuReportIssue => 'Report Issue';

  @override
  String get ideMenuToggleDevTools => 'Toggle Developer Tools';

  @override
  String get ideMenuCheckForUpdates => 'Check for Updates...';

  @override
  String get ideMenuAbout => 'About';

  @override
  String get ideCmdGroupEdit => 'Edit';

  @override
  String get ideCmdExit => 'Exit AURA AI IDE';

  @override
  String get ideCmdShowProblems => 'Show Problems';

  @override
  String get ideCmdShowOutput => 'Show Output';

  @override
  String get ideCmdShowDebugConsole => 'Show Debug Console';

  @override
  String get ideCmdEditUseMenu => 'Use the Edit menu or the keyboard';

  @override
  String get ideCmdNoTextFocus => 'No text field had focus';

  @override
  String get ideCmdNothingSelected => 'Nothing is selected';

  @override
  String get ideCmdReadOnlyText => 'This text can\'t be edited';

  @override
  String get ideCmdNeedsWindow => 'Open it from the IDE window';

  @override
  String get ideTitleShowChat => 'Show Chat';

  @override
  String get ideTitleHideChat => 'Hide Chat';

  @override
  String get ideWindowMinimize => 'Minimize';

  @override
  String get ideWindowMaximize => 'Maximize';

  @override
  String get ideWindowClose => 'Close';

  @override
  String ideTitleSearch(String shortcut) {
    return 'Search commands ($shortcut)';
  }

  @override
  String get engineerActivityTitle => 'Activity';

  @override
  String get engineerCloudWorkspacesTitle => 'Cloud workspaces';

  @override
  String get engineerNewSession => 'New session';

  @override
  String get engineerMore => 'More';

  @override
  String get engineerSearchSessions => 'Search sessions';

  @override
  String get engineerSectionActive => 'Active';

  @override
  String get engineerSectionEarlier => 'Earlier';

  @override
  String get engineerShowArchived => 'Show archived';

  @override
  String get engineerHideArchived => 'Hide archived';

  @override
  String get engineerStatusNeedsApproval => 'Needs approval';

  @override
  String get engineerStatusRunning => 'Running';

  @override
  String get engineerStatusDone => 'Done';

  @override
  String get engineerStatusFailed => 'Failed';

  @override
  String get engineerStatusStoppedEarly => 'Stopped early';

  @override
  String get engineerStatusStopped => 'Stopped';

  @override
  String get engineerUntitledSession => 'Untitled session';

  @override
  String get engineerNoSessionsTitle => 'No code sessions yet';

  @override
  String get engineerNoSessionsMessage =>
      'Start one to ask the Engineer about your code.';

  @override
  String get engineerNoSessionsMatch => 'No sessions match';

  @override
  String get engineerMenuRemoteControl => 'Remote Control';

  @override
  String get engineerMenuRunHistory => 'Run history';

  @override
  String get engineerMenuUsage => 'Usage';

  @override
  String get engineerMenuGithub => 'GitHub';

  @override
  String get engineerMenuPreferences => 'Engineer preferences';

  @override
  String get engineerMenuDaemon => 'Computer daemon';

  @override
  String get engineerMenuNotifications => 'Notifications';

  @override
  String get engineerJustNow => 'Just now';

  @override
  String engineerMinutesAgo(int count) {
    return '$count min ago';
  }

  @override
  String get engineerYesterday => 'Yesterday';

  @override
  String engineerOnComputer(String folder) {
    return 'On your computer · $folder';
  }

  @override
  String get engineerSessionNoFolder => 'No folder';

  @override
  String engineerSessionWorkingIn(String folder) {
    return 'Working in $folder';
  }

  @override
  String get engineerSessionChangeFolder => 'Change';

  @override
  String get engineerSessionChooseFolder =>
      'Choose a folder or continue without one';

  @override
  String get engineerSessionContinueWithout => 'Continue without one';

  @override
  String get engineerSessionFolderNotShared =>
      'Your computer no longer shares this folder';

  @override
  String get engineerDetailsNotOnPhone =>
      'Details are not available on this phone.';

  @override
  String get engineerApprove => 'Approve';

  @override
  String get engineerDeny => 'Deny';

  @override
  String get engineerWhereLabel => 'Where';

  @override
  String get engineerWhereComputer => 'Computer';

  @override
  String get engineerWhereCloud => 'Cloud';

  @override
  String get engineerWhereNoCode => 'No code';

  @override
  String get engineerFirstMessageHint => 'What should AURA work on?';

  @override
  String get engineerStartSession => 'Start';

  @override
  String get engineerPaneTitle => 'Choose a session';

  @override
  String get engineerPaneMessage =>
      'Pick a session from the list to read it and reply.';

  @override
  String get chatModelChipTooltip => 'Choose the model for this chat';

  @override
  String get chatModelAutomatic => 'Automatic';

  @override
  String get chatModelAutomaticDesc => 'AURA chooses for each message';

  @override
  String get chatModelSheetTitle => 'Who answers?';

  @override
  String get chatModelSheetIntro => 'You can change it at any time.';

  @override
  String get chatModelPinnedNote =>
      'Only this model answers. If it is unavailable you will be asked what to do; AURA will not switch for you.';

  @override
  String get chatModelLoadFailed =>
      'The models could not be loaded. Automatic still works.';

  @override
  String chatModelNotListed(String model) {
    return '$model (no longer offered)';
  }

  @override
  String get chatModelOverrideNeededNotice =>
      'Not sent: the model you chose needs your confirmation to receive this chat\'s content.';

  @override
  String get chatModelUnavailableNotice =>
      'Not answered: the model you chose cannot answer right now.';

  @override
  String get chatModelOverrideRefusedNotice =>
      'Not sent: the model you chose isn\'t allowed to read this chat\'s documents or memories.';

  @override
  String chatModelOverrideTitle(String model) {
    return 'Send this chat to $model?';
  }

  @override
  String chatModelOverrideBody(
    String classification,
    String model,
    String ceiling,
  ) {
    return 'This conversation holds content classed as $classification. $model is set up to receive up to $ceiling only, and it is run by a third party. If you continue, this chat\'s content is sent to it. Nothing has been sent yet.';
  }

  @override
  String get chatModelOverrideSend => 'Send anyway';

  @override
  String get chatModelRetry => 'Try again';

  @override
  String get chatModelUseAutomatic => 'Use Automatic';

  @override
  String get chatModelDismiss => 'Close';

  @override
  String get chatModelClassPublic => 'public';

  @override
  String get chatModelClassInternal => 'internal';

  @override
  String get chatModelClassSensitive =>
      'sensitive (your documents, memory or tool results)';

  @override
  String get chatModelTagDefault => 'Default';

  @override
  String get chatModelTagFast => 'Fast';

  @override
  String get chatModelTagBalanced => 'Balanced';

  @override
  String get chatModelTagStrong => 'Strong';

  @override
  String chatModelByOn(String maker, String host) {
    return '$maker, on $host';
  }

  @override
  String chatModelBy(String maker) {
    return '$maker';
  }

  @override
  String chatModelOn(String host) {
    return 'On $host';
  }

  @override
  String get chatModelUseAllRound => 'Good all-rounder';

  @override
  String get chatModelUseShortQuestions => 'Short questions';

  @override
  String get chatModelUseQuickWriting => 'Quick, clear writing';

  @override
  String get chatModelUseCarefulWriting => 'Careful, detailed writing';

  @override
  String get chatModelUseReasoning => 'Reasoning and maths';

  @override
  String get chatModelUseLanguages => 'Many languages';

  @override
  String get chatModelUseCoding => 'Coding';

  @override
  String get chatModelReadsDocuments => 'Can use your documents';

  @override
  String get chatModelNoDocuments => 'Doesn\'t see your documents';

  @override
  String chatModelAtLimit(String time) {
    return 'At its limit, back at $time';
  }

  @override
  String get chatModelUseForNewChats => 'Use for new chats too';

  @override
  String get chatModelHowAutomaticChooses => 'How Automatic chooses';

  @override
  String get chatModelNoneForCoding =>
      'No model can be chosen for coding here. Automatic still works.';

  @override
  String chatModelLimitTitle(String model) {
    return '$model is at its limit';
  }

  @override
  String chatModelLimitBody(String time) {
    return 'It\'s back at $time. Your message is saved, and no other model has seen it.';
  }

  @override
  String chatModelDownTitle(String model) {
    return '$model isn\'t answering';
  }

  @override
  String get chatModelSavedBody =>
      'Your message is saved, and no other model has seen it.';

  @override
  String get chatModelPrivateTitle =>
      'This chat uses your documents or memories';

  @override
  String chatModelPrivateBody(String model) {
    return '$model isn\'t allowed to read them. You can ask it in a new chat, or stay here with Automatic.';
  }

  @override
  String chatModelPrivateBodyHere(String model) {
    return '$model isn\'t allowed to read them. Automatic can answer here.';
  }

  @override
  String chatModelGoneTitle(String model) {
    return '$model is no longer offered';
  }

  @override
  String get chatModelGoneBody =>
      'This chat is back on Automatic. Your message is saved.';

  @override
  String chatModelCantTitle(String model) {
    return '$model can\'t answer this message';
  }

  @override
  String get chatModelCantPictures =>
      'It can\'t look at pictures. Your message is saved.';

  @override
  String get chatModelCantLength =>
      'The chat is too long for it. Your message is saved.';

  @override
  String get chatModelCantWork =>
      'It can\'t be used for this kind of work. Your message is saved.';

  @override
  String chatModelNewChat(String model) {
    return 'New chat with $model';
  }

  @override
  String get chatModelSendAutomatic => 'Send with Automatic';

  @override
  String get chatModelPickAnother => 'Pick another model';

  @override
  String chatTurnPickedWithoutPrivate(String model) {
    return '$model answered without your files, memories or personal tools, because it isn\'t allowed to see them.';
  }

  @override
  String get chatTurnAskAutomatic => 'Ask Automatic instead';

  @override
  String get chatFormulaWaiting => 'A formula is being written';

  @override
  String get ideRemotePairTile => 'Pair a phone';

  @override
  String get ideRemoteIntro =>
      'Control this computer from your phone. On the phone open Settings, then Computers, then Get a pairing code. Type the code here within 10 minutes; it looks like XXXX-XXXX-XXXX.';

  @override
  String get ideRemoteTerminalTitle => 'Allow terminal commands from phone';

  @override
  String get ideRemoteTerminalExplanation =>
      'Off by default. When on, a command a paired phone asks for can run in this computer\'s terminal once you approve it. File edits are separate, and every command is still approved first, on the phone or here.';

  @override
  String get ideRemoteTerminalConfirmTitle =>
      'Allow terminal commands from your phone?';

  @override
  String get ideRemoteTerminalConfirmBody =>
      'A paired phone will be able to ask the Engineer to run commands in this computer\'s granted folders. Each command still waits for your approval, on the phone or here. You can turn this off here at any time.';

  @override
  String ideRemoteTerminalFailed(String error) {
    return 'Could not change the terminal setting: $error';
  }

  @override
  String get ideRemoteApprovalEachTitle => 'Require approval for each action';

  @override
  String get ideRemoteApprovalEachExplanation =>
      'Off by default. In a folder you have not trusted, every command or file change from a paired phone always waits for your approval here too. When this is on, the same applies in trusted folders, on top of the first approval on the phone or here. Denying it sends the phone a refusal.';

  @override
  String get ideRemoteKeyLabel => 'Pairing key';

  @override
  String get ideRemoteKeyHint => 'XXXX-XXXX-XXXX';

  @override
  String get ideRemotePair => 'Pair phone';

  @override
  String get ideRemotePaired => 'Phone paired.';

  @override
  String get ideRemoteNoPhones => 'No phone is paired.';

  @override
  String get ideRemotePhonesTitle => 'Paired phones';

  @override
  String get ideRemoteUnnamedPhone => 'Phone';

  @override
  String get ideRemoteUnlink => 'Unlink';

  @override
  String get ideRemoteKeyInvalid =>
      'That key is wrong, expired or already used. Ask the phone for a new one.';

  @override
  String get ideRemoteTooMany =>
      'Too many wrong keys. Try again in a few minutes.';

  @override
  String get ideRemoteFailed =>
      'Could not reach AURA. Check your connection and try again.';

  @override
  String get ideRemoteApprovalNote =>
      'Every command or file change started from the phone waits for your approval first, on the phone or here at the computer. This computer\'s own \"allow control from other devices\" switch still applies.';

  @override
  String get engineerNotifTitle => 'Notifications';

  @override
  String get engineerNotifIntro =>
      'Alerts reach your phone when it is locked. They say what happened, never what the session was doing.';

  @override
  String get engineerNotifNeedsApproval => 'Needs approval';

  @override
  String get engineerNotifNeedsApprovalHelp =>
      'A session is waiting for your yes, or a build\'s plan is ready to review.';

  @override
  String get engineerNotifFinished => 'Session finished';

  @override
  String get engineerNotifFinishedHelp => 'A session or a build finished.';

  @override
  String get engineerNotifFailed => 'Errors and failed tests';

  @override
  String get engineerNotifFailedHelp =>
      'A session failed, or its last command or test failed.';

  @override
  String get engineerQuietTitle => 'Quiet hours';

  @override
  String get engineerQuietHelp =>
      'No alerts at all in this window. They still appear in the app.';

  @override
  String get engineerQuietFrom => 'From';

  @override
  String get engineerQuietTo => 'To';

  @override
  String engineerQuietZone(String zone) {
    return 'Time zone: $zone';
  }

  @override
  String get engineerNotifDenied =>
      'Alerts are off in your phone\'s settings. Turn them on there to get them while your phone is locked.';

  @override
  String get engineerNotifUnsupported =>
      'This device cannot receive alerts yet. They appear in the app.';

  @override
  String get engineerNotifSaveFailed =>
      'Could not save your settings. Try again.';

  @override
  String get engineerRcOnline => 'Online';

  @override
  String get engineerRcOffline => 'Offline';

  @override
  String engineerRcLastSeen(String when) {
    return 'Last seen $when';
  }

  @override
  String get engineerRcNeverSeen => 'Not seen yet';

  @override
  String get engineerRcRemoteOff => 'Remote Control is off at the computer';

  @override
  String get engineerRcSilent =>
      'A computer is connected but is not answering right now.';

  @override
  String get engineerRcOldServer =>
      'This server cannot list your computers yet.';

  @override
  String get engineerRcUnnamed => 'Unnamed computer';

  @override
  String get engineerChangesTitle => 'Changes';

  @override
  String get engineerChangesCopy => 'Copy';

  @override
  String get engineerChangesCut => 'Too large to show in full. The end is cut.';

  @override
  String get engineerChangesSecret => 'This file is not shown.';

  @override
  String get engineerChangesBasis =>
      'Built from what the Engineer was asked to change, not from the file on your computer.';

  @override
  String get engineerChangesNone => 'No change was recorded.';

  @override
  String engineerChangeCounts(int added, int removed) {
    return '+$added −$removed';
  }

  @override
  String engineerChangeCountsUnknown(int added) {
    return '+$added';
  }

  @override
  String get ideRemoteIdle => 'Idle: waiting for the phone to reconnect';

  @override
  String get ideRemoteIdleNever => 'Never disconnect';

  @override
  String ideRemoteIdleMinutes(int minutes) {
    return 'After $minutes min idle';
  }

  @override
  String get ideRemoteIdleNote =>
      'A phone that stays silent past the timeout is disconnected here. It reconnects from the phone, with no new key.';

  @override
  String get engineerRcPair => 'Pair a desktop';

  @override
  String get engineerRcKeyHelp =>
      'At your computer, open AURA AI IDE, go to Settings, then Remote Control, and type the code.';

  @override
  String get engineerRcKeyExpires => 'Works once, for 10 minutes.';

  @override
  String engineerRcKeyLinked(String name) {
    return '$name is connected';
  }

  @override
  String get engineerRcKeyExpired => 'The code expired. Make a new one.';

  @override
  String get engineerRcKeyFailed => 'Could not make a code. Try again.';

  @override
  String get engineerRcKeyNew => 'New code';

  @override
  String get engineerRcIdle => 'Disconnected after inactivity';

  @override
  String get engineerBlockPassed => 'Passed';

  @override
  String engineerBlockExitCode(int code) {
    return 'Failed, exit code $code';
  }

  @override
  String get engineerBlockCut => 'Output cut: too long to show in full.';

  @override
  String get engineerBlockTestsPassed => 'Tests passed';

  @override
  String get engineerBlockTestsFailed => 'Tests failed';

  @override
  String get engineerRcReconnect => 'Reconnect';

  @override
  String get engineerProjectsTitle => 'Projects';

  @override
  String get engineerProjectsNone => 'No projects yet';

  @override
  String get engineerProjectsNoneMessage =>
      'Projects appear here once AURA AI IDE on a linked computer publishes them.';

  @override
  String get engineerProjectsOldServer =>
      'This server cannot list projects yet.';

  @override
  String engineerProjectFiles(int count) {
    return '$count files';
  }

  @override
  String engineerProjectSessions(int count) {
    return '$count sessions';
  }

  @override
  String get engineerProjectOffline => 'Computer offline';

  @override
  String get engineerProjectNoSessions => 'No sessions in this project';

  @override
  String get engineerRemoteSession => 'IDE session';

  @override
  String get engineerRemoteStatusRunning => 'Running';

  @override
  String get engineerRemoteStatusWaiting => 'Waiting for approval';

  @override
  String get engineerRemoteStatusDone => 'Done';

  @override
  String get engineerRemoteStatusFailed => 'Failed';

  @override
  String get engineerRemoteMessageHint => 'Message this session…';

  @override
  String get engineerRemoteStop => 'Stop';

  @override
  String get engineerRemoteIdle =>
      'This computer was disconnected after inactivity. Reconnect, then send again.';

  @override
  String get engineerRemoteOffline =>
      'That computer is offline. Nothing was sent.';

  @override
  String get engineerRemoteControlOff =>
      'Remote control is off on that computer. Nothing was sent. Turn on \"Allow control from my phone and the web\" on the computer.';

  @override
  String get engineerRemoteGone => 'This session is no longer available.';

  @override
  String get engineerRemoteLost => 'Lost the connection to this session.';

  @override
  String get engineerRemoteRetry => 'Try again';

  @override
  String get engineerRemoteNoEvents =>
      'Nothing has happened in this session yet.';

  @override
  String get engineerRemoteSent => 'Sent to the computer';

  @override
  String get engineerRemoteDiffNone => 'The IDE did not report this file.';

  @override
  String get coreApiErrorClientFailure =>
      'Something went wrong on this device. Try again.';

  @override
  String get webStorageNotDurableBanner =>
      'Your browser is not saving data on this device; changes sync only while this tab stays open.';

  @override
  String get webStorageOpenFailedBanner =>
      'This browser could not open local storage, so nothing is saved on this device. Changes sync only while this tab stays open.';

  @override
  String get webStorageBannerDismiss => 'Dismiss';

  @override
  String chatImageTotalTooLarge(String name, String mb) {
    return '$name was not added: one message can carry at most $mb MB of images.';
  }

  @override
  String get identityPopupBlocked =>
      'Your browser blocked the sign-in window. Allow pop-ups for this site, then try again.';

  @override
  String get identityNotConfigured =>
      'This sign-in method isn\'t set up for AURA yet. Choose another way to sign in.';

  @override
  String get engineeringGithubLinkHint =>
      'Your browser didn\'t open GitHub. Open this link to continue, or copy it into a new tab.';

  @override
  String get engineeringGithubOpenLink => 'Open GitHub';

  @override
  String get engineeringGithubCopyLink => 'Copy link';

  @override
  String get engineeringGithubLinkCopied =>
      'Link copied. Paste it into a browser tab to continue.';

  @override
  String get twoStepEnterKeyWeb =>
      'In your authenticator app, choose to add an account with a setup key, enter this key, then type the 6-digit code it shows.';

  @override
  String desktopSignInConfirmTarget(int port) {
    return 'Sign in to the AURA desktop app on this computer (port $port).';
  }

  @override
  String get desktopSignInConfirmHint =>
      'Continue only if you just started this from the AURA desktop app. If someone sent you this link, close this tab.';

  @override
  String get desktopSignInContinue => 'Continue';

  @override
  String get desktopSignInReplacesSession =>
      'You\'re already signed in to AURA in this browser. Continuing replaces that sign-in in your other open AURA tabs, and this browser is signed out afterwards.';

  @override
  String get desktopSignInOpenApp => 'Open the AURA desktop app';

  @override
  String get desktopSignInSignOutFailed =>
      'This browser could not be signed out. Open AURA\'s Settings and sign out here, especially on a shared computer.';

  @override
  String markdownImageTapToLoad(String host) {
    return 'Image from $host - tap to load';
  }

  @override
  String get markdownImageLoadFailed => 'Couldn\'t load this image';

  @override
  String get engineeringGithubNeedsReconnect =>
      'GitHub is linked, but AURA can\'t use it';

  @override
  String get engineeringGithubReconnect => 'Reconnect GitHub';

  @override
  String get engineeringGithubReasonExpired =>
      'GitHub no longer accepts the saved sign-in (it expired or was revoked). Reconnect to give the Engineer its GitHub tools back.';

  @override
  String get engineeringGithubReasonGeneric =>
      'The Engineer can\'t use this GitHub connection right now. Reconnecting usually fixes it.';

  @override
  String get engineeringGithubDisconnectTitle => 'Disconnect GitHub?';

  @override
  String get engineeringGithubDisconnectBody =>
      'The Engineer\'s GitHub tools (repositories, branches, pull requests) stop working until you connect again.';

  @override
  String get engineeringGithubTimedOut =>
      'This didn\'t finish. If you approved AURA on GitHub, check again; otherwise try again.';

  @override
  String get engineeringGithubTryAgain => 'Try again';

  @override
  String get engineeringGithubChecksFailed =>
      'We couldn\'t check GitHub just now. Check your connection, then check again.';

  @override
  String get engineerCloudNotOnServer =>
      'This server doesn\'t offer cloud sessions yet';

  @override
  String get engineerCloudReasonNotEntitled =>
      'The Engineer isn\'t part of your plan — it comes with Pro and Team';

  @override
  String get engineerCloudReasonUnavailable =>
      'Cloud sessions are switched off on this server right now';

  @override
  String get engineerCloudReasonGithub =>
      'Connect your GitHub account to use cloud sessions';

  @override
  String get engineerCloudReasonConsent =>
      'Read and accept the cloud notice to use cloud sessions';

  @override
  String get engineerCloudReasonHours =>
      'This month\'s cloud sandbox hours are used up';

  @override
  String get engineerCloudReasonCapacity =>
      'Cloud sessions are at capacity — try again shortly';

  @override
  String get engineerCloudReasonOther =>
      'Cloud sessions aren\'t available right now';

  @override
  String get engineerCloudConnectGithub => 'Connect GitHub';

  @override
  String get engineerCloudCheckAgain => 'Check again';

  @override
  String get engineerCloudRepoLabel => 'Repository';

  @override
  String get engineerCloudRepoNotConnected => 'GitHub isn\'t connected yet.';

  @override
  String get engineerCloudRepoEmpty =>
      'No repositories to show. Install the GitHub App on your repositories, then check again.';

  @override
  String get engineerCloudRepoLoadFailed => 'Couldn\'t load your repositories';

  @override
  String get engineerCloudCreateFailed => 'Couldn\'t start the cloud session';

  @override
  String engineerCloudExistingSession(String repo) {
    return 'You already have a cloud session for $repo. Opened it — your message is in the box.';
  }

  @override
  String get engineerCloudConsentTitle => 'Cloud sessions notice';

  @override
  String get engineerCloudConsentPending =>
      'The wording of this notice hasn\'t been approved yet, so cloud sessions can\'t be turned on.';

  @override
  String get engineerCloudConsentUpdate =>
      'The server requires a newer notice than this app carries. Update the app to read it.';

  @override
  String get engineerCloudConsentAgree => 'I agree';

  @override
  String get engineerCloudConsentNotNow => 'Not now';

  @override
  String get engineerCloudConsentFailed =>
      'Couldn\'t record your answer. Try again.';

  @override
  String get engineerCloudStatusRunning => 'Running';

  @override
  String get engineerCloudStatusWaitingApproval => 'Needs your approval';

  @override
  String get engineerCloudStatusDone => 'Finished';

  @override
  String get engineerCloudStatusFailed => 'Failed';

  @override
  String get engineerCloudStatusStopped => 'Stopped';

  @override
  String get engineerCloudStatusExpired => 'Expired';

  @override
  String get engineerCloudMessageHint => 'Message this session…';

  @override
  String get engineerCloudSend => 'Send';

  @override
  String get engineerCloudStop => 'Stop';

  @override
  String get engineerCloudStopFailed =>
      'Couldn\'t stop the turn. It may still be running — check again.';

  @override
  String get engineerCloudBusy =>
      'A turn is already running. Your message is kept — send it when the turn ends.';

  @override
  String get engineerCloudServerRunOff =>
      'This server can\'t run turns in the background yet, so this session can\'t take a message.';

  @override
  String get engineerCloudLoadFailed => 'Couldn\'t load this session';

  @override
  String get engineerCloudFollowLost =>
      'Lost touch with the server. The turn keeps running there — check again.';

  @override
  String get engineerCloudGap =>
      'Part of this turn\'s earlier output is no longer available.';

  @override
  String get engineerCloudArchive => 'Archive session';

  @override
  String get engineerCloudSessionNotFound =>
      'This cloud session no longer exists.';

  @override
  String engineerApprovalExpires(String when) {
    return 'Expires $when';
  }

  @override
  String get engineerApprovalExpired =>
      'This approval has expired. Nothing was run.';

  @override
  String get engineerRejectNotDelivered =>
      'Couldn\'t tell the server you said no. Until it expires, this action can still be approved from your other devices.';

  @override
  String engineerApprovalRunsOnComputer(String folder) {
    return 'Runs on your computer, in $folder';
  }

  @override
  String get engineerApprovalRunsOnServer =>
      'Runs on AURA\'s server, not on your computer';

  @override
  String get engineerApproveBlockedOffline =>
      'Can\'t approve now: your computer isn\'t connected. Approving would use up this approval before it could run.';

  @override
  String get engineerApproveBlockedRemoteOff =>
      'Can\'t approve now: control from the phone is off on your computer. Turn it on in AURA on the computer first.';

  @override
  String get engineerApproveBlockedTerminal =>
      'This command can\'t be approved from the phone: your computer takes no terminal commands from it. Turn on control from the phone in AURA on the computer, then ask again.';

  @override
  String get engineerNoticeNotPaired =>
      'This session is on a computer this phone isn\'t paired with. You can read it here, but not control it.';

  @override
  String get engineerNoticePair => 'Pair to control';

  @override
  String get engineerNoticeWaitingAtComputer =>
      'Waiting for a yes at your computer. Approve it there; this phone can\'t answer it.';

  @override
  String get engineerNoticeApprovalExpired =>
      'This approval expired and nothing ran. Ask again to get a new one.';

  @override
  String get engineerNoticeAskAgain => 'Ask again';

  @override
  String get engineerNoticeRemoteEnded =>
      'This computer was disconnected after inactivity. Reconnect to keep working with it.';

  @override
  String get engineerTabSessions => 'Sessions';

  @override
  String get engineerTabProjects => 'Projects';

  @override
  String engineerComputersOnline(int online, int total) {
    return '$online of $total computers online';
  }

  @override
  String get engineerComputerUnnamed => 'Your computer';

  @override
  String get engineerComputerNonePaired => 'No computer paired';

  @override
  String get engineerComputerPairOffer => 'Pair a computer';

  @override
  String get engineerBadgeCloud => 'Cloud';

  @override
  String get engineerBadgeIde => 'IDE';

  @override
  String get engineerFileTabChanges => 'Changes';

  @override
  String get engineerFileTabFull => 'Full file';

  @override
  String get engineerFileFullLocal =>
      'The full file isn\'t kept for work that ran on your computer. Open it there to see all of it.';

  @override
  String get engineerFileFullAsleep =>
      'This session\'s workspace is asleep, so the file can\'t be read now. It wakes the next time the session runs.';

  @override
  String get engineerFileFullNone =>
      'The full file wasn\'t reported for this change.';

  @override
  String get engineerFileWithheldBinary =>
      'This file is binary, so its contents aren\'t shown.';

  @override
  String get engineerFileWithheldSymlink =>
      'This is a symbolic link, so its contents aren\'t shown.';

  @override
  String get engineerFileWithheldTooLarge =>
      'This file is too large to show here.';

  @override
  String get engineerFileWithheldDeleted => 'The session deleted this file.';

  @override
  String get engineerFileFullCut => 'Only the start of the file is shown.';

  @override
  String get engineerFileAsk => 'Ask Aura about this change…';

  @override
  String engineerFileAskMessage(String path) {
    return 'About the change to $path: ';
  }

  @override
  String get engineerFileUndoAction => 'Undo this change';

  @override
  String get engineerFileUndoConfirmTitle => 'Undo this change?';

  @override
  String engineerFileUndoConfirmBody(String path) {
    return '$path goes back to how it was before this session changed it.';
  }

  @override
  String get engineerFileUndoConfirm => 'Undo';

  @override
  String get engineerFileUndone => 'Change undone.';

  @override
  String get engineerFileUndoPushed =>
      'This change was already pushed, so it can\'t be undone here.';

  @override
  String get engineerFileUndoNotChanged =>
      'This file isn\'t changed any more, so there is nothing to undo.';

  @override
  String get engineerFileUndoNoWorkspace =>
      'This session has no workspace to undo in.';

  @override
  String get engineerFileUndoNeedsConfirmation =>
      'Under your review settings, undoing needs a confirmation that can\'t be given here.';

  @override
  String get engineerFileUndoFailed => 'Couldn\'t undo. Nothing was changed.';

  @override
  String get engineerChangedFilesTitle => 'Changed files';

  @override
  String get engineerChangedFilesNone =>
      'This session hasn\'t changed any files.';

  @override
  String get engineerChangedFilesAsleep =>
      'The workspace is asleep, so its files can\'t be listed now.';

  @override
  String get engineerFileStateUncommitted => 'Not committed';

  @override
  String get engineerFileStateCommitted => 'Committed';

  @override
  String get engineerFileStatePushed => 'Pushed';

  @override
  String get engineerFileOpen => 'Open file';

  @override
  String get chatPanelTitle => 'Chat';

  @override
  String get chatPanelNew => 'New chat';

  @override
  String get chatPanelHistory => 'Chat history';

  @override
  String get chatHistorySearchHint => 'Search chats';

  @override
  String get chatHistoryToday => 'Today';

  @override
  String get chatHistoryYesterday => 'Yesterday';

  @override
  String get chatHistoryEarlier => 'Earlier';

  @override
  String get chatHistoryEmpty => 'No chats yet';

  @override
  String get chatHistoryNoMatch => 'No chat matches your search';

  @override
  String get chatHistoryUntitled => 'Untitled chat';

  @override
  String get chatActionExplain => 'Explain';

  @override
  String get chatActionFix => 'Fix';

  @override
  String get chatActionTests => 'Write tests';

  @override
  String get chatActionDocs => 'Write docs';

  @override
  String get chatActionNew => 'New chat';

  @override
  String get chatActionClear => 'Clear the message';

  @override
  String get chatMentionFile => 'File';

  @override
  String get chatMentionFolder => 'Folder';

  @override
  String get chatMentionTerminal => 'Terminal output';

  @override
  String get chatMentionChanges => 'Git changes';

  @override
  String get chatMentionProblems => 'Problems';

  @override
  String get chatSuggestionsLabel => 'Suggestions';

  @override
  String get ideCmdDebugNoSession => 'No debug session is running';

  @override
  String get ideCmdDebugNotPaused =>
      'The program is not paused at a breakpoint';

  @override
  String get ideCmdDebugAlreadyRunning => 'A debug session is already running';

  @override
  String get tabMenuClose => 'Close';

  @override
  String get tabMenuCloseOthers => 'Close Others';

  @override
  String get tabMenuCloseRight => 'Close to the Right';

  @override
  String get tabMenuCloseSaved => 'Close Saved';

  @override
  String get tabMenuCloseAll => 'Close All';

  @override
  String get tabMenuPin => 'Pin';

  @override
  String get tabMenuUnpin => 'Unpin';

  @override
  String get tabMenuCopyPath => 'Copy Path';

  @override
  String get tabMenuCopyRelativePath => 'Copy Relative Path';

  @override
  String get tabMenuRevealInExplorer => 'Reveal in Explorer';

  @override
  String get tabMenuSplitRight => 'Split Right';

  @override
  String tabSemanticsUnsaved(String title) {
    return '$title, unsaved changes';
  }

  @override
  String tabSemanticsPinned(String title) {
    return '$title, pinned';
  }

  @override
  String tabCloseTooltip(String title) {
    return 'Close $title';
  }

  @override
  String get ideCmdNextTab => 'Next Tab';

  @override
  String get ideCmdPreviousTab => 'Previous Tab';

  @override
  String get panelResizeLabel => 'Resize panel';

  @override
  String gitGraphLane(int lane, int lanes) {
    return 'Branch line $lane of $lanes';
  }

  @override
  String gitGraphLaneMerge(int lane, int lanes) {
    return 'Branch line $lane of $lanes, merge commit';
  }

  @override
  String get chatPlanMenuItem => 'Plan and definition of done';

  @override
  String get chatPlanSheetTitle => 'How this chat plans';

  @override
  String get chatPlanSheetIntro =>
      'Applies to this chat only, on this device. It only matters when the assistant has tools to use.';

  @override
  String get chatPlanToolsOff =>
      'Tools are off for this chat, so nothing will be planned.';

  @override
  String get chatPlanModeAutomatic => 'Automatic';

  @override
  String get chatPlanModeAutomaticDesc =>
      'AURA decides for each message (the default).';

  @override
  String get chatPlanModeFast => 'Fast';

  @override
  String get chatPlanModeFastDesc =>
      'Answers directly without planning. A request that asks for an action is still planned.';

  @override
  String get chatPlanModePlan => 'Plan first';

  @override
  String get chatPlanModePlanDesc => 'Plans the steps, then runs them.';

  @override
  String get chatPlanModeReview => 'Review the plan';

  @override
  String get chatPlanModeReviewDesc =>
      'Plans, then stops and shows you the steps. Nothing runs until you approve.';

  @override
  String get chatPlanCriteriaTitle => 'Definition of done';

  @override
  String get chatPlanCriteriaIntro =>
      'Optional. Say what must be true when this task is finished. It is sent with your next message, then cleared. Afterwards each item is checked against what the tools reported, not against the answer; if no tool runs, items stay unverified.';

  @override
  String get chatPlanCriterionHint => 'For example: all tests pass';

  @override
  String get chatPlanCriterionAdd => 'Add';

  @override
  String chatPlanCriterionRemove(String text) {
    return 'Remove \"$text\"';
  }

  @override
  String chatPlanCriteriaFull(int max) {
    return 'You can add up to $max items.';
  }

  @override
  String get chatTurnPlanEscalated =>
      'You chose Fast, but this request asks for an action, so it was planned.';

  @override
  String get chatTurnPlanUnavailable =>
      'A plan was requested, but planning was not available, so this was answered directly.';

  @override
  String chatTurnAcceptance(int met, int total, int unmet, int unverified) {
    return 'Definition of done: $met of $total shown met by the tool results ($unmet not met, $unverified unverified).';
  }

  @override
  String get chatCheckpointMenuItem => 'Checkpoint';

  @override
  String get chatCheckpointTitle => 'Conversation checkpoint';

  @override
  String get chatCheckpointIntro =>
      'A short note of where this conversation stands, kept on the server so you can pick it up later.';

  @override
  String get chatCheckpointNone =>
      'No checkpoint has been saved for this conversation yet.';

  @override
  String get chatCheckpointSave => 'Save checkpoint now';

  @override
  String get chatCheckpointUpdate => 'Update checkpoint';

  @override
  String get chatCheckpointSaved => 'Checkpoint saved.';

  @override
  String get chatCheckpointEmptySession =>
      'The server holds nothing for this conversation yet, so there is nothing to write down. Send a message first.';

  @override
  String get chatCheckpointDecisions => 'Decisions';

  @override
  String get chatCheckpointCompleted => 'Completed';

  @override
  String get chatCheckpointBlockers => 'Blockers';

  @override
  String get chatCheckpointNextSteps => 'Next steps';

  @override
  String get chatCheckpointNothingListed => 'Nothing listed.';

  @override
  String get chatCheckpointSourceModel => 'Written by the model';

  @override
  String get chatCheckpointSourceExtractive =>
      'Extracted from the conversation';

  @override
  String chatCheckpointMeta(int count, String when) {
    return 'Covers $count messages. Saved $when.';
  }

  @override
  String get chatExportMenuItem => 'Export conversation';

  @override
  String get chatExportTitle => 'Export conversation';

  @override
  String get chatExportPartialNote =>
      'This is the server\'s working transcript: a summary of older turns plus the recent ones, kept for 30 days. The full chat lives, encrypted, on your devices.';

  @override
  String get chatExportMarkdown => 'Save as Markdown (.md)';

  @override
  String get chatExportJson => 'Save as JSON (.json)';

  @override
  String chatExportSaved(String fileName) {
    return 'Saved $fileName.';
  }

  @override
  String get chatExportNothing =>
      'The server holds no transcript of this conversation yet. Send a message first.';

  @override
  String get chatExportTooSoon => 'Too many exports. Try again in a minute.';

  @override
  String get chatFeedbackComment => 'Optional comment';

  @override
  String get engineerMenuBackgroundTasks => 'Background tasks';

  @override
  String get bgTasksIntro =>
      'Work the assistant handed to another agent to finish in the background. Finished tasks stay here for about an hour.';

  @override
  String get bgTasksEmptyTitle => 'No background tasks';

  @override
  String get bgTasksEmptyMessage =>
      'When the assistant hands work to another agent to do in the background, it shows up here.';

  @override
  String get bgTasksUnavailableTitle => 'Background tasks are not turned on';

  @override
  String get bgTasksUnavailableMessage =>
      'This server does not run background tasks, so there is nothing to show here.';

  @override
  String get bgTaskStatusQueued => 'Waiting';

  @override
  String get bgTaskStatusRunning => 'Running';

  @override
  String get bgTaskStatusStopping => 'Stopping';

  @override
  String get bgTaskStatusSucceeded => 'Finished';

  @override
  String get bgTaskStatusFailed => 'Failed';

  @override
  String get bgTaskStatusCancelled => 'Cancelled';

  @override
  String get bgTaskStatusInterrupted => 'Interrupted';

  @override
  String bgTaskAgent(String agent) {
    return 'Agent: $agent';
  }

  @override
  String bgTaskStarted(String when) {
    return 'Started $when';
  }

  @override
  String bgTaskEnded(String when) {
    return 'ended $when';
  }

  @override
  String get bgTaskRequest => 'What it was asked to do';

  @override
  String get bgTaskResult => 'Result';

  @override
  String get bgTaskError => 'What went wrong';

  @override
  String get bgTaskNoResult => 'It finished without any text to show.';

  @override
  String get bgTaskGone =>
      'This task is no longer available. Finished tasks are kept for about an hour.';

  @override
  String get bgTaskCancel => 'Cancel task';

  @override
  String get bgTaskCancelTitle => 'Cancel this task?';

  @override
  String get bgTaskCancelMessage =>
      'The agent stops as soon as it can. Anything it already did is not undone.';

  @override
  String get bgTaskCancelConfirm => 'Cancel task';

  @override
  String get bgTaskKeepRunning => 'Keep running';

  @override
  String get bgTaskCancelRequested =>
      'Stop requested. It ends within a few seconds.';

  @override
  String get bgTaskCancelled => 'Task cancelled.';

  @override
  String get voiceTaskTitle => 'Describe a task';

  @override
  String get voiceTaskIntro =>
      'Say or type what you want done. AURA reads it, asks about anything that is missing, and sends nothing until you confirm.';

  @override
  String get voiceTaskHint => 'What should the agent do?';

  @override
  String get voiceTaskCheck => 'Check my request';

  @override
  String get voiceTaskQuestionsTitle => 'A few things to settle first';

  @override
  String get voiceTaskAnswerHint => 'Your answer';

  @override
  String get voiceTaskCheckAgain => 'Check again';

  @override
  String get voiceTaskUseAsWritten => 'Use it as written';

  @override
  String get voiceTaskUseAsWrittenNote =>
      'Your words and answers go out as they are. The agent may still ask you about what is unclear.';

  @override
  String get voiceTaskAnswerNeeded =>
      'Answer at least one question, or use it as written.';

  @override
  String get voiceTaskConfirmTitle => 'Ready to send';

  @override
  String get voiceTaskTaskLabel => 'The task';

  @override
  String get voiceTaskPriorityLabel => 'Priority';

  @override
  String get voiceTaskPriorityHigh => 'High';

  @override
  String get voiceTaskPriorityNormal => 'Normal';

  @override
  String get voiceTaskPriorityLow => 'Low';

  @override
  String get voiceTaskSend => 'Send task';

  @override
  String get voiceTaskEdit => 'Edit';

  @override
  String get voiceTaskPlanNote =>
      'It goes to the analyst, who writes a plan for you to approve before anything is built.';

  @override
  String get voiceTaskOptionPullRequest => 'A pull request';

  @override
  String get voiceTaskOptionSummary => 'A summary';

  @override
  String get voiceTaskOptionReport => 'A report';

  @override
  String get voiceTaskOptionDocument => 'A document';

  @override
  String get voiceTaskOptionAnswer => 'An answer';

  @override
  String get runStatusCancelled => 'Cancelled';

  @override
  String get runStatusStuck => 'Stopped, going in circles';

  @override
  String get runLiveFollowing => 'Following live';

  @override
  String get runLivePaused => 'Live updates paused';

  @override
  String get runLivePause => 'Pause';

  @override
  String get runLiveFollow => 'Follow live';

  @override
  String get runLiveLost =>
      'Live updates stopped. The run itself is not affected.';

  @override
  String get runCancel => 'Cancel run';

  @override
  String get runCancelTitle => 'Cancel this run?';

  @override
  String get runCancelMessage =>
      'The run stops at its next step. A step that is already running finishes first, and nothing it already did is undone.';

  @override
  String get runCancelKeep => 'Keep running';

  @override
  String get runCancelRequested =>
      'Stop requested. The run ends at its next step.';

  @override
  String get runCancelOrphaned =>
      'This run had lost its worker. It is closed now.';

  @override
  String get runCancelAlreadyFinished => 'This run had already finished.';

  @override
  String get runCancelUnavailable => 'This server cannot cancel runs.';

  @override
  String get runViewList => 'Runs';

  @override
  String get runViewByDay => 'By day';

  @override
  String get runDaysEmpty => 'No runs in the last 14 days';

  @override
  String get runDaysNote => 'The last 14 days, grouped by UTC day.';

  @override
  String runDaySummary(int runs, int tools, int tokens) {
    return '$runs runs · $tools tool calls · $tokens tokens';
  }

  @override
  String get cloudCloneTitle => 'Repository checkout';

  @override
  String get cloudCloneNone =>
      'The repository has not been copied into the workspace yet.';

  @override
  String get cloudCloneStart => 'Copy repository';

  @override
  String get cloudCloneRunning => 'Copying the repository…';

  @override
  String cloudClonePercent(int percent) {
    return '$percent%';
  }

  @override
  String get cloudCloneReady => 'The repository is in the workspace.';

  @override
  String get cloudCloneFailedTooLarge => 'The repository is too large to copy.';

  @override
  String get cloudCloneFailedTooManyFiles =>
      'The repository has too many files to copy.';

  @override
  String get cloudCloneFailedTimeout =>
      'Copying took too long and was stopped.';

  @override
  String get cloudCloneFailedInterrupted =>
      'Copying was interrupted when the server restarted.';

  @override
  String get cloudCloneFailedOther => 'The repository could not be copied.';

  @override
  String get cloudCloneUnavailable =>
      'Copying the repository is not available on this server.';

  @override
  String get cloudCloneLost =>
      'Could not check how the copy is going. The copy itself is not affected.';

  @override
  String get cloudCloneStartFailed => 'Couldn\'t start copying the repository.';

  @override
  String get chatNeedsAttentionHeader => 'NEEDS YOU';

  @override
  String get chatWorkingHeader => 'WORKING';

  @override
  String get chatFailedOrStoppedHeader => 'FAILED OR STOPPED';

  @override
  String get chatStatusWorking => 'Working';

  @override
  String get chatStatusNeedsApproval => 'Needs approval';

  @override
  String get chatStatusFailed => 'Failed';

  @override
  String get chatStatusStopped => 'Stopped';

  @override
  String get chatStatusCompleted => 'Completed';

  @override
  String get chatInspectorShow => 'Show session details';

  @override
  String get chatInspectorHide => 'Hide session details';

  @override
  String get chatInspectorOverview => 'Overview';

  @override
  String get chatInspectorStatus => 'Status';

  @override
  String get chatInspectorPersona => 'Answered by';

  @override
  String get chatInspectorLastReply => 'Last reply';

  @override
  String get chatInspectorUsage => 'Last reply\'s usage';

  @override
  String get chatInspectorPromptTokens => 'Prompt tokens';

  @override
  String get chatInspectorCompletionTokens => 'Reply tokens';

  @override
  String get chatInspectorTotalTokens => 'Total tokens';

  @override
  String get chatInspectorCost => 'Cost';

  @override
  String get chatInspectorEstimated => 'The server estimated these counts.';

  @override
  String get chatInspectorNoUsage =>
      'The server reported no usage for the last reply.';

  @override
  String get chatInspectorSteps => 'Last reply\'s steps';

  @override
  String get chatInspectorNoSteps =>
      'The last reply ran no tools or plan steps.';

  @override
  String get chatInspectorNoReply => 'This chat has no reply yet.';

  @override
  String get chatInspectorDeviceNote =>
      'Read from this device\'s copy of the last reply. A reply written on another device shows its text only, so its details are not here.';

  @override
  String get chatStatusArchived => 'Archived';

  @override
  String get failurePlanLimitTitle => 'This isn\'t included in your plan';

  @override
  String get failurePlanLimitUpgrade => 'Upgrade the plan to raise the limit.';

  @override
  String get failurePlanLimitNextMonth => 'next month';

  @override
  String failurePlanLimitOnDate(String date) {
    return 'on $date';
  }

  @override
  String get failureMessagesTitle => 'You\'ve used this month\'s messages';

  @override
  String failureMessagesMessage(String when) {
    return 'This workspace has sent all the messages its plan includes. They come back $when. Upgrade the plan to raise the limit.';
  }

  @override
  String get failureTokensTitle => 'You\'ve used this month\'s tokens';

  @override
  String failureTokensMessage(String when) {
    return 'You have used all the tokens this plan gives each member for the month. They come back $when. Upgrade the plan to raise the limit.';
  }

  @override
  String get failureEngineerTitle =>
      'The Engineer agent is on Pro and Team plans';

  @override
  String get failureEngineerMessage =>
      'This workspace\'s plan doesn\'t include it. Everything else keeps working. Upgrade the plan to raise the limit.';

  @override
  String get failureStorageTitle => 'Knowledge storage is full';

  @override
  String get failureStorageMessage =>
      'Delete documents you no longer need to make room, or upgrade the plan for more storage.';

  @override
  String get failureSeatsTitle => 'This team has no free seats';

  @override
  String get failureSeatsMessage =>
      'Remove a member or a pending invite, or add seats to the plan.';

  @override
  String get failureOverSeatsTitle =>
      'This workspace has more members than its plan allows';

  @override
  String failureOverSeatsMessage(int used, int allowed, int over) {
    String _temp0 = intl.Intl.pluralLogic(
      over,
      locale: localeName,
      other: '$over members',
      one: '1 member',
    );
    return 'It has $used members and its plan allows $allowed, so it is read-only. The owner can upgrade the plan or remove $_temp0.';
  }

  @override
  String get failureOverStorageTitle => 'New uploads are paused';

  @override
  String failureOverStorageMessage(String used, String allowed, String over) {
    return 'The stored files take $used and the plan allows $allowed. You can keep chatting. Delete $over of documents or change the plan to upload again.';
  }

  @override
  String get overLimitTitle => 'This workspace is read-only';

  @override
  String overLimitSeats(int used, int allowed, int over) {
    return 'It has $used members and its plan allows $allowed ($over over).';
  }

  @override
  String overLimitStorage(String used, String allowed, String over) {
    return 'It stores $used and its plan allows $allowed ($over over).';
  }

  @override
  String overLimitOwnerSeats(int over) {
    String _temp0 = intl.Intl.pluralLogic(
      over,
      locale: localeName,
      other: '$over members',
      one: '1 member',
    );
    return 'Upgrade the plan or remove $_temp0 to use it again.';
  }

  @override
  String overLimitOwnerStorage(String over) {
    return 'Upgrade the plan or delete $over of documents to use it again.';
  }

  @override
  String get overLimitMember =>
      'Only the workspace owner can fix this. Until then you can read, but not send messages or upload.';

  @override
  String get overLimitManageMembers => 'Manage members';

  @override
  String planPriceMonthly(String price) {
    return '$price a month, VAT included';
  }

  @override
  String planPricePerSeat(String price) {
    return '$price per seat a month, VAT included';
  }

  @override
  String planPriceTotal(String total, int seats) {
    String _temp0 = intl.Intl.pluralLogic(
      seats,
      locale: localeName,
      other: '$seats seats',
      one: '1 seat',
    );
    return '$total a month for $_temp0';
  }

  @override
  String planSaleBadge(int percent) {
    return '$percent% off at checkout';
  }

  @override
  String planBuyNamed(String plan) {
    return 'Get $plan';
  }

  @override
  String get planNothingToBuy => 'There is no plan to upgrade to from here.';

  @override
  String get planUnavailableHere =>
      'Plans can\'t be bought in this version of the app.';

  @override
  String get planPendingSection => 'Awaiting payment';

  @override
  String checkoutMonthPrice(String amount) {
    return 'One month: $amount';
  }

  @override
  String checkoutProration(String amount) {
    return 'Rest of your current period: $amount';
  }

  @override
  String checkoutDiscount(int percent) {
    return 'Discount: $percent%';
  }

  @override
  String checkoutVat(String rate, String amount) {
    return 'Includes VAT ($rate%): $amount';
  }

  @override
  String get planStoreRestore => 'Restore purchases';

  @override
  String get planStoreRestoring => 'Looking for your purchases…';

  @override
  String get planStoreRestoreNone =>
      'No purchase was found to restore. If you just bought Pro, it can take a few minutes to appear.';

  @override
  String get planStoreCheckAgain => 'Check again';

  @override
  String get planStoreNotConfigured => 'Pro isn\'t on sale in this app yet.';

  @override
  String get planStoreProductMissing =>
      'Pro isn\'t available in the store yet.';

  @override
  String get planStoreUnavailable =>
      'The store isn\'t available on this device right now. Check that you\'re signed in to it, then try again.';

  @override
  String get planStoreLoadFailed => 'Couldn\'t reach the store.';

  @override
  String get notifPriceChangeTitle => 'Your plan\'s price is changing';

  @override
  String notifPriceChangeMessage(String date, String amount) {
    return 'From $date, each renewal will cost $amount, VAT included.';
  }

  @override
  String get notifPriceChangeMessageNoDetails =>
      'A new price applies to your next renewals. See the plan page for details.';

  @override
  String get approvalCenterHeader => 'Waiting for your answer';

  @override
  String get approvalCenterNote =>
      'None of these has run. Open the chat to approve or refuse each one there.';

  @override
  String get approvalCenterOtherDevice => 'Raised on another device';

  @override
  String get approvalCenterUnknownChat => 'A chat not on this device yet';

  @override
  String get approvalCenterOpen => 'Open chat';

  @override
  String approvalCenterUntil(String time) {
    return 'Can be approved until $time';
  }

  @override
  String get chatStepViewTooltip => 'How much of the steps to show';

  @override
  String get chatStepViewSummary => 'Summary';

  @override
  String get chatStepViewNormal => 'Normal';

  @override
  String get chatStepViewDetailed => 'Detailed';

  @override
  String chatStepsDoneCount(int done, int total) {
    return '$done of $total steps done';
  }

  @override
  String chatStepsAllDone(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count steps done',
      one: '1 step done',
    );
    return '$_temp0';
  }

  @override
  String chatStepsFailedCount(int count) {
    return '$count failed';
  }

  @override
  String chatStepsTotalTime(String seconds) {
    return '$seconds s in all';
  }

  @override
  String chatStepElapsed(String seconds) {
    return '$seconds s';
  }

  @override
  String get chatStepStatusRunning => 'Running';

  @override
  String get chatStepStatusNotFinished => 'Not finished';

  @override
  String get chatStepStatusDone => 'Done';

  @override
  String get chatStepStatusPartly => 'Partly done';

  @override
  String get chatStepStatusFailed => 'Failed';

  @override
  String get chatStepStatusSkipped => 'Skipped';

  @override
  String get chatStepStatusBlocked => 'Blocked';

  @override
  String get chatStepStatusWaiting => 'Waiting';

  @override
  String engineeringReadFileFailed(String error) {
    return 'Could not open this file: $error';
  }

  @override
  String get engineeringFolderUp => 'Up one folder';

  @override
  String get modelsChecking => 'Checking whether AURA can be reached';

  @override
  String get modelsReachable => 'AURA can be reached';

  @override
  String get modelsUnreachable => 'AURA can\'t be reached right now';

  @override
  String get modelsUnreachableHelp =>
      'Check your connection, then check again.';

  @override
  String get markdownLinkTitle => 'Open this link?';

  @override
  String get markdownLinkBody =>
      'This link came from an answer. Check where it goes before you open it.';

  @override
  String get markdownLinkOpen => 'Open';

  @override
  String get markdownLinkCopy => 'Copy link';

  @override
  String get markdownLinkOpenFailed =>
      'This link could not be opened on this device.';

  @override
  String get markdownLinkNotOpenable =>
      'Links like this are not opened from an answer.';

  @override
  String get shortcutsTitle => 'Keyboard shortcuts';

  @override
  String get shortcutsSectionApp => 'Anywhere in the app';

  @override
  String get shortcutsSectionChat => 'Writing a message';

  @override
  String get shortcutsSectionIde => 'Desktop IDE';

  @override
  String get shortcutsCommandPalette => 'Search and go anywhere';

  @override
  String get shortcutsReference => 'Show these shortcuts';

  @override
  String shortcutsTab(int index) {
    return 'Open tab $index';
  }

  @override
  String get shortcutsSend => 'Send';

  @override
  String get shortcutsNewLine => 'New line';

  @override
  String get shortcutsIdeCommandPalette => 'Command palette';

  @override
  String get shortcutsIdeQuickOpen => 'Go to file';

  @override
  String get shortcutsIdeSave => 'Save the file';

  @override
  String get shortcutsIdeCloseTab => 'Close the file';

  @override
  String get shortcutsIdeNextTab => 'Next open file';

  @override
  String get shortcutsIdePreviousTab => 'Previous open file';

  @override
  String get shortcutsIdeSidebar => 'Show or hide the side bar';

  @override
  String get shortcutsIdeChat => 'Open the chat';

  @override
  String get shortcutsIdeAgentPanel => 'Show or hide the agent panel';

  @override
  String get shortcutsIdeBottomPanel => 'Show or hide the bottom panel';

  @override
  String get shortcutsIdeTerminal => 'Open the terminal';

  @override
  String get shortcutsIdeSettings => 'Settings';

  @override
  String get shortcutsIdeSuggest => 'Suggest code here';

  @override
  String chatComposerQueueHint(String persona) {
    return 'Type your next message. It sends after $persona finishes';
  }

  @override
  String get chatComposerQueueHintShort => 'Type your next message…';

  @override
  String get chatQueueButton => 'Queue this message';

  @override
  String get chatQueuedFieldHint => 'Your next message is queued';

  @override
  String get chatQueuedWaiting => 'Queued. It sends when this reply finishes.';

  @override
  String get chatQueuedHeld =>
      'Not sent. The last reply didn\'t finish, so this is waiting for you.';

  @override
  String get chatQueuedNotSent => 'Queued and not sent yet.';

  @override
  String get chatQueuedSendNow => 'Send now';

  @override
  String get chatQueuedEdit => 'Edit';

  @override
  String get chatQueuedRemove => 'Remove';

  @override
  String get chatSlashMenuLabel => 'Commands';

  @override
  String engineerChangedFilesCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return '$_temp0';
  }

  @override
  String get engineerChangedFilesCut =>
      'The list was cut short. Some changed files aren\'t shown.';

  @override
  String get diffLayoutUnified => 'Unified';

  @override
  String get diffLayoutSideBySide => 'Side by side';

  @override
  String get agentActivityTitle => 'Agent activity';

  @override
  String get agentActivityIntro =>
      'Tasks, runs and background work in one list, as the server recorded them.';

  @override
  String get agentActivityLive =>
      'Updates every few seconds while something is working or waiting on you.';

  @override
  String get agentActivityAll => 'All';

  @override
  String get agentActivityWorking => 'Working';

  @override
  String get agentActivityNeedsYou => 'Needs you';

  @override
  String get agentActivityDone => 'Done';

  @override
  String get agentActivityFailed => 'Failed or stopped';

  @override
  String agentActivityChip(String label, int count) {
    return '$label $count';
  }

  @override
  String get agentActivityKindTask => 'Task';

  @override
  String get agentActivityKindRun => 'Run';

  @override
  String get agentActivityKindSubtask => 'Background work';

  @override
  String get agentActivityEmpty =>
      'Nothing yet. Tasks you start and runs the agents record show up here.';

  @override
  String get agentActivityEmptyGroup => 'Nothing in this group right now.';

  @override
  String get agentActivityTasksFailed => 'Couldn\'t load tasks.';

  @override
  String get agentActivityRunsFailed => 'Couldn\'t load runs.';

  @override
  String get agentActivitySubtasksFailed => 'Couldn\'t load background work.';

  @override
  String agentActivityRanFor(String duration) {
    return 'Took $duration';
  }

  @override
  String get ideTasksActivity => 'All agent activity';

  @override
  String get coreUnreachableBanner =>
      'AURA can\'t be reached right now. Your changes stay on this device and go out when it\'s back.';

  @override
  String get coreUnreachableBannerSemantic =>
      'Connection warning. AURA can\'t be reached right now. Changes are kept on this device.';

  @override
  String get coreUnreachableRetry => 'Try again';

  @override
  String get coreUnreachableChecking => 'Checking…';

  @override
  String get chatServerApprovalsPreviewFailed =>
      'AURA can\'t show what this would do right now, so it can\'t be approved from here. You can still decline it.';

  @override
  String get agentTaskDeclinedByYou =>
      'You declined the held actions, so the task was stopped.';

  @override
  String get agentTaskDeniedSnack => 'Declined. The task was stopped.';

  @override
  String skillProposalTitle(String name) {
    return 'Found a skill for this: $name';
  }

  @override
  String skillProposalSource(String source) {
    return 'From $source';
  }

  @override
  String get skillProposalSafety =>
      'It\'s kept as text only, nothing in it is ever run, and AURA uses it only after you approve it.';

  @override
  String get skillProposalApproveAndRun => 'Approve and run again';

  @override
  String get skillProposalApprove => 'Approve';

  @override
  String get skillProposalShow => 'Show skill';

  @override
  String get skillProposalDismiss => 'Dismiss';

  @override
  String get skillApprovedForNextTime =>
      'Approved. AURA will use it the next time a request fits.';

  @override
  String get skillsTitle => 'Skills';

  @override
  String get skillsExplainer =>
      'AURA matches each request to a skill and shows the one it used as a step. AURA\'s own skills are always there. A skill found online is added only after you approve it.';

  @override
  String get skillsOnlineSearchOn =>
      'When no skill fits, AURA looks in the sources your server\'s owner listed.';

  @override
  String get skillsMatchingOff =>
      'Skill matching is turned off on this server.';

  @override
  String get skillsPendingHeading => 'Waiting for your approval';

  @override
  String get skillsApprovedHeading => 'Skills you approved';

  @override
  String get skillsApprovedEmpty => 'You haven\'t approved any skills yet.';

  @override
  String get skillsLibraryHeading => 'AURA\'s skills';

  @override
  String get skillsRemove => 'Remove';

  @override
  String skillsRemoveTitle(String name) {
    return 'Remove $name?';
  }

  @override
  String get skillsRemoveBody =>
      'AURA stops using it. If it\'s found again, you\'ll be asked again.';

  @override
  String get skillsRemoved => 'Skill removed.';

  @override
  String get codeRunningOnDesktop => 'Running on your desktop';

  @override
  String get codeToolRead => 'Read';

  @override
  String get codeToolEdited => 'Edited';

  @override
  String get codeToolCreated => 'Created';

  @override
  String get codeToolRan => 'Ran';

  @override
  String get codeToolListed => 'Listed';

  @override
  String get codeToolSearched => 'Searched';

  @override
  String codeToolCountsLabel(int added, int removed) {
    return '$added lines added, $removed removed';
  }

  @override
  String codeToolAddedLabel(int added) {
    return '$added lines added';
  }

  @override
  String get codeNeedsApproval => 'Needs your approval';

  @override
  String codeApprovalRunCommand(String command) {
    return 'Aura wants to run $command.';
  }

  @override
  String codeApprovalRunCommandDesktop(String command) {
    return 'Aura wants to run $command on your desktop.';
  }

  @override
  String get codeNoProjectsMatch => 'No projects match';

  @override
  String codeProjectUpdated(String when) {
    return 'Updated $when';
  }

  @override
  String get codeSearchProjects => 'Search projects';

  @override
  String get codePairRefused =>
      'The server did not accept this pairing code. Start pairing again to get a new one.';

  @override
  String get codeNotifSessionsSection => 'Code sessions';

  @override
  String get codeQuietMute => 'Mute alerts during these hours';

  @override
  String get codeQuietSchedule => 'Schedule';

  @override
  String get codePairSignInAgain =>
      'Your sign-in has run out. Sign in again, then pair this computer.';

  @override
  String get codePairServerProblem =>
      'The server could not approve this computer right now. Try again in a moment.';

  @override
  String get codeCopyPairCode => 'Copy code';

  @override
  String get codeGetPairCode => 'Get a pairing code';

  @override
  String get codeProjectUpdatedJustNow => 'Updated just now';

  @override
  String get codeProjectUpdatedYesterday => 'Updated yesterday';

  @override
  String get codeNoProjectsMatchHint =>
      'Try another name, or clear the search.';

  @override
  String get chatsListTitle => 'Chats';

  @override
  String get chatsListToday => 'TODAY';

  @override
  String get chatsListYesterday => 'YESTERDAY';

  @override
  String get chatsListEarlier => 'EARLIER';

  @override
  String get chatsListNewChat => 'New chat';

  @override
  String get homeDisclaimer =>
      'AURA can make mistakes. Check important answers.';

  @override
  String get sideMenuChats => 'Chats';

  @override
  String get sideMenuProjects => 'Projects';

  @override
  String get sideMenuCode => 'Code';

  @override
  String get sideMenuSettings => 'Settings';

  @override
  String get sideMenuNewChat => 'New chat';

  @override
  String get sideMenuNoRecents => 'No chats yet';

  @override
  String get sideMenuOpen => 'Open menu';

  @override
  String get sideMenuSearch => 'Search';

  @override
  String get sideMenuOpenSettings => 'Open settings';

  @override
  String get settingsPageTitle => 'Settings';

  @override
  String get settingsEditProfile => 'Edit profile';

  @override
  String get settingsSectionAppearanceTheme => 'Theme';

  @override
  String get sideMenuTasks => 'Tasks';

  @override
  String get tasksViewTasks => 'View tasks';

  @override
  String get settingsSectionLegal => 'Legal';

  @override
  String get legalLinkOpenFailed =>
      'The page could not be opened. Check your browser and try again.';

  @override
  String get loginFirebaseUnavailable =>
      'Sign-in isn\'t available on this build. Please update the app or try the web app.';

  @override
  String get passwordRequired => 'Enter your password.';

  @override
  String onboardingPageOf(int current, int total) {
    return 'Page $current of $total';
  }

  @override
  String get voiceLiveMicDenied =>
      'Live voice needs the microphone. Allow it for AURA in your phone\'s settings, then tap Retry.';

  @override
  String get voiceLiveStartFailed =>
      'Live voice couldn\'t start. Check your connection and try again.';

  @override
  String get automationsErrorGithubToken =>
      'GitHub didn\'t accept the token. Check it and try again.';

  @override
  String get automationsErrorGithubNotFound =>
      'GitHub couldn\'t find that repository, or the token can\'t see it.';

  @override
  String get automationsErrorTryAgain => 'Check your connection and try again.';

  @override
  String editorQuickOpenShortcut(String shortcut) {
    return 'Quick open ($shortcut)';
  }

  @override
  String get ideRemoteSignedOut =>
      'You are signed out of AURA. Sign in again, then try once more.';

  @override
  String get ideRemoteForbidden =>
      'This account is not allowed to use Remote Control.';

  @override
  String get ideRemoteLinkGone =>
      'That phone is no longer linked. The list has been refreshed.';

  @override
  String get ideRemoteUnavailable =>
      'Remote Control is not available on this AURA server.';

  @override
  String get ideRemoteTooManyLinks =>
      'This account already has as many linked devices as it can. Unlink one, then try again.';

  @override
  String get ideRemoteError => 'Remote Control could not do that. Try again.';

  @override
  String ideRemoteUnlinkTitle(String phone) {
    return 'Unlink $phone?';
  }

  @override
  String ideRemoteUnlinkBody(String phone) {
    return '$phone will no longer reach this computer, and what this IDE shared with it is removed. To link it again, pair with a new key from the phone.';
  }

  @override
  String get toolStateRunning => 'Running';

  @override
  String get toolStateNotFinished => 'Not finished';

  @override
  String get toolStateDone => 'Done';

  @override
  String get toolStateFailed => 'Failed';

  @override
  String get toolStateRefused => 'Refused';

  @override
  String get toolStateAwaitingApproval => 'Awaiting approval';

  @override
  String toolStateSemantics(String tool, String state) {
    return '$tool, $state';
  }

  @override
  String get toolRefusedPolicy => 'Not allowed for your account';

  @override
  String toolRefusedDailyCap(String localTime) {
    return 'Daily limit reached. Resets at 00:00 UTC ($localTime your time)';
  }

  @override
  String get toolsTitle => 'Tools';

  @override
  String get settingsToolsSubtitle => 'What AURA can use for you here';

  @override
  String get toolsEmptyTitle => 'No tools here yet';

  @override
  String get toolsEmptyMessage =>
      'AURA has no tools it can use for you here right now.';

  @override
  String get toolsLoadFailed => 'Could not load the tools';

  @override
  String get toolsRetry => 'Try again';

  @override
  String get toolsAsksBeforeRunning => 'Asks before it runs';

  @override
  String get toolsAsksOnOutsideContent =>
      'Asks when the chat used outside content';

  @override
  String get toolCategoryUtility => 'Utilities';

  @override
  String get toolCategoryKnowledge => 'Knowledge';

  @override
  String get toolCategoryMemory => 'Memory';

  @override
  String get toolCategoryProductivity => 'Productivity';

  @override
  String get toolCategoryCommunication => 'Communication';

  @override
  String get toolCategoryDevelopment => 'Development';

  @override
  String get toolCategoryData => 'Data';

  @override
  String get toolCategoryMedia => 'Media';

  @override
  String get toolCategorySystem => 'System';

  @override
  String get toolCategoryOther => 'Other';

  @override
  String get sideMenuInbox => 'Notifications';

  @override
  String get sideMenuLibrary => 'Library';

  @override
  String inboxBadgeLabel(int count) {
    return '$count waiting on you';
  }

  @override
  String inboxNeedsYou(int count) {
    return 'Needs you · $count';
  }

  @override
  String get inboxNothingNeedsYou => 'Nothing is waiting on you.';

  @override
  String get inboxUpdates => 'Updates';

  @override
  String get inboxNoUpdates => 'No updates yet.';

  @override
  String get inboxKindChat => 'Chat';

  @override
  String get inboxKindCode => 'Code session';

  @override
  String get inboxKindBuild => 'Build';

  @override
  String get inboxDecideWhereAsked =>
      'Approve or deny each one on its card, where it was asked.';

  @override
  String get inboxOpen => 'Open';

  @override
  String get inboxMarkAllRead => 'Mark all as read';

  @override
  String get inboxNotificationSettings => 'Notification settings';

  @override
  String get libraryTabAgents => 'Agents';

  @override
  String get codeNew => 'New';

  @override
  String get codeNewSheetTitle => 'Start something new';

  @override
  String get codeNewSession => 'Session';

  @override
  String get codeNewSessionHint => 'On your computer or in the cloud';

  @override
  String get codeNewBuild => 'Build';

  @override
  String get codeNewBuildHint => 'Hand a whole job to the agent';

  @override
  String get codeNewVoice => 'Describe by voice';

  @override
  String get codeNewVoiceHint => 'Say what you want built';

  @override
  String get codeTabActivity => 'Activity';

  @override
  String get codeActivityRunning => 'Running';

  @override
  String get codeActivityBuilds => 'Builds';

  @override
  String get codeActivityChanges => 'Changes';

  @override
  String get codeActivityBackground => 'Background';

  @override
  String get settingsGroupHelp => 'Help';

  @override
  String get settingsGroupHelpSubtitle => 'Contact us, updates, privacy';

  @override
  String get ideActivityAgent => 'Agent';

  @override
  String ideActivityAgentBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count need you',
      one: '1 needs you',
    );
    return 'Agent, $_temp0';
  }

  @override
  String get ideAgentTabChats => 'Chats';

  @override
  String get ideAgentTabTasks => 'Tasks';

  @override
  String get ideAgentTabApprovals => 'Approvals';

  @override
  String ideAgentTabApprovalsCount(int count) {
    return 'Approvals · $count';
  }

  @override
  String get ideAgentTasksWaiting => 'Waiting on you';

  @override
  String get ideAgentTasksRunning => 'Running';

  @override
  String get ideAgentTasksDone => 'Done recently';

  @override
  String get ideAgentTasksEmpty => 'No tasks, runs or background work yet.';

  @override
  String get ideAgentTasksNew => 'New build';

  @override
  String get ideBackToIde => 'Back to IDE';

  @override
  String runTitleCode(String time) {
    return 'Code run, $time';
  }

  @override
  String runTitleOther(String time) {
    return 'Run, $time';
  }

  @override
  String runActions(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count actions',
      one: '1 action',
      zero: 'No actions yet',
    );
    return '$_temp0';
  }

  @override
  String get ideAgentTaskBranches => 'Task branches';

  @override
  String get ideApprovalsOnThisComputer => 'On this computer';

  @override
  String get ideApprovalsInChats => 'In chats';

  @override
  String get ideApprovalsEmpty => 'Nothing is waiting for your approval.';

  @override
  String get ideApprovalsHistory => 'Approval history';

  @override
  String get ideInboxTitle => 'Inbox';

  @override
  String ideInboxBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count need you',
      one: '1 needs you',
    );
    return 'Inbox, $_temp0';
  }

  @override
  String get ideInboxEmpty => 'Nothing needs you right now.';

  @override
  String ideInboxRunCommand(String command, String project) {
    return 'Run $command in $project';
  }

  @override
  String ideInboxRun(String command) {
    return 'Run $command';
  }

  @override
  String get ideInboxFromChat => 'From a chat';

  @override
  String ideInboxTasksWaiting(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count tasks ask for you',
      one: '1 task asks for you',
    );
    return '$_temp0';
  }

  @override
  String get ideInboxOpenApprovals => 'Open approvals';

  @override
  String get ideInboxUpdates => 'Updates';

  @override
  String get ideMenuAgent => 'Agent';

  @override
  String get ideCmdShowAgentPanel => 'Show Agent Panel';

  @override
  String get ideCmdShowApprovals => 'Show Approvals';

  @override
  String get ideSettingsMoreInAccount => 'More in account settings';

  @override
  String get ideSettingsConnections => 'Connections';

  @override
  String get chatPersonaAuto => 'AURA';

  @override
  String chatAgentHelpedBy(String names) {
    return 'with help from $names';
  }

  @override
  String get chatAddMenuTooltip => 'Add photos, files and more';

  @override
  String get chatSourcesChip => 'Sources & tools';

  @override
  String get chatRepoChip => 'Repository';

  @override
  String get chatRepoChipTooltip =>
      'Choose the repository for engineering work';

  @override
  String get chatRepoSheetTitle => 'Choose a repository';

  @override
  String get chatRepoSheetNote => 'Used when AURA hands work to the Engineer.';

  @override
  String get chatRepoNone => 'No repository';

  @override
  String get chatSlashModel => 'Model';

  @override
  String get chatSlashSources => 'Sources & tools';

  @override
  String get chatSlashRepo => 'Repository';

  @override
  String get chatStepRunningCommand => 'Running a command';

  @override
  String get chatStepRanCommand => 'Ran a command';

  @override
  String get chatStepCommandFailed => 'A command failed';

  @override
  String get chatStepCreatingFile => 'Creating a file';

  @override
  String get chatStepCreatedFile => 'Created a file';

  @override
  String get chatStepEditingFile => 'Editing a file';

  @override
  String get chatStepEditedFile => 'Edited a file';

  @override
  String get chatStepFileFailed => 'Couldn\'t change a file';

  @override
  String get chatStepSearchingWeb => 'Searching the web';

  @override
  String get chatStepSearchedWeb => 'Searched the web';

  @override
  String get chatStepReadingPage => 'Reading a page';

  @override
  String get chatStepReadPage => 'Read a page';

  @override
  String get chatStepReadPageFailed => 'Couldn\'t read a page';

  @override
  String get chatStepsHide => 'Hide steps';

  @override
  String get chatStepOpenChange => 'Open the change';

  @override
  String chatStepsWorkedThrough(int count, String seconds) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Worked through $count steps in $seconds s',
      one: 'Worked through 1 step in $seconds s',
    );
    return '$_temp0';
  }

  @override
  String chatStepsNeedLook(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count steps need a look',
      one: '1 step needs a look',
    );
    return '$_temp0';
  }

  @override
  String chatFilesChangedCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files changed',
      one: '1 file changed',
    );
    return '$_temp0';
  }

  @override
  String get chatFileNew => 'New';

  @override
  String get chatOpenChanges => 'Open changes';

  @override
  String get chatJumpToLatest => 'Latest';

  @override
  String get chatJumpToLatestHint => 'Go to the newest message';

  @override
  String get chatAfterYourApproval => ' · after your approval';

  @override
  String get chatApprovedContinuedBelow =>
      'You approved this, and the work continued below.';

  @override
  String chatStepsSearchedDocuments(String seconds) {
    return 'Searched your documents · $seconds s';
  }

  @override
  String chatStepsPlannedWaiting(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Planned $count steps · waiting for your OK',
      one: 'Planned 1 step · waiting for your OK',
    );
    return '$_temp0';
  }

  @override
  String get chatTurnPrivateToolsSkipped =>
      'This answer didn\'t read your files or use tools, because no model on this server is allowed to see private content yet.';

  @override
  String get generatedFileOpen => 'Open';

  @override
  String get generatedFileDownload => 'Download';

  @override
  String get generatedFileMore => 'More options';

  @override
  String get generatedFileAiMade => 'AI-made';

  @override
  String generatedFilePages(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count pages',
      one: '1 page',
    );
    return '$_temp0';
  }

  @override
  String generatedFileDownloadFailed(String name) {
    return 'Couldn\'t download $name. Try again.';
  }

  @override
  String generatedFileOpenFailed(String name) {
    return 'Couldn\'t open $name. Try again.';
  }

  @override
  String generatedFileNoApp(String name) {
    return 'Nothing on this device opens $name. Use Download instead.';
  }

  @override
  String get generatedFileGone => 'This file was deleted or has expired.';

  @override
  String generatedFileSaved(String name) {
    return 'Saved $name';
  }

  @override
  String get generatedFilePlayVideo => 'Play video';

  @override
  String get generatedFileVideoFailed =>
      'Couldn\'t play this video. Use Download instead.';

  @override
  String get generatedFileCsvEmpty => 'This sheet is empty.';

  @override
  String generatedFileCsvFirstRows(int count) {
    return 'Showing the first $count rows. Download the file to see all of it.';
  }

  @override
  String get generatedFileClose => 'Close';

  @override
  String get generatedImageMakeAnother => 'Make another';

  @override
  String generatedImageMakeAnotherPrompt(String name) {
    return 'Make another version of $name';
  }

  @override
  String get generatedImageReport => 'Report image';

  @override
  String get generatedImageDelete => 'Delete image';

  @override
  String get generatedFileReport => 'Report';

  @override
  String get generatedFileDelete => 'Delete';

  @override
  String generatedFileReportTitle(String name) {
    return 'Report $name';
  }

  @override
  String get generatedFileReportBody =>
      'Tell us what\'s wrong with it, if you like. We read every report.';

  @override
  String get generatedFileReportHint => 'Reason (optional)';

  @override
  String get generatedFileReportSend => 'Send report';

  @override
  String get generatedFileReportSent => 'Thanks. We\'ll look at it.';

  @override
  String get generatedFileReportFailed =>
      'Couldn\'t send the report. Try again.';

  @override
  String get generatedFileCancel => 'Cancel';

  @override
  String generatedFileDeleteTitle(String name) {
    return 'Delete $name?';
  }

  @override
  String get generatedFileDeleteBody =>
      'It goes from this chat and from My files. This can\'t be undone.';

  @override
  String generatedFileDeleted(String name) {
    return 'Deleted $name';
  }

  @override
  String generatedFileDeleteFailed(String name) {
    return 'Couldn\'t delete $name. Try again.';
  }

  @override
  String get myFilesTitle => 'My files';

  @override
  String myFilesStorage(String used, String allowed) {
    return '$used of $allowed used';
  }

  @override
  String myFilesStorageUsed(String used) {
    return '$used used';
  }

  @override
  String myFilesMonth(int files, int images, int videos) {
    return 'This month: $files files, $images images, $videos videos made';
  }

  @override
  String myFilesRetention(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'Files are removed after $days days on your plan.',
      one: 'Files are removed after 1 day on your plan.',
    );
    return '$_temp0';
  }

  @override
  String get myFilesFilterAll => 'All';

  @override
  String get myFilesFilterImages => 'Images';

  @override
  String get myFilesFilterVideos => 'Videos';

  @override
  String get myFilesFilterDocuments => 'Documents';

  @override
  String get myFilesFilterSheets => 'Sheets';

  @override
  String get myFilesEmptyTitle => 'No files yet';

  @override
  String get myFilesEmptyMessage =>
      'Documents, sheets, charts, images and videos AURA makes for you in chat show up here.';

  @override
  String get myFilesEmptyFiltered => 'No files of this kind yet.';

  @override
  String get myFilesLoadFailed => 'Couldn\'t load your files.';

  @override
  String get myFilesRetry => 'Try again';

  @override
  String get myFilesLoadMore => 'Load more';

  @override
  String myFilesRowActions(String name) {
    return 'Actions for $name';
  }

  @override
  String get chatCreateImage => 'Create an image';

  @override
  String get chatCreateImagePrefix => 'Create an image of ';

  @override
  String get chatAttachFile => 'Attach file';

  @override
  String get chatFilesTitle => 'Files in this chat';

  @override
  String chatFilesCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return '$_temp0';
  }

  @override
  String chatFilesOfMax(int count, int max) {
    return '$count of $max';
  }

  @override
  String chatFilesRoom(int percent) {
    return 'Files use $percent% of the room set aside for them in each answer.';
  }

  @override
  String get chatFileModeWhole => 'Read whole';

  @override
  String get chatFileModeParts => 'Read in parts: too long to read whole';

  @override
  String get chatFileModeLeftOut =>
      'Doesn\'t fit right now: remove another file to make room';

  @override
  String get chatFileAlsoKnowledge => 'Also save to Knowledge';

  @override
  String get chatFileSavedToKnowledge => 'Saved to Knowledge';

  @override
  String get chatFilesPrivacyNote =>
      'Files stay until you remove them or delete this chat. Only models allowed to see private content read them.';

  @override
  String chatFileRemove(String name) {
    return 'Remove $name';
  }

  @override
  String chatFileRemoveFailed(String name) {
    return 'Couldn\'t remove $name. Try again.';
  }

  @override
  String chatFileKnowledgeFailed(String name) {
    return 'Couldn\'t save $name to Knowledge. Try again.';
  }

  @override
  String chatFileReading(String name) {
    return '$name · reading…';
  }

  @override
  String chatFileTooLarge(String name, int size) {
    return '$name is over $size MB. Split it or send a smaller copy.';
  }

  @override
  String get chatFilesFull =>
      'This chat holds as many files as it can. Remove one to add another.';

  @override
  String get chatFilesStorageFull =>
      'Your plan\'s storage is full. Remove files or documents to add more.';

  @override
  String chatFileUnreadable(String name) {
    return 'No text could be read from $name. Attach PDF, Word, Excel, CSV, slides, text, code or an image with text.';
  }

  @override
  String chatFileAttachFailed(String name) {
    return 'Couldn\'t attach $name. Try again.';
  }

  @override
  String chatTurnFilesRead(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Read $count files in this chat',
      one: 'Read the file in this chat',
    );
    return '$_temp0';
  }

  @override
  String chatTurnFilesReadSomeInParts(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Read $count files in this chat, some in parts',
      one: 'Read part of the file in this chat: it\'s too long to read whole',
    );
    return '$_temp0';
  }

  @override
  String get chatTurnFilesNoRoom =>
      'This chat\'s files didn\'t fit in this answer. Remove one to make room.';

  @override
  String get chatTurnFilesSkipped =>
      'Your files weren\'t read this time: no model allowed to see private content is free right now. Ask again in a few minutes.';

  @override
  String chatContextMeterTooltip(int percent) {
    return 'Context $percent% full';
  }

  @override
  String get chatContextTitle => 'Context window';

  @override
  String chatContextUsedOf(String used, String budget, int percent) {
    return '$used of $budget tokens used · $percent%';
  }

  @override
  String get chatContextPartInstructions => 'Instructions';

  @override
  String get chatContextPartFiles => 'Files in this chat';

  @override
  String get chatContextPartKnowledge => 'Knowledge';

  @override
  String get chatContextPartMemory => 'Memory';

  @override
  String get chatContextPartTools => 'Tool results';

  @override
  String get chatContextPartConversation => 'Conversation';

  @override
  String get chatContextPartSummary => 'Summary of earlier messages';

  @override
  String chatContextHistoryKept(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'The last $count messages are in full.',
      one: 'The last message is in full.',
      zero: 'No earlier messages are in full.',
    );
    return '$_temp0';
  }

  @override
  String get chatContextHistorySummarized => 'Earlier ones are in a summary.';

  @override
  String chatContextHistoryLeftOut(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count older messages were left out.',
      one: '1 older message was left out.',
    );
    return '$_temp0';
  }

  @override
  String chatContextWindowNote(String window, String reserve) {
    return 'The model has a $window window, and $reserve stays free for the reply.';
  }

  @override
  String chatContextMeasured(String model) {
    return 'Measured on the last reply · $model';
  }

  @override
  String get chatContextClose => 'Close';

  @override
  String get chatContextNewChat => 'Start a new chat';

  @override
  String get chatContextNewChatShort => 'New chat';

  @override
  String chatContextWarningTitle(int percent) {
    return 'This chat\'s context is $percent% full';
  }

  @override
  String get chatContextWarningBody =>
      'Earlier messages are summarized or left out to make room. A new chat starts empty.';

  @override
  String chatContextDraftAdds(String tokens) {
    return 'Your draft adds about $tokens tokens.';
  }

  @override
  String failurePlanLimitAtTime(String time) {
    return 'at $time';
  }

  @override
  String get failureMessagesHourTitle => 'You\'ve used this hour\'s messages';

  @override
  String failureMessagesHourMessage(String when) {
    return 'Your plan lets one hour use part of the day\'s messages. More come back $when, and the rest of today\'s messages are still there.';
  }

  @override
  String get failureMessagesDayTitle => 'You\'ve used today\'s messages';

  @override
  String failureMessagesDayMessage(String when) {
    return 'More come back $when. You can still read your chats and open your files.';
  }

  @override
  String get failureTokensHourTitle => 'You\'ve used this hour\'s tokens';

  @override
  String failureTokensHourMessage(String when) {
    return 'Your plan lets one hour use part of the day\'s tokens. More come back $when.';
  }

  @override
  String get failureTokensDayTitle => 'You\'ve used today\'s tokens';

  @override
  String failureTokensDayMessage(String when) {
    return 'You have used all the tokens this plan gives each member for today. They come back $when. Upgrade the plan to raise the limit.';
  }

  @override
  String get chatSourcesTitle => 'Sources';

  @override
  String chatSourcesMoreUnused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count more read, not used',
      one: '1 more read, not used',
    );
    return '$_temp0';
  }

  @override
  String chatSourcesOnlyUnused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count sources read, not used',
      one: '1 source read, not used',
    );
    return '$_temp0';
  }

  @override
  String get chatSourcesHideUnused => 'Hide the sources not used';

  @override
  String get chatSourceAttachedFile => 'Attached file';

  @override
  String get chatSourceAttachedToChat => 'Attached to this chat';

  @override
  String get chatSourceReadWhole => 'read whole';

  @override
  String get chatSourceReadParts => 'read in parts';

  @override
  String get chatSourceDocument => 'Document';

  @override
  String get chatSourceKnowledge => 'Your knowledge';

  @override
  String get chatSourcePublicLibrary => 'Public library';

  @override
  String get chatSourceWeb => 'Web page';

  @override
  String get chatSourceFromRequest => 'Sent with the request';

  @override
  String get chatAboutTitle => 'About this answer';

  @override
  String chatAboutReadFilesShort(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Read $count files',
      one: 'Read 1 file',
    );
    return '$_temp0';
  }

  @override
  String chatAboutReadFilesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Read $count files from this chat',
      one: 'Read 1 file from this chat',
    );
    return '$_temp0';
  }

  @override
  String chatAboutFileInParts(String name) {
    return '$name (in parts)';
  }

  @override
  String get chatAboutBackupShort => 'Backup model';

  @override
  String get chatAboutBackupTitle => 'A backup model answered';

  @override
  String get chatAboutBackupText =>
      'Your usual model didn\'t respond, so AURA used another one.';

  @override
  String get chatAboutActionsShort => 'Actions need your OK';

  @override
  String get chatAboutActionsTitle => 'Actions need your OK';

  @override
  String get chatAboutReducedShort => 'Reduced mode';

  @override
  String get permModeAsk => 'Asks first';

  @override
  String get permModePlan => 'Shows a plan';

  @override
  String get permModeEdits => 'Edits files freely';

  @override
  String get permModeAuto => 'Works on its own';

  @override
  String get permModeAskDesc => 'Before anything that needs your OK';

  @override
  String get permModePlanDesc => 'You approve it once, then it works';

  @override
  String get permModeEditsDesc => 'Still asks for everything else';

  @override
  String get permModeAutoDesc => 'Except for what always asks';

  @override
  String get permModeSheetTitle => 'Permission mode';

  @override
  String get permModeSheetIntro =>
      'For this chat only. Settings holds the default for new chats.';

  @override
  String get engineerStatusNeedsAnswer => 'Waiting for your answer';

  @override
  String engineerSessionWorkingInCommit(String folder) {
    return 'Working in $folder, from your last commit';
  }

  @override
  String get engineerSessionFolderUntrusted =>
      'This folder isn\'t trusted on your computer, so commands and changes also need a yes there.';

  @override
  String get permModeStillAsks => 'Asks on your computer';

  @override
  String get permModeComputerNote =>
      'This session works on your computer. From the phone or the website, every command and file change there asks you first, in every mode.';

  @override
  String chatStepsWaitingCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count waiting for your OK',
      one: '1 waiting for your OK',
    );
    return '$_temp0';
  }

  @override
  String get chatStepTerminalOff =>
      'Not run: terminal commands from the phone are off on your computer. Turn on \"Allow terminal commands from phone\" in AURA there.';

  @override
  String get permModeProTeam => 'Pro and Team';

  @override
  String permModeChipTooltip(String mode) {
    return 'Permission mode: $mode';
  }

  @override
  String get permAllowOnce => 'Allow once';

  @override
  String get permAllowChat => 'Allow for this chat';

  @override
  String get permAlwaysAllow => 'Always allow';

  @override
  String get permDeny => 'Deny';

  @override
  String get permDenyExplain => 'Deny and explain';

  @override
  String get permNotCovered => 'Not covered by your rules for this chat.';

  @override
  String get permLockNote => 'AURA always asks for this. Rules can\'t skip it.';

  @override
  String get permRememberForChat => 'Remember for this chat';

  @override
  String permRuleWillSave(String rule) {
    return 'Saves the rule $rule';
  }

  @override
  String permPlanFor(String goal) {
    return 'Plan for: $goal';
  }

  @override
  String get permPlanTitle => 'Plan to approve';

  @override
  String get permPlanRuns => 'Runs';

  @override
  String get permPlanAsks => 'Asks';

  @override
  String get permPlanApprove => 'Approve plan and run';

  @override
  String get permPlanChange => 'Change plan';

  @override
  String get permRunningBanner => 'Running on your approval';

  @override
  String permRunningMode(String mode) {
    return 'Mode: $mode';
  }

  @override
  String get permStop => 'Stop';

  @override
  String get permLockPrivateContent => 'Private content leaving AURA';

  @override
  String get permLockMoney => 'Money';

  @override
  String get permLockDelete => 'Deleting';

  @override
  String get permLockOutside => 'Sending outside AURA';

  @override
  String get permLockDeploy => 'Deploys and live systems';

  @override
  String get permLockRemoteDevice => 'Your computer from a phone or the web';

  @override
  String get permLockSecret => 'Secrets';

  @override
  String get permLockOperatorRule => 'Operator rules that say confirm';

  @override
  String get permLockOther => 'Always asks';

  @override
  String get permTitle => 'Permissions';

  @override
  String get permTileSubtitle => 'Modes, saved rules and what ran';

  @override
  String get permDefaultModeSaved => 'Default mode saved';

  @override
  String get permAllowHeader => 'You always allow';

  @override
  String get permAskHeader => 'Asks every time';

  @override
  String get permDenyHeader => 'Never allowed';

  @override
  String get permNoRules =>
      'Nothing yet. When AURA asks, you can choose Always allow.';

  @override
  String get permScopeChat => 'This chat';

  @override
  String get permScopeAlways => 'Always';

  @override
  String get permScopeScheduled => 'Scheduled runs';

  @override
  String get permRevoke => 'Remove';

  @override
  String get permRevokeTitle => 'Remove this rule?';

  @override
  String permRevokeBody(String rule) {
    return 'AURA will ask again for $rule from the next call.';
  }

  @override
  String get permRevoked => 'Rule removed';

  @override
  String get permAddRule => 'Add rule';

  @override
  String get permAddRuleEffect => 'What AURA does';

  @override
  String get permAddRuleKind => 'Kind of action';

  @override
  String get permAddRulePattern => 'Pattern (optional)';

  @override
  String get permAddRulePatternHint => 'For example: npm test *';

  @override
  String get permAddRuleScope => 'Applies to';

  @override
  String get permAddRuleSave => 'Save rule';

  @override
  String get permRuleAdded => 'Rule saved';

  @override
  String get permChangeFailed => 'Couldn\'t save the change. Try again.';

  @override
  String get permAddRuleNeedsChat =>
      'On your plan, rules last for one chat. Save them from that chat\'s approval card.';

  @override
  String get permKindCommand => 'Command';

  @override
  String get permKindEdit => 'Edit files';

  @override
  String get permKindClone => 'Clone a repository';

  @override
  String get permKindPush => 'Push';

  @override
  String get permKindOtherTool => 'Another tool';

  @override
  String get permToolName => 'Tool name';

  @override
  String get permAlwaysAsksTitle => 'Always asks';

  @override
  String get permAlwaysAsksIntro => 'No mode or rule can skip these.';

  @override
  String get permActivityTitle => 'Activity';

  @override
  String get permActivityEmpty => 'Nothing has run on a rule yet.';

  @override
  String permActivityRan(String tool) {
    return 'Ran $tool';
  }

  @override
  String get permActivityRuleAdded => 'Rule added';

  @override
  String get permActivityRuleRevoked => 'Rule revoked';

  @override
  String get permActivityDefaultMode => 'Default mode changed';

  @override
  String get permActivityOther => 'Permission change';

  @override
  String get permUnsupported =>
      'This server doesn\'t offer permission modes yet. Every action asks, as before.';

  @override
  String permLimits(int hours, int days) {
    return 'Chat rules last $hours hours. Always rules are asked again after $days days.';
  }

  @override
  String permRunLimit(int actions, int minutes) {
    return 'A run pauses and asks after $actions actions or $minutes minutes without asking.';
  }

  @override
  String get chatStepStartingBackground => 'Starting a background command';

  @override
  String get chatStepStartedBackground => 'Started a background command';

  @override
  String get chatStepBackgroundFailed => 'Background command didn\'t start';

  @override
  String get chatStepReadingBackground => 'Reading background output';

  @override
  String get chatStepReadBackground => 'Read background output';

  @override
  String get chatStepListingBackground => 'Checking background commands';

  @override
  String get chatStepListedBackground => 'Checked background commands';

  @override
  String get chatStepStoppingBackground => 'Stopping a background command';

  @override
  String get chatStepStoppedBackground => 'Stopped a background command';

  @override
  String get ideBottomJobs => 'Jobs';

  @override
  String get jobsTitle => 'Background commands';

  @override
  String get jobsStopAll => 'Stop all';

  @override
  String get jobsStop => 'Stop';

  @override
  String get jobsView => 'View';

  @override
  String get jobsRunning => 'Running';

  @override
  String get jobsEnded => 'Ended';

  @override
  String get jobsStopConfirmTitle => 'Stop this background command?';

  @override
  String get jobsStopFailed => 'Couldn\'t stop the command. Try again.';

  @override
  String get jobsNoWorkspace =>
      'Open a folder and an Engineer chat to see its background commands.';

  @override
  String get jobsEmpty => 'No background commands in this chat.';

  @override
  String get jobsLoadFailed =>
      'Couldn\'t load background commands. Trying again…';

  @override
  String get jobsCloseOutput => 'Close output';

  @override
  String get jobsWaitingForOutput => 'Waiting for output…';

  @override
  String get jobsNoOutput => 'This command printed nothing.';

  @override
  String jobsRunningCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count background commands running',
      one: '1 background command running',
    );
    return '$_temp0';
  }

  @override
  String jobsExitCode(int code) {
    return 'Exit $code';
  }

  @override
  String jobsStopAllConfirmTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Stop $count running commands?',
      one: 'Stop 1 running command?',
    );
    return '$_temp0';
  }

  @override
  String loginResumingAs(String name) {
    return 'Signing you back in as $name';
  }

  @override
  String get loginUseAnotherAccount => 'Use another account';

  @override
  String get loginKeepSignedIn => 'Keep me signed in on this computer';

  @override
  String get loginKeepSignedInHint =>
      'Untick on a shared computer. You\'ll sign in each time you open AURA.';

  @override
  String get loginSavedSessionRefused =>
      'Your saved sign-in on this computer has ended. It may have been signed out from another device or not used for 30 days. Sign in again — everything on this device is still here.';

  @override
  String get ideStatusUpdateReady => 'Update ready · restart';

  @override
  String get ideUpdateWhenQuitting => 'When I quit';

  @override
  String get ideUpdateWillInstallOnQuit =>
      'The update installs when you quit AURA.';

  @override
  String get ideSettingsUpdates => 'Updates';

  @override
  String appUpdateReadyTitle(String version) {
    return 'AURA $version is ready';
  }

  @override
  String appUpdateReadyBody(int build) {
    return 'Build $build is downloaded from AURA\'s GitHub releases and checked. Android asks you to confirm the install, then AURA reopens where you were.';
  }

  @override
  String get appUpdateInstall => 'Install update';

  @override
  String get appUpdateLater => 'Later';

  @override
  String get appUpdateReadyMeta => 'Signature and SHA-256 checked';

  @override
  String get appUpdateNeedsPermission =>
      'Allow AURA to install apps on the page that just opened, then tap Install update again.';

  @override
  String get appUpdateChecksumFailed =>
      'The download didn\'t match its checksum, so AURA deleted it. Try again later.';

  @override
  String appUpdateFailed(String error) {
    return 'Couldn\'t update: $error';
  }

  @override
  String get updateRequiredTitle => 'Update AURA to keep going';

  @override
  String updateRequiredBody(int build, int minBuild) {
    return 'This version (build $build) no longer works with your server. You need build $minBuild or newer.';
  }

  @override
  String get updateRequiredDownload => 'Download and install';

  @override
  String get updateRequiredOpenDownloads => 'Open the download page';

  @override
  String get updateRequiredWhatChanged => 'What changed';

  @override
  String get updateRequiredSafe =>
      'Your chats and files are safe on the server. The update comes from AURA\'s GitHub releases.';

  @override
  String get updatesTitle => 'Updates';

  @override
  String get updatesVersionLabel => 'Version';

  @override
  String get updatesSourceBuild =>
      'This build was made from source, so it doesn\'t update itself.';

  @override
  String get updatesUpToDate => 'Up to date';

  @override
  String get updatesNonePublished =>
      'No update has been published yet. AURA looks again by itself.';

  @override
  String updatesAvailable(int build) {
    return 'Build $build is available';
  }

  @override
  String updatesReady(int build) {
    return 'Build $build is downloaded and ready to install';
  }

  @override
  String get updatesChecking => 'Checking for updates…';

  @override
  String updatesCheckFailed(String error) {
    return 'Couldn\'t check for updates: $error';
  }

  @override
  String get updatesCheckNow => 'Check for updates';

  @override
  String get updatePermissionTitle => 'Let AURA update itself';

  @override
  String get updatePermissionBody =>
      'Android asks for this once. On the next page, turn on \"Allow from this source\", then come back.';

  @override
  String get updatePermissionThenQuiet =>
      'After that, new versions install when you leave AURA. Your chats stay where they are.';

  @override
  String get updatePermissionThenConfirm =>
      'After that, AURA downloads new versions and Android asks you to confirm each one. Your chats stay where they are.';

  @override
  String get updatePermissionOpen => 'Open the setting';

  @override
  String get updatePermissionNotNow => 'Not now';

  @override
  String updatesUpToDateMinutes(int minutes) {
    String _temp0 = intl.Intl.pluralLogic(
      minutes,
      locale: localeName,
      other: 'Up to date · checked $minutes minutes ago',
      one: 'Up to date · checked 1 minute ago',
      zero: 'Up to date · checked just now',
    );
    return '$_temp0';
  }

  @override
  String updatesUpToDateHours(int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      hours,
      locale: localeName,
      other: 'Up to date · checked $hours hours ago',
      one: 'Up to date · checked 1 hour ago',
    );
    return '$_temp0';
  }

  @override
  String updatesReadyOnClose(String version) {
    return '$version is ready. It installs when you close AURA.';
  }

  @override
  String updatesReadyOnLeave(String version) {
    return '$version is ready. It installs after you leave AURA.';
  }

  @override
  String updatesReadyRemoteControl(String version) {
    return '$version is ready. While this computer can be controlled from your phone, it waits for you to install it here.';
  }

  @override
  String updatesWaitingForWifi(int build) {
    return 'Build $build is available. It downloads when you\'re on Wi-Fi.';
  }

  @override
  String get updatesAuto => 'Update automatically';

  @override
  String get updatesAutoHelpPhone =>
      'Downloads on Wi-Fi and installs after you leave AURA.';

  @override
  String get updatesAutoHelpPhoneConfirm =>
      'Downloads on Wi-Fi. Android asks you to confirm each install.';

  @override
  String get updatesAutoHelpDesktop =>
      'Downloads in the background and installs when you close AURA. Turn this off to choose when each update installs.';

  @override
  String get updatesPermissionMissing =>
      'Android doesn\'t let AURA install updates yet.';

  @override
  String get updatesTrust =>
      'Updates come from AURA\'s GitHub releases. AURA checks each one\'s signature and SHA-256 before it installs anything.';

  @override
  String get updatesDaemonLabel => 'File access program';

  @override
  String updatesDaemonBehind(int daemonBuild, int appBuild) {
    return 'Build $daemonBuild is running, but this app is build $appBuild. Restart file access to use the new build.';
  }

  @override
  String get updatesDaemonUnknown =>
      'Not running, or too old to report its build';

  @override
  String get updatesDaemonRestart => 'Restart file access';

  @override
  String get skillsLead =>
      'AURA picks the right skill for you. Tap one to read it or use it now.';

  @override
  String get skillsSearchHint => 'Search skills';

  @override
  String get skillsGroupAll => 'All';

  @override
  String get skillsGroupEveryday => 'Everyday';

  @override
  String get skillsGroupResearch => 'Research';

  @override
  String get skillsGroupCode => 'Code';

  @override
  String get skillsGroupPlanning => 'Planning';

  @override
  String get skillsGroupMoney => 'Money';

  @override
  String get skillsGroupDecisions => 'Decisions';

  @override
  String get skillsGroupHealth => 'Health';

  @override
  String get skillsGroupProduct => 'Product';

  @override
  String skillsGroupHeading(String group, int count) {
    return '$group · $count';
  }

  @override
  String get skillsNoResults => 'No skill matches that search.';

  @override
  String get skillsAnalyst => 'Analyst';

  @override
  String skillDetailMeta(String group) {
    return 'AURA skill · $group · every plan';
  }

  @override
  String get skillWorksWithAny => 'Works with any agent';

  @override
  String skillWorksWith(String agents) {
    return 'Works with $agents';
  }

  @override
  String get skillUseInNewChat => 'Use in a new chat';

  @override
  String get skillUseHere => 'Use in this chat';

  @override
  String skillPicked(String name) {
    return '$name is on for this chat.';
  }

  @override
  String skillChipLabel(String name) {
    return 'Skill: $name';
  }

  @override
  String get skillChipRemove => 'Remove the picked skill';

  @override
  String get skillChipHint => 'Stays on until you remove it';

  @override
  String get engineerCloudReasonPlan => 'Cloud sessions come with Pro and Team';

  @override
  String get engineerCloudConsentPointWhere =>
      'Cloud sessions run on AURA\'s servers, not on your computer.';

  @override
  String get engineerCloudConsentPointCopy =>
      'AURA copies the GitHub repository you choose into a private workspace in the United States.';

  @override
  String get engineerCloudConsentPointRead =>
      'AURA\'s server can read your code, messages and results, because it needs them to do the work.';

  @override
  String get engineerCloudConsentPointModels =>
      'Parts of your code go to the AI models AURA uses, including Claude by Anthropic.';

  @override
  String get engineerCloudConsentPointKept =>
      'An unused workspace is deleted after 72 hours. The session\'s record is deleted 30 days after you last use it, or when you delete it.';

  @override
  String get engineerCloudConsentPointWithdraw =>
      'You can withdraw this at any time in Settings.';

  @override
  String get engineerCloudConsentStatusOn => 'Cloud sessions notice: agreed';

  @override
  String get engineerCloudConsentStatusOnSubtitle =>
      'AURA\'s servers can copy and run the repositories you choose';

  @override
  String get engineerCloudConsentWithdrawTitle => 'Stop using cloud sessions?';

  @override
  String get engineerCloudConsentWithdrawBody =>
      'Cloud sessions stop until you agree again. Your existing sessions stay until you delete them or they expire.';

  @override
  String get engineerCloudConsentWithdrawn =>
      'Withdrawn. Cloud sessions will ask again before they run anything.';

  @override
  String get engineerCloudApprovalLoadFailed =>
      'Couldn\'t load what this session is waiting for.';

  @override
  String engineerCloudApprovalTools(String tools) {
    return 'Waiting to run: $tools';
  }

  @override
  String get engineerCloudApprovalDenied =>
      'You said no. Nothing was run. Send a message to carry on.';

  @override
  String get engineerCloudApprovalElsewhere =>
      'This was approved on another device. Check again to see the result.';

  @override
  String get engineerCloudApprovalExpired =>
      'This approval has expired. Nothing was run. Send a message to ask again.';

  @override
  String get engineerCloudApprovalGone =>
      'Nothing is waiting any more. Send a message to carry on.';

  @override
  String get engineerCloudApproveFailed =>
      'Couldn\'t confirm that your approval reached the server. If it\'s still waiting, try again.';

  @override
  String get engineerCloudDelete => 'Delete session';

  @override
  String get engineerCloudDeleteTitle => 'Delete this cloud session?';

  @override
  String get engineerCloudDeleteBody =>
      'Its messages, results and copy of the repository are deleted from AURA\'s servers. Your GitHub repository isn\'t touched.';

  @override
  String get engineerCloudDeleteFailed =>
      'Couldn\'t delete this session. Try again.';

  @override
  String failureMessagesDayCountTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count messages',
      one: '1 message',
    );
    return 'You\'ve used today\'s $_temp0';
  }

  @override
  String failureNextPlanDay(String plan, int count) {
    return '$plan gives $count messages a day.';
  }

  @override
  String get failureCodingTokensTitle =>
      'You\'ve used this month\'s coding allowance';

  @override
  String failureCodingTokensMessage(String when) {
    return 'Coding work starts again $when. You can keep chatting.';
  }

  @override
  String failureMadeFilesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count files',
      one: '1 file',
    );
    return 'You\'ve made this month\'s $_temp0';
  }

  @override
  String failureMadeImagesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count images',
      one: '1 image',
    );
    return 'You\'ve made this month\'s $_temp0';
  }

  @override
  String failureMadeVideosTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count videos',
      one: '1 video',
    );
    return 'You\'ve made this month\'s $_temp0';
  }

  @override
  String failureMadeMessage(String when) {
    return 'You can make more $when. Upgrade the plan to raise the limit.';
  }

  @override
  String uploadsPausedYours(String over, String plan) {
    return 'Your files are $over over the $plan plan. You can keep chatting. New uploads are paused until you delete some files or change your plan.';
  }

  @override
  String uploadsPausedMember(String over, String plan) {
    return 'This team\'s files are $over over the $plan plan. You can keep chatting. New uploads are paused until the owner makes room or changes the plan.';
  }

  @override
  String get uploadsPausedManage => 'Manage files';

  @override
  String planNoticeMessagesHour(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count messages',
      one: '1 message',
    );
    return '$_temp0 left this hour';
  }

  @override
  String planNoticeMessagesDay(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count messages',
      one: '1 message',
    );
    return '$_temp0 left today';
  }

  @override
  String planNoticeMessagesMonth(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count messages',
      one: '1 message',
    );
    return '$_temp0 left this month';
  }

  @override
  String planNoticeTokensHour(int percent) {
    return 'You\'ve used $percent% of this hour\'s tokens';
  }

  @override
  String planNoticeTokensDay(int percent) {
    return 'You\'ve used $percent% of today\'s tokens';
  }

  @override
  String planNoticeTokensMonth(int percent) {
    return 'You\'ve used $percent% of this month\'s tokens';
  }

  @override
  String planNoticeBack(String when) {
    return 'More come back $when.';
  }

  @override
  String get codeSteerNow => 'Send now';

  @override
  String get codeSteerAfter => 'After this turn';

  @override
  String get codeSteerHint =>
      'Send now: AURA reads it before its next step. Nothing running is cut off.';

  @override
  String get codeSteerTooLong =>
      'Too long to send now. It can go after this turn.';

  @override
  String get codeSteerSending => 'Sending it to AURA…';

  @override
  String get codeSteerSent => 'Sent. AURA reads it before its next step.';

  @override
  String get codeSteerFailed =>
      'Couldn\'t send it now. It goes when this turn ends.';

  @override
  String get codeSteered => 'You added while it worked';

  @override
  String get codeBackToRunning =>
      'You\'re back. It carried on while you were away.';

  @override
  String get codeEarlierTrimmed =>
      'Earlier messages in this session are no longer kept.';

  @override
  String get codeReplyNone => 'This turn ended without an answer.';

  @override
  String codeStoppedEarlySteps(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count steps weren\'t done',
      one: '1 step wasn\'t done',
      zero: 'Some of the work wasn\'t done',
    );
    return '$_temp0';
  }

  @override
  String get codeStoppedEarlyWithheld =>
      'A result looked unsafe to read, so AURA left it out and stopped there.';

  @override
  String get codeStoppedEarlyLimit =>
      'The time or tries for one turn ran out. Send a message to carry on.';

  @override
  String get codeStoppedEarlyUnfinished =>
      'AURA couldn\'t get past a step. The answer above says what it needs.';

  @override
  String get codeStoppedEarlyAllowance => 'Today\'s allowance is used up';

  @override
  String codeStoppedEarlyAllowanceResets(String time) {
    return 'I didn\'t open your repository for this message. The allowance resets at $time.';
  }

  @override
  String get codeStoppedEarlyAllowanceText =>
      'I didn\'t open your repository for this message. Send it again after the allowance resets.';

  @override
  String codeStoppedEarlyAllowanceMid(String time) {
    return 'AURA stopped before it could finish this message. The allowance resets at $time.';
  }

  @override
  String get codeStoppedEarlyAllowanceMidText =>
      'AURA stopped before it could finish this message. Send it again after the allowance resets.';

  @override
  String get codeStoppedEarlyCut => 'The answer ran out of room';

  @override
  String get codeStoppedEarlyCutText =>
      'All the steps are done, and only the text is incomplete.';

  @override
  String codeStoppedEarlyCutSteps(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'The text is incomplete, and $count steps weren\'t done.',
      one: 'The text is incomplete, and 1 step wasn\'t done.',
    );
    return '$_temp0';
  }

  @override
  String get codeCarryOn => 'Carry on';

  @override
  String get codeCarryOnMessage =>
      'Carry on with your last answer from exactly where it stopped, without repeating it.';

  @override
  String get codeCarryOnWithout => 'Carry on without it';

  @override
  String get codeCarryOnWithoutMessage =>
      'Carry on with the rest of the work, without the result that was left out.';

  @override
  String get codeStoppedEarlyTask => 'This task has reached its limit';

  @override
  String get codeStoppedEarlyTaskText =>
      'What is ready is saved, and nothing else is running. Going on uses more of today\'s allowance.';

  @override
  String get codeStoppedEarlyTaskKept =>
      'What is ready is kept. Send a message whenever you want the rest.';

  @override
  String get codeFinishTheRest => 'Finish the rest';

  @override
  String get codeFinishTheRestMessage =>
      'Finish the parts of the task that aren\'t done yet, then join everything and run the tests.';

  @override
  String get codeKeepWhatIsReady => 'Keep what\'s ready';

  @override
  String codeAgentsRunning(int running, int total) {
    String _temp0 = intl.Intl.pluralLogic(
      running,
      locale: localeName,
      other: '$running of $total parts running',
      one: '1 of $total parts running',
    );
    return '$_temp0';
  }

  @override
  String codeAgentsDone(int done, int total) {
    String _temp0 = intl.Intl.pluralLogic(
      total,
      locale: localeName,
      other: '$done of $total parts done',
    );
    return '$_temp0';
  }

  @override
  String codeAgentsLimitUsed(int percent) {
    return '$percent% of this task\'s limit';
  }

  @override
  String get codeAgentWaiting => 'Waiting for its turn';

  @override
  String get codeAgentNotStarted => 'Not started';

  @override
  String get codeAgentReported => 'Report is ready';

  @override
  String get codeAgentFailed => 'Not finished';

  @override
  String get codeAgentFailedTwice =>
      'Failed once, then tried again on a stronger model. Not finished';

  @override
  String get codeAgentStopped => 'You stopped this part';

  @override
  String get codeAgentModel => 'Model';

  @override
  String get codeAgentWhy => 'Why this model';

  @override
  String get codeAgentSimple => 'Simple';

  @override
  String get codeAgentReading => 'A lot to read';

  @override
  String get codeAgentMedium => 'Medium';

  @override
  String get codeAgentHard => 'Hard';

  @override
  String get codeAgentMayChange => 'May change';

  @override
  String get codeAgentReadsOnly => 'Nothing. It only reads and reports.';

  @override
  String get codeAgentAskedTo => 'Asked to';

  @override
  String get codeAgentWork => 'What it did';

  @override
  String get codeAgentEnded => 'How it ended';

  @override
  String get codeAgentStop => 'Stop this part';

  @override
  String get codeAgentStopping => 'Stopping…';

  @override
  String get codeAgentStopNote => 'The other parts go on.';

  @override
  String get codeAgentStopFailed => 'Couldn\'t stop it. Try again.';

  @override
  String get codeReviewChanges => 'Review changes';

  @override
  String get codeDraftPullRequest => 'Draft pull request';

  @override
  String get codeDraftPullRequestMessage =>
      'Open a draft pull request with the changes from this session.';

  @override
  String get codePullRequestOpened => 'Draft pull request opened';

  @override
  String codeTestsPassed(int passed) {
    String _temp0 = intl.Intl.pluralLogic(
      passed,
      locale: localeName,
      other: '$passed tests passed',
      one: '1 test passed',
    );
    return '$_temp0';
  }

  @override
  String codeTestsFailed(int failed, int total) {
    return '$failed of $total tests failed';
  }

  @override
  String codeMoreFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'and $count more files',
      one: 'and 1 more file',
    );
    return '$_temp0';
  }

  @override
  String get codePlaceCloud => 'Cloud';

  @override
  String get codeWorking => 'Working on it…';

  @override
  String get pendingActionsTaskNoReminder =>
      'It goes to Tasks. AURA can\'t send a reminder yet.';

  @override
  String get pendingActionsTasksSaved =>
      'Saved to Tasks. AURA can\'t send a reminder yet.';

  @override
  String get newProjectRunsNowhere =>
      'A build has nowhere to run yet. Connect a computer to start one.';

  @override
  String get accountLockTitle => 'Ask who it is when AURA opens';

  @override
  String get accountLockSubtitle =>
      'With this phone\'s fingerprint, face or passcode';

  @override
  String get accountLockReason => 'Confirm it\'s you to change this';

  @override
  String get accountLockUnchanged =>
      'Nothing changed, because your phone didn\'t confirm it\'s you.';

  @override
  String get permManage => 'Default and saved rules';

  @override
  String get knowledgeDocumentDeleted => 'Document deleted';

  @override
  String get chatOpensInCode => 'Code';

  @override
  String get settingsVersionUnknown => 'Built from source';

  @override
  String get engineerCloudReadNotice => 'Read the cloud notice';

  @override
  String get sideMenuNews => 'New notifications';

  @override
  String sideMenuWaitingAll(int count) {
    return 'See all $count';
  }

  @override
  String get inboxKindSkill => 'Skill';

  @override
  String get inboxNeedsYouUnknown =>
      'Couldn\'t check everything that may be waiting. Pull down to try again.';

  @override
  String get searchHint => 'Search';

  @override
  String get searchIntro => 'Search your chats, files and tasks.';

  @override
  String get searchAll => 'All';

  @override
  String get searchChats => 'Chats';

  @override
  String get searchFiles => 'Files';

  @override
  String get searchTasks => 'Tasks';

  @override
  String get searchClear => 'Clear search';

  @override
  String searchNothing(String query) {
    return 'Nothing found for “$query”';
  }

  @override
  String get searchReading => 'Still looking through older messages…';

  @override
  String get searchFilesIncomplete =>
      'Your files couldn\'t be searched right now.';

  @override
  String get searchFileMade => 'Made by AURA';

  @override
  String get searchFileAdded => 'Document you added';

  @override
  String get searchTaskDone => 'Done';

  @override
  String get chatAddCamera => 'Camera';

  @override
  String get chatAddPhotos => 'Photos';

  @override
  String get chatAddFiles => 'Files';

  @override
  String get chatAddSkill => 'Use a skill';

  @override
  String get chatMyDocuments => 'My documents';

  @override
  String get chatMyDocumentsOn => 'AURA may search them in this chat';

  @override
  String get chatMyMemory => 'My memory';

  @override
  String get chatMyMemoryOn => 'AURA may use it in this chat';

  @override
  String get chatSourceOff => 'Off for this chat only';

  @override
  String get chatCameraUnavailable =>
      'AURA could not open the camera or your photos. Check its permissions in your phone settings.';

  @override
  String get chatModelMore => 'More models';

  @override
  String get chatStartExplain => 'Explain something';

  @override
  String get chatStartExplainWords => 'Explain ';

  @override
  String get chatStartWrite => 'Write a message';

  @override
  String get chatStartWriteWords => 'Write a message to ';

  @override
  String get chatStartCode => 'Work on code';

  @override
  String chatContinueNamed(String title) {
    return 'Continue: $title';
  }

  @override
  String chatMoreContext(int percent) {
    return 'Context: $percent% full';
  }

  @override
  String chatMoreFiles(int count) {
    return 'Files in this chat ($count)';
  }

  @override
  String get settingsPersonalizationTitle => 'Personalization';

  @override
  String get settingsPersonalizationSubtitle => 'Memory, skills';

  @override
  String get settingsAppearanceLanguageTitle => 'Appearance and language';

  @override
  String get settingsPermissionsSubtitle => 'When AURA asks first';

  @override
  String get settingsAppsTitle => 'Connected apps';

  @override
  String get settingsAppsSubtitle => 'Computers, GitHub';

  @override
  String get settingsContactUs => 'Contact us';

  @override
  String get settingsTeamTitle => 'Team';

  @override
  String get personalizationUseMemory => 'Use my memory';

  @override
  String get personalizationUseMemoryHint =>
      'In every chat, unless you turn it off there';

  @override
  String get personalizationRemembers => 'What AURA remembers';

  @override
  String get personalizationEmpty =>
      'Nothing yet. AURA keeps what matters as you chat, or you can add it.';

  @override
  String get personalizationAdd => 'Add something';

  @override
  String get personalizationAddHint => 'For example: I prefer short answers';

  @override
  String get personalizationEdit => 'Edit';

  @override
  String get personalizationRemove => 'Remove';

  @override
  String get personalizationMore => 'Edit or remove';

  @override
  String get personalizationEditTitle => 'Edit what AURA remembers';

  @override
  String get personalizationSkills => 'Skills AURA can use';

  @override
  String personalizationSkillsWaiting(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count wait for your OK',
      one: '1 waits for your OK',
    );
    return '$_temp0';
  }

  @override
  String get personalizationClear => 'Clear all memory';

  @override
  String get personalizationClearTitle => 'Clear all memory?';

  @override
  String get personalizationClearBody =>
      'AURA forgets everything it remembers about you, in every chat. This can\'t be undone.';

  @override
  String get personalizationCleared => 'AURA forgot everything.';

  @override
  String get personalizationClearedLater =>
      'Cleared here. AURA\'s server finishes the next time it can be reached.';

  @override
  String get permInNewChats => 'In new chats, AURA';

  @override
  String get permHistory => 'What you allowed and refused';

  @override
  String get permAdvanced => 'Advanced';

  @override
  String get permAdvancedHint => 'Add a rule, what always asks, and what ran';

  @override
  String get permSharing => 'Sharing your code';

  @override
  String permUntil(String date) {
    return 'Until $date';
  }

  @override
  String get computersTitle => 'Computers';

  @override
  String get computersSubtitle => 'Phone control and sign-ins';

  @override
  String get computersControlled =>
      'You can start and steer code sessions there.';

  @override
  String get computersStop => 'Stop phone control';

  @override
  String computersStopTitle(String name) {
    return 'Stop controlling $name?';
  }

  @override
  String get computersStopBody =>
      'Your phone and the web can\'t start or steer code sessions there until you add it again. It stays signed in.';

  @override
  String get computersStopped => 'Phone control stopped.';

  @override
  String get computersSignOut => 'Sign it out';

  @override
  String computersSignOutTitle(String name) {
    return 'Sign $name out?';
  }

  @override
  String get computersSignOutBody =>
      'AURA is signed out on that computer at once, and phone control stops. Use it for a computer you lost or no longer have.';

  @override
  String computersSignedOut(String name) {
    return '$name is signed out.';
  }

  @override
  String get computersSignOutFailed => 'Couldn\'t sign it out. Try again.';

  @override
  String get computersOther => 'Also signed in';

  @override
  String get computersOtherHint =>
      'A computer moves up to the list when AURA is opened on it.';

  @override
  String get computersKindApp => 'AURA for Windows';

  @override
  String get computersKindHelper => 'AURA\'s helper for files and commands';

  @override
  String get computersSignInsFailed =>
      'Couldn\'t load where you are signed in. Pull down to try again.';

  @override
  String get computersNone => 'No computer yet';

  @override
  String get computersNoneHint =>
      'Add one below to run code sessions on it from here.';

  @override
  String get computersAdd => 'Add a computer';

  @override
  String get computersStepInstall => '1. Install AURA for Windows';

  @override
  String get computersStepInstallHint =>
      'Copy the link, open it there and sign in';

  @override
  String get computersCopyLink => 'Copy the link';

  @override
  String get computersStepPair => '2. Pair it with a code';

  @override
  String get computersStepAllow => '3. Allow phone control and share a folder';

  @override
  String get computersStepAllowHint =>
      'On the computer: Settings, then Remote Control';

  @override
  String planUsageHour(String used, String allowed) {
    return 'Messages this hour: $used of $allowed';
  }

  @override
  String planUsageDay(String used, String allowed) {
    return 'Messages today: $used of $allowed';
  }

  @override
  String planUsageStorage(String used, String allowed) {
    return 'Storage: $used of $allowed';
  }

  @override
  String planUsageTextHour(int percent) {
    return 'Text read and written this hour: $percent% used';
  }

  @override
  String planUsageTextDay(int percent) {
    return 'Text read and written today: $percent% used';
  }

  @override
  String planUsageTextMonth(int percent) {
    return 'Text read and written this month: $percent% used';
  }

  @override
  String planUsageCodeMonth(int percent) {
    return 'Code this month: $percent% used';
  }

  @override
  String planUsageMoreAt(String time) {
    return 'More messages at $time';
  }

  @override
  String get planCompare => 'Compare plans';

  @override
  String get planCompareDay => 'Messages a day';

  @override
  String get planCompareCloud => 'Cloud code';

  @override
  String get planCompareShared => 'Shared chats';

  @override
  String get planCompareNoLimit => 'No limit';

  @override
  String get planNotOnSale => 'Pro and Team are not on sale in the app yet.';

  @override
  String personalizationShowAll(int count) {
    return 'Show all $count';
  }

  @override
  String get settingsSignInSubtitle => 'Google, email, two-step verification';
}
