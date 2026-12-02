#!/usr/bin/env python3
"""LiLite -> iOS 16.4 port transformer (idempotent).

Usage: python3 port_ios16.py <upstream-source-dir> [--repo OWNER/NAME] [--build N]

Steps:
  1. deployment targets: xcodeproj, Package.swift (app + sub packages), MediaKit build triples
  2. Observation (@Observable) -> Combine (ObservableObject + @Published)
  3. iOS 17/18 SwiftUI + Network APIs -> compat shims in Sources/PiliNative/Compat/IOS16Compat.swift
  4. in-app update check -> this fork's releases, with build-number comparison
"""
import os, re, sys, pathlib

REPO = 'YoYulyvW/lilite'
BUILD = 0
args = [a for a in sys.argv[1:] if not a.startswith('--')]
if '--repo' in sys.argv: REPO = sys.argv[sys.argv.index('--repo') + 1]
if '--build' in sys.argv: BUILD = int(sys.argv[sys.argv.index('--build') + 1])
ROOT = pathlib.Path(args[0] if args else '.').resolve()
HERE = pathlib.Path(__file__).resolve().parent
errors, warnings = [], []

def read(rel):
    p = ROOT / rel
    if not p.exists():
        errors.append('missing file: ' + rel)
        return ''
    return p.read_text(encoding='utf-8')

def write(rel, text):
    (ROOT / rel).write_text(text, encoding='utf-8')

def sub_file(rel, old, new, required=True):
    text = read(rel)
    if not text:
        return
    if old in text:
        write(rel, text.replace(old, new))
    elif new in text:
        return
    elif required:
        errors.append(rel + ': pattern not found: ' + old[:70].replace(chr(10), ' '))

def swift_files(*roots):
    seen = []
    for r in roots:
        base = ROOT / r
        if not base.exists():
            continue
        for p in base.rglob('*.swift'):
            if any(x in p.parts for x in ('build', '.build', 'dist', 'Compat')):
                continue
            seen.append(p)
    return seen

def rewrite_all(fn, *roots):
    for p in swift_files(*roots):
        old = p.read_text(encoding='utf-8', errors='ignore')
        new = fn(old)
        if new != old:
            p.write_text(new, encoding='utf-8')

def strip_call(text, marker):
    """Remove every .marker(...) call (balanced parens); returns (text, count)."""
    out, i, count = [], 0, 0
    while True:
        j = text.find(marker, i)
        if j < 0:
            out.append(text[i:])
            break
        k = j + len(marker)
        if k < len(text) and text[k] != '(':
            out.append(text[i:k])
            i = k
            continue
        depth, m = 0, k
        while m < len(text):
            if text[m] == '(':
                depth += 1
            elif text[m] == ')':
                depth -= 1
                if depth == 0:
                    break
            m += 1
        out.append(text[i:j])
        i = m + 1
        count += 1
    return ''.join(out), count

def rename_call(text, old, new):
    return text.replace(old + '(', new + '(')

ONCHANGE2 = re.compile(r'\.onChange\(of:\s*([^)]*?)\)(\s*)\{\s*([A-Za-z_]\w*)\s*,\s*([A-Za-z_]\w*)\s+in')

def match_brace(text, open_index):
    """Index of the brace matching text[open_index]."""
    depth, i = 0, open_index
    while i < len(text):
        c = text[i]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1

def strip_ios27(text):
    """Drop branches guarded by iOS 27 APIs the current SDK does not ship."""
    text = re.sub(r'guard\s+#available\(iOS 27[^)]*\)', 'guard false', text)
    out, i = '', 0
    while True:
        m = re.search(r'if\s+#available\(iOS 27[^)]*\)\s*\{', text[i:])
        if not m:
            out += text[i:]
            break
        start = i + m.start()
        brace = i + m.end() - 1
        end = match_brace(text, brace)
        rest = text[end + 1:]
        me = re.match(r'\s*else\s*\{', rest)
        if me:
            eb = end + 1 + me.end() - 1
            eend = match_brace(text, eb)
            out += text[i:start] + text[eb + 1:eend]
            i = eend + 1
        else:
            out += text[i:start]
            i = end + 1
    return out

