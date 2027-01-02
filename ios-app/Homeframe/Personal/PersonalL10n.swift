import Foundation

/// The words of the personal app's notifications and their settings, by id,
/// with their US English (Localizable.xcstrings holds the same ids).
enum PersonalL10n {
    /// The notification question's heading, the settings switch, and a notification with no sender.
    static var notifyTitle: String {
        String(localized: "notify.title", defaultValue: "Messages for you")
    }
    /// The notification question: why, and what the app does to know.
    static var notifyWhy: String {
        String(localized: "notify.why", defaultValue: "When someone sends you a message in Homeframe and it comes to this device, it shows as a notification, even while the app is closed. The app asks your own Homeframe server when you open it and, when iOS allows, now and then in the background; nothing goes anywhere else.")
    }
    /// The notification question: yes.
    static var notifyAllow: String {
        String(localized: "notify.allow", defaultValue: "Allow notifications")
    }
    /// The notification question: no, for now.
    static var notifyLater: String {
        String(localized: "notify.later", defaultValue: "Not now")
    }
    /// A notification's title; %@ is who sent the message.
    static func notifyFrom(_ value: String) -> String {
        String(format: String(localized: "notify.from", defaultValue: "From %@"), value)
    }
    /// The button on a message's notification: seen, gone from every screen.
    static var notifyGotIt: String {
        String(localized: "notify.gotIt", defaultValue: "Got it")
    }
    /// Settings: the notifications section's heading.
    static var settingsNotifyTitle: String {
        String(localized: "settings.notify.title", defaultValue: "Notifications")
    }
    /// Settings: under the notifications section.
    static var settingsNotifyDetail: String {
        String(localized: "settings.notify.detail", defaultValue: "A message sent to you in Homeframe, when it comes to this device. The app asks your server when you open it and, when iOS allows, in the background, so a message can take a while to arrive.")
    }
    /// Settings: notifications were refused in iOS's own settings.
    static var settingsNotifyOff: String {
        String(localized: "settings.notify.off", defaultValue: "Notifications are off for Homeframe in this device’s Settings.")
    }
    /// Settings: the button that opens iOS's settings for the app.
    static var settingsNotifyOpen: String {
        String(localized: "settings.notify.open", defaultValue: "Open Settings")
    }
    /// Settings: the control section's heading.
    static var settingsControlTitle: String {
        String(localized: "settings.control.title", defaultValue: "Control Center button")
    }
    /// Settings: the row that names what the control runs, and the chooser's title.
    static var settingsControlRuns: String {
        String(localized: "settings.control.runs", defaultValue: "It runs")
    }
    /// Settings: no scene chosen for the control yet.
    static var settingsControlNone: String {
        String(localized: "settings.control.none", defaultValue: "Choose")
    }
    /// Settings: under the control section.
    static var settingsControlDetail: String {
        String(localized: "settings.control.detail", defaultValue: "On iOS 18 and later, add the Homeframe button to Control Center or the Lock Screen, then choose the scene or script it runs here (for example Goodnight). Never a lock, the garage or the alarm.")
    }
    /// Settings: the server has no scene or script to offer.
    static var settingsControlEmpty: String {
        String(localized: "settings.control.empty", defaultValue: "No scene or script to choose. Make one in Home Assistant first.")
    }
    /// Settings: the server did not answer with its scenes.
    static var settingsControlAway: String {
        String(localized: "settings.control.away", defaultValue: "Can’t reach your Homeframe server.")
    }

    // MARK: favorites outside the app (#400)

    /// The app settings: the heading about widgets, controls and Siri.
    static var favoritesTitle: String {
        String(localized: "personal.favorites.title", defaultValue: "Favorites outside the app")
    }
    /// The app settings: how favorites are used outside the app and what stays in it.
    static var favoritesDetail: String {
        String(localized: "personal.favorites.detail", defaultValue: "Pin favorites on your Home tab, then use them from a widget, Control Center, the Lock Screen, Siri or Shortcuts. Locks, doors, the garage and the alarm stay in the app, and so does anything that asks for a PIN.")
    }
    /// The app settings: no favorite can be used outside the app.
    static var favoritesNone: String {
        String(localized: "personal.favorites.none", defaultValue: "None to use outside the app yet")
    }

    // MARK: their PIN behind Face ID (#400)

    /// A PIN kept behind Face ID: the button that uses it instead of typing.
    static var pinUseFace: String {
        String(localized: "pin.use.face", defaultValue: "Use Face ID")
    }
    /// A PIN kept behind Touch ID: the button that uses it instead of typing.
    static var pinUseTouch: String {
        String(localized: "pin.use.touch", defaultValue: "Use Touch ID")
    }
    /// Asked once, after the person typed their own PIN and it was right.
    static var pinOfferFace: String {
        String(localized: "pin.offer.face", defaultValue: "Use Face ID instead of your PIN?")
    }
    /// Asked once, after the person typed their own PIN and it was right.
    static var pinOfferTouch: String {
        String(localized: "pin.offer.touch", defaultValue: "Use Touch ID instead of your PIN?")
    }
    /// What keeping the PIN means, under the question.
    static var pinOfferDetail: String {
        String(localized: "pin.offer.detail", defaultValue: "Your PIN stays locked on this device, and your Homeframe server still checks it every time.")
    }
    /// Leaves the PIN to be typed each time.
    static var pinNotNow: String {
        String(localized: "pin.notNow", defaultValue: "Not now")
    }
    /// What iOS shows while it asks for the finger, when the house gave no words of its own.
    static var pinKeepReason: String {
        String(localized: "pin.keep.reason", defaultValue: "Use your PIN in Homeframe")
    }
    /// The app settings: the section's heading.
    static var pinSettingsFace: String {
        String(localized: "pin.settings.face", defaultValue: "Face ID for your PIN")
    }
    /// The app settings: the section's heading.
    static var pinSettingsTouch: String {
        String(localized: "pin.settings.touch", defaultValue: "Touch ID for your PIN")
    }
    /// The app settings: forget the kept PIN.
    static var pinStopFace: String {
        String(localized: "pin.stop.face", defaultValue: "Stop using Face ID")
    }
    /// The app settings: forget the kept PIN.
    static var pinStopTouch: String {
        String(localized: "pin.stop.touch", defaultValue: "Stop using Touch ID")
    }
    /// The app settings: after "Not now" or after it was turned off.
    static var pinOfferAgain: String {
        String(localized: "pin.offerAgain", defaultValue: "Ask me again next time")
    }
    /// The app settings: how to turn it on.
    static var pinSettingsHow: String {
        String(localized: "pin.settings.how", defaultValue: "Off. Type your PIN when the app asks for it, and it offers this.")
    }
    /// The app settings: when it ends by itself.
    static var pinSettingsDetail: String {
        String(localized: "pin.settings.detail", defaultValue: "Only for your own PIN. It turns itself off if you change your PIN, or change Face ID or Touch ID on this device.")
    }
}
