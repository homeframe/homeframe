import Foundation

/// Realtime voice in the iPhone and iPad app (#241, docs/REALTIME-VOICE.md):
/// the wake word's conversation given to the page instead of Home
/// Assistant's pipeline, as a wall screen and the Android app do
/// (tv-app/tablet voice/RealtimeHandOver.kt, the same rules).
///
/// The page runs the conversation (frontend runtime/realtime-voice.js). A
/// WKWebView on the server's plain http address is no secure context and has
/// no `getUserMedia`, so the microphone is the satellite's own, already open
/// for the wake word: its 16 kHz mono PCM16 goes into the page
/// (`window.__hfMic`, base64 chunks of `chunkBytes`, the page's own size).
///
/// - `begin` tells the page (`homeframe-realtime`, `mic: 'host'`, and `aec`:
///   whether this sound is echo-cancelled). The satellite's microphone is
///   the intercom's, with iOS's voice processing on for the wake word too, so
///   nothing is switched for the conversation (the session, and with it the
///   alarm's and the sleep sound's volume, stays as it is). The page decides
///   from `aec` whether the person can talk over the answer (mic-gate.js,
///   #328): without it, the page waits for its answer to finish.
/// - Until the page takes the first chunks they are kept (at most
///   `maxEarly`) and sent again with the next, one call at a time.
/// - The page says 1 while it listens. Once it took some, anything else
///   ends the conversation (`ended(true)`); a page that takes none within
///   `graceMs` ends it with false, and Home Assistant's pipeline answers.
@MainActor
final class RealtimeHandOver {
    static let chunkBytes = 2048
    static let maxEarly = 64
    static let graceMs: Int64 = 4_000
    static let limitMs: Int64 = 5 * 60_000

    static func startScript(aec: Bool) -> String {
        "(function(){window.dispatchEvent(new CustomEvent('homeframe-realtime',"
            + "{detail:{action:'start',source:'tablet',mic:'host',aec:\(aec)}}));return 1})()"
    }

    /// Ends the page's conversation (a tap: never mind).
    static let endScript = "(function(){var s=window.__hfRealtime;if(s&&s.end)s.end('idle');return 1})()"

    /// The chunks, base64 (no quotes or backslashes in it), to the page's `__hfMic`.
    static func pushScript(_ chunks: [String]) -> String {
        "(function(){var f=window.__hfMic;return f?f([" + chunks.map { "'\($0)'" }.joined(separator: ",") + "]):-1})()"
    }

    private let evaluate: (String) async -> Any?
    private let ended: (Bool) -> Void
    private let now: () -> Int64
    /// Whether the microphone's sound is echo-cancelled now.
    private let aec: () -> Bool
    private var startedAt: Int64 = 0
    private var partial = Data()
    private var queue: [String] = []
    private var inFlight = false
    private var accepted = false
    private var done = false

    init(evaluate: @escaping (String) async -> Any?, ended: @escaping (Bool) -> Void,
         now: @escaping () -> Int64, aec: @escaping () -> Bool = { false }) {
        self.evaluate = evaluate
        self.ended = ended
        self.now = now
        self.aec = aec
    }

    func begin() {
        startedAt = now()
        let script = Self.startScript(aec: aec())
        Task { _ = await evaluate(script) }
    }

    func audio(_ pcm: Data) {
        guard !done else { return }
        if now() - startedAt > Self.limitMs { return finish(true) }
        partial.append(pcm)
        while partial.count >= Self.chunkBytes {
            queue.append(partial.prefix(Self.chunkBytes).base64EncodedString())
            partial = Data(partial.dropFirst(Self.chunkBytes))
        }
        if !accepted, queue.count > Self.maxEarly { queue.removeFirst(queue.count - Self.maxEarly) }
        if !accepted, !queue.isEmpty, !inFlight, now() - startedAt > Self.graceMs { return finish(false) }
        pump()
    }

    /// Ended from here (the server handed it back): nothing more, no `ended`.
    func stop() {
        done = true
        queue = []
    }

    private func pump() {
        guard !done, !queue.isEmpty, accepted || !inFlight else { return }
        let sent = queue
        if accepted { queue = [] }
        inFlight = true
        Task {
            let result = await evaluate(Self.pushScript(sent))
            heard(result, count: sent.count)
        }
    }

    private func heard(_ result: Any?, count: Int) {
        inFlight = false
        guard !done else { return }
        if (result as? NSNumber)?.intValue == 1 {
            if !accepted { queue.removeFirst(min(count, queue.count)) }
            accepted = true
        } else if accepted {
            return finish(true)
        } else if now() - startedAt > Self.graceMs {
            return finish(false)
        }
        pump()
    }

    private func finish(_ took: Bool) {
        guard !done else { return }
        done = true
        queue = []
        NSLog("HfVoice: %@", took ? "realtime conversation ended" : "the page did not take the conversation")
        ended(took)
    }
}
