import XCTest

/// Games with phones as controllers (#355) on an Apple TV, by the remote: the
/// Games tile, the games to pick, a game's choices, the lobby's join code,
/// trivia's question and reveal, the scores, and a drawing. Expects the
/// stand-in server started as `tools/tv-standin.py 18531 games` and
/// `TEST_RUNNER_HF_KID=games`; it pairs with it itself.
final class TVGamesUITests: XCTestCase {
    private let app = XCUIApplication()
    private let remote = XCUIRemote.shared
    private var scenario: String { ProcessInfo.processInfo.environment["HF_KID"] ?? "" }

    override func setUpWithError() throws {
        continueAfterFailure = false
        try XCTSkipUnless(scenario == "games", "needs the server's games scenario")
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

    private func press(_ button: XCUIRemote.Button, _ times: Int = 1) {
        for _ in 0..<times {
            remote.press(button)
            usleep(450_000)
        }
    }

    private var focused: String {
        let element = app.descendants(matching: .any).matching(NSPredicate(format: "hasFocus == true")).firstMatch
        guard element.exists else { return "" }
        return element.identifier.isEmpty ? element.label : element.identifier
    }

    private func walk(to id: String, _ directions: [XCUIRemote.Button] = [.left, .right],
                      file: StaticString = #filePath, line: UInt = #line) {
        for direction in directions {
            var steps = 0
            while focused != id && steps < 10 { press(direction); steps += 1 }
        }
        XCTAssertEqual(focused, id, file: file, line: line)
    }

    private func text(_ words: String) -> XCUIElement {
        app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    private func games() {
        app.launchArguments = ["-hf.debug.server", "http://127.0.0.1:18531", "-hf.debug.skipDiscovery", "YES"]
        app.launch()
        XCTAssertTrue(app.buttons["tile-games"].waitForExistence(timeout: 30), "the home screen has the Games tile")
        sleep(2)
        walk(to: "tile-games")
        press(.select)
        XCTAssertTrue(app.buttons["game-trivia"].waitForExistence(timeout: 10), "the games to pick")
    }

    func testTriviaFromThePickToTheScores() {
        games()
        XCTAssertFalse(app.buttons["game-photos"].isEnabled, "not offered without dated photos")
        XCTAssertTrue(text("Needs at least 3").exists, "and says why")
        shot("games-1-pick")
        walk(to: "game-trivia", [.up, .left, .right])
        press(.select)
        XCTAssertTrue(app.buttons["games-open"].waitForExistence(timeout: 5))
        XCTAssertTrue(text("Questions from").exists, "the game's choices")
        shot("games-2-setup")
        walk(to: "games-open", [.down, .down, .down, .left])
        press(.select)
        XCTAssertTrue(app.otherElements["games-code"].waitForExistence(timeout: 5) || app.images["games-code"].exists
                      || app.descendants(matching: .any)["games-code"].exists, "the code to join")
        XCTAssertTrue(text("AC3DE").exists, "the code to type")
        XCTAssertTrue(text("127.0.0.1:18531/play").exists, "where to type it")
        XCTAssertTrue(text("3 players").exists)
        XCTAssertTrue(text("Phone asleep").exists)
        shot("games-3-lobby")
        walk(to: "games-start", [.down, .left])
        press(.select)
        XCTAssertTrue(text("How many lights are in Kitchen?").waitForExistence(timeout: 5))
        XCTAssertTrue(text("1 of 3 answered").exists)
        XCTAssertTrue(text("12 seconds").exists)
        shot("games-4-question")
        walk(to: "games-next", [.down, .left])
        press(.select)
        XCTAssertTrue(text("+100").waitForExistence(timeout: 5), "who got it")
        shot("games-5-reveal")
        walk(to: "games-next", [.down, .left])
        press(.select)
        XCTAssertTrue(text("Scores").waitForExistence(timeout: 5))
        XCTAssertTrue(text("340 points").exists)
        XCTAssertTrue(text("Sam earned 3 chore points").exists)
        shot("games-6-scores")
        walk(to: "games-back", [.down, .right])
        press(.select)
        XCTAssertTrue(app.buttons["game-trivia"].waitForExistence(timeout: 5), "back to the games")
        press(.menu)
        XCTAssertTrue(app.buttons["tile-games"].waitForExistence(timeout: 5), "Menu goes home")
    }

    func testADrawingOnTheTV() {
        games()
        walk(to: "game-sketch", [.up, .left, .down, .left])
        press(.select)
        XCTAssertTrue(app.buttons["games-open"].waitForExistence(timeout: 5))
        walk(to: "games-open", [.down, .down, .down, .down, .down, .left])
        press(.select)
        XCTAssertTrue(app.buttons["games-start"].waitForExistence(timeout: 5))
        walk(to: "games-start", [.down, .left])
        press(.select)
        XCTAssertTrue(app.descendants(matching: .any)["games-drawing"].waitForExistence(timeout: 5))
        XCTAssertTrue(text("Robin is drawing").exists)
        XCTAssertTrue(text("1 of 2 got it").exists)
        shot("games-7-drawing")
        walk(to: "games-next", [.down, .left])
        press(.select)
        XCTAssertTrue(text("It was: house").waitForExistence(timeout: 5))
        XCTAssertTrue(text("Robin gets +60 for drawing").exists)
        shot("games-8-drawing-reveal")
    }
}
