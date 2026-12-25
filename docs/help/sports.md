# Sports scores

A Sports tile for the teams your household follows. Before a game, it shows who's playing, when, and where it's on. During the game it shows the score, and afterward the final.

## Follow a team

1. In the admin, open **Household → Sports**.
2. Choose **Add a team**.
3. Pick the league: NFL, NBA, MLB, NHL, MLS, WNBA, NWSL, the Premier League, college football, men's college basketball, the UEFA Champions League, La Liga, the Bundesliga, Serie A, Liga MX or the PWHL.
4. Type part of the team's name or city in **Find a team**, and choose **Follow** next to the team.

You pick each team from the league's list, so there's no team code to look up. In college football and men's college basketball, the list starts with this week's AP Top 25, each with its rank. Search to find any other school.

The CFL isn't offered: ESPN's public data hasn't listed CFL games since 2023. Teams that TeamTracker already follows in Home Assistant are marked **In Home Assistant**.

Following a first team turns on **Sports scores** under **Features**. Removing the last team turns it off again.

## Add the Sports tile to a board

1. In the admin, open **Rooms**, pick the room, and open its board's tiles.
2. In the list of tiles to add, choose **Sports**. It's offered once you follow a team.
3. Publish the board.

No board gets the tile by itself. One tile shows all your teams.

## What the tile shows

- **Before a game:** the team and who they play ("Patriots at NYJ"), the day ("Today", "Tomorrow", "Sun"), the time on the house's clock, and the channel or service ESPN lists, such as "CBS" or "Apple TV".
- **During a game:** the score with your team first ("2–1"), and the period and clock, such as "12:34 - 2nd" or "63'". The tile lights up, and a small dot appears after the team's name. The dot doesn't blink.
- **After a game:** the final score, for about a day.
- **Nothing this week:** a small line with the day of the next game ("Next: Jan 10"), or "No games soon" in the off-season.

- **In the playoffs:** the round before the teams, such as "Wild Card · Patriots at NYJ". Once the regular season has no game left, Homeframe also reads the playoff schedule, so the next playoff game shows as soon as ESPN lists it. After the preseason, the first regular-season game shows the same way.

With more than one team, the tile shows the most important game first: a game being played, then a final, then the next game. Tap the tile to see the next team.

## Watch the game on a TV

While a game is being played, or starts within half an hour, tapping the tile opens **Watch on TV** instead. It has one button for each app on your Homeframe TVs that carries the game, such as "Paramount+ on Living room TV". Tap one and that TV wakes up and opens the app. **Next team** goes on to your other teams.

Homeframe matches the channel ESPN lists to the apps that carry it:

- CBS: Paramount+; Fox: FOX One; NBC: Peacock; ESPN, ABC and ESPN+: ESPN; TNT and TBS: HBO Max
- Prime Video, Netflix, Peacock, Paramount+ and Apple TV (MLS Season Pass) games: that app
- NFL Network: NFL; NBA TV: NBA; MLB Network: MLB
- Live TV apps (YouTube TV, Sling TV, Fubo, DIRECTV) for the broadcast and cable channels they usually carry

Homeframe only opens the app. Find the game in the app yourself. It can't tell whether your plan includes the channel, so it never says the game will be on. Only apps that the TV itself reports are offered. If no TV has one, the sheet says which apps would carry the game. A local station or a regional sports channel has no app here, so the sheet just names the channel. Apple TVs aren't offered, because Homeframe can't open apps on them.

## Sports on e-ink and ESP32 screens

If an e-ink display's board has a Sports tile, your teams are lines in its house list: the score while a game is on (in a black box), the final for about a day, and the next game's day and time. See [E-ink displays](eink-displays.md).

An ESP32 touchscreen whose room's board has a Sports tile shows one line under the weather for the most important game: the score while it's on, then the final, then the next game. The line is hidden while no team plays this week. After you add the tile, download the screen's configuration again from its row under **Screens** and install it from ESPHome to get the line.

## Sports on the TV home screen

A Homeframe TV's **At home** card shows a short line for each of your teams that is playing now (the score and the clock) or plays today (the start time and the channel). Nothing shows on other days.

The time is the house's time zone, which comes from Home Assistant, even on a screen whose own clock is set to another zone.

## Where the scores come from

Homeframe looks in two places, in this order, and **Household → Sports** shows which one each team uses.

1. **TeamTracker in Home Assistant.** [TeamTracker](https://github.com/vasqued2/ha-teamtracker) is a community integration you install through HACS. Add a TeamTracker sensor for the team in Home Assistant, and Homeframe reads its games from there. Home Assistant does the checking, so Homeframe sends nothing outside your house for that team.
2. **ESPN's public scores.** For any other team, Homeframe reads ESPN's public sports data. You don't need an account or a key. **This source is unofficial.** ESPN doesn't document it or promise to keep it, so it could change or stop working without notice. If it does, the tile keeps its last scores, and TeamTracker still works.

Homeframe reads ESPN as little as it can:

- only while a screen with the tile, or the Sports page in the admin, is open;
- once for all your screens, however many there are;
- every 30 seconds while a game is on, starting 15 minutes before it begins;
- the team's schedule about every six hours the rest of the time;
- after a failed read, it waits a minute before trying again, then longer each time, up to half an hour.

## Turn it off

Turn off **Sports scores** under **Features**, or remove your teams. The tile disappears from the boards. Turn the feature back on and the tile comes back.

## Common problems

- **A team shows "No games scheduled":** it's the off-season, or ESPN hasn't listed the next game yet.
- **"Couldn't read the list of teams from ESPN":** Homeframe couldn't reach ESPN just now. Try again in a few minutes. Teams that TeamTracker follows are still listed.
- **The time says "TBD":** the league hasn't set the kickoff time yet. NFL games late in the season often wait like this.
- **A team uses ESPN even though TeamTracker follows it:** the TeamTracker sensor must be for the same team in the same league. Check that its `sport_path`, `league_path` and `team_id` attributes match.
