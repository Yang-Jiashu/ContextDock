import SwiftUI

struct Chats: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @Binding var threadID: Int?
    @Binding var area: Area
    @State private var delayed = false
    @State private var runAt = Date.now.addingTimeInterval(900)
    @State private var chosen = Set<Int>()
    @State private var agent = ""
    @State private var stepID: Int?

    private var step: StepLink? { state.availableSteps.first { $0.item == stepID } }
    @State private var input = ""
    @State private var approval: Approval?

    private var expiry: Date? { dockDate(state.phone.expiresAt) }
    private var plannedTime: Date? {
        delayed ? Calendar.current.dateInterval(of: .minute, for: runAt)?.start : nil
    }
    private var validTime: Bool {
        guard delayed else { return true }
        guard let expiry, let plannedTime, state.plans != nil else { return false }
        return Plan.eligible(plannedTime, expiry: expiry)
    }

    private var current: Conversation? { state.threads.first { $0.id == threadID } }
    private var text: String { input.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var canRequest: Bool {
        guard validTime, !dock.busy, state.phone.edit, !text.isEmpty, text.unicodeScalars.count <= 2000,
              state.workers.contains(where: { $0.name == agent }) else { return false }
        if threadID != nil && current == nil { return false }
        if stepID != nil && step == nil { return false }
        return current?.turns.contains(where: \.pending) != true
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Picker("会话", selection: $threadID) {
                        Text("新对话").tag(nil as Int?)
                        ForEach(state.threads) { thread in
                            Text(verbatim: thread.title).tag(Optional(thread.id))
                        }
                    }
                    .onChange(of: threadID) { _, _ in
                        chosen.removeAll()
                        stepID = nil
                    }
                }
                .dockRows()
                if let thread = current {
                    ForEach(thread.turns) { turn in
                        Section {
                            Text(verbatim: turn.text)
                                .font(.body.weight(.medium))
                                .textSelection(.enabled)
                            answer(turn)
                        }
                        .dockRows()
                    }
                } else if threadID != nil {
                    Text("当前会话不在最新列表，换一个会话再试。")
                } else {
                    Text("选择在线的执行器，或从已有会话继续。每轮都可以更换执行器。")
                        .foregroundStyle(Color.dockSecondary)
                }
                if state.phone.edit { composer }
            }
            .workspacePage("对话")
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
            .onAppear { selectAgent() }
            .onChange(of: state.workers.map(\.name)) { _, _ in selectAgent() }
            .onChange(of: state.memories.map(\.id)) { _, ids in chosen.formIntersection(ids) }
            .sheet(item: $approval) { item in
                ReviewSheet(item: item, isolated: state.isolated) { outcome in
                    input = ""
                    chosen.removeAll()
                    delayed = false
                    stepID = nil
                    approval = nil
                    switch outcome {
                    case .sent(let receipt): threadID = receipt.threadId
                    case .scheduled: area = .plans
                    }
                }
            }
        }
    }

    private func selectAgent() {
        if !state.workers.contains(where: { $0.name == agent }) {
            // A worker going offline should never silently retarget an existing draft.
            agent = text.isEmpty && chosen.isEmpty ? (state.workers.first?.name ?? "") : ""
        }
    }

    private func preview() {
        guard canRequest else { return }
        let time = plannedTime
        let message = Message(text: text, agent: agent, thread: threadID, memories: chosen.sorted(), step: step)
        Task {
            await dock.perform(syncAfter: false) { service in
                let review = try await service.review(message, runAt: time)
                guard state.workers.contains(where: { $0.name == review.preview.agent && $0.engine == review.preview.engine }) else {
                    throw DockError.conflict
                }
                guard validTime, step == message.step, time == plannedTime, text == message.text, agent == message.agent, threadID == message.thread,
                      chosen.sorted() == message.memories else { return }
                approval = review
            }
        }
    }

    @ViewBuilder private var composer: some View {
        Section {
            if state.workers.isEmpty {
                Text("暂时没有在线执行器。在电脑上用 --worker 启动内置执行器，或用 --adapter 连接自己的程序。")
                    .foregroundStyle(Color.dockSecondary)
            } else {
                Picker("交给", selection: $agent) {
                    if agent.isEmpty { Text("请选择执行器").tag("") }
                    ForEach(state.workers) { worker in
                        Text(verbatim: AgentLabel(engine: worker.engine).display(worker.name)).tag(worker.name)
                    }
                }
                if !state.availableSteps.isEmpty || stepID != nil {
                    Picker("关联目标步骤", selection: $stepID) {
                        Text("不关联").tag(nil as Int?)
                        if stepID != nil && step == nil {
                            Text("步骤已不可用").tag(stepID)
                        }
                        ForEach(state.availableSteps, id: \.item) { link in
                            Text(verbatim: link.title).tag(Optional(link.item))
                        }
                    }
                    if stepID != nil {
                        Text(step == nil ? "步骤已完成、正在执行或已移除，请改选。" :
                            "关联用于跟踪进度。请在消息里写明任务，收到答复后手动勾选完成。")
                            .font(.footnote).foregroundStyle(Color.dockSecondary)
                    }
                }
                if !state.memories.isEmpty {
                    DisclosureGroup("附上记忆（\(chosen.count)）") {
                        ForEach(state.memories) { memory in
                            Toggle(isOn: Binding(
                                get: { chosen.contains(memory.id) },
                                set: { include in
                                    if include { chosen.insert(memory.id) } else { chosen.remove(memory.id) }
                                }
                            )) {
                                Text(verbatim: memory.body)
                            }
                            .tint(Color.dockAmber)
                            .disabled(chosen.count >= 20 && !chosen.contains(memory.id))
                        }
                    }
                }
                TextField("想问点什么？", text: $input, axis: .vertical).lineLimit(2...8)
                if text.unicodeScalars.count > 2000 {
                    Text("每条消息最多 2,000 字。").font(.footnote).foregroundStyle(Color.dockError)
                }
                if state.plans != nil, let expiry { scheduleControls(expiry) }
                Button(delayed ? "预览预约内容" : "预览发送内容", systemImage: "doc.text.magnifyingglass") { preview() }
                    .buttonStyle(DockAction())
                    .disabled(!canRequest)
            }
        }
        .dockRows()
    }

    @ViewBuilder private func scheduleControls(_ expiry: Date) -> some View {
        let now = Date.now
        let end = Plan.latest(expiry: expiry, now: now)
        Toggle("定时发送", isOn: $delayed)
            .tint(Color.dockAmber)
            .onChange(of: delayed) { _, enabled in
                if enabled { runAt = min(Date.now.addingTimeInterval(900), end) }
            }
        if delayed {
            if end > now {
                DatePicker("本地时间", selection: $runAt, in: now...end, displayedComponents: [.date, .hourAndMinute])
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
                Text(verbatim: "\(turn.agent) · #\(turn.id)").font(.caption.bold()).foregroundStyle(Color.dockText)
                Spacer()
                if let result = turn.answer {
                    ShareLink(item: result) { Image(systemName: "square.and.arrow.up") }
                        .accessibilityLabel("分享这条答复").buttonStyle(.borderless)
                }
            }
            if let result = turn.answer {
                Text(verbatim: result).textSelection(.enabled)
            } else {
                Text(turn.pending ? "等待执行器答复…" : "未收到答复，请检查电脑端记录。")
                    .foregroundStyle(Color.dockSecondary)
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
                    if label.external {
                        Text("将交给电脑上配置的程序。它以电脑用户的权限运行，可能将下方内容发送给外部服务。")
                            .font(.footnote).foregroundStyle(Color.dockSecondary)
                    }
                    Text(verbatim: item.preview.title).font(.headline)
                    Text(verbatim: item.preview.body).textSelection(.enabled)
                }
                .dockRows()
                Section {
                    Text(isolated ? "本次请求和答复将保存在个人空间，配对设备都可查看。" :
                            "本次请求、附带的记忆和答复将进入项目共享记录，项目成员可查看。")
                    Text("模型调用可能计费。请先核对完整内容。")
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
                    .disabled(dock.busy)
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
