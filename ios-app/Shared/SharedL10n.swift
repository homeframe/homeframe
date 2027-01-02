import Foundation

/// The words the widgets, the share sheet and the app say, by id, with their US English
/// (the Android app's own: tv-app/tablet res/values/strings.xml). Each target's
/// String Catalog holds the same ids for translators.
enum SharedL10n {
    /// A next event with no time of day.
    static var allDay: String {
        String(localized: "widget.allDay", defaultValue: "All day")
    }
    /// A widget on a device that is not someone's own app yet.
    static var setup: String {
        String(localized: "widget.setup", defaultValue: "Open Homeframe to set up")
    }
    /// The next event widget: nothing left today.
    static var nothing: String {
        String(localized: "widget.nothing", defaultValue: "Nothing else today")
    }
    /// The next event widget: the small word above the event.
    static var next: String {
        String(localized: "widget.next", defaultValue: "Next")
    }
    /// The chores widget's heading.
    static var choresTitle: String {
        String(localized: "widget.chores.title", defaultValue: "Your chores today")
    }
    /// The chores widget: no chores today.
    static var choresNone: String {
        String(localized: "widget.chores.none", defaultValue: "Nothing on your list today")
    }
    /// The chores widget: how many are still to do; %lld is the number.
    static func choresLeft(_ count: Int) -> String {
        if count == 0 { return String(localized: "widget.chores.allDone", defaultValue: "All done") }
        if count == 1 { return String(localized: "widget.chores.left.one", defaultValue: "1 left") }
        return String(format: String(localized: "widget.chores.left.many", defaultValue: "%lld left"), count)
    }
    /// The chores widget, for VoiceOver: a chore still to do; %@ is its name.
    static func choreTodo(_ name: String) -> String {
        String(format: String(localized: "widget.chores.row.todo", defaultValue: "%@, not done"), name)
    }
    /// The chores widget, for VoiceOver: a chore that is done; %@ is its name.
    static func choreDone(_ name: String) -> String {
        String(format: String(localized: "widget.chores.row.done", defaultValue: "%@, done"), name)
    }
    /// The chores widget's heading over chores for anyone, or of someone away (#136).
    static var choresGrabs: String {
        String(localized: "widget.chores.grabs", defaultValue: "Up for grabs")
    }
    /// The chores widget's heading over the pets (#136).
    static var choresPets: String {
        String(localized: "widget.chores.pets", defaultValue: "Pets")
    }
    /// The chores widget, for VoiceOver: a chore up for grabs; %@ is its name.
    static func grabRow(_ name: String) -> String {
        String(format: String(localized: "widget.chores.grab.row", defaultValue: "%@, up for grabs. Tap to say you did it"), name)
    }
    /// The chores widget: when a pet was fed; %@ is the time.
    static func petFed(_ time: String) -> String {
        String(format: String(localized: "widget.chores.pet.fed", defaultValue: "Fed %@"), time)
    }
    /// The chores widget: when and by whom a pet was fed; %1$@ is the time, %2$@ the person.
    static func petFedBy(_ time: String, _ name: String) -> String {
        String(format: String(localized: "widget.chores.pet.fedBy", defaultValue: "Fed %1$@ · %2$@"), time, name)
    }
    /// The chores widget: a pet's next meal time; %@ is the time.
    static func petNext(_ time: String) -> String {
        String(format: String(localized: "widget.chores.pet.next", defaultValue: "Next meal %@"), time)
    }
    /// The chores widget: a pet not fed for this meal.
    static var petNotFed: String {
        String(localized: "widget.chores.pet.notFed", defaultValue: "Not fed yet")
    }
    /// The chores widget, for VoiceOver: a pet and how it stands; %1$@ is its name, %2$@ e.g. Not fed yet.
    static func petRow(_ name: String, _ words: String) -> String {
        String(format: String(localized: "widget.chores.pet.row", defaultValue: "%1$@, %2$@"), name, words)
    }
    /// The household widget's heading.
    static var householdTitle: String {
        String(localized: "widget.household.title", defaultValue: "Household")
    }
    /// The household widget: who is home; %@ is their names.
    static func home(_ names: String) -> String {
        String(format: String(localized: "widget.household.home", defaultValue: "Home: %@"), names)
    }
    /// The household widget: everyone is out.
    static var nobodyHome: String {
        String(localized: "widget.household.nobody", defaultValue: "Nobody’s home")
    }
    /// The household widget: what is open; %@ is the doors' and windows' names.
    static func open(_ names: String) -> String {
        String(format: String(localized: "widget.household.open", defaultValue: "Open: %@"), names)
    }
    /// The household widget: more open than fit; %1$@ is the names, %2$lld how many more.
    static func openMore(_ names: String, _ more: Int) -> String {
        String(format: String(localized: "widget.household.openMore", defaultValue: "Open: %1$@ and %2$lld more"),
               names, more)
    }
    /// The household widget: nothing is open.
    static var allClosed: String {
        String(localized: "widget.household.allClosed", defaultValue: "Doors and windows closed")
    }
    /// The household widget: the next event; %@ is its title and time.
    static func householdNext(_ event: String) -> String {
        String(format: String(localized: "widget.household.next", defaultValue: "Next: %@"), event)
    }
    /// The household widget: no event left today.
    static var householdNoEvent: String {
        String(localized: "widget.household.noEvent", defaultValue: "No more events today")
    }
    /// The messages widget's heading (Android's notification channel says the same).
    static var messagesTitle: String {
        String(localized: "widget.messages.title", defaultValue: "Messages for you")
    }
    /// The messages widget: none in the last week.
    static var messagesNone: String {
        String(localized: "widget.messages.none", defaultValue: "No messages this week")
    }
    /// The messages widget: placed, and not asked yet.
    static var messagesWaiting: String {
        String(localized: "widget.messages.waiting", defaultValue: "Your messages show here after the next check.")
    }
    /// The messages widget: an urgent one.
    static var messagesUrgent: String {
        String(localized: "widget.messages.urgent", defaultValue: "Urgent")
    }
    /// Who a message is from; %@ is their name.
    static func messageFrom(_ name: String) -> String {
        String(format: String(localized: "widget.messages.from", defaultValue: "From %@"), name)
    }
    /// The messages widget, for VoiceOver: one not seen yet; %1$@ is its words, %2$@ who and when.
    static func messageNew(_ text: String, _ meta: String) -> String {
        String(format: String(localized: "widget.messages.row.new", defaultValue: "New: %1$@. %2$@"), text, meta)
    }
    /// The Quick add control's name (Android's tile says the same).
    static var quickControlName: String {
        String(localized: "control.quick.name", defaultValue: "Quick add")
    }
    /// The control's name before a scene is chosen (Android's tile says the same).
    static var controlName: String {
        String(localized: "control.name", defaultValue: "Goodnight")
    }
    /// The control was pressed with no scene chosen.
    static var controlChoose: String {
        String(localized: "control.choose", defaultValue: "Choose what this runs in the Homeframe app’s settings.")
    }
    /// The control was pressed on a device that is not someone's own app.
    static var controlPersonalOnly: String {
        String(localized: "control.personalOnly", defaultValue: "This is for a personal Homeframe app. Open Homeframe to set it up.")
    }
    /// The control was pressed and the server did not answer.
    static var controlAway: String {
        String(localized: "control.away", defaultValue: "Can’t reach your Homeframe server.")
    }
    /// The control was pressed and the scene did not run, with no reason given.
    static var controlFailed: String {
        String(localized: "control.failed", defaultValue: "That didn’t run.")
    }

