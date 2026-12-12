import SwiftUI

enum Area: Hashable {
    case today, chats, plans, memories, access
}

struct Plans: View {
    @EnvironmentObject private var dock: Companion
    let state: Snapshot
    @Binding var area: Area
    @Binding var chatPath: [ChatRoute]
    @State private var cancelling: Plan?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text("只显示本次配对创建的预约。请让电脑保持在线。断开配对或停止电脑服务会撤销尚未发送的预约。")
                        .font(.subheadline).foregroundStyle(Color.dockSecondary)
                }
                .dockRows()
                if state.scheduled.isEmpty {
                    ContentUnavailableView("还没有预约", systemImage: "calendar.badge.clock",
                        description: Text("在对话中打开“定时发送”，选好时间后预览并确认。"))
                    Button("新对话", systemImage: "bubble.left") {
                        chatPath = [.new]
                        area = .chats
                    }
                        .buttonStyle(DockAction())
                } else {
                    group("即将发送", state.scheduled.filter(\.waiting))
                    group("其他记录", state.scheduled.filter { !$0.waiting })
                }
            }
            .workspacePage("预约")
            .refreshable { await dock.refresh() }
            .confirmationDialog("取消这次定时发送？",
                isPresented: Binding(get: { cancelling != nil }, set: { if !$0 { cancelling = nil } }),
                titleVisibility: .visible, presenting: cancelling
            ) { plan in
                Button("取消预约", role: .destructive) {
                    Task { await dock.perform { try await $0.cancel(plan) } }
                }
                Button("保留预约", role: .cancel) {}
            } message: { plan in
                Text(verbatim: "\(plan.title) · \(plan.agent)\n已经派发的任务无法撤回。")
            }
        }
    }

    @ViewBuilder private func group(_ name: String, _ plans: [Plan]) -> some View {
        if !plans.isEmpty {
            Section(name) {
                ForEach(plans) { plan in
                    VStack(alignment: .leading, spacing: 10) {
                        VStack(alignment: .leading, spacing: 5) {
                            Text(verbatim: plan.title).font(.headline)
                            Label(plan.label, systemImage: plan.waiting ? "clock" : "info.circle")
                                .font(.subheadline.bold()).foregroundStyle(Color.dockText)
                            if let date = plan.date {
                                Text(date.formatted(date: .abbreviated, time: .shortened))
                            }
                            Text(verbatim: AgentLabel(engine: plan.engine).display(plan.agent, model: plan.model))
                                .font(.subheadline).foregroundStyle(Color.dockSecondary)
                            if plan.status == "needs_review" {
                                Text("本次没有发送。请检查电脑与会话状态，再回到对话重新预览。")
                                    .font(.footnote)
                            }
                        }
                        .accessibilityElement(children: .combine)
                        if plan.waiting && state.phone.edit {
                            Button("取消预约", role: .destructive) { cancelling = plan }
                                .accessibilityLabel("取消预约，\(plan.title)")
                                .frame(minHeight: 44)
                                .buttonStyle(.borderless)
                                .disabled(dock.busy)
                        } else if let id = plan.threadId, state.threads.contains(where: { $0.id == id }) {
                            Button("打开会话", systemImage: "arrow.right.circle") {
                                chatPath = [.thread(id)]
                                area = .chats
                            }
                            .accessibilityLabel("打开会话，\(plan.title)")
                            .frame(minHeight: 44)
                            .buttonStyle(.borderless)
                        }
                    }
                    .padding(.vertical, 4)
                }
            }
            .dockRows()
        }
    }
}
