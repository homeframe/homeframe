import SwiftUI

/*
 * TV time for kids (#344, KidTimeLogic.swift): the kid-time screen, the
 * Android TV app's KidTimeUi.kt for the Siri Remote. It asks "Who's
 * watching?" (each kid's photo, a kid's own PIN when they have one, Grown-up
 * with a grown-up's PIN), says when time is up, bedtime has come or chores
 * come first, and takes a grown-up's PIN for more TV time, to let them watch
 * before the chores, or for more console time. On Apple TV it counts and locks
 * nothing (tvOS lets no app see another): the screen says so under the picker.
 */
struct TVKidTimeView: View {
    @ObservedObject var house: TVHouse
    /// The PIN pad, and what its PIN is for; nil: the card.
    @State private var pinFor: KidPinFor?
    @State private var pin = ""
    /// "Switch who's watching" on a time's-up or chores card.
    @State private var picking = false
    @State private var offline = false
    @FocusState private var focus: String?

    var body: some View {
        ZStack {
            TVGround()
            if let info = house.kidTime {
                TVClock(seconds: 5) { now in
                    content(info, now: now)
                }
            }
        }
        .toolbar(.hidden, for: .navigationBar)
        // Menu on the pad goes back to the card; on the card, back to where the TV was.
        .onExitCommand(perform: pinFor == nil ? nil : { closePad() })
        .onChange(of: house.kidAnswer) { _, answer in
            guard let answer, answer.code.isEmpty, KidTimeLogic.closes(op: answer.op) else { return }
            // A pick or a PIN the server took: back to where the TV was.
            pinFor = nil
            house.path.removeAll { $0 == .kidTime }
        }
        .onAppear { offline = false }
    }

    @ViewBuilder
    private func content(_ info: KidTimeInfo, now: Date) -> some View {
        VStack(spacing: 0) {
            if let target = pinFor {
                pad(info, target)
            } else {
                switch picking ? .who : KidTimeLogic.card(info, nowMs: house.kidServerNow(now)) {
                case .who: who(info, now: now)
                case .timeUp(let bedtime): timeUp(info, bedtime: bedtime)
                case .chores: chores(info)
                }
                if let words = problem {
                    Text(words).font(TVStyle.font(27, .medium)).foregroundStyle(Theme.accent)
                        .padding(.top, 22)
                        .accessibilityIdentifier("kidtime-error")
                }
            }
        }
        .padding(.horizontal, 60)
        .padding(.vertical, 48)
        .frame(maxWidth: 1500)
        .background(TVStyle.glass, in: RoundedRectangle(cornerRadius: TVStyle.radius, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: TVStyle.radius, style: .continuous).stroke(TVStyle.glassStroke))
        .padding(.horizontal, TVStyle.marginX)
        .padding(.vertical, TVStyle.marginY)
    }

    // MARK: the cards

