import XCTest
@testable import Homeframe

/// A PIN behind Face ID (#400): what keeps it, what ends it. The keychain's own
/// lock and the real Face ID are not here: a fake answers for them.
@MainActor
final class PinVaultTests: XCTestCase {
    private final class FakeFace: BiometrySecret {
        var enrolled: Data? = Data([1])
        var isFace = true
        var isThem = true
        var held: String?
        var asked: [String] = []

        func confirm(reason: String) async -> Bool { asked.append(reason); return isThem }
        func save(_ secret: String) -> Bool { held = secret; return true }
        func read(reason: String) async -> BiometryRead {
            asked.append(reason)
            guard isThem else { return .refused }
            return held.map(BiometryRead.secret) ?? .gone
        }
        func delete() { held = nil }
    }

    private let face = FakeFace()
    private lazy var defaults: UserDefaults = {
        let name = "pin-\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: name) }
        return UserDefaults(suiteName: name)!
    }()
    private lazy var vault = PinVault(store: face, defaults: defaults)

    private func keep() async {
        let kept = await vault.keep(pin: "2468", mark: "m1")
        XCTAssertTrue(kept)
    }

    func testItIsReleasedOnlyToTheFaceAndOnlyAsked() async {
        XCTAssertFalse(vault.kept)
        let nothing = await vault.unlock(reason: "Unlock the door?")
        XCTAssertNil(nothing)
        XCTAssertEqual(face.asked, [], "nothing kept, nobody asked for a face")
        await keep()
        XCTAssertTrue(vault.kept)
        let pin = await vault.unlock(reason: "Unlock the door?")
        XCTAssertEqual(pin, "2468")
        XCTAssertEqual(face.asked.last, "Unlock the door?")
        face.isThem = false
        let refused = await vault.unlock(reason: "Unlock the door?")
        XCTAssertNil(refused)
        XCTAssertTrue(vault.kept, "a face that was not theirs ends nothing")
    }

    func testNotTheirFaceKeepsNothing() async {
        face.isThem = false
        let kept = await vault.keep(pin: "2468", mark: "m1")
        XCTAssertFalse(kept)
        XCTAssertNil(face.held)
        XCTAssertFalse(vault.kept)
    }

    func testOfferedOnceForTheirOwnPin() async {
        XCTAssertTrue(vault.offers(pin: "2468", mark: "m1"))
        XCTAssertFalse(vault.offers(pin: "2468", mark: ""), "not marked as theirs by the server")
        XCTAssertFalse(vault.offers(pin: "abcd", mark: "m1"))
        await keep()
        XCTAssertFalse(vault.offers(pin: "2468", mark: "m1"), "kept already")
        vault.forget()
        vault.declined = true
        XCTAssertFalse(vault.offers(pin: "2468", mark: "m1"), "they said not now")
        vault.declined = false
        face.enrolled = nil
        XCTAssertFalse(vault.offers(pin: "2468", mark: "m1"), "no face enrolled")
    }

    func testAnotherFaceEnrolledEndsIt() async {
        await keep()
        face.enrolled = Data([1, 2])
        XCTAssertFalse(vault.kept)
        XCTAssertNil(face.held)
        face.enrolled = Data([1])
        XCTAssertFalse(vault.kept, "and it does not come back")
    }

    func testChangedOrRemovedOnTheServerEndsIt() async {
        await keep()
        vault.check(mark: "m1")
        XCTAssertTrue(vault.kept)
        vault.check(mark: "m2")
        XCTAssertFalse(vault.kept)
        XCTAssertNil(face.held)
        await keep()
        vault.check(mark: nil)
        XCTAssertNil(face.held)
    }

    func testThrownAwayByTheKeychainIsGone() async {
        await keep()
        face.held = nil
        let pin = await vault.unlock(reason: "x")
        XCTAssertNil(pin)
        XCTAssertFalse(vault.kept)
    }

    func testAReinstalledAppDoesNotFindTheOldOne() async {
        face.held = "2468"  // What the keychain still had.
        XCTAssertFalse(vault.kept)
        XCTAssertNil(face.held)
    }

    /// The poll, an unpairing and a switch to a room's screen all reach it.
    func testTheAppsOwnCheckEndsIt() async {
        let server = PersonalServer()
        let store = PairingStore(defaults: defaults, secrets: MemorySecrets())
        let sync = PersonalSync(store: store, prefs: PersonalPrefs(defaults: defaults), files: scratchFiles(),
                                notifier: FakeMessageNotifier(), send: server.send, form: "phone")
        sync.pinVault = vault
        await keep()
        await sync.absorb(["use": "personal", "own_pin": "m1"])
        XCTAssertTrue(vault.kept)
        await sync.absorb(["use": "personal", "own_pin": NSNull()])
        XCTAssertFalse(vault.kept)
        await keep()
        await sync.absorb(["use": "room"])
        XCTAssertNil(face.held)
        await keep()
        sync.forget()
        XCTAssertNil(face.held)
    }
}
