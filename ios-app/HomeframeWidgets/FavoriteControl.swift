import AppIntents
import SwiftUI
import WidgetKit

/// One favorite in Control Center, on the Lock Screen or on the Action button
/// (#400), chosen in the control's own settings. Add it once for each.
@available(iOS 18.0, *)
struct FavoriteControl: ControlWidget {
    var body: some ControlWidgetConfiguration {
        AppIntentControlConfiguration(kind: FavoriteKinds.control, provider: FavoriteControlProvider()) { item in
            ControlWidgetToggle(isOn: item.on, action: SetFavoriteIntent(favoriteId: item.id)) {
                Label(item.name, systemImage: item.symbol)
            } valueLabel: { on in
                Text(item.id.isEmpty ? SharedL10n.favoriteChoose : item.shown(on).stateWords)
            }
            .disabled(!item.available)
        }
        .displayName("control.favorite.display")
        .description("control.favorite.description")
        .promptsForUserConfiguration()
    }
}

@available(iOS 18.0, *)
struct ChooseFavoriteControlIntent: ControlConfigurationIntent {
    static let title: LocalizedStringResource = "favorite.type"

    @Parameter(title: "favorite.type") var favorite: FavoriteEntity?
}

@available(iOS 18.0, *)
struct FavoriteControlProvider: AppIntentControlValueProvider {
    private static let none = FavoriteItem(
        id: "", name: SharedL10n.favoriteTitle, domain: "", runs: false, on: false, available: true)

    func previewValue(configuration: ChooseFavoriteControlIntent) -> FavoriteItem {
        guard let id = configuration.favorite?.id else { return Self.none }
        return SharedFiles.group.snapshot.favorites?.first { $0.id == id } ?? Self.none
    }

    func currentValue(configuration: ChooseFavoriteControlIntent) async throws -> FavoriteItem {
        guard let id = configuration.favorite?.id else { return Self.none }
        // Not one of theirs anymore: it asks to be chosen again, and does nothing.
        return await WidgetLoader().favorites().first { $0.id == id } ?? Self.none
    }
}

private extension FavoriteItem {
    func shown(_ on: Bool) -> FavoriteItem {
        var item = self
        item.on = on
        return item
    }
}
