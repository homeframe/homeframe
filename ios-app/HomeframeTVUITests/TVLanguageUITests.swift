import XCTest

/// The Apple TV app's screens in another language, a picture of each, to look
/// for words that do not fit: `TEST_RUNNER_HF_LANG` (`de`, `sv`, `ar`),
/// `TEST_RUNNER_HF_SHOTS`, and `TEST_RUNNER_HF_NAME` in front of the pictures'
/// names. `TEST_RUNNER_HF_SCREENS` names the screens (`TVScreen.named`, split
/// by commas; empty is the home screen). Expects the app paired, with the demo
/// house or `tools/tv-standin.py`.
final class TVLanguageUITests: XCTestCase {
    private let app = XCUIApplication()
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    private func shot(_ name: String) {
        let image = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        guard let folder = env["HF_SHOTS"] else { return }
        let file = (env["HF_NAME"] ?? env["HF_LANG"] ?? "en") + "-" + name + ".png"
        try? image.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent(file))
    }

    private func launch(_ arguments: [String]) {
        app.terminate()
        app.launchArguments = arguments
        if let language = env["HF_LANG"] { app.launchArguments += ["-AppleLanguages", "(\(language))", "-AppleLocale", language] }
        app.launch()
    }

    func testTheScreens() {
        let screens = (env["HF_SCREENS"] ?? ",lights,cameras,music,brief,lists,settings").components(separatedBy: ",")
        for screen in screens {
            launch(screen.isEmpty ? [] : ["-hf.debug.screen", screen])
            XCTAssertTrue(app.staticTexts.firstMatch.waitForExistence(timeout: 30), screen)
            sleep(4)
            shot("tv-" + (screen.isEmpty ? "home" : screen))
        }
    }

    /// Screens that ask the server when they open, by their tiles on the home screen
    /// (`HF_TILES`: `tile-wifi,tile-watch` or `tile-games`).
    func testTheTiles() {
        for tile in (env["HF_TILES"] ?? "tile-wifi,tile-watch").components(separatedBy: ",") {
            launch([])
            XCTAssertTrue(app.buttons[tile].waitForExistence(timeout: 30), tile)
            sleep(3)
            for _ in 0..<3 { XCUIRemote.shared.press(.down); usleep(450_000) }
            for direction in [XCUIRemote.Button.left, .right] {
                for _ in 0..<8 where !app.buttons[tile].hasFocus { XCUIRemote.shared.press(direction); usleep(450_000) }
            }
            XCTAssertTrue(app.buttons[tile].hasFocus, tile)
            XCUIRemote.shared.press(.select)
            sleep(4)
            shot(tile)
            // One level further in: a game's setup, a channel's answer.
            XCUIRemote.shared.press(.select)
            sleep(3)
            shot(tile + "-in")
        }
    }

    /// The PIN pad: the stand-in server's `who` (Sam's PIN).
    func testThePinPad() throws {
        try XCTSkipUnless(env["HF_KID"] == "who", "needs the server's who scenario")
        launch(["-hf.debug.screen", "kid_time"])
        XCTAssertTrue(app.buttons["kidtime-face-sam"].waitForExistence(timeout: 30))
        for _ in 0..<4 where !app.buttons["kidtime-face-sam"].hasFocus {
            XCUIRemote.shared.press(.right)
            sleep(1)
        }
        XCUIRemote.shared.press(.select)
        XCTAssertTrue(app.buttons["kidtime-pin-ok"].waitForExistence(timeout: 5))
        sleep(1)
        shot("tv-pin")
    }
}
