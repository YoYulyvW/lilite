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

FEED_A = '.background { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }'
FEED_B = '.background(Color(uiColor: .systemGroupedBackground).ignoresSafeArea())'
FEED_C = '.background(alignment: .center) { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }'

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

    edit('Sources/PiliNative/Library/Feed.swift', [(FEED_A, FEED_C), (FEED_B, FEED_C)], 'background')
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
