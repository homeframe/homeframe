#if os(iOS)
import SwiftUI

/// Share to the household inbox (#400, InboxShare.swift): what was shared, a
/// note, and where it went. The share extension's sheet.
@MainActor
final class InboxShareModel: ObservableObject {
    enum Phase: Equatable {
        case ready
        case sending
        /// Nothing of this can go to the inbox: why, in a sentence.
        case stopped(String)
    }

    @Published private(set) var phase: Phase = .ready
    @Published private(set) var said: InboxSaid?
    @Published var note = ""
    let item: InboxShare.Item
    private let outbox: Outbox
    private let client: () -> PersonalClient?
    private var id = Outbox.newId()

    init(item: InboxShare.Item, outbox: Outbox = Outbox(), client: @escaping () -> PersonalClient?) {
        self.item = item
        self.outbox = outbox
        self.client = client
        switch item {
        case .file(let file) where InboxShare.size(file.url) > InboxShare.maxBytes:
            phase = .stopped(SharedL10n.inboxTooLarge)
        case .words(let words) where words.unicodeScalars.count > InboxShare.textMax:
            phase = .stopped(SharedL10n.inboxTooLong)
        default: break
        }
    }

    var ready: Bool { phase == .ready && said != .sent && said != .kept }

    /// Whether this person's app may add to the inbox, asked while they look at
    /// it. No answer is no refusal: it can still wait on the phone.
    func check() async {
        guard phase == .ready, let offered = await client()?.quickChoices() else { return }
        if offered["inbox"] as? Bool == false, phase == .ready { phase = .stopped(SharedL10n.inboxNotYours) }
    }

    func send() async {
        guard ready else { return }
        phase = .sending
        said = nil
        let pending = Pending.share(
            item, note: note.trimmingCharacters(in: .whitespacesAndNewlines), id: id, at: Date())
        var file: URL?
        if case .file(let shared) = item { file = shared.url }
        guard outbox.keep(pending, file: file) else {
            phase = .ready
            said = .lost
            return
        }
        // In the queue from here: closing the sheet halfway loses nothing.
        let report = await outbox.flush(only: pending.id)
        phase = .ready
        switch report.outcomes[pending.id] {
        case .sent: said = .sent
        case .drop:
            said = .refusal(status: report.statuses[pending.id], said: report.said[pending.id])
            id = Outbox.newId()
        case .retry, nil: said = .kept
        }
    }
}

/// Why nothing of this can go to the household inbox, by itself.
struct InboxStopped: View {
    let why: String

    var body: some View {
        Form { Section { Text(why).accessibilityIdentifier("inbox-stopped") } }
    }
}

struct InboxShareForm: View {
    @ObservedObject var model: InboxShareModel

    var body: some View {
        Group {
            if case .stopped(let why) = model.phase {
                InboxStopped(why: why)
            } else {
                Form {
                    Section {
                        preview
                        TextField(SharedL10n.inboxNote, text: $model.note)
                            .accessibilityIdentifier("inbox-note")
                    } footer: {
                        Text(SharedL10n.inboxDetail)
                    }
                }
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if let said = model.said {
                Text(said.words)
                    .font(.body.weight(.medium))
                    .foregroundColor(said == .sent || said == .kept ? .primary : .red)
                    .frame(maxWidth: .infinity)
                    .padding(16)
                    .background(.regularMaterial)
                    .accessibilityIdentifier("inbox-said")
            }
        }
        .task { await model.check() }
    }

    @ViewBuilder private var preview: some View {
        switch model.item {
        case .words(let words):
            Text(words).lineLimit(8).accessibilityIdentifier("inbox-words")
        case .file(let file):
            HStack(spacing: 12) {
                Image(systemName: file.mime == "application/pdf" ? "doc.richtext" : "photo")
                    .foregroundColor(.secondary)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(InboxShare.label(model.item)).lineLimit(2)
                    Text(ByteCountFormatter.string(
                        fromByteCount: Int64(InboxShare.size(file.url)), countStyle: .file))
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("inbox-file")
        }
    }
}
#endif
