/// What this browser tab remembers about the chat it shows, so refreshing the page stays in it.
///
/// [chatOfReloadedPage] is the chat the tab showed before this load, but only when the load is a
/// refresh or the browser bringing back a tab it had discarded. A new tab, a typed address or a
/// link is an opening, which starts a new chat. [rememberOpenChat] keeps the id in this tab's
/// `sessionStorage`. Both do nothing off the web.
library;

export 'open_chat_memory_stub.dart'
    if (dart.library.js_interop) 'open_chat_memory_web.dart';