def drop_initial_arg(text):
    """Rename .onChange( -> .piliOnChange( and strip any , initial: <bool> argument.

    Parentheses inside string literals (interpolations) must not end the argument list.
    """
    out, i = '', 0
    while True:
        j = text.find('.onChange(', i)
        if j < 0:
            out += text[i:]
            break
        open_paren = j + len('.onChange')
        depth, k, in_str, esc = 0, open_paren, False, False
        while k < len(text):
            c = text[k]
            if in_str:
                if esc:
                    esc = False
                elif c == chr(92):
                    esc = True
                elif c == chr(34):
                    in_str = False
            elif c == chr(34):
                in_str = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    break
            k += 1
        params = text[open_paren + 1:k]
        params = re.sub(r',\s*initial:\s*(?:true|false)', '', params)
        out += text[i:j] + '.piliOnChange(' + params + ')'
        i = k + 1
    return out

def fill_empty_division(text):
    """WindowCanvas.division loses its body when the iOS 27 branch is dropped."""
    broken = 'static func division(in proxy: GeometryProxy) -> CGRect? {'
    if broken in text:
        idx = text.index(broken) + len(broken)
        rest = text[idx:]
        if rest.lstrip().startswith('}'):
            text = text[:idx] + chr(10) + '    return nil' + text[idx:]
    return text

def delete_func_block(text, token):
    """Remove the whole func declaration that contains token (brace balanced)."""
    idx = text.find(token)
    if idx < 0:
        return text, False
    fi = text.rfind('func ', 0, idx)
    if fi < 0:
        return text, False
    ls = text.rfind(chr(10), 0, fi) + 1
    j = text.find('{', fi)
    if j < 0:
        return text, False
    end = match_brace(text, j)
    k = end + 1
    while k < len(text) and text[k] in chr(10):
        k += 1
    return text[:ls] + text[k:], True

def surgical_fixes():
    plans = [
        ('Sources/PiliNative/Social/ReplyRichText.swift', ['primaryActionFor textItem: UITextItem', 'menuConfigurationFor textItem: UITextItem']),
        ('Sources/PiliNative/Social/EmotePreview.swift', ['open: @escaping (URL) -> Void) -> UITextItem.MenuConfiguration']),
        ('Sources/PiliNative/Playback/PlayerKeyboard.swift', ['_ press: KeyPress']),
    ]
    for rel, tokens in plans:
        text = read(rel)
        if not text:
            continue
        for token in tokens:
            while True:
                text, done = delete_func_block(text, token)
                if not done:
                    break
        write(rel, text)
        print('  removed iOS 17 func block(s): ' + rel)
    rel = 'Sources/PiliNative/Social/Discussion.swift'
    text = read(rel)
    if text:
        for old, new in (('.foregroundStyle(.tint)', '.foregroundColor(.accentColor)'),
                         ('.foregroundStyle(.pink)', '.foregroundColor(.pink)'),
                         ('.foregroundStyle(.secondary)', '.foregroundColor(.secondary)'),
                         ('.foregroundStyle(.primary.opacity(0.85))', '.foregroundColor(.primary.opacity(0.85))')):
            text = text.replace(old, new)
        write(rel, text)
    rel = 'Sources/PiliNative/Playback/MPVPlayer.swift'
    text = read(rel)
    if text and 'piliAssumeMain { picture?.invalidate() }' in text:
        write(rel, text.replace('piliAssumeMain { picture?.invalidate() }', 'piliAssumeMain { self.picture?.invalidate() }'))
        print('  deinit explicit self: ' + rel)
    exec(compile((HERE / "extra_fixes.py").read_text(), "extra_fixes.py", "exec"), globals())
    run_extra_fixes(read, write)
    fix_url_handler(read, write)
    fix_app_body(read, write)

