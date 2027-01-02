import ActivityKit
import Foundation
import UserNotifications

/// Which of the house's timers this phone shows (the app's settings).
enum TimerShow: String, CaseIterable {
    case off, mine, all
}

/// What a timer's notification is called, and its button.
enum TimerNames {
    static let prefix = "homeframe-timer-"
    static let category = "HOMEFRAME_TIMER"
    static let stopAction = "HOMEFRAME_TIMER_STOP"

    static func identifier(_ id: String) -> String { prefix + id }

    static func timerId(_ identifier: String) -> String? {
        guard identifier.hasPrefix(prefix), identifier.count > prefix.count else { return nil }
        return String(identifier.dropFirst(prefix.count))
    }
}

/// The phone's notifications at a timer's end, kept by iOS so they come with the app closed.
protocol TimerNoting: AnyObject {
    func permission() async -> NotifyPermission
    func request() async -> Bool
    /// The timers a notification waits for.
    func waiting() async -> Set<String>
    func schedule(_ id: String, title: String, body: String, at: Date) async
    /// Take it off, whether it waits or has come.
    func remove(_ ids: [String])
    func removeDelivered(_ ids: [String])
    /// The timers whose notification has come and is still there.
    func delivered() async -> Set<String>
}

/// The Live Activities, one a timer. The app's is ActivityKit's; iOS before 16.2 has none.
@MainActor
protocol TimerShowing: AnyObject {
    var allowed: Bool { get }
    /// The timers with one now (not those swiped away or ended by iOS).
    var shown: Set<String> { get }
    /// False when iOS refused it: the app is not in front, or there are too many.
    func start(_ timer: HouseTimer, checked: Date) -> Bool
    func update(_ timer: HouseTimer, checked: Date) async
    func problem(_ id: String, _ words: String) async
    /// The timer went off: says so a while longer.
    func finish(_ timer: HouseTimer, checked: Date) async
    func end(_ ids: [String]) async
    /// Those whose time passed a good while ago, with no word from the house since.
    func endOld(before: Date) async
}

/// What of the house's timers the phone shows, worked out from one list.
enum TimerPolicy {
    /// An activity runs for at most 8 hours; a longer timer has the notification only.
    static let longest: TimeInterval = 8 * 3600
    static let mostActivities = 4
    static let mostNotes = 20
    /// How long "Time's up" stays with no word from the house.
    static let keepOver: TimeInterval = 15 * 60

    static func wanted(_ timers: [HouseTimer], show: TimerShow) -> [HouseTimer] {
        switch show {
        case .off: return []
        case .mine: return timers.filter(\.mine)
        case .all: return timers
        }
    }

    /// Those to start an activity for: counting, not too long, never one started before
    /// (it was swiped away, or iOS ended it), the soonest first.
    static func toStart(_ timers: [HouseTimer], shown: Set<String>, started: Set<String>, now: Date) -> [HouseTimer] {
        let fits = timers.filter { timer in
            guard timer.state == .running, let ends = timer.endsAt, !started.contains(timer.id),
                  !shown.contains(timer.id) else { return false }
            return ends > now && ends.timeIntervalSince(now) <= longest
        }
        return Array(fits.sorted { ($0.endsAt ?? now) < ($1.endsAt ?? now) }.prefix(max(0, mostActivities - shown.count)))
    }
}

/// The house's timers on this phone (#400): a Live Activity and a notification
/// for each it shows. The server's list is the one truth, asked at every check
/// and told of by the board's page; what this phone shows follows it, so a
/// timer stopped or changed at home corrects itself the next time the app hears
/// from the house. Until then nothing can: that needs a push.
@MainActor
final class PhoneTimers: ObservableObject {
    private enum Key {
        static let show = "hf.personal.timers.show"
        static let started = "hf.personal.timers.started"
    }

    private let defaults: UserDefaults
    private let notes: TimerNoting
    private let activities: TimerShowing?
    /// The server, by whichever of its addresses answers.
    var client: () -> PersonalClient? = { nil }
    /// The app is open: only then may iOS's question come up, or an activity start.
    var inFront: () -> Bool = { false }

    @Published private(set) var show: TimerShow
    private(set) var timers: [HouseTimer] = []
    private var stamp: TimeInterval = 0
    private var turn: Task<Void, Never>?

    init(defaults: UserDefaults = .standard, notes: TimerNoting, activities: TimerShowing?) {
        self.defaults = defaults
        self.notes = notes
        self.activities = activities
        show = defaults.string(forKey: Key.show).flatMap(TimerShow.init(rawValue:)) ?? .mine
    }

