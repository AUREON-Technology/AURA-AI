// The owner's legal pages (spec §5.5): terms of service, privacy policy, refund policy.
// Required by Fawry, the app stores and Egypt's Law 151/2020; the owner supplies the text.
// Every build links the live policy page (owner decision, 2026-12): one page with a section for
// each, at https://aura.aureon-ai.tech/us. A build can point elsewhere with
// `--dart-define=TERMS_URL=… PRIVACY_URL=… REFUND_URL=…`, or leave a link out by setting it to
// an empty string. Only an https address is linked -- never a dead or insecure one.

import 'package:flutter/foundation.dart';

@immutable
class LegalLinks {
  const LegalLinks({this.terms, this.privacy, this.refund, this.contact});

  /// The live policy page and its three sections, used when a build sets nothing else.
  static const defaultTermsUrl = 'https://aura.aureon-ai.tech/us#terms';
  static const defaultPrivacyUrl = 'https://aura.aureon-ai.tech/us#privacy';
  static const defaultRefundUrl = 'https://aura.aureon-ai.tech/us#refund';

  /// How to reach the people behind AURA: the same page's contact section.
  static const defaultContactUrl = 'https://aura.aureon-ai.tech/us#contact';

  factory LegalLinks.fromEnvironment() => LegalLinks.fromStrings(
        terms: const String.fromEnvironment('TERMS_URL', defaultValue: defaultTermsUrl),
        privacy: const String.fromEnvironment('PRIVACY_URL', defaultValue: defaultPrivacyUrl),
        refund: const String.fromEnvironment('REFUND_URL', defaultValue: defaultRefundUrl),
        contact: const String.fromEnvironment('CONTACT_URL', defaultValue: defaultContactUrl),
      );

  /// Links from raw addresses; anything that is not an https address with a host is left out.
  factory LegalLinks.fromStrings({String terms = '', String privacy = '', String refund = '', String contact = ''}) =>
      LegalLinks(terms: _uri(terms), privacy: _uri(privacy), refund: _uri(refund), contact: _uri(contact));

  final Uri? terms;
  final Uri? privacy;
  final Uri? refund;
  final Uri? contact;

  bool get isEmpty => terms == null && privacy == null && refund == null;

  static Uri? _uri(String raw) {
    final uri = Uri.tryParse(raw.trim());
    return uri != null && uri.scheme == 'https' && uri.host.isNotEmpty ? uri : null;
  }
}
