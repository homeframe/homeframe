# Sports scores

A Sports tile for the teams your household follows. Before a game, it shows who's playing, when, and where it's on. During the game it shows the score, and afterward the final.

## Follow a team

1. In the admin, open **Household → Sports**.
2. Choose **Add a team**.
3. Pick the league: NFL, NBA, MLB, NHL, MLS, WNBA, NWSL or the Premier League.
4. Type part of the team's name or city in **Find a team**, and choose **Follow** next to the team.

You pick each team from the league's list, so there's no team code to look up. Teams that TeamTracker already follows in Home Assistant are marked **In Home Assistant**.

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

With more than one team, the tile shows the most important game first: a game being played, then a final, then the next game. Tap the tile to see the next team.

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
