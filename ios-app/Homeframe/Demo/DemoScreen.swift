import SwiftUI
import WebKit

/// The demo house's board (DemoHouse), with its label and Leave demo over it,
/// and "Opening the demo house…" until the board has drawn: the Android
/// tablet's demo (tv-app/tablet Demo.kt).
struct DemoScreen: View {
    let folder: URL
    let isPhone: Bool
    let leave: () -> Void
    @State private var shown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var url: URL {
        let device = DemoHouse.device(isPhone: isPhone)
        return DemoHouse.url(device: device, board: DemoHouse.board(device: device, boards: DemoHouse.boards(in: folder)))
    }

    var body: some View {
        ZStack(alignment: .top) {
            Color.black.ignoresSafeArea()
            VStack(spacing: 0) {
                // A phone's glass is too narrow to cover: the label sits above its board.
                if isPhone { badge.padding(.vertical, 4).hidden() }
                DemoWebView(folder: folder, url: url, onDrawn: reveal)
                    .ignoresSafeArea(.keyboard)
                    // A phone's board sits under the status bar, like the personal app's;
                    // a tablet's runs to the bottom edge, like a room's screen.
                    .ignoresSafeArea(.container, edges: isPhone ? [] : .bottom)
                    .opacity(shown ? 1 : 0)
            }
            if !shown {
                ZStack {
                    Theme.paper.ignoresSafeArea()
                    Text(L10n.demoOpening)
                        .font(.title3)
                        .foregroundStyle(Color.white.opacity(0.8))
                        .multilineTextAlignment(.center)
                        .padding(24)
                }
                .transition(.opacity)
            }
            badge.padding(.top, isPhone ? 4 : 10)
        }
        .onAppear {
            // never held behind the label for good, whatever the page does
            DispatchQueue.main.asyncAfter(deadline: .now() + 20) { reveal() }
        }
    }

    private func reveal() {
        guard !shown else { return }
        withAnimation(.easeOut(duration: reduceMotion ? 0.1 : 0.25)) { shown = true }
    }

    /// "Demo house · made-up data" and Leave demo, top center over the board.
    private var badge: some View {
        HStack(spacing: 12) {
            Text(L10n.demoLabel)
                .font(.subheadline)
                .foregroundStyle(.white)
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
            Button(L10n.demoLeave, action: leave)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.accent)
                .padding(.horizontal, 12)
                .frame(minHeight: 44)
                .accessibilityIdentifier("demo.leave")
        }
        .padding(.leading, 18)
        .padding(.trailing, 6)
        .padding(.vertical, 2)
        .background(Color.black.opacity(0.67), in: Capsule())
        .padding(.horizontal, 12)
    }
}

/// The web view of the demo: the bundle's files through `DemoFiles`, a content
/// blocker that refuses every other load, nothing kept after it closes.
struct DemoWebView: UIViewRepresentable {
    let folder: URL
    let url: URL
    /// The page has finished loading and has had a moment to draw.
    let onDrawn: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onDrawn: onDrawn) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(DemoFiles(folder: folder), forURLScheme: DemoHouse.scheme)
        // Nothing of the demo stays: no cookies, no storage, no cache on disk.
        config.websiteDataStore = .nonPersistent()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.defaultWebpagePreferences.preferredContentMode = .mobile
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.isOpaque = false
        view.backgroundColor = .black
        view.scrollView.backgroundColor = .black
        view.scrollView.contentInsetAdjustmentBehavior = .never
        view.scrollView.bounces = false
        view.allowsLinkPreview = false
        view.accessibilityIdentifier = "demo.board"
        #if DEBUG
        // The page's errors in the app's log (debug builds only).
        config.userContentController.addUserScript(WKUserScript(source: """
            addEventListener('error', e => webkit.messageHandlers.demoLog.postMessage('error: ' + e.message + ' ' + (e.filename || '') + ':' + (e.lineno || '')));
            addEventListener('unhandledrejection', e => webkit.messageHandlers.demoLog.postMessage('rejection: ' + String(e.reason && (e.reason.stack || e.reason))));
            const err = console.error.bind(console);
            console.error = (...a) => { webkit.messageHandlers.demoLog.postMessage('console: ' + a.join(' ')); err(...a); };
            """, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        config.userContentController.add(DemoLog(), name: "demoLog")
        if #available(iOS 16.4, *) { view.isInspectable = true }
        #endif
        context.coordinator.view = view
        context.coordinator.url = url
        // The page opens only once every other load is blocked.
        WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: "homeframe-demo-offline", encodedContentRuleList: DemoHouse.blockRules
        ) { [weak coordinator = context.coordinator] list, error in
            // No blocker, no page: the demo never opens with the network open.
            if let error { NSLog("homeframe-demo: the content blocker did not compile: %@", String(describing: error)) }
            guard let coordinator, let view = coordinator.view, let list else { return }
            view.configuration.userContentController.add(list)
            if let url = coordinator.url { view.load(URLRequest(url: url)) }
        }
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate {
        let onDrawn: () -> Void
        weak var view: WKWebView?
        var url: URL?

        init(onDrawn: @escaping () -> Void) { self.onDrawn = onDrawn }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            // The demo never leaves itself: no link out, not even to Safari.
            guard let url = action.request.url else { return decisionHandler(.cancel) }
            let local = ["about", "data", "blob"].contains(url.scheme?.lowercased() ?? "")
            decisionHandler(DemoHouse.ours(url) || local ? .allow : .cancel)
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            // the page's scripts have run (the board starts in them): a moment to draw
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [onDrawn] in onDrawn() }
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            // iOS took the page's process (memory): open it again.
            if let url { webView.load(URLRequest(url: url)) }
        }
    }
}

#if DEBUG
/// The demo page's errors, in the app's log.
final class DemoLog: NSObject, WKScriptMessageHandler {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        NSLog("homeframe-demo page %@", String(describing: message.body))
    }
}
#endif

/// Serves the demo's files from the bundle at `homeframe-demo://house/demo/…`;
/// anything else is a 404. Read off the main thread.
final class DemoFiles: NSObject, WKURLSchemeHandler {
    private let folder: URL
    private let queue = DispatchQueue(label: "app.homeframe.demo.files", qos: .userInitiated)
    /// The tasks WebKit has stopped: never answered after that.
    private var stopped = Set<ObjectIdentifier>()

    init(folder: URL) { self.folder = folder }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return task.didFailWithError(URLError(.badURL)) }
        let file = DemoHouse.file(for: url, in: folder)
        queue.async { [weak self] in
            let data = file.flatMap { try? Data(contentsOf: $0) }
            DispatchQueue.main.async {
                guard let self, self.stopped.remove(ObjectIdentifier(task)) == nil else { return }
                var headers = ["Cache-Control": "no-store"]
                let status: Int
                if let file, let data {
                    status = 200
                    headers["Content-Type"] = DemoHouse.mime(for: file)
                    headers["Content-Length"] = String(data.count)
                    if file.pathExtension.lowercased() == "html" {
                        headers["Content-Security-Policy"] = DemoHouse.contentPolicy
                    }
                } else {
                    status = 404
                    headers["Content-Type"] = "text/plain; charset=utf-8"
                }
                #if DEBUG
                NSLog("homeframe-demo %d %@", status, url.absoluteString)
                #endif
                let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1",
                                               headerFields: headers)!
                task.didReceive(response)
                task.didReceive(data ?? Data())
                task.didFinish()
            }
        }
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {
        stopped.insert(ObjectIdentifier(task))
    }
}
