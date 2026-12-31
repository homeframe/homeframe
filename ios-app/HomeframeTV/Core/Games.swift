import CoreGraphics
import Foundation

/*
 * Games on the TV with phones as controllers (#355), the Android TV app's
 * Games.kt, without the UI (unit-tested).
 *
 * A TV whose config has `games: true` has a Games tile. Opening it asks the
 * server for the game screen (`tv_game` over the TV socket, backend
 * tv/tv_api.py `game_answer`): an address on the server's web port with a
 * one-use ticket. Android TV opens that page in a web view. tvOS has no web
 * view, so this app is the page: it trades the ticket for a screen pass
 * (`POST /api/games/screens`), opens the game socket (`/api/games/ws`) with
 * the pass in its first frame, and draws the shared screen the web page draws
 * (frontend/src/pages/games/screen.js and the games' `shared` views) from the
 * same states. The game itself (its rules, the phones' pages) is the server's.
 */

enum Games {
    /// The TV socket's question for the game screen.
    static let ask = "tv_game"
    /// The one page the server may name: its game screen.
    static let path = "/games/screen"
    /// Waits between tries after the socket drops: quick at first, then every ten seconds (io.js).
    static let retrySeconds: [Double] = [0.5, 1, 2, 5, 10]
    /// Closes that end it: the pass was refused, the feature is off, or the game is gone.
    static let finalCloses: Set<Int> = [4401, 4403, 4404, 4410]
    /// The games this app can draw (catalog.js VIEWS): one the server offers that it can't is not offered.
    static let drawn: Set<String> = ["quiz", "trivia", "sketch", "photos"]
    /// Games that go a question or a turn at a time: Next moves on (the quiz has Finish now).
    static let stepped: Set<String> = ["trivia", "photos", "sketch"]

    /// The page's address in a `tv_answer` to `tv_game`; nil when the server said no or did not answer.
    static func url(_ answer: J?) -> URL? {
        guard let answer, answer["ok"].bool == true else { return nil }
        let text = answer["url"].str.trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? nil : URL(string: text)
    }

    /// Where the game is and the ticket to it, from the page's address: only the
    /// game screen on the TV's own server (`hub`): http(s), the same host (any
    /// port: the web port is not the TV's), the path exactly `path`, a ticket.
    static func entry(_ url: URL?, hub: String) -> GameEntry? {
        guard let url, let want = host(URL(string: hub)), host(url) == want,
              var parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.percentEncodedPath == path,
              let ticket = parts.queryItems?.first(where: { $0.name == "ticket" })?.value,
              !ticket.isEmpty else { return nil }
        parts.percentEncodedPath = ""
        parts.query = nil
        parts.fragment = nil
        guard let origin = parts.string else { return nil }
        return GameEntry(origin: origin, ticket: ticket)
    }

    /// An http(s) address's host, lowercase, with no user part; else nil.
    static func host(_ url: URL?) -> String? {
        guard let url, let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https",
              url.user == nil, url.password == nil,
              let host = url.host?.lowercased(), !host.isEmpty else { return nil }
        return host
    }

    /// The screen pass in the answer to `POST /api/games/screens`.
    static func pass(_ answer: J) -> String? {
        let token = answer["token"].str
        return token.isEmpty ? nil : token
    }

    /// The wait before try `tries` (0 is the first retry).
    static func retry(_ tries: Int) -> Double {
        retrySeconds[min(max(0, tries), retrySeconds.count - 1)]
    }

    /// Opening Games, for TV time (#355): where the house counts games as TV
    /// time, a TV that asks who's watching opens its picker instead until
    /// someone is picked, and says why when the kid's time is up or the chores
    /// come first. This app counts nothing (tvOS lets no app see another).
    static func mayOpen(countsAsTV: Bool, kidTime: KidTimeInfo?, nowMs: Double) -> Bool {
        guard countsAsTV, let kidTime else { return true }
        if kidTime.viewer.isEmpty { return false }
        return KidTimeLogic.card(kidTime, nowMs: nowMs) == .who
    }
}

/// Where a TV's game screen is: the server's web address, and the ticket for a screen pass.
struct GameEntry: Equatable {
    /// "http://192.168.0.20:8080": where phones join, and where the pass and the socket are.
    var origin: String
    var ticket: String

