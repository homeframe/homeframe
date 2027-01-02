import Foundation

/// Home or away from this phone (#400, docs/APP-MODE.md "Home and away"): the
/// rules, with nothing of the phone in them. The network's half is the Android
/// app's `WherePolicy` (tv-app/tablet PhoneWhere.kt), rule for rule.
enum WherePolicy {
    enum State: String {
        case home, away
    }

    /// On Wi-Fi the home address must be missed this often in a row: one slow
    /// answer is not leaving.
    static let misses = 2
    /// The circle around home iOS watches while the app is closed, in meters.
    static let radius = 200.0
    /// This near, by a fix at least this good, is home.
    static let near = 150.0

    /// What one check with the server saw of the network.
    struct Look: Equatable {
        /// On Wi-Fi or a cable, not mobile data.
        var wifi: Bool
        /// A VPN is on: the home address may answer from anywhere.
        var vpn: Bool
        /// The house's home address is known to be one on a home network.
        var homeKnown: Bool
        /// It answered, from an address on this network.
        var homeAnswered: Bool
        /// The server answered some other way: the house's address away from home.
        var elsewhere: Bool
    }

    /// Home, away, or nil (can't tell); and the misses so far.
    static func decide(_ look: Look, misses count: Int) -> (State?, Int) {
        if look.vpn || !look.homeKnown { return (nil, 0) }
        if look.homeAnswered { return (look.wifi ? .home : nil, 0) }
        if !look.elsewhere { return (nil, count) }
        if !look.wifi { return (.away, 0) }
        return count + 1 >= misses ? (.away, misses) : (nil, count + 1)
    }

    /// Where a fix says they are: nil when it is too rough to say ("Precise
    /// Location" off gives a few kilometers) or in between.
    static func place(distance: Double, accuracy: Double) -> State? {
        guard accuracy >= 0, distance >= 0 else { return nil }
        if accuracy <= near, distance <= near { return .home }
        return distance - accuracy > radius ? .away : nil
    }

    /// The network's home is certain; then the phone's location; then the
    /// network's away, which mobile data at home also looks like, so it counts
    /// for nothing while iOS watches the circle around home.
    static func merge(network: State?, place: State?, watching: Bool) -> State? {
        if network == .home { return .home }
        if let place { return place }
        return watching ? nil : network
    }

    /// An address of a home network (RFC 1918, link-local, IPv6 unique local),
    /// as `getnameinfo` writes it; not a VPN's 100.64/10.
    static func isHomeAddress(_ text: String) -> Bool {
        let address = text.lowercased().split(separator: "%").first.map(String.init) ?? ""
        if address.contains(":") {
            if address.hasPrefix("::ffff:"), address.contains(".") { return isHomeAddress(String(address.dropFirst(7))) }
            guard let first = UInt16(address.split(separator: ":", omittingEmptySubsequences: false)[0], radix: 16)
            else { return false }
            return first & 0xFE00 == 0xFC00 || first & 0xFFC0 == 0xFE80
        }
        let parts = address.split(separator: ".").compactMap { UInt8($0) }
        guard parts.count == 4 else { return false }
        switch (parts[0], parts[1]) {
        case (10, _), (192, 168), (169, 254): return true
        case (172, 16...31): return true
        default: return false
        }
    }

    /// A name only a home network gives (`server`, `server.local`).
    static func isHomeName(_ host: String) -> Bool {
        let name = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        if name.isEmpty || name.contains(":") || name.allSatisfy({ $0.isNumber || $0 == "." }) { return false }
        return !name.contains(".") || [".local", ".lan", ".home", ".internal", ".home.arpa"].contains { name.hasSuffix($0) }
    }

    /// Turned off, or not known any more: the page forgets the word it was told.
    static let silence = "window.__homeframeWhere=null;"

    /// What tells the board's page (frontend core/native.js `appWhere`); nil: nothing to say.
    static func script(_ state: State?) -> String? {
        state.map { "window.__homeframeWhere='\($0.rawValue)';window.dispatchEvent(new Event('homeframe:where'));" }
    }
}
