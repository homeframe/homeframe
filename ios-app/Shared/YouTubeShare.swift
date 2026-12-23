import Foundation

/// A YouTube or YouTube Music link shared from another app (the YouTube apps share
/// words with the link in them): the share extension (HomeframeShare) opens the
/// server's "Send to a screen" page (`/send`, backend api/send.py) with it, which
/// plays it on a screen or the speakers. The server reads the link itself
/// (media/youtube_links.py); this only tells one from other shared words. As the
/// Android app's `YouTubeShare` (tv-app/tablet QuickLogic.kt).
enum YouTubeShare {
    private static let pattern = try? NSRegularExpression(
        pattern: #"(?:https?://)?(?:(?:www|m|music)\.)?(?:youtube(?:-nocookie)?\.com|youtu\.be)/[^\s<>"']*"#,
        options: [.caseInsensitive])

    /// The first YouTube link in the shared words, or nil.
    static func link(in text: String?) -> String? {
        guard let text = text.map({ String($0.prefix(2000)) }), let pattern,
              let match = pattern.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)),
              let range = Range(match.range, in: text) else { return nil }
        var found = String(text[range])
        while let last = found.last, ".,;:!?)".contains(last) { found.removeLast() }
        return found
    }

    /// `<server>/send?text=…&token=…`: the page, with the shared words and the app's key
    /// (the server moves the key into a cookie and gives the address back without it).
    static func sendURL(server: String, text: String, token: String) -> URL? {
        var base = server
        while base.hasSuffix("/") { base.removeLast() }
        guard var parts = URLComponents(string: base + "/send") else { return nil }
        parts.queryItems = [URLQueryItem(name: "text", value: String(text.prefix(2000))),
                            URLQueryItem(name: "token", value: token)]
        // `+` is a space to the server's query reader: spelled out, as the browser does.
        parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        return parts.url
    }

    /// One way to play a shared link from the share sheet's own buttons (#241): on a
    /// screen now, or after what it is playing.
    struct Choice: Equatable {
        enum Mode: Equatable { case play, next, last }
        let screen: String
        let name: String
        let mode: Mode
    }

    /// `<server>/api/media/youtube`: whether YouTube is on and the screens a video can go to.
    static func statusURL(server: String) -> URL? {
        var base = server
        while base.hasSuffix("/") { base.removeLast() }
        return URL(string: base + "/api/media/youtube")
    }

    /// The sheet's own "Play on" buttons, from `GET /api/media/youtube` (api/youtube.py):
    /// each screen, and on one already playing a video (not for a playlist, which always
    /// plays at once) "Play next" and "Add to its queue", as the /send page offers them.
    /// Empty when YouTube is off or no screen can take it: then the page itself opens and
    /// says why, or offers the speakers. As the Android app's `YouTubeShare.choices`.
    static func choices(status: [String: Any]?, link: String) -> [Choice] {
        guard let status, status["on"] as? Bool == true, let screens = status["screens"] as? [[String: Any]] else { return [] }
        let playlist = link.range(of: #"[?&]list="#, options: .regularExpression) != nil
        return screens.flatMap { screen -> [Choice] in
            guard let id = screen["id"] as? String, !id.isEmpty else { return [] }
            let name = (screen["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? id
            var out = [Choice(screen: id, name: name, mode: .play)]
            if screen["playing"] as? Bool == true && !playlist {
                out += [Choice(screen: id, name: name, mode: .next), Choice(screen: id, name: name, mode: .last)]
            }
            return out
        }
    }

    /// What a choice sends: its path and body (`/play`, or `/queue` with `last`).
    static func request(_ choice: Choice, link: String) -> (path: String, body: [String: Any]) {
        switch choice.mode {
        case .play: return ("/api/media/youtube/play", ["url": link, "screen": choice.screen])
        case .next: return ("/api/media/youtube/queue", ["url": link, "screen": choice.screen, "last": false])
        case .last: return ("/api/media/youtube/queue", ["url": link, "screen": choice.screen, "last": true])
        }
    }
}
