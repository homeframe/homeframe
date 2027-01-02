import XCTest

/// The personal app driven in a simulator, for an end-to-end run against a
/// real (demo) server: the taps `simctl` cannot make. Not part of the
/// `Homeframe` scheme's tests, which touch no network; run one step at a time
/// with the `HomeframeUITests` scheme (ios-app/README.md, "The end-to-end
/// run"). Every step expects the app to be paired already as someone's own.
///
/// `TEST_RUNNER_HF_SHOTS=/some/folder` keeps a screenshot of each step there.
final class PersonalFlowTests: XCTestCase {
    private let app = XCUIApplication()
    private let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() {
        continueAfterFailure = true
    }

    private func shot(_ name: String) {
        let image = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        guard let folder = ProcessInfo.processInfo.environment["HF_SHOTS"] else { return }
        try? image.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    /// SpringBoard's own button, in whichever of the app's languages the simulator speaks.
    private func system(_ english: String) -> XCUIElement {
        let words = ["Edit": ["Bearbeiten", "Ändra"], "Done": ["Fertig", "Klar"],
                     "Add Widget": ["Widget hinzufügen", "Lägg till widget"],
                     "Add a Control": ["Steuerelement hinzufügen", "Lägg till ett reglage"]]
        let any = ([english] + (words[english] ?? [])).map { NSPredicate(format: "label CONTAINS[c] %@", $0) }
        return springboard.buttons.matching(NSCompoundPredicate(orPredicateWithSubpredicates: any)).firstMatch
    }

    private var env: [String: String] { ProcessInfo.processInfo.environment }

    private var said: String { ProcessInfo.processInfo.environment["HF_TEXT"] ?? "Dinner is ready" }

    /// The message's notification on the system's side. iOS 17 and later give
    /// a banner its own text elements; iOS 16 gives the whole banner one
    /// element whose label holds the app, the title and the text. Any element
    /// of SpringBoard's whose label holds the message matches both.
    private var notification: XCUIElement {
        springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label CONTAINS %@", said)).firstMatch
    }

    /// The app's own question, then iOS's: both answered yes.
    func testAllowNotifications() {
        app.launch()
        let allow = app.buttons["Allow notifications"]
        XCTAssertTrue(allow.waitForExistence(timeout: 20), "the app asks after pairing")
        shot("notify-1-ask")
        allow.tap()
        let system = springboard.alerts.buttons["Allow"]
        XCTAssertTrue(system.waitForExistence(timeout: 10), "iOS asks")
        shot("notify-2-system")
        system.tap()
        sleep(2)
        shot("notify-3-board")
    }

    /// A message sent to this person shows as a banner over the open app, and
    /// a tap on it marks it seen. Send the message (`HF_TEXT`) before this runs.
    func testMessageArrivesAndATapMarksItSeen() {
        app.launch()
        let banner = notification
        XCTAssertTrue(banner.waitForExistence(timeout: 90), "the message shows as a notification")
        shot("message-1-banner")
        banner.tap()
        sleep(3)
        shot("message-2-opened")
    }

    /// With the app closed: the message waits in Notification Center.
    func testMessageInNotificationCenter() {
        XCUIDevice.shared.press(.home)
        let top = springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.0))
        top.press(forDuration: 0.1, thenDragTo: springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.9)))
        let note = notification
        XCTAssertTrue(note.waitForExistence(timeout: 20), "the message is in Notification Center")
        shot("message-3-notification-center")
    }

    /// Quick add from the plus over the board: a list item (`HF_TEXT`) added
    /// and the sheet closed. Check the server's list after.
    func testQuickAddAListItem() {
        app.launch()
        let plus = app.buttons["quick-add"]
        XCTAssertTrue(plus.waitForExistence(timeout: 20), "the plus over the board")
        plus.tap()
        let field = app.textFields["quick-title"]
        XCTAssertTrue(field.waitForExistence(timeout: 10), "quick add opens")
        let kind = app.segmentedControls.buttons["To-do"]
        if kind.exists { kind.tap() }
        field.tap()
        field.typeText(said)
        shot("quick-1-typed")
        app.navigationBars.buttons["Add"].tap()
        // "Added to …" shows for under a second before the sheet closes: a
        // slow query can miss it. A refusal keeps the sheet open with its words.
        let words = app.staticTexts["quick-said"]
        if words.waitForExistence(timeout: 3) {
            shot("quick-2-added")
            XCTAssertFalse(words.label.hasPrefix("Couldn"), "the server took it: \(words.label)")
        }
        XCTAssertTrue(field.waitForNonExistence(timeout: 10), "the sheet closes, so nothing was refused")
        shot("quick-3-closed")
    }

    /// Send a photo (#400) from the app: `homeframe://photo` opens it, a photo
    /// from the simulator's own library is picked, one screen (`HF_TARGET`, a
    /// screen id) chosen, and the server says it is on.
    func testSendAPhoto() {
        app.launch()
        XCTAssertTrue(app.buttons["quick-add"].waitForExistence(timeout: 20), "the board")
        app.buttons["quick-add"].tap()
        let row = app.buttons["quick-photo"]
        XCTAssertTrue(row.waitForExistence(timeout: 10), "Send a photo, in Quick add")
        for _ in 0..<4 where !row.isHittable { app.swipeUp() }
        row.tap()
        let choose = app.buttons["photo-choose"]
        XCTAssertTrue(choose.waitForExistence(timeout: 10), "the Send a photo sheet")
        XCTAssertFalse(app.buttons["photo-take"].exists, "no camera in a simulator, so no button for it")
        XCTAssertFalse(app.buttons["photo-send"].isEnabled, "nothing to send yet")
        shot("photo-1-empty")
        choose.tap()
        let first = app.images.matching(NSPredicate(format: "label CONTAINS %@", "Photo")).firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 20), "iOS's photo picker")
        shot("photo-2-picker")
        // The picker runs in its own process, so its pictures are never "hittable".
        first.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        XCTAssertTrue(app.images["photo-preview"].waitForExistence(timeout: 20), "the photo, before sending")
        sendThePhoto(in: app, as: "photo")
    }

    /// The same from Photos' own Share, through the share extension.
    func testShareAPhotoFromPhotos() {
        let photos = XCUIApplication(bundleIdentifier: "com.apple.mobileslideshow")
        photos.launch()
        for name in ["Continue", "Not Now", "Get Started", "Fortfahren", "Nicht jetzt", "Fortsätt", "Inte nu"] where photos.buttons[name].waitForExistence(timeout: 3) {
            photos.buttons[name].tap()
        }
        let share = photos.buttons.matching(NSPredicate(format: "label IN %@", ["Share", "Teilen", "Dela"])).firstMatch
        // Photos reopens on the photo it was left at.
        if !share.waitForExistence(timeout: 3) {
            let first = photos.images.matching(
                NSPredicate(format: "label CONTAINS 'Photo' OR label CONTAINS 'Foto' OR label CONTAINS 'Bild'")).firstMatch
            let library = first.waitForExistence(timeout: 20)
            shot("share-0-library")
            XCTAssertTrue(library, "the library")
            first.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        }
        XCTAssertTrue(share.waitForExistence(timeout: 10), "a photo's Share")
        share.tap()
        let homeframe = photos.cells["Homeframe"].firstMatch
        XCTAssertTrue(homeframe.waitForExistence(timeout: 20), "Homeframe in the share sheet")
        shot("share-1-sheet")
        homeframe.tap()
        XCTAssertTrue(photos.images["photo-preview"].waitForExistence(timeout: 20), "the shared photo")
        // `HF_TO_INBOX=1`: to the household inbox instead of a screen.
        if ProcessInfo.processInfo.environment["HF_TO_INBOX"] != nil {
            let instead = photos.buttons["photo-inbox"].firstMatch
            for _ in 0..<4 where !(instead.exists && instead.isHittable) { photos.swipeUp() }
            XCTAssertTrue(instead.exists, "the inbox instead")
            shot("share-3-choice")
            instead.tap()
            let send = photos.buttons["inbox-send"].firstMatch
            XCTAssertTrue(send.waitForExistence(timeout: 10), "the inbox's form")
            shot("share-3-inbox")
            send.tap()
            XCTAssertTrue(photos.staticTexts["inbox-said"].waitForExistence(timeout: 20), "what came of it")
            return
        }
        sendThePhoto(in: photos, as: "share")
    }

    /// Something open in Safari (`HF_SHARE_URL`: a page, a PDF, another file) shared
    /// to the household inbox. `HF_EXPECT`: what the sheet says at the end, when it is
    /// not that it arrived; `HF_SHARE_LABEL`, `HF_MORE_LABEL`: Safari's own words in another
    /// language (no server, a guest, a kind of file the inbox has no use for).
    func testShareToTheInboxFromSafari() {
        let env = ProcessInfo.processInfo.environment
        guard let url = env["HF_SHARE_URL"] else { return XCTFail("HF_SHARE_URL: what to share") }
        let expected = env["HF_EXPECT"] ?? "It’s in the household inbox."
        let name = env["HF_SHOT_NAME"] ?? "inbox"
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        safari.launch()
        guard #available(iOS 16.4, *) else { return XCTFail("opening a page needs iOS 16.4") }
        safari.open(URL(string: url)!)
        sleep(4)
        // In its toolbar, or behind its "…" on iOS 26.
        let share = safari.buttons.matching(NSPredicate(format: "label == %@", env["HF_SHARE_LABEL"] ?? "Share")).firstMatch
        if !share.waitForExistence(timeout: 3) {
            safari.buttons.matching(NSPredicate(format: "label == %@", env["HF_MORE_LABEL"] ?? "More")).firstMatch.tap()
        }
        XCTAssertTrue(share.waitForExistence(timeout: 15), "Safari's Share")
        share.tap()
        let homeframe = safari.cells["Homeframe"].firstMatch
        if !homeframe.waitForExistence(timeout: 10) {
            safari.cells[env["HF_MORE_LABEL"] ?? "More"].firstMatch.tap()  // The first time, behind the row's own "More".
            sleep(3); shot(name + "-1-more")
        }
        XCTAssertTrue(homeframe.waitForExistence(timeout: 20), "Homeframe in the share sheet")
        shot(name + "-1-sheet")
        homeframe.tap()
        let send = safari.buttons["inbox-send"].firstMatch
        let words = safari.staticTexts.matching(NSPredicate(format: "label == %@", expected)).firstMatch
        let note = safari.textFields["inbox-note"].firstMatch
        // (no form for somebody who may not: only why)
        if send.waitForExistence(timeout: 15), note.waitForExistence(timeout: 5) {
            if let text = env["HF_TEXT"] { note.tap(); note.typeText(text + "\n") }
            shot(name + "-2-ready")
            if send.exists { send.tap() }
        }
        XCTAssertTrue(words.waitForExistence(timeout: 30), "what came of it")
        shot(name + "-3-said")
    }

    /// A file in the Files app (`HF_FILE`: its name, in On My iPhone) that is not a PDF:
    /// the sheet says what the inbox takes.
    func testShareAnotherFileFromFiles() {
        let file = ProcessInfo.processInfo.environment["HF_FILE"] ?? "table"
        let files = XCUIApplication(bundleIdentifier: "com.apple.DocumentsApp")
        files.launch()
        let cell = files.cells.matching(NSPredicate(format: "label BEGINSWITH %@", file)).firstMatch
        for name in ["Browse", "On My iPhone"] where !cell.exists {
            let way = files.descendants(matching: .any).matching(NSPredicate(format: "label == %@", name)).firstMatch
            if way.waitForExistence(timeout: 10) { way.tap() }
        }
        XCTAssertTrue(cell.waitForExistence(timeout: 15), "the file")
        cell.press(forDuration: 1.2)
        let share = files.buttons["Share"].firstMatch
        XCTAssertTrue(share.waitForExistence(timeout: 10), "its Share")
        share.tap()
        let homeframe = files.cells["Homeframe"].firstMatch
        XCTAssertTrue(homeframe.waitForExistence(timeout: 20), "Homeframe in the share sheet")
        homeframe.tap()
        let why = "Only a photo, a PDF, a link or text can go to the household inbox."
        let words = files.descendants(matching: .any).matching(
            NSPredicate(format: "label == %@ OR value == %@", why, why)).firstMatch
        XCTAssertTrue(words.waitForExistence(timeout: 20), "what the inbox takes")
        shot("file-said")
    }

    private func sendThePhoto(in host: XCUIApplication, as name: String) {
        let caption = host.textFields["photo-caption"]
        for _ in 0..<4 where !caption.isHittable { host.swipeUp() }
        XCTAssertTrue(caption.waitForExistence(timeout: 20), "the server's screens")
        caption.tap()
        caption.typeText(said + "\n")
        if let id = ProcessInfo.processInfo.environment["HF_TARGET"] {
            let place = host.buttons["photo-to-screen:" + id]
            for _ in 0..<8 where !(place.exists && place.isHittable) { host.swipeUp() }
            XCTAssertTrue(place.exists, "the screen")
            sleep(1)  // A tap on a list still moving only stops it.
            place.tap()
            XCTAssertTrue(place.isSelected, "the screen is chosen")
        }
        shot(name + "-3-ready")
        host.buttons["photo-send"].tap()
        let words = host.staticTexts["photo-said"]
        XCTAssertTrue(words.waitForExistence(timeout: 20), "what came of it")
        // What it says is read in English only; in another language the picture shows it.
        if env["HF_LANG"] == nil {
            XCTAssertTrue(words.label.hasPrefix("On ") || words.label.hasPrefix("No screen"), words.label)
        }
        shot(name + "-4-sent")
    }

    /// The household inbox: its notification ("2 things from …", `HF_INBOX`)
    /// shows, a tap opens the inbox at that item, and the first proposal this
    /// person may approve is approved through the edit sheet (so a proposal
    /// with no list gets the one the sheet shows).
    func testInboxNotificationOpensTheInbox() {
        app.launch()
        let headline = ProcessInfo.processInfo.environment["HF_INBOX"] ?? "things from"
        let note = springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label CONTAINS %@", headline)).firstMatch
        XCTAssertTrue(note.waitForExistence(timeout: 90), "the inbox's notification shows")
        shot("inbox-1-notification")
        note.tap()
        let approve = app.buttons["Approve"].firstMatch
        XCTAssertTrue(approve.waitForExistence(timeout: 15), "the inbox opens with a proposal to approve")
        shot("inbox-2-open")
        app.buttons["Edit"].firstMatch.tap()
        let sheetApprove = app.navigationBars.buttons["Approve"]
        XCTAssertTrue(sheetApprove.waitForExistence(timeout: 10), "the edit sheet")
        shot("inbox-3-edit")
        sheetApprove.tap()
        let words = app.staticTexts["inbox-said"]
        XCTAssertTrue(words.waitForExistence(timeout: 15), "the inbox says what happened")
        XCTAssertTrue(words.label.hasPrefix("Added"), "approved: \(words.label)")
        shot("inbox-4-approved")
    }

    /// The settings (opened at launch by `-hf.debug.settings YES`): the
    /// notifications section, and the scene the control runs.
    func testSettingsAndTheControlsScene() {
        app.launchArguments += ["-hf.debug.settings", "YES"]
        app.launch()
        XCTAssertTrue(app.navigationBars.firstMatch.waitForExistence(timeout: 20))
        app.swipeUp()
        shot("settings-1-personal")
        let row = app.staticTexts["It runs"]
        XCTAssertTrue(row.waitForExistence(timeout: 5), "the control's row")
        row.tap()
        let wanted = ProcessInfo.processInfo.environment["HF_TILE"] ?? ""
        let choice = wanted.isEmpty ? app.cells.buttons.firstMatch : app.buttons[wanted]
        XCTAssertTrue(choice.waitForExistence(timeout: 15), "the server's scenes and scripts")
        shot("settings-2-scenes")
        choice.tap()
        sleep(1)
        shot("settings-3-chosen")
    }

    private func openWhere() {
        app.launchArguments += ["-hf.debug.settings", "YES"]
        app.launch()
        let row = app.descendants(matching: .any)["where-row"].firstMatch
        for _ in 0..<8 where !(row.exists && row.isHittable) { app.swipeUp() }
        XCTAssertTrue(row.waitForExistence(timeout: 20), "Home or away, in the settings")
        row.tap()
        XCTAssertTrue(app.switches["where-on"].waitForExistence(timeout: 10), "its page")
    }

    /// The switch itself is at the trailing end of its row.
    private func flip(_ id: String) {
        let row = app.switches[id].firstMatch
        for _ in 0..<4 where !row.isHittable { app.swipeUp() }
        row.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.5)).tap()
    }

    /// Home or away (#400), step 1: turned on from the home network, with no
    /// question from iOS.
    func testHomeOrAwayFromTheNetwork() {
        openWhere()
        XCTAssertEqual(app.switches["where-on"].value as? String, "0", "off until it is turned on")
        shot("where-1-off")
        flip("where-on")
        let state = app.staticTexts["where-state"]
        XCTAssertTrue(state.waitForExistence(timeout: 20), "on")
        sleep(2)
        shot("where-2-on")
        XCTAssertFalse(springboard.alerts.firstMatch.exists, "no permission asked")
    }

    /// Steps 2 and 3, with the simulator at the place called home
    /// (`xcrun simctl location <id> set lat,lon`): While Using, then Always.
    func testHomeOrAwayFromTheLocation() {
        openWhere()
        if app.switches["where-on"].value as? String == "0" { flip("where-on") }
        let here = app.buttons["where-here"]
        XCTAssertTrue(here.waitForExistence(timeout: 20))
        for _ in 0..<4 where !here.isHittable { app.swipeUp() }
        here.tap()
        let using = springboard.alerts.buttons["Allow While Using App"]
        XCTAssertTrue(using.waitForExistence(timeout: 10), "iOS asks, While Using first")
        shot("where-3-while-using")
        using.tap()
        XCTAssertTrue(app.staticTexts["where-place-on"].waitForExistence(timeout: 30), "the place is kept")
        shot("where-4-place")
        flip("where-closed")
        let always = springboard.alerts.buttons["Change to Always Allow"]
        XCTAssertTrue(always.waitForExistence(timeout: 10), "iOS asks again, for Always")
        shot("where-5-always")
        always.tap()
        sleep(3)
        XCTAssertEqual(app.switches["where-closed"].value as? String, "1")
        shot("where-6-closed-on")
    }

    /// Off again: one tap, and the server holds nothing (check it there).
    func testHomeOrAwayTurnedOff() {
        openWhere()
        XCTAssertEqual(app.switches["where-on"].value as? String, "1")
        shot("where-7-before-off")
        flip("where-on")
        sleep(3)
        XCTAssertEqual(app.switches["where-on"].value as? String, "0")
        XCTAssertFalse(app.buttons["where-here"].exists)
        shot("where-8-off")
    }

    /// The Home Screen's widget gallery, as far as a script can drive it: the
    /// app's widgets with this person's data, and each one added.
    func testWidgetGalleryAndPlacing() {
        XCUIDevice.shared.press(.home)
        sleep(1)
        XCUIDevice.shared.press(.home)
        let empty = springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.12, dy: 0.825))
        empty.press(forDuration: 1.6)
        sleep(1)
        shot("widgets-0-edit")
        let edit = system("Edit")
        if edit.waitForExistence(timeout: 5) {
            edit.tap()
            let add = system("Add Widget")
            XCTAssertTrue(add.waitForExistence(timeout: 5))
            add.tap()
        } else {
            // iOS 16 and 17: a plus in the corner.
            let plus = system("Add Widget")
            XCTAssertTrue(plus.waitForExistence(timeout: 5))
            plus.tap()
        }
        let search = springboard.searchFields.firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 10), "the widget gallery")
        search.tap()
        search.typeText("Homeframe")
        sleep(2)
        shot("widgets-1-search")
        let found = springboard.collectionViews.cells.containing(
            NSPredicate(format: "label CONTAINS[c] 'Homeframe'")).firstMatch
        XCTAssertTrue(found.waitForExistence(timeout: 10), "Homeframe is in the gallery")
        found.tap()
        let count = Int(ProcessInfo.processInfo.environment["HF_WIDGETS"] ?? "") ?? 3
        for page in 1...count {
            sleep(2)
            shot("widgets-2-gallery-\(page)")
            if page < count { springboard.swipeLeft() }
        }
        let place = system("Add Widget")
        if place.waitForExistence(timeout: 5) {
            place.tap()
            sleep(2)
            let done = system("Done")
            if done.waitForExistence(timeout: 5) { done.tap() }
            sleep(3)
            shot("widgets-3-placed")
        }
    }

    /// iOS 17 and later: a chore ticked on the chores widget (`HF_CHORE`, its name).
    func testTickAChoreOnTheWidget() {
        XCUIDevice.shared.press(.home)
        let name = ProcessInfo.processInfo.environment["HF_CHORE"] ?? ""
        let chore = springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch
        XCTAssertTrue(chore.waitForExistence(timeout: 15), "the chore is on the widget")
        shot("chores-1-before")
        chore.tap()
        sleep(6)
        shot("chores-2-ticked")
    }

    /// iOS 17 and later: a favorite (#400) pressed on a favorites widget (`HF_FAVORITE`, its name).
    func testPressAFavoriteOnTheWidget() {
        XCUIDevice.shared.press(.home)
        let name = ProcessInfo.processInfo.environment["HF_FAVORITE"] ?? ""
        let favorite = springboard.buttons.matching(
            NSPredicate(format: "label BEGINSWITH %@", name + ", ")).firstMatch
        XCTAssertTrue(favorite.waitForExistence(timeout: 15), "the favorite is on the widget")
        let before = favorite.label
        shot("favorites-1-before")
        favorite.tap()
        sleep(6)
        shot("favorites-2-pressed")
        XCTAssertNotEqual(favorite.label, before, "its state follows")
    }

    /// iOS 18 and later: the control added to Control Center and pressed
    /// (`HF_CONTROL`: the Quick add one, by its label).
    func testAddTheControlAndPressIt() {
        XCUIDevice.shared.press(.home)
        let corner = springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.0))
        corner.press(forDuration: 0.1, thenDragTo: springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.7, dy: 0.6)))
        sleep(2)
        shot("control-1-control-center")
        springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.93)).press(forDuration: 1.6)
        sleep(1)
        shot("control-1b-edit")
        let add = system("Add a Control")
        XCTAssertTrue(add.waitForExistence(timeout: 8), "Control Center's edit mode")
        add.tap()
        let search = springboard.searchFields.firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 8), "the controls gallery")
        search.tap()
        search.typeText("Homeframe")
        sleep(2)
        shot("control-2-gallery")
        // `HF_CONTROL`: which control, by a word of its label ("Quick add"); else the scene's.
        let wanted = ProcessInfo.processInfo.environment["HF_CONTROL"] ?? ""
        let offered = wanted.isEmpty
            ? NSPredicate(format: "label CONTAINS[c] 'Goodnight' OR label CONTAINS[c] 'Homeframe scene'")
            : NSPredicate(format: "label CONTAINS[c] %@", wanted)
        let ours = springboard.descendants(matching: .any).matching(offered).firstMatch
        XCTAssertTrue(ours.waitForExistence(timeout: 8), "the Homeframe control is offered")
        ours.tap()
        sleep(2)
        // The Favorite control (#400) asks which at once (`HF_FAVORITE`, its name).
        let favorite = ProcessInfo.processInfo.environment["HF_FAVORITE"] ?? ""
        if !favorite.isEmpty {
            shot("control-2b-choose")
            springboard.descendants(matching: .any).matching(
                NSPredicate(format: "label CONTAINS 'Choose'")).allElementsBoundByIndex.last?.tap()
            sleep(2)
            shot("control-2c-list")
            let choice = springboard.staticTexts.matching(NSPredicate(format: "label == %@", favorite)).firstMatch
            XCTAssertTrue(choice.waitForExistence(timeout: 10), "the favorites to choose from")
            choice.tap()
            sleep(1)
            shot("control-2d-chosen")
            // Away from the card: back to Control Center's edit mode.
            springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.9)).tap()
            sleep(2)
        }
        shot("control-3-added")
        // Leave edit mode, then press the control.
        springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.97)).tap()
        sleep(1)
        let control = springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label CONTAINS[c] %@",
                        !favorite.isEmpty ? favorite : wanted.isEmpty ? "Goodnight" : wanted)).firstMatch
        if control.waitForExistence(timeout: 5) {
            control.tap()
            sleep(4)
            shot("control-4-pressed")
        }
    }

    /// iOS 18 and later: a control already in Control Center pressed
    /// (`HF_CONTROL`, a word of its label), and what is in front after it.
    func testPressTheControl() {
        XCUIDevice.shared.press(.home)
        let corner = springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.0))
        corner.press(forDuration: 0.1, thenDragTo: springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.7, dy: 0.6)))
        sleep(2)
        let wanted = ProcessInfo.processInfo.environment["HF_CONTROL"] ?? "Goodnight"
        let control = springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label CONTAINS[c] %@", wanted)).firstMatch
        XCTAssertTrue(control.waitForExistence(timeout: 5), "the control is in Control Center")
        control.tap()
        sleep(4)
        shot("control-5-after-press")
    }

    /// Their own PIN behind Face ID (#400), on a switch the board guards with a
    /// PIN (`HF_SWITCH`, its name; `HF_PIN`, theirs). Typed once, kept when they
    /// say so, then used by Face ID. Enroll a face first and keep matching it
    /// from the Mac while this runs: `xcrun simctl spawn <id> notifyutil -s
    /// com.apple.BiometricKit.enrollmentChanged 1`, `-p` the same, then `-p
    /// com.apple.BiometricKit_Sim.pearl.match` (or `.nomatch`) every 2 seconds. `HF_FACE=no`: the face
    /// is never theirs, so the kept PIN stays where it is and nothing is sent.
    func testAPinByFaceID() {
        let environment = ProcessInfo.processInfo.environment
        let name = environment["HF_SWITCH"] ?? "", pin = environment["HF_PIN"] ?? ""
        app.launch()
        let board = app.webViews.firstMatch
        XCTAssertTrue(board.waitForExistence(timeout: 20))
        // A board at rest is woken first.
        sleep(4)
        board.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.02)).tap()
        sleep(3)
        shot("pin-0-board")
        let toggle = board.switches.matching(NSPredicate(format: "label CONTAINS[c] %@", name)).firstMatch
        XCTAssertTrue(toggle.waitForExistence(timeout: 30), "the guarded switch")
        let face = board.buttons["Use Face ID"]
        toggle.tap()
        let field = board.secureTextFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 10), "the house asks for the PIN")
        if environment["HF_FACE"] == "no" {
            XCTAssertTrue(face.waitForExistence(timeout: 5), "Face ID is offered beside the field")
            face.tap()
            sleep(6)
            shot("pin-7-not-them")
            springboard.buttons["Cancel"].firstMatch.tapIfThere()
            sleep(2)
            shot("pin-8-still-asked")
            XCTAssertTrue(field.exists, "nothing was sent: the PIN is still asked for")
            return
        }
        XCTAssertFalse(face.waitForExistence(timeout: 2), "nothing is kept yet")
        field.tap()
        field.typeText(pin)
        shot("pin-1-typed")
        board.buttons["Confirm"].tap()
        let offer = app.alerts.buttons["Use Face ID"]
        XCTAssertTrue(offer.waitForExistence(timeout: 10), "the app asks, after the right PIN")
        shot("pin-2-offer")
        offer.tap()
        sleep(1)
        let system = springboard.alerts.buttons.matching(
            NSPredicate(format: "label == 'Allow' OR label == 'OK'")).firstMatch
        if system.waitForExistence(timeout: 4) { shot("pin-3-ios-asks"); system.tap() }
        sleep(6)
        toggle.tap()
        XCTAssertTrue(face.waitForExistence(timeout: 10), "Use Face ID, beside the field")
        shot("pin-4-face-offered")
        face.tap()
        XCTAssertTrue(field.waitForNonExistence(timeout: 20), "the PIN went to the server")
        XCTAssertFalse(app.alerts.firstMatch.waitForExistence(timeout: 3), "and is not offered again")
        shot("pin-5-done")
    }

    /// Siri and Shortcuts (#400): the app's shortcuts are in the Shortcuts app
    /// with nothing set up, and one turns a favorite (`HF_FAVORITE`) off.
    func testAShortcutUsesAFavorite() {
        let shortcuts = XCUIApplication(bundleIdentifier: "com.apple.shortcuts")
        shortcuts.launch()
        for name in ["Continue", "Get Started"] where shortcuts.buttons[name].waitForExistence(timeout: 3) {
            shortcuts.buttons[name].tap()
        }
        shortcuts.navigationBars.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'Create' OR label CONTAINS[c] 'Add' OR label CONTAINS[c] 'New'")).firstMatch.tap()
        let search = shortcuts.searchFields.firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 10), "a new shortcut's actions")
        search.tap()
        search.typeText("Homeframe")
        sleep(3)
        shot("shortcuts-1")
        shortcuts.descendants(matching: .any).matching(
            NSPredicate(format: "label BEGINSWITH 'Turn off a favorite'")).firstMatch.tap()
        sleep(2)
        shot("shortcuts-2")
        // Run with none filled in: it asks which, from the server's list.
        shortcuts.coordinate(withNormalizedOffset: CGVector(dx: 0.845, dy: 0.937)).tap()
        sleep(4)
        shot("shortcuts-3")
        let name = ProcessInfo.processInfo.environment["HF_FAVORITE"] ?? ""
        let asked = NSPredicate(format: "label == %@", name)
        let choice = [springboard, shortcuts].map { $0.descendants(matching: .any).matching(asked).firstMatch }
            .first { $0.waitForExistence(timeout: 4) }
        XCTAssertNotNil(choice, "the favorites to choose from")
        choice?.tap()
        sleep(4)
        shot("shortcuts-4")
    }

    /// The Home Screen as it is (after widgets were placed).
    func testHomeScreen() {
        XCUIDevice.shared.press(.home)
        sleep(4)
        shot(ProcessInfo.processInfo.environment["HF_NAME"] ?? "home")
    }
}

private extension XCUIElement {
    func tapIfThere() {
        if waitForExistence(timeout: 3) { tap() }
    }
}
