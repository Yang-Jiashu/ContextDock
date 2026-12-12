import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

enum DockError: LocalizedError {
    case address, pairing, expired, throttled, unavailable, conflict, failed, malformed

    var errorDescription: String? {
        switch self {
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

struct Snapshot: Decodable {
    let project: String
    let isolated: Bool
    let phone: Access
    let workers: [Worker]
    let threads: [Conversation]
    let todos: [ToDo]
    let memories: [Memory]

    struct Access: Decodable { let edit: Bool; let expiresAt: String }
    struct Worker: Decodable, Identifiable {
        let name, engine: String
        var id: String { name }
    }
    struct Memory: Decodable, Identifiable { let id: Int; let body: String }
}

struct Conversation: Decodable, Identifiable {
    let id: Int
    let title: String
    let turns: [Turn]
    struct Turn: Decodable, Identifiable {
        let taskId: Int
        let text, agent, status: String
        let answer: String?
        var id: Int { taskId }
        var pending: Bool { status == "open" || status == "claimed" }
    }
}

struct ToDo: Decodable, Identifiable {
    let id: Int
    let title: String
    let dueAt: String?
    let done: Bool
    var date: Date? { dueAt.flatMap(dockDate) }
}

func dockDate(_ text: String) -> Date? {
    let formatter = ISO8601DateFormatter()
    formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return formatter.date(from: text) ?? ISO8601DateFormatter().date(from: text)
}

struct Preview: Decodable {
    let agent, engine, title, body, digest: String
    let model: String?
}

struct Receipt: Decodable {
    let taskId, threadId: Int
}

struct Message {
    let text: String
    let agent: String
    let thread: Int?
    let memories: [Int]
    fileprivate var fields: [String: Any] {
        ["text": text, "agent": agent, "thread_id": thread as Any? ?? NSNull(),
         "memory_ids": memories, "lang": "zh"]
    }
}

// Holds an immutable snapshot of the draft throughout the confirmation sheet.
struct Approval: Identifiable {
    let id = UUID()
    let message: Message
    let preview: Preview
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
            throw route == "pair" ? DockError.pairing : DockError.expired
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
        tag = reply.etag
        return data
    }

    func add(_ title: String, date: Date?, id: UUID) async throws {
        let due = date.map { ISO8601DateFormatter().string(from: $0) }
        _ = try await call("personal/add", [
            "title": title, "due_at": due as Any? ?? NSNull(), "request_id": id.uuidString
        ])
    }

    func toggle(_ item: ToDo) async throws {
        _ = try await call("personal/set_done", ["item_id": item.id, "done": !item.done])
    }

    func remember(_ text: String, id: UUID) async throws {
        _ = try await call("personal/remember", ["body": text, "request_id": id.uuidString])
    }

    func forget(_ id: Int) async throws {
        _ = try await call("personal/forget", ["memory_id": id])
    }

    func review(_ message: Message) async throws -> Approval {
        let reply = try await call("personal/preview", message.fields)
        let preview = try decoder.decode(Preview.self, from: reply.data)
        guard preview.agent == message.agent else { throw DockError.malformed }
        return Approval(message: message, preview: preview)
    }

    func send(_ approval: Approval) async throws -> Receipt {
        let reply = try await call("personal/send", approval.confirmed)
        return try decoder.decode(Receipt.self, from: reply.data)
    }

    func disconnect() async throws {
        defer { cookie = nil; tag = nil; session.invalidateAndCancel() }
        _ = try await call("disconnect", [:])
    }
}
