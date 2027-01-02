import SwiftUI
import UIKit

/// Right after pairing as someone's own app: whether it may notify, in the
/// app's own words before the system's question (the Android app asks the
/// same way: Personal.kt `showNotifyAsk`).
struct NotifyAsk: View {
    @ObservedObject var runtime: PersonalRuntime

    var body: some View {
        ZStack {
            Theme.paper.ignoresSafeArea()
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text(PersonalL10n.notifyTitle)
                        .font(.largeTitle.weight(.semibold))
                        .foregroundStyle(Theme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    Text(PersonalL10n.notifyWhy)
                        .font(.body)
                        .foregroundStyle(Theme.dim)
                        .fixedSize(horizontal: false, vertical: true)
                    Button(PersonalL10n.notifyAllow) { Task { await runtime.answerNotify(allow: true) } }
                        .buttonStyle(PrimaryButtonStyle())
                    Button(PersonalL10n.notifyLater) { Task { await runtime.answerNotify(allow: false) } }
                        .buttonStyle(QuietButtonStyle())
                        .accessibilityIdentifier("notify-later")
                }
                .frame(maxWidth: 620, alignment: .leading)
                .padding(Theme.margin)
                .frame(maxWidth: .infinity)
            }
        }
        .preferredColorScheme(.dark)
        .interactiveDismissDisabled()
    }
}

/// The personal app's part of the settings: its notifications, and the scene
/// its control runs.
struct PersonalSettingsSections: View {
    @ObservedObject var runtime = PersonalRuntime.shared
    @State private var messages = true
    @State private var pinKept = false
    @State private var pinDeclined = false

    var body: some View {
        Section {
            switch runtime.permission {
            case .allowed:
                Toggle(PersonalL10n.notifyTitle, isOn: $messages)
                    .onChange(of: messages) { runtime.sync?.prefs.notifyMessages = $0 }
            case .notAsked:
                Button(PersonalL10n.notifyAllow) { Task { await runtime.answerNotify(allow: true) } }
            case .denied:
                Text(PersonalL10n.settingsNotifyOff)
                Button(PersonalL10n.settingsNotifyOpen) {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
            }
        } header: {
            Text(PersonalL10n.settingsNotifyTitle)
        } footer: {
            Text(PersonalL10n.settingsNotifyDetail)
        }
        .onAppear {
            messages = runtime.sync?.prefs.notifyMessages ?? true
            Task { await runtime.refreshPermission() }
        }
        if let sync = runtime.sync {
            Section {
                NavigationLink(InboxL10n.inboxTitle) { InboxView(sync: sync, focus: nil, close: nil) }
            }
            let waiting = sync.outbox.items
            if !waiting.isEmpty {
                Section {
                    ForEach(waiting) { item in
                        Text(item.label.isEmpty ? InboxL10n.kind(QuickKind.of(item.kind)) : item.label)
                    }
                } header: {
                    Text(InboxL10n.quickWaiting)
                } footer: {
                    Text(InboxL10n.quickQueued)
                }
            }
        }
        Section {
            NavigationLink {
                TileChooser(runtime: runtime)
            } label: {
                HStack(alignment: .firstTextBaseline) {
                    Text(PersonalL10n.settingsControlRuns)
                    Spacer(minLength: 12)
                    Text(runtime.tileName.isEmpty ? PersonalL10n.settingsControlNone : runtime.tileName)
                        .foregroundColor(.secondary)
                        .multilineTextAlignment(.trailing)
                }
            }
        } header: {
            Text(PersonalL10n.settingsControlTitle)
        } footer: {
            Text(PersonalL10n.settingsControlDetail)
        }
        if let phoneWhere = runtime.phoneWhere { WhereRow(phoneWhere: phoneWhere) }
        if let timers = runtime.phoneTimers { TimersRow(timers: timers) }
        if runtime.pinVault.able {
            Section {
                if pinKept {
                    Button(runtime.pinVault.stopLabel, role: .destructive) {
                        runtime.pinVault.forget()
                        // Turned off here: not offered again by itself either.
                        runtime.pinVault.declined = true
                        pinKept = false
                        pinDeclined = true
                    }
                } else if pinDeclined {
                    Button(runtime.pinVault.offerAgainLabel) {
                        runtime.pinVault.declined = false
                        pinDeclined = false
                    }
                } else {
                    Text(PersonalL10n.pinSettingsHow).foregroundColor(.secondary)
                }
            } header: {
                Text(runtime.pinVault.settingsTitle)
            } footer: {
                Text(PersonalL10n.pinSettingsDetail)
            }
            .onAppear {
                pinKept = runtime.pinVault.kept
                pinDeclined = runtime.pinVault.declined
            }
        }
        // What the server lets this person use outside the app (#400), so a
        // favorite that is missing there is seen to be missing here.
        Section {
            let favorites = SharedFiles.group.snapshot.favorites ?? []
            if favorites.isEmpty {
                Text(PersonalL10n.favoritesNone).foregroundColor(.secondary)
            }
            ForEach(favorites) { Label($0.name, systemImage: $0.symbol) }
        } header: {
            Text(PersonalL10n.favoritesTitle)
        } footer: {
            Text(PersonalL10n.favoritesDetail)
        }
    }
}

/// The scenes and scripts the control may run, as the server offers them.
struct TileChooser: View {
    @ObservedObject var runtime: PersonalRuntime
    @Environment(\.dismiss) private var dismiss
    /// Nil while asking; empty when there is none.
    @State private var choices: [TileChoice]?
    @State private var failed = false

    var body: some View {
        List {
            if failed {
                Text(PersonalL10n.settingsControlAway).foregroundColor(.secondary)
            } else if let choices {
                if choices.isEmpty {
                    Text(PersonalL10n.settingsControlEmpty).foregroundColor(.secondary)
                }
                ForEach(choices) { choice in
                    Button {
                        runtime.chooseTile(choice)
                        dismiss()
                    } label: {
                        HStack {
                            Text(choice.name).foregroundColor(.primary)
                            Spacer(minLength: 12)
                            if choice.entityId == runtime.sync?.prefs.tileEntity {
                                Image(systemName: "checkmark").foregroundColor(.accentColor)
                            }
                        }
                    }
                }
            } else {
                ProgressView()
            }
        }
        .navigationTitle(PersonalL10n.settingsControlRuns)
        .navigationBarTitleDisplayMode(.inline)
        .task {
            let found = await runtime.sync?.tileChoices()
            choices = found
            failed = found == nil
        }
    }
}
