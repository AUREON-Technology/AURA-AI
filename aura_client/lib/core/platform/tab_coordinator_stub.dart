import 'tab_coordinator.dart';

/// Not a browser: there are no other tabs.
TabCoordinator createPlatformTabCoordinator() => LocalTabCoordinator();
