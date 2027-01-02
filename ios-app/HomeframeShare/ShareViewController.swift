import Combine
import SwiftUI
import UIKit
import UniformTypeIdentifiers
import WebKit

/// Share to Homeframe, from any app's share sheet (#400): a photo, shown on the
/// screens or put in the household inbox (`showPhoto`); a PDF, another link or
/// words, to the household inbox (`showInbox`); or a YouTube or YouTube Music link,
/// played on a wall screen or the house's speakers. Where a screen can take it the
/// sheet offers its own buttons first (#241): each screen, and Play next / Add to its
/// queue where one is playing, sent to the server's YouTube routes (api/youtube.py).
/// "More ways to play", and a house where no screen can take it, open the server's own
/// "Send to a screen" page (`/send`, backend api/send.py), with the app's key
/// from the shared keychain (Shared/SharedStore.swift `SharedCredentials`), so the
/// screens, the rooms, the music that is playing and every refusal (a Kid's hours, a
/// guest's "queue only") are the server's, as in Safari and in the Android app.
///
/// The key is shared through the keychain access group, which needs a signed build:
/// an unsigned simulator build reads it from the app group instead. Without either
/// (not paired, a room's screen) the sheet says to open Homeframe first.
final class ShareViewController: UIViewController, WKNavigationDelegate {
    private var web: WKWebView?
    private var choicesView: UIView?
    private let note = UILabel()

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 0.04, green: 0.06, blue: 0.08, alpha: 1)
        note.textColor = .white
        note.numberOfLines = 0
        note.textAlignment = .center
        note.font = .preferredFont(forTextStyle: .body)
        note.adjustsFontForContentSizeCategory = true
        note.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(note)
        NSLayoutConstraint.activate([
            note.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            note.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            note.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
        ])
        navigationItem.title = ShareWords.title
        navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(done))
        Task {
            let text = await sharedText()
            // A photo (#400), unless a YouTube link came with it (a video's own thumbnail).
            if YouTubeShare.link(in: text) != nil {
                await open(text)
            } else if let photo = providers.first(where: PhotoItem.isPhoto) {
                await showPhoto(photo)
            } else if let pdf = providers.first(where: SharedFile.isPDF) {
                await showFile(pdf)
            } else if !text.isEmpty {
                await showInbox(.words(text))
            } else if let file = providers.first(where: SharedFile.isFile) {
                // A PDF some apps hand over with no type: its own bytes say so.
                await showFile(file)
            } else {
                stop(SharedL10n.inboxOnly)
            }
        }
    }

    private var providers: [NSItemProvider] {
        (extensionContext?.inputItems as? [NSExtensionItem] ?? []).flatMap { $0.attachments ?? [] }
    }

    /// Send a photo (Shared/SendPhotoView.swift): the shared photo, and where to.
    @MainActor private func showPhoto(_ provider: NSItemProvider) async {
        let link = SharedFiles.group.link
        guard link.personal, !link.bases.isEmpty, SharedCredentials.token() != nil else {
            note.text = ShareWords.openTheApp; return
        }
        let model = SendPhotoModel.forExtension()
        let taken = await PhotoItem.jpeg(from: provider)
        show(SendPhotoForm(model: model) { [weak self] in
            if let taken {
                Button(SharedL10n.inboxInstead) {
                    Task { await self?.photoToInbox(taken, name: provider.suggestedName) }
                }
                .accessibilityIdentifier("photo-inbox")
            }
        })
        navigationItem.title = SharedL10n.photoTitle
        navigationItem.leftBarButtonItem = UIBarButtonItem(
            barButtonSystemItem: .cancel, target: self, action: #selector(done))
        let send = UIBarButtonItem(title: SharedL10n.photoSend, style: .done, target: self, action: #selector(sendPhoto))
        send.accessibilityIdentifier = "photo-send"
        let busy = UIActivityIndicatorView(style: .medium)
        busy.startAnimating()
        let sending = UIBarButtonItem(customView: busy)
        photo = model
        watching = model.objectWillChange.receive(on: RunLoop.main).sink { [weak self, weak model] _ in
            guard let model else { return }
            send.isEnabled = model.ready
            self?.navigationItem.rightBarButtonItem = model.busy ? sending : send
        }
        send.isEnabled = false
        navigationItem.rightBarButtonItem = send
        model.take(taken)
    }

    /// The sheet's form, in place of the one before it.
    @MainActor private func show<Form: View>(_ form: Form) {
        for child in children {
            child.willMove(toParent: nil)
            child.view.removeFromSuperview()
            child.removeFromParent()
        }
        let host = UIHostingController(rootView: form)
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
    }

    // MARK: the household inbox

    private var inbox: InboxShareModel?

    private func photoToInbox(_ jpeg: Data, name: String?) async {
        let copy = SharedFile.scratch()
        guard (try? jpeg.write(to: copy)) != nil else { stop(SharedL10n.inboxUnreadable); return }
        let base = name.flatMap { $0.isEmpty ? nil : ($0 as NSString).deletingPathExtension } ?? "photo"
        await showInbox(.file(InboxShare.File(url: copy, name: base + ".jpg", mime: "image/jpeg")))
    }

    /// Nothing of this can go to the inbox: why, in a sentence.
    @MainActor private func stop(_ why: String) {
        photo = nil
        show(InboxStopped(why: why))
        navigationItem.title = SharedL10n.inboxTitle
        navigationItem.leftBarButtonItem = UIBarButtonItem(
            barButtonSystemItem: .done, target: self, action: #selector(done))
        navigationItem.rightBarButtonItem = nil
    }

    private func showFile(_ provider: NSItemProvider) async {
        guard let file = await SharedFile.copy(of: provider) else { stop(SharedL10n.inboxUnreadable); return }
        guard InboxShare.isPDF(file.url) else { stop(SharedL10n.inboxOnly); return }
        await showInbox(.file(file))
    }

    @MainActor private func showInbox(_ item: InboxShare.Item) async {
        let link = SharedFiles.group.link
        guard link.personal, !link.bases.isEmpty, let token = SharedCredentials.token() else {
            note.text = ShareWords.openTheApp; return
        }
        let model = InboxShareModel(item: item) { PersonalClient(bases: link.bases, token: token, send: SharedHTTP.send) }
        inbox = model
        photo = nil
        show(InboxShareForm(model: model))
        navigationItem.title = SharedL10n.inboxTitle
        let cancel = UIBarButtonItem(barButtonSystemItem: .cancel, target: self, action: #selector(done))
        let close = UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(done))
        let send = UIBarButtonItem(title: SharedL10n.photoSend, style: .done, target: self, action: #selector(sendToInbox))
        send.accessibilityIdentifier = "inbox-send"
        let busy = UIActivityIndicatorView(style: .medium)
        busy.startAnimating()
        let sending = UIBarButtonItem(customView: busy)
        func paint(_ model: InboxShareModel) {
            send.isEnabled = model.ready
            navigationItem.leftBarButtonItem = model.ready || model.phase == .sending ? cancel : close
            navigationItem.rightBarButtonItem = model.phase == .sending ? sending : model.ready ? send : nil
        }
        watching = model.objectWillChange.receive(on: RunLoop.main).sink { [weak model] _ in
            if let model { paint(model) }
        }
        paint(model)
    }

    @objc private func sendToInbox() {
        guard let inbox else { return }
        Task { @MainActor in
            await inbox.send()
            // Kept on the phone, or refused: read, then closed by hand.
            guard inbox.said == .sent else { return }
            try? await Task.sleep(nanoseconds: 1_600_000_000)
            done()
        }
    }

    private var photo: SendPhotoModel?
    private var watching: AnyCancellable?

    @objc private func sendPhoto() {
        guard let photo else { return }
        Task { @MainActor in
            await photo.send()
            guard photo.sent?.ok == true else { return }
            // Long enough to read where it is, then back to the photo.
            try? await Task.sleep(nanoseconds: 1_600_000_000)
            done()
        }
    }

    @objc private func done() { extensionContext?.completeRequest(returningItems: nil) }

    /// The shared words, and the link where one came. A file's own address is neither.
    private func sharedText() async -> String {
        var link: String?, text = ""
        for provider in providers where link == nil && provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            if let url = try? await provider.loadItem(forTypeIdentifier: UTType.url.identifier) as? URL, !url.isFileURL {
                link = url.absoluteString
            }
        }
        for provider in providers where text.isEmpty && provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier) {
            if let words = try? await provider.loadItem(forTypeIdentifier: UTType.plainText.identifier) as? String { text = words }
        }
        return InboxShare.words(text: text, url: link)
    }

    @MainActor private func open(_ text: String) async {
        let link = SharedFiles.group.link
        guard let found = YouTubeShare.link(in: text) else { return }
        guard link.personal, let server = link.bases.first, let token = SharedCredentials.token(),
              YouTubeShare.sendURL(server: server, text: text, token: token) != nil else {
            note.text = ShareWords.openTheApp; return
        }
        // The sheet's own buttons first (#241); the page where no screen can take it.
        note.text = ShareWords.loading
        let choices = YouTubeShare.choices(status: await status(server: server, token: token), link: found)
        if choices.isEmpty { openPage(text, server: server, token: token) } else {
            showChoices(choices, link: found, text: text, server: server, token: token)
        }
    }

    /// `GET /api/media/youtube` with the app's key; nil when it does not answer.
    private func status(server: String, token: String) async -> [String: Any]? {
        guard let url = YouTubeShare.statusURL(server: server) else { return nil }
        var request = URLRequest(url: url, timeoutInterval: 10)
        request.setValue(token, forHTTPHeaderField: "X-Panel-Token")
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    }

    /// A button for each screen (and Play next / Add to its queue where one is playing),
    /// then "More ways to play" for the page.
    @MainActor private func showChoices(_ choices: [YouTubeShare.Choice], link: String, text: String,
                                        server: String, token: String) {
        note.text = nil
        let stack = UIStackView()
        stack.axis = .vertical
        stack.spacing = 10
        stack.translatesAutoresizingMaskIntoConstraints = false
        let heading = UILabel()
        heading.text = ShareWords.whereToPlay
        heading.textColor = .lightGray
        heading.font = .preferredFont(forTextStyle: .subheadline)
        heading.adjustsFontForContentSizeCategory = true
        stack.addArrangedSubview(heading)
        for choice in choices {
            let label: String
            switch choice.mode {
            case .play: label = String(format: ShareWords.onScreen, choice.name)
            case .next: label = String(format: ShareWords.nextOnScreen, choice.name)
            case .last: label = String(format: ShareWords.queueOnScreen, choice.name)
            }
            var config: UIButton.Configuration = choice.mode == .play ? .filled() : .gray()
            config.title = label
            let button = UIButton(configuration: config, primaryAction: UIAction { [weak self] _ in
                Task { await self?.send(choice, link: link, server: server, token: token) }
            })
            stack.addArrangedSubview(button)
        }
        var more = UIButton.Configuration.plain()
        more.title = ShareWords.more
        stack.addArrangedSubview(UIButton(configuration: more, primaryAction: UIAction { [weak self] _ in
            stack.removeFromSuperview()
            self?.openPage(text, server: server, token: token)
        }))
        let scroll = UIScrollView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        scroll.addSubview(stack)
        view.addSubview(scroll)
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor),
            scroll.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
            stack.topAnchor.constraint(equalTo: scroll.contentLayoutGuide.topAnchor, constant: 16),
            stack.bottomAnchor.constraint(equalTo: scroll.contentLayoutGuide.bottomAnchor, constant: -16),
            stack.leadingAnchor.constraint(equalTo: scroll.frameLayoutGuide.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: scroll.frameLayoutGuide.trailingAnchor),
        ])
        choicesView = scroll
    }

    /// The choice, sent with the app's key; the CSRF check is a double submit the app
    /// makes up itself (Shared/PersonalClient.swift). Says how it went, then closes.
    private func send(_ choice: YouTubeShare.Choice, link: String, server: String, token: String) async {
        let asked = YouTubeShare.request(choice, link: link)
        var base = server
        while base.hasSuffix("/") { base.removeLast() }
        guard let url = URL(string: base + asked.path),
              let body = try? JSONSerialization.data(withJSONObject: asked.body) else { return }
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(token, forHTTPHeaderField: "X-Panel-Token")
        let nonce = UUID().uuidString.replacingOccurrences(of: "-", with: "")
        request.setValue(nonce, forHTTPHeaderField: "X-CSRF-Token")
        request.setValue("hadash_csrf=\(nonce)", forHTTPHeaderField: "Cookie")
        let answer = try? await URLSession.shared.data(for: request)
        let code = (answer?.1 as? HTTPURLResponse)?.statusCode ?? 0
        await MainActor.run {
            choicesView?.removeFromSuperview()
            if (200..<300).contains(code) {
                switch choice.mode {
                case .play: note.text = String(format: ShareWords.sentScreen, choice.name)
                case .next: note.text = String(format: ShareWords.queuedNext, choice.name)
                case .last: note.text = String(format: ShareWords.queuedLast, choice.name)
                }
            } else {
                note.text = Self.refusal(answer?.0) ?? ShareWords.failed
            }
        }
        if (200..<300).contains(code) {
            try? await Task.sleep(nanoseconds: 1_200_000_000)
            await MainActor.run { done() }
        }
    }

    /// The server's words for a refusal: `detail`, or its `error`.
    private static func refusal(_ data: Data?) -> String? {
        guard let data, let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return nil }
        if let detail = object["detail"] as? String { return detail }
        return (object["detail"] as? [String: Any])?["error"] as? String
    }

    /// The server's own page in the sheet, for the speakers, search and the rest.
    @MainActor private func openPage(_ text: String, server: String, token: String) {
        guard let url = YouTubeShare.sendURL(server: server, text: text, token: token) else { return }
        note.text = nil
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let w = WKWebView(frame: view.bounds, configuration: config)
        w.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        w.isOpaque = false
        w.backgroundColor = view.backgroundColor
        w.navigationDelegate = self
        view.addSubview(w)
        web = w
        w.load(URLRequest(url: url))
    }

    /// The server's own pages stay here; any other link is not followed from a share.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let bases = SharedFiles.group.link.bases.compactMap { URL(string: $0)?.host }
        let host = action.request.url?.host
        decisionHandler(host != nil && bases.contains(host!) ? .allow : .cancel)
    }
}

