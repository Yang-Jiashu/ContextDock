import SwiftUI

struct Today: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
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

    var body: some View {
        NavigationStack {
            List {
                Section {
                    HStack {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(Date.now.formatted(.dateTime.month().day().weekday())).font(.subheadline)
                            Text("还有 \(today.count) 项待办").font(.title2.bold())
                        }
                        Spacer()
                        Image(systemName: "sun.and.horizon.fill")
                            .font(.largeTitle).foregroundStyle(Color.sun)
                    }
                    .foregroundStyle(.white).padding(.vertical, 12)
                    .listRowBackground(Color.pine)
                }
                if state.phone.edit {
                    Section {
                        TextField("添加待办", text: $draft, axis: .vertical)
                            .onChange(of: draft) { _, _ in request = UUID() }
                        Toggle("设置提醒时间", isOn: $schedule)
                            .onChange(of: schedule) { _, _ in request = UUID() }
                        if schedule {
                            DatePicker("时间", selection: $due, in: Date.now..., displayedComponents: [.date, .hourAndMinute])
                                .onChange(of: due) { _, _ in request = UUID() }
                            Text("锁屏提醒需要另外订阅主屏幕网页通知。")
                                .font(.footnote).foregroundStyle(.secondary)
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
                        .disabled(dock.busy || title.isEmpty || title.unicodeScalars.count > 240 || (schedule && due <= .now))
                        if title.unicodeScalars.count > 240 {
                            Text("标题最多 240 字。").font(.footnote).foregroundStyle(.red)
                        }
                    }
                }
                todoSection("今天和未定时间", today)
                todoSection("之后", pending.filter {
                    guard let d = $0.date else { return false }
                    return d > .now && !Calendar.current.isDateInToday(d)
                })
                todoSection("已完成", state.todos.filter(\.done))
            }
            .navigationTitle("今天")
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
        }
    }

    @ViewBuilder private func todoSection(_ name: String, _ items: [ToDo]) -> some View {
        if !items.isEmpty {
            Section(name) {
                ForEach(items) { item in
                    Button {
                        Task { await dock.perform { try await $0.toggle(item) } }
                    } label: {
                        HStack(alignment: .firstTextBaseline, spacing: 12) {
                            Image(systemName: item.done ? "checkmark.circle.fill" : "circle")
                                .foregroundStyle(Color.accent)
                            VStack(alignment: .leading, spacing: 4) {
                                Text(verbatim: item.title).strikethrough(item.done)
                                if let date = item.date {
                                    Text(date.formatted(date: .abbreviated, time: .shortened))
                                        .font(.caption)
                                        .foregroundColor(!item.done && date < .now ? .red : .secondary)
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint(item.done ? "重新打开" : "标为完成")
                    .disabled(dock.busy || !state.phone.edit)
                }
            }
        }
    }
}

struct Memories: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @State private var draft = ""
    @State private var request = UUID()
    @State private var removal: Int?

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
                            .disabled(dock.busy || text.isEmpty || text.unicodeScalars.count > 500)
                            Spacer()
                            Text("\(text.unicodeScalars.count) / 500").font(.caption).foregroundStyle(.secondary)
                        }
                    } footer: {
                        Text("配对设备共享这些记忆。每次对话可选择附上哪些内容。")
                    }
                }
                Section("已保存") {
                    if state.memories.isEmpty { Text("还没有记忆。").foregroundStyle(.secondary) }
                    ForEach(state.memories) { memory in
                        HStack {
                            Text(verbatim: memory.body)
                            Spacer()
                            if state.phone.edit {
                                Button(role: .destructive) { removal = memory.id } label: {
                                    Image(systemName: "trash")
                                }
                                .buttonStyle(.borderless)
                                .accessibilityLabel("删除这条记忆")
                                .disabled(dock.busy)
                            }
                        }
                    }
                }
            }
            .navigationTitle("记忆")
            .scrollDismissesKeyboard(.interactively)
            .refreshable { await dock.refresh() }
            .confirmationDialog(
                "删除后，历史对话和项目记录中的副本仍会保留。",
                isPresented: Binding(get: { removal != nil }, set: { if !$0 { removal = nil } }),
                titleVisibility: .visible,
                presenting: removal
            ) { id in
                Button("删除记忆", role: .destructive) {
                    Task { await dock.perform { try await $0.forget(id) } }
                }
            }
        }
    }
}
