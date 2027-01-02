import AppIntents

/// What Siri and the Shortcuts app know with nothing set up (#400): "Turn on
/// Kitchen in Homeframe". The favorites are this person's, as the server last
/// said; `updateAppShortcutParameters` tells iOS when they change
/// (PersonalRuntime.swift).
@available(iOS 16.0, *)
struct HomeframeShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: UseFavoriteIntent(), phrases: [
            "Run \(\.$favorite) in \(.applicationName)",
            "Use \(\.$favorite) in \(.applicationName)",
            "Use a \(.applicationName) favorite",
        ], shortTitle: "favorite.use", systemImageName: "star.fill")
        AppShortcut(intent: TurnOnFavoriteIntent(), phrases: [
            "Turn on \(\.$favorite) in \(.applicationName)",
            "Turn on a \(.applicationName) favorite",
        ], shortTitle: "favorite.turnOn", systemImageName: "lightbulb.fill")
        AppShortcut(intent: TurnOffFavoriteIntent(), phrases: [
            "Turn off \(\.$favorite) in \(.applicationName)",
            "Turn off a \(.applicationName) favorite",
        ], shortTitle: "favorite.turnOff", systemImageName: "lightbulb.slash")
    }
}