def transform_swift(text):
    # iOS 27 API branches the shipping SDK cannot compile
    text = strip_ios27(text)
    text = fill_empty_division(text)
    text = drop_initial_arg(text)
    # onChange(of: x, initial: true) -> onChange(of: x)
    text = re.sub(r'\.onChange\(of:\s*([^)]*?),\s*initial:\s*(?:true|false)\s*\)', r'.onChange(of: \1)', text)
    # iOS 17 duplicates of iOS 16 APIs
    text = text.replace('.navigationDestination(item:', '.piliNavigationDestination(item:')
    text = text.replace('.buttonBorderShape(.circle)', '.buttonBorderShape(.capsule)')
    text = text.replace('MagnifyGesture()', 'MagnificationGesture()')
    text = text.replace('.magnification', '')
    text = re.sub(r'[.]coordinateSpace[(][.]named[(]([^)]*)[)][)]', r'.coordinateSpace(name: \1)', text)
    text = text.replace('.frame(in: .scrollView(axis: .vertical))', '.frame(in: .global)')
    text = text.replace('.frame(in: .scrollView(axis: .horizontal))', '.frame(in: .global)')
    text = text.replace('.frame(in: .scrollView)', '.frame(in: .global)')
    text = text.replace('.separator)', '.piliSeparator)')
    text = text.replace('(.separator,', '(.piliSeparator,')
    text = text.replace('proxy.reservedRegions(kind: .occlusion).filter(\.isActive).map(\.frame)', '[] as [CGRect]')
    text = text.replace('proxy.reservedRegions(kind: .division).filter(\.isActive).map(\.frame)', '[] as [CGRect]')

    pass

    # onChange with old/new -> piliOnChange
    text = ONCHANGE2.sub(lambda m: '.piliOnChange(of: %s)%s{ %s, %s in' % (m.group(1), m.group(2), m.group(3), m.group(4)), text)
    # decorative iOS 17/18 modifiers that have no iOS 16 equivalent
    text, _ = strip_call(text, '.symbolEffect')
    text = strip_content_transition(text)
    for marker in ('.scrollTargetBehavior', '.defaultScrollAnchor', '.inspector', '.onKeyPress', '.focusEffectDisabled', '.listSectionSpacing', '.contentTransition'):
        text, _ = strip_call(text, marker)
    # renames
    text = rename_call(text, '.scrollTargetLayout', '.piliScrollTargetLayout')
    text = rename_call(text, '.scrollClipDisabled', '.piliScrollClipDisabled')
    text = rename_call(text, '.scrollPosition', '.piliScrollPosition')
    text = rename_call(text, '.safeAreaPadding', '.piliSafeAreaPadding')
    text = rename_call(text, '.containerRelativeFrame', '.piliContainerRelativeFrame')
    text = rename_call(text, '.onGeometryChange', '.piliOnGeometryChange')
    text = rename_call(text, '.sensoryFeedback', '.piliSensoryFeedback')
    text = rename_call(text, '.snappy', '.piliSnappy')
    text = rename_call(text, '.bouncy', '.piliBouncy')
    text = rename_call(text, '.smooth', '.piliSmooth')
    text = text.replace('.toolbarTitleDisplayMode(', '.navigationBarTitleDisplayMode(')
    text = text.replace('MainActor.assumeIsolated', 'piliAssumeMain')
    text = text.replace('@Bindable var', '@PiliBindable var')
    text = text.replace('.animation(.spring(duration:', '.animation(.piliBouncy(duration:')
    return text

def scan_lines(text):
    """Per-line brace depth + whether the line starts inside a string literal."""
    depths, instrs = [], []
    depth, i, n, line_start = 0, 0, len(text), True
    instr = intriple = esc = comment = False
    while i < n:
        c = text[i]
        if line_start:
            depths.append(depth)
            instrs.append(instr or intriple)
            line_start = False
        if c == chr(10):
            comment = False
            line_start = True
            i += 1
            continue
        if comment:
            i += 1
            continue
        if intriple:
            if text.startswith(chr(34) * 3, i):
                intriple = False
                i += 3
                continue
            i += 1
            continue
        if instr:
            if esc:
                esc = False
            elif c == chr(92):
                esc = True
            elif c == chr(34):
                instr = False
            i += 1
            continue
        if text.startswith(chr(34) * 3, i):
            intriple = True
            i += 3
            continue
        if c == chr(34):
            instr = True
            i += 1
            continue
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            comment = True
            i += 2
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
        i += 1
    return depths, instrs

