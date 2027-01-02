import Combine
import Foundation

/// Home or away from this phone (#400, docs/APP-MODE.md "Home and away"; the
/// server's half is backend panels/phone_where.py). Off until its person turns
/// it on here, in three steps, each asked for by itself:
///
/// 1. the home network alone, with no permission at all: home is where the
///    house's own address answers over Wi-Fi;
/// 2. the phone's location while the app is open;
/// 3. the circle around home while the app is closed ("Always").
///
/// The server is told one word when it changes. Where home is stays here.
@MainActor
final class PhoneWhere: ObservableObject {
    /// What the settings and the board's page show.
    struct Shown: Equatable {
        var on = false
        var state: WherePolicy.State?
        /// Home Assistant says it for this person: this phone need not.
        var byHomeAssistant = false
        /// Turned off while the server was away: it deletes at the next check.
        var offWaiting = false
        /// The phone's location is used while the app is open, and also while it is closed.
        var place = false
        var closed = false
        /// The house has no address away from home: this phone can't say that it left.
        var noPublic = false
    }

    enum Turned: Equatable {
        case done
        /// The server's words, or nil when it did not answer.
        case refused(String?)
    }

    enum Placed: Equatable {
        case done, denied
        /// No fix, or one too rough to keep as home.
        case rough
    }

    @Published private(set) var shown = Shown()

    private enum Key {
        static let on = "hf.where.on"
        static let said = "hf.where.said"
        static let now = "hf.where.now"
        static let misses = "hf.where.misses"
        static let home = "hf.where.homeAddress"
        static let offWaiting = "hf.where.offWaiting"
        static let closed = "hf.where.closed"
        /// In the keychain.
        static let spot = "home-spot"
    }

    private let store: PairingStore
    private let secrets: SecretStore
    private let defaults: UserDefaults
    private let send: HTTPSend
    private let network: NetworkLooking
    private let location: Locating
    private var byHomeAssistant = false
    /// Goes up each time it is turned on or off here: an answer from before that is old.
    private(set) var turn = 0
    /// Run something that must finish although the app is closed.
    var inBackground: (@escaping @MainActor () async -> Void) -> Void = { work in Task { await work() } }
    /// The server holds something new: the widgets show who is home.
    var changed: () -> Void = {}

    init(store: PairingStore, secrets: SecretStore, defaults: UserDefaults = .standard, send: @escaping HTTPSend,
         network: NetworkLooking, location: Locating) {
        self.store = store
        self.secrets = secrets
        self.defaults = defaults
        self.send = send
        self.network = network
        self.location = location
        location.crossed = { [weak self] inside in self?.crossed(inside) }
        publish()
    }

    // MARK: what is kept

    var on: Bool { defaults.bool(forKey: Key.on) }
    private var closed: Bool { defaults.bool(forKey: Key.closed) && location.access == .always }
    private var offWaiting: Bool { defaults.bool(forKey: Key.offWaiting) }
    /// The word the server has from this phone, and the one it should have.
    private var said: WherePolicy.State? { defaults.string(forKey: Key.said).flatMap(WherePolicy.State.init) }
    private var now: WherePolicy.State? { defaults.string(forKey: Key.now).flatMap(WherePolicy.State.init) }
    private var spot: HomeSpot? {
        secrets.get(Key.spot).flatMap { try? JSONDecoder().decode(HomeSpot.self, from: Data($0.utf8)) }
    }

    private func publish() {
        let next = Shown(on: on, state: on ? now ?? said : nil, byHomeAssistant: byHomeAssistant, offWaiting: offWaiting,
                         place: on && spot != nil && location.access.allowed, closed: on && closed,
                         noPublic: store.known.publicURL.isEmpty)
        if next != shown { shown = next }
    }

    /// Nothing about it is left on the phone.
    func forget() {
        for key in [Key.on, Key.said, Key.now, Key.misses, Key.home, Key.closed] { defaults.removeObject(forKey: key) }
        secrets.delete(Key.spot)
        location.watch(nil)
        publish()
    }

    // MARK: with the server

    private func client() -> PersonalClient? {
        guard let pairing = store.load(), store.use == .personal else { return nil }
        let known = store.known
        return PersonalClient(bases: ServerChoice.order(
            lan: pairing.serverURL, publicURL: known.publicURL, lastGood: known.lastGood,
            recheckLan: network.now.wifi), token: pairing.token, send: send)
    }

    /// Whether a check should try the home address first: only where it could answer.
    var wantsHomeFirst: Bool { on && network.now.wifi }

    /// After a check that `base` answered. `opened`: the app just came to the
    /// front, when the phone's location may be read once.
    func afterPoll(_ client: PersonalClient, base: String, answer: [String: Any], turn began: Int, opened: Bool) async {
        guard began == turn else { return }
        // The address that answered is the one to tell.
        let client = PersonalClient(bases: [base], token: client.token, send: client.send)
        if offWaiting {
            if await client.sayWhere(on: false).ok { defaults.removeObject(forKey: Key.offWaiting) }
            return publish()
        }
        let server = answer["where"] as? [String: Any]
        byHomeAssistant = server?["by"] as? String == "home_assistant"
        guard on else { return publish() }
        if server?["on"] as? Bool == false {
            // Another phone of theirs says it now, or Home Assistant does.
            return forget()
        }
        await look(base: base, opened: opened)
        guard began == turn else { return }
        await tell(client)
    }

