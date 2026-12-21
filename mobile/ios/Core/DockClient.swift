import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

enum DockError: LocalizedError {
    case address, pairing, expired, throttled, unavailable, conflict, failed, malformed, time, schedule, cancel
    case watchChanged

    var errorDescription: String? {
        switch self {
        case .time: return "请选择七天内、会话到期前的未来时间，然后重新预览。"
        case .schedule: return "预约未生效。请核对会话期限、执行器和预约数量，重新预览后再试。"
        case .cancel: return "未能取消，请刷新并确认是否已发送。"
        case .watchChanged: return "未能更新这条关注，请返回“今天”刷新后再核对。"
        case .address: return "请核对电脑显示的私网 HTTPS 地址，不能带路径、参数或登录信息。"
        case .pairing: return "请检查 10 位配对码。过期或已用过的码需要重新生成。"
        case .expired: return "会话已结束，请重新配对。"
        case .throttled: return "尝试次数较多，请稍等一分钟。"
        case .unavailable: return "无法连接。请检查电脑上的个人助理、Tailscale 和网络。"
        case .conflict: return "操作未通过。请检查敏感内容、长度和执行器状态，刷新后重新预览。"
        case .failed: return "服务未接受操作，请确认正在运行个人助理。"
        case .malformed: return "服务响应异常。请核对电脑上的版本和地址。"
        }
    }
}

struct DockOrigin {
    let url: URL
    let cookieName: String
    var value: String { url.absoluteString }

    init(_ input: String) throws {
        let label = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        let pattern = "\\Ahttps://\(label)\\.\(label)\\.ts\\.net(?::[1-9][0-9]{0,4})?/?\\z"
        guard input.range(of: pattern, options: .regularExpression) != nil,
              let parts = URLComponents(string: input), let host = parts.host else {
            throw DockError.address
        }
        let port = parts.port ?? 443
        guard (1...65535).contains(port) else { throw DockError.address }
        let origin = "https://" + host + (port == 443 ? "" : ":\(port)")
        guard let parsed = URL(string: origin) else { throw DockError.address }
        url = parsed
        cookieName = "__Host-contextdock-\(port)"
    }

    // Only the exact host/port cookie is retained, in this connection's memory.
    func sessionCookie(_ header: String?) throws -> String {
        guard let header, !header.contains(",") else { throw DockError.malformed }
        let fields = header.components(separatedBy: ";").map {
            $0.trimmingCharacters(in: .whitespaces)
        }
        let first = fields[0]
        let attrs = Set(fields.dropFirst().map { $0.lowercased() })
        guard first.range(of: "\\A\(cookieName)=[A-Za-z0-9_-]{43}\\z", options: .regularExpression) != nil,
              attrs.isSuperset(of: ["path=/", "secure", "httponly", "samesite=strict"]),
              !attrs.contains(where: { $0.hasPrefix("domain") }) else { throw DockError.malformed }
        return first
    }
}

// Engine keys are display metadata. Only the computer chooses which program to run.
struct AgentLabel {
    let engine: String

    var title: String {
        switch engine {
        case "codex": return "Codex"
        case "claude": return "Claude Code"
        case "dsh": return "DeepSeek Harness"
        case "deepseek": return "DeepSeek API"
        case "api": return "自定义 API"
        case "ollama": return "Ollama"
        case "stdio": return "外部程序 · stdio"
        default:
            guard engine.range(of: "\\A[A-Za-z0-9._+@-]{1,64}\\z", options: .regularExpression) != nil
            else { return "其他执行器" }
            return "其他执行器 · " + engine
        }
    }

    var disclosure: String {
        switch engine {
        case "api", "deepseek":
            return "电脑会把下方内容发给所选 API，可能按用量计费。请核对服务地址和模型。"
        case "codex", "claude", "dsh":
            return "电脑上的助手可能把下方内容发送到模型服务并产生费用。"
        case "ollama":
            return "电脑将通过 Ollama 处理下方内容。请核对模型。"
        default:
            return "所选程序以电脑用户的权限运行，可能把下方内容发给外部服务并产生费用。"
        }
    }

