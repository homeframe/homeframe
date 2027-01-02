import XCTest
@testable import Homeframe

/// Favorites used outside the app (#400): what the phone keeps, and what a press sends.
@MainActor
final class FavoritesTests: XCTestCase {
    private let light: [String: Any] = ["id": "light.kitchen", "name": "Kitchen", "domain": "light",
                                        "kind": "toggle", "on": false, "available": true]
    private let scene: [String: Any] = ["id": "scene.movie", "name": "Movie", "domain": "scene",
                                        "kind": "run", "on": false, "available": true]

    private func loader(_ server: PersonalServer, personal: Bool = true) -> WidgetLoader {
        let files = scratchFiles()
        files.save(AppLink(personal: personal, lan: "http://192.0.2.10:8080", publicURL: "https://home.example.com",
                           lastGood: "", person: "Sam", tileEntity: "", tileName: ""))
        return WidgetLoader(files: files, token: { "key-1" }, send: server.send)
    }

    private func answering() -> PersonalServer {
        let server = PersonalServer()
        server.personal = ["use": "personal", "favorites": [light, scene, ["id": "nonsense"]]]
        return server
    }

    func testTheServersListIsKeptAndAnAnswerWithoutItLeavesItAlone() async {
        let server = answering()
        let loader = loader(server)
        let listed = await loader.favorites()
        XCTAssertEqual(listed.map(\.id), ["light.kitchen", "scene.movie"])
        XCTAssertEqual(server.calls(to: "/api/agent/personal").last?.query, "widgets=favorites")
        server.personal = ["use": "personal"]
        let kept = await loader.favorites()
        XCTAssertEqual(kept.count, 2, "Home Assistant away is not no favorites")
        server.personal = ["use": "personal", "favorites": [[String: Any]]()]
        let none = await loader.favorites()
        XCTAssertEqual(none, [], "unpinned, or no longer allowed")
    }

    func testAPressIsSentAsOnOffOrRunNeverAsTheOtherWay() async {
        let server = answering()
        let loader = loader(server)
        var on = light
        on["on"] = true
        server.favoriteAnswer = (200, ["ok": true, "favorite": on])
        let pressed = await loader.press("light.kitchen", .toggle)
        guard case .done(let item) = pressed else { return XCTFail("\(pressed)") }
        XCTAssertTrue(item.on)
        XCTAssertEqual(item.doneWords, "Kitchen: On.")
        func sent() -> String? { server.calls(to: "/api/agent/personal/favorite").last?.body["action"] as? String }
        XCTAssertEqual(sent(), "on")
        XCTAssertEqual(loader.files.snapshot.favorites?.first?.on, true, "the next widget drawn shows it")
        server.favoriteAnswer = (200, ["ok": true, "favorite": scene])
        let ran = await loader.press("scene.movie", .toggle)
        XCTAssertEqual(ran, .done(FavoriteItem.from(scene)!))
        XCTAssertEqual(sent(), "run")
    }

    func testTheServersNoIsSaidInItsWordsAndNothingIsKept() async {
        let server = answering()
        let loader = loader(server)
        server.favoriteAnswer = (422, ["detail": "Open Homeframe for that one."])
        let refused = await loader.press("light.kitchen", .on)
        XCTAssertEqual(refused, .failed("Open Homeframe for that one."))
        // One that is not theirs is not even sent.
        let before = server.calls(to: "/api/agent/personal/favorite").count
        let gone = await loader.press("lock.front", .toggle)
        XCTAssertEqual(gone, .failed(SharedL10n.favoriteGone))
        XCTAssertEqual(server.calls(to: "/api/agent/personal/favorite").count, before)
        server.deadHosts = ["192.0.2.10", "home.example.com"]
        let away = await loader.press("light.kitchen", .on)
        XCTAssertEqual(away, .failed(SharedL10n.controlAway))
    }

    func testARoomsScreenHasNone() async {
        let server = answering()
        let loader = loader(server, personal: false)
        let listed = await loader.favorites()
        XCTAssertEqual(listed, [])
        let pressed = await loader.press("light.kitchen", .on)
        XCTAssertEqual(pressed, .failed(SharedL10n.controlPersonalOnly))
        XCTAssertTrue(server.calls.isEmpty)
    }
}
