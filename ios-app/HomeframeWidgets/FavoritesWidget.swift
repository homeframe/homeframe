import AppIntents
import SwiftUI
import WidgetKit

/// The favorites pinned in the app (#400), each pressed on the widget itself
/// from iOS 17; before that a tap opens the app.
struct FavoritesWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: FavoriteKinds.list, provider: HomeProvider(widgets: ["favorites"])) { entry in
            FavoritesView(entry: entry)
        }
        .configurationDisplayName(Text("widget.favorites.name", comment: "The favorites widget's name in the widget gallery."))
        .description(Text("widget.favorites.description", comment: "The favorites widget's description in the widget gallery."))
        .families(home: [.systemSmall, .systemMedium], lock: [])
    }
}

struct FavoritesView: View {
    let entry: HomeEntry
    @Environment(\.widgetFamily) private var family

    private var favorites: [FavoriteItem]? {
        guard case .ready(let snapshot) = entry.content else { return nil }
        return Array((snapshot.favorites ?? []).prefix(family == .systemSmall ? 4 : 8))
    }

    private var columns: Int { family == .systemSmall ? 2 : 4 }

    var body: some View {
        Group {
            if let favorites {
                if favorites.isEmpty {
                    Text(SharedL10n.favoritesNone)
                        .font(.subheadline)
                        .foregroundColor(WidgetTheme.dim)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                } else {
                    grid(favorites)
                }
            } else {
                SetupFace()
            }
        }
        .widgetGround()
        .widgetURL(WidgetTheme.open)
    }

    private func grid(_ favorites: [FavoriteItem]) -> some View {
        VStack(spacing: 8) {
            ForEach(0..<2, id: \.self) { row in
                HStack(spacing: 8) {
                    ForEach(0..<columns, id: \.self) { column in
                        let at = row * columns + column
                        if at < favorites.count {
                            FavoriteButton(item: favorites[at])
                        } else {
                            Color.clear
                        }
                    }
                }
            }
        }
    }
}

/// One favorite as a button, lit when it is on.
struct FavoriteButton: View {
    let item: FavoriteItem

    var body: some View {
        if #available(iOS 17.0, *) {
            Button(intent: PressFavoriteIntent(item)) { face }
                .buttonStyle(.plain)
                .disabled(!item.available)
                .accessibilityLabel(Text(item.name + ", " + item.stateWords))
        } else {
            face
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Text(item.name + ", " + item.stateWords))
        }
    }

    private var face: some View {
        VStack(spacing: 3) {
            Image(systemName: item.symbol).font(.body.weight(.semibold))
            Text(item.name)
                .font(.caption2.weight(.medium))
                .lineLimit(2)
                .minimumScaleFactor(0.6)
                .multilineTextAlignment(.center)
        }
        .foregroundColor(item.on ? WidgetTheme.paper : WidgetTheme.ink)
        .padding(4)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous)
            .fill(item.on ? WidgetTheme.accent : Color.white.opacity(0.09)))
        .opacity(item.available ? 1 : 0.45)
    }
}

/// A favorite pressed on a widget: to what it was not when it was drawn, so
/// a second tap on a slow widget does not undo the first.
@available(iOS 17.0, *)
struct PressFavoriteIntent: AppIntent {
    static let title: LocalizedStringResource = "favorite.use"
    static let isDiscoverable = false

    @Parameter(title: "favorite.type") var favoriteId: String
    @Parameter(title: "favorite.use") var action: String

    init() {}

    init(_ item: FavoriteItem) {
        favoriteId = item.id
        action = (item.runs ? FavoriteAction.run : item.on ? .off : .on).rawValue
    }

    func perform() async throws -> some IntentResult {
        try await FavoritePress.perform(favoriteId, FavoriteAction(rawValue: action) ?? .toggle)
        return .result()
    }
}

/// One favorite, chosen in the widget's own settings, on the Home Screen or
/// the Lock Screen (iOS 17 and later: an older iOS has no button there).
@available(iOS 17.0, *)
struct FavoriteWidget: Widget {
    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: FavoriteKinds.one, intent: ChooseFavoriteIntent.self, provider: FavoriteProvider()) {
            FavoriteView(entry: $0)
        }
        .configurationDisplayName(Text("widget.favorite.name", comment: "The one-favorite widget's name in the widget gallery."))
        .description(Text("widget.favorite.description", comment: "The one-favorite widget's description in the widget gallery."))
        .supportedFamilies([.systemSmall, .accessoryCircular, .accessoryRectangular])
    }
}