PROP = re.compile(r'^(\s*)((?:@\w+(?:\([^)]*\))?\s+)*)((?:(?:private|fileprivate|internal|public|open)(?:\(set\))?\s+)*)(var|let)\b')

def convert_observable(rel):
    text = read(rel)
    if not text or '@Observable' not in text:
        return
    lines = text.split(chr(10))
    depths, instrs = scan_lines(text)
    did = 0
    while True:
        obs = None
        for i, line in enumerate(lines):
            if re.search(r'@Observable\b', line):
                obs = i
                break
        if obs is None:
            break
        cls = obs if re.search(r'\bclass\s+\w+', lines[obs]) else None
        if cls is None:
            for k in range(obs + 1, min(obs + 4, len(lines))):
                if re.search(r'\bclass\s+\w+', lines[k]):
                    cls = k
                    break
        if cls is None:
            errors.append(rel + ': @Observable without class near line %d' % (obs + 1))
            lines[obs] = re.sub(r'@Observable\s*', '', lines[obs]) if lines[obs].strip() == '@Observable' else lines[obs]
            break
        decl = lines[cls]
        if 'ObservableObject' not in decl:
            brace = decl.index('{')
            head, tail = decl[:brace].rstrip(), decl[brace:]
            where = ''
            if ' where ' in head:
                head, where = head.split(' where ', 1)
                where = ' where ' + where
            after = head.split('class', 1)[1]
            after = __import__('re').sub(r'<[^<>]*>', '', after)   # generic constraints are not inheritance
            has_super = ':' in after
            head = head + (', ObservableObject' if has_super else ': ObservableObject')
            lines[cls] = head + where + ' ' + tail
            did += 1
        deleted = False
        if lines[obs].strip() == '@Observable':
            del lines[obs]
            deleted = True
        else:
            lines[obs] = re.sub(r'@Observable\s*', '', lines[obs])
            if lines[obs].lstrip().startswith('class '):
                pass
        if deleted and cls > obs:
            cls -= 1
        base = depths[cls] if cls < len(depths) else 0
        end = len(lines)
        for k in range(cls + 1, len(lines)):
            if k < len(depths) and depths[k] == base:
                end = k
                break
        for k in range(cls + 1, min(end, len(lines))):
            line = lines[k]
            if '@ObservationIgnored' in line:
                lines[k] = re.sub(r'@ObservationIgnored\s+', '', line)
                continue
            if k >= len(depths) or depths[k] != base + 1 or (k < len(instrs) and instrs[k]):
                continue
            m = PROP.match(line)
            if not m or m.group(4) != 'var':
                continue
            stripped = line.strip()
            if re.search(r'\b(static|class)\b', m.group(3) + stripped.split('var', 1)[0]):
                continue
            computed = False
            if '{' in stripped:
                tail = stripped.split('{', 1)[1].strip()
                if tail.startswith('didSet') or tail.startswith('willSet'):
                    computed = False
                elif tail:
                    computed = True
                else:
                    nxt = ''
                    for q in range(k + 1, len(lines)):
                        if lines[q].strip():
                            nxt = lines[q].strip()
                            break
                    computed = not (nxt.startswith('didSet') or nxt.startswith('willSet'))
            if computed:
                continue
            lines[k] = m.group(1) + '@Published ' + line.lstrip()
    out = chr(10).join(lines)
    out = out.replace('import Observation', 'import Combine')
    seen = set()
    dedup = []
    for line in out.split(chr(10)):
        if line.strip() == 'import Combine':
            if 'combine' in seen:
                continue
            seen.add('combine')
        dedup.append(line)
    out = chr(10).join(dedup)
    if 'import Combine' not in out:
        out = re.sub(r'(^import [^\n]+\n)', r'\1import Combine\n', out, count=1)
    write(rel, out)
    print('  observable -> ObservableObject: %s (%d)' % (rel, did))

