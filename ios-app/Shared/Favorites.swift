import Foundation
#if os(iOS)
import AppIntents
import WidgetKit
#endif

/// One of the favorites pinned in the app that may be used outside it (#400):
/// on a widget, a control, by Siri. The server says which (backend
/// panels/favorites.py: never a door, never what asks for a PIN, only what
/// this person may use) and judges every press again. The poll's `favorites`
/// with `widgets=favorites`.
struct FavoriteItem: Codable, Equatable, Identifiable {
    var id: String
    var name: String
    var domain: String
    /// Pressed to run (a scene, a script), not to turn on and off.
    var runs: Bool
    var on: Bool
    var available: Bool

    static func from(_ value: Any?) -> FavoriteItem? {
        guard let object = value as? [String: Any], let id = object["id"] as? String, id.contains("."),
              let kind = object["kind"] as? String, ["toggle", "run"].contains(kind) else { return nil }
        let name = (object["name"] as? String ?? "").trimmingCharacters(in: .whitespaces)
        return FavoriteItem(
            id: id, name: name.isEmpty ? id : name, domain: object["domain"] as? String ?? "",
            runs: kind == "run", on: object["on"] as? Bool ?? false,
            available: object["available"] as? Bool ?? true)
    }

    static func parseAll(_ value: Any?) -> [FavoriteItem]? {
        guard let rows = value as? [Any] else { return nil }
        return rows.compactMap(FavoriteItem.from)
    }

    var symbol: String {
        switch domain {
        case "light": return on ? "lightbulb.fill" : "lightbulb"
        case "fan": return "fanblades"
        case "cover": return on ? "blinds.vertical.open" : "blinds.vertical.closed"
        case "media_player": return on ? "pause.fill" : "play.fill"
        case "scene": return "sparkles"
        case "script": return "play.circle"
        default: return "power"
        }
    }

    /// "On", "Closed", "Playing"; for one that runs, what a tap does.
    var stateWords: String {
        if !available { return SharedL10n.favoriteUnavailable }
        if runs { return SharedL10n.favoriteRun }
        switch domain {
        case "cover": return on ? SharedL10n.favoriteOpen : SharedL10n.favoriteClosed
        case "media_player": return on ? SharedL10n.favoritePlaying : SharedL10n.favoritePaused
        default: return on ? SharedL10n.favoriteOn : SharedL10n.favoriteOff
        }
    }

    /// What Siri and Shortcuts say after a press.
    var doneWords: String {
        runs ? SharedL10n.favoriteRan(name) : SharedL10n.favoriteIs(name, stateWords)
    }
}

enum FavoriteAction: String {
    case toggle, on, off, run
}

/// What pressing a favorite came to.
enum FavoritePressed: Equatable {
    case done(FavoriteItem)
    case failed(String)
}

extension WidgetLoader {
    /// The favorites as the server has them now, else as last known.
    func favorites() async -> [FavoriteItem] {
        guard case .ready(let snapshot) = await load(widgets: ["favorites"]) else { return [] }
        return snapshot.favorites ?? []
    }

    /// A favorite pressed outside the app. Not queued: a light that turns on
    /// an hour later, when the phone is back, is nobody's wish.
    func press(_ id: String, _ action: FavoriteAction) async -> FavoritePressed {
        let link = files.link
        guard link.personal else { return .failed(SharedL10n.controlPersonalOnly) }
        guard let token = token() else { return .failed(SharedL10n.controlAway) }
        // "The other way" is settled here and sent as on or off: a call tried
        // again at the server's other address then cannot undo itself.
        var action = action
        if action == .toggle {
            guard let now = await favorites().first(where: { $0.id == id }) else {
                return .failed(SharedL10n.favoriteGone)
            }
            action = now.runs ? .run : now.on ? .off : .on
        }
        let client = PersonalClient(bases: link.bases, token: token, send: send)
        let result = await client.pressFavorite(id, action)
        guard result.status != nil else { return .failed(SharedL10n.controlAway) }
        guard result.ok, let item = FavoriteItem.from(result.object["favorite"]) else {
            return .failed(result.detail ?? SharedL10n.controlFailed)
        }
        // The widgets and controls drawn next show it as it is now.
        var snapshot = files.snapshot
        if let at = snapshot.favorites?.firstIndex(where: { $0.id == id }) {
            snapshot.favorites?[at] = item
            files.save(snapshot)
        }
        return .done(item)
    }
}

#if os(iOS)
/// A favorite, as Shortcuts, Siri and a widget's own settings list them.
@available(iOS 16.0, *)
struct FavoriteEntity: AppEntity {
    static let typeDisplayRepresentation: TypeDisplayRepresentation = "favorite.type"
    static let defaultQuery = FavoriteQuery()

    let id: String
    let name: String
    let symbol: String

