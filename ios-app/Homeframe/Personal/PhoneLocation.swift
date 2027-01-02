import CoreLocation
import UIKit

/// Where home is, kept on this phone only (the keychain, never on another device).
struct HomeSpot: Codable, Equatable {
    var latitude: Double
    var longitude: Double
}

/// One reading of where the phone is. It never leaves the app.
struct Fix: Equatable {
    var spot: HomeSpot
    var accuracy: Double

    func distance(to home: HomeSpot) -> Double {
        CLLocation(latitude: spot.latitude, longitude: spot.longitude)
            .distance(from: CLLocation(latitude: home.latitude, longitude: home.longitude))
    }
}

enum PlaceAccess: Equatable {
    case notAsked, denied, whileUsing, always
    var allowed: Bool { self == .whileUsing || self == .always }
}

/// iOS's location, as much of it as home or away needs.
@MainActor
protocol Locating: AnyObject {
    var access: PlaceAccess { get }
    /// iOS's question, "While Using" first, "Always" only for `always`; the answer.
    func ask(always: Bool) async -> PlaceAccess
    /// One fix, good to about 100 meters; nil when there is none.
    func fix() async -> Fix?
    /// Watch the circle around home while the app is closed; nil: watch nothing.
    func watch(_ home: HomeSpot?)
    /// The circle was entered (true) or left (false).
    var crossed: ((Bool) -> Void)? { get set }
}

@MainActor
final class PhoneLocation: NSObject, Locating, CLLocationManagerDelegate {
    private static let region = "app.homeframe.home"
    private let manager = CLLocationManager()
    private var waiting: [CheckedContinuation<Fix?, Never>] = []
    var crossed: ((Bool) -> Void)?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
    }

    var access: PlaceAccess {
        switch manager.authorizationStatus {
        case .notDetermined: return .notAsked
        case .authorizedWhenInUse: return .whileUsing
        case .authorizedAlways: return .always
        default: return .denied
        }
    }

    func ask(always: Bool) async -> PlaceAccess {
        let before = access
        if always { manager.requestAlwaysAuthorization() } else { manager.requestWhenInUseAuthorization() }
        // iOS says nothing when the answer changes nothing, and asks only once:
        // the question is over when the app is in front again.
        for _ in 0..<10 where access == before && UIApplication.shared.applicationState == .active {
            try? await Task.sleep(nanoseconds: 200_000_000)
        }
        while access == before, UIApplication.shared.applicationState != .active, !Task.isCancelled {
            try? await Task.sleep(nanoseconds: 300_000_000)
        }
        try? await Task.sleep(nanoseconds: 300_000_000)
        return access
    }

    func fix() async -> Fix? {
        guard access.allowed else { return nil }
        return await withCheckedContinuation { done in
            waiting.append(done)
            if waiting.count == 1 { manager.requestLocation() }
        }
    }

    func watch(_ home: HomeSpot?) {
        for old in manager.monitoredRegions where old.identifier == Self.region { manager.stopMonitoring(for: old) }
        guard let home, access == .always,
              CLLocationManager.isMonitoringAvailable(for: CLCircularRegion.self) else { return }
        let circle = CLCircularRegion(
            center: CLLocationCoordinate2D(latitude: home.latitude, longitude: home.longitude),
            radius: WherePolicy.radius, identifier: Self.region)
        manager.startMonitoring(for: circle)
        manager.requestState(for: circle)
    }

    private func answer(_ fix: Fix?) {
        let all = waiting
        waiting = []
        all.forEach { $0.resume(returning: fix) }
    }

    // iOS calls these on the thread the manager was made on: the main one.
    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        let fix = locations.last.map {
            Fix(spot: HomeSpot(latitude: $0.coordinate.latitude, longitude: $0.coordinate.longitude),
                accuracy: $0.horizontalAccuracy)
        }
        MainActor.assumeIsolated { answer(fix) }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        MainActor.assumeIsolated { answer(nil) }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didDetermineState state: CLRegionState,
                                     for region: CLRegion) {
        guard state != .unknown else { return }
        let id = region.identifier
        MainActor.assumeIsolated { if id == Self.region { crossed?(state == .inside) } }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didEnterRegion region: CLRegion) {
        let id = region.identifier
        MainActor.assumeIsolated { if id == Self.region { crossed?(true) } }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didExitRegion region: CLRegion) {
        let id = region.identifier
        MainActor.assumeIsolated { if id == Self.region { crossed?(false) } }
    }
}
