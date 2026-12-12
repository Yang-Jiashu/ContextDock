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
        let address = "https://laptop.example.ts.net:8443"
        for bad in ["http://a.b.ts.net", "https://a.ts.net", "https://a.b.c.ts.net",
                    "https://foo@a.b.ts.net", "https://a.b.ts.net.untrusted.org",
                    "https://a.b.ts.net:65536", "https://a.b.ts.net:0", address + "/api",
                    address + "#fragment", address + "?secret", address + "\n"] {
            precondition((try? DockOrigin(bad)) == nil)
        }
        let plain = try DockOrigin("https://a-b.c.ts.net:443/")
        precondition(plain.value == "https://a-b.c.ts.net")
        let service = try DockClient(address: address)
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
        precondition(first.isolated && first.phone.edit && first.workers.count == 2)
        precondition(dockDate(first.phone.expiresAt) != nil)
        let unchanged = try await service.fetch()
        precondition(unchanged == nil)
        let key = UUID()
        let date = Date().addingTimeInterval(3600)
        try await service.add("买牛奶", date: date, id: key)
        try await service.add("买牛奶", date: date, id: key)
        let added = try await service.fetch()!
        precondition(added.todos.count == 1 && added.todos[0].date != nil)
        try await service.toggle(added.todos[0])
        try await service.remember("用中文回答", id: UUID())
        try await service.remember("不要发送这条", id: UUID())
        let state = try await service.fetch()!
        precondition(state.todos[0].done && state.memories.count == 2)
        let selected = state.memories.first { $0.body == "用中文回答" }!
        let message = Message(text: "安排今天", agent: "reviewer", thread: nil, memories: [selected.id])
        let approval = try await service.review(message)
        precondition(approval.preview.body.contains(selected.body))
        precondition(!approval.preview.body.contains("不要发送这条"))
        let receipt = try await service.send(approval)
        let retry = try await service.send(approval)
        precondition(receipt.taskId == retry.taskId)
        let refreshed = try await service.fetch()!
        precondition(refreshed.threads[0].turns[0].answer == "先做计划")
        let reply = Message(text: "然后呢", agent: "writer", thread: receipt.threadId, memories: [])
        let followUp = try await service.review(reply)
        precondition(followUp.preview.body.contains("先做计划"))
        _ = try await service.send(followUp)
        try await service.forget(selected.id)
        try await service.disconnect()
        do {
            _ = try await service.fetch()
            fatalError("retained cookie after disconnect")
        } catch DockError.expired {}
    }
}