/// A file another app shares, as a copy of the extension's own.
enum SharedFile {
    static func isPDF(_ provider: NSItemProvider) -> Bool {
        provider.hasItemConformingToTypeIdentifier(UTType.pdf.identifier)
    }

    static func isFile(_ provider: NSItemProvider) -> Bool {
        provider.hasItemConformingToTypeIdentifier(UTType.data.identifier)
            || provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier)
    }

    static func scratch() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }

    /// Nil: it could not be read.
    static func copy(of provider: NSItemProvider) async -> InboxShare.File? {
        let type = isPDF(provider) ? UTType.pdf.identifier : UTType.data.identifier
        let out = scratch()
        let name: String? = await withCheckedContinuation { done in
            provider.loadFileRepresentation(forTypeIdentifier: type) { url, _ in
                // The file is gone when this returns: copied here.
                guard let url, (try? FileManager.default.copyItem(at: url, to: out)) != nil else {
                    return done.resume(returning: nil)
                }
                done.resume(returning: url.lastPathComponent)
            }
        }
        if let name { return InboxShare.File(url: out, name: name, mime: "application/pdf") }
        // Some apps give only the file's address, or its bytes.
        let loaded = (try? await provider.loadItem(forTypeIdentifier: type))
        if let url = loaded as? URL, (try? FileManager.default.copyItem(at: url, to: out)) != nil {
            return InboxShare.File(url: out, name: url.lastPathComponent, mime: "application/pdf")
        }
        if let data = loaded as? Data, (try? data.write(to: out)) != nil {
            return InboxShare.File(url: out, name: provider.suggestedName ?? "", mime: "application/pdf")
        }
        return nil
    }
}

