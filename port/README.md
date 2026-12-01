# 轻哩 LiLite · iOS 16.4 移植（自动跟随上游）

把 [liuliuya2333/LiLite](https://github.com/liuliuya2333/LiLite)（官方要求 iOS 17+）移植到 **iOS 16.4** 可编译、可运行，并用 GitHub Actions 自动跟随上游：

- **自动同步上游**：每次运行都 `git clone` 上游 HEAD，再套用移植脚本，上游发新版自动带上（每天 04:00 UTC + 手动触发）；
- **自动构建未签名 IPA**：macOS runner 上跑上游自己的 `build.sh --release`（含 ffmpeg/mpv/libass/Firebase 全量构建），产物挂在 `v<版本>-b<构建号>` Release；
- **自动产出可打开的已移植源码**：推送到本仓库 `ios16` 分支；
- **应用内「检查更新」指向本仓库**：`ReleaseUpdates` 的 API 与页面地址改为 `YoYulyvW/lilite`，并按构建号比较，同一上游版本的新构建也能提示。

## 目录

| 路径 | 作用 |
|---|---|
| `.github/workflows/ios16.yml` | 同步上游 → 移植 → 构建 → 发布 → 推 `ios16` 分支 |
| `port/scripts/port_ios16.py` | 移植转换器（幂等、确定性；上游更新后重跑即可） |
| `port/scripts/iOS16Compat.swift` | 兼容层，构建时写入 `Sources/PiliNative/Compat/IOS16Compat.swift` |
| `ios16` 分支 | 每次构建成功后自动更新的「已移植源码」快照 |

## 移植内容（实测统计）

| 上游写法（iOS 17/18） | 移植后（iOS 16.4） |
|---|---|
| `IPHONEOS_DEPLOYMENT_TARGET = 17.0` | `16.4` |
| `Package.swift` `.iOS("17.0")`、Wire/ArchiveKit/MediaKit `.iOS(.v17)` | `16.4` / `.v16` |
| MediaKit 交叉编译三元组 `arm64-apple-ios17.0` | `arm64-apple-ios16.4`（ffmpeg / dav1d / libass / mpv / libplacebo） |
| `@Observable`（14 个类）+ `@ObservationIgnored` | `ObservableObject` + `@Published`（`import Combine`） |
| `@State` 持有可观察对象 | `@StateObject` |
| `@Bindable` | `PiliBindable` |
| `.onChange(of:) { old, new in }`（约 219 处） | `.piliOnChange(of:)`（内部记录上一次值） |
| `ContentUnavailableView`（74 处） | 同名兼容视图（同 initializer 形状 + `search`） |
| `UnevenRoundedRectangle`（9 处） | 同名自绘 Shape（四角独立圆角） |
| `.snappy` / `.bouncy` / `.smooth`（约 92 处） | `.piliSnappy` / `.piliBouncy` / `.piliSmooth`（等价曲线） |
| `.symbolEffect(...)`、`.contentTransition(.symbolEffect/.numericText)` | 移除（纯装饰） |
| `.scrollTargetLayout/scrollTargetBehavior/scrollPosition/defaultScrollAnchor` | `.pili*` 无操作（iOS 16 无 SwiftUI 分页吸附） |
| `containerRelativeFrame` / `safeAreaPadding` / `scrollClipDisabled` | `.pili*` 近似实现 |
| `onGeometryChange`（iOS 18，22 处） | `.piliOnGeometryChange`（GeometryReader + PreferenceKey） |
| `keyframeAnimator`（2 处） | `.piliPop` / `.piliPopUp`（弹簧缩放） |
| `.sensoryFeedback` | `.piliSensoryFeedback`（UIKit 触感发生器） |
| `MainActor.assumeIsolated`（17 处） | `piliAssumeMain` |
| `ProxyConfiguration` / `NWParameters.PrivacyContext`（HTTP/1.1 客户端） | `PiliProxyConfig`；iOS 16 上该客户端直连（URLSession 代理不受影响） |

## 已知取舍（iOS 16.4）

- **没有分页吸附**：首页频道、`RetainedDeck` 等横向/纵向分页容器仍可滚动，但不会自动停在整页；
- **HTTP/1.1 私有客户端不走代理**（`ProxyConfiguration` 为 iOS 17 API），其余网络请求照常走设置里的代理；
- **@Observable → ObservableObject 带来更粗的刷新粒度**：部分列表从「按属性刷新」变成「整对象刷新」，滚动时可能略多一点重绘；
- **装饰性动画**（符号效果、数字滚动过渡）在 16 上直接不播；
- Liquid Glass、`safeAreaBar`、`tabBarMinimizeBehavior` 等 iOS 26 API 上游本来就有 `#available` 回退，未改动。

## 安装

```bash
gh release download -R YoYulyvW/lilite -p '*.ipa'   # 取最新 v<版本>-b<构建号>
```

未签名 IPA，用 AltStore / SideStore / Sideloadly 重签名安装；TrollStore 支持的系统可直接安装。

## 维护

- 上游改动导致脚本失配时，workflow 会失败并自动开 issue；按报错补 `port/scripts/port_ios16.py` 的替换点即可（脚本对关键替换点「找不到就报错退出」，不会静默产出坏包）。
- 本仓库是对 PolyForm Noncommercial 许可上游的衍生修改，仅用于个人自用构建。
