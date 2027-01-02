import CFNetwork
import Foundation
import Network

/// What network the phone is on, as far as "is this home?" needs it.
protocol NetworkLooking: AnyObject {
    /// On Wi-Fi or a cable (not mobile data), and whether a VPN is on.
    var now: (wifi: Bool, vpn: Bool) { get }
    /// Whether a name leads to an address of a home network, from here.
    func isHome(host: String) async -> Bool
}

final class PhoneNetwork: NetworkLooking {
    private let monitor = NWPathMonitor()

    init() { monitor.start(queue: DispatchQueue(label: "app.homeframe.where.network")) }
    deinit { monitor.cancel() }

    var now: (wifi: Bool, vpn: Bool) {
        let path = monitor.currentPath
        let wifi = path.status == .satisfied && (path.usesInterfaceType(.wifi) || path.usesInterfaceType(.wiredEthernet))
        return (wifi, path.usesInterfaceType(.other) || Self.tunnel())
    }

    /// A VPN that carries only some addresses leaves Wi-Fi the phone's way out;
    /// its tunnel still has settings of its own.
    private static func tunnel() -> Bool {
        guard let all = CFNetworkCopySystemProxySettings()?.takeRetainedValue() as? [String: Any],
              let scoped = all["__SCOPED__"] as? [String: Any] else { return false }
        return scoped.keys.contains { name in ["utun", "tun", "tap", "ppp"].contains { name.hasPrefix($0) } }
    }

    func isHome(host: String) async -> Bool {
        await Task.detached(priority: .utility) {
            var hints = addrinfo()
            hints.ai_socktype = SOCK_STREAM
            var found: UnsafeMutablePointer<addrinfo>?
            guard getaddrinfo(host, nil, &hints, &found) == 0 else { return false }
            defer { freeaddrinfo(found) }
            var texts: [String] = []
            var next = found
            while let one = next {
                var buffer = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                if getnameinfo(one.pointee.ai_addr, one.pointee.ai_addrlen, &buffer, socklen_t(buffer.count),
                               nil, 0, NI_NUMERICHOST) == 0 { texts.append(String(cString: buffer)) }
                next = one.pointee.ai_next
            }
            return !texts.isEmpty && texts.allSatisfy(WherePolicy.isHomeAddress)
        }.value
    }
}