    func display(_ name: String, model: String? = nil) -> String {
        let detail = model == name || model == "" ? nil : model
        let type = name.caseInsensitiveCompare(title) == .orderedSame ? nil : title
        return [name, type, detail].compactMap { $0 }.joined(separator: " · ")
    }
}

struct Snapshot: Decodable {
    let project: String
    let workspaceId: String? // Optional on desktop versions predating workspace identities.

    let isolated: Bool
    let phone: Access
    let workers: [Worker]
    let threads: [Conversation]
    let todos: [ToDo]
    let goals: [Goal]?
    let runs: [StepRun]?
    let plans: [Plan]? // Older servers omit this key.
    var scheduled: [Plan] { plans ?? [] }
    let memories: [Memory]
    private let watches: [WatchCue]?

    // Match Today on the web and the push service. check_at is canonical UTC
    // with millisecond precision. The server decides what merits an alert.
    var watchCue: WatchCue? {
        guard phone.edit, phone.readOnly != true else { return nil }
        return watches?.lazy.filter(\.needsReview).min {
            ($0.checkAt, $0.id) < ($1.checkAt, $1.id)
        }
    }

    // An observer receives an empty, redacted list even if reminders still exist.
    var reminderItems: [ToDo]? { phone.edit ? todos : nil }

    func reminderScope(_ origin: DockOrigin) -> String {
        if let workspaceId, !workspaceId.isEmpty {
            return "\(origin.value)\nworkspace\n\(isolated)\n\(workspaceId)"
        }
        // Keep the original namespace only while connected to a legacy server.
        return "\(origin.value)\n\(isolated)\n\(project)"
    }

    var availableSteps: [StepLink] {
        let waiting = Set((runs ?? []).filter(\.pending).map(\.itemId))
        let open = Dictionary(todos.filter { !$0.done && !waiting.contains($0.id) }
            .map { ($0.id, $0.title) }, uniquingKeysWith: { first, _ in first })
        return (goals ?? []).flatMap { goal in
            goal.items.compactMap { id -> StepLink? in
                guard let title = open[id] else { return nil }
                return StepLink(goal: goal.id, item: id, title: goal.title + " · " + title)
            }
        }
    }

    struct Access: Decodable { let edit: Bool; let expiresAt: String; let readOnly: Bool? }
    struct Worker: Decodable, Identifiable, Hashable {
        let name, engine: String
        let model: String? // Older desktop versions supply this only in previews.
        var id: String { name }
        var label: String { AgentLabel(engine: engine).display(name, model: model) }

        func matches(_ preview: Preview) -> Bool {
            guard name == preview.agent, engine == preview.engine, !preview.digest.isEmpty,
                  model == nil || model == preview.model else { return false }
            // A local CLI login has neither field. A gateway must supply both,
            // even if an older worker list omitted its destination.
            let gateway = ["codex", "claude"].contains(engine)
                && (preview.model != nil || preview.modelId != nil)
            if gateway || ["api", "deepseek", "dsh"].contains(engine) {
                return preview.model?.isEmpty == false && preview.modelId?.isEmpty == false
            }
            return true
        }
    }
    struct Memory: Decodable, Identifiable {
        let id: Int
        let body: String
        let revision: Int? // Legacy, unedited notes omit revision 1.
    }
}

struct WatchCue: Decodable, Identifiable, Equatable {
    enum Action: String { case snooze, resolve }
    let id, revision: Int
    let intent, expectation, checkAt, reason, status: String
    let taskId: Int?
    let alert: Bool

