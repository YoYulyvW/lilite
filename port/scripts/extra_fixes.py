# Hand-written replacements kept as literal text (easier to review than escapes).

API_OLD = '''  #if canImport(Network)
    func apply(to config: URLSessionConfiguration) {
      guard enabled, let n = UInt16(port), n > 0, let port = NWEndpoint.Port(rawValue: n) else {
        return
      }
      let proxy = ProxyConfiguration(httpCONNECTProxy: .hostPort(host: .init(host), port: port))
      config.proxyConfigurations = [proxy]
    }
  #endif'''

API_NEW = '''  // iOS 16 has no NWProxy on NWParameters: keep the URLSession proxy dictionary.
  func apply(to config: URLSessionConfiguration) {
    guard enabled, let n = UInt16(port), n > 0 else { return }
    let h = host.trimmingCharacters(in: .whitespaces)
    config.connectionProxyDictionary = [
      "HTTPEnable": true, "HTTPProxy": h, "HTTPPort": Int(n),
      "HTTPSEnable": true, "HTTPSProxy": h, "HTTPSPort": Int(n)
    ]
  }'''

FEED_TITLES = [
    ('.background { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }',
     '.background(alignment: .center) { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }'),
    ('.background(Color(uiColor: .systemGroupedBackground).ignoresSafeArea())',
     '.background(alignment: .center) { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }'),
]

CATALOG_OLD = '.navigationTitle((name.map { $0 + "的" } ?? "") + "舰队" + (total.map { "（" + String($0) + "）" } ?? ""))'
CATALOG_NEW = '.navigationTitle(catalogTitle)'
CATALOG_PROP = '''  /// Extracted from the body: the inline expression blew the type checker's budget.
  private var catalogTitle: String {
    (name.map { $0 + "的" } ?? "") + "舰队" + (total.map { "（" + String($0) + "）" } ?? "")
  }
'''

REL_OLD = '.navigationTitle(alsoFollowsCreator ? "我关注的" + (total.map(String.init) ?? "") + "人也关注了" + (remoteName ?? "TA") : (remoteName.map { "我与" + $0 + "的" } ?? "") + "共同关注")'
REL_NEW = '.navigationTitle(listTitle)'
REL_PROP = '''  /// Extracted from the body: the inline expression blew the type checker's budget.
  private var listTitle: String {
    alsoFollowsCreator
      ? "我关注的" + (total.map(String.init) ?? "") + "人也关注了" + (remoteName ?? "TA")
      : (remoteName.map { "我与" + $0 + "的" } ?? "") + "共同关注"
  }
'''

def _insert_before(text, marker, insertion):
    idx = text.find(marker)
    if idx < 0:
        return text, False
    return text[:idx] + insertion + text[idx:], True

def run_extra_fixes(read, write):
    def edit(rel, pairs, label=''):
        text = read(rel)
        if not text:
            return
        before = text
        for old, new in pairs:
            text = text.replace(old, new)
        if text != before:
            write(rel, text)
            print('  patched ' + rel + (' (' + label + ')' if label else ''))

    edit('Sources/PiliNative/Library/Feed.swift', FEED_TITLES, 'background')
    edit('Sources/PiliNative/Library/HistoryLibrary.swift',
         [('title: { type in type == "all"', 'title: { (type: String) in type == "all"')], 'closure type')
    edit('Sources/PiliNative/Playback/PlayerKeyboard.swift',
         [('.focusable(' + chr(10) + '      enabled && foreground' + chr(10) + '    )', ''),
          ('.focusable(enabled && foreground)', '')], 'no key focus')
    edit('Sources/PiliNative/Network/APIProxy.swift', [(API_OLD, API_NEW)], 'proxy dictionary')
    edit('Sources/PiliNative/Playback/PlayerViewport.swift',
         [('anchor: CGPoint(x: v.startAnchor.x, y: v.startAnchor.y), size: size,',
           'anchor: CGPoint(x: size.width / 2, y: size.height / 2), size: size,')], 'zoom anchor')
    edit('Sources/PiliNative/Timing/ClockPicture.swift',
         [('screen.sampleBufferRenderer.flush(removingDisplayedImage: true)', 'screen.flush()'),
          ('let renderer = screen.sampleBufferRenderer', 'let renderer = screen'),
          ('renderer.flush(removingDisplayedImage: true)', 'renderer.flush()')], 'AVSampleBufferDisplayLayer')

    # iOS 16: the hand-written HTTP/1.1 client times out (-1001 on device); use URLSession.
    edit('Sources/PiliNative/Network/HTTP11Connection.swift',
         [('    if HTTP11Message.requiresSystemSession(',
           '    if #unavailable(iOS 17.0) || HTTP11Message.requiresSystemSession(')], 'http11 fallback')

    # iOS 16 has no scrollTargetBehavior(.paging): make the channel pager a UIScrollView pager.
    edit('Sources/PiliNative/Library/RetainedDeck.swift',
         [('.scrollIndicators(.hidden)', '.scrollIndicators(.hidden)' + chr(10) + '        .background(PiliPagingEnabler().frame(width: 0, height: 0))')], 'paging')

    # iOS 16 has no paging ScrollView behaviour: use the page TabView, which pages natively.
    text = read('Sources/PiliNative/Library/RetainedDeck.swift')
    if text and 'if swipe {' in text:
        nl = chr(10)
        i = text.index('      if swipe {')
        depth, k = 0, text.index('{', i)
        while k < len(text):
            c = text[k]
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    break
            k += 1
        body = ('      TabView(selection: $selection) {' + nl
                + '        ForEach(choices, id: ' + chr(92) + '.self) { choice in' + nl
                + '          page(choice).tag(choice)' + nl
                + '        }' + nl
                + '      }' + nl
                + '      .tabViewStyle(.page(indexDisplayMode: .never))' + nl
                + '      .background(alignment: .center) { LeadingEdgeNavigation(fullWidth: true).frame(width: 0, height: 0) }')
        text = text[:i] + body + text[k + 1:]
        write('Sources/PiliNative/Library/RetainedDeck.swift', text)
        print('  RetainedDeck: paging ScrollView -> page TabView')

    # type-check budget: lift the two long navigationTitle expressions out of the bodies
    text = read('Sources/PiliNative/Social/CreatorCatalog.swift')
    if text and CATALOG_OLD in text:
        text = text.replace(CATALOG_OLD, CATALOG_NEW)
        text, ok = _insert_before(text, 'struct CreatorGuards: View {' + chr(10), '')
        idx = text.find('struct CreatorGuards: View {')
        body = text.find('  var body: some View {', idx)
        if body > 0:
            text = text[:body] + CATALOG_PROP + text[body:]
            write('Sources/PiliNative/Social/CreatorCatalog.swift', text)
            print('  patched CreatorCatalog (title extracted)')
    text = read('Sources/PiliNative/Social/CreatorRelations.swift')
    if text and REL_OLD in text:
        text = text.replace(REL_OLD, REL_NEW)
        body = text.find('  var body: some View {')
        if body > 0:
            text = text[:body] + REL_PROP + text[body:]
            write('Sources/PiliNative/Social/CreatorRelations.swift', text)
            print('  patched CreatorRelations (title extracted)')
