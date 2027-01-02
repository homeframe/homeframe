import XCTest
@testable import Homeframe

private final class FakeNotes: TimerNoting {
    var access: NotifyPermission = .allowed
    var asked = 0
    var kept: [String: Date] = [:]
    var came: Set<String> = []

    func permission() async -> NotifyPermission { access }
    func request() async -> Bool {
        asked += 1
        access = .allowed
        return true
    }
    func waiting() async -> Set<String> { Set(kept.keys) }
    func delivered() async -> Set<String> { came }
    func schedule(_ id: String, title: String, body: String, at: Date) async { kept[id] = at }
    func remove(_ ids: [String]) {
        ids.forEach { kept[$0] = nil }
        came.subtract(ids)
    }
    func removeDelivered(_ ids: [String]) { came.subtract(ids) }
}

@MainActor
private final class FakeActivities: TimerShowing {
    var allowed = true
    var live: [String: HouseTimer] = [:]
    var problems: [String: String] = [:]
    var shown: Set<String> { Set(live.keys) }
    func start(_ timer: HouseTimer, checked: Date) -> Bool {
        live[timer.id] = timer
        return true
    }
    func update(_ timer: HouseTimer, checked: Date) async { live[timer.id] = timer }
    func problem(_ id: String, _ words: String) async { problems[id] = words }
    func finish(_ timer: HouseTimer, checked: Date) async { live[timer.id] = timer }
    func end(_ ids: [String]) async { ids.forEach { live[$0] = nil } }
    func endOld(before: Date) async { live = live.filter { ($0.value.endsAt ?? .distantFuture) >= before } }
}

@MainActor
final class PhoneTimersTests: XCTestCase {
    private var notes = FakeNotes()
    private var activities = FakeActivities()
    private var defaults = UserDefaults.standard
    private let server = PersonalServer()
    private var front = true

    private func make() -> PhoneTimers {
        let suite = "hf-timers-\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)!
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        let timers = PhoneTimers(defaults: defaults, notes: notes, activities: activities)
        timers.inFront = { [unowned self] in front }
        let server = server
        timers.client = { PersonalClient(bases: ["http://192.0.2.10:8080"], token: "key-1", send: server.send) }
        return timers
    }

    private func row(_ id: String, left: Double = 300, state: String = "running", mine: Bool = true,
                     now: Double = 1000) -> [String: Any] {
        ["id": id, "label": "Pasta", "recipe": "", "seconds": 600, "state": state,
         "ends_at": state == "running" ? now + left as Any : NSNull(), "remaining": Int(left), "mine": mine,
         "add": true, "pause": true, "stop": true]
    }

    private func answer(_ rows: [[String: Any]], now: Double = 1000) -> [String: Any] { ["timers": rows, "now": now] }

    func testItsEndIsOnThisPhonesClock() {
        let here = Date(timeIntervalSince1970: 5_000_000)
        let (timers, stamp) = HouseTimer.list(answer([row("a1")]), received: here)!
        XCTAssertEqual(stamp, 1000)
        XCTAssertEqual(timers[0].endsAt, here.addingTimeInterval(300))
        XCTAssertNil(HouseTimer.list(["now": 1], received: here))
        XCTAssertEqual(HouseTimer.list(answer([["id": "x", "state": "odd"]]), received: here)?.timers.count, 0)
    }

    func testOnlyTheOnesStartedHereUntilAskedForAll() async {
        let timers = make()
        await timers.take(answer([row("mine"), row("theirs", mine: false)]))
        XCTAssertEqual(activities.shown, ["mine"])
        XCTAssertEqual(Set(notes.kept.keys), ["mine"])
        server.timersAnswer = (200, answer([row("mine"), row("theirs", mine: false)], now: 1001))
        await timers.choose(.all)
        XCTAssertEqual(activities.shown, ["mine", "theirs"])
        XCTAssertEqual(Set(notes.kept.keys), ["mine", "theirs"])
        await timers.choose(.off)
        XCTAssertEqual(activities.shown, [])
        XCTAssertEqual(notes.kept, [:])
    }