    private func look(base: String, opened: Bool) async {
        guard let home = store.load()?.serverURL else { return }
        let began = turn
        let host = (URL(string: home)?.host ?? "").trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        let local = await network.isHome(host: host)
        let answered = ServerChoice.order(lan: home, publicURL: "", lastGood: "", recheckLan: true).first == base
        let net = network.now
        let fix = opened && spot != nil ? await location.fix() : nil
        // Turned off, or unpaired, while it looked.
        guard began == turn, on else { return }
        // A name that was the home network's once is known to be, away from it too.
        if local { defaults.set(home, forKey: Key.home) }
        let known = local || WherePolicy.isHomeName(host) || defaults.string(forKey: Key.home) == home
        let (seen, misses) = WherePolicy.decide(
            .init(wifi: net.wifi, vpn: net.vpn, homeKnown: known, homeAnswered: answered && local,
                  elsewhere: !(answered && local)),
            misses: defaults.integer(forKey: Key.misses))
        defaults.set(misses, forKey: Key.misses)
        var place: WherePolicy.State?
        if let fix, let spot { place = WherePolicy.place(distance: fix.distance(to: spot), accuracy: fix.accuracy) }
        if let state = WherePolicy.merge(network: seen, place: place, watching: closed) {
            defaults.set(state.rawValue, forKey: Key.now)
        }
        publish()
    }

    /// Say it when it is not what the server has; what does not get through is said at the next check.
    private func tell(_ client: PersonalClient) async {
        guard on, let now, now != said else { return }
        let began = turn
        let result = await client.sayWhere(state: now.rawValue)
        guard result.ok, began == turn else { return }
        guard result.object["on"] as? Bool == true else { return forget() }
        defaults.set(now.rawValue, forKey: Key.said)
        publish()
        changed()
    }

    private func crossed(_ inside: Bool) {
        guard on, closed else { return }
        defaults.set((inside ? WherePolicy.State.home : .away).rawValue, forKey: Key.now)
        publish()
        inBackground { [weak self] in
            guard let self, let client = self.client() else { return }
            await self.tell(client)
        }
    }

    // MARK: the settings

    func refresh() async {
        publish()
        let began = turn
        guard let result = await client()?.whereStatus(), result.ok, began == turn else { return }
        byHomeAssistant = result.object["by"] as? String == "home_assistant"
        if on, result.object["on"] as? Bool == false { forget() }
        publish()
    }

    /// Step 1: on, for this phone, from its home network.
    func turnOn() async -> Turned {
        guard let client = client() else { return .refused(nil) }
        let result = await client.sayWhere(on: true)
        guard result.ok else { return .refused(result.detail) }
        turn += 1
        forget()
        defaults.removeObject(forKey: Key.offWaiting)
        defaults.set(true, forKey: Key.on)
        publish()
        let began = turn
        if case .ok(let base, let answer) = await client.personal() {
            await afterPoll(client, base: base, answer: answer, turn: began, opened: false)
        }
        return .done
    }

    /// Off here at once; what the server holds is deleted now, or as soon as it is reached.
    func turnOff() async {
        turn += 1
        forget()
        defaults.set(true, forKey: Key.offWaiting)
        publish()
        if await client()?.sayWhere(on: false).ok == true { defaults.removeObject(forKey: Key.offWaiting) }
        publish()
        changed()
    }

    /// Step 2, said at home: this is where home is. Kept on this phone.
    func homeIsHere() async -> Placed {
        if location.access == .notAsked { _ = await location.ask(always: false) }
        guard location.access.allowed else { publish(); return .denied }
        let began = turn
        guard let fix = await location.fix(), fix.accuracy >= 0, fix.accuracy <= WherePolicy.near,
              began == turn, on, let data = try? JSONEncoder().encode(fix.spot),
              secrets.set(Key.spot, String(decoding: data, as: UTF8.self)) else { return .rough }
        defaults.set(WherePolicy.State.home.rawValue, forKey: Key.now)
        if closed { location.watch(spot) }
        publish()
        if let client = client() { await tell(client) }
        return .done
    }

    /// Step 2 undone: the network alone again, and the place forgotten.
    func forgetPlace() {
        secrets.delete(Key.spot)
        defaults.removeObject(forKey: Key.closed)
        location.watch(nil)
        publish()
    }

    /// Step 3: also while the app is closed. False when iOS was told no.
    func watchClosed(_ wanted: Bool) async -> Bool {
        defaults.removeObject(forKey: Key.closed)
        guard wanted, let spot else {
            location.watch(nil)
            publish()
            return true
        }
        let access = location.access == .always ? .always : await location.ask(always: true)
        guard access == .always, on else { publish(); return false }
        defaults.set(true, forKey: Key.closed)
        location.watch(spot)
        publish()
        return true
    }

    /// Unpaired: the server is asked to delete it with the key that is about to go.
    func unpaired() {
        if on || offWaiting, let client = client() {
            inBackground { _ = await client.sayWhere(on: false) }
        }
        turn += 1
        byHomeAssistant = false
        defaults.removeObject(forKey: Key.offWaiting)
        forget()
    }
}