    private var started: [String] {
        get { defaults.stringArray(forKey: Key.started) ?? [] }
        set { defaults.set(newValue, forKey: Key.started) }
    }

    /// The soonest end: iOS is asked to let the app look again around then.
    func soonestEnd(after now: Date = Date()) -> Date? {
        TimerPolicy.wanted(timers, show: show).compactMap(\.endsAt).filter { $0 > now }.min()
    }

    func choose(_ wanted: TimerShow) async {
        show = wanted
        defaults.set(wanted.rawValue, forKey: Key.show)
        // Turned on again: one swiped away before may come back.
        started = []
        if wanted != .off, await notes.permission() == .notAsked { _ = await notes.request() }
        await follow(now: Date())
        await refresh()
    }

    /// Ask the house now.
    func refresh() async {
        guard let result = await client()?.timers() else { return }
        guard result.ok else { return await unheard() }
        await take(result.object)
    }

    /// An answer with the house's timers. One made before the last is dropped.
    func take(_ object: [String: Any]?, now: Date = Date()) async {
        guard let (found, made) = HouseTimer.list(object, received: now) else { return }
        // A minute back is a slower answer; more, and the house's clock was set.
        guard made >= stamp || stamp - made > 60 else { return }
        stamp = made
        // The same end, give or take the network's time, is the same end.
        timers = found.map { timer in
            var timer = timer
            if let ends = timer.endsAt, let before = timers.first(where: { $0.id == timer.id })?.endsAt,
               abs(before.timeIntervalSince(ends)) < 1.5 { timer.endsAt = before }
            return timer
        }
        await follow(now: now)
    }

    /// The house did not answer: nothing new is known.
    func unheard(now: Date = Date()) async {
        await activities?.endOld(before: now.addingTimeInterval(-TimerPolicy.keepOver))
    }

    /// One pass at a time: two answers close together never cross.
    private func follow(now: Date) async {
        let before = turn
        let next = Task { [weak self] in
            await before?.value
            await self?.apply(now: now)
        }
        turn = next
        await next.value
    }

    private func apply(now: Date) async {
        let wanted = TimerPolicy.wanted(timers, show: show)
        await applyNotes(wanted, now: now)
        guard let activities else { return }
        let byId = Dictionary(wanted.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        await activities.end(activities.shown.filter { byId[$0] == nil })
        for id in activities.shown {
            guard let timer = byId[id] else { continue }
            if timer.state == .done {
                await activities.finish(timer, checked: now)
            } else {
                await activities.update(timer, checked: now)
            }
        }
        var begun = started.filter { byId[$0] != nil }
        if inFront(), activities.allowed {
            for timer in TimerPolicy.toStart(wanted, shown: activities.shown, started: Set(begun), now: now)
            where activities.start(timer, checked: now) {
                begun.append(timer.id)
            }
        }
        started = begun
    }

    private func applyNotes(_ wanted: [HouseTimer], now: Date) async {
        let running = wanted.filter { $0.state == .running && ($0.endsAt ?? now) > now }
            .sorted { ($0.endsAt ?? now) < ($1.endsAt ?? now) }.prefix(TimerPolicy.mostNotes)
        let ids = Set(running.map(\.id))
        let over = Set(wanted.filter { $0.state == .done }.map(\.id))
        // Stopped, paused or made longer at home: what waited or came is wrong now.
        let waiting = await notes.waiting()
        notes.remove(Array(waiting.subtracting(ids)))
        notes.removeDelivered(Array(await notes.delivered().subtracting(over)))
        guard !running.isEmpty else { return }
        var access = await notes.permission()
        // Asked when there is something to ask for: somebody started a timer here.
        if access == .notAsked, inFront(), running.contains(where: \.mine) {
            access = await notes.request() ? .allowed : .denied
        }
        guard access == .allowed else { return }
        for timer in running {
            guard let ends = timer.endsAt, ends.timeIntervalSince(Date()) > 1 || !waiting.contains(timer.id) else { continue }
            await notes.schedule(timer.id, title: TimersL10n.noteTitle(timer.title), body: TimersL10n.noteBody, at: ends)
        }
    }

    /// A button on the Live Activity or the notification.
    func press(_ id: String, _ action: String) async {
        guard let result = await client()?.pressTimer(id: id, action: action) else { return }
        if result.ok { return await take(result.object) }
        // Gone already: the list says so.
        if result.status == 404 { return await refresh() }
        await activities?.problem(id, result.status == nil ? SharedL10n.timerAway
            : result.detail.map { String($0.prefix(120)) } ?? SharedL10n.timerRefused)
    }

    /// Unpaired, or a room's screen now.
    func forget() {
        timers = []
        stamp = 0
        for key in [Key.show, Key.started] { defaults.removeObject(forKey: key) }
        if show != .mine { show = .mine }
        Task { await follow(now: Date()) }
    }
}

final class SystemTimerNotes: TimerNoting {
    private var center: UNUserNotificationCenter { .current() }
    private let asks = SystemNotifier()