    func testAsksToNotifyOnlyOnceATimerWasStartedHereWithTheAppOpen() async {
        notes.access = .notAsked
        let timers = make()
        await timers.take(answer([]))
        await timers.take(answer([row("theirs", mine: false)], now: 1001))
        XCTAssertEqual(notes.asked, 0)
        front = false
        await timers.take(answer([row("mine")], now: 1002))
        XCTAssertEqual(notes.asked, 0)
        XCTAssertEqual(activities.shown, [], "iOS starts one only while the app is open")
        front = true
        await timers.take(answer([row("mine")], now: 1003))
        XCTAssertEqual(notes.asked, 1)
        XCTAssertEqual(activities.shown, ["mine"])
    }

    func testStoppedOrChangedAtHomeCorrectsItself() async {
        let timers = make()
        let here = Date()
        await timers.take(answer([row("a"), row("b")]), now: here)
        await timers.take(answer([row("a", left: 360)], now: 1000.5), now: here)
        XCTAssertEqual(activities.shown, ["a"])
        XCTAssertEqual(notes.kept, ["a": here.addingTimeInterval(359.5)])
        // Paused: nothing will ring; the countdown stands still.
        await timers.take(answer([row("a", state: "paused", now: 1002)], now: 1002))
        XCTAssertEqual(notes.kept, [:])
        XCTAssertEqual(activities.live["a"]?.state, .paused)
        // It rang here, and was stopped at home: the notification goes too.
        notes.came = ["a"]
        await timers.take(answer([row("a", state: "done")], now: 1003))
        XCTAssertEqual(notes.came, ["a"])
        await timers.take(answer([], now: 1004))
        XCTAssertEqual(notes.came, [])
        XCTAssertEqual(activities.shown, [])
    }

    func testAnOlderAnswerChangesNothing() async {
        let timers = make()
        await timers.take(answer([row("a")], now: 1010))
        await timers.take(answer([], now: 1009))
        XCTAssertEqual(activities.shown, ["a"])
    }

    func testOneSwipedAwayStaysAway() async {
        let timers = make()
        await timers.take(answer([row("a")]))
        activities.live = [:]
        await timers.take(answer([row("a")], now: 1001))
        XCTAssertEqual(activities.shown, [])
        XCTAssertNotNil(notes.kept["a"], "it still says when the time is up")
    }

    func testALongOneHasTheNotificationOnly() async {
        let timers = make()
        await timers.take(answer([row("a", left: 9 * 3600)]))
        XCTAssertEqual(activities.shown, [])
        XCTAssertNotNil(notes.kept["a"])
    }

    func testAPressGoesToTheHouseAndSaysWhenItCannot() async {
        let timers = make()
        await timers.take(answer([row("a")]))
        server.timersAnswer = (200, answer([], now: 1005))
        await timers.press("a", "cancel")
        let sent = server.calls(to: "/api/agent/personal/timers").last
        XCTAssertEqual(sent?.body["id"] as? String, "a")
        XCTAssertEqual(sent?.body["action"] as? String, "cancel")
        XCTAssertEqual(activities.shown, [])
        await timers.take(answer([row("b")], now: 1006))
        server.deadHosts = ["192.0.2.10"]
        await timers.press("b", "add")
        XCTAssertEqual(activities.problems["b"], SharedL10n.timerAway)
        XCTAssertEqual(activities.shown, ["b"])
    }

    func testTheNotificationsButtonStopsIt() {
        XCTAssertEqual(NotificationRoute.of(identifier: TimerNames.identifier("a1"), action: TimerNames.stopAction,
                                            userInfo: [:]), .timerStopped("a1"))
        XCTAssertEqual(NotificationRoute.of(identifier: TimerNames.identifier("a1"), action: "other", userInfo: [:]), .other)
    }

    func testUnpairedNothingIsLeft() async {
        let timers = make()
        await timers.take(answer([row("a")]))
        timers.forget()
        for _ in 0..<50 where !activities.shown.isEmpty { try? await Task.sleep(nanoseconds: 10_000_000) }
        XCTAssertEqual(activities.shown, [])
        XCTAssertEqual(notes.kept, [:])
    }
}