    private func who(_ info: KidTimeInfo, now: Date) -> some View {
        VStack(spacing: 0) {
            heading(TVL10n.kidWho, TVL10n.kidWhoBody)
            HStack(alignment: .top, spacing: 28) {
                ForEach(info.people.prefix(8)) { kid in
                    Button {
                        if kid.pin && kid.id != info.viewer {
                            openPad(.kid(kid.id))
                        } else {
                            offline = !house.kidPick(kid.id)
                        }
                    } label: {
                        VStack(spacing: 10) {
                            TVKidFace(kid: kid, house: house, size: 132)
                            Text(kid.name).font(TVStyle.font(30, .semibold)).lineLimit(1)
                            Text(stateWords(kid, now: now)).font(TVStyle.font(25)).opacity(0.75).lineLimit(1)
                        }
                        .padding(.horizontal, 22).padding(.vertical, 20)
                        .frame(minWidth: 210)
                    }
                    .buttonStyle(TVButtonStyle(active: kid.id == info.viewer))
                    .focused($focus, equals: "kid-" + kid.id)
                    .accessibilityIdentifier("kidtime-face-" + kid.id)
                }
                Button {
                    openPad(.adult)
                } label: {
                    VStack(spacing: 10) {
                        ZStack {
                            Circle().fill(Color.white.opacity(0.14))
                            Image(systemName: "person.fill").font(.system(size: 56))
                        }
                        .frame(width: 132, height: 132)
                        Text(TVL10n.kidGrownUp).font(TVStyle.font(30, .semibold)).lineLimit(1)
                        Text(info.viewer == KidTimeLogic.adult ? TVL10n.kidWatchingAdult : " ")
                            .font(TVStyle.font(25)).opacity(0.75).lineLimit(1)
                    }
                    .padding(.horizontal, 22).padding(.vertical, 20)
                    .frame(minWidth: 210)
                }
                .buttonStyle(TVButtonStyle(active: info.viewer == KidTimeLogic.adult))
                .disabled(!info.pin)
                .focused($focus, equals: "adult")
                .accessibilityIdentifier("kidtime-adult")
            }
            .focusSection()
            if !info.pin {
                TVHint(words: TVL10n.kidPinNone).padding(.top, 18)
            }
            // A grown-up adds console time here too (#367): "+15" for a kid with console time.
            let gamers = info.people.filter(\.hasConsole).prefix(8)
            if info.pin && !gamers.isEmpty {
                Text(TVL10n.kidConsole).font(TVStyle.font(27)).foregroundStyle(TVStyle.sub).padding(.top, 34)
                HStack(spacing: 20) {
                    ForEach(Array(gamers)) { kid in
                        TVPillButton(title: TVL10n.kidConsoleMore(kid.name, KidTimeLogic.moreMinutes[0]),
                                     symbol: "gamecontroller.fill") {
                            openPad(.console(kid.id))
                        }
                        .accessibilityIdentifier("kidtime-console-" + kid.id)
                    }
                }
                .padding(.top, 14)
                .focusSection()
            }
            TVHint(words: TVL10n.kidAppleLimit)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 34)
        }
        .defaultFocus($focus, info.viewer.isEmpty || info.viewer == KidTimeLogic.adult
                      ? (info.people.first.map { "kid-" + $0.id } ?? "adult") : "kid-" + info.viewer)
    }

    private func timeUp(_ info: KidTimeInfo, bedtime: Bool) -> some View {
        let kid = KidTimeLogic.viewer(info) ?? KidDay()
        return VStack(spacing: 0) {
            heading(bedtime ? TVL10n.kidBedtimeTitle(kid.name) : TVL10n.kidUpTitle(kid.name),
                    bedtime ? TVL10n.kidBedtimeBody : TVL10n.kidUpBody)
            Text(TVL10n.kidMore).font(TVStyle.font(27)).foregroundStyle(TVStyle.sub)
            HStack(spacing: 20) {
                ForEach(KidTimeLogic.moreMinutes, id: \.self) { minutes in
                    TVPillButton(title: TVL10n.kidMoreMinutes(minutes), symbol: "plus") {
                        openPad(.more(kid.id, minutes))
                    }
                    .focused($focus, equals: "more-\(minutes)")
                    .accessibilityIdentifier("kidtime-more-\(minutes)")
                }
            }
            .padding(.top, 14)
            .focusSection()
            switchButton
        }
        .defaultFocus($focus, "more-\(KidTimeLogic.moreMinutes[0])")
    }

    private func chores(_ info: KidTimeInfo) -> some View {
        let kid = KidTimeLogic.viewer(info) ?? KidDay()
        return VStack(spacing: 0) {
            heading(TVL10n.kidChoresTitle(kid.name), TVL10n.kidChoresBody(kid.choresLeft))
            TVPillButton(title: TVL10n.kidLet, symbol: "checkmark") { openPad(.gate(kid.id)) }
                .focused($focus, equals: "gate")
                .accessibilityIdentifier("kidtime-gate")
            switchButton
        }
        .defaultFocus($focus, "gate")
    }

    private var switchButton: some View {
        TVPillButton(title: TVL10n.kidSwitch, symbol: "person.2.fill") { picking = true }
            .padding(.top, 30)
            .accessibilityIdentifier("kidtime-switch")
    }

    private func heading(_ title: String, _ body: String) -> some View {
        VStack(spacing: 12) {
            Text(title).font(TVStyle.font(52, .medium)).foregroundStyle(.white)
                .multilineTextAlignment(.center).lineLimit(2)
                .accessibilityAddTraits(.isHeader)
            Text(body).font(TVStyle.font(30)).foregroundStyle(TVStyle.sub)
                .multilineTextAlignment(.center).lineLimit(3)
        }
        .padding(.bottom, 34)
    }

    private func stateWords(_ kid: KidDay, now: Date) -> String { KidTimeTile.state(kid, house, now: now) }

    // MARK: the PIN pad

    private func pad(_ info: KidTimeInfo, _ target: KidPinFor) -> some View {
        VStack(spacing: 0) {
            Text(padTitle(info, target)).font(TVStyle.font(40, .medium)).foregroundStyle(.white)
                .multilineTextAlignment(.center).lineLimit(2)
                .accessibilityAddTraits(.isHeader)
            // Dots, never the digits: somebody else in the room can see the screen.
            Text(pin.isEmpty ? " " : String(repeating: "●", count: pin.count))
                .font(TVStyle.font(44)).foregroundStyle(.white)
                .frame(height: 64)
                .padding(.vertical, 16)
                .accessibilityLabel(TVL10n.kidPinDigits(pin.count))
                .accessibilityIdentifier("kidtime-pin-dots")
            VStack(spacing: 16) {
                ForEach(Self.keys, id: \.self) { row in
                    HStack(spacing: 16) {
                        ForEach(row, id: \.self) { key in
                            Button { press(target, key) } label: {
                                Text(label(key)).font(TVStyle.font(34, .semibold))
                                    .frame(width: 170, height: 84)
                            }
                            .buttonStyle(TVButtonStyle(radius: 20, prominent: key == "ok"))
                            .focused($focus, equals: "pin-" + key)
                            .accessibilityIdentifier("kidtime-pin-" + key)
                        }
                    }
                }
            }
            // A number pad reads 1 2 3 from the left in Arabic too, as Android TV's does (#364).
            .environment(\.layoutDirection, .leftToRight)
            .focusSection()
            if let words = problem {
                Text(words).font(TVStyle.font(27, .medium)).foregroundStyle(Theme.accent)
                    .padding(.top, 22)
                    .accessibilityIdentifier("kidtime-error")
            }
        }
        .defaultFocus($focus, "pin-1")
    }

    private static let keys = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["del", "0", "ok"]]

    private func label(_ key: String) -> String {
        switch key {
        case "del": return TVL10n.kidPinDelete
        case "ok": return TVL10n.kidPinOk
        default: return key
        }
    }

    private func padTitle(_ info: KidTimeInfo, _ target: KidPinFor) -> String {
        switch target {
        case .kid(let id): return TVL10n.kidPinKid(KidTimeLogic.kid(info, id)?.name ?? "")
        case .console(let id):
            return TVL10n.kidPinConsole(KidTimeLogic.moreMinutes[0], KidTimeLogic.kid(info, id)?.name ?? "")
        case .adult, .more, .gate: return TVL10n.kidPin
        }
    }

    private func press(_ target: KidPinFor, _ key: String) {
        guard key == "ok" else {
            pin = KidTimeLogic.pinAfter(pin, key)
            return
        }
        guard KidTimeLogic.pinReady(pin) else { return }
        offline = !house.kidPin(target, pin: pin)
        pin = ""
    }

    private func openPad(_ target: KidPinFor) {
        offline = false
        pin = ""
        pinFor = target
    }

    private func closePad() {
        pin = ""
        pinFor = nil
    }

    /// What to say about the last request: the connection, a wrong PIN, too many tries.
    private var problem: String? {
        if offline { return TVL10n.kidFailed }
        guard let answer = house.kidAnswer else { return nil }
        let kidPin: Bool
        if case .kid = pinFor { kidPin = true } else { kidPin = false }
        switch KidTimeLogic.problem(code: answer.code, picking: kidPin) {
        case nil: return nil
        case .pinWrong: return TVL10n.kidPinWrong
        case .pinWrongKid: return TVL10n.kidPinWrongKid
        case .pinWait: return TVL10n.kidPinWait
        case .offline, .failed: return TVL10n.kidFailed
        }
    }
}

/// A kid's face on the picker (#364): their People photo in a ring of their
/// color; the color alone while there is none, or it doesn't load.
struct TVKidFace: View {
    let kid: KidDay
    @ObservedObject var house: TVHouse
    var size: CGFloat

    var body: some View {
        let ring = KidTimeLogic.rgb(kid.colour).map { Color(red: $0.r, green: $0.g, blue: $0.b) } ?? Theme.accent
        let face = KidTimeLogic.face(kid.crop)
        ZStack {
            Circle().fill(ring)
            TVRemoteImage(url: KidTimeLogic.photoURL(hub: house.server.hub, photo: kid.photo), server: house.server) {
                Text(String(kid.name.prefix(1)).uppercased())
                    .font(.system(size: size * 0.42, weight: .semibold))
                    .foregroundStyle(Theme.onAccent)
            }
            .frame(width: size - 10, height: size - 10)
            .scaleEffect(face.zoom, anchor: UnitPoint(x: face.x, y: face.y))
            .frame(width: size - 10, height: size - 10)
            .clipShape(Circle())
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
