import ActivityKit
import AppIntents
import SwiftUI
import WidgetKit

/// A timer running at home, on the Lock Screen and in the Dynamic Island
/// (#400). iOS counts it down by itself. At zero the activity goes stale
/// (its `staleDate`) and is drawn once more: it says the time is up, and that
/// the phone can't know what happened at home since it last asked.
@available(iOS 16.2, *)
struct TimerActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: TimerActivityAttributes.self) { context in
            TimerLockView(id: context.attributes.timerId, timer: context.state, stale: context.isStale)
                .activityBackgroundTint(WidgetTheme.paper)
                .activitySystemActionForegroundColor(WidgetTheme.ink)
                .widgetURL(WidgetTheme.open)
        } dynamicIsland: { context in
            let timer = context.state
            let over = timer.over(stale: context.isStale)
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Image(systemName: "timer").font(.title2).foregroundColor(WidgetTheme.accent)
                        .accessibilityHidden(true)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    TimerCount(timer: timer, over: over).font(.title2.weight(.semibold)).frame(maxWidth: 110)
                }
                DynamicIslandExpandedRegion(.center) {
                    Text(timer.title).font(.headline).lineLimit(1).minimumScaleFactor(0.7)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(spacing: 6) {
                        TimerNote(timer: timer, over: over)
                        TimerButtons(id: context.attributes.timerId, timer: timer, over: over)
                    }
                }
            } compactLeading: {
                Image(systemName: timer.state == .paused ? "pause.fill" : "timer").foregroundColor(WidgetTheme.accent)
                    .accessibilityLabel(Text(timer.title))
            } compactTrailing: {
                TimerCount(timer: timer, over: over, short: true)
                    .frame(maxWidth: over ? 24 : (timer.seconds >= 3600 ? 62 : 44))
                    .foregroundColor(WidgetTheme.accent)
            } minimal: {
                Image(systemName: over ? "bell.fill" : "timer").foregroundColor(WidgetTheme.accent)
                    .accessibilityLabel(Text(timer.title))
            }
            .widgetURL(WidgetTheme.open)
            .keylineTint(WidgetTheme.accent)
        }
    }
}

@available(iOS 16.2, *)
private extension TimerActivityAttributes.ContentState {
    /// Gone off, or its time has passed since the house last said anything.
    func over(stale: Bool) -> Bool {
        if state == .done { return true }
        guard state == .running, let endsAt else { return false }
        return stale || endsAt <= Date()
    }
}

/// The countdown, drawn by iOS each second; what is left of a paused one.
@available(iOS 16.2, *)
private struct TimerCount: View {
    let timer: TimerActivityAttributes.ContentState
    let over: Bool
    var short = false

    var body: some View {
        Group {
            if over {
                if short {
                    Image(systemName: "bell.fill").accessibilityLabel(Text(SharedL10n.timerUp))
                } else {
                    Text(SharedL10n.timerUp).minimumScaleFactor(0.6)
                }
            } else if timer.state == .running, let ends = timer.endsAt {
                Text(timerInterval: min(Date(), ends)...ends, countsDown: true)
            } else {
                Text(HouseTimer.clock(timer.remaining))
            }
        }
        .monospacedDigit()
        .lineLimit(1)
        .multilineTextAlignment(.trailing)
    }
}

/// The small line: a press that did nothing, what "time's up" can't know, or when the house was last asked.
@available(iOS 16.2, *)
private struct TimerNote: View {
    let timer: TimerActivityAttributes.ContentState
    let over: Bool

    private var words: String {
        if !timer.problem.isEmpty { return timer.problem }
        let asked = timer.checkedAt.formatted(date: .omitted, time: .shortened)
        if over { return timer.state == .done ? SharedL10n.timerStopAtHome : SharedL10n.timerMaybe }
        return timer.state == .paused ? SharedL10n.timerPaused : SharedL10n.timerChecked(asked)
    }

    var body: some View {
        Text(words)
            .font(.caption)
            .foregroundColor(timer.problem.isEmpty ? WidgetTheme.dim : WidgetTheme.accent)
            .lineLimit(2)
            .minimumScaleFactor(0.85)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A minute more, pause or carry on, and stop. Buttons are iOS 17's; before
/// that a tap opens the app, where they are.
@available(iOS 16.2, *)
private struct TimerButtons: View {
    let id: String
    let timer: TimerActivityAttributes.ContentState
    let over: Bool

    var body: some View {
        if #available(iOS 17.0, *) {
            HStack(spacing: 8) {
                if timer.add { button("add", SharedL10n.timerAdd, nil, SharedL10n.timerAddLong) }
                if timer.pause, !over {
                    if timer.state == .paused {
                        button("resume", nil, "play.fill", SharedL10n.timerResume)
                    } else {
                        button("pause", nil, "pause.fill", SharedL10n.timerPause)
                    }
                }
                if timer.stop { button("cancel", nil, "xmark", SharedL10n.timerStop) }
            }
        }
    }

    @available(iOS 17.0, *)
    private func button(_ action: String, _ text: String?, _ symbol: String?, _ label: String) -> some View {
        Button(intent: PressTimerIntent(id, action)) {
            Group {
                if let text { Text(text) } else if let symbol { Image(systemName: symbol) }
            }
            .font(.subheadline.weight(.semibold))
            .frame(maxWidth: .infinity, minHeight: 36)
            .foregroundColor(WidgetTheme.ink)
            .background(Color.white.opacity(0.14), in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(label + ", " + timer.title))
    }
}

@available(iOS 16.2, *)
private struct TimerLockView: View {
    let id: String
    let timer: TimerActivityAttributes.ContentState
    let stale: Bool

    var body: some View {
        let over = timer.over(stale: stale)
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "timer").foregroundColor(WidgetTheme.accent).accessibilityHidden(true)
                Text(timer.title).font(.headline).lineLimit(1).minimumScaleFactor(0.7)
                Spacer(minLength: 8)
                TimerCount(timer: timer, over: over)
                    .font(.title.weight(.semibold))
                    .frame(maxWidth: 150, alignment: .trailing)
            }
            .foregroundColor(WidgetTheme.ink)
            TimerNote(timer: timer, over: over)
            TimerButtons(id: id, timer: timer, over: over)
        }
        .padding(14)
    }
}
