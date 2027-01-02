import PhotosUI
import SwiftUI
import UIKit
import WebKit

/// The board, full screen: a web view with nothing of a browser around it.
struct BoardWebView: UIViewRepresentable {
    let url: URL?
    /// Counts up to ask for the same page again.
    let reloads: Int
    var use: Use = .room
    /// The server's own addresses: what stays in the app, and who may ask for its settings.
    var servers: [String] = []
    let onLoaded: () -> Void
    let onFailed: () -> Void
    /// A finger went down at this point (from the top left); the page still gets the touch.
    let onTouch: (CGPoint) -> Void
    /// The personal board's menu asked for the app's settings.
    var onSettings: () -> Void = {}
    /// A room's screen: how its alarms ask the page what it is ringing.
    var page: PageBridge?
    /// The page asked to hide (false) or show (true) the + over the board (#411);
    /// shown again for every new page, which asks again if it offers its own.
    var onQuickButton: (Bool) -> Void = { _ in }
    /// Someone's own app: what its page is told of home or away (#400), once it
    /// is there and at each change.
    var whereScript: String?

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        // The board chimes and plays clips by itself: nobody taps a wall to allow it.
        config.mediaTypesRequiringUserActionForPlayback = []
        // The board lays itself out for the glass it gets (a phone's is a phone's):
        // never the desktop page an iPad's Safari would ask for.
        config.defaultWebpagePreferences.preferredContentMode = .mobile
        if use == .personal {
            // Someone's own app: its board may ask for the app's Settings screen
            // (frontend core/app-bridge.js). A room's screen has no such object.
            config.userContentController.addUserScript(WKUserScript(
                source: AppBridge.script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
            config.userContentController.add(
                WeakMessageHandler(context.coordinator), name: AppBridge.handler)
        }
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.isOpaque = false
        view.backgroundColor = .black
        view.scrollView.backgroundColor = .black
        view.scrollView.contentInsetAdjustmentBehavior = .never
        view.scrollView.bounces = false
        // A room's screen is not a browser; someone's own app goes back with a swipe.
        view.allowsBackForwardNavigationGestures = use == .personal
        view.allowsLinkPreview = false
        let touches = TouchObserver(target: context.coordinator, action: #selector(Coordinator.touched(_:)))
        touches.delegate = context.coordinator
        view.addGestureRecognizer(touches)
        page?.attach(view)
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {
        context.coordinator.parent = self
        context.coordinator.tellWhere(view)
        let wanted = Coordinator.Load(url: url, reloads: reloads)
        guard wanted != context.coordinator.shown, let url else { return }
        context.coordinator.shown = wanted
        view.load(URLRequest(url: url, cachePolicy: .reloadRevalidatingCacheData))
    }

    final class Coordinator: NSObject, WKNavigationDelegate, UIGestureRecognizerDelegate,
                             WKScriptMessageHandler, PHPickerViewControllerDelegate {
        struct Load: Equatable {
            var url: URL?
            var reloads: Int
        }

        var parent: BoardWebView
        var shown: Load?

        init(_ parent: BoardWebView) { self.parent = parent }

        @objc func touched(_ recognizer: TouchObserver) {
            // Once per finger: the action is sent again as the touch ends.
            guard recognizer.state == .began, let point = recognizer.began else { return }
            parent.onTouch(point)
        }

        func gestureRecognizer(
            _ recognizer: UIGestureRecognizer,
            shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer
        ) -> Bool { true }

        func userContentController(_ controller: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            // Only the server's own page, in the main frame, and only as someone's own app.
            guard message.name == AppBridge.handler, message.frameInfo.isMainFrame,
                  AppBridge.maySettings(use: parent.use, page: message.webView?.url?.absoluteString,
                                        servers: parent.servers) else { return }
            if (message.body as? String) == "settings" { return parent.onSettings() }
            guard let request = AppBridge.Request.parse(message.body), let view = message.webView else { return }
            answer(request, in: view)
        }

        /// What the page asked (frontend core/native.js): one answer per request, always.
        private func answer(_ request: AppBridge.Request, in view: WKWebView) {
            let done = { (ok: Bool, result: [String: Any]?, error: String?) in
                view.evaluateJavaScript(AppBridge.reply(id: request.id, ok: ok, result: result, error: error))
            }
            switch request.cmd {
            case "hello":
                done(true, AppBridge.hello, nil)
            case "haptic":
                let style: UIImpactFeedbackGenerator.FeedbackStyle =
                    request.args["style"] == "medium" ? .medium : request.args["style"] == "heavy" ? .heavy : .light
                UIImpactFeedbackGenerator(style: style).impactOccurred()
                done(true, nil, nil)
            case "share":
                var items: [Any] = []
                if let text = request.args["text"], !text.isEmpty { items.append(text) }
                if let link = request.args["url"], let url = URL(string: link),
                   url.scheme == "https" || url.scheme == "http" { items.append(url) }
                guard !items.isEmpty, let top = Self.top(of: view) else { return done(false, nil, "nothing") }
                let sheet = UIActivityViewController(activityItems: items, applicationActivities: nil)
                sheet.popoverPresentationController?.sourceView = view
                sheet.completionWithItemsHandler = { _, completed, _, _ in done(completed, nil, completed ? nil : "cancelled") }
                top.present(sheet, animated: true)
            case "quickButton":
                guard let shown = AppBridge.quickButtonShown(request.args) else { return done(false, nil, "unknown") }
                parent.onQuickButton(shown)
                done(true, nil, nil)
            case "quickAdd":
                PersonalRuntime.shared.show(.quick(nil))
                done(true, nil, nil)
            case "timers":
                Task { @MainActor in await PersonalRuntime.shared.phoneTimers?.refresh() }
                done(true, nil, nil)
            case "sendPhoto":
                PersonalRuntime.shared.show(.photo)
                done(true, nil, nil)
            case "biometric":
                // `answer` only ever runs for someone's own app and the server's own page (above).
                let vault = PersonalRuntime.shared.pinVault
                switch request.args["action"] {
                case "status":
                    done(true, ["kept": vault.kept, "label": vault.useLabel], nil)
                case "unlock":
                    Task { @MainActor in
                        let pin = await vault.unlock(reason: request.args["reason"] ?? "")
                        done(pin != nil, pin.map { ["secret": $0] }, pin == nil ? "cancelled" : nil)
                    }
                case "offer":
                    guard let pin = request.args["secret"], let mark = request.args["mark"],
                          vault.offers(pin: pin, mark: mark), let top = Self.top(of: view) else {
                        return done(false, nil, "not offered")
                    }
                    // Asked by the app itself, so no page can have a PIN kept by saying so.
                    let ask = UIAlertController(title: vault.offerTitle, message: vault.offerDetail, preferredStyle: .alert)
                    ask.addAction(UIAlertAction(title: PersonalL10n.pinNotNow, style: .cancel) { _ in
                        vault.declined = true
                        done(false, nil, "cancelled")
                    })
                    let yes = UIAlertAction(title: vault.useLabel, style: .default) { _ in
                        Task { @MainActor in
                            let kept = await vault.keep(pin: pin, mark: mark)
                            done(kept, nil, kept ? nil : "cancelled")
                        }
                    }
                    ask.addAction(yes)
                    ask.preferredAction = yes
                    top.present(ask, animated: true)
                case "forget":
                    vault.forget()
                    done(true, nil, nil)
                default:
                    done(false, nil, "unknown")
                }
            case "photo":
                guard picking == nil, let top = Self.top(of: view) else { return done(false, nil, "busy") }
                var config = PHPickerConfiguration()
                config.filter = .images
                config.selectionLimit = 1
                let picker = PHPickerViewController(configuration: config)
                picker.delegate = self
                picking = (request.id, view)
                top.present(picker, animated: true)
            default:
                done(false, nil, "unsupported")
            }
        }

        /// The photo picker's request waiting for its answer.
        private var picking: (id: Int, view: WKWebView)?

        func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
            picker.dismiss(animated: true)
            guard let (id, view) = picking else { return }
            picking = nil
            let send = { (script: String) in DispatchQueue.main.async { view.evaluateJavaScript(script) } }
            guard let item = results.first?.itemProvider, item.canLoadObject(ofClass: UIImage.self) else {
                return send(AppBridge.reply(id: id, ok: false, error: "cancelled"))
            }
            item.loadObject(ofClass: UIImage.self) { object, _ in
                // A phone's photo is large: sent as a JPEG of at most 2048 px, as Send a photo keeps it.
                guard let image = object as? UIImage, let data = Self.jpeg(image, longest: 2048) else {
                    return send(AppBridge.reply(id: id, ok: false, error: "unreadable"))
                }
                send(AppBridge.reply(id: id, ok: true, result: [
                    "data": data.base64EncodedString(), "name": "photo.jpg", "type": "image/jpeg",
                ]))
            }
        }

        private static func jpeg(_ image: UIImage, longest: CGFloat) -> Data? {
            let size = image.size
            let scale = min(1, longest / max(size.width, size.height, 1))
            let target = CGSize(width: size.width * scale, height: size.height * scale)
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            let drawn = UIGraphicsImageRenderer(size: target, format: format).image { _ in
                image.draw(in: CGRect(origin: .zero, size: target))
            }
            return drawn.jpegData(compressionQuality: 0.85)
        }

        /// The screen over the board, to show a system sheet from.
        private static func top(of view: UIView) -> UIViewController? {
            var top = view.window?.rootViewController
            while let shown = top?.presentedViewController { top = shown }
            return top
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            // Someone's own app: a link out of the house opens in the phone's
            // browser. A room's screen never leaves by a tap; its pages are the server's.
            guard parent.use == .personal, action.targetFrame?.isMainFrame != false,
                  let url = action.request.url,
                  !LinkPolicy.staysInApp(url: url.absoluteString, servers: parent.servers,
                                         tapped: action.navigationType == .linkActivated)
            else { return decisionHandler(.allow) }
            decisionHandler(.cancel)
            UIApplication.shared.open(url)
        }

        /// What the page showing now was told of home or away.
        private var toldWhere: String?

        func tellWhere(_ view: WKWebView, again: Bool = false) {
            if again { toldWhere = nil }
            let wanted = parent.whereScript ?? (toldWhere == nil ? nil : WherePolicy.silence)
            guard let script = wanted, script != toldWhere, !view.isLoading,
                  AppBridge.maySettings(use: parent.use, page: view.url?.absoluteString, servers: parent.servers)
            else { return }
            toldWhere = script
            view.evaluateJavaScript(script)
        }

        func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
            // A new page: the + is back until it asks otherwise (an older page never does).
            parent.onQuickButton(true)
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            tellWhere(webView, again: true)
            parent.onLoaded()
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { parent.onFailed() }
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { parent.onFailed() }
        }

        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
            // A proxy's 502 while the server restarts is a page too, as far as
            // WebKit is concerned: the waiting face, not an error on a wall.
            if response.isForMainFrame, let http = response.response as? HTTPURLResponse,
               http.statusCode >= 500 {
                decisionHandler(.cancel)
                parent.onFailed()
                return
            }
            decisionHandler(.allow)
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            // iOS took the page's process (memory): start it again.
            shown = nil
            parent.onFailed()
        }
    }
}

/// Sees where each finger goes down and takes nothing: the page's own taps,
/// scrolls and long presses all still happen.
final class TouchObserver: UIGestureRecognizer {
    private(set) var began: CGPoint?

    override init(target: Any?, action: Selector?) {
        super.init(target: target, action: action)
        cancelsTouchesInView = false
        delaysTouchesBegan = false
        delaysTouchesEnded = false
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        began = touches.first?.location(in: view)
        state = .began
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) { state = .ended }
    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) { state = .cancelled }
    override func canPrevent(_ other: UIGestureRecognizer) -> Bool { false }
    override func canBePrevented(by other: UIGestureRecognizer) -> Bool { false }
}

/// The content controller keeps its handler alive; this keeps the coordinator from being kept with it.
final class WeakMessageHandler: NSObject, WKScriptMessageHandler {
    private weak var target: WKScriptMessageHandler?
    init(_ target: WKScriptMessageHandler) { self.target = target }

    func userContentController(_ controller: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        target?.userContentController(controller, didReceive: message)
    }
}
