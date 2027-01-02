import Foundation
import LocalAuthentication
import Security

/// The person's own PIN behind Face ID or Touch ID (#400), for what the house
/// asks a PIN for.
///
/// Face ID here never says "it was fine" to anybody: all it does is release the
/// PIN they typed once, which then goes to the server and is checked there as
/// if typed again, wrong tries and lockout included (backend
/// api/panel_ws/services.py). It is kept only
///
/// - after they typed it, the server took it and said it is their own (never
///   another adult's typed on a kid's phone, never a shared one), and they said
///   yes when the app asked;
/// - in the keychain of this device, for the faces or fingers enrolled then
///   (`BiometrySecret`): a face added or changed ends it, and so does turning
///   the passcode off; it is in no backup and on no other device.
///
/// It is let go of when the PIN is changed or removed on the server (`check`:
/// the server's mark of it changed or went), when the server calls it wrong,
/// when the app is unpaired or becomes a room's screen, and in the settings.
@MainActor
final class PinVault {
    private let store: BiometrySecret
    private let defaults: UserDefaults

    private enum Key {
        static let mark = "hf.personal.pinMark"
        static let faces = "hf.personal.pinFaces"
        static let declined = "hf.personal.pinDeclined"
    }

    init(store: BiometrySecret, defaults: UserDefaults = .standard) {
        self.store = store
        self.defaults = defaults
        // The keychain outlives an app that is deleted; its defaults do not.
        if defaults.string(forKey: Key.mark) == nil { store.delete() }
    }

    /// A PIN is kept, and the same faces or fingers are enrolled as when it was.
    var kept: Bool {
        guard defaults.string(forKey: Key.mark) != nil else { return false }
        guard let faces = store.enrolled else { return false }
        if faces == defaults.data(forKey: Key.faces) { return true }
        forget()
        return false
    }

    /// They said "Not now": not asked again, until the settings ask for it.
    var declined: Bool {
        get { defaults.bool(forKey: Key.declined) }
        set { defaults.set(newValue, forKey: Key.declined) }
    }

    /// This device has a face or a finger enrolled, and may use it here.
    var able: Bool { store.enrolled != nil }

    func offers(pin: String, mark: String) -> Bool {
        able && !declined && !mark.isEmpty && Self.isPin(pin)
            && !(kept && defaults.string(forKey: Key.mark) == mark)
    }

    /// Keep it, once they have shown the face it will ask for.
    func keep(pin: String, mark: String) async -> Bool {
        guard Self.isPin(pin), !mark.isEmpty, await store.confirm(reason: PersonalL10n.pinKeepReason),
              let faces = store.enrolled, store.save(pin) else { return false }
        defaults.set(mark, forKey: Key.mark)
        defaults.set(faces, forKey: Key.faces)
        return true
    }

    /// The PIN, if it is them; nil when it is not, they canceled, or it is gone.
    func unlock(reason: String) async -> String? {
        guard kept else { return nil }
        switch await store.read(reason: reason.isEmpty ? PersonalL10n.pinKeepReason : reason) {
        case .secret(let pin): return pin
        case .refused: return nil
        case .gone:
            forget()
            return nil
        }
    }

    /// What the server says of their PIN now (`own_pin` in `GET /api/agent/personal`).
    func check(mark: String?) {
        guard let was = defaults.string(forKey: Key.mark), was != mark else { return }
        forget()
    }

    func forget() {
        store.delete()
        defaults.removeObject(forKey: Key.mark)
        defaults.removeObject(forKey: Key.faces)
    }

    private static func isPin(_ text: String) -> Bool {
        (4...12).contains(text.count) && text.allSatisfy { ("0"..."9").contains($0) }
    }

    // MARK: words

    var useLabel: String { store.isFace ? PersonalL10n.pinUseFace : PersonalL10n.pinUseTouch }
    var offerTitle: String { store.isFace ? PersonalL10n.pinOfferFace : PersonalL10n.pinOfferTouch }
    var offerDetail: String { PersonalL10n.pinOfferDetail }
    var settingsTitle: String { store.isFace ? PersonalL10n.pinSettingsFace : PersonalL10n.pinSettingsTouch }
    var stopLabel: String { store.isFace ? PersonalL10n.pinStopFace : PersonalL10n.pinStopTouch }
    var offerAgainLabel: String { PersonalL10n.pinOfferAgain }
}

/// One secret only the person's own face or finger opens.
protocol BiometrySecret {
    /// Which faces or fingers are enrolled, as an opaque value that changes with
    /// them; nil when there are none, or the app may not ask.
    var enrolled: Data? { get }
    var isFace: Bool { get }
    /// Ask for the face or finger, for nothing but to know it works.
    func confirm(reason: String) async -> Bool
    func save(_ secret: String) -> Bool
    func read(reason: String) async -> BiometryRead
    func delete()
}

enum BiometryRead: Equatable {
    case secret(String)
    /// Not them, or canceled.
    case refused
    /// The keychain has it no more (another face was enrolled since).
    case gone
}

/// The keychain's own lock: `.biometryCurrentSet` makes the system itself throw
/// the item away when a face or finger is added or removed, and
/// `WhenPasscodeSetThisDeviceOnly` keeps it off every backup and other device.
/// The secret is read with the very context that saw the face: with no match
/// the keychain gives nothing, whatever this code would like. (The simulator's
/// keychain does not enforce that; a real device's does.)
struct KeychainBiometrySecret: BiometrySecret {
    let service: String
    private let account = "own-pin"

    private var query: [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: account]
    }

    private func context() -> LAContext? {
        let context = LAContext()
        // The PIN's own field is the other way in, not the phone's passcode.
        context.localizedFallbackTitle = ""
        return context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil) ? context : nil
    }

    var enrolled: Data? { context()?.evaluatedPolicyDomainState }
    var isFace: Bool { context()?.biometryType != .touchID }

    private func seen(_ context: LAContext, _ reason: String) async -> Bool {
        (try? await context.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: reason)) ?? false
    }

    func confirm(reason: String) async -> Bool {
        guard let context = context() else { return false }
        return await seen(context, reason)
    }

    func save(_ secret: String) -> Bool {
        delete()
        guard let access = SecAccessControlCreateWithFlags(
            nil, kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly, .biometryCurrentSet, nil) else { return false }
        var item = query
        item[kSecAttrAccessControl] = access
        item[kSecValueData] = Data(secret.utf8)
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }

    func read(reason: String) async -> BiometryRead {
        guard let context = context(), await seen(context, reason) else { return .refused }
        var item = query
        item[kSecReturnData] = true
        item[kSecMatchLimit] = kSecMatchLimitOne
        item[kSecUseAuthenticationContext] = context
        var found: CFTypeRef?
        switch SecItemCopyMatching(item as CFDictionary, &found) {
        case errSecSuccess:
            guard let data = found as? Data, let secret = String(data: data, encoding: .utf8) else { return .gone }
            return .secret(secret)
        case errSecItemNotFound: return .gone
        default: return .refused
        }
    }

    func delete() { SecItemDelete(query as CFDictionary) }
}