    var needsReview: Bool {
        alert && ["due", "review", "changed"].contains(status) && id > 0 && revision > 0
    }
    var explanation: String {
        switch reason {
        case "memory_changed": return "关联记忆有了新版本，原来的判断还适用吗？"
        case "reply_stale": return "上次答复使用的资料已变化，请重新核对。"
        case "reply_ready": return "助手已有答复，结果符合你的预期吗？"
        default: return "还没看到完成确认，你等的结果有了吗？"
        }
    }
}

struct Goal: Decodable, Identifiable {
    let id, done, total, removed: Int
    let title: String
    let items: [Int]
    let completed: Bool
}

struct StepLink: Equatable {
    let goal, item: Int
    let title: String
}

struct StepRun: Decodable {
    let itemId, taskId, threadId, revision: Int
    let agent: String?
    let status: String
    var pending: Bool { status == "open" || status == "claimed" }
    var label: String {
        switch status {
        case "open": return "等待执行器"
        case "claimed": return "正在处理"
        case "done": return "已有答复"
        case "expired": return "请求已过期"
        default: return "处理已结束"
        }
    }
}

struct SearchResults: Decodable {
    let matches: [Hit]

    struct Hit: Decodable, Identifiable {
        let id: Int
        let kind, text: String
        let threadId: Int?
        let agent, answer: String?
        var key: String { kind + "-" + String(id) }
    }
}

struct Plan: Decodable, Identifiable {
    let id, title, agent, engine, runAt, status: String
    let model: String?
    let threadId, taskId: Int?
    var date: Date? { dockDate(runAt) }
    var waiting: Bool { status == "scheduled" }

    var label: String {
        switch status {
        case "scheduled": return "等待发送"
        case "cancelled": return "已取消"
        case "dispatched": return "已派发"
        case "needs_review": return "需重新确认"
        default: return "未知状态"
        }
    }

    static func latest(expiry: Date, now: Date = .now) -> Date {
        min(expiry.addingTimeInterval(-1), now.addingTimeInterval(7 * 86400))
    }

    static func eligible(_ time: Date, expiry: Date, now: Date = .now) -> Bool {
        time > now && time <= latest(expiry: expiry, now: now)
    }
}

struct Conversation: Decodable, Identifiable {
    let id: Int
    let title: String
    let turns: [Turn]

    enum Activity: String, CaseIterable {
        case interrupted = "需要检查"
        case waiting = "等待答复"
        case ready = "可以继续"
    }

    var activity: Activity {
        if turns.contains(where: \.pending) { return .waiting }
        return turns.last?.answer == nil ? .interrupted : .ready
    }

    struct Turn: Decodable, Identifiable {
        let taskId: Int
        let text, agent, status: String
        let answer: String?
        var id: Int { taskId }
        var progress: String {
            switch status {
            case "claimed": return "处理中"
            case "open": return "等待接手"
            case "expired": return "已过期"
            default: return answer == nil ? "未收到答复" : "已回复"
            }
        }
        var pending: Bool { status == "open" || status == "claimed" }
    }
}

struct ToDo: Decodable, Identifiable {
    let id: Int
    let title: String
    let dueAt: String?
    let done: Bool
    var date: Date? { dueAt.flatMap(dockDate) }

    func reminderDate(now: Date = .now) -> Date? {
        guard !done, let date, date > now else { return nil }
        return date
    }
}

func dockDate(_ text: String) -> Date? {
    let formatter = ISO8601DateFormatter()
    formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return formatter.date(from: text) ?? ISO8601DateFormatter().date(from: text)
}

struct Preview: Decodable {
    let agent, engine, title, body, digest: String
    let model, modelId: String?
}

struct Receipt: Decodable {
    let taskId, threadId: Int
}

struct Message {
    let text: String
    let agent: String
    let thread: Int?
    let memories: [Int]
    var step: StepLink? = nil
    fileprivate var fields: [String: Any] {
        var payload: [String: Any] = [
            "text": text, "agent": agent, "thread_id": thread as Any? ?? NSNull(),
            "memory_ids": memories, "lang": "zh"
        ]
        if let step { payload["step"] = ["goal_id": step.goal, "item_id": step.item] }
        return payload
    }
}

