import XCTest
@testable import Homeframe

private final class FakeNetwork: NetworkLooking {
    var now: (wifi: Bool, vpn: Bool) = (true, false)
    var homeHosts: Set<String> = ["192.0.2.10"]
    func isHome(host: String) async -> Bool { homeHosts.contains(host) }
}

@MainActor
private final class FakeLocation: Locating {
    var access: PlaceAccess = .notAsked
    /// What iOS's questions are answered with.
    var answer: PlaceAccess = .whileUsing
    var here: Fix?
    var asked: [Bool] = []
    var fixes = 0
    var watched: HomeSpot?
    var crossed: ((Bool) -> Void)?

    func ask(always: Bool) async -> PlaceAccess {
        asked.append(always)
        access = answer
        return access
    }
    func fix() async -> Fix? {
        fixes += 1
        return access.allowed ? here : nil
    }
    func watch(_ home: HomeSpot?) { watched = home }
}

final class HouseholdUnsureTests: XCTestCase {
    func testNobodysHomeIsNotSaidWhileSomebodyIsNotKnown() {
        func line(_ object: [String: Any]) -> String? { Household.from(object)?.homeLine }
        XCTAssertEqual(line(["home": [], "away": ["Sam"]]), "Nobody’s home")
        XCTAssertEqual(line(["home": [], "away": ["Sam"], "unsure": true]), "Out: Sam")
        XCTAssertEqual(line(["home": [], "away": [], "unsure": true]), "Not known who’s home")
        XCTAssertEqual(line(["home": ["Alex"], "away": ["Sam"], "unsure": true]), "Home: Alex")
    }
}

final class WherePolicyTests: XCTestCase {
    private let home = WherePolicy.Look(wifi: true, vpn: false, homeKnown: true, homeAnswered: true, elsewhere: false)

    private func state(_ change: (inout WherePolicy.Look) -> Void, misses: Int = 0) -> WherePolicy.State? {
        var look = home
        change(&look)
        return WherePolicy.decide(look, misses: misses).0
    }

    func testTheNetwork() {
        XCTAssertEqual(state { _ in }, .home)
        XCTAssertNil(state { $0.wifi = false }, "answered over mobile data: something carries it there")
        XCTAssertNil(state { $0.vpn = true }, "a VPN reaches home from anywhere")
        XCTAssertNil(state { $0.homeKnown = false }, "only a public address is known")
        let out: (inout WherePolicy.Look) -> Void = { $0.homeAnswered = false; $0.elsewhere = true }
        XCTAssertEqual(state { out(&$0); $0.wifi = false }, .away)
        XCTAssertNil(state(out), "one slow answer at home is not leaving")
        XCTAssertEqual(state(out, misses: 1), .away)
        XCTAssertNil(state({ $0.homeAnswered = false }, misses: 1), "the server is down: it says nothing")
    }

    func testAPlace() {
        XCTAssertEqual(WherePolicy.place(distance: 40, accuracy: 65), .home)
        XCTAssertEqual(WherePolicy.place(distance: 900, accuracy: 100), .away)
        XCTAssertNil(WherePolicy.place(distance: 180, accuracy: 50), "in between")
        XCTAssertNil(WherePolicy.place(distance: 40, accuracy: 3000), "Precise Location off")
        XCTAssertNil(WherePolicy.place(distance: 900, accuracy: 3000))
        XCTAssertNil(WherePolicy.place(distance: 40, accuracy: -1))
    }

    func testWhichOfThemCounts() {
        XCTAssertEqual(WherePolicy.merge(network: .home, place: .away, watching: false), .home)
        XCTAssertEqual(WherePolicy.merge(network: .away, place: .home, watching: false), .home, "mobile data at home")
        XCTAssertEqual(WherePolicy.merge(network: .away, place: nil, watching: false), .away)
        XCTAssertNil(WherePolicy.merge(network: .away, place: nil, watching: true), "the circle says when they leave")
    }