    var passURL: URL? { URL(string: origin + "/api/games/screens") }

    var socketURL: URL? {
        guard var parts = URLComponents(string: origin) else { return nil }
        parts.scheme = parts.scheme?.lowercased() == "https" ? "wss" : "ws"
        parts.percentEncodedPath = "/api/games/ws"
        return parts.url
    }

    /// The address a phone opens to join (io.js `joinUrl`).
    func joinURL(_ secret: String) -> String {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_.!~*'()"))
        return origin + "/play?j=" + (secret.addingPercentEncoding(withAllowedCharacters: allowed) ?? secret)
    }

    /// What a person types the code into: the address without its scheme (io.js `shortAddress`).
    var shortAddress: String {
        var text = origin
        if let range = text.range(of: "://") { text = String(text[range.upperBound...]) }
        while text.hasSuffix("/") { text.removeLast() }
        return text + "/play"
    }

    /// A picture the server named ("/api/games/faces/…"), on the game's server only.
    func url(_ path: String) -> URL? {
        guard path.hasPrefix("/"), !path.hasPrefix("//") else { return nil }
        return URL(string: origin + path)
    }
}

// MARK: - What the server sends the screen

struct GamePlayer: Equatable, Identifiable {
    var id: String
    var name: String
    var guest: Bool
    var colour: String
    /// Their phone is connected.
    var here: Bool
    var score: Int
    /// Their face on the game's server ("/api/games/faces/…"); "" for their initial.
    var photo: String

    init(_ j: J) {
        id = j["id"].str
        name = j["name"].str
        guest = j["guest"].bool ?? false
        colour = j["colour"].str
        here = j["here"].bool ?? false
        score = j["score"].int ?? 0
        photo = j["photo"].str
    }

    /// Their initial, for a face without a picture.
    var initial: String { name.first.map { String($0).uppercased() } ?? "?" }
}

/// One choice of an option (a number or a word), as the server sent it.
struct GameValue: Hashable {
    var text: String
    var number: Double?

    init(_ j: J) {
        number = j.number
        text = number.map { $0 == $0.rounded() ? String(Int($0)) : String($0) } ?? j.str
    }

    /// For the socket: as the server sent it.
    var json: Any { number.map { $0 == $0.rounded() ? Int($0) as Any : $0 as Any } ?? text }
}

struct GameOption: Equatable {
    var key: String
    var values: [GameValue]
}

/// A game the screen may open (the `idle` message's catalog).
struct GameOffer: Equatable, Identifiable {
    var id: String
    var offered: Bool
    var why: String
    var options: [GameOption]

    /// The options in the order the web screen shows them (the server's own order is lost in JSON here).
    static let order = ["subject", "mix", "ages", "words", "answers", "count", "ask", "level", "seconds", "rounds"]

    init(_ j: J) {
        id = j["id"].str
        offered = j["offered"].bool ?? false
        why = j["why"].str
        options = j["options"].object
            .map { GameOption(key: $0.key, values: $0.value.array.map(GameValue.init)) }
            .filter { !$0.values.isEmpty }
            .sorted { a, b in
                let i = Self.order.firstIndex(of: a.key) ?? Self.order.count
                let k = Self.order.firstIndex(of: b.key) ?? Self.order.count
                return i == k ? a.key < b.key : i < k
            }
    }
}

/// What a kid earned in a game.
struct GamePaid: Equatable {
    var id: String
    var points: Int
    var minutes: Int
}

/// The game on this screen (the `state` message's session).
struct GameSession: Equatable {
    var id: String
    var game: String
    /// "lobby", "playing" or "results".
    var phase: String
    var code: String
    /// The join secret in the QR code.
    var join: String
    var players: [GamePlayer]
    var paid: [GamePaid]
    var error: String
    /// The picture of a photos game's question, `{n}` its index; "" for none.
    var photos: String
    /// The quiz's subject as asked ("spelling"), for "math only" when spelling isn't there.
    var subject: String

    init(_ j: J) {
        id = j["id"].str
        game = j["game"].str
        phase = j["phase"].str
        code = j["code"].str
        join = j["join"].str
        players = j["players"].array.map(GamePlayer.init).filter { !$0.id.isEmpty }
        paid = j["paid"].object.map { GamePaid(id: $0.key, points: $0.value["points"].int ?? 0,
                                               minutes: $0.value["minutes"].int ?? 0) }
            .sorted { $0.id < $1.id }
        error = j["error"].str
        photos = j["photos"].str
        subject = j["options"]["subject"].str
    }