    init(_ item: FavoriteItem) {
        id = item.id
        name = item.name
        symbol = item.symbol
    }

    var displayRepresentation: DisplayRepresentation {
        DisplayRepresentation(title: "\(name)", image: .init(systemName: symbol))
    }
}

@available(iOS 16.0, *)
struct FavoriteQuery: EntityStringQuery {
    private var kept: [FavoriteItem] {
        let files = SharedFiles.group
        return files.link.personal ? files.snapshot.favorites ?? [] : []
    }

    func entities(for identifiers: [String]) async throws -> [FavoriteEntity] {
        kept.filter { identifiers.contains($0.id) }.map(FavoriteEntity.init)
    }

    func entities(matching string: String) async throws -> [FavoriteEntity] {
        kept.filter { $0.name.localizedCaseInsensitiveContains(string) }.map(FavoriteEntity.init)
    }

    func suggestedEntities() async throws -> [FavoriteEntity] {
        await WidgetLoader().favorites().map(FavoriteEntity.init)
    }
}

/// Why it did not happen, in the words Siri says and iOS shows.
@available(iOS 16.0, *)
struct FavoriteProblem: Error, CustomLocalizedStringResourceConvertible {
    let message: String

    var localizedStringResource: LocalizedStringResource { "\(message)" }
}

@available(iOS 16.0, *)
enum FavoritePress {
    /// Press it, have every widget and control drawn again, and the favorite as it is after.
    @discardableResult
    static func perform(_ id: String, _ action: FavoriteAction) async throws -> FavoriteItem {
        let pressed = await WidgetLoader().press(id, action)
        WidgetCenter.shared.reloadTimelines(ofKind: FavoriteKinds.list)
        WidgetCenter.shared.reloadTimelines(ofKind: FavoriteKinds.one)
        if #available(iOS 18.0, *) { ControlCenter.shared.reloadControls(ofKind: FavoriteKinds.control) }
        switch pressed {
        case .done(let item): return item
        case .failed(let words): throw FavoriteProblem(message: words)
        }
    }
}

enum FavoriteKinds {
    static let list = "Favorites"
    static let one = "Favorite"
    static let control = "app.homeframe.ios.favorite"
}

/// Press a favorite: the other way from how it is, or run it. In Shortcuts,
/// by Siri, and what the Favorite control runs (iOS looks a control's intent
/// up in the app, so it is built into both).
@available(iOS 16.0, *)
struct UseFavoriteIntent: AppIntent {
    static let title: LocalizedStringResource = "favorite.use"
    static let description = IntentDescription("favorite.use.description")

    @Parameter(title: "favorite.type") var favorite: FavoriteEntity

    init() {}

    init(favorite: FavoriteEntity) { self.favorite = favorite }

    static var parameterSummary: some ParameterSummary { Summary("favorite.use.summary \(\.$favorite)") }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let item = try await FavoritePress.perform(favorite.id, .toggle)
        return .result(dialog: "\(item.doneWords)")
    }
}

@available(iOS 16.0, *)
struct TurnOnFavoriteIntent: AppIntent {
    static let title: LocalizedStringResource = "favorite.turnOn"
    static let description = IntentDescription("favorite.turnOn.description")

    @Parameter(title: "favorite.type") var favorite: FavoriteEntity

    static var parameterSummary: some ParameterSummary { Summary("favorite.turnOn.summary \(\.$favorite)") }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let item = try await FavoritePress.perform(favorite.id, .on)
        return .result(dialog: "\(item.doneWords)")
    }
}

@available(iOS 16.0, *)
struct TurnOffFavoriteIntent: AppIntent {
    static let title: LocalizedStringResource = "favorite.turnOff"
    static let description = IntentDescription("favorite.turnOff.description")

    @Parameter(title: "favorite.type") var favorite: FavoriteEntity

    static var parameterSummary: some ParameterSummary { Summary("favorite.turnOff.summary \(\.$favorite)") }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let item = try await FavoritePress.perform(favorite.id, .off)
        return .result(dialog: "\(item.doneWords)")
    }
}

/// The Favorite control turned on or off.
@available(iOS 18.0, *)
struct SetFavoriteIntent: SetValueIntent {
    static let title: LocalizedStringResource = "favorite.use"
    static let isDiscoverable = false

    @Parameter(title: "favorite.type") var favoriteId: String
    @Parameter(title: "favorite.on") var value: Bool

    init() {}

    init(favoriteId: String) { self.favoriteId = favoriteId }

    func perform() async throws -> some IntentResult {
        guard !favoriteId.isEmpty else { throw FavoriteProblem(message: SharedL10n.favoriteChoose) }
        try await FavoritePress.perform(favoriteId, value ? .on : .off)
        return .result()
    }
}
#endif