    func testAHomeNetworksAddressesAndNames() {
        for ip in ["192.168.50.5", "10.1.2.3", "172.16.0.9", "fd00::1", "fe80::1%en0", "::ffff:192.168.50.5"] {
            XCTAssertTrue(WherePolicy.isHomeAddress(ip), ip)
        }
        for ip in ["203.0.113.5", "100.100.1.1", "172.32.0.1", "2001:db8::1", "::1", ""] {
            XCTAssertFalse(WherePolicy.isHomeAddress(ip), ip)
        }
        for name in ["server", "server.local", "house.home.arpa"] { XCTAssertTrue(WherePolicy.isHomeName(name), name) }
        for name in ["home.example.com", "192.168.50.5", "fd00::1", ""] { XCTAssertFalse(WherePolicy.isHomeName(name), name) }
    }
}

@MainActor
final class PhoneWhereTests: XCTestCase {
    private let lan = "http://192.0.2.10:8080"
    private let out = "https://home.example.com"
    private let spot = HomeSpot(latitude: 10, longitude: 20)
    private var server: PersonalServer!
    private var net: FakeNetwork!
    private var location: FakeLocation!
    private var secrets: MemorySecrets!
    private var defaults: UserDefaults!
    private var store: PairingStore!

    private func make() -> (PersonalSync, PhoneWhere) {
        server = PersonalServer()
        server.personal["public_url"] = out
        net = FakeNetwork()
        location = FakeLocation()
        secrets = MemorySecrets()
        defaults = scratchDefaults()
        store = PairingStore(defaults: defaults, secrets: secrets)
        store.save(Pairing(serverURL: lan, panelId: "sams-iphone", token: "key-1", discoverySecret: ""))
        store.use = .personal
        store.known = KnownServers(publicURL: out, lastGood: lan)
        let sync = PersonalSync(store: store, prefs: PersonalPrefs(defaults: defaults), files: scratchFiles(),
                                notifier: FakeMessageNotifier(), send: server.send, form: "phone")
        let it = PhoneWhere(store: store, secrets: secrets, defaults: defaults, send: server.send,
                            network: net, location: location)
        sync.phoneWhere = it
        return (sync, it)
    }

    private func leave() {
        net.now = (false, false)
        net.homeHosts = []
        server.deadHosts = ["192.0.2.10"]
    }

    private var posts: [[String: Any]] {
        server.calls(to: "/api/agent/personal/where").filter { $0.method == "POST" }.map(\.body)
    }

    func testItSaysNothingUntilItIsTurnedOn() async {
        let (sync, it) = make()
        await sync.poll(recheckLan: true)
        leave()
        await sync.poll(recheckLan: true)
        XCTAssertTrue(posts.isEmpty)
        XCTAssertNil(it.shown.state)
        XCTAssertTrue(location.asked.isEmpty)
        XCTAssertEqual(location.fixes, 0)
    }

    func testTheHomeNetworkSaysItWithNoPermissionAndOnlyWhenItChanges() async {
        let (sync, it) = make()
        await assertSame(await it.turnOn(), .done)
        XCTAssertEqual(server.whereState, "home")
        await sync.poll()
        await sync.poll()
        XCTAssertEqual(posts.count, 2, "turned on, home; then nothing new to say")
        leave()
        await sync.poll()
        XCTAssertEqual(server.whereState, "away")
        XCTAssertEqual(it.shown.state, .away)
        for body in posts { XCTAssertTrue(Set(body.keys).isSubset(of: ["on", "state"])) }
        XCTAssertTrue(location.asked.isEmpty)
    }

    func testTurnedOffDeletesItEvenWhenTheServerWasAway() async {
        let (sync, it) = make()
        _ = await it.turnOn()
        server.deadHosts = ["192.0.2.10", "home.example.com"]
        await it.turnOff()
        XCTAssertFalse(it.on)
        XCTAssertTrue(it.shown.offWaiting)
        XCTAssertTrue(server.whereOn)
        server.deadHosts = []
        await sync.poll()
        XCTAssertFalse(server.whereOn)
        XCTAssertFalse(it.shown.offWaiting)
    }

