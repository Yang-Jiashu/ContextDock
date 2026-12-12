import SwiftUI
import UIKit

@main
@MainActor
struct ContextDockApp: App {
    @StateObject private var dock = Companion()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            Group {
                if dock.client == nil {
                    PairScreen()
                } else {
                    Workspace()
                }
            }
            .environmentObject(dock)
            .tint(Color.accent)
            .overlay {
                if phase != .active {
                    Color(uiColor: .systemBackground).ignoresSafeArea()
                    Label("ContextDock", systemImage: "square.3.layers.3d")
                        .font(.title2.bold()).foregroundStyle(Color.accent)
                }
            }
            .task(id: phase) {
                guard phase == .active else { return }
                while !Task.isCancelled {
                    await dock.refresh()
                    do { try await Task.sleep(nanoseconds: 5_000_000_000) }
                    catch { return }
                }
            }
        }
    }
}

extension Color {
    static let pine = Color(red: 0.08, green: 0.23, blue: 0.20)
    static let sun = Color(red: 1, green: 0.82, blue: 0.41)
    static let accent = Color(uiColor: UIColor { traits in
        if traits.userInterfaceStyle == .dark {
            return UIColor(red: 0.47, green: 0.86, blue: 0.71, alpha: 1)
        }
        return UIColor(red: 0.07, green: 0.38, blue: 0.29, alpha: 1)
    })
}

@MainActor
final class Companion: ObservableObject {
    @Published private(set) var client: DockClient?
    @Published private(set) var state: Snapshot?
    @Published private(set) var busy = false
    @Published var warning: String?
    @Published private(set) var offline = false
    @Published private(set) var reminders = Set<Int>()
    @Published var permissionDenied = false
    private let alerts = DeviceAlerts()

    func clearReminders() {
        alerts.clear()
        reminders.removeAll()
    }

    func toggleReminder(_ item: ToDo) async {
        guard let client, let state, !busy else { return }
        busy = true
        defer { busy = false }
        warning = nil
        if reminders.remove(item.id) != nil {
            alerts.cancel(item, origin: client.origin, state: state)
            return
        }
        do {
            try await alerts.schedule(item, origin: client.origin, state: state)
            reminders.insert(item.id)
        } catch DeviceAlerts.Failure.permission {
            permissionDenied = true
        } catch DeviceAlerts.Failure.full {
            warning = "本机最多同时安排 60 条提醒，请先取消一条。"
        } catch DeviceAlerts.Failure.past {
            warning = "待办已到期，请刷新。"
        } catch {
            warning = "iPhone 未能安排提醒，请检查系统通知设置。"
        }
    }

    func toggleDone(_ item: ToDo) async {
        await perform { service in
            try await service.toggle(item)
            if let state, !item.done {
                alerts.cancel(item, origin: service.origin, state: state)
                reminders.remove(item.id)
            }
        }
    }

    func connect(address: String, code: String) async {
        guard !busy, client == nil else { return }
        busy = true
        defer { busy = false }
        do {
            let service = try DockClient(address: address.trimmingCharacters(in: .whitespaces))
            try await service.pair(code.replacingOccurrences(of: " ", with: ""))
            client = service
            warning = nil
            await sync(service)
        } catch { failure(error) }
    }

    private func failure(_ error: Error) {
        if case DockError.expired = error {
            reminders.removeAll()
            client = nil
            state = nil
            offline = false
        }
        warning = (error as? DockError)?.errorDescription ?? DockError.malformed.errorDescription
    }

    private func sync(_ service: DockClient) async {
        do {
            if let update = try await service.fetch() {
                state = update
                reminders = await alerts.reconcile(service.origin, update)
            }
            offline = false
        } catch DockError.expired {
            failure(DockError.expired)
        } catch {
            offline = true
        }
    }

    func refresh() async {
        guard let service = client, !busy else { return }
        if let state, let expiration = dockDate(state.phone.expiresAt), expiration <= .now {
            failure(DockError.expired)
            return
        }
        busy = true
        defer { busy = false }
        await sync(service)
    }

    func perform(syncAfter: Bool = true, _ action: (DockClient) async throws -> Void) async {
        guard let service = client, !busy else { return }
        busy = true
        warning = nil
        defer { busy = false }
        do {
            try await action(service)
            if syncAfter { await sync(service) }
        } catch { failure(error) }
    }

    func disconnect() async {
        guard let service = client, !busy else { return }
        busy = true
        warning = nil
        do {
            try await service.disconnect()
        } catch {
            warning = "本机已退出，电脑可能仍会发送预约。要立即撤销，请在电脑上停止服务。"
        }
        if let state { await alerts.clearWorkspace(service.origin, state) }
        reminders.removeAll()
        client = nil
        state = nil
        offline = false
        busy = false
    }
}

struct Notice: View {
    @EnvironmentObject private var dock: Companion

    var body: some View {
        if let message = dock.warning {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: message)
                Spacer()
                Button { dock.warning = nil } label: { Image(systemName: "xmark.circle") }
                    .accessibilityLabel("关闭提示")
            }
            .font(.footnote).foregroundStyle(.red)
            .padding().background(Color.red.opacity(0.06))
        } else if dock.offline {
            Text("连接中断，正在重试。显示的是上次同步的内容。")
                .font(.footnote).foregroundStyle(.orange).padding()
        }
    }
}

