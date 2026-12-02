import SwiftUI

struct CatalogGrid<Content: View>: View {
  var home = false
  /// Desired item width overriding the user's card width (posters use ~110 pt).
  var itemWidth: Double? = nil
  var gap = 12.0, rowSpacing: CGFloat = 22
  @ViewBuilder let content: () -> Content
  @AppStorage("grid.recommendWidth") private var homeWidth = 240.0
  @AppStorage("grid.cardWidth") private var defaultWidth = 240.0
  @Environment(\.dynamicTypeSize) private var textSize
  @State private var columns: Int?
  var body: some View {
    let limit = itemWidth ?? min(500, max(150, home ? homeWidth : defaultWidth))
    let large = textSize.isAccessibilitySize
    // Until measured, guess from the window so a new page lays its cells out once, not as one
    // column first and then again as two.
    let count = columns ?? InterfacePresentation.columns(
      width: Double(WindowCanvas.shared.size.width) - 2 * gap, gap: gap, desired: limit, accessible: large)
    LazyVGrid(
      columns: Array(
        repeating: GridItem(.flexible(minimum: 0), spacing: gap, alignment: .topLeading),
        count: max(1, count)), alignment: .leading, spacing: rowSpacing
    ) { content() }
    .frame(maxWidth: .infinity)
    .piliOnGeometryChange(for: Int.self) { proxy in
      let width = Double(proxy.size.width)
      return InterfacePresentation.columns(width:width,gap:gap,desired:limit,accessible:large)
    } action: {
      columns = $0
    }
  }
}
