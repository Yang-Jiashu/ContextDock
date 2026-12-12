import SwiftUI

struct PersonalBrowser: View {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    let searching: Bool
    let openThread: (Int) -> Void
    @State private var query = ""
    @State private var results: SearchResults?
    private var term: String { query.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var canSearch: Bool { !dock.busy && (1...200).contains(term.unicodeScalars.count) }

    var body: some View {
        NavigationStack {
            List {
                Notice()
                if let state = dock.state {
                    if searching {
                        search(state)
                    } else {
                        if state.phone.edit {
                            NavigationLink(destination: GoalEditor()) {
                                Label("新建目标", systemImage: "plus.circle")
                            }
                        }
                        if let goals = state.goals, !goals.isEmpty {
                            ForEach(goals) { goal in
                                GoalSection(goal: goal, state: state, openThread: openThread)
                            }
                        } else {
                            ContentUnavailableView("还没有目标", systemImage: "target",
                                description: Text("把一个目标分成几个步骤，每一步也会出现在今天的待办中。"))
                        }
                    }
                }
            }
            .dockPage(searching ? "搜索个人空间" : "个人目标")
            .refreshable { await dock.refresh() }
            .scrollDismissesKeyboard(.interactively)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成") { dismiss() }.tint(Color.dockAmber)
                }
            }
        }
        .overlay {
            if phase != .active { Color.dockCanvas.ignoresSafeArea() }
        }
    }

    private func submit() {
        guard canSearch else { return }
        let value = term
        results = nil
        Task {
            await dock.perform(syncAfter: false) { service in
                let response = try await service.recall(value)
                if value == term { results = response }
            }
        }
    }

    @ViewBuilder private func search(_ state: Snapshot) -> some View {
        Section {
            HStack {
                TextField("对话、目标、待办或记忆", text: $query)
                    .autocorrectionDisabled().textInputAutocapitalization(.never)
                    .submitLabel(.search).onSubmit { submit() }
                    .onChange(of: query) { _, _ in results = nil }
                Button("搜索") { submit() }.buttonStyle(.borderless).disabled(!canSearch)
            }
        } footer: {
            Text(term.unicodeScalars.count > 200 ? "请输入 200 字以内的关键词。" :
                    "只在电脑的当前空间中查找，最多显示最近 30 条匹配结果。")
        }
        .dockRows()
        if let results {
            if results.matches.isEmpty {
                ContentUnavailableView("没有匹配项", systemImage: "magnifyingglass")
            }
            ForEach(results.matches, id: \.key) { match in
                result(match, state: state)
            }
        }
    }

    @ViewBuilder private func result(_ hit: SearchResults.Hit, state: Snapshot) -> some View {
        switch hit.kind {
        case "goal":
            if let goal = state.goals?.first(where: { $0.id == hit.id }) {
                GoalSection(goal: goal, state: state, openThread: openThread)
            }
        case "todo":
            if let item = state.todos.first(where: { $0.id == hit.id }) {
                Section("待办") { TodoRow(item: item, editable: state.phone.edit) }
            }
        case "memory":
            if let memory = state.memories.first(where: { $0.id == hit.id }) {
                Section("记忆") { Text(verbatim: memory.body).textSelection(.enabled) }
            }
        case "conversation":
            Section("对话 · \(hit.agent ?? "执行器")") {
                Text(verbatim: hit.text).font(.headline).textSelection(.enabled)
                if let answer = hit.answer { Text(verbatim: answer).textSelection(.enabled) }
                if let id = hit.threadId, state.threads.contains(where: { $0.id == id }) {
                    Button("打开会话", systemImage: "bubble.left") { openThread(id) }
                }
            }
        default:
            EmptyView()
        }
    }
}

private struct GoalSection: View {
    let goal: Goal
    let state: Snapshot
    let openThread: (Int) -> Void

    var body: some View {
        Section {
            VStack(alignment: .leading, spacing: 8) {
                Text(verbatim: goal.title).font(.headline)
                if goal.total > 0 {
                    ProgressView(value: Double(goal.done), total: Double(goal.total))
                        .tint(Color.dockAmber)
                    Text(goal.completed ? "已完成全部 \(goal.total) 步" : "已完成 \(goal.done) / \(goal.total) 步")
                        .font(.subheadline)
                }
                if goal.removed > 0 { Text("已移除 \(goal.removed) 步").font(.footnote) }
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            ForEach(goal.items, id: \.self) { id in
                if let item = state.todos.first(where: { $0.id == id }) {
                    VStack(alignment: .leading, spacing: 6) {
                        TodoRow(item: item, editable: state.phone.edit)
                        if let run = state.runs?.first(where: { $0.itemId == id }) {
                            runStatus(run)
                        }
                    }
                }
            }
        } header: {
            Label("目标", systemImage: "target")
        }
        .dockRows()
    }

    @ViewBuilder private func runStatus(_ run: StepRun) -> some View {
        let label = "\(run.agent ?? "执行器") · \(run.label) · #\(run.taskId)"
        if state.threads.contains(where: { $0.id == run.threadId }) {
            Button(label, systemImage: "bubble.left") { openThread(run.threadId) }
                .buttonStyle(.borderless).font(.subheadline)
                .accessibilityHint("打开对应的会话")
        } else {
            Text(verbatim: label).font(.subheadline).foregroundStyle(Color.dockSecondary)
        }
    }
}

private struct GoalEditor: View {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var draft = ""
    @State private var request = UUID()
    @State private var confirming = false
    private var title: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var steps: [String] {
        draft.split(whereSeparator: \.isNewline).map {
            String($0).trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
    }
    private var valid: Bool {
        (1...240).contains(title.unicodeScalars.count) && (1...12).contains(steps.count) &&
            Set(steps).count == steps.count && steps.allSatisfy { $0.unicodeScalars.count <= 240 }
    }

    var body: some View {
        Form {
            Notice()
            Section("目标") {
                TextField("例如，筹备第一次旅行", text: $name)
                    .onChange(of: name) { _, _ in request = UUID() }
            }
            Section {
                TextField("每行一个步骤", text: $draft, axis: .vertical)
                    .lineLimit(4...12).onChange(of: draft) { _, _ in request = UUID() }
            } header: {
                Text("步骤 · \(steps.count) / 12")
            } footer: {
                Text("输入 1 至 12 个不同的步骤。目标和每个步骤各限 240 字。保存后按输入顺序显示，也会加入待办。")
            }
            Button("保存目标和步骤") { confirming = true }
                .buttonStyle(DockAction())
                .disabled(!valid || dock.busy)
                .confirmationDialog("确认创建目标和 \(steps.count) 条待办？",
                                    isPresented: $confirming, titleVisibility: .visible) {
                    Button("确认创建") { save() }
                }
        }
        .dockPage("新建目标")
        .scrollDismissesKeyboard(.interactively)
    }

    private func save() {
        guard valid else { return }
        let value = title, lines = steps, id = request
        Task {
            await dock.perform { service in
                _ = try await service.createGoal(value, steps: lines, id: id)
                if request == id { dismiss() }
            }
        }
    }
}
