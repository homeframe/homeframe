import Foundation

/// The words of the house's timers on the phone (#400), by id, with their US
/// English (Localizable.xcstrings holds the same ids).
enum TimersL10n {
    /// Settings: which of the house's timers this phone shows.
    static var title: String {
        String(localized: "timers.title", defaultValue: "Timers")
    }
    /// Timers setting: none.
    static var off: String {
        String(localized: "timers.show.off", defaultValue: "Off")
    }
    /// Timers setting: only the timers started in this app.
    static var mine: String {
        String(localized: "timers.show.mine", defaultValue: "Those I start here")
    }
    /// Timers setting: every timer of the house.
    static var all: String {
        String(localized: "timers.show.all", defaultValue: "All the house’s")
    }
    /// Under the Timers setting.
    static var how: String {
        String(localized: "timers.how", defaultValue: "Counts down on your lock screen (iOS 16.2 or later) and notifies you at the end, even with the app closed.")
    }
    /// Under the Timers setting: what it can't do.
    static var limit: String {
        String(localized: "timers.limit", defaultValue: "A timer started, changed or stopped somewhere else in the house reaches this phone only when you open Homeframe or when the app next checks in.")
    }
    /// The body of the notification at a timer's end.
    static var noteBody: String {
        String(localized: "timers.note.body", defaultValue: "Unless someone stopped or changed it at home.")
    }
    /// A button on that notification: stops the timer ringing on the walls.
    static var stopAtHome: String {
        String(localized: "timers.note.stop", defaultValue: "Stop it at home")
    }
    /// The title of the notification at a timer's end; the timer's name.
    static func noteTitle(_ name: String) -> String {
        String(format: String(localized: "timers.note.title", defaultValue: "Time’s up: %@"), name)
    }

    static func name(_ show: TimerShow) -> String {
        switch show {
        case .off: return off
        case .mine: return mine
        case .all: return all
        }
    }
}