    func testHomeAssistantFirst() async {
        let (sync, it) = make()
        _ = await it.turnOn()
        server.personal["where"] = ["on": false, "state": NSNull(), "by": "home_assistant"]
        await sync.poll()
        XCTAssertFalse(it.on)
        XCTAssertTrue(it.shown.byHomeAssistant)
        server.whereRefusal = (409, ["detail": "Home Assistant says it."])
        await assertSame(await it.turnOn(), .refused("Home Assistant says it."))
        XCTAssertFalse(it.on)
    }

    func testItsPlaceIsKeptHereAndNeverSent() async {
        let (sync, it) = make()
        _ = await it.turnOn()
        location.here = Fix(spot: spot, accuracy: 3000)
        await assertSame(await it.homeIsHere(), .rough)
        location.here = Fix(spot: spot, accuracy: 20)
        await assertSame(await it.homeIsHere(), .done)
        XCTAssertEqual(location.asked, [false], "never Always")
        XCTAssertNotNil(secrets.get("home-spot"))
        XCTAssertNil(defaults.dictionaryRepresentation().values.first { "\($0)".contains("latitude") })
        // At home on mobile data: the place knows better than the network.
        leave()
        let before = location.fixes
        await sync.poll(recheckLan: true)
        XCTAssertEqual(it.shown.state, .home)
        location.here = Fix(spot: HomeSpot(latitude: 10.1, longitude: 20), accuracy: 20)
        await sync.poll(recheckLan: true)
        XCTAssertEqual(server.whereState, "away")
        XCTAssertEqual(location.fixes, before + 2)
        await sync.poll()
        XCTAssertEqual(location.fixes, before + 2, "one look when the app opens, not at each check")
        for call in server.calls {
            XCTAssertFalse(String(decoding: call.raw, as: UTF8.self).contains("10."), call.path)
            XCTAssertFalse(call.query.contains("lat"))
        }
        await it.turnOff()
        XCTAssertNil(secrets.get("home-spot"))
    }

    func testClosedIsItsOwnStepAndRefusedLeavesTheRestWorking() async {
        let (_, it) = make()
        _ = await it.turnOn()
        location.here = Fix(spot: spot, accuracy: 20)
        _ = await it.homeIsHere()
        XCTAssertNil(location.watched)
        await assertSame(await it.watchClosed(true), false)
        XCTAssertEqual(location.asked, [false, true])
        XCTAssertTrue(it.shown.place)
        XCTAssertFalse(it.shown.closed)
        XCTAssertNil(location.watched)
        location.answer = .always
        await assertSame(await it.watchClosed(true), true)
        XCTAssertEqual(location.watched, spot)
    }

    func testACrossingWhileClosedIsSaidOrKeptForTheNextCheck() async throws {
        let (sync, it) = make()
        var work: [@MainActor () async -> Void] = []
        it.inBackground = { work.append($0) }
        _ = await it.turnOn()
        location.here = Fix(spot: spot, accuracy: 20)
        location.answer = .always
        _ = await it.homeIsHere()
        _ = await it.watchClosed(true)
        leave()
        location.crossed?(false)
        await work.removeFirst()()
        XCTAssertEqual(server.whereState, "away")
        // Home again, before the network is there: said at the next check.
        server.deadHosts = ["192.0.2.10", "home.example.com"]
        location.crossed?(true)
        await work.removeFirst()()
        XCTAssertEqual(server.whereState, "away")
        server.deadHosts = ["192.0.2.10"]
        await sync.poll()
        XCTAssertEqual(server.whereState, "home", "and mobile data at home does not say away")
        it.forgetPlace()
        XCTAssertNil(location.watched)
        location.crossed?(false)
        XCTAssertTrue(work.isEmpty)
    }

    func testUnpairedAsksTheServerToDeleteIt() async {
        let (_, it) = make()
        var work: [@MainActor () async -> Void] = []
        _ = await it.turnOn()
        it.inBackground = { work.append($0) }
        it.unpaired()
        store.clear()
        await work.removeFirst()()
        XCTAssertFalse(server.whereOn)
        XCTAssertFalse(it.on)
    }
}