def strip_content_transition(text):
    out, i = [], 0
    while True:
        j = text.find('.contentTransition(', i)
        if j < 0:
            out.append(text[i:])
            break
        k = j + len('.contentTransition(')
        depth, m = 1, k
        while m < len(text) and depth:
            if text[m] == '(':
                depth += 1
            elif text[m] == ')':
                depth -= 1
            m += 1
        inner = text[k:m - 1]
        if '.symbolEffect(' in inner or '.numericText(' in inner:
            out.append(text[i:j])
        else:
            out.append(text[i:m])
        i = m
    return ''.join(out)

def keyframe_pops():
    plans = {
        'Sources/PiliNative/Playback/EngagementBar.swift': '.piliPop(trigger: pulse, lit: lit)',
        'Sources/PiliNative/Social/Discussion.swift': '.piliPopUp(trigger: active)',
    }
    for rel, replacement in plans.items():
        text = read(rel)
        if not text:
            continue
        i = text.find('.keyframeAnimator(')
        if i < 0:
            if '.piliPop' in text:
                continue
            errors.append(rel + ': no keyframeAnimator found')
            continue
        m = text.find('(', i)
        depth, k = 0, m
        while k < len(text):
            if text[k] == '(':
                depth += 1
            elif text[k] == ')':
                depth -= 1
                if depth == 0:
                    break
            k += 1
        k += 1
        while k < len(text) and text[k] in ' \t\n':
            k += 1
        if k < len(text) and text[k] == '{':
            depth, m2 = 0, k
            while m2 < len(text):
                if text[m2] == '{':
                    depth += 1
                elif text[m2] == '}':
                    depth -= 1
                    if depth == 0:
                        break
                m2 += 1
            k = m2 + 1
        rest = text[k:]
        lead = len(rest) - len(rest.lstrip())
        k += lead
        if text.startswith('keyframes:', k):
            k += len('keyframes:')
            while k < len(text) and text[k] in ' \t\n':
                k += 1
            if k < len(text) and text[k] == '{':
                depth, m3 = 0, k
                while m3 < len(text):
                    if text[m3] == '{':
                        depth += 1
                    elif text[m3] == '}':
                        depth -= 1
                        if depth == 0:
                            break
                    m3 += 1
                k = m3 + 1
        write(rel, text[:i] + replacement + text[k:])
        print('  keyframe animator -> %s: %s' % (replacement, rel))
def discover_observable_classes():
    names = set()
    for p in swift_files('Sources', 'Wire', 'ArchiveKit', 'MediaKit'):
        t = p.read_text(encoding='utf-8', errors='ignore')
        for m in re.finditer(r'@Observable\b[\s\S]{0,200}?\bclass\s+(\w+)', t):
            names.add(m.group(1))
    return names

def state_wrappers(classes):
    if not classes:
        return
    alt = '|'.join(sorted(classes))
    with_type = re.compile(r'@State((?:\s+(?:private|fileprivate))?)\s+var\s+(\w+)\s*:\s*(' + alt + r')\s*=')
    from_init = re.compile(r'@State((?:\s+(?:private|fileprivate))?)\s+var\s+(\w+)(?:\s*:\s*' + alt + r')?\s*=\s*(' + alt + r')\(')
    for p in swift_files('Sources'):
        old = p.read_text(encoding='utf-8', errors='ignore')
        new = with_type.sub(lambda m: '@StateObject%s var %s: %s =' % (m.group(1), m.group(2), m.group(3)), old)
        new = from_init.sub(lambda m: '@StateObject%s var %s = %s(' % (m.group(1), m.group(2), m.group(3)), new)
        if new != old:
            p.write_text(new, encoding='utf-8')
            print('  @State -> @StateObject: %s' % p.relative_to(ROOT))
