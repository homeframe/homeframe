import SwiftUI
import UIKit

/// Games with phones as controllers (#355; the logic: Games.swift, the line:
/// GameLink.swift): the shared game screen, drawn here as the web page draws
/// it (frontend games/screen.js), since tvOS has no web view.
/// - No game: the games to pick, then the picked one's choices and Open.
/// - The lobby: the code a phone's camera joins with, the short code to type
///   instead, who has joined, Start.
/// - Playing: the game's own view, Next or Finish now, End.
/// - Scores: who won, what a kid earned, Play again.
/// The screen stays awake (a game is watched, not pressed). Menu goes home and
/// closes the socket; the game ends on the server when nobody is left.
struct TVGamesView: View {
    @ObservedObject var house: TVHouse
    @StateObject private var link: GameLink

    init(house: TVHouse) {
        self.house = house
        _link = StateObject(wrappedValue: house.gameLink())
    }

    var body: some View {
        ZStack {
            TVGround()
            ScrollView(.vertical, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 30) {
                    TVScreenTitle(title: GameWords.t("games.title"))
                    content
                }
                .padding(.horizontal, TVStyle.marginX + 20)
                .padding(.vertical, TVStyle.marginY)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .toolbar(.hidden, for: .navigationBar)
        .task { await link.start(await house.gameEntry()) }
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            link.stop()
        }
    }

    @ViewBuilder private var content: some View {
        if link.failed {
            words(TVL10n.gamesFailed, id: "games-failed")
        } else if !link.started {
            words(TVL10n.gamesOpening, id: "games-opening")
        } else {
            let screen = link.screen
            if screen.link != .open {
                Text(GameWords.t(screen.link == .lost ? "games.lost" : "games.connecting"))
                    .font(TVStyle.body).foregroundStyle(TVStyle.sub)
                    .accessibilityIdentifier("games-status")
            }
            if !screen.error.isEmpty {
                Text(GameWords.t("games.error.\(screen.error)"))
                    .font(TVStyle.bodyStrong).foregroundStyle(Theme.alert)
                    .accessibilityIdentifier("games-error")
            }
            stage(screen)
        }
    }

    /// A line and nothing to press: the screen takes the focus, so Menu goes back.
    private func words(_ text: String, id: String) -> some View {
        Text(text).font(TVStyle.body).foregroundStyle(TVStyle.sub)
            .frame(maxWidth: .infinity, alignment: .leading)
            .focusable()
            .accessibilityIdentifier(id)
    }

    @ViewBuilder private func stage(_ screen: GameScreen) -> some View {
        switch screen.stage {
        case .waiting:
            Color.clear.frame(height: 1).focusable()
        case .pick:
            pick(screen.games ?? [])
        case .setup(let offer):
            setup(offer, screen)
        case .lobby:
            if let session = screen.session { lobby(session) }
        case .playing:
            if let session = screen.session { playing(session, view: screen.view) }
        case .results:
            if let session = screen.session { results(session) }
        }
    }

    // MARK: no game yet

    private func pick(_ games: [GameOffer]) -> some View {
        VStack(alignment: .leading, spacing: 24) {
            heading(GameWords.t("games.pick"))
            LazyVGrid(columns: [GridItem(.flexible(), spacing: 30), GridItem(.flexible(), spacing: 30)],
                      alignment: .leading, spacing: 30) {
                ForEach(games) { game in
                    Button { link.pick(game.id) } label: {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(GameWords.t("games.\(game.id).name")).font(TVStyle.font(34, .semibold))
                            Text(game.offered ? GameWords.t("games.\(game.id).about")
                                 : GameWords.t(game.why == "no_photos" ? "games.why.no_photos" : "games.notHere"))
                                .font(TVStyle.font(25)).opacity(0.8)
                                .lineLimit(3).multilineTextAlignment(.leading)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(28)
                        .frame(maxWidth: .infinity, minHeight: 210, alignment: .topLeading)
                    }
                    .buttonStyle(TVButtonStyle(grow: 1.03))
                    .disabled(!game.offered)
                    .accessibilityIdentifier("game-" + game.id)
                }
            }
        }
        .focusSection()
    }