// Holds an immutable snapshot of the draft throughout the confirmation sheet.
struct Approval: Identifiable {
    let id = UUID()
    let message: Message
    let preview: Preview
    let runAt: Date?
    fileprivate var confirmed: [String: Any] {
        var payload = message.fields
        payload["digest"] = preview.digest
        payload["request_id"] = id.uuidString
        return payload
    }
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

struct Response {
    let code: Int
    let data: Data
    let cookie: String?
    let etag: String?
}

@MainActor
final class DockClient {
    let origin: DockOrigin
    private var cookie: String?
    private var tag: String?
    private var expiresAt: Date?
    private var currentWatch: WatchCue?
    private let session: URLSession
    private let decoder = JSONDecoder()
    #if CONTRACT_TEST
    var fixture: ((URLRequest) throws -> Response)?
    #endif

    init(address: String) throws {
        origin = try DockOrigin(address)
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.timeoutIntervalForRequest = 15
        config.timeoutIntervalForResource = 25
        session = URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
        decoder.keyDecodingStrategy = .convertFromSnakeCase
    }

    deinit { session.invalidateAndCancel() }

    private func transport(_ request: URLRequest) async throws -> Response {
        #if CONTRACT_TEST
        guard let fixture else { throw DockError.unavailable }
        return try fixture(request)
        #else
        let (data, reply) = try await session.data(for: request)
        guard let response = reply as? HTTPURLResponse, response.url == request.url else {
            throw DockError.malformed
        }
        return Response(code: response.statusCode, data: data,
                        cookie: response.value(forHTTPHeaderField: "Set-Cookie"),
                        etag: response.value(forHTTPHeaderField: "ETag"))
        #endif
    }

    private func call(_ route: String, _ body: [String: Any]? = nil) async throws -> Response {
        var request = URLRequest(url: origin.url.appendingPathComponent("api/" + route))
        request.setValue(origin.value, forHTTPHeaderField: "Origin")
        if route != "pair" {
            guard let cookie else { throw DockError.expired }
            request.setValue(cookie, forHTTPHeaderField: "Cookie")
        }
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        } else {
            request.setValue(tag, forHTTPHeaderField: "If-None-Match")
        }
        let result: Response
        do {
            result = try await transport(request)
        } catch { throw DockError.unavailable }
        switch result.code {
        case 200: return result
        case 304 where route == "personal" && tag != nil: return result
        case 401, 410:
            cookie = nil
            currentWatch = nil
            throw route == "pair" ? DockError.pairing : DockError.expired
        case 409 where route == "personal/watch_act": throw DockError.watchChanged
        case 409 where route == "personal/cancel": throw DockError.cancel
        case 409 where route == "personal/schedule": throw DockError.schedule
        case 409: throw DockError.conflict
        case 429: throw DockError.throttled
        default: throw DockError.failed
        }
    }

    func pair(_ code: String) async throws {
        guard cookie == nil,
              code.range(of: "\\A[0-9]{10}\\z", options: .regularExpression) != nil else {
            throw DockError.pairing
        }
        let reply = try await call("pair", ["code": code])
        cookie = try origin.sessionCookie(reply.cookie)
    }

    func fetch() async throws -> Snapshot? {
        let reply = try await call("personal")
        if reply.code == 304 { return nil }
        let data = try decoder.decode(Snapshot.self, from: reply.data)
        expiresAt = data.plans == nil ? nil : dockDate(data.phone.expiresAt)
        currentWatch = data.watchCue
        tag = reply.etag
        return data
    }

