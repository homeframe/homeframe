import XCTest

/// "Try a demo house" (Homeframe/Demo), as App Store review meets it: no server,
/// nothing paired. Needs a build with the demo house in it
/// (ios-app/scripts/demo-assets.sh first). Run it with the `HomeframeUITests`
/// scheme; `TEST_RUNNER_HF_SHOTS=/some/folder` keeps a screenshot of each step.
final class DemoFlowTests: XCTestCase {
    private let app = XCUIApplication()

    private func shot(_ name: String) {
        let image = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        guard let folder = ProcessInfo.processInfo.environment["HF_SHOTS"] else { return }
        try? image.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    /// From pairing into the demo house, its board drawn, and Leave demo back to pairing.
    func testTryADemoHouseAndLeave() {
        app.launchArguments = ["-hf.debug.reset", "YES", "-hf.debug.use", "personal",
                               "-hf.debug.skipDiscovery", "YES", "-hf.debug.quietPermissions", "YES"]
        app.launch()
        let tryDemo = app.buttons["demo.try"]
        XCTAssertTrue(tryDemo.waitForExistence(timeout: 20), "Try a demo house, on pairing")
        shot("demo-1-pairing")
        tryDemo.tap()

        let leave = app.buttons["demo.leave"]
        XCTAssertTrue(leave.waitForExistence(timeout: 10), "the demo's label and Leave demo")
        let board = app.webViews.firstMatch
        XCTAssertTrue(board.waitForExistence(timeout: 20), "the demo's web view")
        // The board has drawn: the demo house's thermostat is on every board of it.
        let thermostat = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS[c] %@", "Thermostat")).firstMatch
        XCTAssertTrue(thermostat.waitForExistence(timeout: 45), "the demo board, drawn")
        sleep(3)
        shot("demo-2-board")

        leave.tap()
        XCTAssertTrue(app.buttons["demo.try"].waitForExistence(timeout: 10), "back to pairing")
        shot("demo-3-left")
    }
}