def main():
    # 1. deployment targets
    sub_file('LiLite.xcodeproj/project.pbxproj', 'IPHONEOS_DEPLOYMENT_TARGET = 17.0;', 'IPHONEOS_DEPLOYMENT_TARGET = 16.4;')
    sub_file('Package.swift', '.iOS("17.0")', '.iOS("16.4")')
    for rel in ('Wire/Package.swift', 'ArchiveKit/Package.swift', 'MediaKit/Package.swift'):
        sub_file(rel, 'platforms: [.iOS(.v17), .macOS(.v13)]', 'platforms: [.iOS(.v16), .macOS(.v13)]', required=False)
        sub_file(rel, 'platforms: [.iOS(.v17)]', 'platforms: [.iOS(.v16)]', required=False)
    for rel in ('MediaKit/build-mpv.py', 'MediaKit/build-subtitles.py'):
        sub_file(rel, 'arm64-apple-ios17.0', 'arm64-apple-ios16.4')
        sub_file(rel, '-platform_version,ios,17.0', '-platform_version,ios,16.4', required=False)
    sub_file('MediaKit/build-decoder-libs.sh', 'triple=arm64-apple-ios17.0', 'triple=arm64-apple-ios16.4')
    sub_file('MediaKit/build-decoder-libs.sh', '-platform_version,ios,17.0', '-platform_version,ios,16.4', required=False)
    sub_file('MediaKit/build-dav1d.sh', 'arm64-apple-ios17.0', 'arm64-apple-ios16.4', required=False)

    # 2. Observation -> Combine
    classes = discover_observable_classes()
    for p in swift_files('Sources', 'Wire', 'ArchiveKit', 'MediaKit'):
        if '@Observable' in p.read_text(encoding='utf-8', errors='ignore'):
            convert_observable(str(p.relative_to(ROOT)).replace(os.sep, '/'))
    state_wrappers(classes)

    # 3. compat layer
    compat = ROOT / 'Sources/PiliNative/Compat/IOS16Compat.swift'
    compat.parent.mkdir(parents=True, exist_ok=True)
    compat.write_text((HERE / 'iOS16Compat.swift').read_text(encoding='utf-8'), encoding='utf-8')
    print('  compat layer -> Sources/PiliNative/Compat/IOS16Compat.swift')

    # 4. Swift API rewrites
    rewrite_all(transform_swift, 'Sources', 'Wire', 'ArchiveKit', 'MediaKit')
    surgical_fixes()
    # SwiftUI .background { } closure form needs the alignment argument on iOS 16.
    # Only the app target: the generated protobuf code has a `background` property.
    for path in (ROOT / 'Sources').rglob('*.swift'):
        old = path.read_text(encoding='utf-8', errors='ignore')
        new = old.replace('.background {', '.background(alignment: .center) {')
        new = new.replace('== .background(alignment: .center) {', '== .background {')
        if new != old:
            path.write_text(new, encoding='utf-8')


    # 4b. the IPA verifier asserts the upstream deployment target
    sub_file('Tools/inspect_ipa.py', 'declared==(17,0,0)', 'declared==(16,4,0)', required=False)

    # 5. hand-written replacements (keyframe pops, proxy client, update check)
    keyframe_pops()
    proxy_client()
    update_check()

    if warnings:
        print('WARN:')
        for w in warnings:
            print('  -', w)
    if errors:
        print('ERRORS:')
        for e in errors:
            print('  -', e)
        sys.exit(1)
    print('OK: LiLite iOS 16.4 port applied ->', ROOT)

