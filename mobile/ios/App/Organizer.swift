import SwiftUI

private enum PersonalPanel: String, Identifiable {
    case goals, search
    var id: String { rawValue }
}

struct Today: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @Binding var area: Area
    @Binding var chatPath: [ChatRoute]
    @State private var panel: PersonalPanel?
    @State private var reviewing: WatchCue?
    @State private var draft = ""
    @State private var schedule = false
    @State private var due = Date.now.addingTimeInterval(3600)
    @State private var request = UUID()

    private var title: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var pending: [ToDo] { state.todos.filter { !$0.done } }
    private var today: [ToDo] {
        pending.filter { item in
            guard let date = item.date else { return true }
            return date < .now || Calendar.current.isDateInToday(date)
        }
    }

    private var summary: some View {
        let items = today
        let now = Date.now
        let times = items.compactMap(\.date)
        let overdue = times.filter { $0 < now }.count
        return DoriHeader {
            Text(now.formatted(.dateTime.month().day().weekday()))
                .font(.subheadline.weight(.semibold)).foregroundStyle(Color.dockSecondary)
            if items.isEmpty {
                Text("今天没有待办").font(.title2.bold())
            } else {
                Text("还有 \(items.count) 项待办").font(.title2.bold())
            }
            if overdue > 0 {
                Text("其中 \(overdue) 项已过期").font(.subheadline).foregroundStyle(Color.dockError)
            } else if let next = times.min() {
                Text("下一项在 \(next.formatted(date: .omitted, time: .shortened)) 到期")
                    .font(.subheadline).foregroundStyle(Color.dockSecondary)
            }
        }
        .padding(.vertical, 8)
        .listRowBackground(Color.dockCard)
    }

    private func watchRow(_ cue: WatchCue) -> some View {
        Button { reviewing = cue } label: {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 5) {
                    Label("持续关注", systemImage: "eye")
                        .font(.footnote.bold()).foregroundStyle(Color.dockSage)
                    Text(verbatim: cue.intent).font(.headline).lineLimit(2)
                    Text(verbatim: cue.reason == "missing" ? "等你核对 · " + cue.expectation : cue.explanation)
                        .font(.subheadline).foregroundStyle(Color.dockSecondary).lineLimit(2)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.footnote.bold())
                    .foregroundStyle(Color.dockSecondary).accessibilityHidden(true)
            }
            .frame(minHeight: 44).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityHint("查看预期结果，标为已处理或一小时后再核对")
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    summary
                    if let cue = state.watchCue { watchRow(cue) }
                }
                .dockRows()
                Section {
                    if let recent = state.threads.first(where: { $0.activity == .interrupted }) ?? state.threads.first {
                        Button {
                            chatPath = [.thread(recent.id)]
                            area = .chats
                        } label: {
                            HStack {
                                ConversationRow(thread: recent)
                                Image(systemName: "chevron.right")
                                    .font(.footnote.bold()).foregroundStyle(Color.dockSecondary)
                            }
                        }
                        .accessibilityHint("打开对话")
                    }
                    if state.phone.edit {
                        Button("新对话", systemImage: "square.and.pencil") {
                            chatPath = [.new]
                            area = .chats
                        }
                        .buttonStyle(DockAction())
                    }
                }
                .dockRows()
                if let goals = state.goals {
                    Section {
                        Button {
                            panel = .goals
                        } label: {
                            LabeledContent {
                                Text("\(goals.filter { !$0.completed && $0.total > 0 }.count) 个进行中")
                            } label: {
                                Label("个人目标", systemImage: "target")
                            }
                        }
                    }
                    .dockRows()
                }
                if state.phone.edit {
                    Section {
                        TextField("添加待办", text: $draft, axis: .vertical)
                            .onChange(of: draft) { _, _ in request = UUID() }
                        Toggle("设置提醒时间", isOn: $schedule)
                            .tint(Color.dockAmber)
                            .onChange(of: schedule) { _, _ in request = UUID() }
                        if schedule {
                            DatePicker("时间", selection: $due, in: Date.now..., displayedComponents: [.date, .hourAndMinute])
                                .onChange(of: due) { _, _ in request = UUID() }
                            Text("保存后点待办旁的铃铛，可单独开启 iPhone 本机到期提醒。")
                                .font(.footnote).foregroundStyle(Color.dockSecondary)
                        }
                        Button("保存待办", systemImage: "plus.circle") {
                            let text = title
                            let date = schedule ? due : nil
                            let id = request
                            Task {
                                await dock.perform { service in
                                    try await service.add(text, date: date, id: id)
                                    if request == id { draft = ""; schedule = false; request = UUID() }
                                }
                            }
                        }
                        .buttonStyle(DockAction())
                        .disabled(dock.busy || title.isEmpty || title.unicodeScalars.count > 240 || (schedule && due <= .now))
                        if title.unicodeScalars.count > 240 {
                            Text("标题最多 240 字。").font(.footnote).foregroundStyle(Color.dockError)
                        }
                    }
                    .dockRows()
                }
                todoSection("今天和未定时间", today)
                todoSection("之后", pending.filter {
                    guard let d = $0.date else { return false }
                    return d > .now && !Calendar.current.isDateInToday(d)
                })
                todoSection("已完成", state.todos.filter(\.done))
            }
            .workspacePage("今天")
            .toolbar {
                if state.goals != nil && state.phone.edit {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button("搜索", systemImage: "magnifyingglass") { panel = .search }
                            .tint(.white)
                    }
                }
            }
            .sheet(item: $panel) { selected in
                PersonalBrowser(searching: selected == .search) { id in
                    chatPath = [.thread(id)]
                    panel = nil
                    area = .chats
                }
            }
            .sheet(item: $reviewing) { WatchReview(cue: $0) }
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
        }
    }

    @ViewBuilder private func todoSection(_ name: String, _ items: [ToDo]) -> some View {
        if !items.isEmpty {
            Section(name) {
                ForEach(items) { item in
                    TodoRow(item: item, editable: state.phone.edit)
                }
            }
            .dockRows()
        }
    }
}

