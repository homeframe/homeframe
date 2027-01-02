import XCTest
@testable import HomeframeTV

/// Games with phones as controllers (#355) on an Apple TV: the server's game
/// screen address, the states the web screen draws from, the words, a drawing.
final class GamesEntryTests: XCTestCase {
    private let hub = "http://192.168.0.20:8443"

    func testTheAnswerNamesTheGameScreenOnTheTVsOwnServer() throws {
        let answer = J(["id": 3, "ok": true, "url": " http://192.168.0.20:8080/games/screen?ticket=abc123 "] as [String: Any])
        let entry = try XCTUnwrap(Games.entry(Games.url(answer), hub: hub))
        XCTAssertEqual(entry.origin, "http://192.168.0.20:8080")
        XCTAssertEqual(entry.ticket, "abc123")
        XCTAssertEqual(entry.passURL?.absoluteString, "http://192.168.0.20:8080/api/games/screens")
        XCTAssertEqual(entry.socketURL?.absoluteString, "ws://192.168.0.20:8080/api/games/ws")
        XCTAssertEqual(entry.joinURL("s3cr+t/x"), "http://192.168.0.20:8080/play?j=s3cr%2Bt%2Fx")
        XCTAssertEqual(entry.shortAddress, "192.168.0.20:8080/play")
    }

    func testAnythingElseIsRefusedAsAndroidTVRefusesIt() {
        func entry(_ url: String) -> GameEntry? { Games.entry(URL(string: url), hub: hub) }
        XCTAssertNil(entry("http://elsewhere.example:8080/games/screen?ticket=t"), "another host")
        XCTAssertNil(entry("http://192.168.0.20:8080/games/screenx?ticket=t"), "another page")
        XCTAssertNil(entry("http://192.168.0.20:8080/play?ticket=t"))
        XCTAssertNil(entry("ftp://192.168.0.20/games/screen?ticket=t"))
        XCTAssertNil(entry("http://hub@192.168.0.20:8080/games/screen?ticket=t"), "a user part")
        XCTAssertNil(entry("http://192.168.0.20:8080/games/screen"), "no ticket")
        XCTAssertNil(Games.url(J(["ok": false, "error": "Games are off"] as [String: Any])))
        XCTAssertNil(Games.url(nil))
        // An https server: a wss socket.
        XCTAssertEqual(Games.entry(URL(string: "https://screens.example.com/games/screen?ticket=t"),
                                   hub: "https://Screens.example.com")?.socketURL?.absoluteString,
                       "wss://screens.example.com/api/games/ws")
    }

    func testRetriesSlowDownAndSomeClosesAreFinal() {
        XCTAssertEqual((0..<7).map(Games.retry), [0.5, 1, 2, 5, 10, 10, 10])
        XCTAssertTrue(Games.finalCloses.isSuperset(of: [4401, 4410]))
        XCTAssertFalse(Games.finalCloses.contains(1006))
    }

