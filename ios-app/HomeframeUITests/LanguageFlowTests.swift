import XCTest

/// The app's own screens in another language, a picture of each, to look for
/// words that do not fit: run as `PersonalFlowTests` is, with
/// `TEST_RUNNER_HF_LANG` (`de`, `sv`, `ar`) and `TEST_RUNNER_HF_SHOTS`, and
/// `TEST_RUNNER_HF_NAME` in front of the pictures' names. The text's size is
/// the simulator's (`xcrun simctl ui <id> content_size accessibility-large`).
final class LanguageFlowTests: XCTestCase {
    private let app = XCUIApplication()
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    override func setUp() { continueAfterFailure = true }

    private func shot(_ name: String) {
        sleep(1)
        let image = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        guard let folder = env["HF_SHOTS"] else { return }
        let file = (env["HF_NAME"] ?? env["HF_LANG"] ?? "en") + "-" + name + ".png"
        try? image.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent(file))
    }

    private func launch(_ arguments: String...) {
        app.terminate()
        app.launchArguments = arguments
        if let language = env["HF_LANG"] { app.launchArguments += ["-AppleLanguages", "(\(language))", "-AppleLocale", language] }
        app.launch()
    }

    private func element(_ id: String) -> XCUIElement { app.descendants(matching: .any)[id].firstMatch }

    /// Where every word is.
    private func places(_ element: XCUIElementSnapshot) -> String {
        (element.elementType == .staticText ? "\(element.frame)" : "") + element.children.map(places).joined()
    }

    /// Scrolls to the end, a picture of each screenful; stops where nothing moves.
    private func all(_ name: String, atMost: Int = 9) {
        var last = ""
        for page in 1...atMost {
            sleep(1)
            let now = (try? app.snapshot()).map(places) ?? ""
            if now == last { return }
            last = now
            shot("\(name)-\(page)")
            app.swipeUp(velocity: .slow)
        }
    }

    /// Before pairing: what the device is for, then the address. Needs no server.
    /// It forgets a pairing, so it runs on a simulator of its own, or first.
    func testTheFirstScreens() {
        launch("-hf.debug.reset", "YES", "-hf.debug.skipDiscovery", "YES", "-hf.debug.quietPermissions", "YES")
        XCTAssertTrue(app.buttons.firstMatch.waitForExistence(timeout: 20))
        all("first-1-use", atMost: 3)
        launch("-hf.debug.reset", "YES", "-hf.debug.use", "personal", "-hf.debug.skipDiscovery", "YES",
               "-hf.debug.quietPermissions", "YES")
        XCTAssertTrue(app.textFields.firstMatch.waitForExistence(timeout: 20))
        all("first-2-address", atMost: 4)
    }

    /// A paired personal app: the settings with their pages, quick add and its kinds, a photo.
    func testThePersonalScreens() {
        launch("-hf.debug.quietPermissions", "YES")
        // The first time after pairing, the app's own question about notifications.
        if app.buttons["notify-later"].waitForExistence(timeout: 8) {
            shot("ask")
            app.buttons["notify-later"].tap()
        }
        launch("-hf.debug.settings", "YES", "-hf.debug.quietPermissions", "YES")
        XCTAssertTrue(element("timers-show").waitForExistence(timeout: 20) || app.navigationBars.firstMatch.exists)
        all("settings")
        for _ in 0..<9 where !(element("where-row").exists && element("where-row").isHittable) { app.swipeDown() }
        if element("where-row").exists {
            element("where-row").tap()
            sleep(2)
            all("where", atMost: 4)
        }

        launch("-hf.debug.quietPermissions", "YES")
        let plus = app.buttons["quick-add"]
        XCTAssertTrue(plus.waitForExistence(timeout: 20), "the board")
        sleep(3)
        shot("board")
        plus.tap()
        XCTAssertTrue(app.textFields["quick-title"].waitForExistence(timeout: 10))
        let kinds = app.segmentedControls.firstMatch.buttons
        for index in 0..<kinds.count {
            kinds.element(boundBy: index).tap()
            shot("quick-\(index + 1)")
        }
        let photo = app.buttons["quick-photo"]
        for _ in 0..<4 where !photo.isHittable { app.swipeUp() }
        photo.tap()
        XCTAssertTrue(app.buttons["photo-choose"].waitForExistence(timeout: 10))
        all("photo", atMost: 3)
    }

    /// A timer already counting at home when the app opens (`TimerFlowTests` starts one
    /// itself): the Dynamic Island, opened, and the Lock Screen.
    func testTheTimerOutsideTheApp() {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        launch()
        XCTAssertTrue(app.buttons["quick-add"].waitForExistence(timeout: 20))
        sleep(8)
        XCUIDevice.shared.press(.home)
        sleep(2)
        shot("timer-1-island")
        springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.03)).press(forDuration: 1.5)
        shot("timer-2-island-open")
        XCUIDevice.shared.press(.home)
        XCUIDevice.shared.perform(NSSelectorFromString("pressLockButton"))
        sleep(2)
        XCUIDevice.shared.press(.home)
        sleep(2)
        shot("timer-3-lock")
    }
}
