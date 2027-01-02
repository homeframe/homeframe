import XCTest

/// The house's timers on the phone (#400), driven in a simulator as
/// `PersonalFlowTests` is, against the demo house: the app paired already as
/// someone's own, `TEST_RUNNER_HF_SERVER` and `TEST_RUNNER_HF_TOKEN` (the
/// app's device key) saying how the steps themselves start and stop timers at
/// home. `HF_LANG` and `HF_NAME` choose the phone's language and the pictures' name.
final class TimerFlowTests: XCTestCase {
    private let app = XCUIApplication()
    private let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() { continueAfterFailure = true }

    private func shot(_ name: String) {
        let image = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        guard let folder = env["HF_SHOTS"] else { return }
        try? image.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    private var env: [String: String] { ProcessInfo.processInfo.environment }

    /// The house, asked as this phone: `HF_SERVER` and `HF_TOKEN` (its device key).
    @discardableResult
    private func house(_ path: String, _ body: [String: Any]? = nil) -> [String: Any] {
        var request = URLRequest(url: URL(string: (env["HF_SERVER"] ?? "") + path)!)
        request.setValue(env["HF_TOKEN"] ?? "", forHTTPHeaderField: "X-Panel-Token")
        if let body {
            request.httpMethod = "POST"
            // The server's CSRF check is a cookie and a header that match.
            request.httpShouldHandleCookies = false
            request.setValue("step", forHTTPHeaderField: "X-CSRF-Token")
            request.setValue("hadash_csrf=step", forHTTPHeaderField: "Cookie")
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        }
        let answered = expectation(description: path)
        var said: [String: Any] = [:]
        URLSession.shared.dataTask(with: request) { data, _, _ in
            said = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
            answered.fulfill()
        }.resume()
        wait(for: [answered], timeout: 15)
        return said
    }

    private func timers() -> [[String: Any]] { house("/api/agent/personal/timers")["timers"] as? [[String: Any]] ?? [] }

    private func stopAll() {
        for timer in timers() { house("/api/agent/personal/timers", ["id": timer["id"] ?? "", "action": "cancel"]) }
    }

    private func startAtHome(_ label: String, _ seconds: Int) {
        house("/api/cook/timers", ["slug": "timer", "recipe": "", "step": 0, "key": label, "label": label, "seconds": seconds])
    }

    private func launchIn(_ language: String?) {
        if let language { app.launchArguments += ["-AppleLanguages", "(\(language))"] }
        app.launch()
    }

    private func allowIfAsked() {
        let allow = springboard.alerts.buttons.element(boundBy: 1)
        if allow.waitForExistence(timeout: 8) {
            shot("timer-0-ask")
            allow.tap()
        }
    }

    private func lockAndWake() {
        XCUIDevice.shared.perform(NSSelectorFromString("pressLockButton"))
        sleep(2)
        XCUIDevice.shared.press(.home)
        sleep(2)
    }

    /// Started at the board's own Timers: the question, the Dynamic Island, the
    /// Lock Screen and its buttons. Needs the demo house, and `HF_SERVER` and `HF_TOKEN`.
    func testATimerCountsDownOnTheLockScreen() {
        stopAll()
        let name = env["HF_NAME"] ?? "en"
        launchIn(env["HF_LANG"])
        XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 20))
        sleep(6)
        // The demo house may be resting: a touch wakes its board.
        app.webViews.firstMatch.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.12)).tap()
        sleep(1)
        startAtHome(env["HF_LABEL"] ?? "Pasta", 600)
        allowIfAsked()
        sleep(3)
        shot("timer-\(name)-1-app")
        // Its row on the home tab opens Timers.
        let row = app.webViews.buttons.matching(NSPredicate(format: "label CONTAINS %@", env["HF_LABEL"] ?? "Pasta")).firstMatch
        if row.waitForExistence(timeout: 5) {
            row.tap()
            sleep(2)
            shot("timer-\(name)-1-sheet")
        }
        XCUIDevice.shared.press(.home)
        sleep(2)
        shot("timer-\(name)-2-island")
        springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.03)).press(forDuration: 1.5)
        sleep(1)
        shot("timer-\(name)-3-island-open")
        XCUIDevice.shared.press(.home)
        lockAndWake()
        shot("timer-\(name)-4-lock")
    }

    /// The Lock Screen's buttons, one after the other, each seen at the house.
    func testTheLockScreensButtons() {
        stopAll()
        app.launch()
        sleep(6)
        startAtHome("Pasta", 600)
        allowIfAsked()
        sleep(3)
        lockAndWake()
        func press(_ words: String) {
            let button = springboard.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", words)).firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 8), words)
            button.tap()
            sleep(3)
        }
        press("One more minute")
        XCTAssertGreaterThan(timers().first?["remaining"] as? Int ?? 0, 620)
        press("Pause")
        XCTAssertEqual(timers().first?["state"] as? String, "paused")
        shot("timer-press-paused")
        press("Carry on")
        XCTAssertEqual(timers().first?["state"] as? String, "running")
        press("Stop")
        XCTAssertEqual(timers().count, 0)
        sleep(2)
        shot("timer-press-stopped")
    }

    /// At the end with the app closed: the notification, and the activity that says so.
    /// The house is not heard from in between, as on a real phone with no push.
    func testItSaysWhenTheTimeIsUp() {
        stopAll()
        app.launch()
        sleep(6)
        startAtHome("Eggs", 45)
        allowIfAsked()
        sleep(3)
        XCUIDevice.shared.press(.home)
        sleep(1)
        app.terminate()
        lockAndWake()
        // iOS's own question under an app's first Live Activities.
        let allow = springboard.buttons["Allow"].firstMatch
        if allow.waitForExistence(timeout: 2) { allow.tap() }
        shot("timer-end-1-before")
        let note = springboard.descendants(matching: .any).matching(
            NSPredicate(format: "label CONTAINS %@", "Time’s up: Eggs")).firstMatch
        XCTAssertTrue(note.waitForExistence(timeout: 60), "the notification comes with the app closed")
        shot("timer-end-2-up")
        // iOS draws the activity again once it is stale, when it likes.
        sleep(UInt32(env["HF_STALE_WAIT"] ?? "") ?? 5)
        shot("timer-end-3-up")
        // Stopped at home; the app hears it the next time it opens.
        stopAll()
        app.launch()
        sleep(8)
        lockAndWake()
        shot("timer-end-4-corrected")
        XCTAssertFalse(note.exists, "opening the app takes it all off")
    }

    /// Which timers, in the app's settings.
    func testTimersSettings() {
        app.launchArguments += ["-hf.debug.settings", "YES"]
        launchIn(env["HF_LANG"])
        let row = app.descendants(matching: .any)["timers-show"]
        for _ in 0..<8 where !row.exists || !row.isHittable { sleep(1); app.swipeUp() }
        XCTAssertTrue(row.exists)
        shot("timer-\(env["HF_NAME"] ?? "en")-5-settings")
    }
}
