import SwiftUI
import UIKit

extension Color {
    static let pine = Color(red: 16 / 255, green: 61 / 255, blue: 56 / 255)
    static let sun = Color(red: 1, green: 184 / 255, blue: 76 / 255)
    static let cream = Color(red: 251 / 255, green: 248 / 255, blue: 239 / 255)
    static let dockCanvas = Color(uiColor: UIColor { traits in
        if traits.userInterfaceStyle == .dark {
            return UIColor(red: 16 / 255, green: 30 / 255, blue: 28 / 255, alpha: 1)
        }
        return UIColor(red: 251 / 255, green: 248 / 255, blue: 239 / 255, alpha: 1)
    })
    static let accent = Color(uiColor: UIColor { traits in
        if traits.userInterfaceStyle == .dark {
            return UIColor(red: 122 / 255, green: 219 / 255, blue: 192 / 255, alpha: 1)
        }
        if traits.accessibilityContrast == .high {
            return UIColor(red: 16 / 255, green: 61 / 255, blue: 56 / 255, alpha: 1)
        }
        return UIColor(red: 22 / 255, green: 132 / 255, blue: 110 / 255, alpha: 1)
    })
}

struct DoriMark: View {
    let side: CGFloat

    var body: some View {
        Image("Dori")
            .resizable().scaledToFit()
            .frame(width: side, height: side)
            .accessibilityHidden(true)
    }
}

struct DoriHeader<Content: View>: View {
    @Environment(\.dynamicTypeSize) private var typeSize
    let content: Content

    init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
            : AnyLayout(HStackLayout(alignment: .center, spacing: 16))
        layout {
            DoriMark(side: 68)
            VStack(alignment: .leading, spacing: 5) { content }
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .foregroundStyle(Color.cream)
        .accessibilityElement(children: .combine)
    }
}
