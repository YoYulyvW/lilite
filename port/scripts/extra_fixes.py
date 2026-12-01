# Extra hand-written replacements that are easier to keep as literal text.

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
      \"HTTPEnable\": true, \"HTTPProxy\": h, \"HTTPPort\": Int(n),
      \"HTTPSEnable\": true, \"HTTPSProxy\": h, \"HTTPSPort\": Int(n)
    ]
  }'''

def run_extra_fixes(read, write):
    text = read('Sources/PiliNative/Library/Feed.swift')
    if text:
        text = text.replace('.background { Color(uiColor: .systemGroupedBackground).ignoresSafeArea() }',
                            '.background(Color(uiColor: .systemGroupedBackground).ignoresSafeArea())')
        write('Sources/PiliNative/Library/Feed.swift', text)
    text = read('Sources/PiliNative/Library/HistoryLibrary.swift')
    if text:
        text = text.replace('title: { type in type == \"all\"', 'title: { (type: String) in type == \"all\"')
        write('Sources/PiliNative/Library/HistoryLibrary.swift', text)
    text = read('Sources/PiliNative/Playback/PlayerKeyboard.swift')
    if text:
        text = text.replace('.focusable(' + chr(10) + '      enabled && foreground' + chr(10) + '    )', '')
        text = text.replace('.focusable(enabled && foreground)', '')
        write('Sources/PiliNative/Playback/PlayerKeyboard.swift', text)
    text = read('Sources/PiliNative/Network/APIProxy.swift')
    if text and API_OLD in text:
        write('Sources/PiliNative/Network/APIProxy.swift', text.replace(API_OLD, API_NEW))
        print('  APIProxy.apply -> connectionProxyDictionary')
    text = read('Sources/PiliNative/Playback/PlayerViewport.swift')
    if text and 'magnificationStart' in text:
        text = text.replace('anchor: CGPoint(x: magnificationStart.x, y: magnificationStart.y), size: size,',
                            'anchor: CGPoint(x: size.width / 2, y: size.height / 2), size: size,')
        write('Sources/PiliNative/Playback/PlayerViewport.swift', text)
        print('  viewport zoom anchor -> centre')