private struct WatchReview: View {
    @EnvironmentObject private var dock: Companion
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    let cue: WatchCue

    var body: some View {
        NavigationStack {
            List {
                Notice()
                if let state = dock.state, state.watchCue == cue {
                    Section {
                        Text(verbatim: cue.intent).font(.title3.bold())
                        Text(verbatim: cue.explanation).foregroundStyle(Color.dockSage)
                        if let date = dockDate(cue.checkAt) {
                            LabeledContent("核对时间", value: date.formatted(date: .abbreviated, time: .shortened))
                        }
                    }
                    .dockRows()
                    Section("你在等的结果") { Text(verbatim: cue.expectation) }
                        .dockRows()
                    if cue.reason == "reply_ready", let task = cue.taskId,
                       let turn = state.threads.lazy.flatMap(\.turns).first(where: { $0.taskId == task }),
                       let answer = turn.answer {
                        DisclosureGroup("助手答复 · \(turn.agent)") { Text(verbatim: answer) }.dockRows()
                    }
                    Section {
                        Button("已处理") { respond(.resolve) }
                            .buttonStyle(DockAction())
                            .accessibilityHint("结束这条关注，保留目标步骤的完成状态")
                        Button("一小时后再核对", systemImage: "clock") { respond(.snooze) }
                            .frame(minHeight: 44)
                            .accessibilityHint("推迟电脑和其他配对设备的核对时间")
                    } footer: {
                        Text("只更新这条关注，不会发送任务。要查看判断依据或管理全部关注，请打开网页版“今天”中的“持续关注”。")
                    }
                    .disabled(dock.busy || dock.offline)
                    .dockRows()
                } else {
                    ContentUnavailableView("关注状态已变化", systemImage: "arrow.clockwise",
                        description: Text("请关闭后返回“今天”，查看最新结果。"))
                }
            }
            .dockPage("持续关注")
            .refreshable { await dock.refresh() }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("关闭") { dismiss() }.keyboardShortcut(.cancelAction).tint(.white)
                }
            }
        }
        .overlay {
            if phase != .active { Color.dockCanvas.ignoresSafeArea() }
        }
    }

    private func respond(_ action: WatchCue.Action) {
        Task {
            await dock.perform { client in
                try await client.respond(to: cue, action: action)
                dismiss()
            }
        }
    }
}