def proxy_client():
    rel = 'Sources/PiliNative/Network/HTTP11Connection.swift'
    text = read(rel)
    if not text:
        return
    text = text.replace('-> ProxyConfiguration?', '-> PiliProxyConfig?')
    text = text.replace('var proxy: ProxyConfiguration', 'var proxy: PiliProxyConfig')
    text = text.replace('ProxyConfiguration?', 'PiliProxyConfig?')
    text = text.replace('proxy: ProxyConfiguration', 'proxy: PiliProxyConfig')
    text = text.replace(chr(10) + '      proxy = .init(httpCONNECTProxy: endpoint)',
                        chr(10) + '      proxy = PiliProxyConfig(httpConnect: host, port: p)')
    text = text.replace(chr(10) + '      proxy = .init(socksv5Proxy: endpoint)',
                        chr(10) + '      proxy = PiliProxyConfig(socks5: host, port: p)')
    text = text.replace('    proxy.allowFailover = false' + chr(10), '')
    text = text.replace('      proxy.applyCredential(username: user, password: password)',
                        '      proxy.username = user' + chr(10) + '      proxy.password = password')
    text = text.replace('var config = ProxyConfiguration(' + chr(10) +
                        '        httpCONNECTProxy: .hostPort(host: .init(proxy.host), port: port))',
                        'var config = PiliProxyConfig(httpConnect: proxy.host, port: n)')
    text = text.replace('      config.allowFailover = false' + chr(10), '')
    old_ctx = ('    if let proxy {' + chr(10) +
               '      let context = NWParameters.PrivacyContext(description: "PiliNative.HTTP11.proxy")' + chr(10) +
               '      context.disableLogging()' + chr(10) +
               '      context.proxyConfigurations = [proxy]' + chr(10) +
               '      parameters.setPrivacyContext(context)' + chr(10) +
               '    }')
    new_ctx = ('    // iOS 16 has no proxy support on NWParameters: connect directly there.' + chr(10) +
               '    if #available(iOS 17.0, *), let proxy, let native = proxy.native {' + chr(10) +
               '      let context = NWParameters.PrivacyContext(description: "PiliNative.HTTP11.proxy")' + chr(10) +
               '      context.disableLogging()' + chr(10) +
               '      context.proxyConfigurations = [native]' + chr(10) +
               '      parameters.setPrivacyContext(context)' + chr(10) +
               '    }' + chr(10) +
               '    _ = proxy')
    if old_ctx in text:
        text = text.replace(old_ctx, new_ctx)
    elif 'proxy.native' not in text:
        warnings.append('HTTP11 proxy block not found (already ported?)')
    write(rel, text)
    print('  proxy client -> PiliProxyConfig')

UPDATE_STRUCT = '''struct UpstreamRelease: Codable, Identifiable {
  let tag_name: String, created_at: Date, body: String?, draft: Bool?, prerelease: Bool?
  var id: String { tag_name }
  /// The iOS 16.4 build repository that publishes the IPAs this app installs.
  static let lilite = URL(string: "https://github.com/%%REPO%%")!
  static let project = lilite
  /// Installed version and build number; a release tagged above it is offered as an update.
  static let pinned = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0"
  static let pinnedBuild = Int(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "0") ?? 0
  static let pinnedDate = Date(timeIntervalSince1970: 1793691286)
  var page: URL { Self.project.appendingPathComponent("releases/tag").appendingPathComponent(tag_name) }
  /// Tags look like v1.0.26 or v1.0.26-b1012 (this repository appends its build number).
  static func parse(_ tag: String) -> (version: [Int], build: Int)? {
    var s = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
    var build = 0
    if let r = s.range(of: "-b", options: .backwards) {
      build = Int(s[r.upperBound...].prefix { $0.isNumber }) ?? 0
      s = String(s[s.startIndex..<r.lowerBound])
    }
    let fields = s.components(separatedBy: ".")
    guard !fields.isEmpty, fields.count <= 6,
      fields.allSatisfy({ !$0.isEmpty && $0.utf8.allSatisfy { (48...57).contains($0) } && Int($0) != nil }) else { return nil }
    return (fields.compactMap(Int.init), build)
  }
  var newer: Bool {
    guard let a = Self.parse(tag_name), let b = Self.parse(Self.pinned) else {
      return created_at > Self.pinnedDate && tag_name != Self.pinned
    }
    for index in 0..<max(a.version.count, b.version.count) {
      let x = a.version.indices.contains(index) ? a.version[index] : 0
      let y = b.version.indices.contains(index) ? b.version[index] : 0
      if x != y { return x > y }
    }
    return a.build > Self.pinnedBuild
  }
}
'''