private struct PairScreen: View {
    @EnvironmentObject private var dock: Companion
    @State private var address = ""
    @State private var clearing = false
    @State private var code = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 15) {
                        Label("ContextDock", systemImage: "square.3.layers.3d")
                            .foregroundStyle(Color.sun).font(.headline)
                        Text("把今天的安排带在身边").font(.title.bold())
                        Text("先让电脑和 iPhone 接入同一个 Tailscale 私网，再在电脑上启动个人助理。")
                            .font(.subheadline)
                        Text("contextdock personal --remote")
                            .font(.footnote.monospaced()).textSelection(.enabled)
                    }
                    .padding(.vertical, 12).foregroundStyle(.white)
                    .listRowBackground(Color.pine)
                }
                Section("电脑显示的 HTTPS 网址") {
                    TextField("https://mac.team.ts.net:8443", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("10 位一次性配对码", text: $code)
                        .keyboardType(.numberPad).textContentType(.oneTimeCode)
                }
                Section {
                    Button {
                        let entered = code
                        code = ""
                        Task { await dock.connect(address: address, code: entered) }
                    } label: {
                        HStack {
                            Spacer()
                            if dock.busy { ProgressView() } else { Text("配对这台手机").bold() }
                            Spacer()
                        }
                    }
                    .disabled(dock.busy || address.isEmpty || code.isEmpty)
                } footer: {
                    Text("只使用自己电脑上的地址。配对后可读写该空间。会话凭证仅保存在内存中，退出应用进程后需用新码配对。")
                }
                if dock.warning != nil { Notice() }
                Button("清除所有本机待办提醒", role: .destructive) { clearing = true }
                    .disabled(dock.busy)
                    .confirmationDialog("清除本机所有空间的待办提醒？", isPresented: $clearing,
                                        titleVisibility: .visible) {
                        Button("全部清除", role: .destructive) { dock.clearReminders() }
                    }
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle("连接电脑")
        }
    }
}

private struct Workspace: View {
    @EnvironmentObject private var dock: Companion
    @State private var disconnecting = false
    @State private var area: Area = .today
    @State private var threadID: Int?

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Image(systemName: "square.3.layers.3d").foregroundStyle(Color.accent)
                if let state = dock.state {
                    Text(verbatim: state.isolated ? "个人空间" : state.project)
                        .lineLimit(1).font(.headline)
                }
                Spacer()
                if dock.busy { ProgressView() }
                Button { Task { await dock.refresh() } } label: {
                    Image(systemName: "arrow.clockwise").frame(width: 44, height: 44)
                }.accessibilityLabel("刷新").disabled(dock.busy)
                Button("断开") { disconnecting = true }.disabled(dock.busy)
            }
            .padding(.horizontal)
            .alert("未获通知权限", isPresented: $dock.permissionDenied) {
                Button("打开设置") {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
                Button("取消", role: .cancel) {}
            } message: {
                Text("请在系统设置里允许 ContextDock 通知，再点一次铃铛。")
            }
            .confirmationDialog("断开会请求撤销本次预约，并清除这台 iPhone 上当前空间的待办提醒。之后需重新配对。", isPresented: $disconnecting, titleVisibility: .visible) {
                Button("断开这台手机", role: .destructive) { Task { await dock.disconnect() } }
            }
            Notice()
            if let state = dock.state {
                TabView(selection: $area) {
                    Today(state: state, area: $area, threadID: $threadID)
                        .tabItem { Label("今天", systemImage: "sun.max") }
                        .tag(Area.today)
                    Chats(state: state, threadID: $threadID, area: $area)
                        .tabItem { Label("对话", systemImage: "bubble.left.and.bubble.right") }
                        .tag(Area.chats)
                    if state.plans != nil {
                        Plans(state: state, area: $area, threadID: $threadID)
                            .tabItem { Label("预约", systemImage: "calendar.badge.clock") }
                            .badge(state.scheduled.filter(\.waiting).count)
                            .tag(Area.plans)
                    }
                    Memories(state: state)
                        .tabItem { Label("记忆", systemImage: "bookmark") }
                        .tag(Area.memories)
                    Access(state: state)
                        .tabItem { Label("连接", systemImage: "network") }
                        .tag(Area.access)
                }
            } else {
                Spacer()
                if !dock.offline { ProgressView("读取个人空间…") }
                Spacer()
            }
        }
    }
}

private struct Access: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot

    var body: some View {
        NavigationStack {
            List {
                Section("电脑") {
                    Text(verbatim: dock.client?.origin.value ?? "").font(.callout.monospaced())
                    if let expiry = dockDate(state.phone.expiresAt) {
                        LabeledContent("会话到期", value: expiry.formatted(date: .abbreviated, time: .shortened))
                    }
                    Text(state.phone.edit ? "允许编辑" : "只读")
                }
                Section("在线执行器") {
                    if state.workers.isEmpty { Text("尚未连接模型").foregroundStyle(.secondary) }
                    ForEach(state.workers) { worker in
                        LabeledContent(worker.name, value: worker.engine)
                    }
                }
                Section("提醒与隐私") {
                    Text("本机铃铛只提醒已选待办，不推送任务结果。App 在前台每 5 秒刷新。其他设备完成或删除待办后，本机下次同步才会清除对应提醒。")
                    Text("所有配对设备共享当前空间。分享答复前请检查是否含私人信息。")
                    if !state.isolated {
                        Text("已选择共享项目。发给模型的问题、选中的记忆和模型答复都可能由项目成员读取。")
                    }
                }
            }
            .navigationTitle("连接")
        }
    }
}