    private func setup(_ offer: GameOffer, _ screen: GameScreen) -> some View {
        VStack(alignment: .leading, spacing: 26) {
            heading(GameWords.t("games.\(offer.id).name"))
            ForEach(offer.options, id: \.key) { option in
                VStack(alignment: .leading, spacing: 12) {
                    Text(GameViews.optionLabel(option.key)).font(TVStyle.caption).foregroundStyle(TVStyle.sub)
                    HStack(spacing: 18) {
                        ForEach(option.values, id: \.self) { value in
                            TVPillButton(title: GameViews.optionWords(option.key, value),
                                         active: screen.choice(option) == value) {
                                link.choose(option.key, value)
                            }
                            .accessibilityAddTraits(screen.choice(option) == value ? .isSelected : [])
                            .accessibilityIdentifier("opt-\(option.key)-\(value.text)")
                        }
                    }
                    .focusSection()
                }
            }
            actions {
                action("open", GameWords.t("games.open"), prominent: true) {
                    if let message = screen.openMessage() { link.send(message) }
                }
                action("back", GameWords.t("games.back")) { link.back() }
            }
        }
    }

    // MARK: the lobby

    private func lobby(_ session: GameSession) -> some View {
        VStack(alignment: .leading, spacing: 30) {
            heading(GameWords.t("games.\(session.game).name"))
            HStack(alignment: .center, spacing: 56) {
                if let entry = link.entry {
                    TVQRCode(text: entry.joinURL(session.join))
                        .frame(width: 400, height: 400)
                        .accessibilityLabel(GameWords.t("games.join.qr"))
                        .accessibilityIdentifier("games-code")
                    VStack(alignment: .leading, spacing: 14) {
                        Text(GameWords.t("games.join.scan")).font(TVStyle.font(40, .semibold)).foregroundStyle(.white)
                        Text(GameWords.t("games.join.code", ["address": entry.shortAddress, "code": session.code]))
                            .font(TVStyle.body).foregroundStyle(TVStyle.sub)
                        Text(session.code).font(TVStyle.font(72, .bold).monospaced()).kerning(6)
                            .foregroundStyle(.white)
                            .environment(\.layoutDirection, .leftToRight)
                            .accessibilityIdentifier("games-typed")
                    }
                }
            }
            players(session)
            actions {
                action("start", GameWords.t("games.start"), prominent: true, disabled: session.players.isEmpty) {
                    link.send(["type": "start"])
                }
                action("back", GameWords.t("games.back")) { link.send(["type": "end"]) }
            }
        }
    }