def update_check():
    rel = 'Sources/PiliNative/Settings/ReleaseUpdates.swift'
    text = read(rel)
    if not text:
        return
    marker = 'struct UpstreamRelease: Codable, Identifiable {'
    end = text.find('@MainActor final class ReleaseUpdates')
    if marker in text and end > 0:
        text = text[:text.index(marker)] + UPDATE_STRUCT.replace('%%REPO%%', REPO) + text[end:]
    else:
        errors.append('ReleaseUpdates.swift: cannot locate UpstreamRelease struct')
    text = text.replace('https://api.github.com/repos/liuliuya2333/LiLite/releases?per_page=1',
                        'https://api.github.com/repos/' + REPO + '/releases?per_page=10')
    text = text.replace('liuliuya2333/LiLite', REPO)
    write(rel, text)
    print('  update check -> ' + REPO)

def fix_url_handler(read, write):
    text = read('Sources/PiliNative/PiliNativeApp.swift')
    if not text or 'handleOpenURL(_ url: URL)' in text:
        return
    i = text.find('        .onOpenURL { url in')
    if i < 0:
        return
    j = text.find(chr(10) + '        }', i)
    if j < 0:
        return
    block_end = j + len(chr(10) + '        }')
    struct_pos = text.rfind('struct ', 0, i)
    body_pos = text.find('  var body:', struct_pos)
    if body_pos < 0:
        return
    nl = chr(10)
    method = ('  private func handleOpenURL(_ url: URL) {' + nl
              + '    if OfficialAppHandoff.shared.returnedToSender(url) { return }' + nl
              + '    guard let link = SharedLink.parse(url.absoluteString) else { return }' + nl
              + '    if link == .appPage(.root) { returnHome(NavigationLayout.read(layoutData)) } else { incoming[active] = IncomingRoute(link: link) }' + nl
              + '  }' + nl + nl)
    text = text[:i] + '        .onOpenURL(perform: handleOpenURL)' + text[block_end:]
    text = text[:body_pos] + method + text[body_pos:]
    write('Sources/PiliNative/PiliNativeApp.swift', text)
    print('  PiliNativeApp: onOpenURL moved into a method')


def fix_app_body(read, write):
    text = read('Sources/PiliNative/PiliNativeApp.swift')
    if not text or 'appScene(' in text:
        return
    nl = chr(10)
    key = '    WindowGroup {'
    i = text.find(key)
    if i < 0:
        return
    # find the matching brace of WindowGroup
    open_idx = i + len(key) - 1
    depth, k = 0, open_idx
    while k < len(text):
        c = text[k]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                break
        k += 1
    inner = text[open_idx + 1:k]
    lines = inner.split(nl)
    try:
        start = next(n for n, l in enumerate(lines) if 'MainNavShell(' in l)
    except StopIteration:
        return
    head = lines[:start]
    chain = [l for l in lines[start:] if l.strip()]
    if not chain:
        return
    chain = [(l[2:] if l.startswith('      ') else l) for l in chain]
    new_inner = nl.join(head + [
        '      appScene(layout: layout, typeface: typeface)',
    ]) + nl + '    '
    method = ('  @ViewBuilder' + nl
              + '  private func appScene(layout: NavigationLayout, typeface: TypefaceChoice) -> some View {' + nl
              + nl.join('    ' + l for l in chain) + nl
              + '  }' + nl + nl)
    body_at = text.find('  var body: some Scene {')
    text = text[:open_idx + 1] + new_inner + text[k:]
    text = text[:body_at] + method + text[body_at:]
    write('Sources/PiliNative/PiliNativeApp.swift', text)
    print('  PiliNativeApp: scene chain extracted into appScene()')

if __name__ == '__main__':
    main()

