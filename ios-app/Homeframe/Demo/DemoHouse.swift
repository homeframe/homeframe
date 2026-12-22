import Foundation

/// "Try a demo house" (docs/DEMO.md, "In the apps"): the pairing screen's other
/// way in, and App Store review's. The app shows the in-browser demo's board
/// (frontend/demo: the real board over a stand-in server that runs in the page),
/// the same build the Android tablet bundles (tv-app/scripts/demo-assets.sh),
/// copied into the app at build time (ios-app/scripts/demo-assets.sh, the
/// "Bundle the demo house" build phase). No server, no Home Assistant, no
/// network: the page is served from the app's bundle at its own scheme, and
/// every other load is refused before it leaves the web view.
///
/// Nothing about the device is set up by the demo: no key, no pairing, no
/// camera or microphone. Leave demo goes back to pairing.
///
/// This part has no UI in it: where the files are, which board, which address,
/// what is the demo's own. Unit-tested.
enum DemoHouse {
    /// The demo's own scheme and host: nothing else is served to its web view.
    static let scheme = "homeframe-demo"
    static let host = "house"
    /// The board page, under the bundle's `DemoHouse` folder.
    static let page = "demo/app/index.html"

    /// The bundle's demo folder (holding `demo/`), or nil when this build has
    /// none (a quick debug build without ios-app/demo-assets/).
    static func folder(in bundle: Bundle = .main) -> URL? {
        guard let root = bundle.resourceURL?.appendingPathComponent("DemoHouse", isDirectory: true)
        else { return nil }
        return FileManager.default.fileExists(atPath: root.appendingPathComponent(page).path) ? root : nil
    }

    /// The web demo's device the board is shown as (frontend/demo/shim/server.js `DEVICES`).
    static func device(isPhone: Bool) -> String { isPhone ? "phone" : "tablet" }

    /// The board the web demo shows on that device, else the first the build has.
    static func board(device: String, boards: [String]) -> String {
        let wanted = device == "phone" ? "livingroom-window" : "kitchen-window"
        return boards.isEmpty || boards.contains(wanted) ? wanted : boards[0]
    }

    /// The boards the build has (`demo/boards.json`).
    static func boards(in folder: URL) -> [String] {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent("demo/boards.json")),
              let ids = try? JSONSerialization.jsonObject(with: data) as? [String] else { return [] }
        return ids
    }

    /// The address the web view opens: the board page, as the web demo's device.
    static func url(device: String, board: String) -> URL {
        var parts = URLComponents()
        parts.scheme = scheme
        parts.host = host
        parts.path = "/" + page
        parts.queryItems = [URLQueryItem(name: "as", value: device), URLQueryItem(name: "dashboard", value: board)]
        return parts.url!
    }

    /// Whether `url` is the demo's own, the only thing its page may load.
    static func ours(_ url: URL) -> Bool {
        url.scheme?.lowercased() == scheme && url.host?.lowercased() == host && url.path.hasPrefix("/demo/")
    }

    /// The file in `folder` that answers `url`; nil for anything not the demo's,
    /// or a path that would leave the folder.
    static func file(for url: URL, in folder: URL) -> URL? {
        guard ours(url) else { return nil }
        let parts = url.path.split(separator: "/", omittingEmptySubsequences: true).map(String.init)
        guard !parts.isEmpty, !parts.contains(where: { $0 == ".." || $0 == "." }) else { return nil }
        let file = parts.reduce(folder) { $0.appendingPathComponent($1) }
        let root = folder.standardizedFileURL.path
        guard file.standardizedFileURL.path.hasPrefix(root + "/") else { return nil }
        return file
    }

    /// The Content-Type of a demo file.
    static func mime(for file: URL) -> String {
        switch file.pathExtension.lowercased() {
        case "html": return "text/html; charset=utf-8"
        case "js", "mjs": return "text/javascript; charset=utf-8"
        case "css": return "text/css; charset=utf-8"
        case "json": return "application/json; charset=utf-8"
        case "svg": return "image/svg+xml"
        case "jpg", "jpeg": return "image/jpeg"
        case "png": return "image/png"
        case "webp": return "image/webp"
        case "woff2": return "font/woff2"
        case "woff": return "font/woff"
        case "mp3": return "audio/mpeg"
        case "wav": return "audio/wav"
        default: return "application/octet-stream"
        }
    }

    /// Sent with each page: the browser itself refuses anything not the demo's own.
    static let contentPolicy =
        "default-src \(scheme): data: blob: 'unsafe-inline' 'unsafe-eval'; frame-src 'none'; object-src 'none'"

    /// WebKit's content blocker for the demo's web view: every load refused but the demo's own.
    /// (Its regular expressions have no `|`: one rule per scheme.)
    static let blockRules = """
    [{"trigger":{"url-filter":".*"},"action":{"type":"block"}},\
    {"trigger":{"url-filter":"^\(scheme):"},"action":{"type":"ignore-previous-rules"}},\
    {"trigger":{"url-filter":"^data:"},"action":{"type":"ignore-previous-rules"}},\
    {"trigger":{"url-filter":"^blob:"},"action":{"type":"ignore-previous-rules"}},\
    {"trigger":{"url-filter":"^about:"},"action":{"type":"ignore-previous-rules"}}]
    """
}