    func testWhereGamesCountAsTVTimeTheKidTimeScreenComesFirst() {
        let block = J(text: """
        {"on": true, "viewer": "robin", "people": [{"id": "robin", "name": "Robin", "limited": true, "open": true,
         "gate_open": true, "left_s": 0}], "day": "2026-12-31"}
        """)
        let up = KidTimeInfo(block)
        XCTAssertFalse(Games.mayOpen(countsAsTV: true, kidTime: up, nowMs: 1))
        XCTAssertTrue(Games.mayOpen(countsAsTV: false, kidTime: up, nowMs: 1), "the house doesn't count them")
        XCTAssertTrue(Games.mayOpen(countsAsTV: true, kidTime: nil, nowMs: 1), "a TV that doesn't ask")
        let nobody = KidTimeInfo(J(text: #"{"on": true, "viewer": "", "people": [], "day": "2026-12-31"}"#))
        XCTAssertFalse(Games.mayOpen(countsAsTV: true, kidTime: nobody, nowMs: 1), "who's watching first")
    }
}

final class GameScreenTests: XCTestCase {
    private let idle = J(text: """
    {"type": "idle", "games": [
      {"id": "quiz", "offered": true, "options": {"level": [2, 1, 3, 4], "subject": ["both", "math", "spelling"], "count": [10, 5, 15]}},
      {"id": "photos", "offered": false, "why": "no_photos", "options": {"count": [8, 5, 12], "ask": ["both", "year", "place"]}},
      {"id": "chess", "offered": true, "options": {}}]}
    """)

    func testTheCatalogIsWhatThisAppCanDraw() {
        var screen = GameScreen()
        XCTAssertEqual(screen.stage, .waiting)
        screen.take(idle)
        XCTAssertEqual(screen.games?.map(\.id), ["quiz", "photos"])
        XCTAssertEqual(screen.stage, .pick)
        let quiz = screen.games![0]
        XCTAssertEqual(quiz.options.map(\.key), ["subject", "count", "level"], "the web screen's order")
        XCTAssertEqual(screen.games![1].why, "no_photos")
        XCTAssertFalse(screen.games![1].offered)
    }

    func testPickingChoosingAndOpening() throws {
        var screen = GameScreen()
        screen.take(idle)
        screen.failed = "not_here"
        screen.pick("quiz")
        XCTAssertEqual(screen.failed, "", "a new pick clears the last refusal")
        guard case .setup(let offer) = screen.stage else { return XCTFail("setup") }
        let level = try XCTUnwrap(offer.options.first { $0.key == "level" })
        XCTAssertEqual(screen.choice(level)?.text, "2", "the first is the server's default")
        screen.chosen["level"] = level.values[2]
        let open = try XCTUnwrap(screen.openMessage())
        XCTAssertEqual(JSONText.encode(open), #"{"game":"quiz","options":{"level":3},"type":"open"}"#)
        screen.back()
        XCTAssertEqual(screen.stage, .pick)
    }

    func testStatesRefusalsAndTheEnd() {
        var screen = GameScreen()
        screen.take(idle)
        screen.pick("quiz")
        screen.take(J(text: """
        {"type": "state", "session": {"id": "g1", "game": "trivia", "phase": "lobby", "code": "AC3DE", "join": "xyz",
          "players": [{"id": "p1", "name": "Robin", "score": 2, "here": true, "colour": "#3b82f6"},
                      {"id": "p2", "name": "Guest Ann", "guest": true, "score": 5}],
          "paid": {"p1": {"points": 3}}, "error": "no_players"}, "view": null}
        """))
        XCTAssertNil(screen.picked)
        XCTAssertEqual(screen.stage, .lobby)
        XCTAssertEqual(screen.error, "no_players")
        let session = screen.session!
        XCTAssertEqual(session.ranked.map(\.name), ["Guest Ann", "Robin"])
        XCTAssertEqual(session.paid, [GamePaid(id: "p1", points: 3, minutes: 0)])
        XCTAssertEqual(session.players[0].initial, "R")
        screen.take(J(text: #"{"type": "refused", "code": "members_only"}"#))
        XCTAssertEqual(screen.error, "no_players", "the game's own error first")
        screen.take(J(text: #"{"type": "ended"}"#))
        XCTAssertNil(screen.session)
        XCTAssertEqual(screen.error, "members_only")
        screen.linked(nil)
        XCTAssertEqual(screen.error, "failed")
        XCTAssertEqual(screen.link, .open)
    }

    func testATieKeepsTheOrderTheyJoinedIn() {
        let session = GameSession(J(text: """
        {"players": [{"id": "a", "name": "A", "score": 1}, {"id": "b", "name": "B", "score": 3}, {"id": "c", "name": "C", "score": 1}]}
        """))
        XCTAssertEqual(session.ranked.map(\.id), ["b", "a", "c"])
    }
}

final class GameWordsTests: XCTestCase {
    func testTheWebCatalogsWordsAreHereWithTheirPlaces() {
        XCTAssertEqual(GameWords.t("games.pick"), "Pick a game")
        XCTAssertEqual(GameWords.t("games.join.code", ["address": "hub:8080/play", "code": "AC3DE"]),
                       "Or open hub:8080/play and type AC3DE")
        XCTAssertEqual(GameWords.plural("games.players", 0, ["count": "0"]), "Nobody has joined yet")
        XCTAssertEqual(GameWords.plural("games.players", 1), "1 player")
        XCTAssertEqual(GameWords.plural("games.players", 3), "3 players")
        XCTAssertEqual(GameWords.plural("games.paidMinutes", 15, ["name": "Robin"]), "Robin earned 15 minutes of TV")
        XCTAssertEqual(GameWords.plural("games.trivia.left", 1), "1 second")
    }

    func testEveryWordTheScreenSaysIsInTheCatalog() {
        var keys = ["games.title", "games.pick", "games.notHere", "games.why.no_photos", "games.level", "games.open",
                    "games.back", "games.join.scan", "games.join.code", "games.join.qr", "games.players",
                    "games.players.zero", "games.guest", "games.away", "games.start", "games.next", "games.finish",
                    "games.end", "games.again", "games.connecting", "games.lost", "games.results", "games.points",
                    "games.paidPoints", "games.paidMinutes", "games.quiz.progress", "games.quiz.right",
                    "games.quiz.done", "games.quiz.mathOnly", "games.trivia.question", "games.trivia.left",
                    "games.trivia.answered", "games.trivia.credit", "games.photos.q.year", "games.photos.q.place",
                    "games.photos.photo", "games.sketch.turn", "games.sketch.choosing", "games.sketch.drawer",
                    "games.sketch.drawing", "games.sketch.letters", "games.sketch.guessed", "games.sketch.itWas",
                    "games.sketch.drawerGained", "games.sketch.nobody"]
        for game in Games.drawn { keys += ["games.\(game).name", "games.\(game).about"] }
        for kind in GameViews.triviaKinds { keys.append("games.trivia.q.\(kind)") }
        for (key, values) in ["subject": ["both", "math", "spelling"], "mix": ["both", "house", "general"],
                              "ages": ["family", "kids"], "words": ["family", "kids"], "answers": ["type", "pick"],
                              "ask": ["both", "year", "place"]] {
            keys.append("games.setup.\(key)")
            keys += values.map { "games.setup.\(key).\($0)" }
        }
        keys += ["count", "level", "seconds", "rounds"].map { "games.setup.\($0)" }
        keys += ["no_players", "no_questions", "members_only", "not_here", "unknown_game", "bad_options", "failed",
                 "too_few", "no_photos", "no_places"].map { "games.error.\($0)" }
        for key in keys { XCTAssertTrue(GameWords.has(key), key) }
        for language in ["ar", "de", "sv"] {
            let words = Bundle.main.path(forResource: language, ofType: "lproj").flatMap(Bundle.init(path:))
            XCTAssertNotNil(words, language)
            if let words { for key in keys { XCTAssertTrue(GameWords.has(key, bundle: words), language + ": " + key) } }
        }
    }

    func testGermanAndSwedishCounts() throws {
        let german = try XCTUnwrap(Bundle.main.path(forResource: "de", ofType: "lproj").flatMap(Bundle.init(path:)))
        let de = Locale(identifier: "de_DE")
        XCTAssertEqual(GameWords.plural("games.points", 1, bundle: german, locale: de), "1 Punkt")
        XCTAssertEqual(GameWords.plural("games.points", 2, bundle: german, locale: de), "2 Punkte")
        let swedish = try XCTUnwrap(Bundle.main.path(forResource: "sv", ofType: "lproj").flatMap(Bundle.init(path:)))
        let sv = Locale(identifier: "sv_SE")
        XCTAssertEqual(GameWords.plural("games.points", 1, bundle: swedish, locale: sv), "1 poäng")
        XCTAssertEqual(GameWords.plural("games.points", 2, bundle: swedish, locale: sv), "2 poäng")
    }

    func testArabicCountsTakeArabicPlurals() throws {
        let arabic = try XCTUnwrap(Bundle.main.path(forResource: "ar", ofType: "lproj").flatMap(Bundle.init(path:)))
        let ar = Locale(identifier: "ar")
        XCTAssertEqual(GameWords.plural("games.points", 1, bundle: arabic, locale: ar), "نقطة واحدة")
        XCTAssertEqual(GameWords.plural("games.points", 2, bundle: arabic, locale: ar), "نقطتان")
        XCTAssertEqual(GameWords.plural("games.players", 0, bundle: arabic, locale: ar), "لم ينضم أحد بعد")
    }

    func testAnswersAreSaidAsTheWebSaysThem() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = Locale(identifier: "en_US")
        let months = J(text: #"{"kind": "birthdayMonth", "months": true, "options": [3, 11]}"#)
        XCTAssertEqual(GameViews.answer(months, months["options"].array[0], calendar: calendar), "March")
        let year = J(text: #"{"kind": "year", "options": [2019]}"#)
        XCTAssertEqual(GameViews.answer(year, year["options"].array[0], photos: true), "2019")
        let place = J(text: #"{"kind": "place", "options": ["Lisbon"]}"#)
        XCTAssertEqual(GameViews.answer(place, place["options"].array[0], photos: true), "Lisbon")
        let names = J(text: #"{"kind": "mostChores", "options": ["Robin", 4]}"#)
        XCTAssertEqual(GameViews.answer(names, names["options"].array[0]), "Robin")
        XCTAssertEqual(GameViews.answer(names, names["options"].array[1]), "4")
    }

    func testQuestionsCreditsAndBlanks() {
        XCTAssertEqual(GameViews.triviaQuestion(J(text: #"{"kind": "lightsIn", "params": {"room": "Den"}}"#)),
                       "How many lights are in Den?")
        XCTAssertEqual(GameViews.triviaQuestion(J(text: #"{"kind": "general", "text": "Which planet is red?"}"#)),
                       "Which planet is red?")
        XCTAssertEqual(GameViews.triviaQuestion(J(text: #"{"kind": "newKind"}"#)), "")
        XCTAssertEqual(GameViews.credit(J(text: """
        {"kind": "general", "credit": {"source": "Open Trivia set", "url": "https://example.org/set", "license": "CC BY-SA 4.0"}}
        """)), "Question from the Open Trivia set (example.org/set), CC BY-SA 4.0")
        XCTAssertNil(GameViews.credit(J(text: #"{"kind": "roomCount"}"#)))
        XCTAssertEqual(GameViews.pattern(["c", "_", "t", " ", "_"]), "c _ t \u{2003} _")
        XCTAssertEqual(GameViews.optionWords("subject", GameValue(J("math"))), "Math")
        XCTAssertEqual(GameViews.optionWords("level", GameValue(J(3))), "Level 3")
        let session = GameSession(J(text: #"{"photos": "/api/games/photos/g1/{n}?k=key"}"#))
        XCTAssertEqual(GameViews.photoPath(session, J(text: #"{"photo": 2}"#)), "/api/games/photos/g1/2?k=key")
        XCTAssertNil(GameViews.photoPath(session, J(text: #"{"photo": "2"}"#)))
    }
}

final class InkTests: XCTestCase {
    func testPointsDecodeAsInkJSEncodesThem() {
        // ink.js encodePoint(0.5, 0.25): x 2048 → "gA", y 768 → "MA".
        let points = Ink.points("gAMA" + "AAAA" + "!!!!" + "__")
        XCTAssertEqual(points, [CGPoint(x: 0.5, y: 0.25), CGPoint(x: 0, y: 0)])
        let lines = Ink.lines(J(text: #"[[2, 0, "gAMA"], [99, 9, "AAAA"], ["bad"]]"#))
        XCTAssertEqual(lines.count, 2)
        XCTAssertEqual(lines[0].ink, 2)
        XCTAssertEqual(lines[1].ink, 1, "an ink it doesn't know is black")
        XCTAssertEqual(lines[1].width, 1)
    }
}

/// The line to a game: the ticket for a pass, the pass in the first frame, a final close.
@MainActor
final class GameLinkTests: XCTestCase {
    final class Socket: GameSocket, @unchecked Sendable {
        private let lock = NSLock()
        private var lines: AsyncStream<String>.Iterator
        private var incoming: AsyncStream<String>.Continuation!
        private(set) var sentLines: [String] = []
        var closeCode = 0

        init() {
            var made: AsyncStream<String>.Continuation!
            let stream = AsyncStream<String> { made = $0 }
            incoming = made
            lines = stream.makeAsyncIterator()
        }

        func say(_ text: String) { incoming.yield(text) }
        func hangUp(_ code: Int) { closeCode = code; incoming.finish() }
        func send(_ text: String) async throws { lock.lock(); sentLines.append(text); lock.unlock() }
        func receive() async throws -> String {
            guard let line = await lines.next() else { throw URLError(.networkConnectionLost) }
            return line
        }
        func close() {}
    }

    struct PassServer: Transport {
        let status: Int
        func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
            let body = J(data: request.httpBody ?? Data())
            precondition(request.url?.path == "/api/games/screens" && body["ticket"].str == "t1")
            precondition(request.value(forHTTPHeaderField: "x-device-token") == nil, "no TV key on the web port")
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
            return (Data(#"{"token": "pass-1"}"#.utf8), response)
        }
    }

    private func until(_ ok: @escaping () -> Bool) async {
        for _ in 0..<200 where !ok() { try? await Task.sleep(nanoseconds: 10_000_000) }
    }

    func testTheTicketBecomesAPassAndThePassTheFirstFrame() async {
        let socket = Socket()
        var dialed: [URL] = []
        let link = GameLink(transport: PassServer(status: 200), connect: { dialed.append($0); return socket }, sleep: { _ in })
        await link.start(GameEntry(origin: "http://10.0.0.2:8080", ticket: "t1"))
        XCTAssertTrue(link.started)
        await until { !socket.sentLines.isEmpty }
        XCTAssertEqual(dialed.map(\.absoluteString), ["ws://10.0.0.2:8080/api/games/ws"])
        XCTAssertEqual(socket.sentLines.first, #"{"screen":"pass-1","type":"hello"}"#)
        socket.say(#"{"type": "idle", "games": [{"id": "sketch", "offered": true}]}"#)
        await until { link.screen.games != nil }
        XCTAssertEqual(link.screen.stage, .pick)
        link.send(["type": "start"])
        await until { socket.sentLines.count == 2 }
        XCTAssertEqual(socket.sentLines.last, #"{"type":"start"}"#)
        socket.hangUp(4410)
        await until { link.screen.error == "failed" }
        XCTAssertEqual(link.screen.error, "failed", "the game is gone: no retry")
        XCTAssertEqual(dialed.count, 1)
        link.stop()
    }

    func testARefusedTicketSaysGamesCouldNotOpen() async {
        let link = GameLink(transport: PassServer(status: 401), connect: { _ in Socket() }, sleep: { _ in })
        await link.start(GameEntry(origin: "http://10.0.0.2:8080", ticket: "t1"))
        XCTAssertTrue(link.failed)
        let none = GameLink(transport: PassServer(status: 200), connect: { _ in Socket() }, sleep: { _ in })
        await none.start(nil)
        XCTAssertTrue(none.failed)
    }
}
