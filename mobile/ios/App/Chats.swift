import SwiftUI

struct Chats: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @State private var threadID: Int?
    @State private var chosen = Set<Int>()
    @State private var agent = ""
    @State private var input = ""
    @State private var approval: Approval?

    private var current: Conversation? { state.threads.first { $0.id == threadID } }
    private var text: String { input.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var canRequest: Bool {
        guard !dock.busy, state.phone.edit, !text.isEmpty, text.unicodeScalars.count <= 2000,
              state.workers.contains(where: { $0.name == agent }) else { return false }
        if threadID != nil && current == nil { return false }
        return current?.turns.last?.pending != true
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
                    .onChange(of: threadID) { _, _ in chosen.removeAll() }
                }
                if let thread = current {
                    ForEach(thread.turns) { turn in
                        Section {
                            Text(verbatim: turn.text)
                                .font(.body.weight(.medium))
                                .textSelection(.enabled)
                            answer(turn)
                        }
                    }
                } else if threadID != nil {
                    Text("当前会话不在最新列表，换一个会话再试。")
                } else {
                    Text("选择在线的执行器，或从已有会话继续。每轮都可以更换模型。")
                        .foregroundStyle(.secondary)
                }
                if state.phone.edit { composer }
            }
            .navigationTitle("对话")
            .navigationBarTitleDisplayMode(.inline)
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
            .onAppear { selectAgent() }
            .onChange(of: state.workers.map(\.name)) { _, _ in selectAgent() }
            .onChange(of: state.memories.map(\.id)) { _, ids in chosen.formIntersection(ids) }
            .sheet(item: $approval) { item in
                ReviewSheet(item: item, isolated: state.isolated) { receipt in
                    input = ""
                    chosen.removeAll()
                    threadID = receipt.threadId
                    approval = nil
                }
            }
        }
    }

    private func selectAgent() {
        if !state.workers.contains(where: { $0.name == agent }) {
            agent = state.workers.first?.name ?? ""
        }
    }

    private func preview() {
        let message = Message(text: text, agent: agent, thread: threadID, memories: chosen.sorted())
        Task {
            await dock.perform(syncAfter: false) { service in
                let review = try await service.review(message)
                guard text == message.text, agent == message.agent, threadID == message.thread,
                      chosen.sorted() == message.memories else { return }
                approval = review
            }
        }
    }

    @ViewBuilder private var composer: some View {
        Section {
            if state.workers.isEmpty {
                Text("暂时没有在线模型。在电脑启动个人助理时加上 --worker codex 或 --worker claude。")
                    .foregroundStyle(.secondary)
            } else {
                Picker("交给", selection: $agent) {
                    ForEach(state.workers) { worker in
                        Text(verbatim: "\(worker.name) · \(worker.engine)").tag(worker.name)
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
                            .disabled(chosen.count >= 20 && !chosen.contains(memory.id))
                        }
                    }
                }
                TextField("想问点什么？", text: $input, axis: .vertical).lineLimit(2...8)
                if text.unicodeScalars.count > 2000 {
                    Text("每条消息最多 2,000 字。").font(.footnote).foregroundStyle(.red)
                }
                Button("预览发送内容", systemImage: "doc.text.magnifyingglass") { preview() }
                    .disabled(!canRequest)
            }
        }
    }

    @ViewBuilder private func answer(_ turn: Conversation.Turn) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(verbatim: "\(turn.agent) · #\(turn.id)").font(.caption.bold()).foregroundStyle(Color.accent)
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
                    .foregroundStyle(.secondary)
            }
        }
    }
}

private struct ReviewSheet: View {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    let item: Approval
    let isolated: Bool
    let accepted: (Receipt) -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(verbatim: "\(item.preview.agent) · \(item.preview.engine)")
                    if let model = item.preview.model { Text(verbatim: model) }
                    Text(verbatim: item.preview.title).font(.headline)
                    Text(verbatim: item.preview.body).textSelection(.enabled)
                }
                Section {
                    Text(isolated ? "本次请求和答复将保存在个人空间，配对设备都可查看。" :
                            "本次请求、附带的记忆和答复将进入项目共享记录，项目成员可查看。")
                    Text("模型调用可能计费。请先核对完整内容。")
                    Notice()
                    Button("确认并发送", systemImage: "paperplane.fill") {
                        Task {
                            await dock.perform { service in
                                let receipt = try await service.send(item)
                                accepted(receipt)
                            }
                        }
                    }
                    .disabled(dock.busy)
                }
            }
            .navigationTitle("确认发送")
            .navigationBarTitleDisplayMode(.inline)
            .overlay {
                if phase != .active { Color(uiColor: .systemBackground).ignoresSafeArea() }
            }
            .interactiveDismissDisabled(dock.busy)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("取消") { dismiss() }.disabled(dock.busy)
                }
            }
        }
    }
}
