import Foundation

/// The game socket (`WS /api/games/ws`) as text messages, and how it closed.
protocol GameSocket: AnyObject, Sendable {
    func send(_ text: String) async throws
    /// The next message; throws when the socket closed.
    func receive() async throws -> String
    /// The close code once it closed (4401: the pass was refused); 0 when unknown.
    var closeCode: Int { get }
    func close()
}

/// The shared screen's line to a game (#355, Games.swift): the ticket traded
/// for a screen pass, then the game socket, which says who it is in its first
/// frame (the pass is never in an address), comes back by itself after a drop
/// with the same pass (frontend games/io.js), and gives up on a close that
/// means the pass or the game is gone. While a drop lasts, only the last move
/// waits to be sent.
@MainActor
final class GameLink: ObservableObject {
    @Published private(set) var screen = GameScreen()
    /// The ticket could not be traded for a pass, or the server named no game screen.
    @Published private(set) var failed = false
    /// The pass is in hand and the socket is being opened (or open).
    @Published private(set) var started = false
    private(set) var entry: GameEntry?

    private let transport: Transport
    private let connect: (URL) -> GameSocket
    private let sleep: (Double) async -> Void
    private var socket: GameSocket?
    private var runner: Task<Void, Never>?
    private var waiting: String?
    private var done = false

    init(transport: Transport,
         connect: @escaping (URL) -> GameSocket = SessionGameSocket.open,
         sleep: @escaping (Double) async -> Void = { try? await Task.sleep(nanoseconds: UInt64($0 * 1_000_000_000)) }) {
        self.transport = transport
        self.connect = connect
        self.sleep = sleep
    }

    /// Trade `entry`'s ticket for a pass and keep the socket open until `stop`.
    func start(_ entry: GameEntry?) async {
        guard !done, runner == nil else { return }
        guard let entry, let passURL = entry.passURL, let socketURL = entry.socketURL else {
            failed = true
            return
        }
        self.entry = entry
        let request = TVServer.request(passURL, token: nil, body: ["ticket": entry.ticket])
        guard let (data, response) = try? await transport.send(request), (200..<300).contains(response.statusCode),
              let pass = Games.pass(J(data: data)) else {
            failed = true
            return
        }
        guard !done else { return }
        started = true
        runner = Task { [weak self] in await self?.run(socketURL, pass: pass) }
    }

    private func run(_ url: URL, pass: String) async {
        var tries = 0
        while !done && !Task.isCancelled {
            let ws = connect(url)
            socket = ws
            do {
                try await ws.send(JSONText.encode(["type": "hello", "screen": pass]))
                if let last = waiting {
                    waiting = nil
                    try await ws.send(last)
                }
                tries = 0
                screen.linked(.open)
                while !done {
                    let text = try await ws.receive()
                    let msg = J(text: text)
                    screen.take(msg)
                    if msg["type"].str == "ended" { finish(); return }
                }
            } catch {
                ws.close()
                socket = nil
                if done { return }
                if Games.finalCloses.contains(ws.closeCode) { finish(); return }
                screen.linked(.lost)
                await sleep(Games.retry(tries))
                tries += 1
            }
        }
    }

    /// The socket gave up for good: the game is gone or the pass was refused.
    private func finish() {
        done = true
        socket?.close()
        socket = nil
        screen.linked(nil)
    }

    /// A move for the game ("open", "start", "next", "end").
    func send(_ message: [String: Any]) {
        let text = JSONText.encode(message)
        guard !done else { return }
        if let socket, screen.link == .open {
            Task { try? await socket.send(text) }
        } else {
            waiting = text
        }
    }

    func pick(_ id: String) { screen.pick(id) }
    func back() { screen.back() }
    func choose(_ key: String, _ value: GameValue) { screen.chosen[key] = value }

    /// The screen closed: so does the socket. The game itself ends on the server when nobody is left.
    func stop() {
        done = true
        runner?.cancel()
        runner = nil
        socket?.close()
        socket = nil
    }
}

final class SessionGameSocket: GameSocket, @unchecked Sendable {
    private let task: URLSessionWebSocketTask

    init(task: URLSessionWebSocketTask) { self.task = task }

    /// A socket to `url`: no key and no cookie, the first frame says who.
    static func open(_ url: URL) -> GameSocket {
        var request = URLRequest(url: url)
        request.timeoutInterval = 15
        let task = URLSession.shared.webSocketTask(with: request)
        task.maximumMessageSize = 4 * 1024 * 1024
        task.resume()
        return SessionGameSocket(task: task)
    }

    var closeCode: Int { task.closeCode.rawValue }

    func send(_ text: String) async throws { try await task.send(.string(text)) }

    func receive() async throws -> String {
        while true {
            switch try await task.receive() {
            case .string(let text): return text
            case .data(let data):
                if let text = String(data: data, encoding: .utf8) { return text }
            @unknown default: continue
            }
        }
    }

    func close() { task.cancel(with: .goingAway, reason: nil) }
}
