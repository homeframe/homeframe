#if os(iOS)
import SwiftUI

/// Send a photo to the screens (#400): the photo, where to, how long, a caption.
/// The app's sheet (Homeframe/Personal/SendPhotoSheet.swift, with the camera and
/// the photo picker) and the share extension (the photo is the one shared) show
/// the same form.
@MainActor
final class SendPhotoModel: ObservableObject {
    enum Places: Equatable {
        case finding
        case away
        case offered(PhotoChoices)
    }

    @Published private(set) var places: Places = .finding
    @Published private(set) var preview: UIImage?
    @Published private(set) var busy = false
    @Published private(set) var sent: PhotoSent?
    /// The picture could not be read.
    @Published private(set) var unreadable = false
    @Published var target = PhotoTarget.everywhere
    @Published var untilDismissed = false
    @Published var caption = ""

    private var jpeg: Data?
    private var clientId = UUID().uuidString
    private let client: () -> PersonalClient?

    init(client: @escaping () -> PersonalClient?) { self.client = client }

    /// The share extension's: where the app said its server is, with its key.
    static func forExtension() -> SendPhotoModel {
        SendPhotoModel {
            let link = SharedFiles.group.link
            guard link.personal, let token = SharedCredentials.token(), !link.bases.isEmpty else { return nil }
            return PersonalClient(bases: link.bases, token: token, send: SharedHTTP.upload)
        }
    }

    var ready: Bool {
        guard !busy, jpeg != nil, case .offered(let choices) = places else { return false }
        return !choices.screens.isEmpty
    }

    func findPlaces() async {
        places = .finding
        guard let found = await client()?.quickChoices() else { places = .away; return }
        let choices = PhotoChoices.from(found)
        places = .offered(choices)
        if !choices.all.contains(where: { $0.id == target.id }) { target = .everywhere }
    }

    /// The photo to send (already made small: `PhotoPrep`); nil could not be read.
    func take(_ data: Data?) {
        sent = nil
        unreadable = data == nil
        jpeg = data
        preview = data.flatMap(UIImage.init(data:))
        // Another photo is another send; the same one tried again is not.
        clientId = UUID().uuidString
    }

    func send() async {
        guard ready, let jpeg, let client = client(), case .offered(let choices) = places else { return }
        busy = true
        sent = nil
        let result = await client.showPhoto(PhotoForm(
            jpeg: jpeg, target: target.id, seconds: untilDismissed ? choices.long : choices.short,
            caption: caption.trimmingCharacters(in: .whitespacesAndNewlines), clientId: clientId))
        busy = false
        sent = PhotoSent.of(result)
        // Sent: the next press, to another screen perhaps, is a send of its own.
        if result.ok { clientId = UUID().uuidString }
    }
}

struct SendPhotoForm<Source: View>: View {
    @ObservedObject var model: SendPhotoModel
    /// The ways to get a photo: the app's buttons, or nothing in the share sheet.
    @ViewBuilder var source: () -> Source

    var body: some View {
        Form {
            Section {
                if let preview = model.preview {
                    Image(uiImage: preview)
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: .infinity, maxHeight: 260)
                        .accessibilityLabel(SharedL10n.photoPreview)
                        .accessibilityIdentifier("photo-preview")
                }
                if model.unreadable {
                    Text(SharedL10n.photoUnreadable).foregroundColor(.red)
                }
                source()
            }
            places
        }
        // Over the list, which is as long as the house has screens.
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if let sent = model.sent {
                Text(sent.words)
                    .font(.body.weight(.medium))
                    .foregroundColor(sent.ok ? .primary : .red)
                    .frame(maxWidth: .infinity)
                    .padding(16)
                    .background(.regularMaterial)
                    .accessibilityIdentifier("photo-said")
            }
        }
        .task { await model.findPlaces() }
    }

    @ViewBuilder private var places: some View {
        switch model.places {
        case .finding:
            Section { HStack(spacing: 12) { ProgressView(); Text(SharedL10n.photoFinding).foregroundColor(.secondary) } }
        case .away:
            Section {
                Text(SharedL10n.controlAway)
                Button(SharedL10n.photoRetry) { Task { await model.findPlaces() } }
            }
        case .offered(let choices):
            if choices.screens.isEmpty {
                Section { Text(SharedL10n.photoNoScreens).foregroundColor(.secondary) }
            } else {
                Section {
                    TextField(SharedL10n.photoCaption, text: $model.caption)
                        .onChange(of: model.caption) { text in
                            if text.count > PhotoForm.captionMax { model.caption = String(text.prefix(PhotoForm.captionMax)) }
                        }
                        .accessibilityIdentifier("photo-caption")
                    Picker(SharedL10n.photoHowLong, selection: $model.untilDismissed) {
                        Text(SharedL10n.photoForMinute).tag(false)
                        Text(SharedL10n.photoUntilDismissed).tag(true)
                    }
                    .pickerStyle(.segmented)
                }
                Section {
                    ForEach(choices.all) { place($0) }
                } header: {
                    Text(SharedL10n.photoTo)
                } footer: {
                    if let hint { Text(hint) }
                }
            }
        }
    }

    private func place(_ target: PhotoTarget) -> some View {
        Button { model.target = target } label: {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(target.kind == .everywhere ? SharedL10n.photoEverywhere : target.name).foregroundColor(.primary)
                    if let line = line(target) {
                        Text(line).font(.footnote).foregroundColor(.secondary)
                    }
                }
                Spacer(minLength: 12)
                if target.id == model.target.id {
                    Image(systemName: "checkmark").foregroundColor(.accentColor)
                }
            }
            .contentShape(Rectangle())
        }
        .accessibilityAddTraits(target.id == model.target.id ? .isSelected : [])
        .accessibilityIdentifier("photo-to-" + target.id)
    }

    private func line(_ target: PhotoTarget) -> String? {
        switch target.kind {
        case .everywhere: return nil
        case .room: return SharedL10n.photoRoom
        case .screen:
            let parts = [target.room, target.online ? nil : SharedL10n.photoOffline,
                         target.night ? SharedL10n.photoNight : nil].compactMap { $0 }
            return parts.isEmpty ? nil : parts.joined(separator: " · ")
        }
    }

    /// What the night rule does to this choice, said before sending.
    private var hint: String? {
        guard case .offered(let choices) = model.places else { return nil }
        switch model.target.kind {
        case .screen: return model.target.night ? SharedL10n.photoNightScreen : nil
        case .room: return model.target.night ? SharedL10n.photoNightRoom : nil
        case .everywhere: return choices.screens.contains(where: \.night) ? SharedL10n.photoNightRoom : nil
        }
    }
}

/// The sheet's Send button: busy while the photo goes up.
struct SendPhotoButton: View {
    @ObservedObject var model: SendPhotoModel

    var body: some View {
        if model.busy {
            ProgressView()
        } else {
            Button(SharedL10n.photoSend) {
                Task { await model.send() }
            }
            .disabled(!model.ready)
            .accessibilityIdentifier("photo-send")
        }
    }
}
#endif
