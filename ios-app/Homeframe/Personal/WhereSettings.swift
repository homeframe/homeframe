import SwiftUI
import UIKit

/// Home or away in the app's settings (#400): a page of its own, which says
/// what it does before its switch, and each further step under the last.
struct WhereRow: View {
    @ObservedObject var phoneWhere: PhoneWhere

    var body: some View {
        Section {
            NavigationLink {
                WhereSettings(phoneWhere: phoneWhere)
            } label: {
                HStack(alignment: .firstTextBaseline) {
                    Text(WhereL10n.title)
                    Spacer(minLength: 12)
                    Text(phoneWhere.shown.on ? WhereL10n.on : WhereL10n.off).foregroundColor(.secondary)
                }
            }
            .accessibilityIdentifier("where-row")
        } footer: {
            Text(WhereL10n.short)
        }
    }
}

struct WhereSettings: View {
    @ObservedObject var phoneWhere: PhoneWhere
    @State private var working = false
    @State private var problem: String?
    @State private var denied = false

    private var shown: PhoneWhere.Shown { phoneWhere.shown }

    var body: some View {
        List {
            Section {
                Text(WhereL10n.how)
                Text(WhereL10n.who)
                Text(WhereL10n.limits)
            }
            .foregroundColor(.secondary)
            if shown.byHomeAssistant, !shown.on {
                Section { Text(WhereL10n.homeAssistant).accessibilityIdentifier("where-ha") }
            } else {
                network
                if shown.on { place }
            }
        }
        .disabled(working)
        .navigationTitle(WhereL10n.title)
        .navigationBarTitleDisplayMode(.inline)
        .task { await phoneWhere.refresh() }
    }

    private func run(_ work: @escaping @MainActor () async -> Void) {
        working = true
        problem = nil
        denied = false
        Task {
            await work()
            working = false
        }
    }

    /// Step 1: the home network.
    private var network: some View {
        Section {
            Toggle(WhereL10n.turnOn, isOn: Binding(get: { shown.on }, set: { wanted in
                run {
                    guard wanted else { return await phoneWhere.turnOff() }
                    if case .refused(let words) = await phoneWhere.turnOn() { problem = words ?? WhereL10n.unreachable }
                }
            }))
            .accessibilityIdentifier("where-on")
            if shown.on {
                Text(shown.state.map { $0 == .home ? WhereL10n.showsHome : WhereL10n.showsAway } ?? WhereL10n.showsNothing)
                    .accessibilityIdentifier("where-state")
            }
            if let problem { Text(problem).foregroundColor(.red) }
        } footer: {
            if shown.offWaiting {
                Text(WhereL10n.offWaiting)
            } else if shown.on {
                Text(shown.noPublic ? WhereL10n.noPublic + "\n\n" + WhereL10n.offDeletes : WhereL10n.offDeletes)
            }
        }
    }

    /// Steps 2 and 3: the phone's location, while the app is open, then also closed.
    private var place: some View {
        Section {
            if shown.place {
                Text(WhereL10n.placeOn).accessibilityIdentifier("where-place-on")
                Toggle(WhereL10n.closed, isOn: Binding(get: { shown.closed }, set: { wanted in
                    run { denied = !(await phoneWhere.watchClosed(wanted)) }
                }))
                .accessibilityIdentifier("where-closed")
                Button(WhereL10n.placeForget, role: .destructive) { phoneWhere.forgetPlace() }
            } else {
                Button(WhereL10n.placeHere) {
                    run {
                        switch await phoneWhere.homeIsHere() {
                        case .done: break
                        case .denied: denied = true
                        case .rough: problem = WhereL10n.placeRough
                        }
                    }
                }
                .accessibilityIdentifier("where-here")
            }
            if denied {
                Text(shown.place ? WhereL10n.alwaysDenied : WhereL10n.placeDenied)
                Button(PersonalL10n.settingsNotifyOpen) {
                    if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                }
            }
        } header: {
            Text(WhereL10n.placeTitle)
        } footer: {
            Text(shown.place ? WhereL10n.closedWhy : WhereL10n.placeWhy)
        }
    }
}
