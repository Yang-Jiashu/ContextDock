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
            .tint(Color.dockControl)
            .overlay {
                if phase != .active {
                    ZStack {
                        Color.dockCanvas.ignoresSafeArea()
                        VStack(spacing: 12) {
                            DoriMark(side: 84)
                            Text("ContextDock").font(.title2.bold())
                        }
                    }
                }
            }
            .task(id: phase) {
                guard phase == .active else { return }
                while !Task.isCancelled {
                    await dock.refresh(automatic: true)
                    do { try await Task.sleep(nanoseconds: 5_000_000_000) }
                    catch { return }
                }
            }
        }
    }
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
    // Quiet polls keep controls tappable. An action that starts during a poll waits for
    // its response first, so an older snapshot cannot overwrite the action's result.
    private var polling: Task<Void, Never>?

    private func ready(_ service: DockClient) async -> Bool {
        await polling?.value
        return client === service && !Task.isCancelled
    }

    func clearReminders() {
        alerts.clear()
        reminders.removeAll()
    }

    func toggleReminder(_ item: ToDo) async {
        guard let client, !busy else { return }
        busy = true
        defer { busy = false }
        guard await ready(client), let state, state.phone.edit,
              state.todos.contains(where: { $0.id == item.id && !$0.done && $0.dueAt == item.dueAt }) else { return }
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
            if !Task.isCancelled { offline = true }
        }
    }

    func refresh(automatic: Bool = false) async {
        guard let service = client, !busy else { return }
        if let polling { await polling.value; return }
        if let state, let expiration = dockDate(state.phone.expiresAt), expiration <= .now {
            failure(DockError.expired)
            return
        }
        if automatic && state != nil {
            let task = Task { await sync(service) }
            polling = task
            await withTaskCancellationHandler {
                await task.value
            } onCancel: {
                task.cancel()
            }
            polling = nil
        } else {
            busy = true
            defer { busy = false }
            await sync(service)
        }
    }

    func perform(syncAfter: Bool = true, _ action: (DockClient) async throws -> Void) async {
        guard let service = client, !busy else { return }
        busy = true
        warning = nil
        defer { busy = false }
        guard await ready(service) else { return }
        do {
            try await action(service)
            if syncAfter { await sync(service) }
        } catch { failure(error) }
    }

    func disconnect() async {
        guard let service = client, !busy else { return }
        busy = true
        warning = nil
        defer { busy = false }
        guard await ready(service) else { return }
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
            .font(.footnote).foregroundStyle(Color.dockError)
            .padding().background(Color.dockCard)
        } else if dock.offline {
            Text("连接中断，正在重试。显示的是上次同步的内容。")
                .font(.footnote).foregroundStyle(Color.dockInk).padding()
                .frame(maxWidth: .infinity).background(Color.dockAmber)
        }
    }
}

private struct PairScreen: View {
    @EnvironmentObject private var dock: Companion
    @State private var address = ""
    @State private var clearing = false
    @State private var code = ""
    private enum Field: Hashable { case address, code }
    @FocusState private var focus: Field?

    private var validAddress: Bool {
        (try? DockOrigin(address.trimmingCharacters(in: .whitespaces))) != nil
    }
    private var validCode: Bool {
        let digits = code.replacingOccurrences(of: " ", with: "").utf8
        return digits.count == 10 && digits.allSatisfy { (48...57).contains($0) }
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 15) {
                        DoriHeader {
                            Text("ContextDock").font(.title2.bold())
                            Text("个人助理").font(.subheadline)
                                .foregroundStyle(Color.dockSecondary)
                        }
                        Text("让电脑和 iPhone 接入同一个 Tailscale 私网，再在电脑上运行这条命令。")
                            .font(.subheadline).foregroundStyle(Color.dockSecondary)
                        Text("contextdock personal --remote")
                            .font(.footnote.monospaced()).textSelection(.enabled)
                    }
                    .padding(.vertical, 8)
                }
                .dockRows()
                Section("电脑显示的 HTTPS 网址") {
                    TextField("https://mac.team.ts.net:8443", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .focused($focus, equals: .address)
                        .submitLabel(.next).onSubmit { focus = .code }
                        .accessibilityLabel("电脑上的 Tailscale HTTPS 网址")
                    if !address.isEmpty && !validAddress && focus != .address {
                        Text("请核对电脑显示的完整 HTTPS 地址，保留端口，去掉路径和参数。")
                            .font(.footnote).foregroundStyle(Color.dockError)
                    }
                    SecureField("10 位一次性配对码", text: $code)
                        .keyboardType(.numberPad).textContentType(.oneTimeCode)
                        .focused($focus, equals: .code)
                    if !code.isEmpty && !validCode && focus != .code {
                        Text("请输入 10 位数字。").font(.footnote).foregroundStyle(Color.dockError)
                    }
                }
                .dockRows()
                Section {
                    Button {
                        focus = nil
                        let entered = code
                        code = ""
                        Task { await dock.connect(address: address, code: entered) }
                    } label: {
                        HStack {
                            Spacer()
                            if dock.busy {
                                ProgressView().tint(Color.dockInk)
                                    .accessibilityLabel("正在连接电脑")
                            } else {
                                Text("配对这台手机").bold()
                            }
                            Spacer()
                        }
                    }
                    .buttonStyle(DockAction())
                    .listRowBackground(Color.dockCard)
                    .listRowInsets(EdgeInsets(top: 0, leading: 0, bottom: 0, trailing: 0))
                    .disabled(dock.busy || !validAddress || !validCode)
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
            .dockPage("连接电脑")
            .toolbar {
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("完成") { focus = nil }
                }
            }
        }
    }
}