    func respond(to watch: WatchCue, action: WatchCue.Action) async throws {
        // A poll may have changed the selected cue while its sheet was open.
        guard watch == currentWatch else { throw DockError.watchChanged }
        let nextHour = Date(timeIntervalSince1970: floor(Date.now.timeIntervalSince1970) + 3600)
        let until = action == .snooze ? nextHour : nil
        let stamp = until.map { ISO8601DateFormatter().string(from: $0) }
        let reply = try await call("personal/watch_act", [
            "watch_id": watch.id, "expected_revision": watch.revision,
            "action": action.rawValue, "until": stamp as Any? ?? NSNull()
        ])
        let updated = try decoder.decode(WatchCue.self, from: reply.data)
        guard updated.id == watch.id, updated.revision > watch.revision, !updated.alert,
              action == .resolve ? updated.status == "resolved" : dockDate(updated.checkAt) == until
        else { throw DockError.malformed }
        currentWatch = nil
    }

    func add(_ title: String, date: Date?, id: UUID) async throws {
        let due = date.map { ISO8601DateFormatter().string(from: $0) }
        _ = try await call("personal/add", [
            "title": title, "due_at": due as Any? ?? NSNull(), "request_id": id.uuidString
        ])
    }

    func createGoal(_ title: String, steps: [String], id: UUID) async throws -> Goal {
        let rows: [[String: Any]] = steps.map { ["title": $0, "due_at": NSNull()] }
        let reply = try await call("personal/goal", [
            "title": title, "steps": rows, "request_id": id.uuidString
        ])
        return try decoder.decode(Goal.self, from: reply.data)
    }

    func recall(_ query: String) async throws -> SearchResults {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard (1...200).contains(text.unicodeScalars.count) else { throw DockError.conflict }
        let reply = try await call("personal/recall", ["query": text])
        return try decoder.decode(SearchResults.self, from: reply.data)
    }

    func toggle(_ item: ToDo) async throws {
        _ = try await call("personal/set_done", ["item_id": item.id, "done": !item.done])
    }

    func remember(_ text: String, id: UUID) async throws {
        _ = try await call("personal/remember", ["body": text, "request_id": id.uuidString])
    }

    func forget(_ memory: Snapshot.Memory) async throws {
        _ = try await call("personal/forget", [
            "memory_id": memory.id, "expected_revision": memory.revision ?? 1
        ])
    }

    private func checkTime(_ time: Date) throws {
        guard let expiresAt, Plan.eligible(time, expiry: expiresAt) else { throw DockError.time }
    }

    func review(_ message: Message, runAt: Date? = nil) async throws -> Approval {
        let instant = runAt.map { Date(timeIntervalSince1970: floor($0.timeIntervalSince1970)) }
        if let instant { try checkTime(instant) }
        let reply = try await call("personal/preview", message.fields)
        let preview = try decoder.decode(Preview.self, from: reply.data)
        guard preview.agent == message.agent else { throw DockError.malformed }
        return Approval(message: message, preview: preview, runAt: instant)
    }

    func schedule(_ approval: Approval) async throws -> Plan {
        guard let time = approval.runAt else { throw DockError.time }
        try checkTime(time)
        var payload = approval.confirmed
        payload["run_at"] = ISO8601DateFormatter().string(from: time)
        let reply = try await call("personal/schedule", payload)
        let plan = try decoder.decode(Plan.self, from: reply.data)
        guard plan.date == time, plan.agent == approval.message.agent else { throw DockError.malformed }
        return plan
    }

    func cancel(_ plan: Plan) async throws {
        guard plan.waiting else { throw DockError.cancel }
        let reply = try await call("personal/cancel", ["plan_id": plan.id])
        let updated = try decoder.decode(Plan.self, from: reply.data)
        guard updated.id == plan.id, updated.status == "cancelled" else { throw DockError.cancel }
    }

    func send(_ approval: Approval) async throws -> Receipt {
        guard approval.runAt == nil else { throw DockError.time }
        let reply = try await call("personal/send", approval.confirmed)
        return try decoder.decode(Receipt.self, from: reply.data)
    }

    func disconnect() async throws {
        defer { cookie = nil; tag = nil; currentWatch = nil; session.invalidateAndCancel() }
        _ = try await call("disconnect", [:])
    }
}
