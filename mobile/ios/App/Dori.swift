import SwiftUI
import UIKit

extension Color {
    // Amber is a fill on light surfaces. Ink keeps text and controls legible on it.
    static let dockAmber = swatch(0xFFAD70)
    static let dockInk = swatch(0x0D141B)
    static let dockText = swatch(0x0D141B, dark: 0xF6F6F7)
    static let dockSecondary = swatch(0x60636B, dark: 0xBABCC4)
    static let dockCanvas = swatch(0xF7F6F1, dark: 0x121412)
    static let dockCard = swatch(0xFFFEFB, dark: 0x20231F)
    static let dockRule = swatch(0xE6E4DA, dark: 0x3E433D)
    static let dockControl = swatch(0x0D141B, dark: 0xFFAD70)
    static let dockSage = swatch(0x37694D, dark: 0xAED6B9)
    static let dockError = swatch(0xB32730, dark: 0xFF9095)

    private static func swatch(_ light: UInt32, dark: UInt32? = nil) -> Color {
        Color(uiColor: UIColor { traits in
            let rgb = traits.userInterfaceStyle == .dark ? (dark ?? light) : light
            return UIColor(red: CGFloat((rgb >> 16) & 255) / 255,
                           green: CGFloat((rgb >> 8) & 255) / 255,
                           blue: CGFloat(rgb & 255) / 255, alpha: 1)
        })
    }
}

struct DockAction: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .labelStyle(.titleOnly)
            .font(.body.weight(.semibold))
            .foregroundStyle(enabled ? Color.dockInk : Color.dockSecondary)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 46)
            .background(enabled ? Color.dockAmber : Color.dockCanvas,
                        in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .opacity(configuration.isPressed ? 0.84 : 1)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.97 : 1)
            .animation(reduceMotion ? nil : (configuration.isPressed
                ? .easeOut(duration: 0.075) : .spring(duration: 0.25, bounce: 0.3)),
                value: configuration.isPressed)
            .contentShape(Rectangle())
    }
}

extension View {
    func dockPage(_ title: String) -> some View {
        self.scrollContentBackground(.hidden)
            .background(Color.dockCanvas)
            .foregroundStyle(Color.dockText)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(Color.dockInk, for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbarColorScheme(.dark, for: .navigationBar)
    }

    func dockRows() -> some View {
        self.listRowBackground(Color.dockCard)
            .listRowSeparatorTint(Color.dockRule)
    }
}

struct DockWordmark: View {
    @ScaledMetric(relativeTo: .title2) private var width: CGFloat = 143

    var body: some View {
        Image("Wordmark")
            .resizable().scaledToFit()
            .frame(maxWidth: width)
            .foregroundStyle(Color.dockText)
            .accessibilityLabel("ContextDock")
    }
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
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var arrived = false
    let content: Content

    init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
            : AnyLayout(HStackLayout(alignment: .center, spacing: 14))
        layout {
            DoriMark(side: 56)
                .rotationEffect(.degrees(arrived || reduceMotion ? 0 : -6), anchor: .bottom)
                .offset(y: arrived || reduceMotion ? 0 : 6)
                .onAppear {
                    withAnimation(reduceMotion ? nil : .spring(duration: 0.38, bounce: 0.38)) {
                        arrived = true
                    }
                }
            VStack(alignment: .leading, spacing: 4) { content }
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .foregroundStyle(Color.dockText)
        .accessibilityElement(children: .combine)
    }
}