    /// **Stop at home** on the notification.
    static var category: UNNotificationCategory {
        UNNotificationCategory(
            identifier: TimerNames.category,
            actions: [UNNotificationAction(identifier: TimerNames.stopAction, title: TimersL10n.stopAtHome, options: [])],
            intentIdentifiers: [], options: [])
    }

    func permission() async -> NotifyPermission { await asks.permission() }
    func request() async -> Bool { await asks.request() }

    func waiting() async -> Set<String> {
        Set(await center.pendingNotificationRequests().compactMap { TimerNames.timerId($0.identifier) })
    }

    func delivered() async -> Set<String> {
        Set(await center.deliveredNotifications().compactMap { TimerNames.timerId($0.request.identifier) })
    }

    func schedule(_ id: String, title: String, body: String, at: Date) async {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        // The one short sound, once: it may have been stopped at home since.
        content.sound = .default
        content.categoryIdentifier = TimerNames.category
        content.threadIdentifier = "homeframe-timers"
        let trigger = UNTimeIntervalNotificationTrigger(timeInterval: max(1, at.timeIntervalSinceNow), repeats: false)
        try? await center.add(UNNotificationRequest(
            identifier: TimerNames.identifier(id), content: content, trigger: trigger))
    }

    func remove(_ ids: [String]) {
        let names = ids.map(TimerNames.identifier)
        center.removePendingNotificationRequests(withIdentifiers: names)
        center.removeDeliveredNotifications(withIdentifiers: names)
    }

    func removeDelivered(_ ids: [String]) {
        center.removeDeliveredNotifications(withIdentifiers: ids.map(TimerNames.identifier))
    }
}

@available(iOS 16.2, *)
@MainActor
final class SystemTimerActivities: TimerShowing {
    private typealias TimerActivity = Activity<TimerActivityAttributes>

    private var live: [TimerActivity] {
        TimerActivity.activities.filter { $0.activityState == .active || $0.activityState == .stale }
    }

    var allowed: Bool { ActivityAuthorizationInfo().areActivitiesEnabled }
    var shown: Set<String> { Set(live.map(\.attributes.timerId)) }

    private func content(_ timer: HouseTimer, _ checked: Date) -> ActivityContent<TimerActivityAttributes.ContentState> {
        ActivityContent(
            state: .init(title: timer.title, state: timer.state, endsAt: timer.endsAt, remaining: timer.remaining,
                         seconds: timer.seconds, add: timer.add, pause: timer.pause, stop: timer.stop, checkedAt: checked),
            staleDate: timer.endsAt)
    }

    func start(_ timer: HouseTimer, checked: Date) -> Bool {
        (try? TimerActivity.request(
            attributes: .init(timerId: timer.id), content: content(timer, checked), pushType: nil)) != nil
    }

    func update(_ timer: HouseTimer, checked: Date) async {
        for activity in live where activity.attributes.timerId == timer.id { await activity.update(content(timer, checked)) }
    }

    func problem(_ id: String, _ words: String) async {
        for activity in live where activity.attributes.timerId == id {
            var state = activity.content.state
            state.problem = words
            await activity.update(ActivityContent(state: state, staleDate: activity.content.staleDate))
        }
    }

    func finish(_ timer: HouseTimer, checked: Date) async {
        // It stays current rather than ended, so a minute more brings it back.
        await update(timer, checked: checked)
    }

    func end(_ ids: [String]) async {
        for activity in TimerActivity.activities where ids.contains(activity.attributes.timerId) {
            await activity.end(nil, dismissalPolicy: .immediate)
        }
    }

    func endOld(before: Date) async {
        for activity in live {
            let state = activity.content.state
            guard state.state == .done ? state.checkedAt < before : (state.endsAt ?? .distantFuture) < before else { continue }
            await activity.end(nil, dismissalPolicy: .immediate)
        }
    }
}