    func name(_ id: String) -> String { players.first { $0.id == id }?.name ?? "" }

    /// Players best first; a tie keeps the order they joined in.
    var ranked: [GamePlayer] {
        players.enumerated().sorted { a, b in
            a.element.score == b.element.score ? a.offset < b.offset : a.element.score > b.element.score
        }.map(\.element)
    }
}

/// The shared screen's state, as screen.js keeps it: the catalog, the game,
/// the game's own view, the game picked and its choices, and what went wrong.
struct GameScreen {
    enum Link: Equatable { case connecting, open, lost }

    var link: Link = .connecting
    var games: [GameOffer]?
    var session: GameSession?
    /// The game's own shared view (quiz.py, trivia.py, sketch.py, photos.py `shared`).
    var view = J(nil)
    var picked: String?
    var chosen: [String: GameValue] = [:]
    var failed = ""

    /// What the screen shows.
    enum Stage: Equatable { case waiting, pick, setup(GameOffer), lobby, playing, results }

    var stage: Stage {
        if let session {
            switch session.phase {
            case "lobby": return .lobby
            case "playing": return .playing
            default: return .results
            }
        }
        if let picked, let offer = games?.first(where: { $0.id == picked }) { return .setup(offer) }
        return games == nil ? .waiting : .pick
    }

    /// The error to say: the game's, else the last refusal; "" for none.
    var error: String { session.map(\.error).flatMap { $0.isEmpty ? nil : $0 } ?? failed }

    /// A message from the game socket.
    mutating func take(_ msg: J) {
        switch msg["type"].str {
        case "idle":
            games = msg["games"].array.map(GameOffer.init).filter { Games.drawn.contains($0.id) }
            session = nil
            view = J(nil)
        case "state":
            session = GameSession(msg["session"])
            view = msg["view"]
            picked = nil
        case "refused":
            failed = msg["code"].str
        case "ended":
            session = nil
        default:
            break
        }
    }

    /// The socket's news: it opened, it dropped (and tries again), or it gave up for good.
    mutating func linked(_ next: Link?) {
        guard let next else {
            // Ended: the pass was refused or the game is gone.
            link = .open
            session = nil
            failed = "failed"
            return
        }
        link = next
    }

    mutating func pick(_ id: String) {
        picked = id
        chosen = [:]
        failed = ""
    }

    mutating func back() { picked = nil }

    /// The choice shown for `option`: the one picked, else the first (the server's default).
    func choice(_ option: GameOption) -> GameValue? { chosen[option.key] ?? option.values.first }

    /// The socket message that opens the picked game with its choices.
    func openMessage() -> [String: Any]? {
        guard let picked else { return nil }
        return ["type": "open", "game": picked, "options": chosen.mapValues(\.json)]
    }
}

// MARK: - The games' views

enum GameViews {
    /// Words said for an option's choices (`games.setup.<key>.<value>`); the rest are numbers.
    static let worded: Set<String> = ["subject", "words", "answers", "ask", "mix", "ages"]

    static func optionLabel(_ key: String) -> String { GameWords.t("games.setup.\(key)") }

    static func optionWords(_ key: String, _ value: GameValue) -> String {
        if worded.contains(key) { return GameWords.t("games.setup.\(key).\(value.text)") }
        let n = value.number.map { Int($0) }
        if key == "level" { return GameWords.t("games.level", ["level": n.map { GameWords.number($0) } ?? value.text]) }
        return n.map { GameWords.number($0) } ?? value.text
    }

    /// The marks of the four answers: a shape each, so they read without color too.
    static let marks = ["▲", "◆", "●", "■"]

    static let triviaKinds: Set<String> = ["mostLights", "lightsIn", "mostChores", "mostPoints", "birthdayMonth", "roomCount"]

    /// A trivia question in the screen's words; "" for a kind this screen does not know.
    static func triviaQuestion(_ q: J) -> String {
        let kind = q["kind"].str
        if kind == "general" { return q["text"].str }
        guard triviaKinds.contains(kind) else { return "" }
        return GameWords.t("games.trivia.q.\(kind)", q["params"].stringMap)
    }