struct TodoRow: View {
    @EnvironmentObject private var dock: Companion
    let item: ToDo
    let editable: Bool

    var body: some View {
        HStack(spacing: 8) {
            Button {
                Task { await dock.toggleDone(item) }
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Image(systemName: item.done ? "checkmark.circle.fill" : "circle")
                        .symbolRenderingMode(.palette)
                        .foregroundStyle(item.done ? Color.dockInk : Color.dockSecondary, Color.dockAmber)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(verbatim: item.title).strikethrough(item.done)
                        if let date = item.date {
                            Text(date.formatted(date: .abbreviated, time: .shortened))
                                .font(.caption)
                                .foregroundStyle(!item.done && date < .now ? Color.dockError : Color.dockSecondary)
                        }
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityValue(item.done ? "已完成" : "未完成")
            .accessibilityHint(item.done ? "重新打开" : "标为完成")
            .disabled(dock.busy || !editable)

            if item.reminderDate() != nil {
                let active = dock.reminders.contains(item.id)
                Button {
                    Task { await dock.toggleReminder(item) }
                } label: {
                    Image(systemName: active ? "bell.fill" : "bell")
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("本机到期提醒，\(item.title)")
                .accessibilityValue(active ? "已开启" : "未开启")
                .accessibilityHint(active ? "取消这条提醒" : "授权后在到期时提醒，不显示待办内容")
                .disabled(dock.busy)
            }
        }
    }
}

struct Memories: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @State private var draft = ""
    @State private var request = UUID()
    @State private var removal: Snapshot.Memory?

    private var text: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        NavigationStack {
            List {
                if state.phone.edit {
                    Section {
                        TextField("例如，回答时先给出结论", text: $draft, axis: .vertical)
                            .lineLimit(2...6)
                            .onChange(of: draft) { _, _ in request = UUID() }
                        HStack {
                            Button("保存记忆", systemImage: "bookmark") {
                                let value = text, id = request
                                Task {
                                    await dock.perform { service in
                                        try await service.remember(value, id: id)
                                        if id == request { draft = ""; request = UUID() }
                                    }
                                }
                            }
                            .buttonStyle(DockAction())
                            .disabled(dock.busy || text.isEmpty || text.unicodeScalars.count > 500)
                            Spacer()
                            Text("\(text.unicodeScalars.count) / 500").font(.caption).foregroundStyle(Color.dockSecondary)
                        }
                    } footer: {
                        Text("配对设备共享这些记忆。每次对话可选择附上哪些内容。")
                    }
                    .dockRows()
                }
                Section("已保存") {
                    if state.memories.isEmpty { Text("还没有记忆。").foregroundStyle(Color.dockSecondary) }
                    ForEach(state.memories) { memory in
                        HStack {
                            Text(verbatim: memory.body)
                            Spacer()
                            if state.phone.edit {
                                Button(role: .destructive) { removal = memory } label: {
                                    Image(systemName: "trash")
                                }
                                .buttonStyle(.borderless)
                                .accessibilityLabel("删除这条记忆")
                                .disabled(dock.busy)
                            }
                        }
                    }
                }
                .dockRows()
            }
            .workspacePage("记忆")
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
            .confirmationDialog(
                "将删除这条记忆的全部版本。历史对话和项目记录中的副本仍会保留。",
                isPresented: Binding(get: { removal != nil }, set: { if !$0 { removal = nil } }),
                titleVisibility: .visible,
                presenting: removal
            ) { memory in
                Button("删除记忆", role: .destructive) {
                    Task { await dock.perform { try await $0.forget(memory) } }
                }
            }
        }
    }
}