/// The extension's principal class (Config/ShareInfo.plist): the sheet in a navigation
/// bar, for its title and Done.
@objc(ShareNavigation)
final class ShareNavigation: UINavigationController {
    override func viewDidLoad() {
        super.viewDidLoad()
        setViewControllers([ShareViewController()], animated: false)
    }
}

/// The sheet's few words of its own (the page says the rest).
enum ShareWords {
    static let title = NSLocalizedString("share.title", value: "Send to a screen", comment: "The share sheet's title")
    static let openTheApp = NSLocalizedString("share.openTheApp", value: "Open Homeframe on this phone and set it up as your own app first.", comment: "The app is not paired as someone's own")
    static let loading = NSLocalizedString("share.loading", value: "Finding the screens…", comment: "While the screens are fetched")
    static let whereToPlay = NSLocalizedString("share.where", value: "Where to play it", comment: "Above the screens to pick")
    static let onScreen = NSLocalizedString("share.onScreen", value: "Play on %@", comment: "A screen's button: play it there now")
    static let nextOnScreen = NSLocalizedString("share.nextOnScreen", value: "Play next on %@", comment: "A playing screen's button: after what it plays")
    static let queueOnScreen = NSLocalizedString("share.queueOnScreen", value: "Add to %@’s queue", comment: "A playing screen's button: at the end of its queue")
    static let more = NSLocalizedString("share.more", value: "More ways to play", comment: "Opens the server's page: the speakers and search")
    static let sentScreen = NSLocalizedString("share.sentScreen", value: "Playing on %@.", comment: "Sent to a screen")
    static let queuedNext = NSLocalizedString("share.queuedNext", value: "Up next on %@.", comment: "It plays after what is on now")
    static let queuedLast = NSLocalizedString("share.queuedLast", value: "Added to %@’s queue.", comment: "It waits at the end of the queue")
    static let failed = NSLocalizedString("share.failed", value: "That did not work. Try again.", comment: "Sending failed")
}
