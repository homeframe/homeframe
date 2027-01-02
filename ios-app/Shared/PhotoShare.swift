import Foundation
import ImageIO
import UniformTypeIdentifiers

/// Send a photo (#400): the pure parts, for the app's sheet and the share
/// extension alike. The server is `POST /api/agent/personal/share` with
/// `to=show` (backend api/agent.py), what the Android app's Share to Homeframe
/// sends; where it may go is `GET /api/agent/personal/quick`.

/// The photo as it is sent: upright, at most 2048 px, a JPEG with nothing in it
/// but the picture. Drawn again from the file, so where and when it was taken
/// never leave the phone, and read at the size it is sent, so a 48 MP photo
/// fits in the share extension's small memory.
enum PhotoPrep {
    static let longest = 2048
    /// The server takes 25 MB; nothing this small comes near it.
    static let quality = 0.85

    static func jpeg(at url: URL) -> Data? {
        CGImageSourceCreateWithURL(url as CFURL, [kCGImageSourceShouldCache: false] as CFDictionary)
            .flatMap(jpeg(from:))
    }

    static func jpeg(_ data: Data) -> Data? {
        CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary)
            .flatMap(jpeg(from:))
    }

    private static func jpeg(from source: CGImageSource) -> Data? {
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: longest,
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        let out = NSMutableData()
        guard let writer = CGImageDestinationCreateWithData(
            out, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(writer, image, [
            kCGImageDestinationLossyCompressionQuality: quality,
            // A screenshot or a drawing with see-through parts: on white, not black.
            kCGImageDestinationBackgroundColor: CGColor(red: 1, green: 1, blue: 1, alpha: 1),
        ] as CFDictionary)
        return CGImageDestinationFinalize(writer) ? out as Data : nil
    }
}

/// One place a photo can go: every screen, a room's, or one.
struct PhotoTarget: Equatable, Identifiable {
    enum Kind: Equatable { case everywhere, room, screen }

    var kind: Kind
    /// What the server takes: "everywhere", "room:<id>", "screen:<id>".
    var id: String
    var name: String
    /// A screen's room, when it has one.
    var room: String?
    var online = true
    var night = false

    static let everywhere = PhotoTarget(kind: .everywhere, id: "everywhere", name: "")
}

/// Where a photo may go and how long it may stay, as the server offers this person.
struct PhotoChoices: Equatable {
    var rooms: [PhotoTarget] = []
    var screens: [PhotoTarget] = []
    /// "For a minute" and "Until dismissed", in seconds.
    var short = 60
    var long = 600

    var all: [PhotoTarget] { screens.isEmpty ? [] : [.everywhere] + rooms + screens }

    static func from(_ object: [String: Any]) -> PhotoChoices {
        func rows(_ key: String, _ kind: PhotoTarget.Kind, _ prefix: String) -> [PhotoTarget] {
            ((object[key] as? [Any]) ?? []).compactMap { row in
                guard let row = row as? [String: Any], let id = row["id"] as? String, !id.isEmpty else { return nil }
                return PhotoTarget(
                    kind: kind, id: prefix + id, name: row["name"] as? String ?? id, room: row["room"] as? String,
                    online: row["online"] as? Bool ?? true, night: row["night"] as? Bool ?? false)
            }
        }
        let seconds = object["show_seconds"] as? [String: Any]
        return PhotoChoices(
            // A server from before this was added names no rooms: its screens are offered alone.
            rooms: rows("photo_rooms", .room, "room:"), screens: rows("screens", .screen, "screen:"),
            short: (seconds?["short"] as? NSNumber)?.intValue ?? 60,
            long: (seconds?["long"] as? NSNumber)?.intValue ?? 600)
    }
}

/// A photo on its way, as the multipart form the server reads.
struct PhotoForm: Equatable {
    var jpeg: Data
    var target: String
    var seconds: Int
    var caption: String
    /// The same for every try of one photo: the server shows it once.
    var clientId: String
    /// As long as the web page's caption (backend pictures/send.py `CAPTION_MAX`).
    static let captionMax = 140

    func body(boundary: String) -> Data {
        var out = Data()
        func line(_ text: String) { out.append(Data((text + "\r\n").utf8)) }
        for (name, value) in [("to", "show"), ("target", target), ("seconds", String(seconds)),
                              ("note", String(caption.prefix(Self.captionMax))), ("client_id", clientId)] {
            line("--\(boundary)")
            line("Content-Disposition: form-data; name=\"\(name)\"")
            line("")
            line(value)
        }
        line("--\(boundary)")
        line("Content-Disposition: form-data; name=\"file\"; filename=\"photo.jpg\"")
        line("Content-Type: image/jpeg")
        line("")
        out.append(jpeg)
        line("")
        line("--\(boundary)--")
        return out
    }
}

/// What sending came to.
enum PhotoSent: Equatable {
    /// How many screens show it, and those left dark because it is night there.
    case shown(Int, held: [String])
    /// No server answered.
    case away
    /// The server said no, in its own words when it gave any.
    case refused(String?)

    static func of(_ result: PersonalClient.Result) -> PhotoSent {
        guard result.status != nil else { return .away }
        guard result.ok else { return .refused(result.detail.map { String($0.prefix(200)) }) }
        return .shown((result.object["shown"] as? NSNumber)?.intValue ?? 0,
                      held: (result.object["held"] as? [Any])?.compactMap { $0 as? String } ?? [])
    }

    var ok: Bool { if case .shown(let count, _) = self { return count > 0 } else { return false } }

    var words: String {
        switch self {
        case .away: return SharedL10n.controlAway
        case .refused(let said): return said ?? SharedL10n.photoFailed
        case .shown(let count, let held):
            let first = count == 0 ? SharedL10n.photoNone : count == 1 ? SharedL10n.photoOnOne : SharedL10n.photoOn(count)
            guard !held.isEmpty else { return first }
            return first + " " + SharedL10n.photoHeld(held.joined(separator: ", "))
        }
    }
}
