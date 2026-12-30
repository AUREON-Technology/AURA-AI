// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Arabic (`ar`).
class AppLocalizationsAr extends AppLocalizations {
  AppLocalizationsAr([String locale = 'ar']) : super(locale);

  @override
  String get chatArchive => 'أرشف';

  @override
  String get chatUnarchive => 'طلّع من الأرشيف';

  @override
  String get chatConversationArchived => 'المحادثة اتأرشفت';

  @override
  String chatArchivedHeader(int count) {
    return 'الأرشيف ($count)';
  }

  @override
  String get chatConversationActions => 'اختيارات المحادثة';

  @override
  String get chatRename => 'غيّر الاسم';

  @override
  String get chatPin => 'ثبّت';

  @override
  String get chatUnpin => 'شيل التثبيت';

  @override
  String get chatPinnedHeader => 'المثبّتة';

  @override
  String get chatRenameTitle => 'غيّر اسم المحادثة';

  @override
  String get chatRenameHint => 'سيبه فاضي عشان ياخد اسم أول رسالة';

  @override
  String get chatSearchConversations => 'ابحث في المحادثات';

  @override
  String get chatNoConversationMatches => 'لا توجد محادثات تطابق بحثك';

  @override
  String get chatSourcesAndTools => 'المعرفة والذاكرة والأدوات';

  @override
  String get chatRetryAnswer => 'أعد محاولة هذه الإجابة';

  @override
  String get chatRetryOnlyLatestTurn =>
      'فيه رسايل جت بعد دي، فمينفعش تعيد محاولتها من هنا. ابعتها تاني لو لسه محتاج رد.';

  @override
  String get chatImageCapabilityCheckFailed =>
      'معرفناش نتأكد إذا كان ينفع ترفق صور. دوس عشان تجرب تاني.';

  @override
  String get memorySaveQueued =>
      'اتحفظت على الجهاز ده. AURA هيفتكرها أول ما يوصل للسيرفر.';

  @override
  String memorySaveRefused(String fact) {
    return 'السيرفر مقبلش الذكرى دي: $fact';
  }

  @override
  String shareTruncatedOlder(int count, int omitted) {
    return 'المحادثة المتشاركة بتساع آخر $count رسالة بس، فالـ$omitted رسالة الأقدم مش هتتشارك.';
  }

  @override
  String get greetingMorning => 'صباح الخير';

  @override
  String get greetingAfternoon => 'نهارك سعيد';

  @override
  String get greetingEvening => 'مساء الخير';

  @override
  String get captureBarHint => 'اسأل AURA أي حاجة، أو سجّل مهمة…';

  @override
  String get dueToday => 'مطلوب النهارده';

  @override
  String get viewAll => 'عرض الكل';

  @override
  String get nothingDueToday => 'مفيش حاجة مطلوبة النهارده';

  @override
  String get allCaughtUp => 'إنت مخلّص كل حاجة.';

  @override
  String get couldNotLoadDueToday => 'مقدرناش نحمّل حاجات النهارده';

  @override
  String get activeTasks => 'المهام الشغالة';

  @override
  String get waterToday => 'المية النهارده';

  @override
  String get spentThisPeriod => 'المصروف في الفترة دي';

  @override
  String get aiSystemStatus => 'حالة نظام الذكاء الاصطناعي';

  @override
  String get serverInference => 'خدمة AURA AI';

  @override
  String get statusReady => 'جاهز';

  @override
  String get statusUnavailable => 'مش متاح';

  @override
  String get localData => 'البيانات المحلية';

  @override
  String get encryptedAesGcm => 'متشفرة (AES-256-GCM)';

  @override
  String get settingsTooltip => 'أنا';

  @override
  String get navToday => 'النهارده';

  @override
  String get navCopilot => 'Copilot';

  @override
  String get navLifeHub => 'حياتي';

  @override
  String get navYou => 'أنا';

  @override
  String get lifeHubTitle => 'حياتي';

  @override
  String get youTitle => 'أنا';

  @override
  String get knowledgeTitle => 'المعرفة';

  @override
  String get memoryTitle => 'الذاكرة';

  @override
  String get feedbackTitle => 'الملاحظات';

  @override
  String get appearanceTitle => 'المظهر';

  @override
  String get engineStatusTitle => 'حالة المحرك';

  @override
  String get onboardingNext => 'التالي';

  @override
  String get onboardingCopilotTitle => 'AURA هو الـ Copilot بتاعك';

  @override
  String get onboardingCopilotBody =>
      'كلّمه. هو بيفتكر، وبيدوّر في مستنداتك، وبيقترح إجراءات — وإنت اللي بتأكد أي تعديل.';

  @override
  String get onboardingPrivacyTitle => 'طلباتك بتتعالج فين';

  @override
  String get onboardingPrivacyBody =>
      'مفيش حاجة بتتعالج على الجهاز ده. AURA بيشتغل بأكتر من نموذج ذكاء اصطناعي، وبتشغّلهم شركات تانية. علشان يرد عليك، AURA بيبعت لهم رسالتك واللي الرد محتاجه، وده ممكن يشمل مستنداتك وذكرياتك وملفاتك. بعد ما توافق في التطبيق، المهندس بيبعت اللي بيقراه واللي بيشغّله لـ Claude من Anthropic. سياسة الخصوصية بتوضّح مين بيستلم إيه.';

  @override
  String get onboardingTourTitle => 'كل حاجة في قايمة واحدة';

  @override
  String get onboardingTourBody =>
      'القايمة فيها محادثاتك والبحث فوقها، ومعاها الكود والمهام والمكتبة. الجرس بيوريك اللي مستنيك. دوس على اسمك تلاقي حسابك والإعدادات.';

  @override
  String get onboardingSkip => 'تخطّي';

  @override
  String get onboardingGetStarted => 'يلا نبدأ';

  @override
  String get notificationsTooltip => 'الإشعارات';

  @override
  String unreadNotifications(int count) {
    return 'إشعارات مش مقروءة: $count';
  }

  @override
  String get settingsSectionAccount => 'الحساب';

  @override
  String get settingsSectionDesktop => 'الديسكتوب';

  @override
  String get settingsSectionYourAura => 'AURA بتاعك';

  @override
  String get settingsSectionEngineer => 'المهندس';

  @override
  String get settingsSectionSystem => 'النظام';

  @override
  String get settingsSectionAbout => 'عن التطبيق';

  @override
  String get settingsProfileTitle => 'البروفايل';

  @override
  String get settingsProfileSubtitle => 'الحساب المسجّل دخوله والأمان';

  @override
  String get settingsAppearanceSubtitle => 'زي الجهاز، فاتح، أو غامق';

  @override
  String get serverEnvironmentTitle => 'بيئة السيرفر';

  @override
  String get settingsServerEnvironmentSubtitle => 'سيرفر الإنتاج أو التطوير';

  @override
  String get settingsDevicesSubtitle =>
      'تسجيلات الدخول من الديسكتوب والـ Daemons المربوطة بالمهندس';

  @override
  String get devicesTitle => 'أجهزة الديسكتوب';

  @override
  String get devicesIntro =>
      'كل تطبيق ديسكتوب مسجّل دخول على حسابك وكل Daemon للمهندس مربوط بيه. الغي أي واحد عشان يتسجّل خروجه على طول.';

  @override
  String get devicesEmpty => 'مفيش أجهزة ديسكتوب';

  @override
  String get devicesEmptyMessage =>
      'سجّل دخول من تطبيق الديسكتوب أو اربط Daemon للمهندس وهيظهر هنا.';

  @override
  String get devicesLoadFailed => 'مقدرناش نحمّل أجهزتك';

  @override
  String get devicesRetry => 'جرّب تاني';

  @override
  String get devicesUnnamed => 'جهاز من غير اسم';

  @override
  String get devicesKindApp => 'تطبيق ديسكتوب';

  @override
  String get devicesKindDaemon => 'Daemon المهندس';

  @override
  String get devicesKindUnknown => 'جهاز';

  @override
  String devicesPairedOn(String date) {
    return 'من $date';
  }

  @override
  String get devicesThisDevice => 'الجهاز ده';

  @override
  String get devicesRevoke => 'إلغاء الوصول';

  @override
  String get devicesKeep => 'سيبه';

  @override
  String get devicesRevokeConfirmTitle => 'عايز تلغي وصول الجهاز ده؟';

  @override
  String devicesRevokeConfirmMessage(String name) {
    return '$name هيتسجّل خروجه فورًا، ولازم يسجّل دخول أو يتربط تاني.';
  }

  @override
  String get devicesRevoked => 'اتلغى وصول الجهاز.';

  @override
  String get devicesRevokeFailed => 'مقدرناش نلغي وصول الجهاز ده. جرّب تاني.';

  @override
  String get settingsKnowledgeSubtitle =>
      'المستندات اللي Copilot يقدر يدوّر فيها';

  @override
  String get settingsMemorySubtitle => 'معلومات متصنّفة AURA فاكرها';

  @override
  String get settingsFeedbackSubtitle => 'التصحيحات اللي بعتّها';

  @override
  String get settingsEngineerTitle => 'المهندس';

  @override
  String get settingsEngineerSubtitle =>
      'مساحات الشغل، والـ PRs، وتشغيلات الـ Sandbox';

  @override
  String get settingsGithubTitle => 'ربط GitHub';

  @override
  String get settingsGithubSubtitle => 'اربط حساب GitHub بتاعك';

  @override
  String get settingsEngineStatusSubtitle => 'هل سيرفر AURA متاح ولا لأ';

  @override
  String get settingsAutomationsTitle => 'الأتمتة';

  @override
  String get settingsAutomationsSubtitle => 'مساعدين Gmail و GitHub و Drive';

  @override
  String get settingsUsageTitle => 'الاستخدام على الجهاز ده';

  @override
  String get settingsUsageSubtitle => 'زمن الاستجابة المحلي وعدد الطلبات';

  @override
  String get settingsDesktopIdeTitle => 'IDE الديسكتوب';

  @override
  String get settingsDesktopIdeOn => 'AURA بيفتح واجهة الـ IDE على الجهاز ده';

  @override
  String get settingsDesktopIdeOff =>
      'AURA بيفتح الشاشة الرئيسية العادية على الجهاز ده';

  @override
  String get settingsAboutTitle => 'AURA بيشتغل فين';

  @override
  String get settingsAboutBody =>
      'الطلبات بتتعالج على سيرفرات AURA، عمرها ما بتتعالج على الجهاز ده. AURA بيشتغل بأكتر من نموذج ذكاء اصطناعي، وبتشغّلهم شركات تانية. الشركات دي بتستلم اللي الرد محتاجه: رسالتك، ولو الرد هيستخدمهم، مستنداتك وذكرياتك وملفاتك ونتايج الأدوات. بعد ما توافق في التطبيق، المهندس بيبعت اللي بيقراه واللي بيشغّله لـ Claude من Anthropic. سياسة الخصوصية بتوضّح مين بيستلم إيه.';

  @override
  String get themeSystem => 'زي الجهاز';

  @override
  String get themeLight => 'فاتح';

  @override
  String get themeDark => 'غامق';

  @override
  String get themeSystemSubtitle => 'نفس إعداد الجهاز';

  @override
  String get themeLightSubtitle => 'فاتح على طول';

  @override
  String get themeDarkSubtitle => 'غامق على طول';

  @override
  String get serverSwitchedSignInAgain => 'سجّل دخول تاني عشان تكمّل.';

  @override
  String get serverCurrent => 'السيرفر الحالي';

  @override
  String get serverReachable => 'متاح';

  @override
  String get serverUnreachable => 'مفيش اتصال';

  @override
  String get serverChecking => 'جاري التحقق…';

  @override
  String get serverReachabilityError => 'مقدرناش نتأكد من الاتصال';

  @override
  String get deleteAccountTitle => 'مسح الحساب';

  @override
  String get deleteAccountSubtitle => 'امسح حسابك وبياناته نهائيًا';

  @override
  String get deleteAccountConfirmTitle => 'عايز تمسح حسابك؟';

  @override
  String get deleteAccountConfirmBody =>
      'ده هيمسح حساب AURA بتاعك من السيرفر نهائيًا: الذاكرة، والمستندات، والمهام وباقي السجلات المتزامنة، والمحادثات، وكل جهاز مسجّل دخول. مفيش رجوع في الخطوة دي. بعدها AURA هيسجّل خروجك ويمسح بياناته من الجهاز ده. لو عايز تمشي من غير ما تمسح أي حاجة، سجّل خروج بس.';

  @override
  String get deleteAccountConfirm => 'مسح';

  @override
  String get deleteAccountDone => 'حسابك اتمسح.';

  @override
  String get deleteAccountPartial =>
      'جلساتك اتقفلت، بس جزء من حسابك لسه متمسحش. سجّل دخول واختار «مسح الحساب» تاني عشان تكمّل.';

  @override
  String get deleteAccountFailed => 'حسابك متمسحش.';

  @override
  String get serverSwitchConfirmTitle => 'عايز تغيّر السيرفر؟';

  @override
  String get serverSwitchConfirmBody =>
      'حسابك وبياناتك موجودين على السيرفر اللي إنت سايبه. AURA هيرفع التغييرات اللي لسه متزامنتش عليه الأول لو قدر، وبعدين يسجّل خروجك ويمسح بياناته من الجهاز ده. سجّل دخول تاني على السيرفر الجديد.';

  @override
  String get serverSwitchConfirm => 'تغيير';

  @override
  String get serverSwitchExplainer =>
      'تغيير السيرفر بيمسح جلستك على الجهاز ده. سجّل دخول تاني بعد ما تغيّر البيئة.';

  @override
  String get appName => 'AURA AI';

  @override
  String get appNameIde => 'AURA AI IDE';

  @override
  String get cancel => 'إلغاء';

  @override
  String get signOut => 'تسجيل الخروج';

  @override
  String get signOutConfirmTitle => 'عايز تسجّل خروج؟';

  @override
  String get signOutConfirmBody =>
      'AURA بيرفع التغييرات اللي لسه متزامنتش الأول لو قدر يوصل للسيرفر، وبعدين يمسح بياناته من الجهاز ده. التغييرات اللي مقدرش يرفعها هتضيع.';

  @override
  String get loginBiometricReason => 'أكّد إنك إنت عشان تفتح AURA';

  @override
  String get loginTagline => 'نظام تشغيل شخصي بالذكاء الاصطناعي';

  @override
  String get loginWelcomeBack => 'أهلًا بيك تاني';

  @override
  String get loginSubtitle =>
      'سجّل دخول عشان تزامن مواعيدك ومذاكرتك ومساحة شغلك والـ Agents بتوعك.';

  @override
  String get loginSessionExpired =>
      'جلستك خلصت. سجّل دخول تاني عشان تكمّل من مكان ما وقفت — كل حاجة على الجهاز ده لسه موجودة.';

  @override
  String get loginSessionEndedPlanRequired =>
      'اتسجّل خروجك: باقتك مبقتش فيها الـEngineer على الكمبيوتر بتاعك. رقّي لـPro أو Team، وبعدين سجّل دخول تاني — كل حاجة على الجهاز ده لسه موجودة.';

  @override
  String get loginSignOutWipeFailed =>
      'اتسجّل خروجك، بس الجهاز ده معرفش يمسح بياناته المحفوظة. هتتمسح أول ما تسجّل دخول تاني.';

  @override
  String get loginGoogle => 'تسجيل الدخول بـ Google';

  @override
  String get loginGoogleBrowser => 'تسجيل الدخول بـ Google (من المتصفح)';

  @override
  String get loginUnlockBiometrics => 'افتح AURA';

  @override
  String get loginShowDeveloperPanel => 'دخول المطوّرين / من غير اتصال';

  @override
  String get loginHideDeveloperPanel => 'إخفاء لوحة المطوّرين';

  @override
  String get loginDeveloperName => 'اسم المطوّر';

  @override
  String get loginDeveloperNameHint => 'اكتب الاسم';

  @override
  String get loginDeveloperEmail => 'إيميل المطوّر';

  @override
  String get loginDeveloperEmailHint => 'اكتب الإيميل';

  @override
  String get loginDeveloperAccess => 'الدخول لبيئة المطوّرين';

  @override
  String get profileTitle => 'البروفايل والأمان';

  @override
  String get profileNotSignedIn => 'مش مسجّل دخول';

  @override
  String get add => 'إضافة';

  @override
  String get close => 'قفل';

  @override
  String get retry => 'جرّب تاني';

  @override
  String get moreOptions => 'المزيد';

  @override
  String get chatLoadEarlier => 'تحميل الرسايل الأقدم';

  @override
  String get chatToggleKnowledge => 'المعرفة';

  @override
  String get chatToggleMemory => 'الذاكرة';

  @override
  String get chatToggleTools => 'الأدوات';

  @override
  String chatComposerWaiting(String persona) {
    return 'مستني $persona...';
  }

  @override
  String chatComposerHintShort(String persona) {
    return 'اسأل $persona...';
  }

  @override
  String chatComposerHint(String persona) {
    return 'اسأل $persona أي حاجة...';
  }

  @override
  String get chatStopGenerating => 'وقّف الرد';

  @override
  String get chatSend => 'إرسال';

  @override
  String get chatLiveVoice => 'صوت مباشر';

  @override
  String get chatImageLimitReached => 'وصلت للحد الأقصى للصور';

  @override
  String get chatAttachImage => 'إرفاق صورة';

  @override
  String chatAttachedImageLabel(int index, int count, String name) {
    return 'صورة مرفقة $index من $count: $name';
  }

  @override
  String chatRemoveImage(int index) {
    return 'شيل الصورة $index';
  }

  @override
  String chatSentImageLabel(int index, int count, String name) {
    return 'صورة مبعوتة $index من $count: $name. افتح المعاينة';
  }

  @override
  String get chatClosePreview => 'قفل المعاينة';

  @override
  String get chatNewSession => 'جلسة جديدة';

  @override
  String get chatSessionsHeader => 'جلسات الشات';

  @override
  String get chatDefaultSession => 'مساحة الشغل الافتراضية';

  @override
  String chatSessionLabel(String id) {
    return 'جلسة $id';
  }

  @override
  String get chatDeleteConversation => 'مسح المحادثة';

  @override
  String get chatConversationDeleted => 'المحادثة اتمسحت';

  @override
  String get chatNoReplyTitle => 'مفيش رد المرة دي';

  @override
  String get chatNoReplyBody =>
      'AURA خلّص من غير ما يرد. دوس «جرّب تاني» عشان تبعت آخر رسالة تاني.';

  @override
  String get chatEmptyTitle => 'أقدر أساعدك في إيه؟';

  @override
  String get chatRateAnswer => 'قيّم الإجابة دي';

  @override
  String chatRatingStar(int value, int max) {
    return '$value من $max';
  }

  @override
  String get chatFeedbackCorrection => 'تصحيح (اختياري)';

  @override
  String get chatFeedbackSend => 'ابعت الملاحظات';

  @override
  String get chatFeedbackSent => 'شكرًا — الملاحظات اتبعتت.';

  @override
  String get memoryBankTitle => 'بنك الذاكرة';

  @override
  String get memoryBankExplainer =>
      'دي معلومات وتفضيلات AURA عرفها عنك. بتتضاف كـ system prompts عشان التفكير يبقى مخصّص ليك.';

  @override
  String get memoryBankAddHint => 'ضيف معلومة بنفسك...';

  @override
  String get memoryBankEmpty =>
      'مفيش ذكريات متسجّلة لسه. AURA بيستخرجها لوحده من المحادثات، أو تقدر تضيف واحدة من فوق.';

  @override
  String get memoryBankDelete => 'مسح الذكرى';

  @override
  String get chatCloudUnavailableTitle =>
      'الذكاء الاصطناعي السحابي مش متاح دلوقتي';

  @override
  String get chatCloudUnavailableBody =>
      'AURA مقدرش يوصل للمساعد السحابي. تقدر تجرّب تاني أو تبلّغ عن المشكلة.';

  @override
  String get chatLimitTitle => 'AURA وصل للحد المسموح دلوقتي';

  @override
  String chatLimitBody(String time) {
    return 'فيه طلبات كتير على خدمة الذكاء الاصطناعي. رسالتك محفوظة، وتقدر تجرّب تاني الساعة $time.';
  }

  @override
  String chatLimitBodyOn(String day, String time) {
    return 'فيه طلبات كتير على خدمة الذكاء الاصطناعي. رسالتك محفوظة، وتقدر تجرّب تاني يوم $day الساعة $time.';
  }

  @override
  String get chatLimitBodyReady =>
      'فيه طلبات كتير وصلت لخدمة الذكاء الاصطناعي. رسالتك محفوظة، وتقدر تجرّب تاني دلوقتي.';

  @override
  String chatLimitTryAgainAt(String time) {
    return 'جرّب تاني $time';
  }

  @override
  String get chatSmallBackupAnswering =>
      'نموذج AURA الاحتياطي الصغير بيجاوب. ممكن ياخد دقيقة أو اتنين، ومش بيقدر يدوّر على الإنترنت.';

  @override
  String get chatReportIssue => 'بلّغ عن مشكلة';

  @override
  String get pendingActionsTitle => 'AURA بيقترح إجراءات';

  @override
  String get pendingActionsReject => 'رفض';

  @override
  String get pendingActionsApprove => 'موافقة على الإجراءات';

  @override
  String get pendingActionsAllSucceeded => 'الإجراءات المقترحة اتنفذت بنجاح!';

  @override
  String pendingActionsAllFailed(String labels) {
    return 'كل الإجراءات فشلت: $labels';
  }

  @override
  String pendingActionsSomeFailed(int count, String labels) {
    return 'إجراءات فشلت ($count): $labels';
  }

  @override
  String get voiceMicPermission => 'محتاجين إذن المايك عشان نسجّل رسالة صوتية.';

  @override
  String get voiceRecordingUnavailable => 'تسجيل الصوت مش متاح على الجهاز ده.';

  @override
  String get voiceTranscribeFailed =>
      'مقدرناش نحوّل الرسالة الصوتية دي لكلام مكتوب.';

  @override
  String get voiceReadFailed => 'مقدرناش نقرا التسجيل ده.';

  @override
  String get voiceStopRecording => 'وقّف التسجيل';

  @override
  String get voiceRecordNote => 'سجّل رسالة صوتية';

  @override
  String get voiceStopPlayback => 'إيقاف';

  @override
  String get voiceListen => 'اسمع الرد ده';

  @override
  String get engineerTaskHistory => 'سجل مهام المهندس';

  @override
  String get sandboxNoChanges => '(مفيش تغييرات)';

  @override
  String get stateToneError => 'مشكلة';

  @override
  String get stateToneWarning => 'تحذير';

  @override
  String get stateToneOffline => 'مفيش اتصال';

  @override
  String get commandPaletteLabel => 'لوحة الأوامر';

  @override
  String get commandPaletteHint => 'اكتب أمر...';

  @override
  String get commandPaletteNoMatchesTitle => 'مفيش أوامر مطابقة';

  @override
  String commandPaletteNoMatchesBody(String query) {
    return 'مفيش حاجة هنا مطابقة لـ «$query». جرّب كلمة أقصر، أو امسح البحث عشان تشوف كل حاجة.';
  }

  @override
  String get commandPaletteClearSearch => 'مسح البحث';

  @override
  String get refresh => 'تحديث';

  @override
  String get changeDate => 'تغيير التاريخ';

  @override
  String get clearDueDate => 'شيل ميعاد التسليم';

  @override
  String get taskMarkDone => 'علّم إنها خلصت';

  @override
  String get taskMarkNotDone => 'علّم إنها مخلصتش';

  @override
  String get hostdBrowseExecutable => 'دوّر على ملف تشغيل الـ Daemon';

  @override
  String get hostdSaveExecutable => 'حفظ مسار ملف التشغيل';

  @override
  String hostdPairedToOtherServer(String appBackendUrl) {
    return 'التطبيق ده مسجّل دخول على $appBackendUrl. اربطه تاني علشان تنقل الوصول للملفات هناك.';
  }

  @override
  String get liveVoiceEnd => 'إنهاء الصوت المباشر';

  @override
  String get voiceLanguageLabel => 'لغة الكلام';

  @override
  String get voiceLiveArabicUnavailable =>
      'الصوت المباشر بالعربي مش متاح على السيرفر ده لسه، فالجلسة هتكمل بالإنجليزي.';

  @override
  String get eventChangeStart => 'تغيير وقت البداية';

  @override
  String get eventChangeEnd => 'تغيير وقت النهاية';

  @override
  String get eventAdd => 'إضافة ميعاد';

  @override
  String get eventDelete => 'مسح الميعاد';

  @override
  String get calendarPreviousMonth => 'الشهر اللي فات';

  @override
  String get calendarNextMonth => 'الشهر الجاي';

  @override
  String get githubImportSubtask => 'استيراد كمهمة برمجة';

  @override
  String get chatActivePersonaHeader => 'الشخصية الحالية';

  @override
  String get chatRoutingHeader => 'توجيه الذكاء الاصطناعي';

  @override
  String get chatAiEngine => 'محرك الذكاء الاصطناعي';

  @override
  String get chatIssueRecorded => 'المشكلة اتسجّلت في التليمتري المحلي.';

  @override
  String chatPersonaFallback(String resolved, String requested) {
    return 'الطلب ده اتعامل معاه $resolved، مش $requested -- ممكن حسابك ميكونش ليه وصول لـ $requested.';
  }

  @override
  String get chatAwaitingConfirmation => 'أكّد الإجراء اللي تحت عشان تكمّل.';

  @override
  String get personaPickerTitle => 'اختار شخصية';

  @override
  String get loginDeveloperTip =>
      'نصيحة: تسجيل الدخول بـ Google فشل. عشان تجرّب محليًا من غير ما تسجّل بصمات SHA-1 في Google Console، استخدم اختيار التخطي «الدخول لبيئة المطوّرين» اللي فوق.';

  @override
  String planIncompleteHeadline(int total, int gaps) {
    String _temp0 = intl.Intl.pluralLogic(
      gaps,
      locale: localeName,
      other: 'AURA خطط لـ $total خطوات، و$gaps خطوة منهم ماخلصتش.',
      many: 'AURA خطط لـ $total خطوات، و$gaps خطوة منهم ماخلصتش.',
      few: 'AURA خطط لـ $total خطوات، و$gaps خطوات منهم ماخلصوش.',
      two: 'AURA خطط لـ $total خطوات، وخطوتين منهم ماخلصوش.',
      one: 'AURA خطط لـ $total خطوات، وخطوة منهم ماخلصتش.',
      zero: 'AURA خطط لـ $total خطوات وكلهم خلصوا.',
    );
    return '$_temp0';
  }

  @override
  String get planIncompleteAnnouncement => 'الإجابة دي اتقالت من غيرهم.';

  @override
  String planStepWithStatus(String step, String status) {
    return '$step — $status';
  }

  @override
  String get languageSectionTitle => 'اللغة';

  @override
  String get languageSystem => 'لغة الجهاز';

  @override
  String get languageSystemSubtitle => 'استخدم نفس لغة جهازك';

  @override
  String get deviceUnverifiedBanner =>
      'AURA لسه مش قادر يتأكد من الموبايل ده، فالمحادثات الجديدة والمزامنة والتنبيهات واقفة.';

  @override
  String get deviceUnverifiedTryAgain => 'جرّب تاني';

  @override
  String get deviceUnverifiedChecking => 'بنتأكد…';

  @override
  String get failureDeviceUnverifiedTitle =>
      'AURA لسه مش قادر يتأكد من الموبايل ده';

  @override
  String get failureDeviceUnverifiedMessage =>
      'ده هيشتغل أول ما AURA يتأكد من الموبايل ده. تسجيل الخروج مش هيحلها، والتغييرات اللي لسه متزامنتش هتضيع.';

  @override
  String get accountDetailsWaitTitle => 'بياناتك مش هتظهر دلوقتي';

  @override
  String get accountDetailsWaitBody =>
      'هتظهر أول ما AURA يتأكد من الموبايل ده. تسجيل الخروج مش هيحلها، والتغييرات اللي لسه متزامنتش هتضيع.';

  @override
  String get commonSave => 'حفظ';

  @override
  String get commonDelete => 'مسح';

  @override
  String get commonEdit => 'تعديل';

  @override
  String get commonAdd => 'إضافة';

  @override
  String get commonOk => 'تمام';

  @override
  String get commonConfirm => 'تأكيد';

  @override
  String get commonUndo => 'تراجع';

  @override
  String get commonBack => 'رجوع';

  @override
  String get commonNext => 'التالي';

  @override
  String get commonDone => 'خلاص';

  @override
  String get commonCopy => 'نسخ';

  @override
  String get commonCopied => 'اتنسخ';

  @override
  String get commonRefresh => 'تحديث';

  @override
  String get commonSearch => 'بحث';

  @override
  String get commonLoading => 'جاري التحميل…';

  @override
  String get commonSomethingWentWrong => 'حصلت مشكلة';

  @override
  String get commonNone => 'مفيش';

  @override
  String get commonYes => 'أيوه';

  @override
  String get commonNo => 'لأ';

  @override
  String get healthPageTitle => 'متابعة الصحة';

  @override
  String get healthPageSubtitle =>
      'تابع لياقتك، وسجّل المية والنوم، وراجع سجلاتك';

  @override
  String get healthDailyGoalsTitle => 'تقدّم أهداف النهارده';

  @override
  String healthWeightBadge(String weight) {
    return 'الوزن: $weight كجم';
  }

  @override
  String get healthWaterIntake => 'شرب المية';

  @override
  String get healthUnitMl => 'مل';

  @override
  String get healthSleepDuration => 'مدة النوم';

  @override
  String get healthUnitMins => 'دقيقة';

  @override
  String healthSleepHoursProgress(String hours) {
    return '$hours / 8.0 ساعة';
  }

  @override
  String get healthExerciseDuration => 'مدة التمرين';

  @override
  String get healthCaloriesConsumed => 'السعرات اللي اتاكلت';

  @override
  String get healthUnitKcal => 'سعرة';

  @override
  String get healthQuickLoggerTitle => 'تسجيل سريع';

  @override
  String get healthAddWater250 => '+250 مل مية';

  @override
  String get healthAddWater500 => '+500 مل مية';

  @override
  String get healthLogSleepTitle => 'سجّل مدة النوم';

  @override
  String get healthSleepMinutesLabel => 'دقايق النوم';

  @override
  String get healthSleepMinutesHint => 'مثلاً 480 يعني 8 ساعات';

  @override
  String get healthLogSleep => 'سجّل النوم';

  @override
  String get healthLogExerciseTitle => 'سجّل مدة التمرين';

  @override
  String get healthExerciseMinutesLabel => 'دقايق التمرين';

  @override
  String healthExampleHint(String example) {
    return 'مثلاً $example';
  }

  @override
  String get healthLogExercise => 'سجّل التمرين';

  @override
  String get healthLogCaloriesTitle => 'سجّل السعرات';

  @override
  String get healthKcalConsumedLabel => 'السعرات اللي اتاكلت';

  @override
  String get healthLogCalories => 'سجّل السعرات';

  @override
  String get healthLogWeightTitle => 'سجّل وزنك الحالي';

  @override
  String get healthWeightKgLabel => 'الوزن (كجم)';

  @override
  String get healthLogWeight => 'سجّل الوزن';

  @override
  String get healthWeeklyTrendsTitle => 'مؤشرات الصحة في الأسبوع';

  @override
  String get healthWeeklyTrendsEmpty =>
      'سجّل قياساتك عشان الرسوم الأسبوعية تتملي';

  @override
  String get healthWaterChartTitle => 'شرب المية (مل)';

  @override
  String get healthWeightChartTitle => 'تغيّر الوزن (كجم)';

  @override
  String get healthWeightChartEmpty => 'سجّل وزنك عشان يظهر خط التغيّر';

  @override
  String get knowledgeFileReadFailed => 'معرفناش نقرا الملف ده.';

  @override
  String get knowledgeAddDocument => 'إضافة مستند';

  @override
  String get knowledgeTitleLabel => 'العنوان';

  @override
  String get knowledgeContentLabel => 'المحتوى';

  @override
  String get knowledgeTitleContentRequired => 'لازم تكتب العنوان والمحتوى.';

  @override
  String get knowledgeUploading => 'جاري الرفع…';

  @override
  String get knowledgeUploadPdfInstead => 'ارفع PDF بدل كده';

  @override
  String get knowledgeSearchLabel => 'دوّر على جزء';

  @override
  String knowledgeSearchFailed(String reason) {
    return 'البحث ماتمّش: $reason';
  }

  @override
  String get knowledgeSearchUnreachable =>
      'البحث ماتمّش: مقدرناش نوصل لسيرفر AURA. اتأكد من الاتصال وجرّب تاني.';

  @override
  String get notificationsServerUnreachable =>
      'مقدرناش نوصل للسيرفر، فاللي ظاهر هو إشعارات الجهاز ده بس.';

  @override
  String get knowledgeSearchEmpty => 'دوّرنا في مكتبتك — مفيش حاجة ليها علاقة.';

  @override
  String get knowledgeCagTitle => 'موجود في السياق على طول (CAG)';

  @override
  String knowledgeCagBudget(int tokens, int budget) {
    return 'الميزانية $tokens / $budget token';
  }

  @override
  String get knowledgeCagNothingPinned => 'مفيش حاجة متثبتة لسه';

  @override
  String get knowledgeCagHandbook => 'الدليل';

  @override
  String get knowledgeCagYours => 'بتاعك';

  @override
  String knowledgeCagDocTokens(String tokens) {
    return '$tokens token';
  }

  @override
  String get knowledgeLibrary => 'المكتبة';

  @override
  String get knowledgeLoadFailed => 'معرفناش نحمّل المستندات';

  @override
  String get knowledgeEmptyTitle => 'مفيش مستندات لسه';

  @override
  String get knowledgeEmptyMessage => 'احفظ عنوان وشوية كلام عشان تبني مكتبتك.';

  @override
  String get knowledgeAlwaysInContext => 'في السياق على طول';

  @override
  String get knowledgeUnpinTooltip => 'شيله من السياق الدائم';

  @override
  String get knowledgePinTooltip => 'خليه في السياق على طول';

  @override
  String get knowledgeAddFailed => 'معرفناش نضيف المستند ده.';

  @override
  String knowledgePassagesHeldBack(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count جزء اتحجزوا.',
      many: '$count جزء اتحجزوا.',
      few: '$count أجزاء اتحجزت.',
      two: 'جزأين اتحجزوا.',
      one: 'جزء واحد اتحجز.',
      zero: 'مفيش أجزاء اتحجزت.',
    );
    return '$_temp0';
  }

  @override
  String get knowledgeSaved => 'اتحفظ.';

  @override
  String get knowledgeNotSearchableYet =>
      'البحث لسه مش شايفه: بحث المعرفة بيتحدّث، وهيظهر أول ما ده يخلص.';

  @override
  String get knowledgePdfUploadFailed => 'معرفناش نرفع الـ PDF ده.';

  @override
  String get knowledgeUploaded => 'اترفع.';

  @override
  String get goalsWelcomeBack => 'أهلاً بيك تاني،';

  @override
  String get goalsDefaultUserName => 'مستخدم Aura';

  @override
  String get goalsPageTitle => 'الأهداف';

  @override
  String get goalsPageSubtitle => 'تابع طموحاتك وتقدّمك';

  @override
  String get goalsNewGoal => 'هدف جديد';

  @override
  String get goalsEmptyTitle => 'مفيش أهداف لسه';

  @override
  String get goalsEmptyMessage => 'اعمل أول هدف ليك عشان تبدأ';

  @override
  String get goalsCreateGoalTitle => 'إنشاء هدف';

  @override
  String get goalsTitleRequiredLabel => 'العنوان *';

  @override
  String get goalsDescriptionLabel => 'الوصف';

  @override
  String get goalsStatusLabel => 'الحالة';

  @override
  String get goalsPriorityLabel => 'الأولوية';

  @override
  String get goalsSetTargetDate => 'حدد تاريخ الهدف (اختياري)';

  @override
  String goalsTargetDate(String date) {
    return 'الميعاد المستهدف: $date';
  }

  @override
  String goalsProgressPercent(int percent) {
    return 'التقدّم: $percent%';
  }

  @override
  String get goalsCreate => 'إنشاء';

  @override
  String get goalsStatusActive => 'شغّال';

  @override
  String get goalsStatusAchieved => 'اتحقق';

  @override
  String get goalsStatusAbandoned => 'اتساب';

  @override
  String get goalsPriorityLow => 'منخفضة';

  @override
  String get goalsPriorityMedium => 'متوسطة';

  @override
  String get goalsPriorityHigh => 'عالية';

  @override
  String get tasksWelcomeBack => 'أهلاً بيك تاني،';

  @override
  String get tasksDefaultUserName => 'مستخدم Aura';

  @override
  String get tasksPageTitle => 'مساحة المهام';

  @override
  String get tasksPageSubtitle => 'رتّب أولوياتك وظبّط أهدافك';

  @override
  String get tasksViewSyncLogs => 'عرض سجل المزامنة';

  @override
  String get tasksSyncing => 'جاري المزامنة...';

  @override
  String get tasksSyncFailed => 'حصلت مشاكل في مزامنة المهام.';

  @override
  String get tasksSyncSucceeded => 'مزامنة Google Tasks خلصت بنجاح!';

  @override
  String get tasksSyncButton => 'مزامنة المهام';

  @override
  String get tasksAddTask => 'إضافة مهمة';

  @override
  String get tasksAddNewTaskTitle => 'إضافة مهمة جديدة';

  @override
  String get tasksTitleLabel => 'عنوان المهمة';

  @override
  String get tasksTitleHint => 'محتاج تعمل إيه؟';

  @override
  String get tasksTitleRequired => 'اكتب عنوان لو سمحت';

  @override
  String get tasksDescriptionLabel => 'الوصف';

  @override
  String get tasksDescriptionHint => 'ضيف تفاصيل (اختياري)';

  @override
  String get tasksCategoryLabel => 'التصنيف';

  @override
  String get tasksPriorityLabel => 'الأولوية';

  @override
  String get tasksNoDueDate => 'مفيش ميعاد تسليم متحدد';

  @override
  String get tasksSaveTask => 'حفظ المهمة';

  @override
  String get tasksCategoryAll => 'الكل';

  @override
  String get tasksCategoryPersonal => 'شخصي';

  @override
  String get tasksCategoryAcademic => 'دراسي';

  @override
  String get tasksCategoryClient => 'عميل';

  @override
  String get tasksCategoryProject => 'مشروع';

  @override
  String get tasksPriorityLow => 'منخفضة';

  @override
  String get tasksPriorityMedium => 'متوسطة';

  @override
  String get tasksPriorityHigh => 'عالية';

  @override
  String get tasksEmptyTitle => 'خلّصت كل حاجة!';

  @override
  String get tasksEmptyMessage =>
      'استمتع بيومك أو اعمل مهمة جديدة عشان تفضل منظّم.';

  @override
  String get tasksSyncLogTitle => 'سجل مزامنة المهام';

  @override
  String get tasksSyncLogEmpty => 'مفيش سجلات لسه. دوس مزامنة عشان تبدأ.';

  @override
  String get tasksDeleteTask => 'مسح المهمة';

  @override
  String get tasksTaskDeleted => 'المهمة اتمسحت';

  @override
  String get calendarSyncFailed => 'حصلت مشاكل في مزامنة التقويم.';

  @override
  String get calendarSyncSucceeded => 'مزامنة Google Calendar خلصت بنجاح!';

  @override
  String get calendarPageTitle => 'التقويم';

  @override
  String get calendarPageSubtitle =>
      'نظّم مواعيدك على الجهاز واعمل مزامنة مع Google';

  @override
  String get calendarViewSyncLogs => 'عرض سجل المزامنة';

  @override
  String get calendarSyncing => 'جاري المزامنة...';

  @override
  String get calendarSyncButton => 'مزامنة التقويم';

  @override
  String get calendarSyncLogTitle => 'سجل المزامنة';

  @override
  String get calendarSyncLogEmpty => 'مفيش سجلات لسه. دوس مزامنة عشان تبدأ.';

  @override
  String get calendarCreateEventTitle => 'إنشاء ميعاد';

  @override
  String get calendarEventTitleLabel => 'عنوان الميعاد';

  @override
  String get calendarEventTitleHint => 'مثلاً اجتماع الفريق اليومي';

  @override
  String get calendarEventDescriptionLabel => 'الوصف (اختياري)';

  @override
  String get calendarEventDescriptionHint => 'اكتب تفاصيل الميعاد';

  @override
  String get calendarStartTime => 'وقت البداية';

  @override
  String get calendarEndTime => 'وقت النهاية';

  @override
  String get calendarEventCreated => 'الميعاد اتعمل بنجاح!';

  @override
  String get calendarCreate => 'إنشاء';

  @override
  String get calendarNoEvents => 'مفيش مواعيد النهارده';

  @override
  String get calendarCloudSynced => 'اتزامن مع السحابة';

  @override
  String get calendarDeleteEventTitle => 'مسح الميعاد';

  @override
  String calendarDeleteEventConfirm(String title) {
    return 'متأكد إنك عايز تمسح «$title»؟';
  }

  @override
  String get calendarEventDeleted => 'الميعاد اتمسح.';

  @override
  String get hostPanelTitle => 'الوصول للملفات';

  @override
  String get hostFullSettings => 'كل الإعدادات';

  @override
  String hostStatusError(String error) {
    return 'مشكلة: $error';
  }

  @override
  String get hostStatusGaveUp => 'وقف بعد ما وقع كذا مرة';

  @override
  String hostStatusRestarting(int seconds) {
    return 'وقع، وهيشتغل تاني بعد $seconds ثانية...';
  }

  @override
  String get hostStatusNotRunning => 'الوصول للملفات مقفول';

  @override
  String get hostStatusRunningNotPaired => 'شغّال، بس مش متربط';

  @override
  String get hostStatusRunningOtherServer => 'شغّال، ومتربط بسيرفر تاني';

  @override
  String get hostStatusRunningPaired => 'شغّال';

  @override
  String get hostStatusReconnecting => 'شغّال، وبيحاول يتصل تاني...';

  @override
  String get hostStatusPairedUpdateDaemon =>
      'شغّال، بس قديم ومش بيقول متصل ولا لأ. حدّث AURA.';

  @override
  String hostBackendLabel(String url) {
    return 'السيرفر: $url';
  }

  @override
  String hostOrphanedCommandsNotice(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          'لا تزال $count أوامر من اتصال منقطع تعمل على هذا الحاسوب. لن تصل مخرجاتها إلى المهندس.',
      one:
          'لا يزال أمر من اتصال منقطع يعمل على هذا الحاسوب. لن تصل مخرجاته إلى المهندس.',
    );
    return '$_temp0';
  }

  @override
  String get hostStopOrphanedCommands => 'وقّفها';

  @override
  String hostOrphanedCommandsStopped(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'اتوقفت $count أوامر.',
      one: 'اتوقف أمر واحد.',
      zero: 'مفيش أوامر كانت لسه شغالة.',
    );
    return '$_temp0';
  }

  @override
  String hostOtherServerNotice(String url) {
    return 'التطبيق ده مسجّل دخول على $url. اربطه تاني علشان تنقل الوصول للملفات هناك.';
  }

  @override
  String get hostStarting => 'بيشتغل...';

  @override
  String get hostStartNow => 'شغّل دلوقتي';

  @override
  String get hostRequiredNotRunning =>
      'الوصول للملفات مقفول. شغّله علشان AURA يقدر يوصل للفولدر ده.';

  @override
  String get hostRequiredNotPaired =>
      'الوصول للملفات شغّال بس مش متربط بحسابك. اربطه علشان تكمّل.';

  @override
  String get agentHostNotRunning =>
      'الوصول للملفات مقفول. AURA مش هيقدر يقرا أو يعدّل الملفات لحد ما تشغّله.';

  @override
  String get agentHostNotPaired =>
      'الوصول للملفات مش متربط بحسابك. AURA مش هيقدر يقرا أو يعدّل الملفات لحد ما تربطه.';

  @override
  String get hostStart => 'تشغيل';

  @override
  String get hostCancelRestart => 'إلغاء إعادة التشغيل';

  @override
  String get hostStop => 'إيقاف';

  @override
  String get hostPairing => 'جاري الربط...';

  @override
  String get hostRepair => 'ربط تاني';

  @override
  String get hostPair => 'ربط';

  @override
  String get hostGrantedRoots => 'الفولدرات المتشاركة';

  @override
  String get hostTrusted => 'موثوق';

  @override
  String get hostSetExecutableFirst =>
      'نسخة AURA دي جاية من غير برنامج الوصول للملفات. اختار واحد من «كل الإعدادات» الأول.';

  @override
  String hostCouldNotStart(String error) {
    return 'مقدرناش نشغّل الوصول للملفات: $error';
  }

  @override
  String hostCouldNotStop(String error) {
    return 'مقدرناش نوقف الوصول للملفات: $error';
  }

  @override
  String get hostPairDialogTitle => 'ربط الجهاز ده';

  @override
  String get hostPairApproving =>
      'بنوافق بجلسة AURA اللي انت مسجّل دخول بيها...';

  @override
  String get hostPairWaiting => 'مستنيين الموافقة...';

  @override
  String get hostPairSignInFirst =>
      'سجّل دخول على AURA الأول، الربط محتاج جلسة شغّالة عشان يتوافق عليه.';

  @override
  String get hostPaired => 'اتربط.';

  @override
  String hostPairingFailed(String reason) {
    return 'الربط فشل: $reason';
  }

  @override
  String get hostPairingExpired => 'كود الربط خلص وقته.';

  @override
  String hostCouldNotStartPairing(String error) {
    return 'مقدرناش نبدأ الربط: $error';
  }

  @override
  String get debugOpenWorkspace =>
      'افتح مساحة شغل عشان تستخدم الـ Debug Console.';

  @override
  String get debugScriptHint => 'script.py (نسبةً لفولدر مساحة الشغل الرئيسي)';

  @override
  String get debugStart => 'ابدأ';

  @override
  String get debugContinue => 'كمّل';

  @override
  String get debugStepOver => 'Step Over';

  @override
  String get debugStepInto => 'Step Into';

  @override
  String get debugStepOut => 'Step Out';

  @override
  String get debugStop => 'إيقاف';

  @override
  String get debugStatusIdle => 'مستني';

  @override
  String get debugStatusStarting => 'بيبدأ...';

  @override
  String debugStatusRunningPid(int pid) {
    return 'شغّال (pid $pid)';
  }

  @override
  String get debugStatusRunning => 'شغّال';

  @override
  String get debugStatusPaused => 'متوقف مؤقتًا';

  @override
  String get debugStatusStopped => 'وقف';

  @override
  String get debugBreakpointsLabel => 'الـ Breakpoints:';

  @override
  String get debugLineHint => 'رقم السطر';

  @override
  String get debugCallStack => 'الـ CALL STACK';

  @override
  String get debugVariables => 'المتغيرات';

  @override
  String get controlCenterDiscardTitle => 'عايز تمسح المهمة دي؟';

  @override
  String controlCenterDiscardBody(String branch, String path) {
    return 'ده هيمسح الـ Branch \"$branch\" والـ worktree بتاعه في $path نهائي. أي شغل فيه متعملوش Merge هيضيع، ومش هتقدر ترجّعه.';
  }

  @override
  String get controlCenterDiscard => 'مسح';

  @override
  String get controlCenterMergedTitle => 'اتعمل Merge';

  @override
  String controlCenterMergedBody(String branch) {
    return 'اتعمل Merge لـ \"$branch\" على الجهاز. تمسح الـ worktree بتاعه؟';
  }

  @override
  String get controlCenterKeepIt => 'سيبه';

  @override
  String get controlCenterTitle => 'مهام الـ Agent';

  @override
  String get controlCenterEmpty =>
      'مفيش مهام للمهندس تراجعها لسه. كل شات مع المهندس بيشتغل في نسخة لوحده من الفولدر، على Branch اسمه aura/task-…، وبيظهر هنا علشان تراجعه وتعمل له Merge.';

  @override
  String get controlCenterNoChanges => '(مفيش تغييرات)';

  @override
  String controlCenterDiffStatError(String message) {
    return 'مشكلة: $message';
  }

  @override
  String get controlCenterBaseBranchUnknown =>
      'مقدرناش نعرف الـ Branch الأساسي اللي نقارن بيه.';

  @override
  String get controlCenterMergeConflict =>
      'فيه Merge conflict -- حلّه في الـ worktree الأساسي، وبعدين اعمل Commit هناك على طول.';

  @override
  String get controlCenterHideDiff => 'إخفاء الـ diff';

  @override
  String get controlCenterViewDiff => 'عرض الـ diff';

  @override
  String get controlCenterSquashMerge => 'Squash merge';

  @override
  String get controlCenterWorking => 'شغّالين...';

  @override
  String get controlCenterMerge => 'Merge';

  @override
  String get terminalOpenWorkspace => 'افتح مساحة شغل عشان تستخدم التيرمينال.';

  @override
  String get terminalGrantWorkspace =>
      'شارك الفولدر ده مع AURA علشان تستخدم التيرمينال.';

  @override
  String get terminalUntrusted =>
      'الفولدر ده مش موثوق. خليه موثوق من إعدادات الوصول للملفات علشان تستخدم التيرمينال.';

  @override
  String get terminalStarting => 'التيرمينال بيشتغل...';

  @override
  String terminalSessionEndedWithCode(int code) {
    return 'الجلسة خلصت (exit code $code).';
  }

  @override
  String get terminalSessionEnded => 'الجلسة خلصت.';

  @override
  String get terminalCouldNotStart => 'مقدرناش نشغّل التيرمينال.';

  @override
  String get terminalRestart => 'إعادة تشغيل';

  @override
  String get terminalNew => 'تيرمينال جديد';

  @override
  String get terminalClose => 'اقفل التيرمينال';

  @override
  String terminalTabLabel(int number) {
    return 'تيرمينال $number';
  }

  @override
  String get terminalNoneOpen => 'مفيش تيرمينال مفتوح في مساحة الشغل دي.';

  @override
  String get outputFilterAll => 'الكل';

  @override
  String get outputChannelAgent => 'الـ Agent';

  @override
  String get outputChannelHost => 'الـ Host';

  @override
  String get outputChannelTasks => 'المهام';

  @override
  String get outputChannelDiagnostics => 'التشخيصات';

  @override
  String get outputClear => 'مسح الـ Output';

  @override
  String get outputEmpty => 'مفيش Output لسه';

  @override
  String get diagnosticsOpenWorkspace => 'افتح مساحة شغل عشان تشوف المشاكل.';

  @override
  String get diagnosticsDetecting => 'بندوّر على أداة التشخيص...';

  @override
  String get diagnosticsNoTool => 'ملقيناش أداة تشخيص لمساحة الشغل دي.';

  @override
  String get diagnosticsRerun => 'شغّل تاني';

  @override
  String get diagnosticsNoProblems => 'مفيش مشاكل';

  @override
  String diagnosticsToolNotFound(String tool) {
    return '\"$tool\" مش متسطّب أو مش موجود في الـ PATH.';
  }

  @override
  String get editorNoFileOpen => 'مفيش ملف مفتوح';

  @override
  String get editorNoFileOpenHint => 'افتح ملف من المستكشف أو دوس Ctrl+P';

  @override
  String editorCouldNotRead(String path, String error) {
    return 'مقدرناش نقرا $path: $error';
  }

  @override
  String get editorNoActiveWorkspace => 'مفيش مساحة شغل مفتوحة';

  @override
  String get editorRestoredNotice =>
      'رجّعنالك التغييرات اللي متحفظتش من آخر جلسة.';

  @override
  String get editorRestoredOverChange =>
      'رجّعنالك التغييرات اللي متحفظتش من آخر جلسة. الملف اتغيّر على الجهاز من ساعتها، ولو حفظت هتكتب فوق التغيير ده.';

  @override
  String get editorUnsavedTitle => 'تغييرات متحفظتش';

  @override
  String editorUnsavedBody(String title) {
    return 'فيه تغييرات متحفظتش في \"$title\".';
  }

  @override
  String get editorDiscard => 'تجاهل';

  @override
  String get editorDiskChangedTitle => 'الملف اتغيّر على الجهاز';

  @override
  String editorDiskChangedBody(String title) {
    return '\"$title\" اتغيّر برّه المحرر من ساعة ما فتحته. لو حفظت دلوقتي هتكتب فوق التغييرات دي.';
  }

  @override
  String get editorOverwrite => 'اكتب فوقه';

  @override
  String get editorReloadFromDisk => 'حمّله تاني من الجهاز';

  @override
  String editorSaveFailed(String title, String error) {
    return 'مقدرناش نحفظ $title: $error';
  }

  @override
  String get editorNotEditable => 'الملف ده مينفعش يتعدّل لأنه معرفناش نفتحه.';

  @override
  String get editorQuickOpenHint => 'اكتب عشان تدوّر على ملفات...';

  @override
  String get editorNoFilesFound => 'مفيش ملفات';

  @override
  String get editorNoMatches => 'مفيش نتايج';

  @override
  String agentWorkspaceLabel(String path) {
    return 'مساحة الشغل: $path';
  }

  @override
  String get agentLockedTitle => 'المهندس مش متاح على الحساب ده';

  @override
  String get agentLockedMessage =>
      'الـEngineer مش جزء من مساحة العمل دي. بييجي مع باقتي Pro وTeam. لحد كده، الرسايل من هنا هيرد عليها المساعد العام بدل منه.';

  @override
  String get agentLockedElsewhereTitle =>
      'الـEngineer موجود في مساحة عمل تانية';

  @override
  String agentLockedElsewhereMessage(String workspace) {
    return 'باقة مساحة العمل دي مفيهاش الـEngineer، لكن $workspace فيها. انقل لها عشان تستخدم الـEngineer هنا.';
  }

  @override
  String agentLockedSwitchTo(String workspace) {
    return 'انقل لـ$workspace';
  }

  @override
  String get agentEmptyTitle => 'مفيش رسايل لسه';

  @override
  String get agentEmptyMessage =>
      'اسأل المهندس عن مساحة الشغل دي — يقدر يقرا ملفاتك، ويشغّل أوامر، ويقترح تغييرات تراجعها قبل ما أي حاجة تتطبّق.';

  @override
  String get agentTaskDefault => 'الافتراضية';

  @override
  String agentTaskLabel(String id) {
    return 'مهمة $id';
  }

  @override
  String get agentSwitchTask => 'تغيير المهمة';

  @override
  String get agentNewTask => '+ مهمة جديدة';

  @override
  String get engineeringDaemonSaved => 'اتحفظ.';

  @override
  String get engineeringDaemonPathMissing =>
      'اختار برنامج الوصول للملفات الأول.';

  @override
  String engineeringDaemonStartFailed(String error) {
    return 'مقدرناش نشغّل الوصول للملفات: $error';
  }

  @override
  String engineeringDaemonStopFailed(String error) {
    return 'مقدرناش نوقف الوصول للملفات: $error';
  }

  @override
  String get engineeringPairThisDevice => 'اربط الجهاز ده';

  @override
  String get engineeringPairApproving =>
      'بنوافق باستخدام جلسة AURA اللي انت داخل بيها...';

  @override
  String get engineeringPairWaiting => 'مستنيين الموافقة...';

  @override
  String get engineeringPairSignInFirst =>
      'سجّل دخولك في AURA الأول -- الربط محتاج جلسة شغّالة عشان يوافق بيها.';

  @override
  String get engineeringPaired => 'اتربط.';

  @override
  String engineeringPairedNamed(String name) {
    return 'اتربط $name.';
  }

  @override
  String engineeringPairingFailed(String reason) {
    return 'الربط فشل: $reason';
  }

  @override
  String get engineeringPairingExpired => 'كود الربط خلص وقته.';

  @override
  String engineeringPairingStartFailed(String error) {
    return 'مقدرناش نبدأ الربط: $error';
  }

  @override
  String engineeringGrantRootFailed(String path, String error) {
    return 'مقدرناش نشارك $path: $error';
  }

  @override
  String get engineeringRevokeRootTitle => 'عايز تشيل صلاحية الفولدر ده؟';

  @override
  String engineeringRevokeRootBody(String path) {
    return 'الـ agent مش هيقدر يقرا أو يكتب أي حاجة جوّه $path تاني.';
  }

  @override
  String get engineeringRevoke => 'شيل الصلاحية';

  @override
  String get engineeringDaemonTitle => 'إعدادات الوصول للملفات';

  @override
  String engineeringDaemonStatusFailed(String error) {
    return 'مقدرناش نشوف الحالة: $error';
  }

  @override
  String get engineeringExecutableTitle => 'ملف تشغيل aura_hostd';

  @override
  String get engineeringExecutableHelp =>
      'النسخ المتسطّبة بتستخدم aura_hostd اللي جاي مع الأبلكيشن. لو عايز تستخدم واحد تاني، حط مساره هنا (شوف aura_hostd/README.md)؛ وامسحه عشان ترجع للي جاي مع الأبلكيشن.';

  @override
  String get engineeringDaemonNotRunning => 'الوصول للملفات مقفول';

  @override
  String get engineeringDaemonRunningNotPaired => 'شغّال، بس مش مربوط';

  @override
  String get engineeringDaemonRunningOtherServer => 'شغّال، ومربوط بسيرفر تاني';

  @override
  String get engineeringDaemonRunningPaired => 'شغّال';

  @override
  String get engineeringDaemonReconnecting => 'شغّال، وبيحاول يتصل تاني...';

  @override
  String get engineeringDaemonPairedUpdateNeeded =>
      'شغّال، بس قديم ومش بيقول متصل ولا لأ. حدّث AURA.';

  @override
  String engineeringDaemonBackend(String url) {
    return 'السيرفر: $url';
  }

  @override
  String engineeringDaemonOtherServerNote(String url) {
    return 'الأبلكيشن ده داخل على $url. اربط تاني عشان تنقل الـ daemon هناك.';
  }

  @override
  String get engineeringDaemonStart => 'تشغيل';

  @override
  String get engineeringDaemonStop => 'إيقاف';

  @override
  String get engineeringPairAgain => 'اربط تاني';

  @override
  String get engineeringWorkspaceRoots => 'فولدرات مساحة الشغل';

  @override
  String get engineeringNoRoots =>
      'لسه مفيش فولدرات متشاركة. AURA مش هيقدر يقرا أو يكتب أي حاجة على الكمبيوتر ده لحد ما تضيف واحد.';

  @override
  String get engineeringRootTrusted =>
      'موثوق -- أوامر الـ agent بتشتغل من غير ما تسألك، باسمك، وتقدر توصل لأي حاجة حسابك يقدر يوصلها. المسارات اللي برّه الفولدر ده، وأي git push، وأي كود بيشتغل من نص (sh -c أو eval أو python -c أو تمرير لـ shell) بيسألوك الأول.';

  @override
  String get engineeringRootUntrusted =>
      'مش موثوق -- أوامر القراية بس هي اللي بتشتغل؛ أي حاجة تانية بتسألك الأول';

  @override
  String get engineeringBrowse => 'تصفّح';

  @override
  String get engineeringDaemonOutput => 'مخرجات الـ daemon';

  @override
  String get engineeringNoLogsNote =>
      'المخرجات المباشرة بتظهر بس لـ daemon الأبلكيشن ده هو اللي شغّله -- لو بتستخدم واحد شغّال من مكان تاني، كل حاجة تانية في الصفحة دي هتشتغل عادي.';

  @override
  String get engineeringBackToFileList => 'ارجع لقايمة الملفات';

  @override
  String get engineeringFileTruncated =>
      'الملف أكبر من اللي ظاهر في المعاينة دي.';

  @override
  String engineeringReadDirFailed(String error) {
    return 'مقدرناش نقرا الفولدر ده: $error';
  }

  @override
  String get engineeringFolderEmpty => 'الفولدر ده فاضي.';

  @override
  String get engineeringGithubBrowserFailed =>
      'مقدرناش نفتح المتصفح عشان نربط GitHub.';

  @override
  String get engineeringGithubDisconnected => 'اتفصل GitHub.';

  @override
  String get engineeringGithubConnectedUnknown => 'متوصّل بحساب GitHub';

  @override
  String engineeringGithubConnectedAs(String login) {
    return 'متوصّل باسم $login';
  }

  @override
  String get engineeringGithubNotConnected => 'مفيش حساب GitHub متوصّل';

  @override
  String engineeringGithubConnectedAt(String date) {
    return 'اتوصّل $date';
  }

  @override
  String get engineeringGithubConnectedBody =>
      'المهندس يقدر يقرا ويكتب في الريبوهات اللي انت سمحت بيها بالظبط لما سطّبت الـ GitHub App. الفصل بيشيل بس اللي AURA تقدر تستخدمه -- مش بيلغي الأبلكيشن على github.com.';

  @override
  String get engineeringGithubDisconnectedBody =>
      'اربط حساب GitHub بتاعك عشان المهندس (يفتح PRs، يقرا الـ issues، يعمل Commit للملفات) يشتغل على الريبوهات اللي انت تختارها.';

  @override
  String get engineeringGithubDisconnect => 'افصل GitHub';

  @override
  String get engineeringGithubConnect => 'اربط GitHub';

  @override
  String get engineeringDesktopDaemonTooltip => 'الـ daemon بتاع الكمبيوتر';

  @override
  String get engineeringNoRunsTitle => 'لسه المهندس ماعملش أي حاجة';

  @override
  String get engineeringNoRunsMessage =>
      'اطلب من المهندس يفتح PR أو يشغّل أمر، وهيظهر هنا.';

  @override
  String get engineeringToolOpenedDraftPr => 'فتح PR مسودة';

  @override
  String get engineeringToolCommittedFiles => 'عمل Commit لملفات';

  @override
  String get engineeringToolCreatedBranch => 'عمل Branch جديد';

  @override
  String get engineeringToolWroteFile => 'كتب ملف';

  @override
  String get engineeringToolEditedFile => 'عدّل ملف';

  @override
  String get engineeringToolRanCommand => 'شغّل أمر';

  @override
  String get engineeringToolCommitted => 'عمل Commit';

  @override
  String get engineeringToolSwitchedBranch => 'غيّر الـ Branch';

  @override
  String get engineeringToolDiffedSandbox => 'عمل Diff للـ sandbox';

  @override
  String get engineeringRunStatusPending => 'مستني';

  @override
  String get engineeringRunStatusSucceeded => 'نجح';

  @override
  String get engineeringRunStatusFailed => 'فشل';

  @override
  String engineeringRunStatus(String status) {
    return 'الحالة: $status';
  }

  @override
  String engineeringRunBranch(String branch) {
    return 'الـ Branch: $branch';
  }

  @override
  String engineeringRunCommit(String sha) {
    return 'الـ Commit: $sha';
  }

  @override
  String get engineeringCopyLink => 'انسخ اللينك';

  @override
  String get engineeringLinkCopied => 'اتنسخ اللينك';

  @override
  String get engineeringRunOutput => 'المخرجات';

  @override
  String get automationsTitle => 'أتمتة AURA';

  @override
  String get automationsSubtitle =>
      'طلّع مهام من الإيميلات والـ issues، واعمل هيكل لمساحات الشغل';

  @override
  String get automationsTabGmail => 'تحليل إيميلات Gmail';

  @override
  String get automationsTabGithub => 'استيراد issues من GitHub';

  @override
  String get automationsTabDrive => 'بناء مساحة شغل على Drive';

  @override
  String get automationsGmailUnavailableTitle => 'ربط Gmail مش متاح';

  @override
  String get automationsGmailUnavailableBody =>
      'انت داخل بحساب مطوّر تجريبي. الإيميلات اللي ماتقرتش الحقيقية بتتجاب بس لما تدخل بحساب Google حقيقي.';

  @override
  String get automationsGmailRecentUnread => 'آخر الإيميلات اللي ماتقرتش';

  @override
  String get automationsGmailFetchUnread => 'هات اللي ماتقراش';

  @override
  String get automationsGmailFetching => 'بنجيب...';

  @override
  String get automationsGmailEmpty =>
      'مفيش إيميلات ماتقرتش اتجابت. دوس على الزرار عشان تجيبها.';

  @override
  String automationsGmailFrom(String sender) {
    return 'من: $sender';
  }

  @override
  String get automationsGmailAnalyze => 'حلّل بالـ AI';

  @override
  String automationsGmailCategory(String category) {
    return 'التصنيف: $category';
  }

  @override
  String get automationsGmailUrgent => 'مستعجل';

  @override
  String get automationsGmailLowUrgency => 'مش مستعجل';

  @override
  String get automationsGmailAiSummary => 'ملخص الـ AI';

  @override
  String get automationsGmailActionItems => 'المهام اللي اتطلّعت';

  @override
  String automationsGmailSuggestedDeadline(String date) {
    return 'آخر ميعاد مقترح: $date';
  }

  @override
  String get automationsGmailImportTask => 'ضيفها كمهمة في AURA';

  @override
  String automationsGmailImportedTask(String title) {
    return 'اتضافت المهمة: $title';
  }

  @override
  String automationsGmailFetchError(String error) {
    return 'مشكلة في جلب إيميلات Gmail: $error';
  }

  @override
  String automationsGmailAnalysisFailed(String error) {
    return 'التحليل فشل: $error';
  }

  @override
  String get automationsGmailNoSubject => 'من غير عنوان';

  @override
  String get automationsGmailUnknownSender => 'راسل مش معروف';

  @override
  String get automationsGithubSetup => 'إعداد ربط GitHub';

  @override
  String get automationsGithubPatLabel => 'GitHub PAT (الـ token الشخصي)';

  @override
  String get automationsGithubRepoLabel => 'مسار الريبو';

  @override
  String get automationsGithubLoadIssues => 'هات الـ issues بتاعة الريبو';

  @override
  String get automationsGithubLoading => 'جاري تحميل الـ issues من GitHub...';

  @override
  String get automationsGithubEmpty => 'مفيش issues مفتوحة اتجابت.';

  @override
  String get automationsGithubExtractSubtasks => 'طلّع المهام الفرعية';

  @override
  String automationsGithubComplexity(String complexity) {
    return 'الصعوبة: $complexity';
  }

  @override
  String automationsGithubPriority(String priority) {
    return 'الأولوية: $priority';
  }

  @override
  String get automationsGithubIssueSummary => 'ملخص الـ issue';

  @override
  String get automationsGithubCodingTasks => 'مهام البرمجة اللي اتطلّعت';

  @override
  String get automationsGithubImported => 'اتضافت مهمة البرمجة!';

  @override
  String get automationsGithubMissingInput =>
      'لازم تكتب الـ GitHub PAT ومسار الريبو الاتنين.';

  @override
  String get automationsGithubRepoFormat =>
      'مسار الريبو لازم يكون بالشكل ده \'owner/repo\' (زي owner/AURA-AI).';

  @override
  String automationsGithubFetchFailed(String error) {
    return 'جلب البيانات من GitHub فشل: $error';
  }

  @override
  String automationsGithubAnalysisFailed(String error) {
    return 'تحليل الـ issue فشل: $error';
  }

  @override
  String get automationsDriveUnavailableTitle =>
      'إنشاء مساحة شغل على Google Drive مش متاح';

  @override
  String get automationsDriveUnavailableBody =>
      'انت داخل بحساب مطوّر تجريبي. فولدرات مساحة الشغل على Drive بتتعمل بس لما تدخل بحساب Google حقيقي.';

  @override
  String get automationsDriveGeneratorTitle =>
      'إنشاء مساحة شغل لمشروع على Drive';

  @override
  String get automationsDriveGeneratorBody =>
      'اكتب تفاصيل المشروع. AURA هتعمل فولدر على Google Drive وتحط فيه مستند Markdown فيه خطة المشروع مترتبة.';

  @override
  String get automationsDriveProjectName => 'اسم المشروع';

  @override
  String get automationsDriveProjectNameHint => 'مثلاً: أبلكيشن موبايل فريلانس';

  @override
  String get automationsDriveProjectDescription =>
      'وصف المشروع / الخطوط العريضة';

  @override
  String get automationsDriveProjectDescriptionHint =>
      'اوصف التفاصيل عشان نعمل خطة جاهزة';

  @override
  String get automationsDriveGenerate => 'اعمل مساحة الشغل على Drive';

  @override
  String get automationsDriveConsole => 'سجل خطوات الأتمتة';

  @override
  String get automationsDriveInitializing =>
      'بنجهّز فولدرات مساحة شغل المشروع...';

  @override
  String automationsDriveFailed(String error) {
    return 'إنشاء مساحة الشغل فشل: $error';
  }

  @override
  String get automationsDriveRequestingPermissions =>
      'بنطلب صلاحيات التخزين على Drive...';

  @override
  String get automationsDriveConnected => 'اتصلنا بـ Google Drive.';

  @override
  String automationsDriveCreatedFolder(String name) {
    return 'اتعمل الفولدر: $name';
  }

  @override
  String automationsDriveCreatedDocument(String name) {
    return 'اتعمل المستند: $name';
  }

  @override
  String get automationsDriveDone => 'مساحة الشغل على Drive اتعملت بنجاح!';

  @override
  String get financeTitle => 'دفتر الماليات';

  @override
  String get financeSubtitle => 'تابع الدخل والمصاريف، وحلّل فلوسك بتروح فين';

  @override
  String get financeBalance => 'الرصيد';

  @override
  String get financeIncome => 'الدخل';

  @override
  String get financeExpenses => 'المصاريف';

  @override
  String get financeExpensesByCategory => 'المصاريف حسب التصنيف';

  @override
  String get financeNoExpenses => 'مفيش مصاريف متسجلة';

  @override
  String get financeIncomeVsExpense => 'الدخل قصاد المصاريف';

  @override
  String get financeExpense => 'مصروف';

  @override
  String get financeLogTransaction => 'سجّل معاملة';

  @override
  String financeAmountLabel(String currency) {
    return 'المبلغ ($currency)';
  }

  @override
  String get financeCategory => 'التصنيف';

  @override
  String get financeCategoryFood => 'أكل';

  @override
  String get financeCategoryStudies => 'دراسة';

  @override
  String get financeCategoryFreelance => 'فريلانس';

  @override
  String get financeCategoryHousing => 'سكن';

  @override
  String get financeCategoryEntertainment => 'ترفيه';

  @override
  String get financeCategoryUtilities => 'فواتير';

  @override
  String get financeCategoryTransport => 'مواصلات';

  @override
  String get financeCategoryOther => 'حاجات تانية';

  @override
  String get financeDescriptionLabel => 'الوصف (اختياري)';

  @override
  String get financeDescriptionHint => 'مثلاً: طلبات البيت بتاعة الأسبوع';

  @override
  String get financeDate => 'التاريخ';

  @override
  String get financeLogged => 'المعاملة اتسجلت!';

  @override
  String get financeSubmit => 'سجّل في الدفتر';

  @override
  String get financeInvalidAmount => 'اكتب مبلغ صحيح أكبر من صفر.';

  @override
  String get financeChooseCategory => 'اختار تصنيف.';

  @override
  String get financeRecentActivities => 'آخر المعاملات';

  @override
  String get financeNoActivities => 'لسه مفيش معاملات متسجلة';

  @override
  String financeDeletedEntry(String entry) {
    return 'اتمسحت المعاملة: $entry';
  }

  @override
  String get ideClosePanel => 'اقفل اللوحة';

  @override
  String get ideActivityExplorer => 'المستكشف';

  @override
  String get ideActivityExplorerTooltip => 'المستكشف (Ctrl+B)';

  @override
  String get ideActivitySourceControl => 'التحكم في الإصدارات';

  @override
  String get ideActivitySettings => 'الإعدادات وتسجيل الخروج';

  @override
  String get ideActivityConnectors => 'الموصّلات';

  @override
  String get ideActivityTestAndDebug => 'الاختبار والـ Debug';

  @override
  String get ideActivitySearch => 'البحث';

  @override
  String get ideActivityRemoteExplorer => 'المستكشف البعيد';

  @override
  String get ideActivityExtensions => 'الإضافات';

  @override
  String get ideActivityTasks => 'المهام';

  @override
  String get ideCmdShowTasks => 'إظهار المهام';

  @override
  String get ideMenuTasks => 'المهام';

  @override
  String get ideTasksTitle => 'المهام';

  @override
  String get ideTasksNew => 'مشروع جديد';

  @override
  String get ideTasksOpenAll => 'افتح كل المهام';

  @override
  String get ideTasksRefresh => 'حدّث المهام';

  @override
  String get ideTasksEmpty => 'مفيش مهام لسه. ابدأ واحدة من «مشروع جديد».';

  @override
  String ideActivityTasksBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count مهمة مستنياك',
      many: '$count مهمة مستنياك',
      few: '$count مهام مستنياك',
      two: 'مهمتين مستنيينك',
      one: 'مهمة واحدة مستنياك',
    );
    return 'المهام، $_temp0';
  }

  @override
  String ideTasksUnsent(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count مهمة مستنية تتبعت.',
      many: '$count مهمة مستنية تتبعت.',
      few: '$count مهام مستنية تتبعت.',
      two: 'مهمتين مستنيين يتبعتوا.',
      one: 'مهمة واحدة مستنية تتبعت.',
    );
    return '$_temp0 افتح كل المهام عشان تشوفها.';
  }

  @override
  String ideActivitySourceControlBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count حاجة مستنية',
      many: '$count حاجة مستنية',
      few: '$count حاجات مستنية',
      two: 'حاجتين مستنيين',
      one: 'حاجة واحدة مستنية',
      zero: 'مفيش حاجة مستنية',
    );
    return 'التحكم في الإصدارات، $_temp0';
  }

  @override
  String get ideExplorerOutline => 'المخطط';

  @override
  String get ideExplorerTimeline => 'الخط الزمني';

  @override
  String get ideBottomPorts => 'المنافذ';

  @override
  String get ideBottomComments => 'التعليقات';

  @override
  String get ideEmptyCodeWithAgent => 'اكتب الكود مع الوكيل';

  @override
  String get ideBottomTerminal => 'التيرمينال';

  @override
  String get ideBottomOutput => 'المخرجات';

  @override
  String ideBottomProblemsCount(int count) {
    return 'المشاكل ($count)';
  }

  @override
  String get ideBottomProblems => 'المشاكل';

  @override
  String get ideBottomDebugConsole => 'كونسول الـ Debug';

  @override
  String get ideCmdNoWorkspace => 'مفيش مساحة شغل مفتوحة';

  @override
  String get ideCmdNoFileOpen => 'مفيش ملف مفتوح';

  @override
  String get ideCmdGroupFile => 'ملف';

  @override
  String get ideCmdGroupView => 'العرض';

  @override
  String get ideCmdGoToFile => 'روح لملف...';

  @override
  String get ideCmdSaveFile => 'حفظ الملف';

  @override
  String get ideCmdNoUnsavedChanges => 'مفيش تغييرات مش محفوظة';

  @override
  String get ideCmdCloseEditor => 'قفل المحرر';

  @override
  String get ideCmdShowExplorer => 'إظهار المستكشف';

  @override
  String get ideCmdShowSourceControl => 'إظهار Source Control';

  @override
  String get ideCmdShowAgentTasks => 'إظهار مهام الـ Agent';

  @override
  String get ideNotAvailableYet => 'غير متاح بعد';

  @override
  String get ideCmdOpenSettings => 'فتح الإعدادات';

  @override
  String get ideCmdHideSidebar => 'إخفاء الشريط الجانبي';

  @override
  String get ideCmdShowSidebar => 'إظهار الشريط الجانبي';

  @override
  String get ideCmdHidePanel => 'إخفاء اللوحة';

  @override
  String get ideCmdShowPanel => 'إظهار اللوحة';

  @override
  String get ideCmdFocusTerminal => 'روح للتيرمينال';

  @override
  String get ideCmdHideAgent => 'إخفاء وكيل AURA';

  @override
  String get ideCmdShowAgent => 'إظهار وكيل AURA';

  @override
  String get ideCmdInlineCompletion => 'اطلب اقتراح كود في السطر';

  @override
  String get ideCmdRefreshSourceControl => 'تحديث Source Control';

  @override
  String get ideCmdLeaveIde => 'اخرج من الـ IDE (افتح النهارده)';

  @override
  String get ideStatusNoBranch => 'مفيش Branch';

  @override
  String get ideStatusHostNotRunning => 'الوصول للملفات مقفول';

  @override
  String get ideStatusHostNotPaired => 'الوصول للملفات مش متربط';

  @override
  String get ideStatusHostOtherServer =>
      'الوصول للملفات متربط بسيرفر تاني. اربطه من جديد.';

  @override
  String get ideStatusHostConnected => 'الوصول للملفات شغّال';

  @override
  String get ideStatusReconnecting => 'بنعيد الاتصال بالسيرفر...';

  @override
  String get ideStatusHostUnknown =>
      'الوصول للملفات شغّال، بس قديم ومش بيقول أكتر. حدّث AURA.';

  @override
  String ideStatusPendingApprovals(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count طلب موافقة مستني',
      many: '$count طلب موافقة مستني',
      few: '$count طلبات موافقة مستنية',
      two: 'طلبين موافقة مستنيين',
      one: 'طلب موافقة واحد مستني',
      zero: 'مفيش طلبات موافقة',
    );
    return '$_temp0';
  }

  @override
  String ideStatusRolledBackTooltip(String version) {
    return 'النسخة دي اترجعت لـ $version';
  }

  @override
  String ideStatusUpdateAvailableTooltip(String version) {
    return 'AURA $version متاح';
  }

  @override
  String ideStatusRollBackTo(String version) {
    return 'ارجع لـ $version';
  }

  @override
  String get ideStatusUpdateCheckFailed => 'فشل التحقق من التحديثات';

  @override
  String ideStatusUpdateCheckFailedTooltip(String reason) {
    return 'AURA مقدرش يتحقق من التحديثات: $reason. دوس علشان تجرّب تاني.';
  }

  @override
  String ideStatusUpdateTo(String version) {
    return 'حدّث لـ $version';
  }

  @override
  String ideStatusLineColumn(int line, int column) {
    return 'سطر $line، عمود $column';
  }

  @override
  String get ideStatusLineEndingMixed => 'مختلط';

  @override
  String ideStatusBranchTooltip(String branch) {
    return '$branch، افتح التحكم في الإصدارات';
  }

  @override
  String ideStatusProblems(int errors, int warnings) {
    String _temp0 = intl.Intl.pluralLogic(
      errors,
      locale: localeName,
      other: '$errors خطأ',
      many: '$errors خطأ',
      few: '$errors أخطاء',
      two: 'خطأين',
      one: 'خطأ واحد',
      zero: 'مفيش أخطاء',
    );
    String _temp1 = intl.Intl.pluralLogic(
      warnings,
      locale: localeName,
      other: '$warnings تحذير',
      many: '$warnings تحذير',
      few: '$warnings تحذيرات',
      two: 'تحذيرين',
      one: 'تحذير واحد',
      zero: 'مفيش تحذيرات',
    );
    return '$_temp0، $_temp1';
  }

  @override
  String get ideStatusProblemsUnchecked => 'لسه ما اتفحصش';

  @override
  String get ideStatusTabSettings => 'إعدادات المسافة البادئة';

  @override
  String get ideStatusPlainText => 'نص عادي';

  @override
  String get ideStatusAccount => 'AURA';

  @override
  String get ideStatusNotifications => 'الإشعارات';

  @override
  String get ideStatusNoNotifications => 'مفيش إشعارات جديدة';

  @override
  String ideUpdateRollbackTitle(String version) {
    return 'ترجع لـ AURA $version؟';
  }

  @override
  String ideUpdateTitle(String version) {
    return 'تحدّث لـ AURA $version؟';
  }

  @override
  String ideUpdateWindowsRollbackBody(String version) {
    return 'النسخة دي اترجعت. AURA هيتقفل، ويثبّت $version ويفتح تاني. التغييرات اللي مش محفوظة هتفضل وترجع زي ما هي.';
  }

  @override
  String ideUpdateWindowsBody(String version) {
    return 'AURA هيتقفل، ويثبّت $version ويفتح تاني. التغييرات اللي مش محفوظة هتفضل وترجع زي ما هي.';
  }

  @override
  String ideUpdateLinuxBody(String version) {
    return 'نزّل AURA $version للينكس من المتصفح.';
  }

  @override
  String get ideNotNow => 'مش دلوقتي';

  @override
  String get ideUpdateInstallRestart => 'تثبيت وإعادة تشغيل';

  @override
  String get ideUpdateDownload => 'تنزيل';

  @override
  String get ideUpdateDownloading => 'بننزّل التحديث...';

  @override
  String get ideUpdateChecksumFailed =>
      'الملف اللي اتنزّل مطابقش الـ checksum بتاع الإصدار واتمسح. مفيش حاجة اتثبّتت.';

  @override
  String ideUpdateFailed(String error) {
    return 'معرفناش نحدّث: $error';
  }

  @override
  String get idePendingApprovalsTitle => 'طلبات الموافقة المستنية';

  @override
  String ideApprovalFilesInRoot(int count, String root) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف في $root',
      many: '$count ملف في $root',
      few: '$count ملفات في $root',
      two: 'ملفين في $root',
      one: 'ملف واحد في $root',
      zero: 'مفيش ملفات في $root',
    );
    return '$_temp0';
  }

  @override
  String ideApprovalFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف',
      many: '$count ملف',
      few: '$count ملفات',
      two: 'ملفين',
      one: 'ملف واحد',
      zero: 'مفيش ملفات',
    );
    return '$_temp0';
  }

  @override
  String get ideApprove => 'موافقة';

  @override
  String get explorerGrantTitle => 'تشارك الفولدر ده مع AURA؟';

  @override
  String explorerGrantBody(String root) {
    return 'AURA هيقدر يقرا ويكتب ملفات في \"$root\".';
  }

  @override
  String get explorerGrant => 'شارك';

  @override
  String get explorerAccessGranted => 'الفولدر اتشارك';

  @override
  String explorerGrantFailed(String error) {
    return 'معرفناش نشارك الفولدر: $error';
  }

  @override
  String get explorerHostOffline => 'الوصول للملفات مقفول';

  @override
  String get explorerNoWorkspaceTitle => 'مفيش مساحة شغل مفتوحة';

  @override
  String get explorerNoWorkspaceMessage =>
      'افتح فولدر من صفحة البداية علشان تتصفح ملفاته هنا.';

  @override
  String get explorerAccessRequiredTitle => 'محتاج صلاحية على مساحة الشغل';

  @override
  String get explorerLoadFailedTitle => 'فشل تحميل الفولدر';

  @override
  String get explorerAccessRequiredBody =>
      'الفولدر ده لسه مش متشارك مع AURA. شاركه علشان تتصفحه هنا ويقدر AURA يشتغل فيه.';

  @override
  String get explorerGrantAccess => 'شارك الفولدر ده';

  @override
  String get explorerOutsideGrantedRoots => 'الفولدر ده مش متشارك مع AURA.';

  @override
  String get explorerHostUnreachable => 'الوصول للملفات مقفول.';

  @override
  String get explorerDirectoryNotFound => 'الفولدر مش موجود';

  @override
  String get explorerDeleteFolderTitle => 'تمسح الفولدر؟';

  @override
  String get explorerDeleteFileTitle => 'تمسح الملف؟';

  @override
  String explorerDeleteFolderBody(String name) {
    return '\"$name\" وكل اللي جواه هيتمسح نهائي.';
  }

  @override
  String explorerDeleteFileBody(String name) {
    return '\"$name\" هيتمسح نهائي.';
  }

  @override
  String get explorerRenameFolderTitle => 'تغيير اسم الفولدر';

  @override
  String get explorerRenameFileTitle => 'تغيير اسم الملف';

  @override
  String get explorerNewName => 'الاسم الجديد';

  @override
  String get explorerRename => 'تغيير الاسم';

  @override
  String explorerRenameFailed(String error) {
    return 'معرفناش نغيّر الاسم: $error';
  }

  @override
  String explorerDeleteFailed(String error) {
    return 'معرفناش نمسح: $error';
  }

  @override
  String get explorerNewFileTitle => 'ملف جديد';

  @override
  String get explorerFileName => 'اسم الملف';

  @override
  String get explorerCreate => 'إنشاء';

  @override
  String explorerCreateFileFailed(String error) {
    return 'معرفناش نعمل الملف: $error';
  }

  @override
  String get explorerNewFolderTitle => 'فولدر جديد';

  @override
  String get explorerFolderName => 'اسم الفولدر';

  @override
  String explorerCreateFolderFailed(String error) {
    return 'معرفناش نعمل الفولدر: $error';
  }

  @override
  String get explorerMenuOpen => 'فتح';

  @override
  String get explorerMenuCopyPath => 'نسخ المسار';

  @override
  String get explorerMenuCopyRelativePath => 'نسخ المسار النسبي';

  @override
  String get explorerMenuReveal => 'إظهار في نظام الملفات';

  @override
  String get explorerMenuOpenInTerminal => 'فتح في التيرمينال';

  @override
  String get explorerMenuCollapse => 'تصغير';

  @override
  String get explorerMenuExpand => 'توسيع';

  @override
  String get explorerMenuNewFile => 'ملف جديد';

  @override
  String get explorerMenuNewFolder => 'فولدر جديد';

  @override
  String get explorerAccessRequired => 'محتاج صلاحية';

  @override
  String get explorerLoadFailed => 'فشل التحميل';

  @override
  String get explorerEmpty => 'فاضي';

  @override
  String get explorerPathCopied => 'اتنسخ المسار';

  @override
  String get explorerRevealUnsupported =>
      'الإظهار في نظام الملفات مش مدعوم على المنصة دي';

  @override
  String explorerRevealFailed(String error) {
    return 'معرفناش نفتح نظام الملفات: $error';
  }

  @override
  String get gitDiffTruncated =>
      'الـ Diff اتقص -- شوف الـ Diff كامل في التيرمينال.';

  @override
  String get gitMergeDialogTitle => 'اعمل Merge لـ Branch في الـ Branch الحالي';

  @override
  String gitRemoteBranch(String name) {
    return '$name (ريموت)';
  }

  @override
  String get gitCreateBranchTitle => 'إنشاء Branch';

  @override
  String get gitBranchNameHint => 'اسم الـ Branch';

  @override
  String get gitNoWorkspace => 'افتح مساحة شغل علشان تستخدم Source Control.';

  @override
  String get gitGrantRequired =>
      'شارك الفولدر ده مع AURA علشان تستخدم Source Control.';

  @override
  String get gitFetchTooltip => 'Fetch من كل الـ remotes';

  @override
  String get gitPullTooltip => 'Pull (fast-forward بس)';

  @override
  String get gitPushTooltip => 'Push (حسب إعدادات الـ git بتاعتك)';

  @override
  String get gitMerge => 'Merge';

  @override
  String get gitBranch => 'Branch';

  @override
  String get gitCommitMessageHint => 'رسالة الـ Commit';

  @override
  String get gitWorking => 'شغالين...';

  @override
  String get gitCommit => 'Commit';

  @override
  String get gitHistory => 'السجل';

  @override
  String get gitNoCommits => 'مفيش Commits اتحمّلت.';

  @override
  String get gitStagedChanges => 'التغييرات اللي اتعملها Stage';

  @override
  String get gitUnstageAll => 'Unstage للكل';

  @override
  String get gitUnstage => 'Unstage';

  @override
  String get gitChanges => 'التغييرات';

  @override
  String get gitStageAll => 'Stage للكل';

  @override
  String get gitStage => 'Stage';

  @override
  String get gitNoChanges => 'مفيش تغييرات.';

  @override
  String get gitDetachedHead => '(detached HEAD)';

  @override
  String gitConflictCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف فيهم Merge conflicts',
      many: '$count ملف فيهم Merge conflicts',
      few: '$count ملفات فيها Merge conflicts',
      two: 'ملفين فيهم Merge conflicts',
      one: 'ملف واحد فيه Merge conflicts',
      zero: 'مفيش ملفات فيها Merge conflicts',
    );
    return '$_temp0';
  }

  @override
  String get gitAbortMerge => 'إلغاء الـ Merge';

  @override
  String get gitMarkResolved => 'اعتبره اتحل';

  @override
  String get gitNothingStaged => 'مفيش حاجة متعملها Stage علشان تعمل Commit.';

  @override
  String gitBranchExists(String branch) {
    return 'فيه Branch اسمه \"$branch\" بالفعل. اختار اسم تاني، أو بدّل عليه من قايمة الـ Branches.';
  }

  @override
  String get gitCheckoutOverwrite => 'تغيير الـ Branch هيمسح تغييراتك المحلية.';

  @override
  String gitCheckoutOverwriteIn(String files) {
    return 'تغيير الـ Branch هيمسح تغييراتك المحلية في: $files';
  }

  @override
  String get gitNoUpstream =>
      'الـ Branch الحالي ملوش upstream. استخدم Publish Branch عشان تعمله Push.';

  @override
  String get gitDiverged =>
      'الـ Branch اتفرّع عن الـ remote -- الـ Pull (أو الـ Push) مينفعش يعمل fast-forward.';

  @override
  String get gitLocalChangesOverwritten => 'التغييرات المحلية هتتمسح.';

  @override
  String gitLocalChangesOverwrittenIn(String files) {
    return 'التغييرات المحلية هتتمسح في: $files';
  }

  @override
  String get gitRemoteSyncFailed => 'فشلت المزامنة مع الـ remote.';

  @override
  String get gitAuthFailed =>
      'تسجيل الدخول للـ remote فشل. سجّل دخولك للـ remote ده من الـ terminal أو من مدير بيانات الاعتماد، وبعدين جرّب تاني.';

  @override
  String get gitPublishBranch => 'Publish Branch';

  @override
  String get gitPublishTooltip =>
      'اعمل Push للـ Branch ده على remote وخليه الـ upstream بتاعه';

  @override
  String get gitPublishDialogTitle => 'Publish Branch';

  @override
  String gitPublishConfirm(String branch, String remote) {
    return 'تنشر \"$branch\" على \"$remote\" وتخليه الـ upstream بتاع الـ Branch ده؟';
  }

  @override
  String gitPublishChooseRemote(String branch) {
    return 'تنشر \"$branch\" على أنهي remote؟ هيبقى هو الـ upstream بتاع الـ Branch ده.';
  }

  @override
  String get gitPublishAction => 'انشر';

  @override
  String get gitNoRemote =>
      'المشروع ده معندوش remote تنشر عليه. ضيف واحد الأول (git remote add).';

  @override
  String get gitPublishUnknownRemote => 'الـ remote ده مبقاش متظبط.';

  @override
  String get gitPublishDetachedHead =>
      'اعمل Checkout لـ Branch الأول، الـ HEAD المنفصل مينفعش يتنشر.';

  @override
  String get gitPublishNoCommits =>
      'اعمل أول Commit قبل ما تنشر الـ Branch ده.';

  @override
  String get gitPublishDiverged =>
      'الـ remote فيه Branch تاني بنفس الاسم ومختلف عن بتاعك.';

  @override
  String get workspaceWelcomeSubtitle => 'افتح فولدر وابدأ تكتب كود مع AURA';

  @override
  String get workspaceOpenFolder => 'فتح فولدر';

  @override
  String get workspaceRecent => 'الأخيرة';

  @override
  String workspaceGrantBody(String path) {
    return 'كده وكيل AURA هيقدر يقرا ويكتب ملفات في \"$path\".';
  }

  @override
  String get workspaceNotNow => 'مش دلوقتي';

  @override
  String get workspaceNoRecent => 'مفيش مساحات شغل اتفتحت قريب';

  @override
  String get workspaceNoRecentHint => 'افتح فولدر علشان تبدأ';

  @override
  String get workspaceRemoveFromRecent => 'شيلها من الأخيرة';

  @override
  String get workspaceManagerTitle => 'مساحات الشغل';

  @override
  String get workspaceRecentWorkspaces => 'مساحات الشغل الأخيرة';

  @override
  String get workspaceActive => 'الحالية';

  @override
  String workspaceLastOpened(String date) {
    return 'آخر فتح: $date';
  }

  @override
  String get workspaceOpen => 'فتح';

  @override
  String get workspaceRemoveTitle => 'تشيل مساحة الشغل؟';

  @override
  String workspaceRemoveBody(String name) {
    return 'كده \"$name\" هتتشال من مساحات الشغل الأخيرة.';
  }

  @override
  String get workspaceRemove => 'إزالة';

  @override
  String get workspaceEmptyTitle => 'لسه مفيش مساحات شغل';

  @override
  String get workspaceEmptyMessage => 'افتح فولدر علشان تعمل أول مساحة شغل ليك';

  @override
  String relativeTodayAt(String time) {
    return 'النهارده $time';
  }

  @override
  String get relativeYesterday => 'امبارح';

  @override
  String relativeDaysAgo(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'من $days يوم',
      many: 'من $days يوم',
      few: 'من $days أيام',
      two: 'من يومين',
      one: 'من يوم',
      zero: 'النهارده',
    );
    return '$_temp0';
  }

  @override
  String get coreEngineerWorkspacesUnavailableTitle => 'مساحات الشغل مش متاحة';

  @override
  String get coreEngineerWorkspacesUnavailableMessage =>
      'مقدرناش نوصل للسيرفر. شغلك مضاعش -- جرّب تاني كمان شوية.';

  @override
  String get coreEngineerWorkspacesDisabledTitle => 'مساحات الشغل مش مفعّلة';

  @override
  String get coreEngineerWorkspacesDisabledMessage =>
      'السيرفر ده مش بيشغّل الـ sandboxes بتاعة المهندس.';

  @override
  String get coreEngineerWorkspacesEmptyTitle => 'مفيش مساحات شغل لسه';

  @override
  String coreEngineerWorkspacesEmptyMessage(int hours) {
    return 'اطلب من المهندس يعمل clone لريبو وهتظهر مساحة شغل هنا. مساحات الشغل بتتمسح بعد $hours ساعة من غير أي نشاط.';
  }

  @override
  String get coreEngineerWorkspacesHeader => 'مساحات شغل المهندس';

  @override
  String coreEngineerWorkspaceSemanticLabel(String repo) {
    return 'مساحة شغل لـ $repo';
  }

  @override
  String coreEngineerWorkspaceBranch(String branch) {
    return 'Branch $branch';
  }

  @override
  String get coreEngineerWorkspaceDeleteTitle => 'عايز تمسح مساحة الشغل دي؟';

  @override
  String get coreEngineerWorkspaceKeep => 'سيبها';

  @override
  String coreEngineerWorkspaceDeleteBody(String repo) {
    return 'نسخة $repo وأي تغييرات مش متعملها Commit فيها هتتمسح. أي حاجة اتعملها Push قبل كده مش هتتأثر.';
  }

  @override
  String get coreEngineerWorkspaceDeleted => 'مساحة الشغل اتمسحت.';

  @override
  String get coreEngineerWorkspaceDeleteFailed =>
      'مقدرناش نمسح مساحة الشغل دي.';

  @override
  String get coreEngineerWorkspaceExpiryOverdue => 'هتتمسح دلوقتي';

  @override
  String get coreEngineerWorkspaceExpiryUnderHour =>
      'هتتمسح في أقل من ساعة لو ما اتستخدمتش';

  @override
  String coreEngineerWorkspaceExpiryHours(int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      hours,
      locale: localeName,
      other: 'هتتمسح خلال $hours ساعة لو ما اتستخدمتش',
      many: 'هتتمسح خلال $hours ساعة لو ما اتستخدمتش',
      few: 'هتتمسح خلال $hours ساعات لو ما اتستخدمتش',
      two: 'هتتمسح خلال ساعتين لو ما اتستخدمتش',
      one: 'هتتمسح خلال ساعة لو ما اتستخدمتش',
    );
    return '$_temp0';
  }

  @override
  String coreEngineerWorkspaceExpiryDays(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'هتتمسح خلال $days يوم لو ما اتستخدمتش',
      many: 'هتتمسح خلال $days يوم لو ما اتستخدمتش',
      few: 'هتتمسح خلال $days أيام لو ما اتستخدمتش',
      two: 'هتتمسح خلال يومين لو ما اتستخدمتش',
      one: 'هتتمسح خلال يوم لو ما اتستخدمتش',
    );
    return '$_temp0';
  }

  @override
  String get coreEngineerWorkspaceRunning => 'شغّالة';

  @override
  String get coreEngineerWorkspaceIdle => 'واقفة';

  @override
  String get voiceClientNothingToRead => 'مفيش حاجة تتقري في الرد ده.';

  @override
  String get voiceClientSpeechFailed => 'مقدرناش نحوّل الرد ده لصوت.';

  @override
  String get voiceClientUnreachable =>
      'مقدرناش نوصل لـ AURA علشان نطلّع الصوت.';

  @override
  String get voiceClientSignInAgain => 'سجّل الدخول تاني علشان تكمّل.';

  @override
  String get voiceClientSpeakNotAvailable =>
      'تشغيل الصوت مش متاح على السيرفر ده.';

  @override
  String get voiceClientReplyTooLong => 'الرد ده طويل أوي إنه يتقري بصوت عالي.';

  @override
  String get voiceClientRateLimited =>
      'طلبات صوت كتير أوي. جرّب تاني كمان شوية.';

  @override
  String get voiceClientNoSpeechEngine => 'السيرفر ده مفيهوش محرك صوت متظبط.';

  @override
  String get voiceSocketSessionExpired =>
      'الصوت المباشر وقف علشان تسجيل الدخول محتاج يتجدد. ابدأه تاني.';

  @override
  String get voiceSocketDisconnected => 'الصوت المباشر اتقطع. ابدأه تاني.';

  @override
  String get coreBackendEnvironmentProduction => 'Production';

  @override
  String get coreBackendEnvironmentDevelopment => 'Development';

  @override
  String get coreDesktopSignInBrowserFailed => 'مقدرناش نفتح المتصفح.';

  @override
  String get coreDesktopSignInTimedOut =>
      'الوقت خلص واحنا مستنيين تسجيل الدخول من المتصفح يخلص.';

  @override
  String coreDesktopSignInPageCancelled(String error) {
    return 'تسجيل الدخول اتلغى ($error).';
  }

  @override
  String coreDesktopSignInGoogleError(String error) {
    return 'Google رجّع مشكلة: $error';
  }

  @override
  String get coreDesktopSignInPageInvalidResponse =>
      'تسجيل الدخول فشل: الرد مش سليم.';

  @override
  String get coreDesktopSignInInvalidRedirect =>
      'الـ authorization code ناقص أو الـ state مش مطابق (ممكن يكون CSRF).';

  @override
  String get coreDesktopSignInPageSuccess =>
      'سجّلت الدخول -- تقدر تقفل التاب ده.';

  @override
  String get coreDesktopSignInServerUnreachable =>
      'مقدرناش نوصل لسيرفر AURA علشان نكمّل تسجيل الدخول. اتأكد من الاتصال وجرّب تاني.';

  @override
  String get coreDesktopSignInServerInsecure =>
      'مقدرناش نعمل اتصال آمن بسيرفر AURA علشان نكمّل تسجيل الدخول.';

  @override
  String get coreDesktopSignInServerBadAnswer =>
      'سيرفر AURA مردّش صح واحنا بنكمّل تسجيل الدخول. جرّب تاني.';

  @override
  String get coreDesktopSignInServerTimedOut =>
      'سيرفر AURA أخد وقت طويل أوي في تسجيل الدخول. جرّب تاني.';

  @override
  String coreDesktopSignInServerFailed(int status) {
    return 'سيرفر AURA مقدرش يكمّل تسجيل الدخول (HTTP $status).';
  }

  @override
  String get coreDesktopSignInNoIdentityToken =>
      'سيرفر AURA مرجّعش identity token.';

  @override
  String get coreDesktopSignInPageSignedIn => 'سجّلت الدخول';

  @override
  String get coreDesktopSignInPageFailed => 'تسجيل الدخول فشل';

  @override
  String get failureFeatureUnavailableTitle => 'ده محتاج ميزة لسه مش متاحة';

  @override
  String get failureFeatureUnavailableMessage =>
      'AURA يقدر يجاوب على الأسئلة العادية دلوقتي. الإجابات اللي بتستخدم الذاكرة أو المستندات أو الأدوات أو الصور جاية قريب.';

  @override
  String get failureSignInRefusedTitle => 'AURA مقبلش تسجيل الدخول ده';

  @override
  String get failureSignInRefusedMessage =>
      'السيرفر رفض الحساب ده، فمتسجّلتش. جرّب حساب تاني، أو اطلب من اللي مشغّل سيرفر AURA ده يراجع الحساب ده.';

  @override
  String get failureDesktopPlanRequiredTitle =>
      'تطبيق الكمبيوتر محتاج باقة Pro أو Team';

  @override
  String get failureDesktopPlanRequiredMessage =>
      'الـEngineer على الكمبيوتر بتاعك جزء من باقتي Pro وTeam. رقّي باقتك، وبعدين سجّل دخول تاني.';

  @override
  String get failureSignInIncompleteTitle => 'مقدرناش نكمّل تسجيل الدخول';

  @override
  String get failureUnclassifiedMessage =>
      'AURA قابل مشكلة مش عارف يحدد نوعها. شغلك ماتأثرش.';

  @override
  String get failureUnreachableTitle => 'مقدرناش نوصل لـ AURA';

  @override
  String get failureUnreachableMessage =>
      'محدش ردّ — ممكن يكون الاتصال عندك أو السيرفر. أي حاجة حفظتها قبل كده موجودة بأمان على الجهاز ده.';

  @override
  String get failureInferenceUnavailableTitle =>
      'AURA وصل للسيرفر، بس الموديل مش بيرد';

  @override
  String get failureInferenceUnavailableMessage =>
      'الـ Control Plane شغّال، بس الـ inference لأ. مساحة الشغل والمحادثات بتاعتك زي ما هي.';

  @override
  String get failureBusyTitle => 'AURA مشغول';

  @override
  String get failureBusyMessage =>
      'في حاجات كتير شغّالة في نفس الوقت. استنى لحظة وغالبًا هتتحل.';

  @override
  String get failureRateLimitedTitle => 'طلبات كتير أوي';

  @override
  String get failureRateLimitedMessage =>
      'وصلت للحد الأقصى للطلبات. جرّب تاني كمان شوية.';

  @override
  String get failureTurnInFlightTitle => 'AURA لسه شغّال على طلبك اللي فات';

  @override
  String get failureTurnInFlightMessage =>
      'طلب واحد بس بيشتغل في المرة. استنى لحد ما يخلص، أو وقّفه الأول.';

  @override
  String get failureAuthRequiredTitle => 'سجّل الدخول تاني';

  @override
  String get failureAuthRequiredMessage =>
      'الجلسة بتاعتك خلصت. لما تسجّل الدخول تاني هتكمّل من نفس المكان اللي وقفت عنده.';

  @override
  String get failureForbiddenTitle => 'مش مسموح';

  @override
  String get failureForbiddenMessage =>
      'حسابك ماعندوش صلاحية للحاجة دي. وإنك تجرّب تاني مش هيغيّر ده.';

  @override
  String get failureBudgetTitle => 'الميزانية خلصت';

  @override
  String get failureBudgetMessage => 'الطلب ده هيعدّي حد الصرف المتظبط.';

  @override
  String get failureBlockedTitle => 'AURA رفض الطلب ده';

  @override
  String get failureBlockedMessage =>
      'اترفض لأسباب تخص الأمان. لو بعت نفس الحاجة تاني هتترفض بنفس الطريقة — إنك تعيد الصياغة هو اللي هيغيّر النتيجة.';

  @override
  String get failureIndexingTitle => 'لسه بيعمل فهرسة';

  @override
  String get failureIndexingMessage =>
      'AURA بيبني فهرس البحث للمحتوى ده. هيشتغل أول ما يخلص.';

  @override
  String get failureDegradedTitle => 'AURA شغّال بأداء أقل';

  @override
  String get failureDegradedMessage =>
      'جزء من النظام مردّش في الوقت المطلوب. بياناتك ماتأثرتش.';

  @override
  String get failureServerErrorTitle => 'AURA حصلت عنده مشكلة';

  @override
  String get failureServerErrorMessage =>
      'السيرفر فشل إنه يكمّل ده. بياناتك ماتأثرتش.';

  @override
  String get failureUnknownMessage =>
      'AURA مقدرش يكمّل الطلب ده. شغلك ماتأثرش.';

  @override
  String failureRateLimitedWaitSeconds(int seconds) {
    String _temp0 = intl.Intl.pluralLogic(
      seconds,
      locale: localeName,
      other: '$seconds ثانية',
      many: '$seconds ثانية',
      few: '$seconds ثواني',
      two: 'ثانيتين',
      one: 'ثانية',
    );
    return 'وصلت للحد الأقصى للطلبات. جرّب تاني بعد $_temp0.';
  }

  @override
  String failureRateLimitedWaitMinutes(int minutes) {
    String _temp0 = intl.Intl.pluralLogic(
      minutes,
      locale: localeName,
      other: '$minutes دقيقة',
      many: '$minutes دقيقة',
      few: '$minutes دقايق',
      two: 'دقيقتين',
      one: 'دقيقة',
    );
    return 'وصلت للحد الأقصى للطلبات. جرّب تاني بعد حوالي $_temp0.';
  }

  @override
  String get coreApiErrorUnreachable => 'مقدرناش نوصل لـ AURA.';

  @override
  String coreApiErrorUnreachableCause(String cause) {
    return 'مقدرناش نوصل لـ AURA: $cause';
  }

  @override
  String get coreApiErrorBlocked => 'AURA وقّف الطلب ده.';

  @override
  String get coreApiErrorSignInAgain => 'سجّل الدخول تاني علشان تكمّل.';

  @override
  String get coreApiErrorForbidden => 'ماعندكش صلاحية تعمل ده.';

  @override
  String get coreApiErrorRateLimited => 'طلبات كتير أوي. جرّب تاني كمان شوية.';

  @override
  String get coreApiErrorStartingUp => 'AURA لسه بيقوم. جرّب تاني كمان لحظة.';

  @override
  String coreApiErrorRequestFailed(int status) {
    return 'الطلب فشل ($status).';
  }

  @override
  String get coreSyncSynced => 'اتعمل Sync';

  @override
  String get coreSyncSyncing => 'جاري الـ Sync';

  @override
  String get coreSyncOffline => 'مفيش اتصال';

  @override
  String get coreSyncFailed => 'الـ Sync فشل';

  @override
  String coreSyncPendingRefused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count تغيير ما اتعملهاش Sync',
      many: '$count تغيير ما اتعملهاش Sync',
      few: '$count تغييرات ما اتعملهاش Sync',
      two: 'تغييرين ما اتعملهمش Sync',
      one: 'تغيير واحد ما اتعملوش Sync',
    );
    return '$_temp0';
  }

  @override
  String coreSyncStatusSemantic(String label) {
    return 'حالة الـ Sync: $label';
  }

  @override
  String coreSyncParkedBanner(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'في $count تغيير موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      many: 'في $count تغيير موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      few: 'في $count تغييرات موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      two: 'في تغييرين موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      one: 'في تغيير واحد موصلش للسيرفر. هو محفوظ على الجهاز ده.',
    );
    return '$_temp0';
  }

  @override
  String coreSyncParkedBannerSemantic(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'في $count تغيير موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      many: 'في $count تغيير موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      few: 'في $count تغييرات موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      two: 'في تغييرين موصلوش للسيرفر. هما محفوظين على الجهاز ده.',
      one: 'في تغيير واحد موصلش للسيرفر. هو محفوظ على الجهاز ده.',
    );
    return '$_temp0';
  }

  @override
  String get coreHostdNotRunning => 'الوصول للملفات مقفول.';

  @override
  String get coreHostdNotRunningTerminal =>
      'الوصول للملفات مش شغّال. شغّله من لوحة الوصول للملفات وبعدين دوس إعادة تشغيل.';

  @override
  String coreHostdUnreachable(String error) {
    return 'مقدرناش نوصل لبرنامج الوصول للملفات: $error';
  }

  @override
  String get coreHostdOutOfDate =>
      'برنامج الوصول للملفات مش فاهم الطلب ده، ممكن يكون قديم. حدّث AURA، وبعدين وقّف الوصول للملفات وشغّله.';

  @override
  String get coreHostdNotRunningStartIt =>
      'الوصول للملفات مقفول. شغّله وجرّب تاني.';

  @override
  String get coreHostdNotOnWeb =>
      'الـ Host Daemon بتاع المهندس مش متاح على الويب.';

  @override
  String get coreHostdRejectedArguments =>
      'aura_hostd رفض الـ arguments بتاعته (exit 64) -- راجع الملف التنفيذي المتظبط';

  @override
  String coreHostdCrashedRepeatedly(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'الوصول للملفات وقع $count مرة ورا بعض؛ شوف الـ log اللي فوق',
      many: 'الوصول للملفات وقع $count مرة ورا بعض؛ شوف الـ log اللي فوق',
      few: 'الوصول للملفات وقع $count مرات ورا بعض؛ شوف الـ log اللي فوق',
      two: 'الوصول للملفات وقع مرتين ورا بعض؛ شوف الـ log اللي فوق',
      one: 'الوصول للملفات وقع مرة؛ شوف الـ log اللي فوق',
    );
    return '$_temp0';
  }

  @override
  String coreHostdRestartFailed(String error) {
    return 'مقدرناش نعيد تشغيل الوصول للملفات: $error';
  }

  @override
  String coreCommandItemUnavailable(String title, String reason) {
    return '$title، مش متاح: $reason';
  }

  @override
  String chatActionCreateTask(String title) {
    return 'إنشاء مهمة: $title';
  }

  @override
  String chatActionScheduleEvent(String title) {
    return 'تحديد ميعاد: $title';
  }

  @override
  String chatActionLogExpense(String amount) {
    return 'تسجيل مصروف: \$$amount';
  }

  @override
  String chatActionLogIncome(String amount) {
    return 'تسجيل دخل: \$$amount';
  }

  @override
  String get chatActionLogHealth => 'تسجيل الصحة';

  @override
  String chatActionUnknownNamed(String type) {
    return 'إجراء مش معروف: $type';
  }

  @override
  String get chatActionUnknown => 'إجراء مش معروف';

  @override
  String get chatSpeechGenerateFailed => 'معرفناش نطلّع صوت للرد ده.';

  @override
  String get chatSpeechPlayFailed => 'معرفناش نشغّل الصوت.';

  @override
  String get chatDefaultImageQuestion => 'إيه اللي في الصورة دي؟';

  @override
  String get chatEngineUnreachable => 'AURA (مفيش اتصال)';

  @override
  String get chatEngineServer => 'سيرفر AURA';

  @override
  String chatCreateBranchOnRepo(String repo) {
    return 'إنشاء Branch في $repo';
  }

  @override
  String get chatCreateBranch => 'إنشاء Branch';

  @override
  String get chatConfirmActions => 'تأكيد الإجراءات';

  @override
  String get chatConfirmAction => 'تأكيد الإجراء';

  @override
  String get chatConfirmSelected => 'تأكيد المختار';

  @override
  String get chatConfirmSwitchBranch => 'التحويل لـ Branch';

  @override
  String get chatConfirmOpenDraftPr => 'فتح Draft Pull Request';

  @override
  String chatConfirmCommitFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'لـ $count ملف',
      many: 'لـ $count ملف',
      few: 'لـ $count ملفات',
      two: 'لملفين',
      one: 'لملف واحد',
      zero: 'لـ 0 ملفات',
    );
    return 'Commit $_temp0';
  }

  @override
  String chatConfirmCommitFilesToBranch(int count, String branch) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'لـ $count ملف',
      many: 'لـ $count ملف',
      few: 'لـ $count ملفات',
      two: 'لملفين',
      one: 'لملف واحد',
      zero: 'لـ 0 ملفات',
    );
    return 'Commit $_temp0 على $branch';
  }

  @override
  String get chatConfirmWriteFile => 'كتابة ملف';

  @override
  String chatConfirmWriteFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف',
      many: '$count ملفًا',
      few: '$count ملفات',
      two: 'ملفين',
      one: 'ملف واحد',
      zero: '0 ملفات',
    );
    return 'تغيير $_temp0';
  }

  @override
  String chatConfirmEditFile(String path) {
    return 'تعديل $path';
  }

  @override
  String get chatConfirmEditFileUnnamed => 'تعديل ملف';

  @override
  String get chatConfirmRunCommand => 'تشغيل أمر';

  @override
  String get chatConfirmCommitSandbox => 'Commit لتغييرات الـ Sandbox';

  @override
  String get chatTurnQuarantined =>
      'AURA اعتبر المحتوى اللي قراه مش موثوق، فمفيش حاجة ليها تأثير هتشتغل من غير تأكيدك.';

  @override
  String get chatTurnInterrupted => 'اتقطع — الرد ده مش كامل.';

  @override
  String get chatTurnRedacted => 'الرد ده اتعدّل بفحص أمان.';

  @override
  String chatTurnLowConfidence(int percent) {
    return 'ثقة قليلة ($percent%).';
  }

  @override
  String get chatTurnReducedMode => 'AURA اشتغل في الدور ده بوضع محدود.';

  @override
  String get chatTurnNoActionTaken =>
      'مفيش أي إجراء اتنفّذ — متعملش ولا اتغيّر ولا اتبعت حاجة.';

  @override
  String get chatTurnToolsUnavailable =>
      'AURA مقدرش يستخدم أدواته في الدور ده، فمفيش حاجة اتعملت.';

  @override
  String get chatTurnToolFailed =>
      'أداة من اللي AURA استخدمها فشلت في الدور ده.';

  @override
  String get chatTurnEmptyReply => 'النموذج مرجّعش أي رد في الدور ده.';

  @override
  String get chatTurnToolOutputTrimmed =>
      'نتيجة أداة كانت طويلة أوي ومتستخدمتش كلها.';

  @override
  String get chatTurnKnowledgeUnavailable =>
      'بحث المعرفة بيتحدّث دلوقتي، فالإجابة دي مش بتستخدم مستنداتك ولا المكتبة المشتركة.';

  @override
  String get chatServerApprovalsTitle => 'مستني موافقتك';

  @override
  String chatServerApprovalsBody(String tools) {
    return 'AURA وقف قبل ما يشغّل $tools في المحادثة دي، على جهاز تاني أو قبل ما الجهاز ده يتجهّز. وافق علشان يشتغل زي ما اتقترح.';
  }

  @override
  String get chatServerApprovalsApprove => 'وافق وشغّل';

  @override
  String get chatServerApprovalsReject => 'ارفض';

  @override
  String get chatServerApprovalsNotSent =>
      'الموافقة ما اتبعتتش. استنى لحد ما الرد الحالي يخلص أو اتأكد إنك متصل، وبعدين جرب تاني.';

  @override
  String get chatTurnPrivateContextSkipped =>
      'الإجابة دي مستخدمتش مستنداتك ولا ذكرياتك: السيرفر ده لسه مش بيقدر يبعتهم للنموذج بتاعه.';

  @override
  String get chatTurnBackupWithoutPrivateContext =>
      'نموذج احتياطي كتب الإجابة دي من غير مستنداتك ولا ذكرياتك.';

  @override
  String chatMoreLines(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count سطر كمان',
      many: '$count سطر كمان',
      few: '$count سطور كمان',
      two: 'سطرين كمان',
      one: 'سطر كمان',
      zero: 'مفيش سطور تانية',
    );
    return '… $_temp0';
  }

  @override
  String chatImageReadFailed(String name) {
    return 'معرفناش نقرا $name.';
  }

  @override
  String chatImageTooMany(int max) {
    return 'تقدر ترفق لحد $max صور في الرسالة الواحدة.';
  }

  @override
  String chatImageTooLarge(String name, String mb) {
    return '$name أكبر من $mb MB.';
  }

  @override
  String chatImagesAttached(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count صورة مرفقة',
      many: '$count صورة مرفقة',
      few: '$count صور مرفقة',
      two: 'صورتين مرفقين',
      one: 'صورة واحدة مرفقة',
      zero: 'مفيش صور مرفقة',
    );
    return '$_temp0';
  }

  @override
  String chatActionCreateTaskDetail(
    String title,
    String priority,
    String category,
  ) {
    return 'إنشاء مهمة: $title (أولوية $priority، $category)';
  }

  @override
  String chatActionScheduleEventAt(String title, String start) {
    return 'تحديد ميعاد: $title في $start';
  }

  @override
  String chatActionLogExpenseFor(String amount, String category) {
    return 'تسجيل مصروف: \$$amount على $category';
  }

  @override
  String chatActionLogIncomeFor(String amount, String category) {
    return 'تسجيل دخل: \$$amount من $category';
  }

  @override
  String chatHealthWater(String ml) {
    return '${ml}ml مية';
  }

  @override
  String chatHealthSleep(String minutes) {
    return '$minutes دقيقة نوم';
  }

  @override
  String chatHealthExercise(String minutes) {
    return '$minutes دقيقة تمرين';
  }

  @override
  String chatActionLogHealthDetail(String metrics) {
    return 'تسجيل الصحة: $metrics';
  }

  @override
  String get chatListSeparator => '، ';

  @override
  String get chatStepFallback => 'خطوة';

  @override
  String get chatStepWaitingForOk => 'مستنية موافقتك';

  @override
  String get chatStepApprovedBelow => 'اتوافق عليها، والنتيجة تحت';

  @override
  String chatStepBlocked(String detail) {
    return 'متوقفة: $detail';
  }

  @override
  String get chatLoopStuck => 'AURA وقف لأنه كان بيكرر نفس الخطوات.';

  @override
  String chatLoopCritic(int count) {
    return 'المراجعة الذاتية لاحظت $count ملاحظة أثناء التشغيل.';
  }

  @override
  String chatLoopContextPressure(int percent) {
    return 'المحادثة ملت $percent% من سياق النموذج.';
  }

  @override
  String get chatLoopPauseTimeout => 'خطوة متوقفة انتهت مهلتها وهي مستنياك.';

  @override
  String get chatLoopRedirected => 'التشغيل ده اتغيّر مساره بتعليماتك الجديدة.';

  @override
  String get approvalsTitle => 'الموافقات';

  @override
  String get approvalsTileSubtitle => 'اللي AURA طلب يعمله، واللي قررته';

  @override
  String get approvalsEmpty => 'مفيش حاجة هنا لسه.';

  @override
  String get approvalsFilterAll => 'الكل';

  @override
  String get approvalsLoadMore => 'حمّل المزيد';

  @override
  String get approvalsUnknownTool => 'إجراء';

  @override
  String get approvalsStatusPending => 'مستني قرارك';

  @override
  String get approvalsStatusApproved => 'اتوافق عليه';

  @override
  String get approvalsStatusRejected => 'اترفض';

  @override
  String get approvalsStatusSuperseded => 'اتحل محله طلب أحدث';

  @override
  String get approvalsStatusExpired => 'انتهت مهلته';

  @override
  String get approvalsStatusUnknown => 'غير معروف';

  @override
  String get chatCapabilityEngineer => 'صلاحية المهندس';

  @override
  String get chatCapabilityAdditional => 'صلاحية إضافية';

  @override
  String chatPersonaRequires(String capability) {
    return 'محتاج $capability -- مش متاحة على الحساب ده';
  }

  @override
  String chatPersonaSwitchToUse(String workspace) {
    return 'موجود في $workspace -- دوس عشان تنقل لها وتستخدم الـEngineer';
  }

  @override
  String get chatWithheldNotice => 'الرد ده اتحجب بفحص أمان.';

  @override
  String get chatBlockedNotice => 'AURA مردّش على الطلب ده: فحص أمان وقّفه.';

  @override
  String get engineerUnservableTitle =>
      'المهندس لسه مش هيقدر يشتغل على السيرفر ده';

  @override
  String get engineerUnavailableTitle => 'المهندس مش متاح لحسابك';

  @override
  String get engineerUnavailableMessage =>
      'دورك أو خطة مساحة العمل بتاعتك مش شاملة المهندس. اسأل صاحب مساحة العمل أو المسؤول لو محتاجه.';

  @override
  String get engineerUnavailableNotice =>
      'مقدرش أقرا الريبو بتاعك لسه، لأن مفيش موديل على السيرفر ده مسموح له يشوف الكود الخاص. صاحب السيرفر يقدر يسمح لموديل من إعدادات الموديلات، وساعتها هتشتغل.';

  @override
  String get chatPrivateContentUnavailableNotice =>
      'مقدرش أستخدم مستنداتك ولا ذكرياتك ولا الأدوات لسه، لأن مفيش موديل على السيرفر ده مسموح له يشوف المحتوى الخاص. صاحب السيرفر يقدر يسمح لموديل. وتقدر تسأل برضه والمعرفة والذاكرة والأدوات مقفولين.';

  @override
  String get chatFeatureUnavailableNotice =>
      'ده محتاج ميزة لسه مش متاحة. AURA يقدر يرد على الأسئلة العادية دلوقتي. الردود اللي بتستخدم الذاكرة أو المستندات أو الأدوات أو الصور جاية قريب.';

  @override
  String get chatPersonaOrchestrator => 'المنسّق';

  @override
  String get chatPersonaTaskPlanner => 'مخطط المهام';

  @override
  String get chatPersonaFinanceAdvisor => 'المستشار المالي';

  @override
  String get chatPersonaHealthCompanion => 'رفيق الصحة';

  @override
  String get chatPersonaResearchAgent => 'وكيل البحث';

  @override
  String get chatPersonaCodingAgent => 'وكيل البرمجة';

  @override
  String get chatPersonaDecisionAgent => 'وكيل القرارات';

  @override
  String get chatPersonaEngineer => 'المهندس';

  @override
  String chatHeaderStatus(String model, String status, String latency) {
    return 'نشط • $model ($status) • ${latency}ms';
  }

  @override
  String get memoryFilterAll => 'الكل';

  @override
  String get memoryEmptyTitle => 'مفيش ذكريات لسه';

  @override
  String get memoryEmptyMessage =>
      'احفظ معلومة ومعاها نوعها علشان Copilot يقدر يستخدمها بعدين.';

  @override
  String get memoryForgotten => 'الذكرى اتمسحت';

  @override
  String get memoryForgottenLocally =>
      'اتمسحت من الجهاز ده. AURA هيكمّل مسحها من السيرفر أول ما يقدر يوصله.';

  @override
  String memoryForgetFailed(String reason) {
    return 'معرفناش نمسح الذكرى دي. $reason';
  }

  @override
  String get memoryAddTitle => 'افتكر ده';

  @override
  String get memoryFactLabel => 'المعلومة';

  @override
  String get memorySubjectLabel => 'الموضوع (اختياري)';

  @override
  String get memoryKindField => 'النوع';

  @override
  String get memoryKindWorking => 'مؤقتة';

  @override
  String get memoryKindEpisodic => 'أحداث';

  @override
  String get memoryKindSemantic => 'معلومات';

  @override
  String get memoryKindEntity => 'كيانات';

  @override
  String get memoryKindProcedural => 'طرق وخطوات';

  @override
  String get memoryKindReflection => 'تأملات';

  @override
  String get projectsWelcomeBack => 'أهلاً بيك تاني،';

  @override
  String get projectsDefaultUserName => 'مستخدم AURA';

  @override
  String get projectsTitle => 'المشاريع';

  @override
  String get projectsSubtitle => 'نظّم شغلك في مشاريع';

  @override
  String get projectsNew => 'مشروع جديد';

  @override
  String get projectsEmptyTitle => 'مفيش مشاريع لسه';

  @override
  String get projectsEmptyMessage => 'اعمل أول مشروع ليك علشان تبدأ';

  @override
  String get projectsCreateTitle => 'إنشاء مشروع';

  @override
  String get projectsTitleField => 'العنوان *';

  @override
  String get projectsDescriptionField => 'الوصف';

  @override
  String get projectsStatusField => 'الحالة';

  @override
  String get projectsSetTargetDate => 'حدد تاريخ مستهدف (اختياري)';

  @override
  String projectsTarget(String date) {
    return 'المستهدف: $date';
  }

  @override
  String get projectsCreate => 'إنشاء';

  @override
  String projectsDue(String date) {
    return 'التسليم: $date';
  }

  @override
  String get projectsStatusActive => 'نشط';

  @override
  String get projectsStatusCompleted => 'خلصان';

  @override
  String get projectsStatusArchived => 'متأرشف';

  @override
  String get projectsStatusOnHold => 'متوقف مؤقتاً';

  @override
  String get analyticsTitle => 'لوحة تحليلات النظام';

  @override
  String get analyticsEmptyTitle => 'لسه مفيش قياسات اتجمعت';

  @override
  String get analyticsEmptyMessage => 'القياسات هتظهر أول ما تبعت رسايل.';

  @override
  String get analyticsTotalRequests => 'إجمالي الطلبات';

  @override
  String get analyticsAvgLatency => 'متوسط زمن الاستجابة';

  @override
  String get analyticsFailovers => 'التحويلات الاحتياطية';

  @override
  String get analyticsErrorsLogged => 'المشاكل المسجّلة';

  @override
  String get analyticsLatencyHistory => 'سجل زمن الاستجابة (آخر 10 طلبات)';

  @override
  String get analyticsInsufficientData => 'البيانات مش كفاية';

  @override
  String get analyticsInferencePaths => 'توزيع مسارات الاستدلال';

  @override
  String get analyticsNoInferenceData => 'مفيش بيانات استدلال';

  @override
  String get analyticsFailoverStats => 'إحصائيات التحويل الاحتياطي للـ API';

  @override
  String get analyticsNoFailoverEvents => 'مفيش تحويلات احتياطية';

  @override
  String analyticsSuccessCount(int count) {
    return 'نجاح ($count)';
  }

  @override
  String analyticsFailoversCount(int count) {
    return 'تحويلات احتياطية ($count)';
  }

  @override
  String get analyticsLatestLogs => 'أحدث سجلات القياس';

  @override
  String get lifeHubFilterAll => 'الكل';

  @override
  String get lifeHubFilterTasks => 'المهام';

  @override
  String get lifeHubFilterCalendar => 'التقويم';

  @override
  String get lifeHubFilterFinance => 'الماليات';

  @override
  String get lifeHubFilterHealth => 'الصحة';

  @override
  String get lifeHubFilterProjects => 'المشاريع';

  @override
  String get lifeHubFilterGoals => 'الأهداف';

  @override
  String get lifeHubAgendaEmptyTitle => 'مفيش حاجة على اللوحة';

  @override
  String get lifeHubAgendaEmptyMessage =>
      'ضيف مهمة أو ميعاد أو تسجيل علشان تشوف الأسبوع ده كله في مكان واحد.';

  @override
  String get lifeHubHealthLogTitle => 'سجل الصحة النهارده';

  @override
  String lifeHubHealthLogWater(int ml) {
    return '$ml ml مية';
  }

  @override
  String get lifeHubNoUpcomingEvents => 'مفيش مواعيد جاية';

  @override
  String get lifeHubProjectsEmptyMessage => 'اعمل مشروع علشان تنظّم شغلك.';

  @override
  String get lifeHubGoalsEmptyTitle => 'مفيش أهداف لسه';

  @override
  String get lifeHubGoalsEmptyMessage => 'اعمل هدف علشان تتابع طموحاتك.';

  @override
  String lifeHubGoalProgress(int percent) {
    return '$percent% خلصان';
  }

  @override
  String get voiceLiveTranscript => 'النص المكتوب';

  @override
  String get voiceLiveInterrupt => 'مقاطعة';

  @override
  String get voiceLiveEndShort => 'إنهاء';

  @override
  String get voiceLiveUnsupported => 'الصوت المباشر متاح على Android و iOS بس';

  @override
  String get voiceLiveAudioUnavailable =>
      'الصوت مش متاح على الجهاز ده، الردود هتظهر كتابة بس';

  @override
  String get homeAskAuraLabel => 'اسأل AURA أي حاجة';

  @override
  String get homeSendToAura => 'ابعت لـ AURA';

  @override
  String get homeInsightsLoadFailed => 'معرفناش نحمّل الملاحظات';

  @override
  String get homeInsightsLoadFailedMessage =>
      'اسحب لتحت علشان تحدّث لما النت يرجع.';

  @override
  String get homeRefreshInsights => 'حدّث الملاحظات';

  @override
  String get homeDismissInsight => 'تجاهل الملاحظة';

  @override
  String homeDueTask(String title) {
    return 'مهمة: $title';
  }

  @override
  String homeDueEvent(String title) {
    return 'ميعاد: $title';
  }

  @override
  String homeDueOverdue(String item) {
    return '$item، متأخر';
  }

  @override
  String get notificationsFailoverTitle => 'تحويل احتياطي في السيرفر';

  @override
  String notificationsFailoverMessage(String model) {
    return 'AURA مقدرش يكمّل الطلب على $model وسجّل تحويل احتياطي.';
  }

  @override
  String get notificationsRequestFailedTitle => 'الطلب فشل';

  @override
  String notificationsRequestFailedMessage(String model) {
    return 'طلب AI فشل على $model.';
  }

  @override
  String get notificationsEmptyTitle => 'مفيش حاجة جديدة';

  @override
  String get notificationsEmptyMessage =>
      'هتلاقي هنا التحويلات الاحتياطية ومشاكل الطلبات.';

  @override
  String get notificationsLoadFailed => 'معرفناش نحمّل الإشعارات';

  @override
  String get feedbackEmptyTitle => 'مفيش تصحيحات لسه';

  @override
  String get feedbackEmptyMessage =>
      'قيّم رد من Copilot علشان تساعد AURA يتعلم إنت بتفضّل إيه.';

  @override
  String feedbackRated(int rating, String date) {
    return 'التقييم $rating/5 · $date';
  }

  @override
  String modelsLastResponse(String ms) {
    return 'آخر رد خد $ms ms';
  }

  @override
  String get modelsNoRequestsYet => 'مفيش طلبات لسه في الجلسة دي';

  @override
  String get modelsCheckAgain => 'افحص تاني';

  @override
  String get modelsServerNote =>
      'الطلبات بتتعالج على سيرفرات AURA. مفيش حاجة تنزّلها أو تظبطها على الجهاز ده.';

  @override
  String get paletteOpenDesktopIde => 'فتح الـ Desktop IDE';

  @override
  String get paletteSearchHint => 'دوّر في AURA أو روح لشاشة…';

  @override
  String get paletteGoTo => 'روح لـ';

  @override
  String get paletteNoMatches => 'مفيش نتايج';

  @override
  String get hostdCodeCommandHardDenied =>
      'الأمر ده ممنوع في أي مساحة شغل لأنه ممكن يعمل ضرر كبير.';

  @override
  String get hostdCodeDestructivePathOutsideWorkspace =>
      'الأمر ده بيمسح أو بيغيّر ملفات برّه مساحة الشغل، علشان كده اترفض حتى لو مساحة الشغل موثوقة.';

  @override
  String get hostdCodeDestructiveAfterLeavingWorkspace =>
      'الأمر ده بيخرج من فولدر مساحة الشغل وبعدين بيمسح أو بيغيّر ملفات، علشان كده اترفض حتى لو مساحة الشغل موثوقة.';

  @override
  String get hostdCodeUntrustedShellSyntax =>
      'مساحة الشغل اللي مش موثوقة بتشغّل أمر واحد بسيط للقراية بس: من غير ربط أوامر (&&، ;، |) ولا redirection ولا substitution.';

  @override
  String get hostdCodeCommandNeedsApproval =>
      'مساحة الشغل دي مش موثوقة، علشان كده الأمر ده مستني موافقتك.';

  @override
  String get hostdCodeCommandNotAllowlisted =>
      'مساحة الشغل دي مش موثوقة والأمر ده مش أمر قراية بس. خلّي مساحة الشغل موثوقة، أو افتح الـ Desktop IDE علشان توافق عليه.';

  @override
  String get hostdCodeWriteNeedsApproval =>
      'مساحة الشغل دي مش موثوقة، علشان كده تعديل الملف ده مستني موافقتك.';

  @override
  String get hostdCodeProtectedGitHooks =>
      'الكتابة جوّه .git/hooks ممنوعة دايمًا: الـ hook برنامج Git بيشغّله مع أول Commit أو Checkout أو Push.';

  @override
  String get hostdCodeProtectedGitConfig =>
      'الكتابة في .git/config ممنوعة دايمًا: ممكن تخلّي Git يشغّل برنامج تاني.';

  @override
  String get hostdCodeRootNotADirectory =>
      'الفولدر ده مش موجود، أو مش فولدر أصلًا.';

  @override
  String get hostdCodeRootIsFilesystemRoot =>
      'مينفعش درايف كامل يبقى مساحة شغل. اختار فولدر مشروع جوّاه.';

  @override
  String get hostdCodeRootDenylisted =>
      'فولدر السيستم ده مينفعش يبقى مساحة شغل خالص. اختار فولدر مشروع جوّاه.';

  @override
  String get hostdCodeOutsideWorkspace =>
      'المسار ده برّه مساحة الشغل. ضيفه كمساحة شغل لوحده علشان تستخدمه.';

  @override
  String get hostdCodeUnauthorized =>
      'الوصول للملفات رفض الطلب علشان المفتاح مش مطابق. وقّفه وشغّله تاني وجرّب من جديد.';

  @override
  String hostdCodeInternalError(String detail) {
    return 'الوصول للملفات حصلت عنده مشكلة: $detail';
  }

  @override
  String get hostdCodeMissingParameter =>
      'الطلب اللي راح لبرنامج الوصول للملفات كان ناقصه حاجة. حدّث التطبيق وجرّب تاني.';

  @override
  String get hostdCodeUnknownAction =>
      'برنامج الوصول للملفات مش عارف الإجراء ده. ممكن يكون قديم.';

  @override
  String get hostdCodeRootNotGranted =>
      'الفولدر ده مبقاش من مساحات الشغل بتاعتك. ضيفه تاني وجرّب تاني.';

  @override
  String get hostdCodePathNotFound => 'الملف أو الفولدر ده مش موجود.';

  @override
  String get hostdCodeFileNotUtf8 =>
      'الملف ده مش نص، علشان كده مينفعش يتعرض هنا.';

  @override
  String get hostdCodeOperatorSecretRequired =>
      'نافذة AURA اللي شغّلت الوصول للملفات هي بس اللي تقدر تعمل ده. دوس «إيقاف» وبعدها «تشغيل» من هنا، وجرّب تاني.';

  @override
  String get hostdCodeNotARegularFile =>
      'ده مش ملف عادي (فولدر أو pipe أو جهاز)، علشان كده مينفعش يتقري أو يتكتب هنا.';

  @override
  String get hostdCodeApprovalNotFound =>
      'الطلب ده اترد عليه قبل كده أو انتهت مدته.';

  @override
  String get hostdCodeNotAGitRepository => 'الفولدر ده مش ريبو Git.';

  @override
  String get hostdCodeGitOutputNotUtf8 =>
      'Git رجّع حاجة مش نص، علشان كده مينفعش تتعرض هنا.';

  @override
  String hostdCodeGitCommandFailed(String detail) {
    return 'Git فشل: $detail';
  }

  @override
  String get hostdCodeUnknownDiagnosticsTool =>
      'برنامج الوصول للملفات مش عارف أداة الفحص دي.';

  @override
  String get hostdCodeTaskNotFound =>
      'مساحة الشغل بتاعة مهمة المهندس دي مبقتش موجودة.';

  @override
  String hostdCodePairingFailed(String detail) {
    return 'مقدرناش نبدأ الربط مع السيرفر: $detail';
  }

  @override
  String get hostdCodeNoPairingSession =>
      'مفيش ربط شغّال دلوقتي. ابدأ الربط من الأول.';

  @override
  String get hostdCodePairingEnded => 'الربط خلص قبل ما يتوافق عليه.';

  @override
  String get hostdCodeWorkspaceNotTrusted =>
      'مساحة الشغل دي مش موثوقة. خلّيها موثوقة الأول علشان تفتح التيرمينال أو الـ Debugger هنا.';

  @override
  String hostdCodeTerminalStartFailed(String detail) {
    return 'مقدرناش نشغّل التيرمينال: $detail';
  }

  @override
  String get hostdCodeTerminalHelperMissing =>
      'التيرمينال محتاج perl وهو مش متسطّب أو مش موجود في الـ PATH. سطّب باكدج \"perl\" وبعدين شغّل التيرمينال من جديد.';

  @override
  String get hostdCodeTerminalLimitReached =>
      'مساحة الشغل دي فاتحة أقصى عدد تيرمينالات ممكن. اقفل واحد وجرّب تاني.';

  @override
  String hostdCodeDebugStartFailed(String detail) {
    return 'مقدرناش نشغّل الـ Debugger (debugpy): $detail';
  }

  @override
  String hostdCodeDebugUnreachable(String detail) {
    return 'الـ Debugger (debugpy) اشتغل بس مقدرناش نوصله: $detail';
  }

  @override
  String get coreEngineerWorkspacesLoadFailed =>
      'معرفناش نحمّل مساحات الشغل بتاعتك. شغلك مضاعش -- جرّب تاني بعد شوية.';

  @override
  String get voiceSocketUnavailable => 'الصوت المباشر مش متاح على السيرفر ده.';

  @override
  String get voiceSocketTooMany =>
      'الصوت المباشر مفتوح على جهاز تاني، أو شغّلته مرات كتير. اقفله من هناك أو استنى كام دقيقة وجرّب تاني.';

  @override
  String get voiceSocketBadRequest =>
      'السيرفر مقدرش يبدأ الصوت المباشر بالإعدادات دي.';

  @override
  String get voiceClientNothingSpeakable => 'مفيش حاجة في الرد ده تتقري بصوت.';

  @override
  String get voiceClientCouldNotRead => 'معرفناش نقرا الرد ده بصوت.';

  @override
  String get hostStatusRepairRequired => 'محتاج تعمل Pair تاني';

  @override
  String get engineeringDaemonRepairRequired =>
      'محتاج تعمل Pair تاني: السيرفر مبقاش بيقبل الجهاز ده';

  @override
  String knowledgeErrTooLarge(String kind, String limit) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'الـ PDF ده',
      'other': 'المستند ده',
    });
    return '$_temp0 أكبر من الحد المسموح على السيرفر ($limit).';
  }

  @override
  String get knowledgeErrRateLimited =>
      'رفعت ملفات كتير دلوقتي. استنى دقيقة وجرّب تاني.';

  @override
  String get knowledgeErrUnavailable =>
      'مكتبة المعرفة مش متاحة دلوقتي. جرّب تاني بعدين.';

  @override
  String knowledgeErrInProgress(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'الـ PDF ده',
      'other': 'المستند ده',
    });
    return 'AURA لسه بيحفظ $_temp0. اعمل تحديث بعد شوية قبل ما تجرّب تاني.';
  }

  @override
  String knowledgeErrTimeout(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'الـ PDF ده',
      'other': 'المستند ده',
    });
    return 'AURA واخد وقت طويل مع $_temp0. ممكن يكون اتحفظ: اعمل تحديث وشوف. لو جرّبت تاني مش هيتضاف مرتين.';
  }

  @override
  String get knowledgeErrNetwork =>
      'معرفناش نوصل لـ AURA. لو جرّبت تاني مش هيتضاف مرتين.';

  @override
  String get knowledgeErrSignIn => 'سجّل دخول تاني عشان تكمّل.';

  @override
  String get knowledgeErrForbidden => 'معندكش صلاحية تضيف مستندات.';

  @override
  String knowledgeErrServer(String kind) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'الـ PDF ده',
      'other': 'المستند ده',
    });
    return 'AURA معرفش يحفظ $_temp0. لو جرّبت تاني مش هيتضاف مرتين.';
  }

  @override
  String knowledgeErrRejected(String kind, String reason) {
    String _temp0 = intl.Intl.selectLogic(kind, {
      'pdf': 'الـ PDF ده',
      'other': 'المستند ده',
    });
    return 'معرفناش نضيف $_temp0: $reason';
  }

  @override
  String get knowledgeAlreadyUnchanged =>
      'موجود في مكتبتك بالفعل ومتغيرش. مفيش حاجة جديدة اتحفظت.';

  @override
  String get knowledgeNotSavedQuarantined =>
      'ماتحفظش: كل الأجزاء اتحجزت في فحص الأمان.';

  @override
  String knowledgeNotSavedReason(String reason) {
    return 'ماتحفظش ($reason).';
  }

  @override
  String get hostRepairExplanation =>
      'السيرفر مبقاش بيقبل الجهاز ده (انتهت صلاحيته، أو اتلغى، أو حسابك معندوش صلاحية المهندس). اعمل Pair تاني عشان تتوصل.';

  @override
  String knowledgeDeleteFailedReason(String reason) {
    return 'معرفناش نمسح المستند ده: $reason';
  }

  @override
  String get knowledgeDeleteUnreachable =>
      'معرفناش نوصل لـ AURA عشان نمسح المستند ده.';

  @override
  String get homeInsightDismissFailed =>
      'معرفناش نخفي الملاحظة دي. جرّب تاني بعد شوية.';

  @override
  String get engineerConsentTitle => 'المهندس بيستخدم Claude من Anthropic';

  @override
  String get engineerConsentBodyWhat =>
      'علشان يشتغل على الكود بتاعك، المهندس بيبعت اللي بيقراه واللي بيشغّله لـ Claude، وده نموذج ذكاء اصطناعي بتشغّله Anthropic، شركة برّه AURA.';

  @override
  String get engineerConsentBodyIncludes =>
      'ده بيشمل الرسايل اللي بتبعتها للمهندس، ومحتوى الملفات اللي بيفتحها في الفولدرات اللي سمحت بيها أو الريبوهات اللي ربطتها، ونتيجة الأوامر اللي بيشغّلها — واللي ممكن يكون فيها أي حاجة الأوامر دي بتطبعها.';

  @override
  String get engineerConsentBodyChoice =>
      'مفيش حاجة بتتبعت غير لما توافق. تقدر تسحب موافقتك من الإعدادات ← المهندس في أي وقت؛ وساعتها المهندس بيقف لحد ما توافق تاني. باقي مميزات AURA مش بتتأثر.';

  @override
  String get engineerConsentAgree => 'موافق، كمّل';

  @override
  String get engineerConsentNotNow => 'مش دلوقتي';

  @override
  String engineerConsentSaveFailed(String reason) {
    return 'مقدرناش نحفظ ردّك. $reason';
  }

  @override
  String get engineerConsentUpdateTitle => 'حدّث AURA علشان تستخدم المهندس';

  @override
  String get engineerConsentUpdateBody =>
      'التنبيه اللي بيوضّح المهندس بيبعت إيه لـ Anthropic اتغيّر، والنسخة دي من التطبيق مش هتقدر تعرض الجديد. حدّث التطبيق علشان تقراه وتكمّل.';

  @override
  String get engineerConsentUpdateOk => 'تمام';

  @override
  String get engineerConsentNeededNotice =>
      'المهندس مشغّلش ده: محتاج موافقتك قبل ما يبعت أي حاجة لـ Anthropic. مفيش حاجة اتبعتت لـ Anthropic.';

  @override
  String engineerLimitReached(String time) {
    return 'وصلت للحد بتاع المهندس النهارده. هيتجدد الساعة $time.';
  }

  @override
  String get engineerLimitReachedNoTime =>
      'وصلت للحد بتاع المهندس النهارده. جرّب تاني بعد ما يتجدد.';

  @override
  String get engineerConsentStatusTitle => 'مشاركة الكود مع Anthropic';

  @override
  String engineerConsentStatusOn(String date) {
    return 'مشاركة الكود مع Anthropic: شغّالة من $date';
  }

  @override
  String get engineerConsentStatusOnNoDate =>
      'مشاركة الكود مع Anthropic: شغّالة';

  @override
  String get engineerConsentStatusOff => 'مشاركة الكود مع Anthropic: مقفولة';

  @override
  String get engineerConsentStatusOnSubtitle =>
      'المهندس بيبعت اللي بيقراه واللي بيشغّله لـ Claude';

  @override
  String get engineerConsentStatusOffSubtitle =>
      'المهندس بيسأل قبل ما يبعت أي حاجة';

  @override
  String get engineerConsentStatusLoading => 'جاري التحقق…';

  @override
  String get engineerConsentStatusError =>
      'مقدرناش نتحقق. دوس علشان تجرّب تاني.';

  @override
  String get engineerConsentWithdraw => 'اسحب الموافقة';

  @override
  String get engineerConsentWithdrawTitle => 'توقف مشاركة الكود مع Anthropic؟';

  @override
  String get engineerConsentWithdrawBody =>
      'المهندس هيقف لحد ما توافق تاني. باقي مميزات AURA مش هتتأثر.';

  @override
  String get engineerConsentWithdrawn =>
      'اتسحبت الموافقة. المهندس هيسأل قبل ما يبعت أي حاجة تاني.';

  @override
  String engineerConsentWithdrawFailed(String reason) {
    return 'مقدرناش نسحب الموافقة. $reason';
  }

  @override
  String get desktopIdeUnavailableTitle =>
      'الـ Desktop IDE لسه مش متاح على المنصة دي';

  @override
  String get desktopIdeUnavailableBody =>
      'بيشتغل في AURA على ويندوز ولينكس. كل حاجة تانية في AURA شغالة هنا عادي.';

  @override
  String get desktopIdeUnavailableGoHome => 'روح للشاشة الرئيسية';

  @override
  String get hostdRemoteControlTitle => 'اسمح بالتحكم من موبايلي ومن الويب';

  @override
  String get hostdRemoteControlExplanation =>
      'لما تكون شغّالة، المهندس يقدر يشتغل على الفولدرات المسموح بيها على الكمبيوتر ده من موبايلك أو من الويب. كل تغيير وكل أمر لازم توافق عليه الأول، من الموبايل أو الويب أو من هنا. تقدر تقفلها من هنا في أي وقت.';

  @override
  String get hostdRemoteControlConfirmTitle =>
      'تسمح بالتحكم من موبايلك ومن الويب؟';

  @override
  String get hostdRemoteControlConfirmBody =>
      'أي حد مسجّل دخول على حساب AURA بتاعك من موبايل أو من متصفح هيقدر يطلب من المهندس يقرا ويغيّر ويشغّل أوامر في الفولدرات المسموح بيها على الكمبيوتر ده. كل تغيير وكل أمر برضه هيستنى موافقتك، على الجهاز اللي الطلب جاي منه أو من هنا. تقدر تقفل الخاصية دي من هنا في أي وقت.';

  @override
  String get hostdRemoteControlConfirmAllow => 'اسمح';

  @override
  String hostdRemoteControlFailed(String error) {
    return 'مقدرناش نغيّر التحكم عن بُعد: $error';
  }

  @override
  String get engineerDesktopFolderLabel => 'فولدر على الكمبيوتر بتاعك';

  @override
  String get engineerDesktopCheckFailed => 'مقدرناش نشيّك على الكمبيوتر بتاعك';

  @override
  String get engineerDesktopRefresh => 'شيّك تاني';

  @override
  String get fileAccessTitle => 'الوصول للملفات';

  @override
  String get fileAccessOn => 'شغّال';

  @override
  String get fileAccessOnWithApp => 'شغّال، وبيبدأ مع AURA';

  @override
  String get fileAccessOff => 'مقفول';

  @override
  String get fileAccessAskTitle => 'نشغّل الوصول للملفات لما AURA يفتح؟';

  @override
  String get fileAccessAskBody =>
      'كده AURA يقدر يقرا ويعدّل الملفات في الفولدرات اللي شاركتها، من غير ما تدوس «تشغيل» كل مرة. واللي محتاج موافقتك مش هيتغيّر.\n\nتقدر تغيّر ده من الإعدادات، التحكم عن بُعد.';

  @override
  String get fileAccessAskAlways => 'دايمًا';

  @override
  String get fileAccessAskOnce => 'المرة دي بس';

  @override
  String get fileAccessWithAppTitle => 'شغّل الوصول للملفات لما AURA يفتح';

  @override
  String get fileAccessWithAppNote =>
      'قفل AURA مش بيوقف الوصول للملفات. علشان تقفله دوس «إيقاف»، وهيفضل مقفول لحد ما تدوس «تشغيل».';

  @override
  String fileAccessEndTurnedOff(String when) {
    return 'إنت قفلته يوم $when.';
  }

  @override
  String fileAccessEndClosed(String when) {
    return 'اتقفل يوم $when، ومش من التطبيق ده.';
  }

  @override
  String fileAccessEndCrashed(String when, int code) {
    return 'وقع يوم $when (كود $code).';
  }

  @override
  String fileAccessOtherCopy(String path) {
    return 'الوصول للملفات شغّال من نسخة تانية أو أقدم، وتحديثات التطبيق مش بتغيّرها: $path';
  }

  @override
  String get fileAccessUseBundled => 'استخدم اللي جاي مع AURA';

  @override
  String get fileAccessUseBundledDone =>
      'الوصول للملفات بقى بيستخدم النسخة اللي جاية مع AURA.';

  @override
  String get phoneReadyIntro => 'تلات حاجات بتخلي موبايلك يبدأ جلسات هنا.';

  @override
  String get phoneReadyDone => 'موبايلك يقدر يبدأ جلسات هنا.';

  @override
  String get phoneReadyFolder => 'فولدر متشارك';

  @override
  String phoneReadyFolderMore(String path, int count) {
    return '$path و$count كمان';
  }

  @override
  String get phoneReadyOpenFolder => 'افتح فولدر في AURA وبعدها شاركه.';

  @override
  String get engineerComputerChecking => 'بنشيّك…';

  @override
  String get engineerComputerReady => 'جاهز';

  @override
  String get engineerComputerFileAccessOff => 'الوصول للملفات مقفول';

  @override
  String get engineerComputerControlOff => 'التحكم من الموبايل مقفول';

  @override
  String get engineerComputerNoFolder => 'لسه مفيش فولدر متشارك';

  @override
  String get engineerComputerIsOffline => 'مش متصل';

  @override
  String get engineerComputerStepStart =>
      'AURA مفتوح على الكمبيوتر بتاعك. دوس هناك «تشغيل» جنب «الوصول للملفات مقفول».';

  @override
  String get engineerComputerStepControl =>
      'على الكمبيوتر بتاعك، افتح الإعدادات، التحكم عن بُعد وشغّل «اسمح بالتحكم من موبايلي ومن الويب».';

  @override
  String get engineerComputerStepFolder =>
      'على الكمبيوتر بتاعك، افتح فولدر في AURA ودوس «شارك الفولدر ده».';

  @override
  String get engineerComputerStepOpen =>
      'افتح AURA على الكمبيوتر بتاعك، وبعدها شيّك تاني.';

  @override
  String get engineerComputerStepPair =>
      'اربط الكمبيوتر بتاعك بالحساب ده علشان تبدأ جلسات عليه.';

  @override
  String get hostdCodeGitPushNeedsApproval =>
      'الـ agent لما يعمل أي git push بيستنى موافقتك الأول.';

  @override
  String get hostdCodeShellEscapeNeedsApproval =>
      'الأمر ده بيشغّل كود من نص (زي sh -c أو eval أو python -c)، علشان كده حتى في الفولدر الموثوق مستني موافقتك.';

  @override
  String get hostdCodePathOutsideTrustedFolder =>
      'الأمر ده بيوصل لحاجات برّه الفولدر الموثوق ده، علشان كده مستني موافقتك.';

  @override
  String get hostdCodeRemoteCommandNeedsConfirmation =>
      'الأوامر اللي جاية من الموبايل أو الويب مستنية موافقتك هناك الأول.';

  @override
  String get hostdCodeProtectedGitDirFile =>
      'الكتابة في ملف .git بيوجّه Git لمكان تاني ممنوعة دايمًا.';

  @override
  String get hostdCodeRemoteControlDisabled =>
      'التحكم عن بُعد مقفول على الكمبيوتر ده. شغّل «اسمح بالتحكم من موبايلي ومن الويب» على الكمبيوتر.';

  @override
  String get hostdCodeRemoteConfirmationRequired =>
      'التغييرات اللي جاية من الموبايل أو الويب لازم توافق عليها هناك الأول.';

  @override
  String get hostdCodeInvalidTaskKey =>
      'برنامج الوصول للملفات معرفش المهمة دي. حدّث التطبيق وجرّب تاني.';

  @override
  String get hostdCodeIsolatedTaskUnresolved =>
      'مقدرناش نجهّز نسخة معزولة من الفولدر للمهمة دي.';

  @override
  String get hostdCodeInvalidOrigin =>
      'برنامج الوصول للملفات معرفش الطلب ده جاي منين، علشان كده رفضه. حدّث التطبيق وجرّب تاني.';

  @override
  String get hostdCodeSecretReadRemote =>
      'الملف ده شكله فيه أسرار وفي فولدر إنت مش واثق فيه، فمينفعش يتقرا من موبايلك أو من الويب. اقراه من تطبيق الديسكتوب، أو خلّي الفولدر موثوق هناك.';

  @override
  String get hostdCodeUnknownTask =>
      'الوصول للملفات على الكمبيوتر ده اتعمله restart في نص المهمة، فمبقاش عارفها. اسأل تاني علشان تبدأ واحدة جديدة.';

  @override
  String get hostdCodeDiagnosticsUntrusted =>
      'المشاكل بتتفحص في الفولدرات الموثوقة بس. خلّي الفولدر ده موثوق علشان تفحصه.';

  @override
  String get hostdCodeInvalidRequestBody =>
      'الطلب اللي راح لبرنامج الوصول للملفات مكانش بالشكل اللي مستنيه. حدّث التطبيق وجرّب تاني.';

  @override
  String get gitInitBannerTitle => 'الفولدر ده مش ريبو Git';

  @override
  String get gitInitBannerBody =>
      'المهندس بيشتغل في نسخة لوحده من الفولدر علشان كل تغيير يتراجع ويتلغي لو حبيت، وده محتاج Git. ابدأ Git هنا علشان يقدر يشتغل.';

  @override
  String get gitInitButton => 'ابدأ Git هنا';

  @override
  String get gitInitButtonShort => 'ابدأ Git';

  @override
  String get gitInitConfirmTitle => 'تبدأ Git في الفولدر ده؟';

  @override
  String gitInitConfirmBody(String path) {
    return 'ده هيشغّل git init في $path ويعمل أول Commit بالملفات اللي في الفولدر دلوقتي، على الكمبيوتر ده بس. الملفات اللي في الـ .gitignore مش هتدخل؛ أي حاجة تانية — حتى ملفات زي .env — هتدخل في الـ Commit المحلي ده، فلو محتاج .gitignore ضيفه الأول.';
  }

  @override
  String get gitInitConfirmAction => 'ابدأ';

  @override
  String get gitInitDone => 'Git بقى جاهز في الفولدر ده.';

  @override
  String gitInitFailed(String error) {
    return 'مقدرناش نبدأ Git: $error';
  }

  @override
  String get engineerDesktopNotGit =>
      'الفولدر ده لسه مش ريبو Git — المهندس محتاج ده علشان يشتغل على نسخة لوحده.';

  @override
  String get hostdCodeIsolationNeedsGit =>
      'الفولدر ده مش ريبو Git، علشان كده المهندس مش هيقدر يشتغل على نسخة لوحده منه — استخدم «ابدأ Git هنا» الأول.';

  @override
  String get hostdCodeAlreadyAGitRepo => 'الفولدر ده ريبو Git أصلًا.';

  @override
  String hostdCodeGitInitFailed(String detail) {
    return 'مقدرناش نبدأ Git هنا: $detail';
  }

  @override
  String get hostdCodeApprovalQueueFull =>
      'فيه تغييرات كتير مستنية موافقتك؛ رد على شوية منهم الأول.';

  @override
  String get chatApprovalAlreadyUsedNotice =>
      'الموافقة دي اتاخدت قبل كده والإجراء اتنفّذ، بس الرد اتقطع. راجع النتيجة قبل ما تطلبه تاني.';

  @override
  String get chatApprovalExpiredNotice => 'الموافقة دي انتهت مدتها. اطلب تاني.';

  @override
  String get ideStatusRepairTooltip =>
      'السيرفر مبقاش بيقبل الكمبيوتر ده. دوس علشان تعمل Pair تاني.';

  @override
  String get explorerRevealWindowsOnly =>
      'الإظهار في نظام الملفات شغال على ويندوز بس دلوقتي';

  @override
  String get loginApple => 'تسجيل الدخول بـ Apple';

  @override
  String get loginEmail => 'تسجيل الدخول بالإيميل';

  @override
  String get emailFieldLabel => 'الإيميل';

  @override
  String get passwordFieldLabel => 'الباسورد';

  @override
  String get confirmPasswordFieldLabel => 'أكّد الباسورد';

  @override
  String get nameFieldLabel => 'الاسم';

  @override
  String get emailSignInAction => 'دخول';

  @override
  String get emailCreateAccountAction => 'اعمل حساب';

  @override
  String get emailForgotPassword => 'نسيت الباسورد؟';

  @override
  String get emailSwitchToRegister => 'جديد على AURA؟ اعمل حساب';

  @override
  String get emailSwitchToSignIn => 'عندك حساب؟ سجّل دخول';

  @override
  String get emailSendReset => 'ابعت لينك التغيير';

  @override
  String get emailResetSent =>
      'لو فيه حساب بالإيميل ده، بعتنالك لينك تغيّر بيه الباسورد.';

  @override
  String get emailInvalid => 'اكتب إيميل صحيح.';

  @override
  String get passwordTooShort => 'استخدم 8 حروف على الأقل.';

  @override
  String get passwordsDontMatch => 'الباسوردين مش زي بعض.';

  @override
  String get verifyEmailBanner =>
      'شوف الإيميل بتاعك وأكّد عنوانك. هتحتاجه عشان تعمل تيم أو تنضم لتيم.';

  @override
  String get verifyEmailResend => 'ابعت تاني';

  @override
  String get identityWrongCredentials =>
      'الإيميل والباسورد دول مش متطابقين مع أي حساب.';

  @override
  String get identityEmailInUse =>
      'فيه حساب بالإيميل ده بالفعل. سجّل دخول بدل كده.';

  @override
  String get identityWeakPassword => 'اختار باسورد أقوى.';

  @override
  String get identityInvalidEmail => 'الإيميل ده مش صحيح.';

  @override
  String get identityNetwork =>
      'مش قادرين نوصل لخدمة تسجيل الدخول. اتأكد من النت.';

  @override
  String get identityDifferentMethod =>
      'الإيميل ده مستخدم بطريقة دخول تانية. سجّل دخول بيها.';

  @override
  String get identityUnavailable => 'طريقة الدخول دي مش متاحة دلوقتي.';

  @override
  String get verifyEmailDone => 'أكّدت خلاص';

  @override
  String get workspaceTileTitle => 'مساحة الشغل';

  @override
  String get workspacePersonal => 'شخصي';

  @override
  String get workspaceSwitcherTitle => 'غيّر مساحة الشغل';

  @override
  String get workspaceCreateTeam => 'اعمل تيم';

  @override
  String get workspaceTeamSettings => 'إعدادات التيم';

  @override
  String get workspaceRoleOwner => 'المالك';

  @override
  String get workspaceRoleAdmin => 'أدمن';

  @override
  String get workspaceRoleMember => 'عضو';

  @override
  String get teamNameLabel => 'اسم التيم';

  @override
  String get teamCreateAction => 'اعمل';

  @override
  String get teamMembersSection => 'الأعضاء';

  @override
  String get teamInvitesSection => 'دعوات مستنية';

  @override
  String get teamYou => 'إنت';

  @override
  String get teamInviteAction => 'ادعي';

  @override
  String get teamInviteEmailLabel => 'الإيميل';

  @override
  String get teamInviteSentTitle => 'الدعوة اتعملت';

  @override
  String teamInviteSentBody(String email) {
    return 'ابعت اللينك ده لـ $email. بيشتغل مرة واحدة وبينتهي بعد كام يوم. لو الإيميل متظبط في AURA، بعتناه كمان.';
  }

  @override
  String get teamCopyLink => 'انسخ اللينك';

  @override
  String get teamLinkCopied => 'اللينك اتنسخ';

  @override
  String get teamMakeAdmin => 'خليه أدمن';

  @override
  String get teamMakeMember => 'خليه عضو';

  @override
  String get teamMakeOwner => 'خليه المالك';

  @override
  String get teamRemove => 'شيله من التيم';

  @override
  String get teamRevokeInvite => 'الغي';

  @override
  String teamMakeOwnerConfirm(String who) {
    return 'تخلّي $who المالك؟ إنت هتبقى أدمن، وهو بس اللي يقدر يدير الدفع أو يمسح التيم.';
  }

  @override
  String teamRemoveConfirm(String who) {
    return 'تشيل $who من التيم؟';
  }

  @override
  String get teamLeave => 'اخرج من التيم';

  @override
  String teamLeaveConfirm(String name) {
    return 'تخرج من $name؟ مش هتقدر توصل لمستنداته ومحادثاته المشتركة.';
  }

  @override
  String get teamDelete => 'امسح التيم';

  @override
  String teamDeleteConfirm(String name) {
    return 'تمسح $name عند الكل؟ مستنداته ومحادثاته المشتركة هتتمسح. مفيش رجوع في الخطوة دي.';
  }

  @override
  String get teamDeleteStoreWarningApple =>
      'اشتراك الفريق ده اتعمل من App Store. مسح الفريق مش هيلغي الاشتراك: Apple هتفضل تخصم منك لحد ما تلغيه من هناك. على الآيفون أو الآيباد افتح الإعدادات، دوس على اسمك، وبعدين الاشتراكات، والغي AURA. هنبعت الكلام ده كمان على إيميل الفواتير بتاع الفريق.';

  @override
  String get teamDeleteStoreWarningGoogle =>
      'اشتراك الفريق ده اتعمل من Google Play. مسح الفريق مش هيلغي الاشتراك: Google هتفضل تخصم منك لحد ما تلغيه من هناك. في تطبيق Google Play دوس على صورة حسابك، وبعدين المدفوعات والاشتراكات، وبعدين الاشتراكات، والغي AURA. هنبعت الكلام ده كمان على إيميل الفواتير بتاع الفريق.';

  @override
  String get teamReadOnlyNote =>
      'المالك والأدمن بس يقدروا يدعوا أو يغيّروا الأعضاء.';

  @override
  String get planTitle => 'الباقة والاستخدام';

  @override
  String planCurrent(String plan) {
    return 'الباقة: $plan';
  }

  @override
  String planMessages(String used, String allowed) {
    return 'رسايل الشهر ده: $used من $allowed';
  }

  @override
  String planResets(String date) {
    return 'بيتصفّر يوم $date';
  }

  @override
  String planStorage(String used, String allowed) {
    return 'مساحة المعرفة: $used من $allowed';
  }

  @override
  String get planEngineerIncluded => 'وكيل الـ Engineer موجود';

  @override
  String get planEngineerNotIncluded => 'وكيل الـ Engineer: في باقات Pro وTeam';

  @override
  String planSeats(String seats) {
    return 'المقاعد: $seats';
  }

  @override
  String planSubscriptionStatus(String status) {
    return 'الاشتراك: $status';
  }

  @override
  String planPaidThrough(String date) {
    return 'مدفوع لحد $date';
  }

  @override
  String planGraceUntil(String date) {
    return 'وصول كامل لحد $date، بعدها الباقة المجانية';
  }

  @override
  String get planPaymentsSection => 'المدفوعات';

  @override
  String get planUpgradeSection => 'الترقية';

  @override
  String get planUpgradePro => 'اشترك في Pro';

  @override
  String get planUpgradeTeam => 'اشترك في Team';

  @override
  String get planSeatsLabel => 'عدد المقاعد';

  @override
  String get planNameFree => 'المجانية';

  @override
  String get planNamePro => 'Pro';

  @override
  String get planNameTeam => 'Team';

  @override
  String get planSeatsInvalid => 'اكتب عدد مقاعد صحيح، 1 أو أكتر.';

  @override
  String get subscriptionStatusPending => 'مستني الدفع';

  @override
  String get subscriptionStatusActive => 'شغّال';

  @override
  String get subscriptionStatusPastDue => 'الدفع متأخر';

  @override
  String get subscriptionStatusGrace => 'في فترة السماح';

  @override
  String get subscriptionStatusCanceled => 'اتلغى';

  @override
  String get subscriptionStatusExpired => 'خلص';

  @override
  String get planTeamNotInApp => 'باقات الفرق مش متاحة للشرا من التطبيق ده.';

  @override
  String planStoreBuy(String price) {
    return 'رقّي لـ Pro · $price';
  }

  @override
  String get planStoreWaiting => 'الدفع وصل. بنفعّل باقتك…';

  @override
  String get planStorePending => 'الدفع وصل. باقتك هتتحدّث خلال دقايق.';

  @override
  String get planStoreManage => 'إدارة الاشتراك';

  @override
  String get planStoreOtherDevice =>
      'اشتراكك بيتدار من متجر التطبيقات على جهازك التاني.';

  @override
  String get planStoreElsewhere =>
      'الاشتراك ده بيتدار من App Store أو Google Play.';

  @override
  String get planFawryActive => 'عندك اشتراك بالفعل.';

  @override
  String get planStoreFailed => 'عملية الشرا ما تمّتش.';

  @override
  String get planOwnerOnly => 'مالك مساحة الشغل بس يقدر يغيّر الباقة.';

  @override
  String get planBillingOff => 'الترقية لسه مش متاحة.';

  @override
  String get planCancel => 'الغي الاشتراك';

  @override
  String get planCancelConfirm =>
      'تلغي الاشتراك؟ باقتك هتفضل لحد آخر المدة اللي دفعتها.';

  @override
  String get checkoutTitle => 'ادفع بفوري';

  @override
  String checkoutReference(String reference) {
    return 'الرقم المرجعي: $reference';
  }

  @override
  String checkoutAmount(String amount) {
    return 'المبلغ: $amount';
  }

  @override
  String checkoutExpires(String date) {
    return 'ادفع قبل $date';
  }

  @override
  String get checkoutHowTo =>
      'ادفع من أي منفذ فوري، أو من محفظة الموبايل، أو من تطبيق myFawry بالرقم المرجعي ده. باقتك هتبدأ أول ما الفلوس توصل.';

  @override
  String get checkoutCardTitle => 'ادفع بالكارت أو المحفظة';

  @override
  String get checkoutCardHowTo =>
      'افتح صفحة الدفع الآمنة من Paymob وادفع بكارت البنك أو محفظة الموبايل. باقتك هتبدأ أول ما الفلوس توصل.';

  @override
  String get checkoutOpenPage => 'افتح صفحة الدفع';

  @override
  String get checkoutOpenFailed =>
      'مقدرناش نفتح صفحة الدفع. راجع المتصفح وجرب تاني.';

  @override
  String planPaymentWaiting(String amount) {
    return 'فيه دفعة بقيمة $amount مستنية تكملها.';
  }

  @override
  String get seePlans => 'شوف الباقات';

  @override
  String get inviteAcceptTitle => 'انضم لتيم';

  @override
  String get inviteAcceptBody => 'اتعزمت تنضم لتيم على AURA.';

  @override
  String get inviteAcceptAction => 'انضم';

  @override
  String inviteAccepted(String name) {
    return 'انضميت لـ $name';
  }

  @override
  String get inviteInvalid => 'الدعوة دي مبقتش صالحة. اطلب واحدة جديدة.';

  @override
  String get inviteNeedsVerifiedEmail =>
      'أكّد الإيميل بتاعك الأول، وبعدين افتح اللينك تاني.';

  @override
  String get shareWithTeam => 'شارك مع التيم';

  @override
  String sharedWithTeam(String name) {
    return 'اتشاركت مع $name';
  }

  @override
  String get teamChatsTitle => 'محادثات التيم';

  @override
  String get teamChatsEmpty => 'لسه محدش شارك محادثات مع التيم ده.';

  @override
  String teamChatsSharedBy(String who) {
    return 'شاركها $who';
  }

  @override
  String get teamChatsUnshare => 'الغي المشاركة';

  @override
  String get teamChatsTooMany =>
      'شاركت أقصى عدد محادثات مسموح. الغي مشاركة واحدة الأول.';

  @override
  String get signInMethodsTitle => 'طرق الدخول';

  @override
  String get signInMethodsSubtitle => 'Google وApple والإيميل';

  @override
  String get signInMethodLinked => 'متوصّل';

  @override
  String get signInMethodLink => 'وصّل';

  @override
  String get signInMethodInUse => 'طريقة الدخول دي تبع حساب AURA تاني.';

  @override
  String get signInMethodLinkedDone => 'طريقة الدخول اتوصّلت';

  @override
  String get legalAgreePrefix => 'لما تكمّل تبقى موافق على';

  @override
  String get legalTerms => 'شروط الخدمة';

  @override
  String get legalPrivacy => 'سياسة الخصوصية';

  @override
  String get legalRefund => 'سياسة الاسترداد';

  @override
  String get deleteBlockedTitle => 'إنت مالك تيم';

  @override
  String get deleteBlockedBody =>
      'قبل ما تمسح حسابك، خلّي حد تاني مالك التيمات دي، أو امسحها:';

  @override
  String get shareNothing => 'المحادثة دي لسه مفيهاش حاجة تتشارك.';

  @override
  String shareConfirm(String name) {
    return 'تشارك نسخة من المحادثة دي مع $name؟ كل اللي في التيم هيقدروا يقروها.';
  }

  @override
  String get twoStepTitle => 'التحقق بخطوتين';

  @override
  String get twoStepSignInBody => 'اكتب الكود من تطبيق المصادقة.';

  @override
  String get twoStepCodeLabel => 'الكود (6 أرقام)';

  @override
  String get twoStepVerify => 'تأكيد';

  @override
  String get twoStepWrongCode =>
      'الكود مش مطابق. استخدم أحدث كود من تطبيق المصادقة.';

  @override
  String get twoStepUnsupported =>
      'الخطوة التانية لتسجيل الدخول في الحساب ده مش مدعومة في التطبيق. كلّم الدعم يعيدوا ضبطها.';

  @override
  String get identityReauthRequired =>
      'عشان أمانك، اخرج وادخل تاني وبعدين جرّب تاني.';

  @override
  String get identityWrongCode => 'الكود مش مطابق.';

  @override
  String get twoStepIntro =>
      'ضيف كود من تطبيق مصادقة (Google Authenticator أو Microsoft Authenticator أو 1Password…) لكل مرة تسجّل فيها دخول.';

  @override
  String get twoStepVerifyEmailFirst =>
      'أكّد إيميلك الأول، وبعدين ارجع فعّل الخاصية دي.';

  @override
  String get twoStepSetUp => 'إعداد';

  @override
  String get twoStepScanOrEnter =>
      'ضيف المفتاح ده لتطبيق المصادقة، وبعدين اكتب الكود اللي من 6 أرقام اللي بيظهر.';

  @override
  String get twoStepOpenApp => 'افتح في تطبيق المصادقة';

  @override
  String get twoStepCopyKey => 'انسخ المفتاح';

  @override
  String get twoStepOn => 'مفعّل: تسجيل الدخول بيطلب كود من تطبيق المصادقة.';

  @override
  String get twoStepTurnOff => 'إيقاف';

  @override
  String get twoStepTurnOffConfirm =>
      'تسجيل الدخول مش هيطلب كود تاني. توقف التحقق بخطوتين؟';

  @override
  String get twoStepEnabled => 'التحقق بخطوتين اتفعّل.';

  @override
  String get twoStepNoApp =>
      'مفيش تطبيق مصادقة فتحه. انسخ المفتاح وحطّه في تطبيق المصادقة بنفسك.';

  @override
  String get twoStepAuthenticatorApp => 'تطبيق المصادقة';

  @override
  String get loginBrowserHandoff =>
      'تكمّل في المتصفح — Google أو Apple أو الإيميل';

  @override
  String coreDesktopSignInBrowserError(String error) {
    return 'تسجيل الدخول في المتصفح رجّع مشكلة: $error';
  }

  @override
  String get coreDesktopSignInNoSession => 'سيرفر AURA مرجّعش جلسة دخول.';

  @override
  String get desktopSignInTitle => 'سجّل دخول على تطبيق AURA للكمبيوتر';

  @override
  String get desktopSignInSubtitle =>
      'اختار هتسجّل دخول إزاي. لما تخلّص، التاب ده هيرجّع تسجيل الدخول لتطبيق الكمبيوتر.';

  @override
  String get desktopSignInSharedComputer =>
      'AURA هيخرّجك من المتصفح ده تاني أول ما تطبيق الكمبيوتر ياخد تسجيل الدخول.';

  @override
  String get desktopSignInWorking => 'بنكمّل تسجيل الدخول…';

  @override
  String get desktopSignInDone =>
      'سجّلت الدخول. بنرجّعك لتطبيق AURA على الكمبيوتر…';

  @override
  String get desktopSignInDoneHint =>
      'لو تطبيق الكمبيوتر ما خدش الكود، استخدم الزرار اللي فوق (بيشتغل مرة واحدة وبينتهي بعد دقيقة)، أو ابدأ من الأول من تطبيق الكمبيوتر. تقدر تقفل التاب ده بعدها.';

  @override
  String get desktopSignInInvalidLink =>
      'لينك تسجيل الدخول ده مش صالح. ابدأ تاني من تطبيق AURA على الكمبيوتر: اختار \"تكمّل في المتصفح\" في شاشة تسجيل الدخول.';

  @override
  String get desktopSignInWebOnly =>
      'الصفحة دي للمتصفح. في تطبيق الكمبيوتر، اختار \"تكمّل في المتصفح\" في شاشة تسجيل الدخول وهو هيفتحلك الصفحة دي.';

  @override
  String get desktopSignInGoToLogin => 'روح لتسجيل الدخول';

  @override
  String get desktopSignInServerUnreachable =>
      'مقدرناش نوصل لسيرفر AURA. اتأكد من الاتصال وجرّب تاني.';

  @override
  String desktopSignInServerFailed(int status) {
    return 'سيرفر AURA مقدرش يوصّل تسجيل الدخول ده لتطبيق الكمبيوتر (HTTP $status).';
  }

  @override
  String get desktopSignInNoIdentityToken =>
      'خدمة تسجيل الدخول مرجّعتش identity token للحساب ده. جرّب تاني.';

  @override
  String get desktopSignInReturnFailed =>
      'مقدرناش نرجع لتطبيق الكمبيوتر. اتأكد إنه لسه مستنيك، وبعدين ابدأ تاني منه.';

  @override
  String get chatToolAsksApproval => 'بيطلب موافقتك قبل ما يتنفّذ';

  @override
  String get chatToolChangesThings => 'الإجراء ده بيغيّر حاجات برّه الشات.';

  @override
  String get engineeringTasksTooltip => 'عمليات البناء';

  @override
  String get engineeringRunSearchTooltip => 'دوّر في التشغيلات';

  @override
  String get engineeringUsageTooltip => 'الاستهلاك والتكلفة';

  @override
  String get agentTasksTitle => 'عمليات البناء';

  @override
  String get agentTasksGoalHint => 'اوصف المهمة للوكيل';

  @override
  String get agentTasksSend => 'ابعت المهمة';

  @override
  String get agentTasksWaiting => 'مستنية تتبعت';

  @override
  String get agentTasksSending => 'بتتبعت…';

  @override
  String get agentTasksNotSent => 'ماتبعتتش';

  @override
  String agentTasksRetryingIn(int count) {
    return 'المحاولة رقم $count فشلت. هتتحاول تاني لوحدها.';
  }

  @override
  String get agentTasksQueuedOffline => 'اتحفظت. هتتبعت أول ما النت يرجع.';

  @override
  String get agentTasksSentSnack => 'المهمة اتبعتت.';

  @override
  String get agentTasksAlreadySentSnack =>
      'المهمة دي كانت وصلت قبل كده. ماتنفذتش مرتين.';

  @override
  String get agentTasksNotSentSnack =>
      'السيرفر رفض المهمة دي. شوف السبب في القايمة.';

  @override
  String get agentTasksQueueFull =>
      'فيه مهام كتير لسه ماتبعتتش. استنى تتبعت أو شيل منها.';

  @override
  String get agentTasksRetryNow => 'حاول تاني دلوقتي';

  @override
  String get agentTasksDismiss => 'شيل';

  @override
  String get agentTasksSendAgain => 'ابعتها تاني كمهمة جديدة';

  @override
  String get agentTasksSentTitle => 'عمليات البناء الأخيرة';

  @override
  String get agentTasksNoneYet => 'مفيش مهام لسه';

  @override
  String get agentTasksNoneYetMessage =>
      'المهام اللي بتبعتها هتظهر هنا مع حالتها.';

  @override
  String get agentTasksConflict =>
      'الطلب ده اتستخدم قبل كده بمحتوى مختلف، فماتبعتش.';

  @override
  String get agentTaskStatusQueued => 'في الطابور';

  @override
  String get agentTaskStatusRunning => 'شغّالة';

  @override
  String get agentTaskReview => 'راجع ووافق';

  @override
  String get agentTaskReviewTitle => 'المهمة دي مستنية موافقتك';

  @override
  String get agentTaskReviewNothingPending => 'مبقتش مستنية حاجة خلاص.';

  @override
  String get agentTaskReviewLater => 'مش دلوقتي';

  @override
  String get agentTaskApprove => 'وافق وشغّل';

  @override
  String get agentTaskCancelTask => 'ألغِ المهمة';

  @override
  String get agentTaskStatusAwaitingApproval => 'مستنية موافقتك';

  @override
  String get agentTaskStatusSucceeded => 'خلصت';

  @override
  String get agentTaskStatusFailed => 'فشلت';

  @override
  String get agentTaskStatusCancelled => 'اتلغت';

  @override
  String get runSearchTitle => 'سجل التشغيلات';

  @override
  String get runSearchHint => 'دوّر بالوكيل أو الحالة أو الأداة';

  @override
  String get runSearchButton => 'دوّر';

  @override
  String runSearchResults(int count) {
    return '$count تشغيلة';
  }

  @override
  String get runSearchEmpty => 'مفيش تشغيلات مطابقة';

  @override
  String get runSearchEmptyMessage =>
      'جرّب كلمة تانية، أو امسح البحث عشان تشوف أحدث التشغيلات.';

  @override
  String get runStatusFailed => 'فشلت';

  @override
  String get runStatusCompleted => 'خلصت';

  @override
  String get runStatusPartial => 'خلصت جزئياً';

  @override
  String get runStatusRunning => 'شغّالة';

  @override
  String get runStatusAwaitingApproval => 'مستنية موافقة';

  @override
  String get runStatusBudgetExhausted => 'وقفت عند الحد';

  @override
  String runSummaryLine(int steps, int tools) {
    return '$steps خطوات في الخطة، $tools استدعاء أداة';
  }

  @override
  String get runTimelineTitle => 'خط سير التشغيلة';

  @override
  String get runTimelineNoSteps => 'مفيش خطوات اتسجلت للتشغيلة دي.';

  @override
  String runTimelineIteration(int n) {
    return 'الدورة $n';
  }

  @override
  String get runRetentionNote =>
      'تُحفظ سجلات المهام ٧ أيام، وسجل التشغيل ٩٠ يومًا.';

  @override
  String get runTimelineStepFailed => 'فشلت';

  @override
  String get runMetricElapsed => 'المدة';

  @override
  String get runMetricTokens => 'التوكنز';

  @override
  String get runMetricToolCalls => 'استدعاءات الأدوات';

  @override
  String get runMetricIterations => 'الدورات';

  @override
  String runStopReason(String reason) {
    return 'توقف: $reason';
  }

  @override
  String runBudgetExhausted(String budget) {
    return 'استُنفدت الميزانية: $budget';
  }

  @override
  String runRetryOf(String run) {
    return 'إعادة محاولة للتشغيل $run';
  }

  @override
  String runSeconds(String seconds) {
    return '$seconds ث';
  }

  @override
  String get usageTitle => 'الاستهلاك والتكلفة';

  @override
  String get usagePeriodDay => '24 ساعة';

  @override
  String get usagePeriodWeek => '7 أيام';

  @override
  String get usagePeriodMonth => '30 يوم';

  @override
  String get usageGroupDay => 'باليوم';

  @override
  String get usageGroupAgent => 'بالوكيل';

  @override
  String get usageGroupTask => 'بالمهمة';

  @override
  String get usageTotalTurns => 'الردود';

  @override
  String get usageTotalTokensIn => 'توكنز داخلة';

  @override
  String get usageTotalTokensOut => 'توكنز خارجة';

  @override
  String get usageTotalCost => 'التكلفة';

  @override
  String usageFailedTurns(int count) {
    return '$count فشلت';
  }

  @override
  String usageCostValue(String amount) {
    return '$amount دولار';
  }

  @override
  String get usageTruncated =>
      'الأرقام ممكن تكون ناقصة: السيرفر بيحتفظ بآخر الردود بس.';

  @override
  String get usageDisabled => 'الاستهلاك مش متسجل على السيرفر ده.';

  @override
  String get usageNoData => 'مفيش حاجة متسجلة في الفترة دي';

  @override
  String get usageNoTask => 'من غير مهمة';

  @override
  String get usageBreakdown => 'التفصيل';

  @override
  String get usageRecentTurns => 'آخر الردود';

  @override
  String usageTurnLine(int tokens, String seconds) {
    return '$tokens توكن، $seconds ث';
  }

  @override
  String get usageTurnFailed => 'فشل';

  @override
  String get usageTurnCached => 'من الكاش';

  @override
  String get hostdCodeProtectedGitInternals =>
      'الكتابة جوّه .git (HEAD أو الـ index أو الـ refs أو الـ objects) ممنوعة دايمًا: ممكن تبوّظ الـ repository. استخدم أوامر Git بدالها.';

  @override
  String get webDaemonUnavailableTitle => 'اربط كمبيوترك من تطبيق سطح المكتب';

  @override
  String get webDaemonUnavailableMessage =>
      'المتصفح مش بيقدر يشغّل خدمة AURA بتاعة الكمبيوتر. نزّل تطبيق سطح المكتب على جهازك واربطه من هناك. وبعد ما يتربط، فعّل التحكم عن بُعد وAURA Engineer يقدر يستخدمه من هنا.';

  @override
  String get phoneDaemonUnavailableMessage =>
      'الموبايل مش بيقدر يشغّل خدمة AURA بتاعة الكمبيوتر. نزّل تطبيق سطح المكتب على جهازك واربطه من هناك. وبعد ما يتربط، فعّل التحكم عن بُعد وAURA Engineer يقدر يستخدمه من هنا.';

  @override
  String get webGetDesktopApp => 'نزّل تطبيق سطح المكتب';

  @override
  String get webManageDevices => 'إدارة الأجهزة المربوطة';

  @override
  String get webYouPaneTitle => 'اختار صفحة';

  @override
  String get webYouPaneMessage => 'اختار إعداد أو أداة من القايمة وهتتفتح هنا.';

  @override
  String get webEngineerPaneTitle => 'اختار عملية';

  @override
  String get webEngineerPaneMessage =>
      'اختار عملية من القايمة تشوف حالتها والفرع والمخرجات بتاعتها.';

  @override
  String get chatConfirmDetails => 'التفاصيل';

  @override
  String get chatRiskAdvisory =>
      'فحص تلقائي: غياب التحذير لا يعني إن الإجراء آمن.';

  @override
  String get chatRiskLevelHigh => 'خطورة عالية';

  @override
  String get chatRiskLevelMedium => 'خطورة متوسطة';

  @override
  String get chatRiskLevelLow => 'خطورة قليلة';

  @override
  String get chatRiskCommand => 'أمر خطر';

  @override
  String get chatRiskSensitiveFile => 'ملف سري';

  @override
  String get chatRiskMigration => 'قاعدة البيانات';

  @override
  String get chatRiskPipeline => 'إعدادات البناء أو النشر';

  @override
  String get chatRiskDeployment => 'نشر';

  @override
  String get chatRiskRemoteWrite => 'كتابة على مستودع بعيد';

  @override
  String get chatRiskLargeChange => 'تغيير كبير';

  @override
  String get agentStopAllTitle => 'إيقاف كل نشاط الوكيل';

  @override
  String get agentStopAllMessage =>
      'ده بيوقّف كل اللي الوكيل بتاعك بيعمله دلوقتي، على السيرفر وعلى جهازك المربوط. والمهام اللي في الطابور أو المجدولة أو المستنية موافقتك بتتلغي كمان. وأي حاجة خلصت قبل كده مش هتتلغي.';

  @override
  String get agentStopAllConfirm => 'أوقّف دلوقتي';

  @override
  String agentStopAllDone(int turns, int sessions) {
    return 'اتوقّف $turns تشغيل شغّال واتقفلت $sessions جلسة على الكمبيوتر.';
  }

  @override
  String agentStopAllDoneTasks(int turns, int sessions, int tasks) {
    return 'اتوقّف $turns تشغيل شغّال واتقفلت $sessions جلسة على الكمبيوتر واتلغت $tasks مهمة.';
  }

  @override
  String agentStopAllTasksFailed(int failed) {
    return '$failed مهمة معرفناش نلغيها. افتح قايمة المهام والغيها واحدة واحدة.';
  }

  @override
  String get agentStopAllNothing => 'ماكانش في حاجة شغّالة.';

  @override
  String get agentPauseTooltip => 'وقّف الوكيل مؤقتًا';

  @override
  String get agentResumeTooltip => 'كمّل الوكيل';

  @override
  String get agentRedirectTooltip => 'ابعت للوكيل تعليمات جديدة';

  @override
  String get agentRedirectTitle => 'قول للوكيل حاجة جديدة';

  @override
  String get agentRedirectHint =>
      'مثلًا: سيب الـ migrations واصلّح الاختبار بس';

  @override
  String get agentRedirectSend => 'ابعت';

  @override
  String get agentPauseDone =>
      'اتوقّف مؤقتًا. هيستنّى قبل الخطوة الجاية، ولو محدش كمّله هيكمّل لوحده بعد ١٥ دقيقة.';

  @override
  String get agentResumeDone => 'كمّل.';

  @override
  String get agentRedirectDone =>
      'اتبعتت. الوكيل هيعيد الخطة بيها قبل خطوته الجاية.';

  @override
  String get agentControlNothing => 'مفيش حاجة شغّالة على السيرفر ده.';

  @override
  String get agentStopAllSignalled =>
      'ماكانش في حاجة شغّالة على السيرفر اللي ردّ؛ وأتبعت الإيقاف لباقي السيرفرات كمان.';

  @override
  String get notifApprovalPendingTitle => 'محتاج موافقتك';

  @override
  String get notifApprovalPendingMessage =>
      'في أداة مستنية موافقتك عشان تتنفذ.';

  @override
  String get notifRunFailedTitle => 'تشغيل وكيل ما خلصش';

  @override
  String get notifRunFailedMessage =>
      'افتح سجل تشغيلات المهندس عشان تشوف إيه اللي حصل.';

  @override
  String get notifPaymentReceivedTitle => 'تم استلام الدفع';

  @override
  String get notifPaymentReceivedMessage => 'تم تطبيق دفعة اشتراكك.';

  @override
  String get notifRenewalDueTitle => 'التجديد قرّب';

  @override
  String get notifRenewalDueMessage => 'خطتك هتتجدد قريب.';

  @override
  String get notifPaymentPastDueTitle => 'الدفع متأخر';

  @override
  String get notifPaymentPastDueMessage =>
      'ادفع قبل ما فترة السماح تخلص عشان خطتك تفضل شغالة.';

  @override
  String get notifUsageLimitReachedTitle => 'وصلت لحد الخطة';

  @override
  String get notifUsageLimitReachedMessage =>
      'استهلكت المسموح في خطتك لحد دلوقتي.';

  @override
  String get notifUnknownTitle => 'إشعار جديد';

  @override
  String get notifUnknownMessage => 'حدّث التطبيق عشان تشوف التفاصيل.';

  @override
  String get notifAgentPausedTitle => 'وكيل اتوقف مؤقتًا';

  @override
  String get notifAgentPausedMessage =>
      'فشل كذا مرة ورا بعض، فبطّل يشتغل لوحده.';

  @override
  String get notifChatReplyTitle => 'رد جديد';

  @override
  String get notifChatReplyMessage => 'AURA ردّ في جلسة على جهازك.';

  @override
  String get notifSessionFinishedTitle => 'الجلسة خلصت';

  @override
  String get notifSessionFinishedMessage => 'افتحها عشان تشوف اللي اتعمل.';

  @override
  String get notifSessionFailedTitle => 'الجلسة فشلت';

  @override
  String get notifSessionFailedMessage => 'افتحها عشان تعرف إيه اللي حصل.';

  @override
  String get notifMembershipEndedTitle => 'إنت مبقتش في الفريق';

  @override
  String get notifMembershipEndedMessage =>
      'مهامك اللي كانت مستنية وبتستخدم الفريق اتلغت.';

  @override
  String get alertsOff => 'التنبيهات مقفولة على الموبايل ده.';

  @override
  String get alertsTurnOn => 'شغّل التنبيهات';

  @override
  String get alertsOn => 'التنبيهات شغالة على الموبايل ده.';

  @override
  String get alertsSendTest => 'ابعت تنبيه تجربة';

  @override
  String get alertsWaiting =>
      'الموبايل جاهز، بس AURA لسه مش بيبعت تنبيهات. بتظهر جوه التطبيق.';

  @override
  String get alertsNotRegistered =>
      'التنبيهات مسموح بيها، بس معرفناش نوصل لـ AURA عشان نظبطها.';

  @override
  String get alertsTestSent => 'اتبعت تنبيه تجربة.';

  @override
  String get alertsTestTooSoon => 'لسه باعتين واحد حالًا. استنى كام ثانية.';

  @override
  String get alertsTestFailed => 'معرفناش نبعت تنبيه التجربة. جرّب تاني.';

  @override
  String get alertsAll => 'كل التنبيهات على موبايلاتك';

  @override
  String get alertsAllHelp =>
      'لو قفلتها كل حاجة هتفضل جوه التطبيق ومش هيوصل حاجة لموبايلاتك.';

  @override
  String get alertsReplies => 'الردود';

  @override
  String get alertsRepliesHelp => 'AURA ردّ في جلسة على جهازك.';

  @override
  String get alertsSwitchedOff =>
      'الموبايل جاهز. إنت قافل كل التنبيهات من تحت.';

  @override
  String get coreEngineerWorkspaceStart => 'شغّل';

  @override
  String get coreEngineerWorkspaceStop => 'أوقف';

  @override
  String get coreEngineerWorkspaceRestart => 'أعد التشغيل';

  @override
  String get coreEngineerWorkspaceStarted => 'مساحة العمل اشتغلت.';

  @override
  String get coreEngineerWorkspaceStopped => 'مساحة العمل وقفت. ملفاتك محفوظة.';

  @override
  String get coreEngineerWorkspaceAlready => 'كانت في الحالة دي أصلًا.';

  @override
  String get coreEngineerWorkspaceCapacity =>
      'السيرفر وصل للحد الأقصى لمساحات العمل الشغالة. جرّب كمان شوية، أو أوقف مساحة تانية.';

  @override
  String get coreEngineerWorkspaceActionFailed =>
      'ماقدرناش نغيّر مساحة العمل دي.';

  @override
  String coreEngineerWorkspacePausedMine(String repos) {
    return 'اتوقفت عشان نفضّي مكان: $repos';
  }

  @override
  String coreEngineerWorkspaceDisk(String used, String quota, String percent) {
    return 'المساحة: $used من $quota ($percent%)';
  }

  @override
  String get coreEngineerWorkspaceDiskFull =>
      'المساحة اتملت. فضّي مكان أو امسح مساحة العمل.';

  @override
  String get knowledgeUploadFileInstead => 'ارفع ملف بدل كده';

  @override
  String get knowledgeGraphTitle => 'خريطة المعرفة';

  @override
  String get knowledgeGraphOpen => 'خريطة المعرفة';

  @override
  String get knowledgeGraphSearchHint => 'دوّر على ناس، أماكن، حاجات…';

  @override
  String get knowledgeGraphLoadFailed => 'ماقدرناش نحمّل خريطة المعرفة';

  @override
  String get knowledgeGraphOffTitle => 'خريطة المعرفة مقفولة';

  @override
  String get knowledgeGraphOffMessage =>
      'السيرفر ده مش بيبني خريطة من مستنداتك.';

  @override
  String get knowledgeGraphEmptyTitle => 'لسه مفيش حاجة';

  @override
  String get knowledgeGraphEmptyMessage =>
      'كل ما AURA يقرا مستنداتك، الناس والأماكن والحاجات اللي فيها هتظهر هنا.';

  @override
  String knowledgeGraphMentions(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ذكر',
      one: 'ذكر واحد',
    );
    return '$_temp0';
  }

  @override
  String knowledgeGraphLinks(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count روابط',
      one: 'رابط واحد',
    );
    return '$_temp0';
  }

  @override
  String knowledgeGraphAliases(String names) {
    return 'معروف كمان باسم: $names';
  }

  @override
  String knowledgeGraphSources(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'من $count مستندات',
      one: 'من مستند واحد',
    );
    return '$_temp0';
  }

  @override
  String get knowledgeGraphNoRelations => 'مفيش روابط بحاجات تانية لسه.';

  @override
  String get chatPlanFeedbackAction => 'اطلب تعديل';

  @override
  String get chatPlanFeedbackHint =>
      'إيه اللي عايزه يتغيّر؟ مثلًا «ابدأ بالـ migration وسيب خطوة التوثيق»';

  @override
  String get chatPlanFeedbackSend => 'ابعت';

  @override
  String get chatPlanFeedbackRevised => 'الخطة اتعدّلت. راجعها وبعدين أكّد.';

  @override
  String get chatPlanFeedbackApproved =>
      'ده شكله موافقة. دوس تأكيد عشان الخطة تتنفذ.';

  @override
  String get chatPlanFeedbackUnchanged =>
      'ملاحظتك ماغيّرتش الخطة. لسه مستنياك.';

  @override
  String get chatPlanFeedbackExpired =>
      'الخطة دي انتهت أو اتستخدمت قبل كده. اطلب تاني عشان تاخد واحدة جديدة.';

  @override
  String get chatPlanFeedbackNotRevisable =>
      'الخطة ماينفعش تتعدّل أكتر. لسه تقدر تأكّدها أو تلغيها.';

  @override
  String get chatPlanFeedbackFailed => 'ماقدرناش نبعت ملاحظتك. جرّب تاني.';

  @override
  String get chatAttachDocument => 'ضيف مستند للمعرفة';

  @override
  String get chatDocumentUploading => 'جاري رفع المستند';

  @override
  String chatDocumentResult(String name, String message) {
    return '$name: $message';
  }

  @override
  String get accountDetailsTitle => 'بياناتك';

  @override
  String accountRoleLabel(String role) {
    return 'الدور: $role';
  }

  @override
  String get accountDisplayNameLabel => 'الاسم المعروض';

  @override
  String get accountLanguageLabel => 'اللغة';

  @override
  String get accountTimezoneLabel => 'المنطقة الزمنية';

  @override
  String get accountTimezoneHint => 'مثل Africa/Cairo';

  @override
  String get accountInvalidTimezone =>
      'هذا ليس اسم منطقة زمنية. استخدم اسمًا مثل Africa/Cairo.';

  @override
  String get accountSave => 'حفظ';

  @override
  String get accountSaved => 'تم حفظ بياناتك.';

  @override
  String get accountChangePassword => 'تغيير كلمة المرور';

  @override
  String get accountPasswordCurrent => 'كلمة المرور الحالية';

  @override
  String get accountPasswordNew => 'كلمة المرور الجديدة';

  @override
  String get accountPasswordConfirm => 'تأكيد كلمة المرور الجديدة';

  @override
  String get accountPasswordRules =>
      '12 حرفًا على الأقل، مع أحرف كبيرة وصغيرة ورقم ورمز.';

  @override
  String get accountPasswordMismatch => 'كلمتا المرور الجديدتان غير متطابقتين.';

  @override
  String get accountPasswordWeak =>
      'كلمة المرور هذه ضعيفة. يجب أن تتكون من 12 حرفًا على الأقل، مع أحرف كبيرة وصغيرة ورقم ورمز.';

  @override
  String get accountPasswordWrongCurrent => 'كلمة المرور الحالية غير صحيحة.';

  @override
  String get accountPasswordNotEnabled =>
      'يسجّل هذا الحساب الدخول بدون كلمة مرور، فلا توجد كلمة مرور لتغييرها. أضف واحدة من طرق تسجيل الدخول.';

  @override
  String get accountPasswordUnavailable =>
      'تغيير كلمة المرور غير متاح على هذا الخادم حاليًا.';

  @override
  String get accountPasswordTooMany =>
      'محاولات كثيرة. حاول مرة أخرى بعد بضع دقائق.';

  @override
  String get accountPasswordFailed =>
      'لم تتغير كلمة المرور. حاول مرة أخرى بعد دقيقة.';

  @override
  String get accountPasswordChanged =>
      'تم تغيير كلمة المرور. سجّل الدخول مرة أخرى على كل أجهزتك.';

  @override
  String get modelPrefsTitle => 'تفضيلات النماذج';

  @override
  String get modelPrefsExplainer =>
      'اختر طريقة توجيه محادثاتك. يظل تحديد النموذج الذي يمكنه رؤية محتواك قائمًا على مدى حساسيته، وتعمل هذه التفضيلات ضمن تلك الحدود.';

  @override
  String get modelPrefsPolicyLabel => 'التوجيه';

  @override
  String modelPrefsPolicyDefault(String policy) {
    return 'الافتراضي للخادم ($policy)';
  }

  @override
  String get modelPolicyLocalFirst => 'المحلي أولًا';

  @override
  String get modelPolicyCheapest => 'الأقل تكلفة';

  @override
  String get modelPolicyFastest => 'الأسرع';

  @override
  String get modelPolicyQualityFirst => 'أفضل جودة';

  @override
  String get modelPolicyBalanced => 'متوازن';

  @override
  String get modelPrefsRequireLocal =>
      'استخدام النماذج الموجودة على عتاد هذا الخادم فقط';

  @override
  String get modelPrefsRequireLocalNone =>
      'لا يوجد نموذج محلي على هذا الخادم، لذا لا يمكن تفعيل هذا الخيار.';

  @override
  String get modelPrefsReset => 'استعادة الإعدادات الافتراضية';

  @override
  String get modelPrefsSaved => 'تم حفظ التفضيلات.';

  @override
  String get modelsCatalogTitle => 'النماذج على هذا الخادم';

  @override
  String get modelsCatalogEmpty => 'لا يعرض هذا الخادم أي نماذج.';

  @override
  String get modelLocal => 'مستضاف ذاتيًا';

  @override
  String get modelThirdParty => 'يستضيفه طرف ثالث';

  @override
  String get modelUnavailable => 'لا يستجيب حاليًا';

  @override
  String get modelTrainsOnPrompts => 'قد يتدرب على المطالبات';

  @override
  String get usageServerTitle => 'خطتك هذا الشهر';

  @override
  String get usageNotMetered => 'لا توجد حدود استخدام على حسابك.';

  @override
  String usagePlan(String plan) {
    return 'الخطة: $plan';
  }

  @override
  String usageMessages(int used, int allowed) {
    return 'الرسائل: $used من $allowed';
  }

  @override
  String usageStorage(String used, String allowed) {
    return 'التخزين: $used من $allowed';
  }

  @override
  String usageTokens(int tokens, int turns) {
    return '$tokens رمزًا عبر $turns ردًا هذا الشهر';
  }

  @override
  String usageResets(String date) {
    return 'يُعاد التعيين في $date';
  }

  @override
  String get usageHistoryTitle => 'الرسائل حسب الشهر';

  @override
  String get accountDataTitle => 'نسخة من بياناتك';

  @override
  String get accountDataExplainer =>
      'نزّل ما يحتفظ به هذا الخادم عنك: وكلاؤك المخصصون وإعداداتك وإشعاراتك وموافقاتك وذكرياتك وعناوين مستنداتك. سجل المحادثات مشفّر على أجهزتك وليس ضمن الملف.';

  @override
  String get accountDataDownload => 'تنزيل بياناتي';

  @override
  String accountDataSaved(String fileName) {
    return 'تم حفظ $fileName.';
  }

  @override
  String get accountDataTooSoon =>
      'نزّلت بياناتك قبل لحظات. حاول مرة أخرى لاحقًا.';

  @override
  String get engineerPrefsTitle => 'تفضيلات المهندس';

  @override
  String get settingsEngineerPrefsSubtitle =>
      'متى يسأل، والدروس التي تنتظر مراجعتك';

  @override
  String get reviewProfileTitle => 'متى يسأل المهندس';

  @override
  String get reviewProfileExplainer =>
      'اختر متى يتوقف المهندس ليسألك قبل أن يغيّر شيئًا. يسأل دائمًا إذا كان ما قرأه قد يكون غير موثوق، وللمهام التي بدأت من جهاز آخر.';

  @override
  String get reviewProfileStrict => 'صارم';

  @override
  String get reviewProfileStrictHelp =>
      'يسأل قبل كل تغيير، ولا يستخدم أدوات الشبكة أبدًا.';

  @override
  String get reviewProfileStandard => 'عادي';

  @override
  String get reviewProfileStandardHelp =>
      'يسأل قبل التغييرات التي تكتب أو ترسل أو تحذف.';

  @override
  String get reviewProfileAutonomous => 'مستقل';

  @override
  String get reviewProfileAutonomousHelp =>
      'يعمل دون أن يسأل حيث يكون ذلك آمنًا. ويظل يسأل كلما تطلبت الأداة ذلك.';

  @override
  String get reviewProfileAutonomousOff => 'غير مفعّل على هذا الخادم.';

  @override
  String reviewProfileRunsAs(String chosen, String effective) {
    return 'اخترت $chosen، وهو غير مفعّل على هذا الخادم، لذا يعمل المهندس بوضع $effective.';
  }

  @override
  String get reviewProfileSaved => 'تم الحفظ. تستخدمه مهام المهندس الجديدة.';

  @override
  String get lessonsTitle => 'دروس تنتظرك';

  @override
  String get lessonsExplainer =>
      'بعد كل مهمة يدوّن المهندس ما تعلّمه. لا يُستخدم الدرس إلا بعد موافقتك.';

  @override
  String get lessonsEmpty => 'لا توجد دروس في الانتظار.';

  @override
  String get lessonsUnavailable => 'الدروس غير متاحة على هذا الخادم.';

  @override
  String get lessonApprove => 'موافقة';

  @override
  String get lessonReject => 'تجاهل';

  @override
  String get lessonApproved => 'تمت الموافقة. سيتذكره المهندس.';

  @override
  String get lessonRejected => 'تم التجاهل.';

  @override
  String lessonExpires(String date) {
    return 'سيُحذف في $date ما لم توافق عليه.';
  }

  @override
  String get customAgentsTitle => 'الوكلاء المخصصون';

  @override
  String get settingsCustomAgentsSubtitle => 'نسخك الخاصة من المساعدين';

  @override
  String get customAgentsExplainer =>
      'نسخك الخاصة من مساعدي AURA: اسم وتعليمات إضافية وحدود لما يمكنه الوصول إليه. يعمل كل منها على مساعد مدمج ويمكنه تضييقه فقط. اختره في المحادثة مثل أي مساعد آخر.';

  @override
  String get customAgentsEmpty => 'ليس لديك وكلاء مخصصون بعد.';

  @override
  String get customAgentNew => 'وكيل جديد';

  @override
  String get customAgentEditTitle => 'تعديل الوكيل';

  @override
  String get customAgentEdit => 'تعديل';

  @override
  String get customAgentDuplicate => 'نسخ';

  @override
  String get customAgentActions => 'إجراءات';

  @override
  String get customAgentName => 'الاسم';

  @override
  String get customAgentNameRequired => 'أعطِ الوكيل اسمًا.';

  @override
  String get customAgentNameTaken => 'لديك وكيل بهذا الاسم بالفعل.';

  @override
  String get customAgentDescription => 'الوصف';

  @override
  String get customAgentBase => 'مبني على';

  @override
  String customAgentBuiltOn(String base) {
    return 'مبني على $base';
  }

  @override
  String get customAgentInstruction => 'التعليمات';

  @override
  String get customAgentInstructionHint =>
      'مثال: أجب بنقاط قصيرة، واذكر دائمًا المستند الذي استخدمته.';

  @override
  String get customAgentRisk =>
      'أكثر البيانات حساسية يمكن لأدواته الوصول إليها';

  @override
  String customAgentRiskSameAs(String base) {
    return 'مثل $base';
  }

  @override
  String customAgentToolsTitle(int on, int total) {
    return 'الأدوات ($on من $total شغّالة)';
  }

  @override
  String get customAgentToolsHint =>
      'اقفل الأدوات اللي مش عايز الوكيل يستخدمها. ومينفعش يستخدم غير أدوات الوكيل اللي مبني عليه.';

  @override
  String get customAgentToolsAllOn => 'شغّل الكل';

  @override
  String get customAgentToolNotSetUp => 'مش متفعّلة على السيرفر ده';

  @override
  String get customAgentToolNotPermitted => 'مش متاحة في باقتك أو دورك';

  @override
  String customAgentToolsTooMany(int max) {
    return 'الوكيل يقدر يحتفظ بـ $max أداة كحد أقصى. اقفل أدوات تانية.';
  }

  @override
  String get riskCeilingPublic => 'المعلومات العامة فقط';

  @override
  String get riskCeilingPersonal => 'حتى بياناتك الشخصية';

  @override
  String get riskCeilingConfidential => 'حتى البيانات السرية';

  @override
  String get riskCeilingSystem => 'حتى إجراءات النظام';

  @override
  String get customAgentSaved => 'تم حفظ الوكيل.';

  @override
  String get customAgentDuplicated => 'تم نسخ الوكيل.';

  @override
  String get customAgentDeleted => 'تم حذف الوكيل.';

  @override
  String customAgentDeleteTitle(String name) {
    return 'حذف $name؟';
  }

  @override
  String get customAgentDeleteBody =>
      'تحتفظ المحادثات التي استخدمته برسائلها. تذهب الرسائل الجديدة فيها إلى المساعد الرئيسي.';

  @override
  String customAgentLimit(int max) {
    return 'لديك $max وكيلًا، وهو الحد الأقصى. احذف واحدًا لإضافة آخر.';
  }

  @override
  String get customAgentFallbackName => 'وكيل مخصص';

  @override
  String get agentTaskStatusPlanReady => 'الخطة جاهزة للمراجعة';

  @override
  String get agentTaskStatusPlanApproved => 'الخطة اتوافق عليها';

  @override
  String get agentTaskStatusPlanRevised => 'الخطة اتعدّلت';

  @override
  String get agentTaskStatusPlanRejected => 'الخطة اترفضت';

  @override
  String get agentTaskDetailTitle => 'المهمة';

  @override
  String get agentTaskPlanHeading => 'الخطة';

  @override
  String get agentTaskResultHeading => 'النتيجة';

  @override
  String get agentTaskPlanNote =>
      'الموافقة بتشغّل المهندس. كل push وcommit وpull request هيستأذنك الأول برضه.';

  @override
  String get agentTaskApprovePlan => 'وافق على الخطة';

  @override
  String get agentTaskRequestChanges => 'اطلب تعديلات';

  @override
  String get agentTaskRejectPlan => 'ارفض';

  @override
  String get agentTaskFeedbackHint => 'إيه اللي محتاج يتغيّر؟';

  @override
  String get agentTaskSendFeedback => 'ابعت التعديلات';

  @override
  String get agentTaskRejectConfirmTitle => 'ترفض الخطة دي؟';

  @override
  String get agentTaskRejectConfirmBody =>
      'مش هيتبني حاجة. تقدر تبعت المهمة تاني بعدين.';

  @override
  String get agentTaskPlanApprovedSnack => 'الخطة اتوافق عليها. المهندس بدأ.';

  @override
  String get agentTaskPlanRevisingSnack => 'طلبت خطة معدّلة.';

  @override
  String get agentTaskPlanRejectedSnack => 'الخطة اترفضت. مفيش حاجة اتبنت.';

  @override
  String get agentTaskOpenEngineerTask => 'افتح مهمة المهندس';

  @override
  String get agentTaskOpenRevisedPlan => 'افتح الخطة المعدّلة';

  @override
  String get agentTaskOpenSourcePlan => 'افتح الخطة اللي جت منها';

  @override
  String get agentTaskNotFoundTitle => 'المهمة دي مبقتش متخزنة';

  @override
  String get agentTaskNotFoundMessage =>
      'المهام بتتحفظ لفترة محدودة. ابعتها تاني لو لسه محتاجها.';

  @override
  String agentTaskDeliveryPullRequest(String branch, String repo, String base) {
    return 'Pull request مسودة من $branch على $repo ($base)';
  }

  @override
  String get agentTaskDeliveryZip => 'هتتسلّم كملف ZIP تنزّله';

  @override
  String get agentTaskDeliveryFolder => 'هتفضل في الفولدر بتاعك على الجهاز ده';

  @override
  String get agentTaskDefaultBranch => 'الفرع الأساسي';

  @override
  String get agentTaskComplexityHigh =>
      'التعقيد: عالي. المهندس هيستخدم أقوى موديل متاح.';

  @override
  String get agentTaskComplexityMedium =>
      'التعقيد: متوسط. المهندس هيستخدم موديل البرمجة العادي.';

  @override
  String get agentTaskComplexityLow =>
      'التعقيد: بسيط. المهندس هيستخدم موديل البرمجة العادي.';

  @override
  String get agentTaskWaitingHeading => 'مستني موافقتك';

  @override
  String get agentTaskWaitingNote =>
      'المهندس وقف قبل ما يعمل ده. مفيش حاجة هتحصل غير لما توافق.';

  @override
  String get agentTaskApproveCall => 'وافق';

  @override
  String get agentTaskApprovedSnack => 'تمت الموافقة. المهندس مكمّل.';

  @override
  String get agentTaskStopTask => 'وقّف المهمة';

  @override
  String get agentTaskStopConfirmTitle => 'توقّف المهمة دي؟';

  @override
  String get agentTaskStopConfirmBody =>
      'المهندس هيقف، ومفيش حاجة مستنية موافقتك هتتنفذ.';

  @override
  String get agentTaskStoppedSnack => 'المهمة وقفت.';

  @override
  String get agentTaskErrPlanActionTaken =>
      'الخطة دي اتوافق عليها أو اتعدلت أو اترفضت قبل كده. حدّث الصفحة وشوف حصل فيها إيه.';

  @override
  String get agentTaskErrNotRetryable =>
      'المهمة دي مينفعش تتعاد. ابعتها تاني كمهمة جديدة.';

  @override
  String get agentTaskErrApprovalExpired =>
      'الموافقة دي انتهت. افتح المهمة وشوف محتاجة إيه دلوقتي.';

  @override
  String get agentTaskErrInProgress => 'لسه بتتبعت. جرّب تاني بعد لحظة.';

  @override
  String get agentTaskErrFollowUpTaken =>
      'البناء ده فيه رسالة أحدث. افتحها وكمّل من هناك.';

  @override
  String get agentTaskErrNotFollowable =>
      'تقدر تكلم المهندس تاني لما الدور ده يخلص.';

  @override
  String get agentTaskChatHeading => 'ابعت رسالة للمهندس';

  @override
  String get agentTaskChatNote =>
      'المهندس بيكمّل في البناء ده باللي اتقال لحد دلوقتي. كل push وcommit وpull request هيستأذنك الأول برضه.';

  @override
  String get agentTaskChatHint => 'اطلب تعديل أو إصلاح أو الخطوة الجاية';

  @override
  String get agentTaskChatSend => 'ابعت';

  @override
  String get agentTaskChatSentSnack => 'اتبعتت. المهندس شغال عليها.';

  @override
  String get agentTaskChatWaitNote =>
      'تقدر تبعت رسالة للمهندس لما الدور ده يخلص.';

  @override
  String get agentTaskConversationHeading => 'قبل كده في البناء ده';

  @override
  String get agentTaskEngineerSaid => 'المهندس';

  @override
  String get agentTaskOpenNextMessage => 'افتح الرسالة اللي بعدها في البناء ده';

  @override
  String get agentTaskOpenEarlierTurn => 'افتح الدور اللي دي ردّ عليه';

  @override
  String get agentTaskStoppingSnack => 'بنوقف المهمة. هتقف في ثواني.';

  @override
  String get agentTaskAlreadyFinishedSnack =>
      'المهمة دي كانت خلصت أصلاً، فمفيش حاجة اتغيرت.';

  @override
  String agentTasksCutoffNote(int count) {
    return 'بنعرض آخر $count مهمة. المهام الأقدم مش ظاهرة هنا.';
  }

  @override
  String get agentTaskDeliveryHeading => 'التسليم';

  @override
  String agentTaskStepPush(String branch) {
    return 'ارفع الشغل على $branch';
  }

  @override
  String get agentTaskStepPullRequest => 'افتح الـ pull request المسودة';

  @override
  String get agentTaskStepPackage => 'اعمل المشروع ملف ZIP';

  @override
  String get agentTaskStepDone => 'خلص';

  @override
  String get agentTaskStepWaiting => 'مستني موافقتك';

  @override
  String get agentTaskStepToDo => 'لسه';

  @override
  String get agentTaskDeliveredHeading => 'اتسلّم';

  @override
  String get agentTaskOpenPullRequest => 'افتح الـ pull request';

  @override
  String get agentTaskDownloadZip => 'نزّل ملف ZIP';

  @override
  String agentTaskZipDetails(int files, String size) {
    return '$files ملف، $size';
  }

  @override
  String agentTaskZipSkipped(String names) {
    return 'مش متضمّن (مش نص): $names';
  }

  @override
  String agentTaskZipSaved(String name) {
    return 'اتحفظ $name.';
  }

  @override
  String get agentTaskZipExpired =>
      'التنزيل ده انتهت صلاحيته. اطلب من المهندس يعمل المشروع ZIP تاني.';

  @override
  String get agentTaskFolderResult =>
      'الملفات في الفولدر اللي اخترته على جهازك.';

  @override
  String get agentTaskCouldNotOpen => 'معرفتش أفتح اللينك.';

  @override
  String agentTaskCallRepo(String value) {
    return 'المستودع: $value';
  }

  @override
  String agentTaskCallBranch(String value) {
    return 'الفرع: $value';
  }

  @override
  String agentTaskCallBase(String value) {
    return 'إلى: $value';
  }

  @override
  String agentTaskCallTitle(String value) {
    return 'العنوان: $value';
  }

  @override
  String agentTaskCallFiles(int count) {
    return 'الملفات: $count';
  }

  @override
  String agentTaskCallCommand(String value) {
    return 'الأمر: $value';
  }

  @override
  String agentTaskCallPath(String value) {
    return 'الملف: $value';
  }

  @override
  String get newProjectTitle => 'بناء جديد';

  @override
  String get newProjectSpecLabel => 'عايز يتبني إيه؟';

  @override
  String get newProjectSpecHint =>
      'اوصف اللي عايز تبنيه: بيعمل إيه، مين هيستخدمه، المميزات، أي تقنية عايزها، وهتعرف إزاي إنه خلص.';

  @override
  String newProjectCounter(int count, int max) {
    return '$count / $max';
  }

  @override
  String newProjectTooLong(int max) {
    return 'الوصف أطول من حد الـ $max حرف.';
  }

  @override
  String get newProjectFilesHeading => 'الملفات';

  @override
  String get newProjectAttach => 'أرفق ملفات';

  @override
  String get newProjectAttachNote =>
      'أي نوع. المستندات والجداول والـ PDF والكود والنصوص وملفات ZIP بتتقري كاملة للمحلل؛ الملفات التانية بتترفق باسمها.';

  @override
  String get attachStatusRead => 'اتقرا';

  @override
  String get attachStatusPartly => 'اتقرا جزء منه';

  @override
  String get attachStatusUnreadable => 'مرفق، مش مقروء';

  @override
  String get attachStatusUploading => 'بيترفع…';

  @override
  String get attachStatusFailed => 'الرفع فشل';

  @override
  String attachTooLarge(String limit) {
    return 'الملف ده أكبر من حد $limit لمرفقات المشروع. ارفع ملف أصغر أو قسّمه.';
  }

  @override
  String get attachRemove => 'شيل';

  @override
  String get attachRetry => 'حاول تاني';

  @override
  String get newProjectDeliveryHeading => 'التسليم';

  @override
  String get newProjectUseRepo => 'استخدم مستودع GitHub';

  @override
  String get newProjectUseRepoNote =>
      'الكود هيوصل كـ pull request مسودة من فرع الوكلاء بيعملوه.';

  @override
  String get newProjectNoRepoCloud =>
      'من غير مستودع، البناء على السحابة بيتسلّم كملف ZIP تنزّله.';

  @override
  String get newProjectNoRepoDesktop =>
      'من غير مستودع، الملفات بتتكتب في الفولدر بتاعك على الجهاز ده.';

  @override
  String get newProjectRepoLabel => 'المستودع';

  @override
  String get newProjectBaseLabel => 'الـ pull request على فرع';

  @override
  String get newProjectBaseHint => 'سيبه فاضي للفرع الأساسي للمستودع';

  @override
  String get newProjectBaseInvalid => 'ده مش اسم فرع صحيح.';

  @override
  String get newProjectConnectGithub => 'اربط GitHub عشان تختار مستودع';

  @override
  String get newProjectNoRepos =>
      'حساب GitHub بتاعك مفيهوش مستودعات تقدر ترفع عليها.';

  @override
  String get newProjectRunsHeading => 'هيشتغل فين';

  @override
  String get newProjectRunsCloud => 'السحابة';

  @override
  String get newProjectRunsDesktop => 'الجهاز ده';

  @override
  String get newProjectRunsDesktopNote => 'محتاج AURA Desktop متربط بحسابك.';

  @override
  String get newProjectSubmit => 'اطلب خطة من المحلل';

  @override
  String get newProjectSubmitted => 'اتبعت. المحلل بيكتب الخطة.';

  @override
  String get notifPlanReadyTitle => 'في خطة جاهزة';

  @override
  String get notifPlanReadyMessage => 'خطة المحلل مستنية مراجعتك.';

  @override
  String get notifTaskFinishedTitle => 'البناء خلص';

  @override
  String get notifTaskFinishedMessage =>
      'المهندس خلص. افتحه عشان تشوف اللي اتسلّم.';

  @override
  String get notifTaskStoppedTitle => 'البناء وقف';

  @override
  String get notifTaskStoppedMessage => 'المهندس مكمّلش. افتحه عشان تعرف ليه.';

  @override
  String get agentTaskTryAgain => 'حاول تاني';

  @override
  String get agentTaskRetriedSnack => 'بنحاول تاني.';

  @override
  String agentTaskRunningFor(int minutes) {
    return 'شغّال من $minutes دقيقة';
  }

  @override
  String agentTaskQueuedPosition(int position) {
    return 'مستني يبدأ (رقم $position في الطابور)';
  }

  @override
  String get agentTaskLongNote =>
      'البناء ممكن ياخد كذا دقيقة. تقدر تسيب الصفحة دي؛ هيوصلك إشعار لما يحتاجك أو يخلص.';

  @override
  String agentTaskStepOf(int step, int total, String current) {
    return 'الخطوة $step من $total: $current';
  }

  @override
  String agentTaskStepsDone(int done, int total) {
    return 'خلصت $done من $total خطوات';
  }

  @override
  String get newProjectRunsDesktopOffline =>
      'مفيش كمبيوتر متوصل. افتح AURA Desktop وسجّل دخول عشان البناء يشتغل عليه.';

  @override
  String get webTasksPaneTitle => 'اختار مهمة';

  @override
  String get webTasksPaneMessage =>
      'اختار مهمة من القايمة تشوف خطتها وتقدمها ونتيجتها.';

  @override
  String get projectChainPlanned => 'المحلل عمل الخطة';

  @override
  String projectChainRevised(int count) {
    return 'الخطة اتعدلت $count مرات';
  }

  @override
  String get projectChainBuilt => 'المحلل عمل الخطة والمهندس بناها';

  @override
  String get historyProjectsHeading => 'عمليات بناء جارية';

  @override
  String get historySeeAllProjects => 'عرض كل عمليات البناء';

  @override
  String get agentTaskPrivateContentUnavailable =>
      'مفيش موديل على السيرفر ده مسموح له يقرا المحتوى الخاص بالمهمة دي (الملفات المرفقة أو مستنداتك أو الكود) دلوقتي. جرّب تاني لما الموديل الخاص بالسيرفر يرجع، أو اسأل اللي بيشغّل سيرفر AURA بتاعك.';

  @override
  String get agentTaskModelUnavailable =>
      'مفيش موديل على السيرفر ردّ. جرّب تاني كمان شوية.';

  @override
  String get agentTaskAllowanceSpent =>
      'رصيد الموديل بتاع حسابك النهارده خلص. جرّب تاني بعد ما يتجدد.';

  @override
  String get planTokensTitle => 'الرموز لكل عضو';

  @override
  String planTokensPerMember(String allowed) {
    return 'يمكن لكل عضو استخدام $allowed رمز شهريًا في مساحة العمل هذه.';
  }

  @override
  String get planTokensUnlimited => 'لا تضع هذه الخطة حدًا للرموز.';

  @override
  String get planTokensExplainer =>
      'الرموز هي ما يقرؤه النموذج ويكتبه في كل رسالة. يمكن للعضو الذي يبلغ الحد أن يرسل مجددًا عند بداية الشهر التالي، ويحتفظ زملاؤه بحصصهم.';

  @override
  String get planTokensYou => 'أنت';

  @override
  String planTokensUsedOf(String used, String allowed) {
    return '$used من $allowed';
  }

  @override
  String planTokensUsed(String used) {
    return 'استُخدم $used';
  }

  @override
  String get planTokensYouReached => 'استخدمت رموزك لهذا الشهر.';

  @override
  String get planTokensMemberReached => 'استخدم رموز هذا الشهر.';

  @override
  String get planTokensOnlyYours =>
      'يرى المالكون والمشرفون استخدام كل الأعضاء.';

  @override
  String usagePlanTokens(String used, String allowed) {
    return 'الرموز: $used من $allowed';
  }

  @override
  String get engineeringGithubWaiting =>
      'أكمل الربط في المتصفح. ستتحدث هذه الصفحة عند عودتك.';

  @override
  String get engineeringGithubCheckNow => 'تحقق الآن';

  @override
  String get ideSettingsTitle => 'الإعدادات';

  @override
  String get ideSettingsClose => 'قفل الإعدادات';

  @override
  String get ideSettingsSearch => 'دوّر في الإعدادات';

  @override
  String get ideSettingsCommonlyUsed => 'الأكثر استخدامًا';

  @override
  String get ideSettingsTextEditor => 'محرر النصوص';

  @override
  String get ideSettingsWorkbench => 'مساحة العمل';

  @override
  String get ideSettingsWindow => 'النافذة';

  @override
  String get ideSettingsFeatures => 'المميزات';

  @override
  String get ideSettingsAgent => 'الـ Agent';

  @override
  String get ideSettingsRemoteControl => 'التحكم عن بُعد';

  @override
  String get ideSettingsExtensions => 'الإضافات';

  @override
  String get ideSettingsColorTheme => 'ثيم الألوان';

  @override
  String get ideSettingsColorThemeDescription =>
      'بيحدد ثيم الألوان المستخدم في مساحة العمل.';

  @override
  String get ideSettingsProfileSubtitle => 'الحساب والأمان وتسجيل الخروج';

  @override
  String get ideSettingsAllAccount => 'كل إعدادات الحساب';

  @override
  String get ideCmdSettingsCoversFile => 'الإعدادات مغطية الملف';

  @override
  String get ideMenuFile => 'ملف';

  @override
  String get ideMenuEdit => 'تعديل';

  @override
  String get ideMenuSelection => 'تحديد';

  @override
  String get ideMenuView => 'عرض';

  @override
  String get ideMenuGo => 'انتقال';

  @override
  String get ideMenuRun => 'تشغيل';

  @override
  String get ideMenuTerminal => 'التيرمينال';

  @override
  String get ideMenuHelp => 'مساعدة';

  @override
  String get ideMenuApplication => 'قايمة التطبيق';

  @override
  String get ideMenuNewFile => 'ملف جديد';

  @override
  String get ideMenuNewWindow => 'شباك جديد';

  @override
  String get ideMenuOpenFile => 'فتح ملف...';

  @override
  String get ideMenuOpenFolder => 'فتح فولدر...';

  @override
  String get ideMenuOpenRecent => 'فتح الأخير';

  @override
  String get ideMenuSave => 'حفظ';

  @override
  String get ideMenuSaveAs => 'حفظ باسم...';

  @override
  String get ideMenuSaveAll => 'حفظ الكل';

  @override
  String get ideMenuAutoSave => 'حفظ تلقائي';

  @override
  String get ideMenuPreferences => 'التفضيلات';

  @override
  String get ideMenuCloseFolder => 'قفل الفولدر';

  @override
  String get ideMenuExit => 'خروج';

  @override
  String get ideMenuUndo => 'تراجع';

  @override
  String get ideMenuRedo => 'إعادة';

  @override
  String get ideMenuCut => 'قص';

  @override
  String get ideMenuCopy => 'نسخ';

  @override
  String get ideMenuPaste => 'لصق';

  @override
  String get ideMenuFind => 'بحث';

  @override
  String get ideMenuReplace => 'استبدال';

  @override
  String get ideMenuFindInFiles => 'بحث في الملفات';

  @override
  String get ideMenuToggleLineComment => 'تعليق السطر أو إلغاؤه';

  @override
  String get ideMenuToggleBlockComment => 'تعليق البلوك أو إلغاؤه';

  @override
  String get ideMenuSelectAll => 'تحديد الكل';

  @override
  String get ideMenuExpandSelection => 'توسيع التحديد';

  @override
  String get ideMenuShrinkSelection => 'تضييق التحديد';

  @override
  String get ideMenuCopyLineUp => 'نسخ السطر لفوق';

  @override
  String get ideMenuCopyLineDown => 'نسخ السطر لتحت';

  @override
  String get ideMenuMoveLineUp => 'نقل السطر لفوق';

  @override
  String get ideMenuMoveLineDown => 'نقل السطر لتحت';

  @override
  String get ideMenuAddCursorAbove => 'إضافة مؤشر فوق';

  @override
  String get ideMenuAddCursorBelow => 'إضافة مؤشر تحت';

  @override
  String get ideMenuCommandPalette => 'لوحة الأوامر...';

  @override
  String get ideMenuOpenView => 'فتح عرض...';

  @override
  String get ideMenuAppearance => 'المظهر';

  @override
  String get ideMenuEditorLayout => 'ترتيب المحرر';

  @override
  String get ideMenuExplorer => 'المستكشف';

  @override
  String get ideMenuSearch => 'البحث';

  @override
  String get ideMenuSourceControl => 'التحكم في الإصدارات';

  @override
  String get ideMenuAgentTasks => 'مهام الـ Agent';

  @override
  String get ideMenuChat => 'الشات';

  @override
  String get ideMenuExtensions => 'الإضافات';

  @override
  String get ideMenuBack => 'رجوع';

  @override
  String get ideMenuForward => 'قدام';

  @override
  String get ideMenuGoToSymbol => 'روح لرمز...';

  @override
  String get ideMenuGoToDefinition => 'روح للتعريف';

  @override
  String get ideMenuGoToLine => 'روح لسطر/عمود...';

  @override
  String get ideMenuNextProblem => 'المشكلة اللي بعدها';

  @override
  String get ideMenuPreviousProblem => 'المشكلة اللي قبلها';

  @override
  String get ideMenuStartDebugging => 'ابدأ الـ Debugging';

  @override
  String get ideMenuRunWithoutDebugging => 'شغّل من غير Debugging';

  @override
  String get ideMenuStopDebugging => 'وقّف الـ Debugging';

  @override
  String get ideMenuRestartDebugging => 'أعد تشغيل الـ Debugging';

  @override
  String get ideMenuOpenConfigurations => 'فتح إعدادات التشغيل';

  @override
  String get ideMenuAddConfiguration => 'إضافة إعداد...';

  @override
  String get ideMenuStepOver => 'تخطّي الخطوة';

  @override
  String get ideMenuStepInto => 'ادخل في الخطوة';

  @override
  String get ideMenuStepOut => 'اخرج من الخطوة';

  @override
  String get ideMenuToggleBreakpoint => 'تفعيل أو إلغاء Breakpoint';

  @override
  String get ideMenuNewTerminal => 'تيرمينال جديد';

  @override
  String get ideMenuSplitTerminal => 'تقسيم التيرمينال';

  @override
  String get ideMenuRunTask => 'تشغيل Task...';

  @override
  String get ideMenuRunBuildTask => 'تشغيل Build Task...';

  @override
  String get ideMenuRunActiveFile => 'تشغيل الملف المفتوح';

  @override
  String get ideMenuConfigureTasks => 'ضبط الـ Tasks...';

  @override
  String get ideMenuWelcome => 'الترحيب';

  @override
  String get ideMenuDocumentation => 'التوثيق';

  @override
  String get ideMenuShowAllCommands => 'إظهار كل الأوامر';

  @override
  String get ideMenuKeyboardShortcuts => 'اختصارات الكيبورد';

  @override
  String get ideMenuReportIssue => 'الإبلاغ عن مشكلة';

  @override
  String get ideMenuToggleDevTools => 'أدوات المطورين';

  @override
  String get ideMenuCheckForUpdates => 'دوّر على تحديثات...';

  @override
  String get ideMenuAbout => 'عن البرنامج';

  @override
  String get ideCmdGroupEdit => 'تعديل';

  @override
  String get ideCmdExit => 'اقفل AURA AI IDE';

  @override
  String get ideCmdShowProblems => 'إظهار المشاكل';

  @override
  String get ideCmdShowOutput => 'إظهار الـ Output';

  @override
  String get ideCmdShowDebugConsole => 'إظهار الـ Debug Console';

  @override
  String get ideCmdEditUseMenu => 'استخدم قايمة تعديل أو الكيبورد';

  @override
  String get ideCmdNoTextFocus => 'مفيش خانة كتابة كانت متحددة';

  @override
  String get ideCmdNothingSelected => 'مفيش حاجة متحددة';

  @override
  String get ideCmdReadOnlyText => 'النص ده مينفعش يتعدّل';

  @override
  String get ideCmdNeedsWindow => 'افتحه من شباك الـ IDE';

  @override
  String get ideTitleShowChat => 'إظهار الشات';

  @override
  String get ideTitleHideChat => 'إخفاء الشات';

  @override
  String get ideWindowMinimize => 'تصغير';

  @override
  String get ideWindowMaximize => 'تكبير';

  @override
  String get ideWindowClose => 'قفل';

  @override
  String ideTitleSearch(String shortcut) {
    return 'دوّر في الأوامر ($shortcut)';
  }

  @override
  String get engineerActivityTitle => 'النشاط';

  @override
  String get engineerCloudWorkspacesTitle => 'مساحات الشغل السحابية';

  @override
  String get engineerNewSession => 'جلسة جديدة';

  @override
  String get engineerMore => 'المزيد';

  @override
  String get engineerSearchSessions => 'دوّر في الجلسات';

  @override
  String get engineerSectionActive => 'الشغالة';

  @override
  String get engineerSectionEarlier => 'قبل كده';

  @override
  String get engineerShowArchived => 'اعرض المؤرشف';

  @override
  String get engineerHideArchived => 'اخفي المؤرشف';

  @override
  String get engineerStatusNeedsApproval => 'محتاجة موافقتك';

  @override
  String get engineerStatusRunning => 'شغالة';

  @override
  String get engineerStatusDone => 'خلصت';

  @override
  String get engineerStatusFailed => 'فشلت';

  @override
  String get engineerStatusStoppedEarly => 'وقفت قبل ما تخلص';

  @override
  String get engineerStatusStopped => 'اتوقفت';

  @override
  String get engineerUntitledSession => 'جلسة من غير اسم';

  @override
  String get engineerNoSessionsTitle => 'مفيش جلسات كود لسه';

  @override
  String get engineerNoSessionsMessage =>
      'ابدأ جلسة واسأل المهندس عن الكود بتاعك.';

  @override
  String get engineerNoSessionsMatch => 'مفيش جلسات مطابقة';

  @override
  String get engineerMenuRemoteControl => 'التحكم عن بُعد';

  @override
  String get engineerMenuRunHistory => 'سجل العمليات';

  @override
  String get engineerMenuUsage => 'الاستهلاك';

  @override
  String get engineerMenuGithub => 'ربط GitHub';

  @override
  String get engineerMenuPreferences => 'إعدادات المهندس';

  @override
  String get engineerMenuDaemon => 'خدمة الكمبيوتر';

  @override
  String get engineerMenuNotifications => 'الإشعارات';

  @override
  String get engineerJustNow => 'دلوقتي';

  @override
  String engineerMinutesAgo(int count) {
    return 'من $count دقيقة';
  }

  @override
  String get engineerYesterday => 'امبارح';

  @override
  String engineerOnComputer(String folder) {
    return 'على الكمبيوتر · $folder';
  }

  @override
  String get engineerSessionNoFolder => 'من غير فولدر';

  @override
  String engineerSessionWorkingIn(String folder) {
    return 'شغال في $folder';
  }

  @override
  String get engineerSessionChangeFolder => 'غيّر';

  @override
  String get engineerSessionChooseFolder => 'اختار فولدر أو كمّل من غيره';

  @override
  String get engineerSessionContinueWithout => 'كمّل من غيره';

  @override
  String get engineerSessionFolderNotShared =>
      'الكمبيوتر مبقاش بيشارك الفولدر ده';

  @override
  String get engineerDetailsNotOnPhone => 'التفاصيل مش متاحة على الموبايل ده.';

  @override
  String get engineerApprove => 'وافق';

  @override
  String get engineerDeny => 'ارفض';

  @override
  String get engineerWhereLabel => 'فين';

  @override
  String get engineerWhereComputer => 'الكمبيوتر';

  @override
  String get engineerWhereCloud => 'السحابة';

  @override
  String get engineerWhereNoCode => 'من غير كود';

  @override
  String get engineerFirstMessageHint => 'AURA يشتغل على إيه؟';

  @override
  String get engineerStartSession => 'ابدأ';

  @override
  String get engineerPaneTitle => 'اختار جلسة';

  @override
  String get engineerPaneMessage => 'اختار جلسة من القايمة تقراها وترد.';

  @override
  String get chatModelChipTooltip => 'اختر النموذج لهذه المحادثة';

  @override
  String get chatModelAutomatic => 'تلقائي';

  @override
  String get chatModelAutomaticDesc => 'AURA بيختار لكل رسالة';

  @override
  String get chatModelSheetTitle => 'مين يرد؟';

  @override
  String get chatModelSheetIntro => 'تقدر تغيّره في أي وقت.';

  @override
  String get chatModelPinnedNote =>
      'هذا النموذج وحده يجيب. إذا لم يكن متاحًا سيُطلب منك القرار؛ ولن يبدّل AURA النموذج نيابةً عنك.';

  @override
  String get chatModelLoadFailed =>
      'تعذّر تحميل النماذج. الوضع التلقائي ما زال يعمل.';

  @override
  String chatModelNotListed(String model) {
    return '$model (لم يعد متاحًا)';
  }

  @override
  String get chatModelOverrideNeededNotice =>
      'لم يُرسل: النموذج الذي اخترته يحتاج إلى تأكيدك لاستقبال محتوى هذه المحادثة.';

  @override
  String get chatModelUnavailableNotice =>
      'لم تتم الإجابة: النموذج الذي اخترته لا يستطيع الإجابة الآن.';

  @override
  String get chatModelOverrideRefusedNotice =>
      'متبعتتش: النموذج اللي اخترته مش مسموح له يقرا المستندات أو الذكريات اللي في المحادثة دي.';

  @override
  String chatModelOverrideTitle(String model) {
    return 'إرسال هذه المحادثة إلى $model؟';
  }

  @override
  String chatModelOverrideBody(
    String classification,
    String model,
    String ceiling,
  ) {
    return 'تحتوي هذه المحادثة على محتوى مصنّف $classification. النموذج $model مهيأ لاستقبال محتوى حتى مستوى $ceiling فقط، وتشغّله جهة خارجية. إذا تابعت فسيُرسل محتوى هذه المحادثة إليه. لم يُرسل شيء بعد.';
  }

  @override
  String get chatModelOverrideSend => 'أرسل على أي حال';

  @override
  String get chatModelRetry => 'جرّب تاني';

  @override
  String get chatModelUseAutomatic => 'استخدم التلقائي';

  @override
  String get chatModelDismiss => 'إغلاق';

  @override
  String get chatModelClassPublic => 'عام';

  @override
  String get chatModelClassInternal => 'داخلي';

  @override
  String get chatModelClassSensitive =>
      'حساس (مستنداتك أو ذاكرتك أو نتائج الأدوات)';

  @override
  String get chatModelTagDefault => 'الافتراضي';

  @override
  String get chatModelTagFast => 'سريع';

  @override
  String get chatModelTagBalanced => 'متوازن';

  @override
  String get chatModelTagStrong => 'قوي';

  @override
  String chatModelByOn(String maker, String host) {
    return 'من $maker على $host';
  }

  @override
  String chatModelBy(String maker) {
    return 'من $maker';
  }

  @override
  String chatModelOn(String host) {
    return 'على $host';
  }

  @override
  String get chatModelUseAllRound => 'مناسب لأغلب الأسئلة';

  @override
  String get chatModelUseShortQuestions => 'للأسئلة القصيرة';

  @override
  String get chatModelUseQuickWriting => 'كتابة سريعة وواضحة';

  @override
  String get chatModelUseCarefulWriting => 'كتابة دقيقة ومفصّلة';

  @override
  String get chatModelUseReasoning => 'للتفكير والحساب';

  @override
  String get chatModelUseLanguages => 'لغات كتير';

  @override
  String get chatModelUseCoding => 'للبرمجة';

  @override
  String get chatModelReadsDocuments => 'يقدر يستخدم مستنداتك';

  @override
  String get chatModelNoDocuments => 'مش بيشوف مستنداتك';

  @override
  String chatModelAtLimit(String time) {
    return 'وصل للحد المسموح، وراجع $time';
  }

  @override
  String get chatModelUseForNewChats => 'استخدمه في المحادثات الجديدة كمان';

  @override
  String get chatModelHowAutomaticChooses => 'التلقائي بيختار إزاي';

  @override
  String get chatModelNoneForCoding =>
      'مفيش نموذج تقدر تختاره للبرمجة هنا. التلقائي شغّال.';

  @override
  String chatModelLimitTitle(String model) {
    return '$model وصل للحد المسموح';
  }

  @override
  String chatModelLimitBody(String time) {
    return 'راجع $time. رسالتك محفوظة، ومفيش نموذج تاني شافها.';
  }

  @override
  String chatModelDownTitle(String model) {
    return '$model مش بيرد دلوقتي';
  }

  @override
  String get chatModelSavedBody => 'رسالتك محفوظة، ومفيش نموذج تاني شافها.';

  @override
  String get chatModelPrivateTitle => 'المحادثة دي فيها من مستنداتك أو ذكرياتك';

  @override
  String chatModelPrivateBody(String model) {
    return '$model مش مسموح له يقراها. تقدر تسأله في محادثة جديدة، أو تكمّل هنا بالتلقائي.';
  }

  @override
  String chatModelPrivateBodyHere(String model) {
    return '$model مش مسموح له يقراها. التلقائي يقدر يرد هنا.';
  }

  @override
  String chatModelGoneTitle(String model) {
    return '$model مبقاش متاح';
  }

  @override
  String get chatModelGoneBody => 'المحادثة رجعت للتلقائي. رسالتك محفوظة.';

  @override
  String chatModelCantTitle(String model) {
    return '$model مش هيقدر يرد على الرسالة دي';
  }

  @override
  String get chatModelCantPictures => 'مش بيقدر يشوف الصور. رسالتك محفوظة.';

  @override
  String get chatModelCantLength =>
      'المحادثة أطول من اللي يقدر يقراه. رسالتك محفوظة.';

  @override
  String get chatModelCantWork => 'مينفعش يتستخدم للشغل ده. رسالتك محفوظة.';

  @override
  String chatModelNewChat(String model) {
    return 'محادثة جديدة مع $model';
  }

  @override
  String get chatModelSendAutomatic => 'ابعتها بالتلقائي';

  @override
  String get chatModelPickAnother => 'اختار نموذج تاني';

  @override
  String chatTurnPickedWithoutPrivate(String model) {
    return '$model رد من غير ملفاتك وذكرياتك وأدواتك الشخصية، لأنه مش مسموح له يشوفها.';
  }

  @override
  String get chatTurnAskAutomatic => 'اسأل التلقائي بدالها';

  @override
  String get chatFormulaWaiting => 'فيه معادلة بتتكتب';

  @override
  String get ideRemotePairTile => 'إقران هاتف';

  @override
  String get ideRemoteIntro =>
      'اتحكم في الكمبيوتر ده من موبايلك. على الموبايل افتح الكود، ودوس على سطر الكمبيوتر فوق، وبعدها «احصل على رمز ربط». اكتب الرمز هنا خلال 10 دقايق؛ شكله XXXX-XXXX-XXXX.';

  @override
  String get ideRemoteTerminalTitle => 'اسمح بأوامر الترمنال من الموبايل';

  @override
  String get ideRemoteTerminalExplanation =>
      'مقفولة تلقائيًا. لما تفتحها، أمر طلبه موبايل مربوط ممكن يشتغل في الترمنال على الكمبيوتر ده بعد ما توافق عليه. تعديل الملفات حاجة منفصلة، وكل أمر لسه لازم توافق عليه الأول، من الموبايل أو من هنا.';

  @override
  String get ideRemoteTerminalConfirmTitle =>
      'تسمح بأوامر الترمنال من موبايلك؟';

  @override
  String get ideRemoteTerminalConfirmBody =>
      'الموبايل المربوط هيقدر يطلب من المهندس يشغّل أوامر في الفولدرات المسموح بيها على الكمبيوتر ده. كل أمر لسه هيستنى موافقتك، من الموبايل أو من هنا. تقدر تقفلها من هنا في أي وقت.';

  @override
  String ideRemoteTerminalFailed(String error) {
    return 'مقدرناش نغيّر إعداد الترمنال: $error';
  }

  @override
  String get ideRemoteApprovalEachTitle => 'اطلب موافقة على كل إجراء';

  @override
  String get ideRemoteApprovalEachExplanation =>
      'مقفولة تلقائيًا. في أي فولدر مش موثوق، كل أمر أو تغيير ملف جاي من موبايل مربوط بيستنى موافقتك هنا كمان على طول. لما تفتحها، نفس الكلام بيحصل في الفولدرات الموثوقة كمان، فوق الموافقة الأولى من الموبايل أو من هنا. لو رفضت، الموبايل بيستلم رفض.';

  @override
  String get ideRemoteKeyLabel => 'مفتاح الإقران';

  @override
  String get ideRemoteKeyHint => 'مثال: XXXX-XXXX-XXXX';

  @override
  String get ideRemotePair => 'إقران الهاتف';

  @override
  String get ideRemotePaired => 'تم إقران الهاتف.';

  @override
  String get ideRemoteNoPhones => 'لا يوجد هاتف مقترن.';

  @override
  String get ideRemotePhonesTitle => 'الهواتف المقترنة';

  @override
  String get ideRemoteUnnamedPhone => 'هاتف';

  @override
  String get ideRemoteUnlink => 'إلغاء الربط';

  @override
  String get ideRemoteKeyInvalid =>
      'المفتاح خاطئ أو منتهي أو مستخدم. اطلب مفتاحًا جديدًا من الهاتف.';

  @override
  String get ideRemoteTooMany => 'مفاتيح خاطئة كثيرة. حاول بعد بضع دقائق.';

  @override
  String get ideRemoteFailed =>
      'تعذّر الوصول إلى AURA. تحقق من الاتصال وحاول مجددًا.';

  @override
  String get ideRemoteApprovalNote =>
      'كل أمر أو تعديل ملف يبدأ من الهاتف ينتظر موافقتك أولًا، على الهاتف أو هنا على الكمبيوتر. ويظل مفتاح \"السماح بالتحكم من أجهزة أخرى\" في هذا الكمبيوتر ساريًا.';

  @override
  String get engineerNotifTitle => 'الإشعارات';

  @override
  String get engineerNotifIntro =>
      'التنبيهات بتوصل موبايلك وهو مقفول. بتقول إيه اللي حصل بس، مش كان بيعمل إيه.';

  @override
  String get engineerNotifNeedsApproval => 'محتاج موافقة';

  @override
  String get engineerNotifNeedsApprovalHelp =>
      'جلسة مستنية موافقتك، أو خطة بناء جاهزة للمراجعة.';

  @override
  String get engineerNotifFinished => 'الجلسة خلصت';

  @override
  String get engineerNotifFinishedHelp => 'جلسة أو بناء خلص.';

  @override
  String get engineerNotifFailed => 'أخطاء واختبارات فشلت';

  @override
  String get engineerNotifFailedHelp =>
      'جلسة فشلت، أو آخر أمر أو اختبار فيها فشل.';

  @override
  String get engineerQuietTitle => 'ساعات الهدوء';

  @override
  String get engineerQuietHelp =>
      'مفيش تنبيهات خالص في الفترة دي. بتفضل تظهر جوه التطبيق.';

  @override
  String get engineerQuietFrom => 'من';

  @override
  String get engineerQuietTo => 'إلى';

  @override
  String engineerQuietZone(String zone) {
    return 'المنطقة الزمنية: $zone';
  }

  @override
  String get engineerNotifDenied =>
      'التنبيهات مقفولة من إعدادات موبايلك. فعّلها من هناك علشان توصلك والموبايل مقفول.';

  @override
  String get engineerNotifUnsupported =>
      'الجهاز ده لسه مبيستقبلش التنبيهات. بتظهر جوه التطبيق.';

  @override
  String get engineerNotifSaveFailed => 'معرفناش نحفظ إعداداتك. جرّب تاني.';

  @override
  String get engineerRcTitle => 'التحكم عن بُعد';

  @override
  String get engineerRcDesktops => 'أجهزة الكمبيوتر المتصلة';

  @override
  String get engineerRcNone => 'مفيش كمبيوتر مربوط';

  @override
  String get engineerRcNoneMessage =>
      'افتح AURA AI IDE على الكمبيوتر وسجّل دخول بنفس الحساب. هيظهر هنا أول ما يتربط.';

  @override
  String get engineerRcOnline => 'متصل';

  @override
  String get engineerRcOffline => 'مش متصل';

  @override
  String engineerRcLastSeen(String when) {
    return 'آخر ظهور $when';
  }

  @override
  String get engineerRcNeverSeen => 'لسه ما ظهرش';

  @override
  String get engineerRcRemoteOn => 'التحكم عن بُعد شغال';

  @override
  String get engineerRcRemoteOff => 'التحكم عن بُعد مقفول على الكمبيوتر';

  @override
  String get engineerRcSilent => 'هناك حاسوب متصل لكنه لا يستجيب الآن.';

  @override
  String get engineerRcDisconnect => 'افصل';

  @override
  String engineerRcDisconnectTitle(String name) {
    return 'تفصل $name؟';
  }

  @override
  String get engineerRcDisconnectBody =>
      'لازم الكمبيوتر يتربط تاني قبل ما المهندس يقدر يستخدمه.';

  @override
  String get engineerRcDisconnected => 'اتفصل';

  @override
  String get engineerRcOldServer => 'السيرفر ده لسه مبيعرضش أجهزتك.';

  @override
  String get engineerRcUnnamed => 'كمبيوتر من غير اسم';

  @override
  String get engineerChangesTitle => 'التغييرات';

  @override
  String get engineerChangesCopy => 'انسخ';

  @override
  String get engineerChangesCut => 'كبير أوي ومش هيتعرض كله. الآخر مقصوص.';

  @override
  String get engineerChangesSecret => 'الملف ده مش بيتعرض.';

  @override
  String get engineerChangesBasis =>
      'متبني على اللي المهندس اتطلب منه يغيّره، مش على الملف اللي على كمبيوترك.';

  @override
  String get engineerChangesNone => 'مفيش تغيير متسجّل.';

  @override
  String engineerChangeCounts(int added, int removed) {
    return 'أضاف $added · حذف $removed';
  }

  @override
  String engineerChangeCountsUnknown(int added) {
    return 'أضاف $added';
  }

  @override
  String get ideRemoteIdle => 'خامل: بانتظار إعادة اتصال الهاتف';

  @override
  String get ideRemoteIdleNever => 'لا تقطع الاتصال أبدًا';

  @override
  String ideRemoteIdleMinutes(int minutes) {
    return 'بعد $minutes دقيقة من الخمول';
  }

  @override
  String get ideRemoteIdleNote =>
      'الهاتف الذي يصمت بعد المهلة ينقطع هنا. يعيد الاتصال من الهاتف دون مفتاح جديد.';

  @override
  String get engineerRcPair => 'اربط كمبيوتر';

  @override
  String get engineerRcKeyHelp =>
      'على الكمبيوتر افتح AURA AI IDE، وادخل على الإعدادات ثم التحكم عن بُعد، واكتب المفتاح ده.';

  @override
  String get engineerRcKeyExpires => 'بيشتغل مرة واحدة، لمدة ١٠ دقايق.';

  @override
  String engineerRcKeyLinked(String name) {
    return '$name اتوصّل';
  }

  @override
  String get engineerRcKeyExpired => 'المفتاح خلص. اعمل واحد جديد.';

  @override
  String get engineerRcKeyFailed => 'معرفناش نعمل مفتاح. جرّب تاني.';

  @override
  String get engineerRcKeyNew => 'مفتاح جديد';

  @override
  String get engineerRcIdle => 'اتفصل بسبب عدم النشاط';

  @override
  String get engineerBlockPassed => 'نجح';

  @override
  String engineerBlockExitCode(int code) {
    return 'فشل، رمز الخروج $code';
  }

  @override
  String get engineerBlockCut => 'المخرجات مقصوصة: طويلة أوي على العرض الكامل.';

  @override
  String get engineerBlockTestsPassed => 'الاختبارات نجحت';

  @override
  String get engineerBlockTestsFailed => 'الاختبارات فشلت';

  @override
  String get engineerRcReconnect => 'أعد الاتصال';

  @override
  String get engineerProjectsTitle => 'المشاريع';

  @override
  String get engineerProjectsNone => 'لسه مفيش مشاريع';

  @override
  String get engineerProjectsNoneMessage =>
      'المشاريع بتظهر هنا لما AURA AI IDE على كمبيوتر مربوط ينشرها.';

  @override
  String get engineerProjectsOldServer => 'السيرفر ده لسه مبيعرضش المشاريع.';

  @override
  String engineerProjectFiles(int count) {
    return '$count ملف';
  }

  @override
  String engineerProjectSessions(int count) {
    return '$count جلسة';
  }

  @override
  String get engineerProjectOffline => 'الكمبيوتر مش متصل';

  @override
  String get engineerProjectNoSessions => 'مفيش جلسات في المشروع ده';

  @override
  String get engineerRemoteSession => 'جلسة من IDE';

  @override
  String get engineerRemoteStatusRunning => 'شغّالة';

  @override
  String get engineerRemoteStatusWaiting => 'مستنية موافقة';

  @override
  String get engineerRemoteStatusDone => 'خلصت';

  @override
  String get engineerRemoteStatusFailed => 'فشلت';

  @override
  String get engineerRemoteMessageHint => 'ابعت رسالة للجلسة…';

  @override
  String get engineerRemoteStop => 'إيقاف';

  @override
  String get engineerRemoteIdle =>
      'الكمبيوتر ده اتفصل بسبب عدم النشاط. أعد الاتصال وبعدين ابعت تاني.';

  @override
  String get engineerRemoteOffline => 'الكمبيوتر ده مش متصل. مفيش حاجة اتبعتت.';

  @override
  String get engineerRemoteControlOff =>
      'التحكم عن بُعد مقفول على الكمبيوتر ده. مفيش حاجة اتبعتت. شغّل «اسمح بالتحكم من موبايلي ومن الويب» على الكمبيوتر.';

  @override
  String get engineerRemoteGone => 'الجلسة دي مبقتش متاحة.';

  @override
  String get engineerRemoteLost => 'فقدنا الاتصال بالجلسة دي.';

  @override
  String get engineerRemoteRetry => 'جرّب تاني';

  @override
  String get engineerRemoteNoEvents => 'لسه مفيش حاجة حصلت في الجلسة دي.';

  @override
  String get engineerRemoteSent => 'اتبعتت للكمبيوتر';

  @override
  String get engineerRemoteDiffNone => 'الـ IDE ما بلّغش عن الملف ده.';

  @override
  String get coreApiErrorClientFailure =>
      'حصلت مشكلة على الجهاز ده. جرّب تاني.';

  @override
  String get webStorageNotDurableBanner =>
      'المتصفح مش بيحفظ البيانات على الجهاز ده؛ التغييرات بتتزامن بس طول ما التاب ده مفتوح.';

  @override
  String get webStorageOpenFailedBanner =>
      'المتصفح ما قدرش يفتح التخزين المحلي، فمفيش حاجة بتتحفظ على الجهاز ده. التغييرات بتتزامن بس طول ما التاب ده مفتوح.';

  @override
  String get webStorageBannerDismiss => 'إخفاء';

  @override
  String chatImageTotalTooLarge(String name, String mb) {
    return '$name ما اتضافتش: الرسالة الواحدة تشيل $mb MB صور بالكتير.';
  }

  @override
  String get identityPopupBlocked =>
      'المتصفح قفل نافذة تسجيل الدخول. اسمح بالنوافذ المنبثقة للموقع ده وجرّب تاني.';

  @override
  String get identityNotConfigured =>
      'طريقة الدخول دي لسه مش متظبطة في AURA. اختار طريقة تانية.';

  @override
  String get engineeringGithubLinkHint =>
      'المتصفح ما فتحش GitHub. افتح اللينك ده عشان تكمّل، أو انسخه وحطّه في تاب جديد.';

  @override
  String get engineeringGithubOpenLink => 'افتح GitHub';

  @override
  String get engineeringGithubCopyLink => 'انسخ اللينك';

  @override
  String get engineeringGithubLinkCopied =>
      'اللينك اتنسخ. حطّه في تاب في المتصفح عشان تكمّل.';

  @override
  String get twoStepEnterKeyWeb =>
      'في تطبيق المصادقة، اختار إضافة حساب بمفتاح الإعداد، واكتب المفتاح ده، وبعدين اكتب الكود اللي من 6 أرقام اللي بيظهر.';

  @override
  String desktopSignInConfirmTarget(int port) {
    return 'تسجيل دخول لتطبيق AURA على الكمبيوتر ده (المنفذ $port).';
  }

  @override
  String get desktopSignInConfirmHint =>
      'كمّل بس لو لسه بادئ ده من تطبيق AURA على الكمبيوتر. لو حد بعتلك اللينك ده، اقفل التاب.';

  @override
  String get desktopSignInContinue => 'كمّل';

  @override
  String get desktopSignInReplacesSession =>
      'إنت مسجّل دخول في AURA في المتصفح ده أصلاً. لو كمّلت هيتغيّر تسجيل الدخول ده في تابات AURA التانية المفتوحة، والمتصفح ده هيتسجّل خروجه بعدها.';

  @override
  String get desktopSignInOpenApp => 'افتح تطبيق AURA على الكمبيوتر';

  @override
  String get desktopSignInSignOutFailed =>
      'معرفناش نسجّل خروجك من المتصفح ده. افتح إعدادات AURA وسجّل خروج من هنا، خصوصاً لو الكمبيوتر مشترك.';

  @override
  String markdownImageTapToLoad(String host) {
    return 'صورة من $host - المس للتحميل';
  }

  @override
  String get markdownImageLoadFailed => 'تعذّر تحميل هذه الصورة';

  @override
  String get engineeringGithubNeedsReconnect =>
      'GitHub مربوط، بس AURA مش قادر يستخدمه';

  @override
  String get engineeringGithubReconnect => 'اربط GitHub تاني';

  @override
  String get engineeringGithubReasonExpired =>
      'GitHub مبقاش بيقبل تسجيل الدخول المحفوظ (انتهى أو اتلغى). اربط تاني عشان الـ Engineer يرجعله أدوات GitHub.';

  @override
  String get engineeringGithubReasonGeneric =>
      'الـ Engineer مش قادر يستخدم ربط GitHub ده دلوقتي. إعادة الربط بتحلها غالباً.';

  @override
  String get engineeringGithubDisconnectTitle => 'تفصل GitHub؟';

  @override
  String get engineeringGithubDisconnectBody =>
      'أدوات GitHub بتاعة الـ Engineer (المستودعات والفروع وطلبات الدمج) هتوقف لحد ما تربط تاني.';

  @override
  String get engineeringGithubTimedOut =>
      'العملية ما خلصتش. لو وافقت لـ AURA على GitHub، اتأكد تاني؛ غير كده جرّب تاني.';

  @override
  String get engineeringGithubTryAgain => 'جرّب تاني';

  @override
  String get engineeringGithubChecksFailed =>
      'معرفناش نتأكد من GitHub دلوقتي. اتأكد من النت وبعدين اتأكد تاني.';

  @override
  String get engineerCloudNotOnServer => 'السيرفر ده لسه مبيدعمش جلسات السحابة';

  @override
  String get engineerCloudReasonNotEntitled =>
      'الـEngineer مش في باقتك — بييجي مع Pro وTeam';

  @override
  String get engineerCloudReasonUnavailable =>
      'جلسات السحابة مقفولة على السيرفر دلوقتي';

  @override
  String get engineerCloudReasonGithub =>
      'اربط حساب GitHub بتاعك عشان تستخدم جلسات السحابة';

  @override
  String get engineerCloudReasonConsent =>
      'اقرا إشعار السحابة ووافق عليه عشان تستخدم جلسات السحابة';

  @override
  String get engineerCloudReasonHours => 'ساعات السحابة بتاعة الشهر ده خلصت';

  @override
  String get engineerCloudReasonCapacity =>
      'جلسات السحابة مزدحمة دلوقتي — جرّب كمان شوية';

  @override
  String get engineerCloudReasonOther => 'جلسات السحابة مش متاحة دلوقتي';

  @override
  String get engineerCloudConnectGithub => 'اربط GitHub';

  @override
  String get engineerCloudCheckAgain => 'اتأكد تاني';

  @override
  String get engineerCloudRepoLabel => 'الريبو';

  @override
  String get engineerCloudRepoNotConnected => 'GitHub لسه مش مربوط.';

  @override
  String get engineerCloudRepoEmpty =>
      'مفيش ريبوهات تتعرض. ثبّت GitHub App على الريبوهات بتاعتك وبعدين اتأكد تاني.';

  @override
  String get engineerCloudRepoLoadFailed => 'معرفناش نحمّل الريبوهات بتاعتك';

  @override
  String get engineerCloudCreateFailed => 'معرفناش نبدأ جلسة السحابة';

  @override
  String engineerCloudExistingSession(String repo) {
    return 'عندك جلسة سحابة مفتوحة للريبو $repo أصلًا. فتحناها — رسالتك في الخانة.';
  }

  @override
  String get engineerCloudConsentTitle => 'إشعار جلسات السحابة';

  @override
  String get engineerCloudConsentPending =>
      'نص الإشعار ده لسه ما اتوافقش عليه، فمش هينفع نفعّل جلسات السحابة.';

  @override
  String get engineerCloudConsentUpdate =>
      'السيرفر عايز إشعار أحدث من اللي في التطبيق ده. حدّث التطبيق عشان تقراه.';

  @override
  String get engineerCloudConsentAgree => 'موافق';

  @override
  String get engineerCloudConsentNotNow => 'مش دلوقتي';

  @override
  String get engineerCloudConsentFailed => 'معرفناش نسجّل ردك. جرّب تاني.';

  @override
  String get engineerCloudStatusRunning => 'شغّالة';

  @override
  String get engineerCloudStatusWaitingApproval => 'محتاجة موافقتك';

  @override
  String get engineerCloudStatusDone => 'خلصت';

  @override
  String get engineerCloudStatusFailed => 'فشلت';

  @override
  String get engineerCloudStatusStopped => 'اتوقفت';

  @override
  String get engineerCloudStatusExpired => 'انتهت';

  @override
  String get engineerCloudMessageHint => 'ابعت رسالة للجلسة دي…';

  @override
  String get engineerCloudSend => 'ابعت';

  @override
  String get engineerCloudStop => 'وقّف';

  @override
  String get engineerCloudStopFailed =>
      'معرفناش نوقّف الدور. ممكن يكون لسه شغّال — راجع تاني.';

  @override
  String get engineerCloudBusy =>
      'في دور شغّال دلوقتي. رسالتك محفوظة — ابعتها لما الدور يخلص.';

  @override
  String get engineerCloudServerRunOff =>
      'السيرفر ده لسه مبيشغّلش الأدوار في الخلفية، فالجلسة دي مش هتقبل رسايل.';

  @override
  String get engineerCloudLoadFailed => 'معرفناش نحمّل الجلسة دي';

  @override
  String get engineerCloudFollowLost =>
      'فقدنا الاتصال بالسيرفر. الدور لسه شغّال هناك — اتأكد تاني.';

  @override
  String get engineerCloudGap => 'جزء من ناتج الدور ده القديم مبقاش متاح.';

  @override
  String get engineerCloudArchive => 'أرشِف الجلسة';

  @override
  String get engineerCloudSessionNotFound => 'جلسة السحابة دي مبقتش موجودة.';

  @override
  String engineerApprovalExpires(String when) {
    return 'بتنتهي $when';
  }

  @override
  String get engineerApprovalExpired => 'الموافقة دي انتهت. مفيش حاجة اتنفّذت.';

  @override
  String get engineerRejectNotDelivered =>
      'مقدرناش نبلّغ السيرفر إنك رفضت. لحد ما تنتهي صلاحيته، الإجراء ده لسه ممكن يتوافق عليه من أجهزتك التانية.';

  @override
  String engineerApprovalRunsOnComputer(String folder) {
    return 'هيتنفّذ على الكمبيوتر بتاعك، في $folder';
  }

  @override
  String get engineerApprovalRunsOnServer =>
      'هيتنفّذ على سيرفر AURA، مش على الكمبيوتر بتاعك';

  @override
  String get engineerApproveBlockedOffline =>
      'مينفعش توافق دلوقتي: الكمبيوتر بتاعك مش متصل. لو وافقت هتضيع الموافقة دي قبل ما تتنفّذ.';

  @override
  String get engineerApproveBlockedRemoteOff =>
      'مينفعش توافق دلوقتي: التحكم من الموبايل مقفول على الكمبيوتر بتاعك. شغّله من AURA على الكمبيوتر الأول.';

  @override
  String get engineerApproveBlockedTerminal =>
      'الأمر ده مينفعش يتوافق عليه من الموبايل: الكمبيوتر بتاعك مش بيقبل أوامر تيرمينال منه. شغّل التحكم من الموبايل في AURA على الكمبيوتر، وبعدين اطلب تاني.';

  @override
  String get engineerNoticeNotPaired =>
      'الجلسة دي على كمبيوتر الموبايل ده مش مقترن بيه. تقدر تقراها هنا بس مش تتحكم فيها.';

  @override
  String get engineerNoticePair => 'اقترن علشان تتحكم';

  @override
  String get engineerNoticeWaitingAtComputer =>
      'مستنية موافقتك على الكمبيوتر. وافق عليها من هناك، الموبايل ده مش هيقدر يرد عليها.';

  @override
  String get engineerNoticeApprovalExpired =>
      'الموافقة دي انتهت ومفيش حاجة اتنفّذت. اطلب تاني علشان تاخد واحدة جديدة.';

  @override
  String get engineerNoticeAskAgain => 'اطلب تاني';

  @override
  String get engineerNoticeRemoteEnded =>
      'الكمبيوتر ده اتفصل بعد فترة من عدم النشاط. أعد الاتصال علشان تكمّل معاه.';

  @override
  String get engineerTabSessions => 'الجلسات';

  @override
  String get engineerTabProjects => 'المشاريع';

  @override
  String engineerComputersOnline(int online, int total) {
    return '$online من $total كمبيوتر متصل';
  }

  @override
  String get engineerComputerUnnamed => 'الكمبيوتر بتاعك';

  @override
  String get engineerComputerNonePaired => 'مفيش كمبيوتر مقترن';

  @override
  String get engineerComputerPairOffer => 'اقرن كمبيوتر';

  @override
  String get engineerBadgeCloud => 'سحابة';

  @override
  String get engineerBadgeIde => 'بيئة التطوير';

  @override
  String get engineerFileTabChanges => 'التغييرات';

  @override
  String get engineerFileTabFull => 'الملف كامل';

  @override
  String get engineerFileFullLocal =>
      'الملف كامل مش بيتحفظ للشغل اللي اتنفّذ على الكمبيوتر بتاعك. افتحه هناك علشان تشوفه كله.';

  @override
  String get engineerFileFullAsleep =>
      'مساحة عمل الجلسة دي نايمة، فمش هينفع نقرا الملف دلوقتي. هتصحى في المرة الجاية اللي الجلسة بتشتغل فيها.';

  @override
  String get engineerFileFullNone => 'الملف كامل ما اتبعتش مع التغيير ده.';

  @override
  String get engineerFileWithheldBinary =>
      'الملف ده ثنائي (binary) فمحتواه مش بيظهر.';

  @override
  String get engineerFileWithheldSymlink =>
      'ده رابط رمزي (symlink) فمحتواه مش بيظهر.';

  @override
  String get engineerFileWithheldTooLarge =>
      'الملف ده كبير أوي ومينفعش يتعرض هنا.';

  @override
  String get engineerFileWithheldDeleted => 'الجلسة مسحت الملف ده.';

  @override
  String get engineerFileFullCut => 'بيظهر بداية الملف بس.';

  @override
  String get engineerFileAsk => 'اسأل Aura عن التغيير ده…';

  @override
  String engineerFileAskMessage(String path) {
    return 'بخصوص التغيير في $path: ';
  }

  @override
  String get engineerFileUndoAction => 'تراجع عن التغيير ده';

  @override
  String get engineerFileUndoConfirmTitle => 'تتراجع عن التغيير ده؟';

  @override
  String engineerFileUndoConfirmBody(String path) {
    return '$path هيرجع زي ما كان قبل ما الجلسة دي تغيّره.';
  }

  @override
  String get engineerFileUndoConfirm => 'تراجع';

  @override
  String get engineerFileUndone => 'اتراجع عن التغيير.';

  @override
  String get engineerFileUndoPushed =>
      'التغيير ده اتعمله push بالفعل، فمينفعش يتراجع عنه من هنا.';

  @override
  String get engineerFileUndoNotChanged =>
      'الملف ده مبقاش متغيّر، فمفيش حاجة تتراجع عنها.';

  @override
  String get engineerFileUndoNoWorkspace =>
      'الجلسة دي مالهاش مساحة عمل علشان نتراجع فيها.';

  @override
  String get engineerFileUndoNeedsConfirmation =>
      'حسب إعدادات المراجعة بتاعتك، التراجع محتاج تأكيد مينفعش يتدّي من هنا.';

  @override
  String get engineerFileUndoFailed => 'مقدرناش نتراجع. مفيش حاجة اتغيّرت.';

  @override
  String get engineerChangedFilesTitle => 'الملفات المتغيّرة';

  @override
  String get engineerChangedFilesNone => 'الجلسة دي لسه ما غيّرتش أي ملفات.';

  @override
  String get engineerChangedFilesAsleep =>
      'مساحة العمل نايمة، فمش هينفع نعرض ملفاتها دلوقتي.';

  @override
  String get engineerFileStateUncommitted => 'لسه ما اتعملهاش commit';

  @override
  String get engineerFileStateCommitted => 'اتعملها commit';

  @override
  String get engineerFileStatePushed => 'اتعملها push';

  @override
  String get engineerFileOpen => 'افتح الملف';

  @override
  String get chatPanelTitle => 'المحادثة';

  @override
  String get chatPanelNew => 'محادثة جديدة';

  @override
  String get chatPanelHistory => 'سجل المحادثات';

  @override
  String get chatHistorySearchHint => 'ابحث في المحادثات';

  @override
  String get chatHistoryToday => 'النهارده';

  @override
  String get chatHistoryYesterday => 'امبارح';

  @override
  String get chatHistoryEarlier => 'أقدم';

  @override
  String get chatHistoryEmpty => 'مفيش محادثات لسه';

  @override
  String get chatHistoryNoMatch => 'مفيش محادثة مطابقة للبحث';

  @override
  String get chatHistoryUntitled => 'محادثة بدون عنوان';

  @override
  String get chatActionExplain => 'اشرح';

  @override
  String get chatActionFix => 'صلّح';

  @override
  String get chatActionTests => 'اكتب اختبارات';

  @override
  String get chatActionDocs => 'اكتب توثيق';

  @override
  String get chatActionNew => 'محادثة جديدة';

  @override
  String get chatActionClear => 'امسح الرسالة';

  @override
  String get chatMentionFile => 'ملف';

  @override
  String get chatMentionFolder => 'مجلد';

  @override
  String get chatMentionTerminal => 'ناتج التيرمينال';

  @override
  String get chatMentionChanges => 'تغييرات git';

  @override
  String get chatMentionProblems => 'المشاكل';

  @override
  String get chatSuggestionsLabel => 'اقتراحات';

  @override
  String get ideCmdDebugNoSession => 'مفيش جلسة تصحيح شغّالة';

  @override
  String get ideCmdDebugNotPaused => 'البرنامج مش واقف عند نقطة توقف';

  @override
  String get ideCmdDebugAlreadyRunning => 'في جلسة تصحيح شغّالة بالفعل';

  @override
  String get tabMenuClose => 'أغلق';

  @override
  String get tabMenuCloseOthers => 'أغلق الباقي';

  @override
  String get tabMenuCloseRight => 'أغلق اللي على اليمين';

  @override
  String get tabMenuCloseSaved => 'أغلق المحفوظ';

  @override
  String get tabMenuCloseAll => 'أغلق الكل';

  @override
  String get tabMenuPin => 'ثبّت';

  @override
  String get tabMenuUnpin => 'شيل التثبيت';

  @override
  String get tabMenuCopyPath => 'انسخ المسار';

  @override
  String get tabMenuCopyRelativePath => 'انسخ المسار النسبي';

  @override
  String get tabMenuRevealInExplorer => 'اعرضه في المستكشف';

  @override
  String get tabMenuSplitRight => 'قسّم لليمين';

  @override
  String tabSemanticsUnsaved(String title) {
    return '$title، فيه تغييرات متحفظتش';
  }

  @override
  String tabSemanticsPinned(String title) {
    return '$title، مثبّت';
  }

  @override
  String tabCloseTooltip(String title) {
    return 'أغلق $title';
  }

  @override
  String get ideCmdNextTab => 'التبويب التالي';

  @override
  String get ideCmdPreviousTab => 'التبويب السابق';

  @override
  String get panelResizeLabel => 'غيّر حجم اللوحة';

  @override
  String gitGraphLane(int lane, int lanes) {
    return 'خط الفرع $lane من $lanes';
  }

  @override
  String gitGraphLaneMerge(int lane, int lanes) {
    return 'خط الفرع $lane من $lanes، كوميت دمج';
  }

  @override
  String get chatPlanMenuItem => 'الخطة وتعريف الإنجاز';

  @override
  String get chatPlanSheetTitle => 'كيف تخطط هذه المحادثة';

  @override
  String get chatPlanSheetIntro =>
      'ينطبق على هذه المحادثة فقط وعلى هذا الجهاز. ولا يؤثر إلا عندما تتوفر للمساعد أدوات يستخدمها.';

  @override
  String get chatPlanToolsOff =>
      'الأدوات متوقفة في هذه المحادثة، فلن يُخطَّط لأي شيء.';

  @override
  String get chatPlanModeAutomatic => 'تلقائي';

  @override
  String get chatPlanModeAutomaticDesc =>
      'يقرر AURA لكل رسالة (الوضع الافتراضي).';

  @override
  String get chatPlanModeFast => 'سريع';

  @override
  String get chatPlanModeFastDesc =>
      'يجيب مباشرة دون تخطيط. أما الطلب الذي يتضمن تنفيذ إجراء فيُخطَّط له رغم ذلك.';

  @override
  String get chatPlanModePlan => 'خطط أولاً';

  @override
  String get chatPlanModePlanDesc => 'يخطط الخطوات ثم ينفذها.';

  @override
  String get chatPlanModeReview => 'راجع الخطة';

  @override
  String get chatPlanModeReviewDesc =>
      'يخطط ثم يتوقف ويعرض عليك الخطوات. لا يُنفَّذ شيء حتى توافق.';

  @override
  String get chatPlanCriteriaTitle => 'تعريف الإنجاز';

  @override
  String get chatPlanCriteriaIntro =>
      'اختياري. اكتب ما يجب أن يتحقق عند انتهاء هذه المهمة. يُرسل مع رسالتك التالية ثم يُمسح. بعد ذلك يُقارن كل بند بما أبلغت به الأدوات، لا بالرد نفسه؛ وإذا لم تعمل أي أداة يبقى البند غير مؤكَّد.';

  @override
  String get chatPlanCriterionHint => 'مثلاً: تنجح كل الاختبارات';

  @override
  String get chatPlanCriterionAdd => 'أضف';

  @override
  String chatPlanCriterionRemove(String text) {
    return 'أزل \"$text\"';
  }

  @override
  String chatPlanCriteriaFull(int max) {
    return 'يمكنك إضافة حتى $max بندًا.';
  }

  @override
  String get chatTurnPlanEscalated =>
      'اخترت الوضع السريع، لكن هذا الطلب يتضمن تنفيذ إجراء فخُطِّط له.';

  @override
  String get chatTurnPlanUnavailable =>
      'طُلبت خطة لكن التخطيط لم يكن متاحًا، فجاء الرد مباشرة.';

  @override
  String chatTurnAcceptance(int met, int total, int unmet, int unverified) {
    return 'تعريف الإنجاز: تأكدت $met من $total بنتائج الأدوات ($unmet لم تتحقق، $unverified بلا دليل).';
  }

  @override
  String get chatCheckpointMenuItem => 'نقطة استئناف';

  @override
  String get chatCheckpointTitle => 'نقطة استئناف المحادثة';

  @override
  String get chatCheckpointIntro =>
      'ملاحظة قصيرة عن موضع هذه المحادثة، محفوظة على الخادم لتتمكن من استئنافها لاحقًا.';

  @override
  String get chatCheckpointNone => 'لم تُحفظ نقطة استئناف لهذه المحادثة بعد.';

  @override
  String get chatCheckpointSave => 'احفظ نقطة استئناف الآن';

  @override
  String get chatCheckpointUpdate => 'حدّث نقطة الاستئناف';

  @override
  String get chatCheckpointSaved => 'تم حفظ نقطة الاستئناف.';

  @override
  String get chatCheckpointEmptySession =>
      'لا يحتفظ الخادم بأي شيء من هذه المحادثة بعد، فلا شيء لتدوينه. أرسل رسالة أولاً.';

  @override
  String get chatCheckpointDecisions => 'القرارات';

  @override
  String get chatCheckpointCompleted => 'ما أُنجز';

  @override
  String get chatCheckpointBlockers => 'العوائق';

  @override
  String get chatCheckpointNextSteps => 'الخطوات التالية';

  @override
  String get chatCheckpointNothingListed => 'لا شيء.';

  @override
  String get chatCheckpointSourceModel => 'كتبه النموذج';

  @override
  String get chatCheckpointSourceExtractive => 'مستخرج من المحادثة';

  @override
  String chatCheckpointMeta(int count, String when) {
    return 'يشمل $count رسالة. حُفظ $when.';
  }

  @override
  String get chatExportMenuItem => 'صدّر المحادثة';

  @override
  String get chatExportTitle => 'تصدير المحادثة';

  @override
  String get chatExportPartialNote =>
      'هذا هو السجل الذي يحتفظ به الخادم للعمل: ملخص للأدوار الأقدم مع الأحدث، ويُحفظ ٣٠ يومًا. أما المحادثة الكاملة فمشفرة على أجهزتك.';

  @override
  String get chatExportMarkdown => 'احفظ بصيغة Markdown ‏(.md)';

  @override
  String get chatExportJson => 'احفظ بصيغة JSON ‏(.json)';

  @override
  String chatExportSaved(String fileName) {
    return 'تم حفظ $fileName.';
  }

  @override
  String get chatExportNothing =>
      'لا يحتفظ الخادم بسجل لهذه المحادثة بعد. أرسل رسالة أولاً.';

  @override
  String get chatExportTooSoon =>
      'عمليات التصدير كثيرة. حاول مرة أخرى بعد دقيقة.';

  @override
  String get chatFeedbackComment => 'تعليق (اختياري)';

  @override
  String get engineerMenuBackgroundTasks => 'المهام في الخلفية';

  @override
  String get bgTasksIntro =>
      'أعمال سلّمها المساعد إلى وكيل آخر لينجزها في الخلفية. تبقى المهام المنتهية هنا نحو ساعة.';

  @override
  String get bgTasksEmptyTitle => 'لا توجد مهام في الخلفية';

  @override
  String get bgTasksEmptyMessage =>
      'عندما يسلّم المساعد عملًا إلى وكيل آخر لينفذه في الخلفية، سيظهر هنا.';

  @override
  String get bgTasksUnavailableTitle => 'المهام في الخلفية غير مفعّلة';

  @override
  String get bgTasksUnavailableMessage =>
      'هذا الخادم لا يشغّل مهامًا في الخلفية، لذا لا يوجد ما يُعرض هنا.';

  @override
  String get bgTaskStatusQueued => 'في الانتظار';

  @override
  String get bgTaskStatusRunning => 'قيد التنفيذ';

  @override
  String get bgTaskStatusStopping => 'جارٍ الإيقاف';

  @override
  String get bgTaskStatusSucceeded => 'انتهت';

  @override
  String get bgTaskStatusFailed => 'فشلت';

  @override
  String get bgTaskStatusCancelled => 'أُلغيت';

  @override
  String get bgTaskStatusInterrupted => 'تعطّلت';

  @override
  String bgTaskAgent(String agent) {
    return 'الوكيل: $agent';
  }

  @override
  String bgTaskStarted(String when) {
    return 'بدأت $when';
  }

  @override
  String bgTaskEnded(String when) {
    return 'انتهت $when';
  }

  @override
  String get bgTaskRequest => 'ما طُلب منها';

  @override
  String get bgTaskResult => 'النتيجة';

  @override
  String get bgTaskError => 'ما الذي حدث';

  @override
  String get bgTaskNoResult => 'انتهت دون نص لعرضه.';

  @override
  String get bgTaskGone =>
      'لم تعد هذه المهمة متاحة. تُحفظ المهام المنتهية نحو ساعة.';

  @override
  String get bgTaskCancel => 'إلغاء المهمة';

  @override
  String get bgTaskCancelTitle => 'هل تريد إلغاء هذه المهمة؟';

  @override
  String get bgTaskCancelMessage =>
      'يتوقف الوكيل في أقرب وقت ممكن. ولا يُتراجع عمّا أنجزه بالفعل.';

  @override
  String get bgTaskCancelConfirm => 'إلغاء المهمة';

  @override
  String get bgTaskKeepRunning => 'أبقها تعمل';

  @override
  String get bgTaskCancelRequested => 'طُلب الإيقاف. ستنتهي خلال ثوانٍ.';

  @override
  String get bgTaskCancelled => 'أُلغيت المهمة.';

  @override
  String get voiceTaskTitle => 'صِف مهمة';

  @override
  String get voiceTaskIntro =>
      'قل أو اكتب ما تريد إنجازه. يقرأه AURA ويسأل عمّا ينقص، ولا يُرسل شيئًا حتى تؤكد.';

  @override
  String get voiceTaskHint => 'ماذا تريد من الوكيل أن يفعل؟';

  @override
  String get voiceTaskCheck => 'افحص طلبي';

  @override
  String get voiceTaskQuestionsTitle => 'بعض الأمور تحتاج إلى توضيح أولًا';

  @override
  String get voiceTaskAnswerHint => 'إجابتك';

  @override
  String get voiceTaskCheckAgain => 'افحص مرة أخرى';

  @override
  String get voiceTaskUseAsWritten => 'استخدمه كما هو';

  @override
  String get voiceTaskUseAsWrittenNote =>
      'يُرسل كلامك وإجاباتك كما هي. وقد يسألك الوكيل لاحقًا عمّا بقي غير واضح.';

  @override
  String get voiceTaskAnswerNeeded =>
      'أجب عن سؤال واحد على الأقل، أو استخدمه كما هو.';

  @override
  String get voiceTaskConfirmTitle => 'جاهزة للإرسال';

  @override
  String get voiceTaskTaskLabel => 'المهمة';

  @override
  String get voiceTaskPriorityLabel => 'الأولوية';

  @override
  String get voiceTaskPriorityHigh => 'عالية';

  @override
  String get voiceTaskPriorityNormal => 'عادية';

  @override
  String get voiceTaskPriorityLow => 'منخفضة';

  @override
  String get voiceTaskSend => 'أرسل المهمة';

  @override
  String get voiceTaskEdit => 'تعديل';

  @override
  String get voiceTaskPlanNote =>
      'تذهب إلى المحلل الذي يكتب خطة توافق عليها قبل أن يُبنى أي شيء.';

  @override
  String get voiceTaskOptionPullRequest => 'طلب دمج (pull request)';

  @override
  String get voiceTaskOptionSummary => 'ملخص';

  @override
  String get voiceTaskOptionReport => 'تقرير';

  @override
  String get voiceTaskOptionDocument => 'مستند';

  @override
  String get voiceTaskOptionAnswer => 'إجابة';

  @override
  String get runStatusCancelled => 'أُلغيت';

  @override
  String get runStatusStuck => 'توقفت لأنها تكرر نفسها';

  @override
  String get runLiveFollowing => 'متابعة مباشرة';

  @override
  String get runLivePaused => 'تم إيقاف التحديث المباشر مؤقتًا';

  @override
  String get runLivePause => 'إيقاف مؤقت';

  @override
  String get runLiveFollow => 'تابع مباشرة';

  @override
  String get runLiveLost => 'توقفت التحديثات المباشرة. لا يتأثر التشغيل نفسه.';

  @override
  String get runCancel => 'إلغاء التشغيل';

  @override
  String get runCancelTitle => 'هل تريد إلغاء هذا التشغيل؟';

  @override
  String get runCancelMessage =>
      'يتوقف التشغيل عند خطوته التالية. تكتمل الخطوة الجارية أولًا، ولا يُتراجع عمّا أُنجز.';

  @override
  String get runCancelKeep => 'أبقه يعمل';

  @override
  String get runCancelRequested =>
      'طُلب الإيقاف. ينتهي التشغيل عند خطوته التالية.';

  @override
  String get runCancelOrphaned =>
      'فقد هذا التشغيل العامل الذي ينفذه. وقد أُغلق الآن.';

  @override
  String get runCancelAlreadyFinished => 'كان هذا التشغيل قد انتهى بالفعل.';

  @override
  String get runCancelUnavailable => 'لا يستطيع هذا الخادم إلغاء التشغيل.';

  @override
  String get runViewList => 'التشغيلات';

  @override
  String get runViewByDay => 'حسب اليوم';

  @override
  String get runDaysEmpty => 'لا توجد تشغيلات في آخر ١٤ يومًا';

  @override
  String get runDaysNote => 'آخر ١٤ يومًا، مجمّعة حسب اليوم بتوقيت UTC.';

  @override
  String runDaySummary(int runs, int tools, int tokens) {
    return '$runs تشغيل · $tools استدعاء أداة · $tokens رمز';
  }

  @override
  String get cloudCloneTitle => 'نسخة المستودع';

  @override
  String get cloudCloneNone => 'لم يُنسخ المستودع إلى مساحة العمل بعد.';

  @override
  String get cloudCloneStart => 'انسخ المستودع';

  @override
  String get cloudCloneRunning => 'جارٍ نسخ المستودع…';

  @override
  String cloudClonePercent(int percent) {
    return '$percent٪';
  }

  @override
  String get cloudCloneReady => 'المستودع موجود في مساحة العمل.';

  @override
  String get cloudCloneFailedTooLarge => 'المستودع أكبر من أن يُنسخ.';

  @override
  String get cloudCloneFailedTooManyFiles =>
      'عدد ملفات المستودع أكبر من أن يُنسخ.';

  @override
  String get cloudCloneFailedTimeout => 'استغرق النسخ وقتًا طويلًا فتوقف.';

  @override
  String get cloudCloneFailedInterrupted =>
      'انقطع النسخ عند إعادة تشغيل الخادم.';

  @override
  String get cloudCloneFailedOther => 'تعذّر نسخ المستودع.';

  @override
  String get cloudCloneUnavailable => 'نسخ المستودع غير متاح على هذا الخادم.';

  @override
  String get cloudCloneLost =>
      'تعذّر التحقق من سير النسخ. لا يتأثر النسخ نفسه.';

  @override
  String get cloudCloneStartFailed => 'تعذّر بدء نسخ المستودع.';

  @override
  String get chatNeedsAttentionHeader => 'مستنيك';

  @override
  String get chatWorkingHeader => 'شغالة دلوقتي';

  @override
  String get chatFailedOrStoppedHeader => 'فشلت أو اتوقفت';

  @override
  String get chatStatusWorking => 'شغالة';

  @override
  String get chatStatusNeedsApproval => 'محتاجة موافقتك';

  @override
  String get chatStatusFailed => 'فشلت';

  @override
  String get chatStatusStopped => 'اتوقفت';

  @override
  String get chatStatusCompleted => 'خلصت';

  @override
  String get chatInspectorShow => 'اعرض تفاصيل الجلسة';

  @override
  String get chatInspectorHide => 'اخفي تفاصيل الجلسة';

  @override
  String get chatInspectorOverview => 'نظرة عامة';

  @override
  String get chatInspectorStatus => 'الحالة';

  @override
  String get chatInspectorPersona => 'رد عليك';

  @override
  String get chatInspectorLastReply => 'آخر رد';

  @override
  String get chatInspectorUsage => 'استخدام آخر رد';

  @override
  String get chatInspectorPromptTokens => 'توكنز الطلب';

  @override
  String get chatInspectorCompletionTokens => 'توكنز الرد';

  @override
  String get chatInspectorTotalTokens => 'إجمالي التوكنز';

  @override
  String get chatInspectorCost => 'التكلفة';

  @override
  String get chatInspectorEstimated => 'السيرفر قدّر الأرقام دي تقدير.';

  @override
  String get chatInspectorNoUsage => 'السيرفر ما بعتش استخدام لآخر رد.';

  @override
  String get chatInspectorSteps => 'خطوات آخر رد';

  @override
  String get chatInspectorNoSteps => 'آخر رد ما شغّلش أدوات ولا خطوات.';

  @override
  String get chatInspectorNoReply => 'الشات ده لسه ما فيهوش رد.';

  @override
  String get chatInspectorDeviceNote =>
      'مقروءة من نسخة الجهاز ده لآخر رد. الرد اللي اتكتب على جهاز تاني بيظهر نصه بس، فتفاصيله مش هنا.';

  @override
  String get chatStatusArchived => 'متأرشفة';

  @override
  String get failurePlanLimitTitle => 'ده مش ضمن باقتك';

  @override
  String get failurePlanLimitUpgrade => 'رقّي الباقة علشان تزوّد الحد.';

  @override
  String get failurePlanLimitNextMonth => 'الشهر الجاي';

  @override
  String failurePlanLimitOnDate(String date) {
    return 'يوم $date';
  }

  @override
  String get failureMessagesTitle => 'خلّصت رسايل الشهر ده';

  @override
  String failureMessagesMessage(String when) {
    return 'مساحة الشغل دي بعتت كل الرسايل اللي في باقتها. هترجع $when. رقّي الباقة علشان تزوّد الحد.';
  }

  @override
  String get failureTokensTitle => 'خلّصت توكنز الشهر ده';

  @override
  String failureTokensMessage(String when) {
    return 'استخدمت كل التوكنز اللي الباقة بتديها لكل عضو في الشهر. هترجع $when. رقّي الباقة علشان تزوّد الحد.';
  }

  @override
  String get failureEngineerTitle => 'وكيل Engineer موجود في باقتي Pro وTeam';

  @override
  String get failureEngineerMessage =>
      'باقة مساحة الشغل دي مش فيها الوكيل ده. كل حاجة تانية شغّالة عادي. رقّي الباقة علشان تزوّد الحد.';

  @override
  String get failureStorageTitle => 'مساحة تخزين المعرفة اتملت';

  @override
  String get failureStorageMessage =>
      'امسح المستندات اللي مش محتاجها علشان تفضّي مكان، أو رقّي الباقة علشان مساحة أكبر.';

  @override
  String get failureSeatsTitle => 'التيم ده مفيهوش مقاعد فاضية';

  @override
  String get failureSeatsMessage =>
      'شيل عضو أو دعوة لسه مستنية، أو زوّد المقاعد في الباقة.';

  @override
  String get failureOverSeatsTitle =>
      'مساحة الشغل دي فيها أعضاء أكتر من اللي باقتها بتسمح بيه';

  @override
  String failureOverSeatsMessage(int used, int allowed, int over) {
    String _temp0 = intl.Intl.pluralLogic(
      over,
      locale: localeName,
      other: '$over عضو',
      few: '$over أعضاء',
      two: 'عضوين',
      one: 'عضو واحد',
    );
    return 'فيها $used عضو وباقتها بتسمح بـ $allowed، فبقت للقراءة بس. المالك يقدر يرقّي الباقة أو يشيل $_temp0.';
  }

  @override
  String get failureOverStorageTitle => 'رفع الملفات واقف دلوقتي';

  @override
  String failureOverStorageMessage(String used, String allowed, String over) {
    return 'الملفات المخزّنة واخدة $used والباقة بتسمح بـ $allowed. تقدر تكمّل كلام عادي. امسح $over من المستندات أو غيّر الباقة علشان ترفع تاني.';
  }

  @override
  String get overLimitTitle => 'مساحة الشغل دي للقراءة بس';

  @override
  String overLimitSeats(int used, int allowed, int over) {
    return 'فيها $used عضو وباقتها بتسمح بـ $allowed (زيادة $over).';
  }

  @override
  String overLimitStorage(String used, String allowed, String over) {
    return 'مخزّن فيها $used وباقتها بتسمح بـ $allowed (زيادة $over).';
  }

  @override
  String overLimitOwnerSeats(int over) {
    String _temp0 = intl.Intl.pluralLogic(
      over,
      locale: localeName,
      other: '$over عضو',
      few: '$over أعضاء',
      two: 'عضوين',
      one: 'عضو واحد',
    );
    return 'رقّي الباقة أو شيل $_temp0 علشان ترجع تستخدمها.';
  }

  @override
  String overLimitOwnerStorage(String over) {
    return 'رقّي الباقة أو امسح $over من المستندات علشان ترجع تستخدمها.';
  }

  @override
  String get overLimitMember =>
      'مالك مساحة الشغل بس يقدر يصلّح ده. لحد ما يحصل، تقدر تقرا بس مش هتقدر تبعت رسايل أو ترفع ملفات.';

  @override
  String get overLimitManageMembers => 'إدارة الأعضاء';

  @override
  String planPriceMonthly(String price) {
    return '$price في الشهر، شامل الضريبة';
  }

  @override
  String planPricePerSeat(String price) {
    return '$price للمقعد في الشهر، شامل الضريبة';
  }

  @override
  String planPriceTotal(String total, int seats) {
    String _temp0 = intl.Intl.pluralLogic(
      seats,
      locale: localeName,
      other: '$seats مقعد',
      few: '$seats مقاعد',
      two: 'مقعدين',
      one: 'مقعد واحد',
    );
    return '$total في الشهر لـ $_temp0';
  }

  @override
  String planSaleBadge(int percent) {
    return 'خصم $percent% عند الدفع';
  }

  @override
  String planBuyNamed(String plan) {
    return 'اشترك في $plan';
  }

  @override
  String get planNothingToBuy => 'مفيش باقة تترقّى لها من هنا.';

  @override
  String get planUnavailableHere =>
      'الباقات مش متاحة للشرا في النسخة دي من التطبيق.';

  @override
  String get planPendingSection => 'مستني الدفع';

  @override
  String checkoutMonthPrice(String amount) {
    return 'شهر واحد: $amount';
  }

  @override
  String checkoutProration(String amount) {
    return 'باقي المدة الحالية: $amount';
  }

  @override
  String checkoutDiscount(int percent) {
    return 'الخصم: $percent%';
  }

  @override
  String checkoutVat(String rate, String amount) {
    return 'شامل ضريبة القيمة المضافة ($rate%): $amount';
  }

  @override
  String get planStoreRestore => 'استرجاع المشتريات';

  @override
  String get planStoreRestoring => 'بندوّر على مشترياتك…';

  @override
  String get planStoreRestoreNone =>
      'ملقيناش مشتريات نسترجعها. لو لسه شاري Pro، ممكن ياخد كام دقيقة لحد ما يظهر.';

  @override
  String get planStoreCheckAgain => 'اتأكد تاني';

  @override
  String get planStoreNotConfigured => 'Pro لسه مش متاح للشرا في التطبيق ده.';

  @override
  String get planStoreProductMissing => 'Pro لسه مش متاح في المتجر.';

  @override
  String get planStoreUnavailable =>
      'المتجر مش متاح على الجهاز ده دلوقتي. اتأكد إنك داخل بحسابك فيه، وبعدين جرّب تاني.';

  @override
  String get planStoreLoadFailed => 'مقدرناش نوصل للمتجر.';

  @override
  String get notifPriceChangeTitle => 'سعر باقتك هيتغيّر';

  @override
  String notifPriceChangeMessage(String date, String amount) {
    return 'من $date، كل تجديد هيكلّف $amount شامل الضريبة.';
  }

  @override
  String get notifPriceChangeMessageNoDetails =>
      'فيه سعر جديد هيتطبّق على التجديدات الجاية. شوف صفحة الباقة للتفاصيل.';

  @override
  String get approvalCenterHeader => 'مستنية ردّك';

  @override
  String get approvalCenterNote =>
      'ولا واحدة من دول اتنفّذت. افتح المحادثة عشان توافق أو ترفض كل واحدة هناك.';

  @override
  String get approvalCenterOtherDevice => 'اتطلبت من جهاز تاني';

  @override
  String get approvalCenterUnknownChat => 'محادثة لسه مش على الجهاز ده';

  @override
  String get approvalCenterOpen => 'افتح المحادثة';

  @override
  String approvalCenterUntil(String time) {
    return 'ممكن توافق عليها لحد $time';
  }

  @override
  String get chatStepViewTooltip => 'قد إيه من الخطوات يظهر';

  @override
  String get chatStepViewSummary => 'ملخّص';

  @override
  String get chatStepViewNormal => 'عادي';

  @override
  String get chatStepViewDetailed => 'بالتفصيل';

  @override
  String chatStepsDoneCount(int done, int total) {
    return '$done من $total خطوات خلصت';
  }

  @override
  String chatStepsAllDone(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count خطوة خلصت',
      few: '$count خطوات خلصت',
      two: 'خطوتين خلصوا',
      one: 'خطوة واحدة خلصت',
    );
    return '$_temp0';
  }

  @override
  String chatStepsFailedCount(int count) {
    return '$count فشلت';
  }

  @override
  String chatStepsTotalTime(String seconds) {
    return '$seconds ث في المجموع';
  }

  @override
  String chatStepElapsed(String seconds) {
    return '$seconds ث';
  }

  @override
  String get chatStepStatusRunning => 'شغّالة';

  @override
  String get chatStepStatusNotFinished => 'ماخلصتش';

  @override
  String get chatStepStatusDone => 'خلصت';

  @override
  String get chatStepStatusPartly => 'خلصت جزئيًا';

  @override
  String get chatStepStatusFailed => 'فشلت';

  @override
  String get chatStepStatusSkipped => 'اتعدّت';

  @override
  String get chatStepStatusBlocked => 'متوقفة';

  @override
  String get chatStepStatusWaiting => 'مستنية';

  @override
  String engineeringReadFileFailed(String error) {
    return 'مش قادر أفتح الملف ده: $error';
  }

  @override
  String get engineeringFolderUp => 'فولدر لفوق';

  @override
  String get modelsChecking => 'بنشوف لو AURA متاحة';

  @override
  String get modelsReachable => 'AURA متاحة';

  @override
  String get modelsUnreachable => 'مش قادرين نوصل لـ AURA دلوقتي';

  @override
  String get modelsUnreachableHelp => 'اتأكد من الاتصال، وبعدين جرّب تاني.';

  @override
  String get markdownLinkTitle => 'تفتح اللينك ده؟';

  @override
  String get markdownLinkBody =>
      'اللينك ده جاي من رد. اتأكد هو رايح فين قبل ما تفتحه.';

  @override
  String get markdownLinkOpen => 'افتح';

  @override
  String get markdownLinkCopy => 'انسخ اللينك';

  @override
  String get markdownLinkOpenFailed => 'مش قادر أفتح اللينك ده على الجهاز ده.';

  @override
  String get markdownLinkNotOpenable => 'اللينكات اللي زي دي مش بتتفتح من رد.';

  @override
  String get shortcutsTitle => 'اختصارات الكيبورد';

  @override
  String get shortcutsSectionApp => 'في أي مكان في التطبيق';

  @override
  String get shortcutsSectionChat => 'وأنت بتكتب رسالة';

  @override
  String get shortcutsSectionIde => 'الـ IDE على الكمبيوتر';

  @override
  String get shortcutsCommandPalette => 'ابحث وروح لأي مكان';

  @override
  String get shortcutsReference => 'اعرض الاختصارات دي';

  @override
  String shortcutsTab(int index) {
    return 'افتح التاب رقم $index';
  }

  @override
  String get shortcutsSend => 'ابعت';

  @override
  String get shortcutsNewLine => 'سطر جديد';

  @override
  String get shortcutsIdeCommandPalette => 'لوحة الأوامر';

  @override
  String get shortcutsIdeQuickOpen => 'روح لملف';

  @override
  String get shortcutsIdeSave => 'احفظ الملف';

  @override
  String get shortcutsIdeCloseTab => 'اقفل الملف';

  @override
  String get shortcutsIdeNextTab => 'الملف المفتوح اللي بعده';

  @override
  String get shortcutsIdePreviousTab => 'الملف المفتوح اللي قبله';

  @override
  String get shortcutsIdeSidebar => 'اظهر أو اخفي الشريط الجانبي';

  @override
  String get shortcutsIdeChat => 'افتح الشات';

  @override
  String get shortcutsIdeAgentPanel => 'اظهر أو اخفي لوحة الـ agent';

  @override
  String get shortcutsIdeBottomPanel => 'اظهر أو اخفي اللوحة اللي تحت';

  @override
  String get shortcutsIdeTerminal => 'افتح الـ terminal';

  @override
  String get shortcutsIdeSettings => 'الإعدادات';

  @override
  String get shortcutsIdeSuggest => 'اقترح كود هنا';

  @override
  String chatComposerQueueHint(String persona) {
    return 'اكتب رسالتك الجاية. هتتبعت بعد ما $persona يخلّص';
  }

  @override
  String get chatComposerQueueHintShort => 'اكتب رسالتك الجاية…';

  @override
  String get chatQueueButton => 'حط الرسالة دي في الدور';

  @override
  String get chatQueuedFieldHint => 'رسالتك الجاية في الدور';

  @override
  String get chatQueuedWaiting => 'في الدور. هتتبعت لما الرد ده يخلص.';

  @override
  String get chatQueuedHeld => 'متبعتتش. الرد اللي فات مخلصش، فهي مستنياك.';

  @override
  String get chatQueuedNotSent => 'في الدور ولسه متبعتتش.';

  @override
  String get chatQueuedSendNow => 'ابعتها دلوقتي';

  @override
  String get chatQueuedEdit => 'عدّلها';

  @override
  String get chatQueuedRemove => 'شيلها';

  @override
  String get chatSlashMenuLabel => 'الأوامر';

  @override
  String engineerChangedFilesCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف',
      many: '$count ملف',
      few: '$count ملفات',
      two: 'ملفين',
      one: 'ملف واحد',
      zero: 'مفيش ملفات',
    );
    return '$_temp0';
  }

  @override
  String get engineerChangedFilesCut =>
      'القايمة اتقطعت. في ملفات اتغيرت مش ظاهرة.';

  @override
  String get diffLayoutUnified => 'موحّد';

  @override
  String get diffLayoutSideBySide => 'جنب بعض';

  @override
  String get agentActivityTitle => 'نشاط الوكلا';

  @override
  String get agentActivityIntro =>
      'المهام والتشغيلات والشغل اللي في الخلفية في قايمة واحدة، زي ما السيرفر سجلها.';

  @override
  String get agentActivityLive =>
      'بتتحدث كل كام ثانية طول ما فيه حاجة شغالة أو مستنياك.';

  @override
  String get agentActivityAll => 'الكل';

  @override
  String get agentActivityWorking => 'شغال';

  @override
  String get agentActivityNeedsYou => 'مستنيك';

  @override
  String get agentActivityDone => 'خلص';

  @override
  String get agentActivityFailed => 'فشل أو اتوقف';

  @override
  String agentActivityChip(String label, int count) {
    return '$label $count';
  }

  @override
  String get agentActivityKindTask => 'مهمة';

  @override
  String get agentActivityKindRun => 'تشغيلة';

  @override
  String get agentActivityKindSubtask => 'شغل في الخلفية';

  @override
  String get agentActivityEmpty =>
      'لسه مفيش حاجة. المهام اللي بتبدأها والتشغيلات اللي الوكلا بيسجلوها هتظهر هنا.';

  @override
  String get agentActivityEmptyGroup => 'مفيش حاجة في المجموعة دي دلوقتي.';

  @override
  String get agentActivityTasksFailed => 'معرفتش أحمّل المهام.';

  @override
  String get agentActivityRunsFailed => 'معرفتش أحمّل التشغيلات.';

  @override
  String get agentActivitySubtasksFailed =>
      'معرفتش أحمّل الشغل اللي في الخلفية.';

  @override
  String agentActivityRanFor(String duration) {
    return 'خد $duration';
  }

  @override
  String get ideTasksActivity => 'كل نشاط الوكلا';

  @override
  String get coreUnreachableBanner =>
      'مش قادرين نوصل لـ AURA دلوقتي. تعديلاتك محفوظة على الجهاز وهتتبعت أول ما يرجع.';

  @override
  String get coreUnreachableBannerSemantic =>
      'تنبيه اتصال. مش قادرين نوصل لـ AURA دلوقتي. التعديلات محفوظة على الجهاز.';

  @override
  String get coreUnreachableRetry => 'جرّب تاني';

  @override
  String get coreUnreachableChecking => 'بنشوف…';

  @override
  String get chatServerApprovalsPreviewFailed =>
      'مش قادرين نعرض الإجراء ده هيعمل إيه دلوقتي، فمينفعش توافق عليه من هنا. تقدر ترفضه.';

  @override
  String get agentTaskDeclinedByYou =>
      'انت رفضت الإجراءات الموقوفة، فالمهمة اتوقفت.';

  @override
  String get agentTaskDeniedSnack => 'اترفض. المهمة اتوقفت.';

  @override
  String skillProposalTitle(String name) {
    return 'لقينا مهارة للطلب ده: $name';
  }

  @override
  String skillProposalSource(String source) {
    return 'من $source';
  }

  @override
  String get skillProposalSafety =>
      'بتتحفظ كنص بس، ومفيش حاجة فيها بتتشغّل أبدًا، وAURA مش هتستخدمها غير بعد ما توافق عليها.';

  @override
  String get skillProposalApproveAndRun => 'وافق وشغّل تاني';

  @override
  String get skillProposalApprove => 'وافق';

  @override
  String get skillProposalShow => 'اعرض المهارة';

  @override
  String get skillProposalDismiss => 'تجاهل';

  @override
  String get skillApprovedForNextTime =>
      'تمت الموافقة. AURA هتستخدمها أول ما يجي طلب يناسبها.';

  @override
  String get skillsTitle => 'المهارات';

  @override
  String get settingsSkillsSubtitle => 'إزاي AURA بتتعامل مع كل نوع طلب';

  @override
  String get skillsExplainer =>
      'AURA بتطابق كل طلب مع مهارة وبتوريك المهارة اللي استخدمتها كخطوة. مهارات AURA نفسها موجودة دايمًا. أي مهارة تتلاقى أونلاين مش بتتضاف غير بعد ما توافق عليها.';

  @override
  String get skillsOnlineSearchOn =>
      'لما مفيش مهارة تناسب، AURA بتدوّر في المصادر اللي صاحب السيرفر حددها.';

  @override
  String get skillsMatchingOff => 'مطابقة المهارات مقفولة على السيرفر ده.';

  @override
  String get skillsPendingHeading => 'مستنية موافقتك';

  @override
  String get skillsApprovedHeading => 'المهارات اللي وافقت عليها';

  @override
  String get skillsApprovedEmpty => 'لسه موافقتش على أي مهارة.';

  @override
  String get skillsLibraryHeading => 'مهارات AURA';

  @override
  String get skillsRemove => 'شيل';

  @override
  String skillsRemoveTitle(String name) {
    return 'تشيل $name؟';
  }

  @override
  String get skillsRemoveBody =>
      'AURA هتبطل تستخدمها. ولو اتلقت تاني، هنسألك تاني.';

  @override
  String get skillsRemoved => 'اتشالت المهارة.';

  @override
  String get codeRunningOnDesktop => 'شغالة على الكمبيوتر بتاعك';

  @override
  String get codeToolRead => 'قرأ';

  @override
  String get codeToolEdited => 'عدّل';

  @override
  String get codeToolCreated => 'عمل';

  @override
  String get codeToolRan => 'شغّل';

  @override
  String get codeToolListed => 'عرض';

  @override
  String get codeToolSearched => 'دوّر في';

  @override
  String codeToolCountsLabel(int added, int removed) {
    return '$added سطر اتضاف و$removed اتشال';
  }

  @override
  String codeToolAddedLabel(int added) {
    return '$added سطر اتضاف';
  }

  @override
  String get codeNeedsApproval => 'محتاجة موافقتك';

  @override
  String codeApprovalRunCommand(String command) {
    return 'Aura عايز يشغّل $command.';
  }

  @override
  String codeApprovalRunCommandDesktop(String command) {
    return 'Aura عايز يشغّل $command على الكمبيوتر بتاعك.';
  }

  @override
  String get codeNoProjectsMatch => 'مفيش مشاريع مطابقة';

  @override
  String codeProjectUpdated(String when) {
    return 'اتحدّث $when';
  }

  @override
  String get codeSearchProjects => 'دوّر في المشاريع';

  @override
  String get codePairNewDesktop => 'اربط كمبيوتر جديد';

  @override
  String get codePairRefused =>
      'السيرفر مقبلش كود الربط ده. ابدأ الربط من الأول علشان تاخد كود جديد.';

  @override
  String get codeNotifSessionsSection => 'جلسات الكود';

  @override
  String get codeQuietMute => 'اكتم التنبيهات في المواعيد دي';

  @override
  String get codeQuietSchedule => 'المواعيد';

  @override
  String get codePairSignInAgain =>
      'انتهت صلاحية تسجيل الدخول. سجّل الدخول مرة أخرى، ثم اربط هذا الكمبيوتر.';

  @override
  String get codePairServerProblem =>
      'تعذّر على الخادم الموافقة على هذا الكمبيوتر الآن. حاول مرة أخرى بعد قليل.';

  @override
  String get codeCopyPairCode => 'انسخ الرمز';

  @override
  String get codeGetPairCode => 'احصل على رمز ربط';

  @override
  String get codeProjectUpdatedJustNow => 'تم التحديث الآن';

  @override
  String get codeProjectUpdatedYesterday => 'تم التحديث أمس';

  @override
  String get codeNoProjectsMatchHint => 'جرّب اسمًا آخر، أو امسح البحث.';

  @override
  String get chatsListTitle => 'المحادثات';

  @override
  String get chatsListToday => 'النهارده';

  @override
  String get chatsListYesterday => 'إمبارح';

  @override
  String get chatsListEarlier => 'قبل كده';

  @override
  String get chatsListNewChat => 'محادثة جديدة';

  @override
  String get homeDisclaimer => 'AURA ممكن يغلط، فراجع الإجابات المهمة.';

  @override
  String get sideMenuChats => 'المحادثات';

  @override
  String get sideMenuProjects => 'المشاريع';

  @override
  String get sideMenuCode => 'الكود';

  @override
  String get sideMenuSettings => 'الإعدادات';

  @override
  String get sideMenuNewChat => 'محادثة جديدة';

  @override
  String get sideMenuNoRecents => 'مفيش محادثات لسه';

  @override
  String get sideMenuOpen => 'افتح القايمة';

  @override
  String get sideMenuSearch => 'ابحث';

  @override
  String get sideMenuOpenSettings => 'افتح الإعدادات';

  @override
  String get settingsPageTitle => 'الإعدادات';

  @override
  String get settingsEditProfile => 'عدّل الملف الشخصي';

  @override
  String get settingsSectionAppearanceTheme => 'الألوان';

  @override
  String get sideMenuTasks => 'المهام';

  @override
  String get tasksViewTasks => 'اعرض المهام';

  @override
  String get settingsTasksSubtitle =>
      'الحاجات اللي عليك تعملها، ومعاها اللي Copilot بيحفظه';

  @override
  String get settingsSectionLegal => 'الشروط والسياسات';

  @override
  String get legalLinkOpenFailed =>
      'مقدرناش نفتح الصفحة. راجع المتصفح وجرب تاني.';

  @override
  String get loginFirebaseUnavailable =>
      'تسجيل الدخول مش متاح في النسخة دي. حدّث التطبيق أو جرّب نسخة الويب.';

  @override
  String get passwordRequired => 'اكتب الباسورد.';

  @override
  String onboardingPageOf(int current, int total) {
    return 'صفحة $current من $total';
  }

  @override
  String get memoryAddTooltip => 'ضيف ذكرى';

  @override
  String get voiceLiveMicDenied =>
      'الصوت المباشر محتاج المايك. اسمح لـ AURA بيه من إعدادات الموبايل، وبعدين دوس «جرّب تاني».';

  @override
  String get voiceLiveStartFailed =>
      'الصوت المباشر مقدرش يبدأ. اتأكد من الاتصال وجرّب تاني.';

  @override
  String get automationsErrorGithubToken =>
      'GitHub مقبلش الـ token. راجعه وجرّب تاني.';

  @override
  String get automationsErrorGithubNotFound =>
      'GitHub ملقاش الريبو ده، أو الـ token مالوش صلاحية يشوفه.';

  @override
  String get automationsErrorTryAgain => 'اتأكد من الاتصال وجرّب تاني.';

  @override
  String editorQuickOpenShortcut(String shortcut) {
    return 'فتح سريع ($shortcut)';
  }

  @override
  String get ideRemoteSignedOut =>
      'تم تسجيل خروجك من AURA. سجّل الدخول مرة أخرى ثم حاول مجددًا.';

  @override
  String get ideRemoteForbidden =>
      'هذا الحساب غير مسموح له باستخدام التحكم عن بُعد.';

  @override
  String get ideRemoteLinkGone =>
      'هذا الهاتف لم يعد مرتبطًا. تم تحديث القائمة.';

  @override
  String get ideRemoteUnavailable =>
      'التحكم عن بُعد غير متاح على خادم AURA هذا.';

  @override
  String get ideRemoteTooManyLinks =>
      'هذا الحساب مرتبط بأقصى عدد مسموح من الأجهزة. ألغِ ربط واحد منها ثم حاول مجددًا.';

  @override
  String get ideRemoteError =>
      'تعذّر على التحكم عن بُعد تنفيذ ذلك. حاول مجددًا.';

  @override
  String ideRemoteUnlinkTitle(String phone) {
    return 'إلغاء ربط $phone؟';
  }

  @override
  String ideRemoteUnlinkBody(String phone) {
    return 'لن يتمكن $phone من الوصول إلى هذا الكمبيوتر بعد الآن، وسيُحذف ما شاركه هذا الـ IDE معه. لربطه مرة أخرى، استخدم مفتاحًا جديدًا من الهاتف.';
  }

  @override
  String get toolStateRunning => 'شغّالة';

  @override
  String get toolStateNotFinished => 'ماخلصتش';

  @override
  String get toolStateDone => 'خلصت';

  @override
  String get toolStateFailed => 'فشلت';

  @override
  String get toolStateRefused => 'اترفضت';

  @override
  String get toolStateAwaitingApproval => 'مستنية موافقتك';

  @override
  String toolStateSemantics(String tool, String state) {
    return '$tool، $state';
  }

  @override
  String get toolRefusedPolicy => 'مش مسموح لحسابك';

  @override
  String toolRefusedDailyCap(String localTime) {
    return 'وصلت للحد اليومي. بيتصفّر الساعة 00:00 UTC ($localTime بتوقيتك)';
  }

  @override
  String get toolsTitle => 'الأدوات';

  @override
  String get settingsToolsSubtitle => 'إيه اللي AURA تقدر تستخدمه عشانك هنا';

  @override
  String get toolsEmptyTitle => 'مفيش أدوات هنا لسه';

  @override
  String get toolsEmptyMessage =>
      'مفيش دلوقتي أدوات AURA تقدر تستخدمها عشانك هنا.';

  @override
  String get toolsLoadFailed => 'مقدرناش نحمّل الأدوات';

  @override
  String get toolsRetry => 'جرّب تاني';

  @override
  String get toolsAsksBeforeRunning => 'بتسألك قبل ما تتنفّذ';

  @override
  String get toolsAsksOnOutsideContent =>
      'بتسألك لما المحادثة تستخدم محتوى من برّه';

  @override
  String get toolCategoryUtility => 'أدوات مساعدة';

  @override
  String get toolCategoryKnowledge => 'المعرفة';

  @override
  String get toolCategoryMemory => 'الذاكرة';

  @override
  String get toolCategoryProductivity => 'الإنتاجية';

  @override
  String get toolCategoryCommunication => 'التواصل';

  @override
  String get toolCategoryDevelopment => 'البرمجة';

  @override
  String get toolCategoryData => 'البيانات';

  @override
  String get toolCategoryMedia => 'الوسائط';

  @override
  String get toolCategorySystem => 'النظام';

  @override
  String get toolCategoryOther => 'أدوات تانية';

  @override
  String get sideMenuInbox => 'الإشعارات';

  @override
  String get sideMenuLibrary => 'المكتبة';

  @override
  String inboxBadgeLabel(int count) {
    return '$count مستنيين منك رد';
  }

  @override
  String inboxNeedsYou(int count) {
    return 'مستنيك · $count';
  }

  @override
  String get inboxNothingNeedsYou => 'مفيش حاجة مستنياك دلوقتي.';

  @override
  String get inboxUpdates => 'التحديثات';

  @override
  String get inboxNoUpdates => 'مفيش تحديثات لسه.';

  @override
  String get inboxKindChat => 'محادثة';

  @override
  String get inboxKindCode => 'جلسة كود';

  @override
  String get inboxKindBuild => 'بناء';

  @override
  String get inboxDecideWhereAsked =>
      'وافق أو ارفض كل واحدة من الكارت بتاعها، في المكان اللي اتطلبت فيه.';

  @override
  String get inboxOpen => 'افتح';

  @override
  String get inboxApprovalHistory => 'سجل الموافقات';

  @override
  String get inboxApprovalHistorySubtitle =>
      'اللي AURA طلبت تعمله واللي اتقرر فيه';

  @override
  String get inboxMarkAllRead => 'علّم الكل كمقروء';

  @override
  String get inboxNotificationSettings => 'إعدادات الإشعارات';

  @override
  String get libraryTabAgents => 'الوكلاء';

  @override
  String get codeNew => 'جديد';

  @override
  String get codeNewSheetTitle => 'ابدأ حاجة جديدة';

  @override
  String get codeNewSession => 'جلسة';

  @override
  String get codeNewSessionHint => 'على الكمبيوتر بتاعك أو على السحابة';

  @override
  String get codeNewBuild => 'بناء';

  @override
  String get codeNewBuildHint => 'سلّم الشغلانة كلها للوكيل';

  @override
  String get codeNewVoice => 'اوصفها بصوتك';

  @override
  String get codeNewVoiceHint => 'قول عايز تبني إيه';

  @override
  String get codeTabActivity => 'النشاط';

  @override
  String get codeActivityRunning => 'شغال';

  @override
  String get codeActivityBuilds => 'البناء';

  @override
  String get codeActivityChanges => 'التغييرات';

  @override
  String get codeActivityBackground => 'في الخلفية';

  @override
  String get settingsAccountSubtitle =>
      'الملف الشخصي، تسجيل الدخول، الأذونات، حذف الحساب';

  @override
  String get settingsGroupWorkspace => 'مساحة العمل والباقة';

  @override
  String get settingsGroupWorkspaceSubtitle =>
      'الفريق، محادثات الفريق، الباقة، الاستهلاك';

  @override
  String get settingsGroupConnections => 'الاتصالات';

  @override
  String get settingsGroupConnectionsSubtitle =>
      'الكمبيوترات، GitHub، Gmail، Drive، السيرفر';

  @override
  String get settingsGroupCodeSubtitle => 'إعدادات المهندس، مواعيد الإشعارات';

  @override
  String get settingsGroupAppearanceSubtitle => 'الألوان واللغة';

  @override
  String get settingsGroupHelp => 'المساعدة والشروط';

  @override
  String get settingsGroupHelpSubtitle =>
      'رأيك، حالة AURA، الإصدار، الشروط، الخصوصية';

  @override
  String get settingsCodeNotifications => 'الإشعارات وساعات الهدوء';

  @override
  String get settingsCodeUsageTitle => 'استهلاك الكود';

  @override
  String get ideActivityAgent => 'الوكيل';

  @override
  String ideActivityAgentBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count حاجة مستنياك',
      many: '$count حاجة مستنياك',
      few: '$count حاجات مستنياك',
      two: 'حاجتين مستنيينك',
      one: 'حاجة واحدة مستنياك',
    );
    return 'الوكيل، $_temp0';
  }

  @override
  String get ideAgentTabChats => 'المحادثات';

  @override
  String get ideAgentTabTasks => 'المهام';

  @override
  String get ideAgentTabApprovals => 'الموافقات';

  @override
  String ideAgentTabApprovalsCount(int count) {
    return 'الموافقات · $count';
  }

  @override
  String get ideAgentTasksWaiting => 'مستنياك';

  @override
  String get ideAgentTasksRunning => 'شغالة';

  @override
  String get ideAgentTasksDone => 'خلصت قريب';

  @override
  String get ideAgentTasksEmpty =>
      'لسه مفيش مهام ولا تشغيلات ولا شغل في الخلفية.';

  @override
  String get ideAgentTasksNew => 'مهمة جديدة';

  @override
  String get ideAgentTaskBranches => 'فروع المهام';

  @override
  String get ideApprovalsOnThisComputer => 'على الكمبيوتر ده';

  @override
  String get ideApprovalsInChats => 'في المحادثات';

  @override
  String get ideApprovalsEmpty => 'مفيش حاجة مستنية موافقتك.';

  @override
  String get ideApprovalsHistory => 'سجل الموافقات';

  @override
  String get ideInboxTitle => 'الوارد';

  @override
  String ideInboxBadge(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count حاجة مستنياك',
      many: '$count حاجة مستنياك',
      few: '$count حاجات مستنياك',
      two: 'حاجتين مستنيينك',
      one: 'حاجة واحدة مستنياك',
    );
    return 'الوارد، $_temp0';
  }

  @override
  String get ideInboxEmpty => 'مفيش حاجة مستنياك دلوقتي.';

  @override
  String ideInboxRunCommand(String command, String project) {
    return 'تشغيل $command في $project';
  }

  @override
  String ideInboxRun(String command) {
    return 'تشغيل $command';
  }

  @override
  String get ideInboxFromChat => 'من محادثة';

  @override
  String ideInboxTasksWaiting(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count مهمة مستنياك',
      many: '$count مهمة مستنياك',
      few: '$count مهام مستنياك',
      two: 'مهمتين مستنيينك',
      one: 'مهمة واحدة مستنياك',
    );
    return '$_temp0';
  }

  @override
  String get ideInboxOpenApprovals => 'افتح الموافقات';

  @override
  String get ideInboxUpdates => 'التحديثات';

  @override
  String get ideMenuAgent => 'الوكيل';

  @override
  String get ideCmdShowAgentPanel => 'إظهار لوحة الوكيل';

  @override
  String get ideCmdShowApprovals => 'إظهار الموافقات';

  @override
  String get ideSettingsMoreInAccount => 'باقي الإعدادات في إعدادات الحساب';

  @override
  String get ideSettingsConnections => 'الاتصالات';

  @override
  String get chatPersonaAuto => 'أورا';

  @override
  String chatAgentHelpedBy(String names) {
    return 'بمساعدة $names';
  }

  @override
  String get chatAddMenuTooltip => 'ضيف صور وملفات وأكتر';

  @override
  String get chatSourcesChip => 'المصادر والأدوات';

  @override
  String get chatRepoChip => 'الريبو';

  @override
  String get chatRepoChipTooltip => 'اختار الريبو لشغل الـ Engineer';

  @override
  String get chatRepoSheetTitle => 'اختار ريبو';

  @override
  String get chatRepoSheetNote => 'بيتستخدم لما أورا يحوّل الشغل للـ Engineer.';

  @override
  String get chatRepoNone => 'من غير ريبو';

  @override
  String get chatSlashModel => 'الموديل';

  @override
  String get chatSlashSources => 'المصادر والأدوات';

  @override
  String get chatSlashRepo => 'الريبو';

  @override
  String get chatStepRunningCommand => 'بيشغّل أمر';

  @override
  String get chatStepRanCommand => 'شغّل أمر';

  @override
  String get chatStepCommandFailed => 'أمر فشل';

  @override
  String get chatStepCreatingFile => 'بيعمل ملف جديد';

  @override
  String get chatStepCreatedFile => 'عمل ملف جديد';

  @override
  String get chatStepEditingFile => 'بيعدّل ملف';

  @override
  String get chatStepEditedFile => 'عدّل ملف';

  @override
  String get chatStepFileFailed => 'معرفش يعدّل ملف';

  @override
  String get chatStepSearchingWeb => 'بيدوّر على النت';

  @override
  String get chatStepSearchedWeb => 'دوّر على النت';

  @override
  String get chatStepReadingPage => 'بيقرا صفحة';

  @override
  String get chatStepReadPage => 'قرا صفحة';

  @override
  String get chatStepReadPageFailed => 'معرفش يقرا صفحة';

  @override
  String get chatStepsHide => 'إخفاء الخطوات';

  @override
  String get chatStepOpenChange => 'افتح التغيير';

  @override
  String chatStepsWorkedThrough(int count, String seconds) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'اشتغل على $count خطوات في $seconds ث',
      one: 'اشتغل على خطوة واحدة في $seconds ث',
    );
    return '$_temp0';
  }

  @override
  String chatStepsNeedLook(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count خطوات محتاجة تبص عليها',
      one: 'خطوة محتاجة تبص عليها',
    );
    return '$_temp0';
  }

  @override
  String chatFilesChangedCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملفات اتغيرت',
      one: 'ملف واحد اتغير',
    );
    return '$_temp0';
  }

  @override
  String get chatFileNew => 'جديد';

  @override
  String get chatOpenChanges => 'افتح التغييرات';

  @override
  String get chatJumpToLatest => 'الأحدث';

  @override
  String get chatJumpToLatestHint => 'روح لآخر رسالة';

  @override
  String get chatAfterYourApproval => ' · بعد موافقتك';

  @override
  String get chatApprovedContinuedBelow => 'وافقت على ده، والشغل كمّل تحت.';

  @override
  String chatStepsSearchedDocuments(String seconds) {
    return 'بحث في مستنداتك · $seconds ث';
  }

  @override
  String chatStepsPlannedWaiting(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'خطة من $count خطوات · مستنية موافقتك',
      one: 'خطة من خطوة واحدة · مستنية موافقتك',
    );
    return '$_temp0';
  }

  @override
  String get chatTurnPrivateToolsSkipped =>
      'الإجابة دي مقرتش ملفاتك ولا استخدمت أدوات، لأن مفيش موديل على السيرفر ده مسموح له يشوف المحتوى الخاص لسه.';

  @override
  String get generatedFileOpen => 'افتح';

  @override
  String get generatedFileDownload => 'نزّل';

  @override
  String get generatedFileMore => 'خيارات تانية';

  @override
  String get generatedFileAiMade => 'معمولة بالذكاء الاصطناعي';

  @override
  String generatedFilePages(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count صفحات',
      two: 'صفحتين',
      one: 'صفحة واحدة',
    );
    return '$_temp0';
  }

  @override
  String generatedFileDownloadFailed(String name) {
    return 'معرفناش ننزّل $name. جرّب تاني.';
  }

  @override
  String generatedFileOpenFailed(String name) {
    return 'معرفناش نفتح $name. جرّب تاني.';
  }

  @override
  String generatedFileNoApp(String name) {
    return 'مفيش حاجة على الجهاز ده بتفتح $name. استخدم تنزيل بدالها.';
  }

  @override
  String get generatedFileGone => 'الملف ده اتمسح أو انتهت مدته.';

  @override
  String generatedFileSaved(String name) {
    return 'اتحفظ $name';
  }

  @override
  String get generatedFilePlayVideo => 'شغّل الفيديو';

  @override
  String get generatedFileVideoFailed =>
      'معرفناش نشغّل الفيديو ده. استخدم تنزيل بدالها.';

  @override
  String get generatedFileCsvEmpty => 'الشيت ده فاضي.';

  @override
  String generatedFileCsvFirstRows(int count) {
    return 'بنعرض أول $count صف. نزّل الملف علشان تشوفه كله.';
  }

  @override
  String get generatedFileClose => 'قفل';

  @override
  String get generatedImageMakeAnother => 'اعمل واحدة تانية';

  @override
  String generatedImageMakeAnotherPrompt(String name) {
    return 'اعمل نسخة تانية من $name';
  }

  @override
  String get generatedImageReport => 'بلّغ عن الصورة';

  @override
  String get generatedImageDelete => 'امسح الصورة';

  @override
  String get generatedFileReport => 'بلّغ';

  @override
  String get generatedFileDelete => 'امسح';

  @override
  String generatedFileReportTitle(String name) {
    return 'بلّغ عن $name';
  }

  @override
  String get generatedFileReportBody =>
      'قولنا إيه المشكلة فيه لو حابب. بنقرا كل بلاغ.';

  @override
  String get generatedFileReportHint => 'السبب (اختياري)';

  @override
  String get generatedFileReportSend => 'ابعت البلاغ';

  @override
  String get generatedFileReportSent => 'شكرًا. هنبص عليه.';

  @override
  String get generatedFileReportFailed => 'معرفناش نبعت البلاغ. جرّب تاني.';

  @override
  String get generatedFileCancel => 'إلغاء';

  @override
  String generatedFileDeleteTitle(String name) {
    return 'تمسح $name؟';
  }

  @override
  String get generatedFileDeleteBody =>
      'هيتشال من الشات ده ومن ملفاتي. مش هتقدر ترجّعه.';

  @override
  String generatedFileDeleted(String name) {
    return 'اتمسح $name';
  }

  @override
  String generatedFileDeleteFailed(String name) {
    return 'معرفناش نمسح $name. جرّب تاني.';
  }

  @override
  String get myFilesTitle => 'ملفاتي';

  @override
  String myFilesStorage(String used, String allowed) {
    return 'مستخدم $used من $allowed';
  }

  @override
  String myFilesStorageUsed(String used) {
    return 'مستخدم $used';
  }

  @override
  String myFilesMonth(int files, int images, int videos) {
    return 'الشهر ده: اتعمل $files ملف، $images صورة، $videos فيديو';
  }

  @override
  String myFilesRetention(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'الملفات بتتمسح بعد $days يوم على خطتك.',
      two: 'الملفات بتتمسح بعد يومين على خطتك.',
      one: 'الملفات بتتمسح بعد يوم واحد على خطتك.',
    );
    return '$_temp0';
  }

  @override
  String get myFilesFilterAll => 'الكل';

  @override
  String get myFilesFilterImages => 'الصور';

  @override
  String get myFilesFilterVideos => 'الفيديوهات';

  @override
  String get myFilesFilterDocuments => 'المستندات';

  @override
  String get myFilesFilterSheets => 'الشيتات';

  @override
  String get myFilesEmptyTitle => 'مفيش ملفات لسه';

  @override
  String get myFilesEmptyMessage =>
      'المستندات والشيتات والرسوم البيانية والصور والفيديوهات اللي AURA بيعملها لك في الشات بتظهر هنا.';

  @override
  String get myFilesEmptyFiltered => 'مفيش ملفات من النوع ده لسه.';

  @override
  String get myFilesLoadFailed => 'معرفناش نحمّل ملفاتك.';

  @override
  String get myFilesRetry => 'جرّب تاني';

  @override
  String get myFilesLoadMore => 'حمّل المزيد';

  @override
  String myFilesRowActions(String name) {
    return 'إجراءات $name';
  }

  @override
  String get chatCreateImage => 'اعمل صورة';

  @override
  String get chatCreateImagePrefix => 'اعمل صورة لـ ';

  @override
  String get chatAttachFile => 'إرفاق ملف';

  @override
  String get chatFilesTitle => 'الملفات في المحادثة دي';

  @override
  String chatFilesCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف',
      many: '$count ملف',
      few: '$count ملفات',
      two: 'ملفين',
      one: 'ملف واحد',
    );
    return '$_temp0';
  }

  @override
  String chatFilesOfMax(int count, int max) {
    return '$count من $max';
  }

  @override
  String chatFilesRoom(int percent) {
    return 'الملفات واخدة $percent% من المساحة المخصصة ليها في كل رد.';
  }

  @override
  String get chatFileModeWhole => 'بيتقرا كامل';

  @override
  String get chatFileModeParts => 'بيتقرا أجزاء منه: طويل على إنه يتقرا كامل';

  @override
  String get chatFileModeLeftOut =>
      'مش داخل دلوقتي: شيل ملف تاني عشان يبقى فيه مكان';

  @override
  String get chatFileAlsoKnowledge => 'احفظه في المعرفة كمان';

  @override
  String get chatFileSavedToKnowledge => 'اتحفظ في المعرفة';

  @override
  String get chatFilesPrivacyNote =>
      'الملفات بتفضل لحد ما تشيلها أو تمسح المحادثة دي. الموديلات المسموح لها تشوف المحتوى الخاص بس هي اللي بتقراها.';

  @override
  String chatFileRemove(String name) {
    return 'شيل $name';
  }

  @override
  String chatFileRemoveFailed(String name) {
    return 'مقدرتش أشيل $name. جرب تاني.';
  }

  @override
  String chatFileKnowledgeFailed(String name) {
    return 'مقدرتش أحفظ $name في المعرفة. جرب تاني.';
  }

  @override
  String chatFileReading(String name) {
    return '$name · بقرا الملف…';
  }

  @override
  String chatFileTooLarge(String name, int size) {
    return '$name أكبر من $size ميجا. قسمه أو ابعت نسخة أصغر.';
  }

  @override
  String get chatFilesFull =>
      'المحادثة دي فيها أقصى عدد ملفات. شيل واحد عشان تضيف غيره.';

  @override
  String get chatFilesStorageFull =>
      'مساحة التخزين في باقتك خلصت. شيل ملفات أو مستندات عشان تضيف تاني.';

  @override
  String chatFileUnreadable(String name) {
    return 'مقدرتش أقرا نص من $name. ارفق PDF أو Word أو Excel أو CSV أو عرض تقديمي أو نص أو كود أو صورة فيها كلام.';
  }

  @override
  String chatFileAttachFailed(String name) {
    return 'مقدرتش أرفق $name. جرب تاني.';
  }

  @override
  String chatTurnFilesRead(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'قريت $count ملف في المحادثة',
      many: 'قريت $count ملف في المحادثة',
      few: 'قريت $count ملفات في المحادثة',
      two: 'قريت الملفين اللي في المحادثة',
      one: 'قريت الملف اللي في المحادثة',
    );
    return '$_temp0';
  }

  @override
  String chatTurnFilesReadSomeInParts(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'قريت $count ملف في المحادثة، وبعضهم أجزاء بس',
      many: 'قريت $count ملف في المحادثة، وبعضهم أجزاء بس',
      few: 'قريت $count ملفات في المحادثة، وبعضهم أجزاء بس',
      two: 'قريت الملفين اللي في المحادثة، وواحد منهم أجزاء بس',
      one: 'قريت جزء من الملف اللي في المحادثة لأنه طويل',
    );
    return '$_temp0';
  }

  @override
  String get chatTurnFilesNoRoom =>
      'ملفات المحادثة مدخلتش في الرد ده. شيل واحد عشان يبقى فيه مكان.';

  @override
  String get chatTurnFilesSkipped =>
      'ملفاتك متقرتش المرة دي: مفيش موديل مسموح له يشوف المحتوى الخاص فاضي دلوقتي. اسأل تاني كمان كام دقيقة.';

  @override
  String chatContextMeterTooltip(int percent) {
    return 'السياق ممتلئ بنسبة $percent%';
  }

  @override
  String get chatContextTitle => 'نافذة السياق';

  @override
  String chatContextUsedOf(String used, String budget, int percent) {
    return 'مستخدم $used من $budget توكنز · $percent%';
  }

  @override
  String get chatContextPartInstructions => 'التعليمات';

  @override
  String get chatContextPartFiles => 'الملفات في هذه المحادثة';

  @override
  String get chatContextPartKnowledge => 'المعرفة';

  @override
  String get chatContextPartMemory => 'الذاكرة';

  @override
  String get chatContextPartTools => 'نتائج الأدوات';

  @override
  String get chatContextPartConversation => 'المحادثة';

  @override
  String get chatContextPartSummary => 'ملخص الرسائل السابقة';

  @override
  String chatContextHistoryKept(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'آخر $count رسائل كاملة.',
      one: 'آخر رسالة كاملة.',
      zero: 'لا توجد رسائل سابقة كاملة.',
    );
    return '$_temp0';
  }

  @override
  String get chatContextHistorySummarized => 'والرسائل الأقدم داخل ملخص.';

  @override
  String chatContextHistoryLeftOut(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'حُذفت $count رسائل أقدم.',
      one: 'حُذفت رسالة أقدم واحدة.',
    );
    return '$_temp0';
  }

  @override
  String chatContextWindowNote(String window, String reserve) {
    return 'نافذة النموذج $window، ويبقى $reserve متاحًا للرد.';
  }

  @override
  String chatContextMeasured(String model) {
    return 'مقيس عند آخر رد · $model';
  }

  @override
  String get chatContextClose => 'إغلاق';

  @override
  String get chatContextNewChat => 'بدء محادثة جديدة';

  @override
  String get chatContextNewChatShort => 'محادثة جديدة';

  @override
  String chatContextWarningTitle(int percent) {
    return 'سياق هذه المحادثة ممتلئ بنسبة $percent%';
  }

  @override
  String get chatContextWarningBody =>
      'يتم تلخيص الرسائل السابقة أو حذفها لإفساح المجال. المحادثة الجديدة تبدأ فارغة.';

  @override
  String chatContextDraftAdds(String tokens) {
    return 'مسودتك تضيف حوالي $tokens توكنز.';
  }

  @override
  String get usageWindowHour => 'هذه الساعة';

  @override
  String get usageWindowDay => 'اليوم';

  @override
  String get usageWindowMonth => 'هذا الشهر';

  @override
  String usageWindowRefills(String time) {
    return 'يتجدد الساعة $time';
  }

  @override
  String usageHourShareNote(int hour, int day) {
    return 'يمكن لساعة واحدة استخدام حتى $hour من رسائل اليوم البالغة $day. ما لا يُستخدم في الساعة يبقى ضمن رصيد اليوم.';
  }

  @override
  String failurePlanLimitAtTime(String time) {
    return 'الساعة $time';
  }

  @override
  String get failureMessagesHourTitle => 'خلّصت رسايل الساعة دي';

  @override
  String failureMessagesHourMessage(String when) {
    return 'باقتك بتسمح للساعة الواحدة بجزء من رسايل اليوم. هترجع رسايل تانية $when، وباقي رسايل النهارده لسه موجودة.';
  }

  @override
  String get failureMessagesDayTitle => 'خلّصت رسايل النهارده';

  @override
  String failureMessagesDayMessage(String when) {
    return 'هترجع رسايل تانية $when. لسه تقدر تقرا محادثاتك وتفتح ملفاتك.';
  }

  @override
  String get failureTokensHourTitle => 'خلّصت توكنز الساعة دي';

  @override
  String failureTokensHourMessage(String when) {
    return 'باقتك بتسمح للساعة الواحدة بجزء من توكنز اليوم. هترجع توكنز تانية $when.';
  }

  @override
  String get failureTokensDayTitle => 'خلّصت توكنز النهارده';

  @override
  String failureTokensDayMessage(String when) {
    return 'استخدمت كل التوكنز اللي الباقة بتديها لكل عضو في اليوم. هترجع $when. رقّي الباقة علشان تزوّد الحد.';
  }

  @override
  String get chatSourcesTitle => 'المصادر';

  @override
  String chatSourcesMoreUnused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count مصدر تاني اتقرا ومااتستخدمش',
      many: '$count مصدر تاني اتقرا ومااتستخدمش',
      few: '$count مصادر تانية اتقرت ومااتستخدمتش',
      two: 'مصدرين تانيين اتقروا ومااتستخدموش',
      one: 'مصدر تاني اتقرا ومااتستخدمش',
    );
    return '$_temp0';
  }

  @override
  String chatSourcesOnlyUnused(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count مصدر اتقرا ومااتستخدمش',
      many: '$count مصدر اتقرا ومااتستخدمش',
      few: '$count مصادر اتقرت ومااتستخدمتش',
      two: 'مصدرين اتقروا ومااتستخدموش',
      one: 'مصدر واحد اتقرا ومااتستخدمش',
    );
    return '$_temp0';
  }

  @override
  String get chatSourcesHideUnused => 'إخفاء المصادر اللي مااتستخدمتش';

  @override
  String get chatSourceAttachedFile => 'ملف مرفق';

  @override
  String get chatSourceAttachedToChat => 'مرفق في المحادثة دي';

  @override
  String get chatSourceReadWhole => 'اتقرا كله';

  @override
  String get chatSourceReadParts => 'اتقرا أجزاء';

  @override
  String get chatSourceDocument => 'مستند';

  @override
  String get chatSourceKnowledge => 'المعرفة بتاعتك';

  @override
  String get chatSourcePublicLibrary => 'المكتبة العامة';

  @override
  String get chatSourceWeb => 'صفحة ويب';

  @override
  String get chatSourceFromRequest => 'اتبعت مع الطلب';

  @override
  String get chatAboutTitle => 'عن الإجابة دي';

  @override
  String chatAboutReadFilesShort(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'قريت $count ملف',
      many: 'قريت $count ملف',
      few: 'قريت $count ملفات',
      two: 'قريت ملفين',
      one: 'قريت ملف واحد',
    );
    return '$_temp0';
  }

  @override
  String chatAboutReadFilesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'قريت $count ملف من المحادثة',
      many: 'قريت $count ملف من المحادثة',
      few: 'قريت $count ملفات من المحادثة',
      two: 'قريت ملفين من المحادثة',
      one: 'قريت ملف واحد من المحادثة',
    );
    return '$_temp0';
  }

  @override
  String chatAboutFileInParts(String name) {
    return '$name (أجزاء منه)';
  }

  @override
  String get chatAboutBackupShort => 'نموذج احتياطي';

  @override
  String get chatAboutBackupTitle => 'جاوب نموذج احتياطي';

  @override
  String get chatAboutBackupText =>
      'النموذج المعتاد ماردش، فـ AURA استخدم نموذج تاني.';

  @override
  String get chatAboutActionsShort => 'الإجراءات مستنية موافقتك';

  @override
  String get chatAboutActionsTitle => 'الإجراءات مستنية موافقتك';

  @override
  String get chatAboutReducedShort => 'وضع محدود';

  @override
  String get permModeAsk => 'اسأل أولًا';

  @override
  String get permModePlan => 'وافق على الخطة';

  @override
  String get permModeEdits => 'اقبل التعديلات';

  @override
  String get permModeAuto => 'تلقائي';

  @override
  String get permModeAskDesc => 'تسأل قبل أي شيء يحتاج موافقتك';

  @override
  String get permModePlanDesc => 'توافق على الخطة مرة واحدة وتُنفَّذ خطواتها';

  @override
  String get permModeEditsDesc =>
      'تعديل الملفات في مساحة العمل يُنفَّذ دون سؤال';

  @override
  String get permModeAutoDesc => 'تنفّذ كل شيء عدا ما يُسأل عنه دائمًا';

  @override
  String get permModeSheetTitle => 'وضع الأذونات';

  @override
  String get permModeSheetIntro =>
      'لهذه المحادثة فقط. الإعدادات تحفظ الوضع الافتراضي للمحادثات الجديدة.';

  @override
  String get permModeProTeam => 'متاح في Pro وTeam';

  @override
  String permModeChipTooltip(String mode) {
    return 'وضع الأذونات: $mode';
  }

  @override
  String get permAllowOnce => 'اسمح مرة واحدة';

  @override
  String get permAllowChat => 'اسمح في هذه المحادثة';

  @override
  String get permAlwaysAllow => 'اسمح دائمًا';

  @override
  String get permDeny => 'ارفض';

  @override
  String get permDenyExplain => 'ارفض واشرح السبب';

  @override
  String get permNotCovered => 'غير مشمول بقواعدك لهذه المحادثة.';

  @override
  String get permLockNote =>
      'AURA تسألك دائمًا عن هذا، ولا يمكن للقواعد تخطيه.';

  @override
  String get permRememberForChat => 'تذكّر في هذه المحادثة';

  @override
  String permRuleWillSave(String rule) {
    return 'يحفظ القاعدة $rule';
  }

  @override
  String permPlanFor(String goal) {
    return 'خطة: $goal';
  }

  @override
  String get permPlanTitle => 'خطة بانتظار موافقتك';

  @override
  String get permPlanRuns => 'تُنفَّذ';

  @override
  String get permPlanAsks => 'تسأل';

  @override
  String get permPlanApprove => 'وافق على الخطة ونفّذ';

  @override
  String get permPlanChange => 'عدّل الخطة';

  @override
  String get permRunningBanner => 'تعمل بموافقتك';

  @override
  String permRunningMode(String mode) {
    return 'الوضع: $mode';
  }

  @override
  String get permStop => 'إيقاف';

  @override
  String get permLockPrivateContent => 'خروج محتواك الخاص من AURA';

  @override
  String get permLockMoney => 'المال والمدفوعات';

  @override
  String get permLockDelete => 'الحذف';

  @override
  String get permLockOutside => 'الإرسال خارج AURA';

  @override
  String get permLockDeploy => 'النشر والأنظمة الحية';

  @override
  String get permLockRemoteDevice => 'جهازك من الهاتف أو الويب';

  @override
  String get permLockSecret => 'الأسرار والمفاتيح';

  @override
  String get permLockOperatorRule => 'قواعد المشغّل التي تطلب التأكيد';

  @override
  String get permLockOther => 'تسأل دائمًا';

  @override
  String get permTitle => 'الأذونات';

  @override
  String get permTileSubtitle => 'الأوضاع والقواعد المحفوظة وما نُفِّذ';

  @override
  String get permDefaultMode => 'الوضع الافتراضي';

  @override
  String get permDefaultModeIntro =>
      'المحادثات الجديدة تبدأ بهذا الوضع، ويمكن تغييره لكل محادثة من الزر بجوار مربع الرسالة.';

  @override
  String get permDefaultModeSaved => 'حُفظ الوضع الافتراضي';

  @override
  String get permRulesTitle => 'القواعد';

  @override
  String get permAllowHeader => 'مسموح';

  @override
  String get permAskHeader => 'اسأل';

  @override
  String get permDenyHeader => 'مرفوض';

  @override
  String get permNoRules =>
      'لا توجد قواعد بعد. اختر «اسمح في هذه المحادثة» في بطاقة الموافقة أو أضف قاعدة هنا.';

  @override
  String get permScopeChat => 'هذه المحادثة';

  @override
  String get permScopeAlways => 'دائمًا';

  @override
  String get permScopeScheduled => 'التشغيلات المجدولة';

  @override
  String get permRevoke => 'إلغاء القاعدة';

  @override
  String get permRevokeTitle => 'إلغاء هذه القاعدة؟';

  @override
  String permRevokeBody(String rule) {
    return 'ستسألك AURA مجددًا عن $rule بدءًا من الطلب التالي.';
  }

  @override
  String get permRevoked => 'أُلغيت القاعدة';

  @override
  String get permAddRule => 'أضف قاعدة';

  @override
  String get permAddRuleEffect => 'ما تفعله AURA';

  @override
  String get permAddRuleKind => 'نوع الإجراء';

  @override
  String get permAddRulePattern => 'النمط (اختياري)';

  @override
  String get permAddRulePatternHint => 'مثال: npm test *';

  @override
  String get permAddRuleScope => 'ينطبق على';

  @override
  String get permAddRuleSave => 'احفظ القاعدة';

  @override
  String get permRuleAdded => 'حُفظت القاعدة';

  @override
  String get permChangeFailed => 'تعذّر حفظ التغيير. حاول مرة أخرى.';

  @override
  String get permAddRuleNeedsChat =>
      'في خطتك، القواعد تخص محادثة واحدة. احفظها من بطاقة الموافقة في تلك المحادثة.';

  @override
  String get permKindCommand => 'أمر';

  @override
  String get permKindEdit => 'تعديل الملفات';

  @override
  String get permKindClone => 'استنساخ مستودع';

  @override
  String get permKindPush => 'دفع التغييرات';

  @override
  String get permKindOtherTool => 'أداة أخرى';

  @override
  String get permToolName => 'اسم الأداة';

  @override
  String get permAlwaysAsksTitle => 'تسأل دائمًا';

  @override
  String get permAlwaysAsksIntro => 'لا يمكن لأي وضع أو قاعدة تخطّي هذه.';

  @override
  String get permActivityTitle => 'السجل';

  @override
  String get permActivityEmpty => 'لم يُنفَّذ شيء بناءً على قاعدة بعد.';

  @override
  String permActivityRan(String tool) {
    return 'نُفِّذ $tool';
  }

  @override
  String get permActivityRuleAdded => 'أُضيفت قاعدة';

  @override
  String get permActivityRuleRevoked => 'أُلغيت قاعدة';

  @override
  String get permActivityDefaultMode => 'تغيّر الوضع الافتراضي';

  @override
  String get permActivityOther => 'تغيير في الأذونات';

  @override
  String get permUnsupported =>
      'هذا الخادم لا يدعم أوضاع الأذونات بعد. كل إجراء يطلب موافقتك كما كان.';

  @override
  String permLimits(int hours, int days) {
    return 'قواعد المحادثة تستمر $hours ساعة. وقواعد «دائمًا» يُعاد السؤال عنها بعد $days يومًا.';
  }

  @override
  String permRunLimit(int actions, int minutes) {
    return 'يتوقف التشغيل ويسألك بعد $actions إجراء أو $minutes دقيقة دون سؤال.';
  }

  @override
  String get chatStepStartingBackground => 'تشغيل أمر في الخلفية';

  @override
  String get chatStepStartedBackground => 'شُغّل أمر في الخلفية';

  @override
  String get chatStepBackgroundFailed => 'لم يبدأ الأمر في الخلفية';

  @override
  String get chatStepReadingBackground => 'قراءة مخرجات الخلفية';

  @override
  String get chatStepReadBackground => 'قُرئت مخرجات الخلفية';

  @override
  String get chatStepListingBackground => 'فحص أوامر الخلفية';

  @override
  String get chatStepListedBackground => 'فُحصت أوامر الخلفية';

  @override
  String get chatStepStoppingBackground => 'إيقاف أمر في الخلفية';

  @override
  String get chatStepStoppedBackground => 'أُوقف أمر في الخلفية';

  @override
  String get ideBottomJobs => 'المهام';

  @override
  String get jobsTitle => 'أوامر الخلفية';

  @override
  String get jobsStopAll => 'إيقاف الكل';

  @override
  String get jobsStop => 'إيقاف';

  @override
  String get jobsView => 'عرض';

  @override
  String get jobsRunning => 'قيد التشغيل';

  @override
  String get jobsEnded => 'انتهى';

  @override
  String get jobsStopConfirmTitle => 'إيقاف هذا الأمر في الخلفية؟';

  @override
  String get jobsStopFailed => 'تعذّر إيقاف الأمر. حاول مرة أخرى.';

  @override
  String get jobsNoWorkspace =>
      'افتح مجلدًا ومحادثة مع المهندس لرؤية أوامر الخلفية الخاصة بها.';

  @override
  String get jobsEmpty => 'لا توجد أوامر في الخلفية في هذه المحادثة.';

  @override
  String get jobsLoadFailed =>
      'تعذّر تحميل أوامر الخلفية. تجري المحاولة مرة أخرى…';

  @override
  String get jobsCloseOutput => 'إغلاق المخرجات';

  @override
  String get jobsWaitingForOutput => 'في انتظار المخرجات…';

  @override
  String get jobsNoOutput => 'لم يطبع هذا الأمر شيئًا.';

  @override
  String jobsRunningCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count أمر قيد التشغيل في الخلفية',
      many: '$count أمرًا قيد التشغيل في الخلفية',
      few: '$count أوامر قيد التشغيل في الخلفية',
      two: 'أمران قيد التشغيل في الخلفية',
      one: 'أمر واحد قيد التشغيل في الخلفية',
      zero: 'لا أوامر قيد التشغيل',
    );
    return '$_temp0';
  }

  @override
  String jobsExitCode(int code) {
    return 'رمز الخروج $code';
  }

  @override
  String jobsStopAllConfirmTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'إيقاف $count أمر قيد التشغيل؟',
      many: 'إيقاف $count أمرًا قيد التشغيل؟',
      few: 'إيقاف $count أوامر قيد التشغيل؟',
      two: 'إيقاف الأمرين قيد التشغيل؟',
      one: 'إيقاف الأمر قيد التشغيل؟',
    );
    return '$_temp0';
  }

  @override
  String loginResumingAs(String name) {
    return 'بندخّلك تاني باسم $name';
  }

  @override
  String get loginUseAnotherAccount => 'استخدم حساب تاني';

  @override
  String get loginKeepSignedIn => 'خلّيني مسجّل دخول على الكمبيوتر ده';

  @override
  String get loginKeepSignedInHint =>
      'شيل العلامة لو الكمبيوتر مشترك، وهتسجّل دخول كل مرة تفتح فيها AURA.';

  @override
  String get loginSavedSessionRefused =>
      'تسجيل الدخول المحفوظ على الكمبيوتر ده انتهى. ممكن يكون اتسجّل خروجه من جهاز تاني أو متستخدمش من 30 يوم. سجّل دخول تاني — كل حاجة على الجهاز ده لسه موجودة.';

  @override
  String get ideStatusUpdateReady => 'التحديث جاهز · أعد التشغيل';

  @override
  String get ideUpdateWhenQuitting => 'لما أقفل';

  @override
  String get ideUpdateWillInstallOnQuit => 'التحديث هيتثبت لما تقفل AURA.';

  @override
  String get ideSettingsUpdates => 'التحديثات';

  @override
  String appUpdateReadyTitle(String version) {
    return 'AURA $version جاهز';
  }

  @override
  String appUpdateReadyBody(int build) {
    return 'الإصدار $build اتنزل من إصدارات AURA على GitHub واتراجع. Android هيطلب منك تأكد التثبيت، وبعدها AURA هيفتح تاني مكان ما كنت.';
  }

  @override
  String get appUpdateInstall => 'ثبّت التحديث';

  @override
  String get appUpdateLater => 'بعدين';

  @override
  String get appUpdateReadyMeta => 'التوقيع وSHA-256 اتراجعوا';

  @override
  String get appUpdateNeedsPermission =>
      'اسمح لـ AURA بتثبيت التطبيقات في الصفحة اللي اتفتحت، وبعدين دوس ثبّت التحديث تاني.';

  @override
  String get appUpdateChecksumFailed =>
      'الملف اللي اتنزل مطابقش الـ checksum بتاعه، فـ AURA مسحه. جرّب تاني بعدين.';

  @override
  String appUpdateFailed(String error) {
    return 'معرفناش نحدّث: $error';
  }

  @override
  String get updateRequiredTitle => 'حدّث AURA عشان تكمل';

  @override
  String updateRequiredBody(int build, int minBuild) {
    return 'الإصدار ده ($build) مبقاش بيشتغل مع السيرفر بتاعك. محتاج الإصدار $minBuild أو أحدث.';
  }

  @override
  String get updateRequiredDownload => 'نزّل وثبّت';

  @override
  String get updateRequiredOpenDownloads => 'افتح صفحة التنزيل';

  @override
  String get updateRequiredWhatChanged => 'إيه اللي اتغير';

  @override
  String get updateRequiredSafe =>
      'محادثاتك وملفاتك محفوظة على السيرفر. التحديث جاي من إصدارات AURA على GitHub.';

  @override
  String get updatesTitle => 'التحديثات';

  @override
  String get updatesVersionLabel => 'الإصدار';

  @override
  String get updatesSourceBuild =>
      'النسخة دي متعملة من الكود المصدري، فمش بتحدّث نفسها.';

  @override
  String get updatesUpToDate => 'محدّث';

  @override
  String updatesAvailable(int build) {
    return 'الإصدار $build متاح';
  }

  @override
  String updatesReady(int build) {
    return 'الإصدار $build اتنزل وجاهز يتثبت';
  }

  @override
  String get updatesChecking => 'بندوّر على تحديثات…';

  @override
  String updatesCheckFailed(String error) {
    return 'معرفناش ندوّر على تحديثات: $error';
  }

  @override
  String get updatesCheckNow => 'دوّر على تحديثات';

  @override
  String get updatePermissionTitle => 'خلّي AURA يحدّث نفسه';

  @override
  String get updatePermissionBody =>
      'Android بيطلب ده مرة واحدة. في الصفحة الجاية شغّل \"السماح من هذا المصدر\"، وبعدين ارجع هنا.';

  @override
  String get updatePermissionThenQuiet =>
      'بعد كده الإصدارات الجديدة هتتثبت لما تسيب AURA. ومحادثاتك هتفضل مكانها.';

  @override
  String get updatePermissionThenConfirm =>
      'بعد كده AURA هينزّل الإصدارات الجديدة، وAndroid هيطلب منك تأكد كل واحد. ومحادثاتك هتفضل مكانها.';

  @override
  String get updatePermissionOpen => 'افتح الإعداد';

  @override
  String get updatePermissionNotNow => 'مش دلوقتي';

  @override
  String updatesUpToDateMinutes(int minutes) {
    String _temp0 = intl.Intl.pluralLogic(
      minutes,
      locale: localeName,
      other: 'محدّث · اتراجع من $minutes دقيقة',
      few: 'محدّث · اتراجع من $minutes دقايق',
      two: 'محدّث · اتراجع من دقيقتين',
      one: 'محدّث · اتراجع من دقيقة',
      zero: 'محدّث · اتراجع دلوقتي',
    );
    return '$_temp0';
  }

  @override
  String updatesUpToDateHours(int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      hours,
      locale: localeName,
      other: 'محدّث · اتراجع من $hours ساعة',
      few: 'محدّث · اتراجع من $hours ساعات',
      two: 'محدّث · اتراجع من ساعتين',
      one: 'محدّث · اتراجع من ساعة',
    );
    return '$_temp0';
  }

  @override
  String updatesReadyOnClose(String version) {
    return '$version جاهز. هيتثبت لما تقفل AURA.';
  }

  @override
  String updatesReadyOnLeave(String version) {
    return '$version جاهز. هيتثبت بعد ما تسيب AURA.';
  }

  @override
  String updatesReadyRemoteControl(String version) {
    return '$version جاهز. طول ما الكمبيوتر ده متاح للتحكم من موبايلك، هيستناك تثبّته من هنا.';
  }

  @override
  String updatesWaitingForWifi(int build) {
    return 'الإصدار $build متاح. هينزل لما تكون على Wi-Fi.';
  }

  @override
  String get updatesAuto => 'حدّث لوحدك';

  @override
  String get updatesAutoHelpPhone =>
      'بينزّل على Wi-Fi ويثبّت بعد ما تسيب AURA.';

  @override
  String get updatesAutoHelpPhoneConfirm =>
      'بينزّل على Wi-Fi. وAndroid بيطلب منك تأكد كل تثبيت.';

  @override
  String get updatesAutoHelpDesktop =>
      'بينزّل في الخلفية ويثبّت لما تقفل AURA. اقفله لو عايز تختار امتى كل تحديث يتثبت.';

  @override
  String get updatesPermissionMissing =>
      'Android لسه مش سامح لـ AURA يثبّت التحديثات.';

  @override
  String get updatesTrust =>
      'التحديثات جاية من إصدارات AURA على GitHub، وAURA بيراجع توقيع كل واحد وSHA-256 بتاعه قبل ما يثبّت أي حاجة.';

  @override
  String get updatesDaemonLabel => 'برنامج الوصول للملفات';

  @override
  String updatesDaemonBehind(int daemonBuild, int appBuild) {
    return 'الإصدار $daemonBuild هو اللي شغال، بس التطبيق ده إصدار $appBuild. أعد تشغيل الوصول للملفات عشان تستخدم الإصدار الجديد.';
  }

  @override
  String get updatesDaemonUnknown => 'مش شغالة، أو قديمة ومش بتقول إصدارها';

  @override
  String get updatesDaemonRestart => 'أعد تشغيل الوصول للملفات';

  @override
  String get skillsLead =>
      'AURA بتختار المهارة المناسبة لوحدها. اضغط على أي مهارة عشان تشوفها أو تستخدمها.';

  @override
  String get skillsSearchHint => 'دوّر على مهارة';

  @override
  String get skillsGroupAll => 'الكل';

  @override
  String get skillsGroupEveryday => 'يومي';

  @override
  String get skillsGroupResearch => 'بحث';

  @override
  String get skillsGroupCode => 'كود';

  @override
  String get skillsGroupPlanning => 'تخطيط';

  @override
  String get skillsGroupMoney => 'فلوس';

  @override
  String get skillsGroupDecisions => 'قرارات';

  @override
  String get skillsGroupHealth => 'صحة';

  @override
  String get skillsGroupProduct => 'منتج';

  @override
  String skillsGroupHeading(String group, int count) {
    return '$group ($count)';
  }

  @override
  String get skillsNoResults => 'مفيش مهارة بالاسم ده.';

  @override
  String get skillsAnalyst => 'المحلل';

  @override
  String skillDetailMeta(String group) {
    return 'مهارة من AURA · $group · في كل الباقات';
  }

  @override
  String get skillWorksWithAny => 'بتشتغل مع أي وكيل';

  @override
  String skillWorksWith(String agents) {
    return 'بتشتغل مع $agents';
  }

  @override
  String get skillUseInNewChat => 'استخدمها في محادثة جديدة';

  @override
  String get skillUseHere => 'استخدمها في المحادثة دي';

  @override
  String skillPicked(String name) {
    return '$name شغالة في المحادثة دي.';
  }

  @override
  String skillChipLabel(String name) {
    return 'المهارة: $name';
  }

  @override
  String get skillChipRemove => 'شيل المهارة المختارة';

  @override
  String get skillChipHint => 'هتفضل شغالة لحد ما تشيلها';

  @override
  String get engineerCloudReasonPlan => 'جلسات السحابة بتيجي مع Pro وTeam';

  @override
  String get engineerCloudConsentPointWhere =>
      'جلسات السحابة بتشتغل على سيرفرات AURA، مش على الكمبيوتر بتاعك.';

  @override
  String get engineerCloudConsentPointCopy =>
      'AURA بتنسخ مشروع GitHub اللي بتختاره في مساحة خاصة في الولايات المتحدة.';

  @override
  String get engineerCloudConsentPointRead =>
      'سيرفر AURA يقدر يقرا الكود والرسايل والنتايج، لأنه محتاجهم عشان ينفّذ الشغل.';

  @override
  String get engineerCloudConsentPointModels =>
      'أجزاء من الكود بتروح لنماذج الذكاء اللي AURA بتستخدمها، ومنها Claude من Anthropic.';

  @override
  String get engineerCloudConsentPointKept =>
      'المساحة اللي مش مستخدمة بتتمسح بعد 72 ساعة. وسجل الجلسة بيتمسح بعد 30 يوم من آخر استخدام، أو لما تمسحها.';

  @override
  String get engineerCloudConsentPointWithdraw =>
      'تقدر تسحب الموافقة في أي وقت من الإعدادات.';

  @override
  String get engineerCloudConsentStatusOn => 'إشعار جلسات السحابة: موافق عليه';

  @override
  String get engineerCloudConsentStatusOnSubtitle =>
      'سيرفرات AURA تقدر تنسخ وتشغّل المشاريع اللي بتختارها';

  @override
  String get engineerCloudConsentWithdrawTitle => 'توقف استخدام جلسات السحابة؟';

  @override
  String get engineerCloudConsentWithdrawBody =>
      'جلسات السحابة هتقف لحد ما توافق تاني. الجلسات الموجودة هتفضل لحد ما تمسحها أو تنتهي.';

  @override
  String get engineerCloudConsentWithdrawn =>
      'اتسحبت الموافقة. جلسات السحابة هتسألك تاني قبل ما تشغّل أي حاجة.';

  @override
  String get engineerCloudApprovalLoadFailed =>
      'مقدرناش نعرض الجلسة مستنية إيه.';

  @override
  String engineerCloudApprovalTools(String tools) {
    return 'مستنية تشغّل: $tools';
  }

  @override
  String get engineerCloudApprovalDenied =>
      'إنت رفضت. مفيش حاجة اتنفّذت. ابعت رسالة عشان تكمّل.';

  @override
  String get engineerCloudApprovalElsewhere =>
      'اتوافق على ده من جهاز تاني. اتأكد تاني عشان تشوف النتيجة.';

  @override
  String get engineerCloudApprovalExpired =>
      'الموافقة دي انتهت. مفيش حاجة اتنفّذت. ابعت رسالة عشان تطلب تاني.';

  @override
  String get engineerCloudApprovalGone =>
      'مفيش حاجة مستنية دلوقتي. ابعت رسالة عشان تكمّل.';

  @override
  String get engineerCloudApproveFailed =>
      'مش متأكدين إن موافقتك وصلت للسيرفر. لو لسه مستنية، جرّب تاني.';

  @override
  String get engineerCloudDelete => 'امسح الجلسة';

  @override
  String get engineerCloudDeleteTitle => 'تمسح جلسة السحابة دي؟';

  @override
  String get engineerCloudDeleteBody =>
      'رسايلها ونتايجها ونسخة المشروع بيتمسحوا من سيرفرات AURA. مشروعك على GitHub مش هيتلمس.';

  @override
  String get engineerCloudDeleteFailed => 'مقدرناش نمسح الجلسة دي. جرّب تاني.';

  @override
  String failureMessagesDayCountTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count رسالة',
      few: '$count رسايل',
      two: 'رسالتين',
      one: 'رسالة',
    );
    return 'خلّصت $_temp0 النهارده، وده حد باقتك';
  }

  @override
  String failureNextPlanDay(String plan, int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count رسالة',
      few: '$count رسايل',
    );
    return 'باقة $plan فيها $_temp0 في اليوم.';
  }

  @override
  String get failureCodingTokensTitle => 'خلّصت رصيد البرمجة بتاع الشهر ده';

  @override
  String failureCodingTokensMessage(String when) {
    return 'شغل البرمجة هيرجع $when. تقدر تكمّل كلام عادي.';
  }

  @override
  String failureMadeFilesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count ملف',
      few: '$count ملفات',
      two: 'ملفين',
      one: 'ملف واحد',
    );
    return 'عملت $_temp0 الشهر ده، وده حد باقتك';
  }

  @override
  String failureMadeImagesTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count صورة',
      few: '$count صور',
      two: 'صورتين',
      one: 'صورة واحدة',
    );
    return 'عملت $_temp0 الشهر ده، وده حد باقتك';
  }

  @override
  String failureMadeVideosTitle(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count فيديو',
      few: '$count فيديوهات',
      two: 'فيديوهين',
      one: 'فيديو واحد',
    );
    return 'عملت $_temp0 الشهر ده، وده حد باقتك';
  }

  @override
  String failureMadeMessage(String when) {
    return 'تقدر تعمل تاني $when. رقّي الباقة علشان تزوّد الحد.';
  }

  @override
  String uploadsPausedYours(String over, String plan) {
    return 'ملفاتك زيادة $over عن باقة $plan. تقدر تكمّل كلام عادي. رفع الملفات واقف لحد ما تمسح شوية ملفات أو تغيّر الباقة.';
  }

  @override
  String uploadsPausedMember(String over, String plan) {
    return 'ملفات الفريق زيادة $over عن باقة $plan. تقدر تكمّل كلام عادي. رفع الملفات واقف لحد ما المالك يفضّي مكان أو يغيّر الباقة.';
  }

  @override
  String get uploadsPausedManage => 'إدارة الملفات';

  @override
  String planNoticeMessagesHour(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count رسالة',
      few: '$count رسايل',
      two: 'رسالتين',
      one: 'رسالة واحدة',
    );
    return 'فاضلك $_temp0 في الساعة دي';
  }

  @override
  String planNoticeMessagesDay(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count رسالة',
      few: '$count رسايل',
      two: 'رسالتين',
      one: 'رسالة واحدة',
    );
    return 'فاضلك $_temp0 النهارده';
  }

  @override
  String planNoticeMessagesMonth(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count رسالة',
      few: '$count رسايل',
      two: 'رسالتين',
      one: 'رسالة واحدة',
    );
    return 'فاضلك $_temp0 الشهر ده';
  }

  @override
  String planNoticeTokensHour(int percent) {
    return 'استخدمت $percent% من توكنز الساعة دي';
  }

  @override
  String planNoticeTokensDay(int percent) {
    return 'استخدمت $percent% من توكنز النهارده';
  }

  @override
  String planNoticeTokensMonth(int percent) {
    return 'استخدمت $percent% من توكنز الشهر ده';
  }

  @override
  String planNoticeBack(String when) {
    return 'هيرجع رصيد جديد $when.';
  }

  @override
  String usageCodingTokens(String used, String allowed) {
    return 'رموز البرمجة: $used من $allowed';
  }

  @override
  String get codeSteerNow => 'ابعتها دلوقتي';

  @override
  String get codeSteerAfter => 'بعد الدور ده';

  @override
  String get codeSteerHint =>
      'ابعتها دلوقتي: AURA هيقراها قبل خطوته الجاية، ومفيش حاجة شغالة هتتقطع.';

  @override
  String get codeSteerTooLong =>
      'طويلة على إنها تتبعت دلوقتي. ممكن تتبعت بعد الدور ده.';

  @override
  String get codeSteerSending => 'بنبعتها لـAURA…';

  @override
  String get codeSteerSent => 'اتبعتت. AURA هيقراها قبل خطوته الجاية.';

  @override
  String get codeSteerFailed =>
      'معرفناش نبعتها دلوقتي. هتتبعت لما الدور ده يخلص.';

  @override
  String get codeSteered => 'أضفتها وهو شغال';

  @override
  String get codeBackToRunning => 'أهلًا برجوعك. الشغل كمّل وإنت مش هنا.';

  @override
  String get codeEarlierTrimmed => 'الرسايل الأقدم في الجلسة دي مبقتش محفوظة.';

  @override
  String get codeReplyNone => 'الدور ده خلص من غير رد.';

  @override
  String codeStoppedEarlySteps(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'فيه $count خطوة ماتعملوش',
      few: 'فيه $count خطوات ماتعملوش',
      two: 'فيه خطوتين ماتعملوش',
      one: 'فيه خطوة ماتعملتش',
      zero: 'فيه شغل ماتعملش',
    );
    return '$_temp0';
  }

  @override
  String get codeStoppedEarlyWithheld =>
      'فيه نتيجة شكلها مش آمن، فـAURA سابتها ووقفت عندها.';

  @override
  String get codeStoppedEarlyLimit =>
      'الوقت أو المحاولات المتاحة للدور ده خلصت. ابعت رسالة عشان تكمّل.';

  @override
  String get codeStoppedEarlyUnfinished =>
      'AURA ماقدرتش تعدّي خطوة. الرد اللي فوق بيقول محتاجة إيه.';

  @override
  String get codeStoppedEarlyAllowance => 'حد الاستخدام بتاع النهارده خلص';

  @override
  String codeStoppedEarlyAllowanceResets(String time) {
    return 'مافتحتش المشروع بتاعك في الرسالة دي. الحد بيتجدد الساعة $time.';
  }

  @override
  String get codeStoppedEarlyAllowanceText =>
      'مافتحتش المشروع بتاعك في الرسالة دي. ابعتها تاني بعد ما الحد يتجدد.';

  @override
  String codeStoppedEarlyAllowanceMid(String time) {
    return 'AURA وقفت قبل ما تخلّص الرسالة دي. الحد بيتجدد الساعة $time.';
  }

  @override
  String get codeStoppedEarlyAllowanceMidText =>
      'AURA وقفت قبل ما تخلّص الرسالة دي. ابعتها تاني بعد ما الحد يتجدد.';

  @override
  String get codeStoppedEarlyCut => 'الرد طلع أطول من المساحة';

  @override
  String get codeStoppedEarlyCutText =>
      'كل الخطوات خلصت، والناقص هو باقي الكلام بس.';

  @override
  String codeStoppedEarlyCutSteps(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'الكلام ناقص، وفيه $count خطوة ماتعملوش.',
      few: 'الكلام ناقص، وفيه $count خطوات ماتعملوش.',
      two: 'الكلام ناقص، وفيه خطوتين ماتعملوش.',
      one: 'الكلام ناقص، وفيه خطوة ماتعملتش.',
    );
    return '$_temp0';
  }

  @override
  String get codeCarryOn => 'كمّل';

  @override
  String get codeCarryOnMessage =>
      'كمّل آخر رد من المكان اللي وقف عنده بالظبط، من غير ما تعيده.';

  @override
  String get codeCarryOnWithout => 'كمّل من غيرها';

  @override
  String get codeCarryOnWithoutMessage =>
      'كمّل باقي الشغل من غير النتيجة اللي اتسابت.';

  @override
  String get codeStoppedEarlyTask => 'المهمة دي وصلت لحدها';

  @override
  String get codeStoppedEarlyTaskText =>
      'اللي خلص محفوظ، ومفيش حاجة شغالة دلوقتي. لو كمّلنا هنستخدم أكتر من المتاح ليك النهارده.';

  @override
  String get codeStoppedEarlyTaskKept =>
      'اللي خلص متساب زي ما هو. ابعت رسالة وقت ما تحب نكمّل الباقي.';

  @override
  String get codeFinishTheRest => 'كمّل الباقي';

  @override
  String get codeFinishTheRestMessage =>
      'كمّل الأجزاء اللي لسه ماخلصتش في المهمة، وبعدها اجمع كل حاجة وشغّل الاختبارات.';

  @override
  String get codeKeepWhatIsReady => 'سيب اللي خلص بس';

  @override
  String codeAgentsRunning(int running, int total) {
    String _temp0 = intl.Intl.pluralLogic(
      running,
      locale: localeName,
      other: '$running أجزاء شغالين من $total',
      two: 'جزئين شغالين من $total',
      one: 'جزء واحد شغال من $total',
    );
    return '$_temp0';
  }

  @override
  String codeAgentsDone(int done, int total) {
    String _temp0 = intl.Intl.pluralLogic(
      total,
      locale: localeName,
      other: 'خلص $done من $total أجزاء',
      two: 'خلص $done من جزئين',
      one: 'خلص $done من جزء واحد',
    );
    return '$_temp0';
  }

  @override
  String codeAgentsLimitUsed(int percent) {
    return '$percent% من حد المهمة دي';
  }

  @override
  String get codeAgentWaiting => 'مستني دوره';

  @override
  String get codeAgentNotStarted => 'ما بدأش';

  @override
  String get codeAgentReported => 'التقرير جاهز';

  @override
  String get codeAgentFailed => 'ماخلصش';

  @override
  String get codeAgentFailedTwice =>
      'ماخلصش من أول مرة، واتجرب تاني على موديل أقوى، وبرضه ماخلصش';

  @override
  String get codeAgentStopped => 'إنت وقّفت الجزء ده';

  @override
  String get codeAgentModel => 'الموديل';

  @override
  String get codeAgentWhy => 'ليه الموديل ده';

  @override
  String get codeAgentSimple => 'بسيط';

  @override
  String get codeAgentReading => 'قراية كتير';

  @override
  String get codeAgentMedium => 'متوسط';

  @override
  String get codeAgentHard => 'صعب';

  @override
  String get codeAgentMayChange => 'يقدر يغيّر';

  @override
  String get codeAgentReadsOnly => 'ولا حاجة. بيقرا ويكتب تقرير بس.';

  @override
  String get codeAgentAskedTo => 'المطلوب منه';

  @override
  String get codeAgentWork => 'عمل إيه';

  @override
  String get codeAgentEnded => 'انتهى إزاي';

  @override
  String get codeAgentStop => 'وقّف الجزء ده';

  @override
  String get codeAgentStopping => 'بيقف…';

  @override
  String get codeAgentStopNote => 'باقي الأجزاء هتكمّل.';

  @override
  String get codeAgentStopFailed => 'ماقدرناش نوقفه. جرّب تاني.';

  @override
  String get codeReviewChanges => 'راجع التغييرات';

  @override
  String get codeDraftPullRequest => 'مسودة pull request';

  @override
  String get codeDraftPullRequestMessage =>
      'افتح مسودة pull request بالتغييرات اللي في الجلسة دي.';

  @override
  String get codePullRequestOpened => 'مسودة الـpull request اتفتحت';

  @override
  String codeTestsPassed(int passed) {
    String _temp0 = intl.Intl.pluralLogic(
      passed,
      locale: localeName,
      other: '$passed اختبارات نجحت',
      one: 'اختبار واحد نجح',
    );
    return '$_temp0';
  }

  @override
  String codeTestsFailed(int failed, int total) {
    return '$failed من $total اختبارات فشلت';
  }

  @override
  String codeMoreFiles(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'و$count ملفات كمان',
      one: 'وملف كمان',
    );
    return '$_temp0';
  }

  @override
  String get codePlaceCloud => 'السحابة';

  @override
  String get codeWorking => 'شغال عليها…';

  @override
  String get pendingActionsTaskNoReminder =>
      'هتروح للمهام. AURA لسه مابيقدرش يبعت تذكير.';

  @override
  String get pendingActionsTasksSaved =>
      'اتحفظت في المهام. AURA لسه مابيقدرش يبعت تذكير.';

  @override
  String get newProjectRunsNowhere =>
      'مفيش مكان يشغّل البناء لسه. وصّل كمبيوتر عشان تبدأ.';

  @override
  String get accountLockTitle => 'اسأل مين بيفتح AURA';

  @override
  String get accountLockSubtitle => 'ببصمة الموبايل ده أو الوش أو رمز القفل';

  @override
  String get accountLockReason => 'أكّد إنك إنت عشان تغيّر ده';

  @override
  String get accountLockUnchanged =>
      'مفيش حاجة اتغيرت، لأن الموبايل ماأكدش إنك إنت.';

  @override
  String get permManage => 'الوضع الافتراضي والقواعد المحفوظة';

  @override
  String get knowledgeDocumentDeleted => 'المستند اتمسح';

  @override
  String get chatOpensInCode => 'كود';

  @override
  String get settingsVersionUnknown => 'نسخة من الكود مباشرة';

  @override
  String get engineerCloudReadNotice => 'اقرا إشعار السحابة';

  @override
  String get sideMenuNews => 'فيه إشعارات جديدة';

  @override
  String sideMenuWaitingAll(int count) {
    return 'شوف الكل ($count)';
  }

  @override
  String get inboxKindSkill => 'مهارة';

  @override
  String get inboxNeedsYouUnknown =>
      'معرفناش نشوف كل اللي ممكن يكون مستنيك. اسحب لتحت وجرّب تاني.';

  @override
  String get searchHint => 'ابحث';

  @override
  String get searchIntro => 'ابحث في محادثاتك وملفاتك ومهامك.';

  @override
  String get searchAll => 'الكل';

  @override
  String get searchChats => 'المحادثات';

  @override
  String get searchFiles => 'الملفات';

  @override
  String get searchTasks => 'المهام';

  @override
  String get searchClear => 'امسح البحث';

  @override
  String searchNothing(String query) {
    return 'مفيش نتيجة لـ «$query»';
  }

  @override
  String get searchReading => 'لسه بندوّر في الرسايل القديمة…';

  @override
  String get searchFilesIncomplete => 'معرفناش ندوّر في ملفاتك دلوقتي.';

  @override
  String get searchFileMade => 'AURA عملته';

  @override
  String get searchFileAdded => 'مستند إنت ضفته';

  @override
  String get searchTaskDone => 'خلصت';

  @override
  String get chatAddCamera => 'الكاميرا';

  @override
  String get chatAddPhotos => 'الصور';

  @override
  String get chatAddFiles => 'الملفات';

  @override
  String get chatAddSkill => 'استخدم مهارة';

  @override
  String get chatMyDocuments => 'مستنداتي';

  @override
  String get chatMyDocumentsOn => 'AURA يقدر يدوّر فيها في المحادثة دي';

  @override
  String get chatMyMemory => 'ذاكرتي';

  @override
  String get chatMyMemoryOn => 'AURA يقدر يستخدمها في المحادثة دي';

  @override
  String get chatSourceOff => 'مقفولة في المحادثة دي بس';

  @override
  String get chatCameraUnavailable =>
      'AURA ماقدرش يفتح الكاميرا أو الصور. راجع صلاحياته في إعدادات الموبايل.';

  @override
  String get chatModelMore => 'نماذج تانية';

  @override
  String get chatStartExplain => 'اشرحلي حاجة';

  @override
  String get chatStartExplainWords => 'اشرحلي ';

  @override
  String get chatStartWrite => 'اكتب رسالة';

  @override
  String get chatStartWriteWords => 'اكتب رسالة لـ ';

  @override
  String get chatStartCode => 'اشتغل على كود';

  @override
  String chatContinueNamed(String title) {
    return 'كمّل: $title';
  }

  @override
  String chatMoreContext(int percent) {
    return 'السياق: مليان $percent%';
  }

  @override
  String chatMoreFiles(int count) {
    return 'ملفات المحادثة ($count)';
  }
}
