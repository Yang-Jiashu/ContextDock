import SwiftUI

enum ChatRoute: Hashable {
    case new, thread(Int)

    var threadID: Int? {
        if case .thread(let id) = self { return id }
        return nil
    }
}

private struct ChatDraft {
    var input = ""
    var worker: Snapshot.Worker?
    var delayed = false
    var runAt = Date.now.addingTimeInterval(900)
    var chosen = Set<Int>()
    var stepID: Int?
}

struct ConversationRow: View {
    let thread: Conversation

    private var tint: Color {
        switch thread.activity {
        case .interrupted: return .dockError
        case .waiting: return .dockSecondary
        case .ready: return .dockSage
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            if let latest = thread.turns.last {
                Text(verbatim: "\(latest.agent) · \(latest.progress)")
                    .font(.subheadline.weight(.semibold)).foregroundStyle(tint)
            }
            Text(verbatim: thread.title).font(.headline).foregroundStyle(Color.dockText).lineLimit(2)
            if let last = thread.turns.last, let snippet = last.answer ?? (thread.turns.count > 1 ? last.text : nil) {
                Text(verbatim: snippet).lineLimit(2).font(.subheadline).foregroundStyle(Color.dockSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
    }
}

struct Chats: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @Binding var chatPath: [ChatRoute]
    @Binding var area: Area
    // Drafts stay in this paired workspace and never move to another thread.
    @State private var drafts: [ChatRoute: ChatDraft] = [:]

    var body: some View {
        NavigationStack(path: $chatPath) {
            List {
                if state.phone.edit {
                    Button("新对话", systemImage: "square.and.pencil") { chatPath = [.new] }
                        .buttonStyle(DockAction())
                        .listRowBackground(Color.dockCard)
                }
                if state.threads.isEmpty {
                    ContentUnavailableView("暂无对话", systemImage: "bubble.left.and.bubble.right",
                        description: Text(state.phone.edit ? "从一个问题开始。还可以请不同的助手接着做。" : "只读连接仅显示近期对话。"))
                }
                ForEach(Conversation.Activity.allCases, id: \.self) { activity in
                    let conversations = state.threads.filter { $0.activity == activity }
                    if !conversations.isEmpty {
                        Section("\(activity.rawValue) · \(conversations.count)") {
                            ForEach(conversations) { thread in
                                NavigationLink(value: ChatRoute.thread(thread.id)) {
                                    ConversationRow(thread: thread)
                                }
                            }
                        }
                        .dockRows()
                    }
                }
            }
            .workspacePage("对话")
            .refreshable { await dock.refresh() }
            .navigationDestination(for: ChatRoute.self) { route in
                ChatDetail(initial: state, route: route, chatPath: $chatPath, area: $area,
                           draft: Binding(get: { drafts[route] ?? ChatDraft() },
                                          set: { drafts[route] = $0 }))
            }
        }
    }
}

private struct ChatDetail: View {
    @EnvironmentObject private var dock: Companion
    let initial: Snapshot
    private var state: Snapshot { dock.state ?? initial }
    let route: ChatRoute
    @Binding var chatPath: [ChatRoute]
    @Binding var area: Area
    @Binding var draft: ChatDraft
    @State private var approval: Approval?
    private var threadID: Int? { route.threadID }
    private var step: StepLink? { state.availableSteps.first { $0.item == draft.stepID } }
    private var expiry: Date? { dockDate(state.phone.expiresAt) }
    private var plannedTime: Date? {
        draft.delayed ? Calendar.current.dateInterval(of: .minute, for: draft.runAt)?.start : nil
    }
    private var validTime: Bool {
        guard draft.delayed else { return true }
        guard let expiry, let plannedTime, state.plans != nil else { return false }
        return Plan.eligible(plannedTime, expiry: expiry)
    }

    private var current: Conversation? { state.threads.first { $0.id == threadID } }
    private var text: String { draft.input.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var canRequest: Bool {
        guard validTime, !dock.busy, state.phone.edit, !text.isEmpty, text.unicodeScalars.count <= 2000,
              let worker = draft.worker, state.workers.contains(worker) else { return false }
        if threadID != nil && current == nil { return false }
        if draft.stepID != nil && step == nil { return false }
        return current?.turns.contains(where: \.pending) != true
    }

    var body: some View {
        List {
            if let thread = current, let latest = thread.turns.last {
                if thread.turns.count > 1 {
                    Section {
                        DisclosureGroup("更早的对话（\(thread.turns.count - 1)）") {
                            ForEach(thread.turns.dropLast()) { turn in
                                Text(verbatim: turn.text).font(.body.weight(.medium)).textSelection(.enabled)
                                answer(turn)
                            }
                        }
                    }
                    .dockRows()
                }
                Section {
                    Text(verbatim: latest.text).font(.body.weight(.medium)).textSelection(.enabled)
                    answer(latest)
                    if thread.activity == .interrupted, state.phone.edit, text.isEmpty {
                        Button("用原问题重新起草", systemImage: "arrow.counterclockwise") {
                            draft.input = latest.text
                        }
                        .accessibilityHint("仅填入正文，请核对记忆和发送时间")
                    }
                }
                .dockRows()
            } else if threadID != nil {
                if dock.busy { ProgressView("正在读取对话…") }
                else { Text("这段对话已不在最近记录中，请返回查看其他对话。") }
            }
            if state.phone.edit && (threadID == nil || current != nil) { composer }
        }
        .dockPage(threadID == nil ? "新对话" : "对话")
        .safeAreaInset(edge: .top, spacing: 0) { Notice() }
        .scrollDismissesKeyboard(.interactively)
        .refreshable { await dock.refresh() }
        .onAppear {
            selectAgent()
            draft.chosen.formIntersection(state.memories.map(\.id))
        }
        .onChange(of: state.workers) { _, _ in selectAgent() }
        .onChange(of: state.memories.map(\.id)) { _, ids in draft.chosen.formIntersection(ids) }
        .sheet(item: $approval) { item in
            ReviewSheet(item: item, isolated: state.isolated) { outcome in
                draft = ChatDraft(worker: state.workers.first { $0.matches(item.preview) })
                approval = nil
                switch outcome {
                case .sent(let receipt): chatPath = [.thread(receipt.threadId)]
                case .scheduled: area = .plans
                }
            }
        }
    }

    private func selectAgent() {
        if let worker = draft.worker {
            // A name may be reused for a different provider, including mid-draft.
            if !state.workers.contains(worker) { draft.worker = nil }
        } else if text.isEmpty && draft.chosen.isEmpty {
            if let last = current?.turns.last?.agent {
                draft.worker = state.workers.first { $0.name == last }
            } else {
                draft.worker = state.workers.first
            }
        }
    }

    private func preview() {
        guard canRequest, let worker = draft.worker else { return }
        let time = plannedTime
        let message = Message(text: text, agent: worker.name, thread: threadID, memories: draft.chosen.sorted(), step: step)
        Task {
            await dock.perform(syncAfter: false) { service in
                let review = try await service.review(message, runAt: time)
                guard state.workers.contains(worker), worker.matches(review.preview) else {
                    throw DockError.conflict
                }
                guard chatPath.last == route, area == .chats, validTime,
                      step == message.step, time == plannedTime, text == message.text,
                      draft.worker == worker, threadID == message.thread,
                      draft.chosen.sorted() == message.memories else { return }
                approval = review
            }
        }
    }

    @ViewBuilder private var composer: some View {
        Section {
            if current?.activity == .waiting {
                Label("收到答复后可以继续提问。", systemImage: "clock")
                    .font(.footnote).foregroundStyle(Color.dockSecondary)
            } else if state.workers.isEmpty {
                TextField("先写下想做的事", text: $draft.input, axis: .vertical).lineLimit(2...8)
                Text("请在电脑上启动助手。连接后可以预览发送。")
                    .font(.footnote).foregroundStyle(Color.dockSecondary)
            } else {
                TextField(threadID == nil ? "想让我帮你做什么？" : "继续这段对话…", text: $draft.input, axis: .vertical)
                    .lineLimit(2...8)
                Picker("交给", selection: $draft.worker) {
                    if draft.worker == nil { Text("请选择助手").tag(nil as Snapshot.Worker?) }
                    ForEach(state.workers) { worker in
                        Text(verbatim: worker.label).tag(Optional(worker))
                    }
                }
                if let worker = draft.worker, let model = worker.model, model != worker.name {
                    Text(verbatim: model).font(.footnote).foregroundStyle(Color.dockSecondary)
                }
                if !state.availableSteps.isEmpty || draft.stepID != nil {
                    Picker("关联目标步骤", selection: $draft.stepID) {
                        Text("不关联").tag(nil as Int?)
                        if draft.stepID != nil && step == nil {
                            Text("步骤已不可用").tag(draft.stepID)
                        }
                        ForEach(state.availableSteps, id: \.item) { link in
                            Text(verbatim: link.title).tag(Optional(link.item))
                        }
                    }
                    if draft.stepID != nil {
                        Text(step == nil ? "步骤已完成、正在执行或已移除，请改选。" :
                            "关联用于跟踪进度。请在消息里写明任务，收到答复后手动勾选完成。")
                            .font(.footnote).foregroundStyle(Color.dockSecondary)
                    }
                }
                if !state.memories.isEmpty {
                    DisclosureGroup("附上记忆（\(draft.chosen.count)）") {
                        ForEach(state.memories) { memory in
                            Toggle(isOn: Binding(
                                get: { draft.chosen.contains(memory.id) },
                                set: { include in
                                    if include { draft.chosen.insert(memory.id) } else { draft.chosen.remove(memory.id) }
                                }
                            )) {
                                Text(verbatim: memory.body)
                            }
                            .tint(Color.dockAmber)
                            .disabled(draft.chosen.count >= 20 && !draft.chosen.contains(memory.id))
                        }
                    }
                }
                if text.unicodeScalars.count > 2000 {
                    Text("每条消息最多 2,000 字。").font(.footnote).foregroundStyle(Color.dockError)
                }
                if state.plans != nil, let expiry { scheduleControls(expiry) }
                Button(draft.delayed ? "预览预约内容" : "预览发送内容", systemImage: "doc.text.magnifyingglass") { preview() }
                    .buttonStyle(DockAction())
                    .disabled(!canRequest)
            }
        }
        .dockRows()
    }

    @ViewBuilder private func scheduleControls(_ expiry: Date) -> some View {
        let now = Date.now
        let end = Plan.latest(expiry: expiry, now: now)
        Toggle("定时发送", isOn: $draft.delayed)
            .tint(Color.dockAmber)
            .onChange(of: draft.delayed) { _, enabled in
                if enabled { draft.runAt = min(Date.now.addingTimeInterval(900), end) }
            }
        if draft.delayed {
            if end > now {
                DatePicker("本地时间", selection: $draft.runAt, in: now...end, displayedComponents: [.date, .hourAndMinute])
            }
            Text("最晚可选 \(end.formatted(date: .abbreviated, time: .shortened))。保持电脑在线，断开配对会撤销预约。")
                .font(.footnote).foregroundStyle(Color.dockSecondary)
            if !validTime {
                Text("请选会话到期前的未来时间。").font(.footnote).foregroundStyle(Color.dockError)
            }
        }
    }

    @ViewBuilder private func answer(_ turn: Conversation.Turn) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(verbatim: turn.agent).font(.caption.bold()).foregroundStyle(Color.dockText)
                Spacer()
                if let result = turn.answer {
                    ShareLink(item: result) { Image(systemName: "square.and.arrow.up") }
                        .accessibilityLabel("分享这条答复").buttonStyle(.borderless)
                }
            }
            if let result = turn.answer {
                Text(verbatim: result).textSelection(.enabled)
            } else {
                Text(turn.pending ? turn.progress : "未收到答复，请先核对电脑上的执行记录。")
                    .foregroundStyle(turn.pending ? Color.dockSecondary : Color.dockError)
            }
        }
    }
}