    /// A photos question in the screen's words.
    static func photoQuestion(_ q: J) -> String {
        let kind = q["kind"].str
        return kind == "year" || kind == "place" ? GameWords.t("games.photos.q.\(kind)") : ""
    }

    /// An answer as it is shown: a month by its name, a number in the screen's digits; a year with no "2,019".
    static func answer(_ q: J, _ option: J, photos: Bool = false, calendar: Calendar = .current) -> String {
        if photos {
            if q["kind"].str == "year", let year = option.int { return GameWords.number(year, grouping: false) }
            return option.string ?? option.int.map { String($0) } ?? ""
        }
        if q["months"].bool == true, let month = option.int, (1...12).contains(month) {
            let formatter = DateFormatter()
            formatter.calendar = calendar
            formatter.locale = calendar.locale ?? .current
            return formatter.standaloneMonthSymbols[month - 1]
        }
        if let n = option.number, option.string == nil { return n == n.rounded() ? GameWords.number(Int(n)) : String(n) }
        return option.str
    }

    /// Where a general question came from: its set is CC BY-SA 4.0, which asks for the source and license.
    static func credit(_ q: J) -> String? {
        guard q["kind"].str == "general", q["credit"].exists else { return nil }
        let c = q["credit"]
        var site = c["url"].str
        for scheme in ["https://", "http://"] where site.hasPrefix(scheme) { site.removeFirst(scheme.count) }
        return GameWords.t("games.trivia.credit", ["source": c["source"].str, "site": site, "license": c["license"].str])
    }

    /// A photos game's picture for question `q`, on the game's server; nil for none.
    static func photoPath(_ session: GameSession, _ q: J) -> String? {
        guard !session.photos.isEmpty, q["photo"].string == nil, let n = q["photo"].int, q["photo"].number == Double(n) else { return nil }
        return session.photos.replacingOccurrences(of: "{n}", with: String(n))
    }

    /// The sketch's word as its blanks: "_ _ _", a wide gap between words.
    static func pattern(_ letters: [String]) -> String {
        letters.map { $0 == " " ? "\u{2003}" : $0 }.joined(separator: " ")
    }
}

// MARK: - A drawing (sketch.py's lines, ink.js)

/// A line of a drawing: its ink, its pen, its points (0...1 across and down).
struct InkLine: Equatable {
    var ink: Int
    var width: Int
    var points: [CGPoint]
}

enum Ink {
    static let alphabet = Array("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    static let gridX = 4096.0
    static let gridY = 3072.0
    /// Ink 0 is the paper (the eraser); 1...7 the inks.
    static let inks: [UInt32] = [0xffffff, 0x1d1d1f, 0xd93a2b, 0x2f6fd6, 0x2e9e4f, 0xf2b705, 0x8a5a2b, 0x8e44ad]
    /// The three pens, as a share of the drawing's width.
    static let widths: [Double] = [0.008, 0.018, 0.045]
    /// The drawing's shape, wide by high.
    static let aspect = 4.0 / 3.0

    private static let index: [Character: Int] = Dictionary(uniqueKeysWithValues: alphabet.enumerated().map { ($1, $0) })

    /// A line's points; anything not made of four symbols a point is skipped.
    static func points(_ p: String) -> [CGPoint] {
        let chars = Array(p)
        var out: [CGPoint] = []
        var i = 0
        while i + 3 < chars.count {
            let v = (0..<4).compactMap { index[chars[i + $0]] }
            i += 4
            guard v.count == 4 else { continue }
            out.append(CGPoint(x: Double((v[0] << 6) | v[1]) / gridX, y: Double((v[2] << 6) | v[3]) / gridY))
        }
        return out
    }

    /// The shared view's `lines`: `[ink, width, points]` each.
    static func lines(_ j: J) -> [InkLine] {
        j.array.compactMap { line in
            let parts = line.array
            guard parts.count == 3 else { return nil }
            let ink = parts[0].int ?? 1, width = parts[1].int ?? 1
            return InkLine(ink: (0..<inks.count).contains(ink) ? ink : 1,
                           width: (0..<widths.count).contains(width) ? width : 1,
                           points: points(parts[2].str))
        }
    }
}
