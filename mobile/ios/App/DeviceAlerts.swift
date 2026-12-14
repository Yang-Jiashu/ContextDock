import CryptoKit
import Foundation
import UserNotifications

/// Local notifications only. Neither the title nor a session credential is stored with iOS.
final class DeviceAlerts: NSObject, UNUserNotificationCenterDelegate {
    enum Failure: Error { case permission, full, past }
    private let center = UNUserNotificationCenter.current()

    override init() {
        super.init()
        center.delegate = self
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler completion: @escaping (UNNotificationPresentationOptions) -> Void) {
        completion([.banner, .list, .sound])
    }

    private func hash(_ text: String) -> String {
        Data(SHA256.hash(data: Data(text.utf8))).base64EncodedString()
    }

    // Only reconcile reminders belonging to the current computer and workspace.
    private func scope(_ origin: DockOrigin, _ state: Snapshot) -> String {
        "todo." + hash(state.reminderScope(origin)) + "."
    }

    private func key(_ prefix: String, _ todo: ToDo) -> String {
        prefix + hash("\(todo.id)\n\(todo.dueAt ?? "")")
    }

    func reconcile(_ origin: DockOrigin, _ state: Snapshot) async -> Set<Int> {
        guard let todos = state.reminderItems else { return [] }
        let prefix = scope(origin, state)
        let pending = await center.pendingNotificationRequests()
        var obsolete = Set(pending.map(\.identifier).filter { $0.hasPrefix(prefix) })
        var active = Set<Int>()
        for item in todos where item.reminderDate() != nil {
            if obsolete.remove(key(prefix, item)) != nil { active.insert(item.id) }
        }
        if !obsolete.isEmpty { center.removePendingNotificationRequests(withIdentifiers: Array(obsolete)) }
        return active
    }

    func cancel(_ item: ToDo, origin: DockOrigin, state: Snapshot) {
        center.removePendingNotificationRequests(withIdentifiers: [key(scope(origin, state), item)])
    }

    func schedule(_ item: ToDo, origin: DockOrigin, state: Snapshot) async throws {
        guard try await center.requestAuthorization(options: [.alert, .sound]) else {
            throw Failure.permission
        }
        guard await center.pendingNotificationRequests().count < 60 else { throw Failure.full }
        guard let date = item.reminderDate() else { throw Failure.past }
        let content = UNMutableNotificationContent()
        content.title = "ContextDock"
        content.body = "一项待办到期了。打开“今天”查看。"
        content.sound = .default
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(secondsFromGMT: 0)!
        let components = utc.dateComponents([.timeZone, .year, .month, .day, .hour, .minute, .second], from: date)
        let trigger = UNCalendarNotificationTrigger(dateMatching: components, repeats: false)
        let request = UNNotificationRequest(identifier: key(scope(origin, state), item),
                                            content: content, trigger: trigger)
        try await center.add(request)
    }

    func clearWorkspace(_ origin: DockOrigin, _ state: Snapshot) async {
        guard state.phone.edit else { return }
        let prefix = scope(origin, state)
        let pending = await center.pendingNotificationRequests()
        let ids = pending.map(\.identifier).filter { $0.hasPrefix(prefix) }
        if !ids.isEmpty { center.removePendingNotificationRequests(withIdentifiers: ids) }
    }

    func clear() {
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
    }
}
