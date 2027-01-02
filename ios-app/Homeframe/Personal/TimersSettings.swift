import SwiftUI

/// Which of the house's timers this phone shows (#400), in the app's settings.
struct TimersRow: View {
    @ObservedObject var timers: PhoneTimers

    var body: some View {
        Section {
            Picker(TimersL10n.title, selection: Binding(get: { timers.show }, set: { wanted in
                Task { await timers.choose(wanted) }
            })) {
                ForEach(TimerShow.allCases, id: \.self) { Text(TimersL10n.name($0)).tag($0) }
            }
            .accessibilityIdentifier("timers-show")
        } footer: {
            Text(TimersL10n.how + "\n\n" + TimersL10n.limit)
        }
    }
}
