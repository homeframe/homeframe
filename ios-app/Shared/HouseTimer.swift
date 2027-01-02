import Foundation

/// One of the house's timers, as the server lists it for this person
/// (`GET /api/agent/personal/timers`, backend panels/timers.py, #400), with
/// its end on this phone's own clock.
struct HouseTimer: Codable, Equatable, Identifiable {
    enum State: String, Codable { case running, paused, done }

    var id: String
    /// What it is for; the time it was set to when nobody said.
    var title: String
    var state: State
    /// When it ends, for one that runs.
    var endsAt: Date?
    /// What is left of one that is paused, in seconds.
    var remaining: Int
    /// What it was set to, in seconds.
    var seconds: Int
    /// Started in this app.
    var mine: Bool
    /// What may be pressed.
    var add: Bool
    var pause: Bool
    var stop: Bool

    /// The timers of an answer, and the server's own time it was made at.
    static func list(_ object: [String: Any]?, received: Date) -> (timers: [HouseTimer], stamp: TimeInterval)? {
        guard let object, let rows = object["timers"] as? [[String: Any]],
              let now = (object["now"] as? NSNumber)?.doubleValue else { return nil }
        return (rows.compactMap { from($0, now: now, received: received) }, now)
    }

    private static func from(_ row: [String: Any], now: TimeInterval, received: Date) -> HouseTimer? {
        guard let id = row["id"] as? String, !id.isEmpty, id.count <= 120,
              let state = (row["state"] as? String).flatMap(State.init(rawValue:)) else { return nil }
        let seconds = max(0, (row["seconds"] as? NSNumber)?.intValue ?? 0)
        let ends = (row["ends_at"] as? NSNumber)?.doubleValue
        if state == .running, ends == nil { return nil }
        let label = String((row["label"] as? String ?? "").trimmingCharacters(in: .whitespaces).prefix(80))
        let recipe = String((row["recipe"] as? String ?? "").trimmingCharacters(in: .whitespaces).prefix(80))
        let what = label.isEmpty ? length(seconds) : label
        return HouseTimer(
            id: id, title: recipe.isEmpty ? what : what + " · " + recipe, state: state,
            endsAt: state == .running ? received.addingTimeInterval((ends ?? now) - now) : nil,
            remaining: max(0, (row["remaining"] as? NSNumber)?.intValue ?? 0), seconds: seconds,
            mine: row["mine"] as? Bool ?? false, add: row["add"] as? Bool ?? false,
            pause: row["pause"] as? Bool ?? false, stop: row["stop"] as? Bool ?? false)
    }

    /// "10 min", in the phone's language.
    static func length(_ seconds: Int) -> String {
        let form = DateComponentsFormatter()
        form.unitsStyle = .short
        form.allowedUnits = seconds >= 3600 ? [.hour, .minute] : seconds >= 60 ? [.minute, .second] : [.second]
        form.zeroFormattingBehavior = .dropAll
        return form.string(from: TimeInterval(seconds)) ?? ""
    }

    /// "4:59": what is left of a paused one.
    static func clock(_ seconds: Int) -> String {
        let form = DateComponentsFormatter()
        form.unitsStyle = .positional
        form.allowedUnits = seconds >= 3600 ? [.hour, .minute, .second] : [.minute, .second]
        form.zeroFormattingBehavior = .pad
        return form.string(from: TimeInterval(seconds)) ?? ""
    }
}

#if os(iOS)
import ActivityKit
import AppIntents

/// A timer's Live Activity: on the Lock Screen and in the Dynamic Island
/// (HomeframeWidgets/TimerActivity.swift draws it). From iOS 16.2, which is
/// where one can say when it goes stale.
@available(iOS 16.2, *)
struct TimerActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var title: String
        var state: HouseTimer.State
        var endsAt: Date?
        var remaining: Int
        var seconds: Int
        var add: Bool
        var pause: Bool
        var stop: Bool
        /// When the house last said so.
        var checkedAt: Date
        /// Why the last press did nothing; "" when it worked.
        var problem = ""
    }

    var timerId: String
}

/// Where a press on the Live Activity goes. The app sets it at launch: iOS runs
/// a `LiveActivityIntent` in the app's own process, starting it if need be,
/// without opening it. In the widget's process it stays nil.
@MainActor
enum TimerPresses {
    static var handle: ((_ id: String, _ action: String) async -> Void)?
}

@available(iOS 17.0, *)
struct PressTimerIntent: LiveActivityIntent {
    static let title: LocalizedStringResource = "timer.press"
    static let isDiscoverable = false

    @Parameter(title: "timer.press") var timerId: String
    @Parameter(title: "timer.press") var action: String

    init() {}

    init(_ timerId: String, _ action: String) {
        self.timerId = timerId
        self.action = action
    }

    func perform() async throws -> some IntentResult {
        await TimerPresses.handle?(timerId, action)
        return .result()
    }
}
#endif