@available(iOS 17.0, *)
struct ChooseFavoriteIntent: WidgetConfigurationIntent {
    static let title: LocalizedStringResource = "favorite.type"
    static let description = IntentDescription("widget.favorite.description")

    @Parameter(title: "favorite.type") var favorite: FavoriteEntity?
}

struct FavoriteEntry: TimelineEntry {
    let date: Date
    /// Nil: none chosen, or not one of theirs anymore.
    let item: FavoriteItem?
    var setup = false
}

@available(iOS 17.0, *)
struct FavoriteProvider: AppIntentTimelineProvider {
    private static let sample = FavoriteItem(
        id: "light.sample", name: "Kitchen", domain: "light", runs: false, on: true, available: true)

    func placeholder(in context: Context) -> FavoriteEntry { FavoriteEntry(date: Date(), item: Self.sample) }

    func snapshot(for configuration: ChooseFavoriteIntent, in context: Context) async -> FavoriteEntry {
        if context.isPreview, configuration.favorite == nil {
            return FavoriteEntry(date: Date(), item: SharedFiles.group.snapshot.favorites?.first ?? Self.sample)
        }
        return await entry(configuration)
    }

    func timeline(for configuration: ChooseFavoriteIntent, in context: Context) async -> Timeline<FavoriteEntry> {
        let now = Date()
        return Timeline(entries: [await entry(configuration)],
                        policy: .after(WidgetSchedule.nextRefresh(now: now, event: nil)))
    }

    private func entry(_ configuration: ChooseFavoriteIntent) async -> FavoriteEntry {
        guard SharedFiles.group.link.personal else { return FavoriteEntry(date: Date(), item: nil, setup: true) }
        guard let id = configuration.favorite?.id else { return FavoriteEntry(date: Date(), item: nil) }
        return FavoriteEntry(date: Date(), item: await WidgetLoader().favorites().first { $0.id == id })
    }
}

@available(iOS 17.0, *)
struct FavoriteView: View {
    let entry: FavoriteEntry
    @Environment(\.widgetFamily) private var family

    var body: some View {
        switch family {
        case .accessoryCircular:
            pressed {
                ZStack {
                    AccessoryWidgetBackground()
                    Image(systemName: entry.item?.symbol ?? "star").font(.title2)
                }
            }
            .accessoryGround()
        case .accessoryRectangular:
            pressed {
                HStack(spacing: 8) {
                    Image(systemName: entry.item?.symbol ?? "star").font(.title3)
                    VStack(alignment: .leading) {
                        Text(title).font(.headline).lineLimit(entry.item == nil ? 3 : 1)
                        if let item = entry.item { Text(item.stateWords).font(.caption) }
                    }
                    Spacer(minLength: 0)
                }
            }
            .accessoryGround()
        default:
            pressed {
                VStack(alignment: .leading, spacing: 4) {
                    Image(systemName: entry.item?.symbol ?? "star")
                        .font(.title)
                        .foregroundColor(entry.item?.on == true ? WidgetTheme.accent : WidgetTheme.ink)
                    Spacer(minLength: 0)
                    Text(title).font(.headline).foregroundColor(WidgetTheme.ink)
                    if let item = entry.item {
                        Text(item.stateWords).font(.subheadline).foregroundColor(WidgetTheme.dim)
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .widgetGround()
        }
    }

    private var title: String {
        entry.item?.name ?? (entry.setup ? SharedL10n.setup : SharedL10n.favoriteChooseHere)
    }

    @ViewBuilder private func pressed<Face: View>(@ViewBuilder _ face: () -> Face) -> some View {
        if let item = entry.item {
            Button(intent: PressFavoriteIntent(item), label: face)
                .buttonStyle(.plain)
                .disabled(!item.available)
                .accessibilityLabel(Text(item.name + ", " + item.stateWords))
        } else {
            face().widgetURL(WidgetTheme.open)
        }
    }
}
