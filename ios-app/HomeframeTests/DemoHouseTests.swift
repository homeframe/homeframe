import XCTest
@testable import Homeframe

/// "Try a demo house" (Demo/DemoHouse.swift): what is the demo's own, which
/// board, and the way in and out of it from pairing.
final class DemoHouseTests: XCTestCase {
    private func folder(boards: [String]? = ["kitchen-window", "livingroom-window"]) throws -> URL {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("demo-\(UUID().uuidString)", isDirectory: true)
        let app = root.appendingPathComponent("demo/app", isDirectory: true)
        try FileManager.default.createDirectory(at: app, withIntermediateDirectories: true)
        try Data("<p>board</p>".utf8).write(to: app.appendingPathComponent("index.html"))
        if let boards {
            try JSONSerialization.data(withJSONObject: boards)
                .write(to: root.appendingPathComponent("demo/boards.json"))
        }
        addTeardownBlock { try? FileManager.default.removeItem(at: root) }
        return root
    }

    func testTheAddressIsTheBoardPageAsTheWebDemosDevice() {
        let url = DemoHouse.url(device: "phone", board: "livingroom-window")
        XCTAssertEqual(url.absoluteString,
                       "homeframe-demo://house/demo/app/index.html?as=phone&dashboard=livingroom-window")
        XCTAssertTrue(DemoHouse.ours(url))
        XCTAssertEqual(DemoHouse.device(isPhone: true), "phone")
        XCTAssertEqual(DemoHouse.device(isPhone: false), "tablet")
    }

    func testOnlyTheDemosOwnAddressesAreOurs() {
        XCTAssertTrue(DemoHouse.ours(URL(string: "homeframe-demo://house/demo/assets/app.js")!))
        XCTAssertFalse(DemoHouse.ours(URL(string: "https://house/demo/app/index.html")!))
        XCTAssertFalse(DemoHouse.ours(URL(string: "homeframe-demo://elsewhere/demo/app/index.html")!))
        XCTAssertFalse(DemoHouse.ours(URL(string: "homeframe-demo://house/api/state")!))
        XCTAssertFalse(DemoHouse.ours(URL(string: "http://192.0.2.10:8080/demo/app/index.html")!))
    }

    func testFilesComeFromTheFolderAndNeverFromOutsideIt() throws {
        let root = try folder()
        let page = DemoHouse.file(for: URL(string: "homeframe-demo://house/demo/app/index.html?as=phone")!, in: root)
        XCTAssertEqual(page?.standardizedFileURL.path,
                       root.appendingPathComponent("demo/app/index.html").standardizedFileURL.path)
        XCTAssertNil(DemoHouse.file(for: URL(string: "homeframe-demo://house/demo/../../etc/passwd")!, in: root))
        XCTAssertNil(DemoHouse.file(for: URL(string: "homeframe-demo://house/demo/%2E%2E/%2E%2E/x")!, in: root))
        XCTAssertNil(DemoHouse.file(for: URL(string: "https://example.com/demo/app/index.html")!, in: root))
    }

    func testTheBoardIsTheWebDemosForTheDeviceElseTheFirst() throws {
        XCTAssertEqual(DemoHouse.board(device: "tablet", boards: ["livingroom-window", "kitchen-window"]), "kitchen-window")
        XCTAssertEqual(DemoHouse.board(device: "phone", boards: ["livingroom-window"]), "livingroom-window")
        XCTAssertEqual(DemoHouse.board(device: "tablet", boards: ["bedroom-window"]), "bedroom-window")
        XCTAssertEqual(DemoHouse.board(device: "tablet", boards: []), "kitchen-window")
        XCTAssertEqual(DemoHouse.boards(in: try folder()), ["kitchen-window", "livingroom-window"])
        XCTAssertEqual(DemoHouse.boards(in: try folder(boards: nil)), [])
    }

    func testTypesAndTheBlockerRules() throws {
        XCTAssertEqual(DemoHouse.mime(for: URL(fileURLWithPath: "/a/b.js")), "text/javascript; charset=utf-8")
        XCTAssertEqual(DemoHouse.mime(for: URL(fileURLWithPath: "/a/b.woff2")), "font/woff2")
        XCTAssertEqual(DemoHouse.mime(for: URL(fileURLWithPath: "/a/b.HTML")), "text/html; charset=utf-8")
        let rules = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(DemoHouse.blockRules.utf8)) as? [[String: Any]])
        XCTAssertEqual(rules.count, 5)
        XCTAssertFalse(DemoHouse.contentPolicy.contains("http"))
    }

    func testABuildWithoutTheDemoHouseHasNone() {
        XCTAssertNil(DemoHouse.folder(in: Bundle(for: DemoHouseTests.self)))
    }

    @MainActor
    func testTryADemoHouseFromPairingAndLeaveBackToIt() throws {
        let root = try folder()
        let defaults = scratchDefaults()
        let store = PairingStore(defaults: defaults, secrets: MemorySecrets())
        func app() -> AppModel {
            AppModel(store: store, glass: FakeGlass(), transport: FakeServer(), pairTransport: FakeServer(),
                     device: DeviceIdentity(label: "iPhone", form: "phone", appVersion: "0.1.0"),
                     options: DebugOptions(skipDiscovery: true), liveSockets: false, demoFolder: root)
        }
        let first = app()
        first.choose(.personal)
        first.startDemo()
        guard case .demo(let shown) = first.phase else { return XCTFail("the demo house") }
        XCTAssertEqual(shown, root)
        XCTAssertNil(store.load(), "nothing is paired by the demo")

        // It is still the demo after the app starts again, until it is left.
        let again = app()
        guard case .demo = again.phase else { return XCTFail("the demo again") }
        again.leaveDemo()
        guard case .setup(let model) = again.phase else { return XCTFail("back to pairing") }
        XCTAssertEqual(model.use, .personal)
        model.stop()
        XCTAssertFalse(store.demo)
    }

    @MainActor
    func testNoDemoHouseNoWayIn() {
        let store = PairingStore(defaults: scratchDefaults(), secrets: MemorySecrets())
        store.demo = true
        let app = AppModel(store: store, glass: FakeGlass(), transport: FakeServer(), pairTransport: FakeServer(),
                           device: DeviceIdentity(label: "iPad", form: "tablet", appVersion: "0.1.0"),
                           options: DebugOptions(skipDiscovery: true), liveSockets: false)
        guard case .chooseUse = app.phase else { return XCTFail("the first screen, with no demo in the build") }
        app.choose(.room)
        app.startDemo()
        guard case .setup(let model) = app.phase else { return XCTFail("still pairing") }
        model.stop()
    }
}