private enum Outcome { case sent(Receipt), scheduled }

private struct ReviewSheet: View {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    let item: Approval
    let isolated: Bool
    let accepted: (Outcome) -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    if let step = item.message.step {
                        Label("关联目标步骤", systemImage: "target").font(.headline)
                        Text(verbatim: step.title)
                        Divider()
                    }
                    if let time = item.runAt {
                        Label("定时发送", systemImage: "calendar.badge.clock").font(.headline)
                        Text(time.formatted(date: .complete, time: .shortened)).bold()
                        Text(verbatim: TimeZone.current.identifier).font(.footnote)
                        Text("到时电脑会重新核对内容。强制退出 App 不会取消预约，重新配对也无法管理原预约。需要取消时请先在“预约”里操作。")
                            .font(.footnote).foregroundStyle(Color.dockSecondary)
                    }
                    let label = AgentLabel(engine: item.preview.engine)
                    Text(verbatim: label.display(item.preview.agent, model: item.preview.model))
                    Text(verbatim: label.disclosure).font(.footnote).foregroundStyle(Color.dockSecondary)
                    Text(verbatim: item.preview.title).font(.headline)
                    Text(verbatim: item.preview.body).textSelection(.enabled)
                }
                .dockRows()
                Section {
                    Text(isolated ? "本次请求和答复将保存在个人空间，配对设备都可查看。" :
                            "本次请求、附带的记忆和答复将进入项目共享记录，项目成员可查看。")
                    let current = dock.state?.workers.contains(where: { $0.matches(item.preview) }) == true
                    if !current {
                        Text("助手或模型已变化，请返回重新选择并预览。").foregroundStyle(Color.dockError)
                    }
                    Notice()
                    Button(item.runAt == nil ? "确认并发送" : "确认预约", systemImage: "paperplane.fill") {
                        Task {
                            await dock.perform { service in
                                if item.runAt != nil {
                                    _ = try await service.schedule(item)
                                    accepted(.scheduled)
                                } else {
                                    let receipt = try await service.send(item)
                                    accepted(.sent(receipt))
                                }
                            }
                        }
                    }
                    .buttonStyle(DockAction())
                    .disabled(dock.busy || !current)
                }
                .dockRows()
            }
            .dockPage(item.runAt == nil ? "确认发送" : "确认预约")
            .overlay {
                if phase != .active { Color.dockCanvas.ignoresSafeArea() }
            }
            .interactiveDismissDisabled(dock.busy)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("取消") { dismiss() }.tint(.white).disabled(dock.busy)
                }
            }
        }
    }
}
