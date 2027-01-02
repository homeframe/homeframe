import Foundation

/// Share to the household inbox (#400): a PDF, a photo, a link or words from any
/// app's share sheet. The server is `POST /api/agent/personal/share` with
/// `to=inbox` (backend api/agent.py), what the Android app's Share to Homeframe
/// sends, and it alone decides what it takes: a photo or a PDF by its own bytes,
/// 25 MB at most, or words.
///
/// What is shared goes into the offline queue first (Outbox.swift), a file as a
/// copy beside it, and is sent from there: with no connection it waits and the
/// app sends it, and the server keeps one of it however often it is sent.
enum InboxShare {
    /// The server's own limits (backend panels/inbox.py), said before sending.
    static let maxBytes = 25 * 1024 * 1024
    static let textMax = 20_000
    static let noteMax = 300
    static let nameMax = 120

    /// The queue's kinds for it (the Android app's own names).
    static let fileKind = "share"
    static let textKind = "share_text"

    struct File: Equatable {
        var url: URL
        var name: String
        var mime: String
    }

    enum Item: Equatable {
        case file(File)
        case words(String)
    }

    /// Whether a file is a PDF: by its first bytes, as the server tells.
    static func isPDF(_ url: URL) -> Bool {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return false }
        defer { try? handle.close() }
        return (try? handle.read(upToCount: 5)) == Data("%PDF-".utf8)
    }

    static func size(_ url: URL) -> Int {
        ((try? FileManager.default.attributesOfItem(atPath: url.path))?[.size] as? NSNumber)?.intValue ?? 0
    }

    /// The shared words: what was selected, with the link under it when it is not in them.
    static func words(text: String, url: String?) -> String {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url, !url.isEmpty, !text.contains(url) else { return text }
        return text.isEmpty ? url : text + "\n\n" + url
    }

    /// What the queue calls it, in the app's settings and "Couldn't add …".
    static func label(_ item: Item) -> String {
        switch item {
        case .file(let file): return file.name.isEmpty ? SharedL10n.inboxAPDF : file.name
        case .words(let words):
            let first = words.split(whereSeparator: \.isNewline).first.map(String.init) ?? ""
            return first.isEmpty ? SharedL10n.inboxTitle : String(first.prefix(60))
        }
    }

    /// A name a form's header can carry, as the Android app sends it.
    static func safeName(_ name: String) -> String {
        let kept = String(name.filter { $0.isLetter || $0.isNumber || " ._-".contains($0) }.prefix(nameMax))
            .trimmingCharacters(in: .whitespaces)
        return kept.isEmpty ? "shared" : kept
    }

    /// Write the multipart form to a file, a piece at a time: a 25 MB PDF never
    /// sits whole in the share extension's small memory.
    static func writeForm(_ fields: [(String, String)], file: File?, boundary: String, to out: URL) -> Bool {
        guard FileManager.default.createFile(atPath: out.path, contents: nil),
              let writer = try? FileHandle(forWritingTo: out) else { return false }
        defer { try? writer.close() }
        func line(_ text: String) throws { try writer.write(contentsOf: Data((text + "\r\n").utf8)) }
        do {
            for (name, value) in fields {
                try line("--\(boundary)")
                try line("Content-Disposition: form-data; name=\"\(name)\"")
                try line("")
                try line(value)
            }
            if let file {
                try line("--\(boundary)")
                try line("Content-Disposition: form-data; name=\"file\"; filename=\"\(safeName(file.name))\"")
                try line("Content-Type: \(file.mime)")
                try line("")
                let reader = try FileHandle(forReadingFrom: file.url)
                defer { try? reader.close() }
                while let piece = try reader.read(upToCount: 256 * 1024), !piece.isEmpty {
                    try writer.write(contentsOf: piece)
                }
                try line("")
            }
            try line("--\(boundary)--")
            return true
        } catch {
            return false
        }
    }
}

extension Pending {
    /// Something shared to the household inbox; a file's copy is kept by its id.
    static func share(_ item: InboxShare.Item, note: String, id: String = Outbox.newId(), at: Date) -> Pending {
        var body: [String: Any] = ["note": String(note.prefix(InboxShare.noteMax))]
        let kind: String
        switch item {
        case .words(let words):
            kind = InboxShare.textKind
            body["text"] = words
        case .file(let file):
            kind = InboxShare.fileKind
            body["name"] = file.name
            body["mime"] = file.mime
        }
        return Pending(id: id, kind: kind, label: InboxShare.label(item), body: body, addedAt: at)
    }

    var shared: Bool { kind == InboxShare.fileKind || kind == InboxShare.textKind }
}

/// What sharing to the household inbox came to, in words.
enum InboxSaid: Equatable {
    case sent
    /// No server answered: it waits on the phone and the app sends it.
    case kept
    /// The server said no, in its own words when it gave any.
    case refused(String)
    /// It could be neither sent nor kept.
    case lost

    var words: String {
        switch self {
        case .sent: return SharedL10n.inboxSent
        case .kept: return SharedL10n.inboxKept
        case .refused(let said): return said
        case .lost: return SharedL10n.inboxLost
        }
    }

    /// A refusal said plainly: this person may not, or the file is too large.
    static func refusal(status: Int?, said: String?) -> InboxSaid {
        switch status {
        case 403: return .refused(SharedL10n.inboxNotYours)
        case 413: return .refused(SharedL10n.inboxTooLarge)
        default: return .refused(said ?? SharedL10n.photoFailed)
        }
    }
}
