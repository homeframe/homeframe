import Foundation

/// The words of home or away (#400), by id, with their US English
/// (Localizable.xcstrings holds the same ids).
enum WhereL10n {
    /// Settings: the page about home or away, and its row.
    static var title: String {
        String(localized: "where.title", defaultValue: "Home or away")
    }
    /// The row: home or away is turned on.
    static var on: String {
        String(localized: "where.on", defaultValue: "On")
    }
    /// The row: home or away is turned off.
    static var off: String {
        String(localized: "where.off", defaultValue: "Off")
    }
    /// Under the row: what it is for.
    static var short: String {
        String(localized: "where.short", defaultValue: "Your house can know whether you’re home, and the app can open on the tab you chose for home or away.")
    }
    /// The page, before the switch: how it works and what is sent.
    static var how: String {
        String(localized: "where.how", defaultValue: "This device works it out from your home network and tells your own Homeframe server one word: home or away. Only the last word is kept.")
    }
    /// The page, before the switch: who sees it, and what it never does.
    static var who: String {
        String(localized: "where.who", defaultValue: "The people in your house see it in the Homeframe app; guests don’t. It never unlocks, opens or turns off anything. Only you can turn it on.")
    }
    /// The page, before the switch: what it can get wrong.
    static var limits: String {
        String(localized: "where.limits", defaultValue: "On mobile data this device counts as away, even at home, unless you also use its location. While a VPN is on, the network can’t tell.")
    }
    /// Instead of the switch: Home Assistant reports this person.
    static var homeAssistant: String {
        String(localized: "where.homeAssistant", defaultValue: "Home Assistant already says whether you’re home, so this device doesn’t need to.")
    }
    /// The switch.
    static var turnOn: String {
        String(localized: "where.turnOn", defaultValue: "Tell my house if I’m home")
    }
    /// Under the switch: what the house sees now.
    static var showsHome: String {
        String(localized: "where.showsHome", defaultValue: "Your house shows you as home.")
    }
    /// Under the switch: what the house sees now.
    static var showsAway: String {
        String(localized: "where.showsAway", defaultValue: "Your house shows you as away.")
    }
    /// Under the switch: nothing is known yet.
    static var showsNothing: String {
        String(localized: "where.showsNothing", defaultValue: "This device can’t tell yet.")
    }
    /// Turning it on failed: no answer.
    static var unreachable: String {
        String(localized: "where.unreachable", defaultValue: "Can’t reach your Homeframe server. Try again at home.")
    }
    /// Under the switch while on.
    static var offDeletes: String {
        String(localized: "where.offDeletes", defaultValue: "Turning it off deletes what your server has.")
    }
    /// Turned off while the server was away.
    static var offWaiting: String {
        String(localized: "where.offWaiting", defaultValue: "Your server deletes what it has the next time this device reaches it.")
    }
    /// The house has no address from outside.
    static var noPublic: String {
        String(localized: "where.noPublic", defaultValue: "Your house has no address away from home, so this device can’t say that you left. You stop showing as home about two hours later.")
    }
    /// The heading over the second step.
    static var placeTitle: String {
        String(localized: "where.place.title", defaultValue: "This device’s location")
    }
    /// Under the second step's button, before iOS asks.
    static var placeWhy: String {
        String(localized: "where.place.why", defaultValue: "Optional. The app remembers where home is on this device only, and looks once each time you open it. Your location is never sent. iOS asks you first.")
    }
    /// The second step's button, pressed at home.
    static var placeHere: String {
        String(localized: "where.place.here", defaultValue: "I’m at home now: remember this place")
    }
    /// The second step is on.
    static var placeOn: String {
        String(localized: "where.place.on", defaultValue: "Looks once when you open the app.")
    }
    /// Undo the second step.
    static var placeForget: String {
        String(localized: "where.place.forget", defaultValue: "Forget where home is")
    }
    /// Location was refused.
    static var placeDenied: String {
        String(localized: "where.place.denied", defaultValue: "Homeframe may not use this device’s location. Your home network still works.")
    }
    /// No good fix.
    static var placeRough: String {
        String(localized: "where.place.rough", defaultValue: "This device couldn’t tell exactly where it is. Check that Precise Location is on for Homeframe, then try again.")
    }
    /// The third step's switch.
    static var closed: String {
        String(localized: "where.closed", defaultValue: "Also while the app is closed")
    }
    /// Under the third step's switch, before iOS asks.
    static var closedWhy: String {
        String(localized: "where.closed.why", defaultValue: "iOS tells the app only when you come home or leave, so your house knows without you opening it. It needs “Always” in iOS’s question.")
    }
    /// "Always" was refused.
    static var alwaysDenied: String {
        String(localized: "where.closed.denied", defaultValue: "iOS didn’t allow location “Always”, so this works only while the app is open. To change it, choose Location, then Always.")
    }
}