extension View {
    func workspacePage(_ title: String) -> some View {
        modifier(WorkspacePage(title: title))
    }
}

private struct WorkspacePage: ViewModifier {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var disconnecting = false
    let title: String

    func body(content: Content) -> some View {
        content
            .dockPage(title)
            .safeAreaInset(edge: .top, spacing: 0) { Notice() }
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("断开") { disconnecting = true }
                        .tint(.white).disabled(dock.busy)
                }
                ToolbarItem(placement: .principal) {
                    VStack(spacing: 0) {
                        Text(verbatim: title).font(.headline)
                        if let state = dock.state, !typeSize.isAccessibilitySize {
                            Text(verbatim: state.isolated ? "个人空间" : state.project)
                                .font(.caption2).foregroundStyle(Color.white.opacity(0.82))
                        }
                    }
                    .lineLimit(1)
                    .foregroundStyle(.white)
                    .accessibilityElement(children: .combine)
                    .accessibilityAddTraits(.isHeader)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { Task { await dock.refresh() } } label: {
                        Group {
                            if dock.busy { ProgressView().tint(.white) }
                            else { Image(systemName: "arrow.clockwise") }
                        }
                        .frame(width: 32, height: 44)
                        .contentShape(Rectangle())
                    }
                    .tint(.white)
                    .accessibilityLabel(dock.busy ? "正在同步" : "刷新")
                    .disabled(dock.busy)
                }
            }
            .confirmationDialog(
                dock.state?.phone.edit == true
                    ? "断开会请求撤销本次预约，并清除这台 iPhone 上当前空间的待办提醒。之后需重新配对。"
                    : "断开后需重新配对。以前设置的本机待办提醒将保留。",
                isPresented: $disconnecting, titleVisibility: .visible
            ) {
                Button("断开这台手机", role: .destructive) { Task { await dock.disconnect() } }
            }
    }
}

private struct Workspace: View {
    @EnvironmentObject private var dock: Companion
    @State private var area: Area = .today
    @State private var chatPath: [ChatRoute] = []

    var body: some View {
        Group {
            if let state = dock.state {
                TabView(selection: Binding(
                    get: { state.phone.edit || area == .access ? area : .chats },
                    set: { area = $0 }
                )) {
                    if state.phone.edit {
                        Today(state: state, area: $area, chatPath: $chatPath)
                            .tabItem { Label("今天", systemImage: "sun.max") }
                            .tag(Area.today)
                    }
                    Chats(state: state, chatPath: $chatPath, area: $area)
                        .tabItem { Label("对话", systemImage: "bubble.left.and.bubble.right") }
                        .badge(state.threads.filter { $0.activity == .interrupted }.count)
                        .tag(Area.chats)
                    if state.phone.edit && state.plans != nil {
                        Plans(state: state, area: $area, chatPath: $chatPath)
                            .tabItem { Label("预约", systemImage: "calendar.badge.clock") }
                            .badge(state.scheduled.filter(\.waiting).count)
                            .tag(Area.plans)
                    }
                    if state.phone.edit {
                        Memories(state: state)
                            .tabItem { Label("记忆", systemImage: "bookmark") }
                            .tag(Area.memories)
                    }
                    Access(state: state)
                        .tabItem { Label("连接", systemImage: "network") }
                        .tag(Area.access)
                }
                .sensoryFeedback(.selection, trigger: area)
            } else {
                NavigationStack {
                    ZStack {
                        Color.dockCanvas.ignoresSafeArea()
                        if !dock.offline { ProgressView("读取个人空间…") }
                    }
                    .workspacePage("连接")
                }
            }
        }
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
                .dockRows()
                Section("在线执行器") {
                    if state.workers.isEmpty { Text("尚未连接执行器").foregroundStyle(Color.dockSecondary) }
                    ForEach(state.workers) { worker in
                        LabeledContent(worker.name, value: AgentLabel(engine: worker.engine).title)
                    }
                }
                .dockRows()
                Section("提醒与隐私") {
                    if state.phone.edit {
                        Text("本机铃铛只提醒已选待办，不推送任务结果。App 在前台每 5 秒刷新。其他设备完成或删除待办后，本机下次同步才会清除对应提醒。")
                    } else {
                        Text("只读连接无法同步待办，已安排的本机提醒仍会响起。使用可编辑连接同步后才能清理已完成或已删除的提醒。")
                    }
                    Text("所有配对设备共享当前空间。分享答复前请检查是否含私人信息。")
                    if !state.isolated {
                        Text("已选择共享项目。发给模型的问题、选中的记忆和模型答复都可能由项目成员读取。")
                    }
                }
                .dockRows()
            }
            .workspacePage("连接")
        }
    }
}