    private func players(_ session: GameSession) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(GameWords.plural("games.players", session.players.count, ["count": GameWords.number(session.players.count)]))
                .font(TVStyle.bodyStrong).foregroundStyle(.white)
                .accessibilityIdentifier("games-players")
            chips(session.players) { player in
                HStack(spacing: 10) {
                    if player.guest { tag(GameWords.t("games.guest")) }
                    if !player.here { tag(GameWords.t("games.away")) }
                }
            }
        }
    }

    // MARK: playing

    private func playing(_ session: GameSession, view: J) -> some View {
        VStack(alignment: .leading, spacing: 26) {
            heading(GameWords.t("games.\(session.game).name"))
            switch session.game {
            case "quiz": quiz(session, view)
            case "sketch": sketch(session, view)
            default: trivia(session, view)
            }
            actions {
                if Games.stepped.contains(session.game) {
                    action("next", GameWords.t("games.next"), prominent: true) { link.send(["type": "next"]) }
                } else {
                    action("finish", GameWords.t("games.finish")) { link.send(["type": "next"]) }
                }
                action("end", GameWords.t("games.end")) { link.send(["type": "end"]) }
            }
        }
    }

    /// The Kids' quiz (quiz.js `shared`): how far each child has got.
    @ViewBuilder private func quiz(_ session: GameSession, _ view: J) -> some View {
        let count = max(1, view["count"].int ?? 1)
        VStack(alignment: .leading, spacing: 16) {
            if view["subject"].str == "math" && session.subject == "spelling" {
                Text(GameWords.t("games.quiz.mathOnly")).font(TVStyle.body).foregroundStyle(TVStyle.sub)
            }
            ForEach(session.players.filter { view["players"][$0.id].exists }) { player in
                let mine = view["players"][player.id]
                let asked = mine["asked"].int ?? 0
                HStack(spacing: 22) {
                    TVGameFace(player: player, entry: link.entry, size: 64)
                    VStack(alignment: .leading, spacing: 8) {
                        Text(player.name).font(TVStyle.bodyStrong).foregroundStyle(.white)
                        Text(mine["done"].bool == true ? GameWords.t("games.quiz.done")
                             : GameWords.t("games.quiz.progress", ["asked": GameWords.number(asked),
                                                                   "count": GameWords.number(view["count"].int ?? 0)]))
                            .font(TVStyle.caption).foregroundStyle(TVStyle.sub)
                        GeometryReader { box in
                            ZStack(alignment: .leading) {
                                Capsule().fill(Color.white.opacity(0.14))
                                Capsule().fill(Theme.accent)
                                    .frame(width: box.size.width * min(1, Double(asked) / Double(count)))
                            }
                        }
                        .frame(height: 12)
                    }
                    Text(GameWords.t("games.quiz.right", ["count": GameWords.number(mine["right"].int ?? 0)]))
                        .font(TVStyle.bodyStrong).foregroundStyle(.white)
                }
                .padding(20)
                .background(TVStyle.glass, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                .opacity(mine["done"].bool == true ? 0.75 : 1)
            }
        }
    }

    /// Household trivia and Photo flashback (trivia.js, photos.js `shared`): the
    /// question, its four answers, the clock; who got it at the reveal.
    @ViewBuilder private func trivia(_ session: GameSession, _ view: J) -> some View {
        let q = view["q"]
        let photos = session.game == "photos"
        if q.exists {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    Text(GameWords.t("games.trivia.question", ["n": GameWords.number(q["n"].int ?? 0),
                                                              "of": GameWords.number(q["of"].int ?? 0)]))
                        .font(TVStyle.caption).foregroundStyle(TVStyle.sub)
                    Spacer()
                    if view["phase"].str == "question" { clock(q["left"].int ?? 0) }
                }
                HStack(alignment: .top, spacing: 40) {
                    if photos, let path = GameViews.photoPath(session, q), let url = link.entry?.url(path) {
                        AsyncImage(url: url) { image in
                            image.resizable().aspectRatio(contentMode: .fit)
                        } placeholder: {
                            Color.white.opacity(0.08)
                        }
                        .frame(maxWidth: 760, maxHeight: 520)
                        .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
                        .accessibilityLabel(GameWords.t("games.photos.photo"))
                        .accessibilityIdentifier("games-photo")
                    }
                    VStack(alignment: .leading, spacing: 22) {
                        Text(photos ? GameViews.photoQuestion(q) : GameViews.triviaQuestion(q))
                            .font(TVStyle.font(46, .semibold)).foregroundStyle(.white)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("games-ask")
                        answers(q, photos: photos)
                    }
                }
                if view["phase"].str == "reveal" {
                    chips(session.players, right: { view["gained"][$0.id].int ?? 0 > 0 }) { player in
                        if let gained = view["gained"][player.id].int, gained > 0 {
                            Text("+" + GameWords.number(gained)).font(TVStyle.bodyStrong).foregroundStyle(Theme.accent)
                        }
                    }
                } else {
                    Text(GameWords.t("games.trivia.answered", ["count": GameWords.number(view["answered"].array.count),
                                                              "total": GameWords.number(session.players.count)]))
                        .font(TVStyle.body).foregroundStyle(TVStyle.sub)
                }
                if let credit = GameViews.credit(q) {
                    Text(credit).font(TVStyle.font(22)).foregroundStyle(TVStyle.faint)
                }
            }
        }
    }

    private func answers(_ q: J, photos: Bool) -> some View {
        let options = q["options"].array
        let right = q["answer"].int
        return LazyVGrid(columns: [GridItem(.flexible(), spacing: 22), GridItem(.flexible(), spacing: 22)],
                         alignment: .leading, spacing: 22) {
            ForEach(Array(options.enumerated()), id: \.offset) { i, option in
                HStack(spacing: 18) {
                    Text(GameViews.marks[i % GameViews.marks.count]).font(TVStyle.font(30)).foregroundStyle(TVStyle.sub)
                        .accessibilityHidden(true)
                    Text(GameViews.answer(q, option, photos: photos)).font(TVStyle.font(34, right == i ? .bold : .medium))
                        .foregroundStyle(.white).lineLimit(2)
                    Spacer(minLength: 0)
                    if right == i { Image(systemName: "checkmark.circle.fill").font(.system(size: 34)).foregroundStyle(Theme.accent) }
                }
                .padding(.horizontal, 26).frame(minHeight: 96)
                .background(right == i ? Theme.accent.opacity(0.22) : Color.white.opacity(0.10),
                            in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .stroke(right == i ? Theme.accent : TVStyle.glassStroke, lineWidth: right == i ? 3 : 1))
                .opacity(right != nil && right != i ? 0.7 : 1)
                .accessibilityIdentifier("games-answer-\(i)")
            }
        }
    }

    /// Draw it, guess it (sketch.js `shared`): whose turn, the drawing as it is
    /// drawn, the word as blanks, who got it; never anybody's guess.
    @ViewBuilder private func sketch(_ session: GameSession, _ view: J) -> some View {
        let drawer = session.name(view["drawer"].str)
        let right = view["right"].object
        let guessers = session.players.filter { $0.id != view["drawer"].str }
        VStack(alignment: .leading, spacing: 20) {
            HStack {
                Text(GameWords.t("games.sketch.turn", ["n": GameWords.number(view["n"].int ?? 0),
                                                       "of": GameWords.number(view["of"].int ?? 0)]))
                    .font(TVStyle.caption).foregroundStyle(TVStyle.sub)
                Spacer()
                if view["phase"].str != "reveal" { clock(view["left"].int ?? 0) }
            }
            if view["phase"].str == "choose" {
                Text(GameWords.t("games.sketch.choosing", ["name": drawer])).font(TVStyle.font(44, .semibold))
                    .foregroundStyle(.white)
            } else {
                HStack(alignment: .top, spacing: 44) {
                    TVInkBoard(lines: Ink.lines(view["lines"]))
                        .frame(width: 880, height: 660)
                        .accessibilityLabel(GameWords.t("games.sketch.drawing", ["name": drawer]))
                        .accessibilityIdentifier("games-drawing")
                    VStack(alignment: .leading, spacing: 20) {
                        Text(GameWords.t("games.sketch.drawer", ["name": drawer])).font(TVStyle.body).foregroundStyle(TVStyle.sub)
                        if view["phase"].str == "reveal" {
                            Text(GameWords.t("games.sketch.itWas", ["word": view["word"].str]))
                                .font(TVStyle.font(46, .semibold)).foregroundStyle(.white)
                        } else {
                            let letters = view["pattern"].strings
                            Text(GameViews.pattern(letters)).font(TVStyle.font(54, .semibold).monospaced())
                                .foregroundStyle(.white)
                                .accessibilityLabel(GameWords.plural("games.sketch.letters", letters.filter { $0 != " " }.count,
                                                                     ["count": GameWords.number(letters.filter { $0 != " " }.count)]))
                                .accessibilityIdentifier("games-blanks")
                        }
                        Text(GameWords.t("games.sketch.guessed", ["count": GameWords.number(right.count),
                                                                 "total": GameWords.number(guessers.count)]))
                            .font(TVStyle.body).foregroundStyle(TVStyle.sub)
                        chips(guessers.filter { right[$0.id] != nil }, right: { _ in true }) { player in
                            if view["phase"].str == "reveal", let gained = right[player.id]?.int {
                                Text("+" + GameWords.number(gained)).font(TVStyle.bodyStrong).foregroundStyle(Theme.accent)
                            }
                        }
                        if view["phase"].str == "reveal" {
                            Text(right.isEmpty ? GameWords.t("games.sketch.nobody")
                                 : GameWords.t("games.sketch.drawerGained",
                                               ["name": drawer, "gained": GameWords.number(view["drawer_gained"].int ?? 0)]))
                                .font(TVStyle.body).foregroundStyle(.white)
                        }
                    }
                }
            }
        }
    }

    // MARK: the scores

    private func results(_ session: GameSession) -> some View {
        VStack(alignment: .leading, spacing: 22) {
            heading(GameWords.t("games.\(session.game).name"))
            Text(GameWords.t("games.results")).font(TVStyle.caption).foregroundStyle(TVStyle.sub)
            VStack(alignment: .leading, spacing: 12) {
                ForEach(Array(session.ranked.enumerated()), id: \.element.id) { place, player in
                    HStack(spacing: 22) {
                        Text(GameWords.number(place + 1)).font(TVStyle.bodyStrong).foregroundStyle(TVStyle.sub)
                            .frame(width: 44)
                        TVGameFace(player: player, entry: link.entry, size: 64)
                        Text(player.name).font(TVStyle.font(34, .semibold)).foregroundStyle(.white)
                        Spacer()
                        Text(session.game == "quiz"
                             ? GameWords.t("games.quiz.right", ["count": GameWords.number(player.score)])
                             : GameWords.plural("games.points", player.score, ["count": GameWords.number(player.score)]))
                            .font(TVStyle.bodyStrong).foregroundStyle(.white)
                    }
                    .padding(.horizontal, 24).padding(.vertical, 14)
                    .background(place == 0 ? Theme.accent.opacity(0.18) : TVStyle.glass,
                                in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                }
            }
            .frame(maxWidth: 1100)
            ForEach(session.paid, id: \.id) { paid in
                if paid.points > 0 {
                    Text(GameWords.plural("games.paidPoints", paid.points, ["name": session.name(paid.id)]))
                        .font(TVStyle.body).foregroundStyle(.white)
                }
                if paid.minutes > 0 {
                    Text(GameWords.plural("games.paidMinutes", paid.minutes, ["name": session.name(paid.id)]))
                        .font(TVStyle.body).foregroundStyle(.white)
                }
            }
            actions {
                action("again", GameWords.t("games.again"), prominent: true) { link.send(["type": "start"]) }
                action("back", GameWords.t("games.back")) { link.send(["type": "end"]) }
            }
        }
    }

    // MARK: parts

    private func heading(_ text: String) -> some View {
        Text(text).font(TVStyle.title).foregroundStyle(.white).accessibilityAddTraits(.isHeader)
    }

    private func clock(_ seconds: Int) -> some View {
        Text(GameWords.plural("games.trivia.left", seconds))
            .font(TVStyle.font(34, .semibold).monospacedDigit())
            .foregroundStyle(seconds <= 5 ? Theme.alert : .white)
            .padding(.horizontal, 22).padding(.vertical, 8)
            .background(Color.white.opacity(0.12), in: Capsule())
            .accessibilityIdentifier("games-clock")
    }

    private func tag(_ text: String) -> some View {
        Text(text).font(TVStyle.font(21, .medium)).foregroundStyle(.white)
            .padding(.horizontal, 12).padding(.vertical, 4)
            .background(Color.white.opacity(0.16), in: Capsule())
    }

    private func chips<Extra: View>(_ players: [GamePlayer], right: @escaping (GamePlayer) -> Bool = { _ in false },
                                    @ViewBuilder extra: @escaping (GamePlayer) -> Extra) -> some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 340), spacing: 18, alignment: .leading)], alignment: .leading,
                  spacing: 18) {
            ForEach(players) { player in
                HStack(spacing: 14) {
                    TVGameFace(player: player, entry: link.entry, size: 54)
                    Text(player.name).font(TVStyle.font(28, .semibold)).foregroundStyle(.white).lineLimit(1)
                    extra(player)
                }
                .padding(.leading, 8).padding(.trailing, 20).padding(.vertical, 8)
                .background(Color.white.opacity(0.10), in: Capsule())
                .overlay(Capsule().stroke(right(player) ? Theme.accent : TVStyle.glassStroke, lineWidth: right(player) ? 3 : 1))
                .opacity(player.here ? 1 : 0.7)
            }
        }
    }

    private func actions<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        HStack(spacing: 24) { content() }.padding(.top, 10).focusSection()
    }

    private func action(_ key: String, _ title: String, prominent: Bool = false, disabled: Bool = false,
                        _ run: @escaping () -> Void) -> some View {
        Button(action: run) {
            Text(title).font(TVStyle.font(30, .semibold)).padding(.horizontal, 40).frame(height: 84)
        }
        .buttonStyle(TVButtonStyle(radius: 20, prominent: prominent))
        .disabled(disabled)
        .accessibilityIdentifier("games-" + key)
    }
}

