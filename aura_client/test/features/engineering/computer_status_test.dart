// One status for the person's computer (2026-12-30): the app's heartbeat and the host daemon are
// two answers, and the screens used to show both.

import 'dart:io';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/computer_status.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';

PairedComputer _pc(String id, {bool online = false, String? name}) =>
    PairedComputer(linkId: id, name: name ?? id, online: online);

void main() {
  const off = HostFolders(connected: false);

  test('no daemon: whether AURA is open there decides between starting file access and opening AURA', () {
    ComputerState of(List<PairedComputer> all) => computerStateFrom(off, PairedComputers(computers: all));
    expect(of([_pc('a', online: true)]), ComputerState.fileAccessOff);
    expect(of([_pc('a'), _pc('b', online: true)]), ComputerState.fileAccessOff);
    expect(of([_pc('a')]), ComputerState.offline);
    expect(of([]), ComputerState.nonePaired);
  });

  test('a server that cannot list computers says offline, never "none paired"', () {
    expect(computerStateFrom(off, null), ComputerState.offline);
    expect(computerStateFrom(off, const PairedComputers(computers: [], supported: false)), ComputerState.offline);
  });

  test('a connected daemon answers by itself, whatever the list says', () {
    const roots = [HostFolder(path: '/a', trusted: true)];
    const none = PairedComputers(computers: []);
    expect(computerStateFrom(const HostFolders(connected: true, remoteControl: true, roots: roots), none),
        ComputerState.ready);
    expect(computerStateFrom(const HostFolders(connected: true, remoteControl: true), none), ComputerState.noFolder);
    expect(computerStateFrom(const HostFolders(connected: true, remoteControl: false, roots: roots), none),
        ComputerState.controlOff);
  });

  test('the computer is named only when one can be meant', () {
    String? name(List<PairedComputer> all) => ComputerCheck(paired: all).name;
    expect(name([_pc('Office PC')]), 'Office PC');
    expect(name([_pc('Office PC'), _pc('Laptop', online: true)]), 'Laptop');
    expect(name([_pc('Office PC', online: true), _pc('Laptop', online: true)]), isNull);
    expect(name([]), isNull);
  });

  test('every state but ready has a step, and the steps name the real buttons in both languages', () {
    for (final code in ['en', 'ar']) {
      final l10n = lookupAppLocalizations(Locale(code));
      for (final state in ComputerState.values) {
        expect(computerNextStep(l10n, state) == null, state == ComputerState.ready, reason: '$code $state');
      }
      expect(l10n.engineerComputerStepStart, contains(l10n.hostStart));
      expect(l10n.engineerComputerStepStart, contains(l10n.engineerComputerFileAccessOff));
      expect(l10n.engineerComputerStepControl, contains(l10n.hostdRemoteControlTitle));
      expect(l10n.engineerComputerStepControl, contains(l10n.ideSettingsRemoteControl));
      expect(l10n.engineerComputerStepFolder, contains(l10n.explorerGrantAccess));
    }
  });

  test('no string says the computer "isn\'t connected" any more', () {
    expect(File('lib/l10n/app_en.arb').readAsStringSync(), isNot(contains("Your computer isn't connected")));
  });

  test('a cloud session is named from the first line of its first message', () {
    expect(cloudSessionTitleFrom('Fix the login test'), 'Fix the login test');
    expect(cloudSessionTitleFrom('\n\n  Fix   the login\ttest \nIt fails on CI'), 'Fix the login test');
    expect(cloudSessionTitleFrom('  \n '), '');
    final long = cloudSessionTitleFrom('Add pagination to the orders list and keep the filters when the person goes back');
    expect(long, 'Add pagination to the orders list and keep the filters when…');
    expect(cloudSessionTitleFrom('ا' * 80), '${'ا' * 60}…');
    expect(cloudSessionTitleFrom('😀' * 80), '${'😀' * 60}…');
  });
}
