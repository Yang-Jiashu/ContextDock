import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

private struct Request: Encodable {
    let path, method: String
    let headers: [String: String]
    let body: Data?
}

private struct Reply: Decodable {
    let status: Int
    let body: Data
    let cookie, tag: String?
}

private func relay(_ request: URLRequest) throws -> Response {
    guard let url = request.url, url.scheme == "https", url.host == "laptop.example.ts.net",
          url.port == 8443, let method = request.httpMethod else { throw DockError.address }
    let packet = Request(path: url.path, method: method, headers: request.allHTTPHeaderFields ?? [:],
                         body: request.httpBody)
    FileHandle.standardOutput.write(try JSONEncoder().encode(packet) + Data([10]))
    guard let line = readLine() else { throw DockError.malformed }
    let reply = try JSONDecoder().decode(Reply.self, from: Data(line.utf8))
    return Response(code: reply.status, data: reply.body, cookie: reply.cookie, etag: reply.tag)
}

@main
struct Contract {
    @MainActor static func main() async throws {
        let legacy = Data("""
        {"project":"private","isolated":true,"phone":{"edit":true,"expires_at":"2026-12-01T10:00:00Z"},
         "workers":[],"threads":[],"todos":[],"memories":[]}
        """.utf8)
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let old = try decoder.decode(Snapshot.self, from: legacy)
        precondition(old.goals == nil && old.availableSteps.isEmpty && old.scheduled.isEmpty)
        precondition(old.watchCue == nil)
        let address = "https://laptop.example.ts.net:8443"
        for bad in ["http://a.b.ts.net", "https://a.ts.net", "https://a.b.c.ts.net",
                    "https://foo@a.b.ts.net", "https://a.b.ts.net.untrusted.org",
                    "https://a.b.ts.net:65536", "https://a.b.ts.net:0", address + "/api",
                    address + "#fragment", address + "?secret", address + "\n"] {
            precondition((try? DockOrigin(bad)) == nil)
        }
        let plain = try DockOrigin("https://a-b.c.ts.net:443/")
        precondition(plain.value == "https://a-b.c.ts.net")
        precondition(old.reminderScope(plain) == plain.value + "\ntrue\nprivate")
        func project(_ id: String, edit: Bool = true) throws -> Snapshot {
            let data = Data("""
            {"project":"demo","isolated":false,"workspace_id":"\(id)",
             "phone":{"edit":\(edit),"expires_at":"2026-12-01T10:00:00Z"},
             "workers":[],"threads":[],"todos":[],"memories":[],
             "watches":[{"id":1,"revision":2,"intent":"核对","expectation":"回信","alert":true,
                         "status":"review","reason":"reply_ready","check_at":"2026-01-01T00:00:00.000Z"}]}
            """.utf8)
            return try decoder.decode(Snapshot.self, from: data)
        }
        let a = try project("space-a"), b = try project("space-b"), again = try project("space-a")
        precondition(a.reminderScope(plain) == again.reminderScope(plain))
        precondition(a.reminderScope(plain) != b.reminderScope(plain))
        let observer = try project("space-a", edit: false)
        precondition(observer.reminderScope(plain) == a.reminderScope(plain))
        precondition(observer.reminderItems == nil && a.reminderItems?.isEmpty == true)
        precondition(observer.watchCue == nil && a.watchCue?.reason == "reply_ready")
        let custom = AgentLabel(engine: "stdio")
        precondition(custom.disclosure.contains("电脑用户的权限"))
        precondition(custom.display("helper", model: "helper") == "helper · 外部程序 · stdio")
        precondition(AgentLabel(engine: "other-v2").title.contains("other-v2"))
        precondition(!AgentLabel(engine: "bad\nengine").title.contains("\n"))
        precondition(AgentLabel(engine: "claude").title == "Claude Code")
        precondition(AgentLabel(engine: "ollama").display("local", model: "qwen") == "local · Ollama · qwen")
        precondition(AgentLabel(engine: "codex").display("codex") == "codex")
        func activity(_ status: String, _ answer: String?) -> Conversation.Activity {
            let turn = Conversation.Turn(taskId: 3, text: "今天的行程", agent: "reader",
                                         status: status, answer: answer)
            return Conversation(id: 3, title: turn.text, turns: [turn]).activity
        }
        precondition(activity("open", nil) == .waiting)
        precondition(activity("claimed", nil) == .waiting)
        precondition(activity("expired", nil) == .interrupted)
        precondition(activity("stopped", nil) == .interrupted)
        precondition(activity("done", "已整理") == .ready)
        let service = try DockClient(address: address)
        precondition(a.reminderScope(plain) != a.reminderScope(service.origin))
        let token = service.origin.cookieName + "=" + String(repeating: "a", count: 43)
        let sample = token + "; Secure; HttpOnly; SameSite=Strict; Path=/"
        for bad in [sample + "; Domain=.ts.net", token + "; Path=/", sample + ", " + sample,
                    sample.replacingOccurrences(of: "8443", with: "443")] {
            precondition((try? service.origin.sessionCookie(bad)) == nil)
        }
        service.fixture = relay
        do {
            try await service.pair("123456789")
            fatalError("accepted a short code")
        } catch DockError.pairing {}
        guard let code = readLine() else { throw DockError.pairing }
        try await service.pair(code)
        let first = try await service.fetch()!
        precondition(first.isolated && first.phone.edit && first.workers.count == 5)
        precondition(first.workspaceId?.isEmpty == false)
        precondition(first.workers.contains { $0.name == "writer" && $0.engine == "stdio" })
        precondition(dockDate(first.phone.expiresAt) != nil)
        let unchanged = try await service.fetch()
        precondition(unchanged == nil)
        // Two watches share a deadline. The earlier ID wins and a paused
        // watch must never displace it, even with an older check time.
        guard let oldest = first.watchCue else { fatalError("missing alert") }
        precondition(oldest.intent == "核实预订" && oldest.expectation == "收到确认")
        try await service.respond(to: oldest, action: .snooze)
        let next = try await service.fetch()!
        guard let other = next.watchCue else { fatalError("missing second alert") }
        precondition(other.intent == "核实接送" && other.checkAt == oldest.checkAt)
        // Another device edits this watch after we open the detail sheet.
        do {
            try await service.respond(to: other, action: .resolve)
            fatalError("resolved an unseen revision")
        } catch DockError.watchChanged {}
        let changed = try await service.fetch()!
        guard let latest = changed.watchCue else { fatalError("missing corrected alert") }
        precondition(latest.id == other.id && latest.revision == other.revision + 1)
        precondition(latest.expectation == "收到接送地址")
        do {
            try await service.respond(to: other, action: .resolve)
            fatalError("failed to reject a stale open sheet locally")
        } catch DockError.watchChanged {}
        try await service.respond(to: latest, action: .resolve)
        let handled = try await service.fetch()!
        precondition(handled.watchCue?.intent == "核实餐厅" && handled.threads.isEmpty)
        let now = Date()
        let week = now.addingTimeInterval(7 * 86400)
        let expiry = week.addingTimeInterval(600)
        precondition(first.plans?.isEmpty == true)
        precondition(!Plan.eligible(now, expiry: expiry, now: now))
        precondition(Plan.eligible(week, expiry: expiry, now: now))
        precondition(!Plan.eligible(week.addingTimeInterval(1), expiry: expiry, now: now))
        precondition(!Plan.eligible(week, expiry: week, now: now))
        let key = UUID()
        let date = Date().addingTimeInterval(3600)
        try await service.add("买牛奶", date: date, id: key)
        try await service.add("买牛奶", date: date, id: key)
        let added = try await service.fetch()!
        precondition(added.todos.count == 1 && added.todos[0].date != nil)
        precondition(added.workspaceId == first.workspaceId)
        precondition(added.todos[0].reminderDate() != nil)
        precondition(added.todos[0].reminderDate(now: expiry) == nil)
        try await service.toggle(added.todos[0])
        try await service.remember("用中文回答", id: UUID())
        try await service.remember("不要发送这条", id: UUID())
        let state = try await service.fetch()!
        precondition(state.todos[0].done && state.memories.count == 2)
        precondition(state.todos[0].reminderDate() == nil)
        let selected = state.memories.first { $0.body == "用中文回答" }!
        let steps = ["筹备早餐", "筹备午餐"]
        let goalID = UUID()
        let goal = try await service.createGoal("筹备野餐", steps: steps, id: goalID)
        let repeatedGoal = try await service.createGoal("筹备野餐", steps: steps, id: goalID)
        precondition(goal.items.count == 2 && goal.id == repeatedGoal.id)
        let fresh = try await service.fetch()!
        precondition(fresh.goals?.count == 1 && fresh.availableSteps.map(\.item) == goal.items)
        let search = try await service.recall("筹备")
        precondition(search.matches.count == 3 && Set(search.matches.map(\.key)).count == 3)
        let matches = try await service.recall("用中文")
        precondition(matches.matches.first?.kind == "memory")
        do {
            _ = try await service.recall(String(repeating: "字", count: 201))
            fatalError("accepted an oversized search query")
        } catch DockError.conflict {}
        for engine in ["codex", "claude"] {
            let model = "gateway.example · test-model"
            let local = Snapshot.Worker(name: "desk", engine: engine, model: nil)
            let hosted = Snapshot.Worker(name: "desk", engine: engine, model: model)
            func preview(_ label: String?, _ id: String?) -> Preview {
                Preview(agent: "desk", engine: engine, title: "核对", body: "检查",
                        digest: "approved", model: label, modelId: id)
            }
            precondition(local.matches(preview(nil, nil)))
            precondition(local.matches(preview(model, "bound")))
            precondition(hosted.matches(preview(model, "bound")))
            precondition(!hosted.matches(preview(nil, nil)))
            precondition(!hosted.matches(preview(model, nil)))
            precondition(!hosted.matches(preview(model, "")))
            precondition(!local.matches(preview(model, nil)))
            precondition(!local.matches(preview(nil, "bound")))
        }
        let message = Message(text: "安排今天", agent: "reviewer", thread: nil,
                              memories: [selected.id], step: fresh.availableSteps[0])
        let approval = try await service.review(message)
        precondition(approval.preview.body.contains(selected.body))
        precondition(!approval.preview.body.contains("不要发送这条"))
        let receipt = try await service.send(approval)
        let retry = try await service.send(approval)
        precondition(receipt.taskId == retry.taskId)
        let refreshed = try await service.fetch()!
        precondition(refreshed.threads[0].turns[0].answer == "先做计划")
        precondition(refreshed.runs?.first?.itemId == goal.items[0])
        precondition(refreshed.runs?.first?.status == "done" && refreshed.goals?.first?.done == 0)
        let answer = try await service.recall("计划")
        precondition(answer.matches.first?.threadId == receipt.threadId)
        let firstStep = refreshed.todos.first { $0.id == goal.items[0] }!
        try await service.toggle(firstStep)
        let progress = try await service.fetch()!
        precondition(progress.goals?.first?.done == 1 && progress.availableSteps.count == 1)
        let reply = Message(text: "然后呢", agent: "writer", thread: receipt.threadId, memories: [])
        let followUp = try await service.review(reply)
        precondition(followUp.preview.body.contains("先做计划"))
        precondition(followUp.preview.engine == "stdio" && followUp.preview.model == "writer")
        let legacyWriter = Snapshot.Worker(name: "writer", engine: "stdio", model: nil)
        precondition(legacyWriter.matches(followUp.preview))
        _ = try await service.send(followUp)
        var previous = "writer"
        for (engine, title) in [("dsh", "DeepSeek Harness"), ("deepseek", "DeepSeek API"), ("api", "自定义 API")] {
            let worker = first.workers.first { $0.engine == engine }!
            let model = "example.invalid · \(engine)-test"
            precondition(worker.label == "team-\(engine) · \(title) · \(model)")
            let note = AgentLabel(engine: engine).disclosure
            precondition(note.contains("计费") || note.contains("费用"))
            let question = Message(text: "继续核对", agent: worker.name, thread: receipt.threadId, memories: [])
            let item = try await service.review(question)
            precondition(worker.matches(item.preview) && item.preview.model == model)
            precondition(item.preview.body.contains("answer-\(previous)") && !item.preview.body.contains("不要发送这条"))
            let changed = Snapshot.Worker(name: worker.name, engine: engine, model: "another.invalid · changed")
            precondition(!changed.matches(item.preview))
            let unbound = Preview(agent: worker.name, engine: engine, title: "转交", body: "继续核对",
                                  digest: item.preview.digest, model: model, modelId: nil)
            precondition(!worker.matches(unbound))
            let continued = try await service.send(item)
            precondition(continued.threadId == receipt.threadId)
            previous = worker.name
        }
        let later = Message(text: "整理周报", agent: "reviewer", thread: nil,
                            memories: [], step: progress.availableSteps[0])
        do {
            _ = try await service.review(later, runAt: now)
            fatalError("accepted a past dispatch time")
        } catch DockError.time {}
        let instant = Date().addingTimeInterval(120)
        let delayed = try await service.review(later, runAt: instant)
        do {
            _ = try await service.send(delayed)
            fatalError("submitted a scheduled approval immediately")
        } catch DockError.time {}
        do {
            _ = try await service.schedule(approval)
            fatalError("scheduled an immediate approval")
        } catch DockError.time {}
        let booked = try await service.schedule(delayed)
        let repeated = try await service.schedule(delayed)
        precondition(booked.id == repeated.id && booked.date == delayed.runAt)
        let waiting = try await service.fetch()!
        precondition(waiting.scheduled.count == 1 && waiting.scheduled[0].waiting)
        try await service.cancel(booked)
        let cancelled = try await service.fetch()!
        precondition(cancelled.scheduled[0].status == "cancelled")
        let dispatch = try await service.review(later, runAt: instant)
        let second = try await service.schedule(dispatch)
        let completed = try await service.fetch()!
        precondition(completed.availableSteps.isEmpty && completed.runs?.count == 2)
        let sent = completed.scheduled.first { $0.id == second.id }!
        precondition(sent.status == "dispatched" && sent.taskId != nil && sent.threadId != nil)
        do {
            try await service.cancel(second)
            fatalError("cancelled an already dispatched task")
        } catch DockError.cancel {}
        // The bridge corrects the memory after we reviewed this version.
        do {
            try await service.forget(selected)
            fatalError("deleted an unseen revision")
        } catch DockError.conflict {}
        let revised = try await service.fetch()!
        let updated = revised.memories.first { $0.id == selected.id }!
        precondition(updated.revision == 2)
        try await service.forget(updated)
        let final = try await service.fetch()!
        precondition(!final.memories.contains { $0.id == selected.id })
        try await service.disconnect()
        do {
            _ = try await service.fetch()
            fatalError("retained cookie after disconnect")
        } catch DockError.expired {}
    }
}