/// A player's face: their picture where the game gave one, else their initial, ringed in their color.
struct TVGameFace: View {
    let player: GamePlayer
    let entry: GameEntry?
    var size: CGFloat = 54

    var body: some View {
        let ring = KidTimeLogic.rgb(player.colour).map { Color(red: $0.r, green: $0.g, blue: $0.b) } ?? TVStyle.glassStroke
        ZStack {
            Circle().fill(Theme.card)
            if !player.photo.isEmpty, let url = entry?.url(player.photo) {
                AsyncImage(url: url) { image in
                    image.resizable().aspectRatio(contentMode: .fill)
                } placeholder: {
                    initial
                }
            } else {
                initial
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .overlay(Circle().stroke(ring, lineWidth: 3))
        .accessibilityHidden(true)
    }

    private var initial: some View {
        Text(player.initial).font(TVStyle.font(size * 0.45, .semibold)).foregroundStyle(.white)
    }
}

/// A drawing on white paper (ink.js `createBoard`), drawn whole from its lines.
struct TVInkBoard: View {
    let lines: [InkLine]

    var body: some View {
        Canvas { context, size in
            context.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.white))
            for line in lines where !line.points.isEmpty {
                let color = Self.color(Ink.inks[line.ink])
                let width = max(1, Ink.widths[line.width] * size.width)
                let at = line.points.map { CGPoint(x: $0.x * size.width, y: $0.y * size.height) }
                if at.count == 1 {
                    let dot = CGRect(x: at[0].x - width / 2, y: at[0].y - width / 2, width: width, height: width)
                    context.fill(Path(ellipseIn: dot), with: .color(color))
                    continue
                }
                var path = Path()
                path.addLines(at)
                context.stroke(path, with: .color(color), style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round))
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
    }

    static func color(_ hex: UInt32) -> Color {
        Color(red: Double((hex >> 16) & 0xff) / 255, green: Double((hex >> 8) & 0xff) / 255, blue: Double(hex & 0xff) / 255)
    }
}