    // MARK: Send a photo (#400)

    /// Send a photo: the sheet's title, and its row in Quick add.
    static var photoTitle: String {
        String(localized: "photo.title", defaultValue: "Send a photo")
    }
    /// Send a photo: opens the photo picker.
    static var photoChoose: String {
        String(localized: "photo.choose", defaultValue: "Choose a photo")
    }
    /// Send a photo: a photo is chosen already.
    static var photoChooseAnother: String {
        String(localized: "photo.chooseAnother", defaultValue: "Choose another photo")
    }
    /// Send a photo: opens the camera.
    static var photoTake: String {
        String(localized: "photo.take", defaultValue: "Take a photo")
    }
    /// Send a photo: the picture, for VoiceOver.
    static var photoPreview: String {
        String(localized: "photo.preview", defaultValue: "The photo you’re sending")
    }
    /// Send a photo: the caption field's hint.
    static var photoCaption: String {
        String(localized: "photo.caption", defaultValue: "Add a caption (optional)")
    }
    /// Send a photo: the heading over the screens.
    static var photoTo: String {
        String(localized: "photo.to", defaultValue: "Send to")
    }
    /// Send a photo: every screen.
    static var photoEverywhere: String {
        String(localized: "photo.everywhere", defaultValue: "Everywhere")
    }
    /// Send a photo: under a room's name.
    static var photoRoom: String {
        String(localized: "photo.room", defaultValue: "Every screen in the room")
    }
    /// Send a photo: a screen that is not answering.
    static var photoOffline: String {
        String(localized: "photo.offline", defaultValue: "Offline")
    }
    /// Send a photo: a screen in its night.
    static var photoNight: String {
        String(localized: "photo.night", defaultValue: "Night there")
    }
    /// Send a photo: a screen in its night was picked by itself.
    static var photoNightScreen: String {
        String(localized: "photo.nightScreen", defaultValue: "It’s night there. It lights up because you picked it.")
    }
    /// Send a photo: a room or everywhere, with a screen in its night.
    static var photoNightRoom: String {
        String(localized: "photo.nightRoom", defaultValue: "Screens in their night stay dark. Pick one on its own to show it there anyway.")
    }
    /// Send a photo: how long it stays on the screens, for VoiceOver.
    static var photoHowLong: String {
        String(localized: "photo.howLong", defaultValue: "How long")
    }
    /// Send a photo: it leaves by itself after a minute.
    static var photoForMinute: String {
        String(localized: "photo.forMinute", defaultValue: "For a minute")
    }
    /// Send a photo: it stays until someone taps it, ten minutes at most.
    static var photoUntilDismissed: String {
        String(localized: "photo.untilDismissed", defaultValue: "Until dismissed")
    }
    /// Send a photo: the button.
    static var photoSend: String {
        String(localized: "photo.send", defaultValue: "Send")
    }
    /// Send a photo: while the screens are fetched.
    static var photoFinding: String {
        String(localized: "photo.finding", defaultValue: "Finding the screens…")
    }
    /// Send a photo: the server did not answer; ask again.
    static var photoRetry: String {
        String(localized: "photo.retry", defaultValue: "Try again")
    }
    /// Send a photo: the house has no screen.
    static var photoNoScreens: String {
        String(localized: "photo.noScreens", defaultValue: "No screens to show it on yet.")
    }
    /// Send a photo: the file is not a picture iOS can read.
    static var photoUnreadable: String {
        String(localized: "photo.unreadable", defaultValue: "Couldn’t read that photo. Choose another.")
    }
    /// Send a photo: one screen shows it.
    static var photoOnOne: String {
        String(localized: "photo.on.one", defaultValue: "On 1 screen.")
    }
    /// Send a photo: it was taken, and no screen is showing it.
    static var photoNone: String {
        String(localized: "photo.on.none", defaultValue: "No screen could show it right now.")
    }
    /// Send a photo: refused with no reason given.
    static var photoFailed: String {
        String(localized: "photo.failed", defaultValue: "That didn’t go through. Try again.")
    }
    /// Send a photo: %lld screens show it.
    static func photoOn(_ count: Int) -> String {
        String(format: String(localized: "photo.on.many", defaultValue: "On %lld screens."), count)
    }
    /// Send a photo: the screens left dark; %@ is their names.
    static func photoHeld(_ names: String) -> String {
        String(format: String(localized: "photo.held", defaultValue: "Not on %@: it’s night there."), names)
    }
}
