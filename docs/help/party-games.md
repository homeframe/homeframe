# Games with phones as controllers

Games puts a game on a shared screen (the TV, a wall or a tablet) and turns everyone's phone into its controller. To join, you scan the QR code on the screen with a phone's camera, or type a short code. It runs in the phone's browser, so nobody installs an app or makes an account.

Games is a beta feature, off until you turn it on.

## Turn it on

1. Open **Features** in the admin and turn on **Games**.
2. If the Kids' quiz should pay anything, set that up under Household → Chores → **Games** (see [What the Kids' quiz pays](#what-the-kids-quiz-pays)).

Turning Games off stops new games and hides the Games button again.

## Start a game

- **On a wall or tablet:** open the house menu and press **Games**.
- **On Homeframe for TV:** press **Games** on the TV's home row.

Pick a game and its choices, then press **Open the game**. The screen shows a QR code, the address to type, and a five-character code. Phones join while it waits. Each player's name, and their face if the house has one, shows up on the screen. Press **Start** when everyone is in. A household member's signed-in phone can press Start too.

On a TV, use the remote's arrows and OK to move between the buttons. Back leaves the game.

## Joining from a phone

- **A signed-in Homeframe phone** (the Homeframe app or a phone already signed in to Homeframe in its browser) joins as its person, with their name and face, and doesn't ask for anything.
- **Any other phone** asks for a name and plays as a guest.

If a phone goes to sleep or the browser is put away, open it again and it goes back to the same seat. A game ends by itself after half an hour with nobody playing.

Up to 8 players can join a game.

## The games

### Kids' quiz

Spelling and math, with each child working at their own level on their own phone. The shared screen only shows how far each child has got and how many they got right. The questions stay on each child's phone.

- **Spelling:** the phone says a word out loud and shows four spellings to pick from. If the phone can't speak, it gives the first letter and how many letters the word has instead. Spelling is in English and German so far. In other languages the quiz is math only.
- **Math:** level 1 is adding and taking away within 10. Level 2 works within 100, level 3 is the times tables, and level 4 adds dividing.

Pick how many questions and what to practice when you open it. Each child plays at the level set for them in the admin. A child without one, and every guest, plays at the level picked on the screen.

### Household trivia

Quick questions about your own house, such as "Which room has the most lights?", "Who did the most chores this week?", "How many chores did Sam do this week?", "Which month is Robin's birthday?" or "Whose birthday comes next?", general-knowledge questions, or both mixed. Everyone answers on their phone at the same time, and faster right answers score more. One player can play alone, or up to 8 together.

The shared screen and every phone show the clock: the seconds left and a bar that empties, which turns red for the last five seconds. Players get 20 seconds a question, or 30 when the general questions are for **Kids**. The answer shows as soon as everyone has answered.

When you open it, pick:

- **Questions from:** **House and general** (the default: every other question is a general one, and if the house runs short, general questions fill in), **Your house** only, or **General knowledge** only.
- **General questions for:** **Kids** for the easy ones, or **Whole family** to add harder ones.
- **Questions:** how many.

The general questions come with Homeframe, so nothing is downloaded during a game. They're a family-friendly selection of a few hundred questions from the [Open Trivia Database](https://opentdb.com) (animals, science, geography, math, art, sports, cartoons, vehicles and general knowledge), shared under the [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) license. Homeframe picked them, fixed a few typos and changed the spelling to US English. Each general question shows where it came from under it on the shared screen. They're in English whatever the house's language.

Household trivia is for the family only. Guests can't join it, and a screen set up for guests doesn't offer it. The questions only use what everyone playing is allowed to see. A room that one player's profile doesn't reach is never asked about.

The house questions only use what Homeframe already has, and a kind of question is left out when its data is missing:

- **Rooms and lights:** the areas and lights in Home Assistant.
- **Chores and points:** the chores done in the last seven days and each person's points, from [Chores](chores.md). A tie for "the most" is never asked.
- **Birthdays:** your yearly countdowns that belong to someone. Under Household → **Countdowns**, tick **Every year** and pick the person under **Whose birthday**. A countdown you added before can get its person from the list on its row. "Whose birthday comes next?" needs at least two people's birthdays.

If the house doesn't know enough yet, the screen says so instead of starting.

### Draw it, guess it

One player draws a word on their phone and everyone else guesses what it is. It needs at least two players, and guests can play.

- **Drawing:** when it's your turn, your phone offers three words. Pick one within a few seconds, or the first one is picked for you. Then draw it with your finger. You get seven colors, an eraser, a thin or thick pen, **Undo** for the last line and **Clear** to start over. The drawing shows up on the shared screen as you draw.
- **Guessing:** the screen shows the drawing and a blank for each letter. Halfway through the time, the first letter shows. Type your guess on your phone. Capital letters, accents and "the" or "a" in front don't matter. If you're one letter off, only your phone says "So close!". Nobody's guesses show on the shared screen, wrong or right. Only who got it shows.
- **For young players:** pick **Guessing: Pick from six**. Each phone then shows six words to tap instead of a box to type in. Everyone gets one try a turn.
- **Scores:** a right guess scores 200 points, plus up to 300 more the sooner it comes. The drawer gets 100 for each player who got it. The turn ends when the time runs out or when everyone has it, and the word shows on the screen.

When you open it, pick the **Words** (**Kids** for the easiest ones, such as a cat, the sun or a ball, or **Whole family** to add harder ones, such as a lighthouse or a submarine), the **Seconds to draw** and the **Rounds**. Everyone draws once each round. The words are in English, German and Arabic, following the house's language. Other languages get the English words for now.

### Photo flashback

"What year was this photo taken?" and "Where was this photo taken?", about your own photos. The photo shows on the shared screen, and the four answers on each phone. Guests can play.

- **Which photos:** the ones the screen already shows when it's resting: its screensaver's or Frame's albums, or its room's photos. The people it leaves out and its photo rules (favorites only, archived photos left out) count too. A game never shows a photo that screen wouldn't. Up to 40 of them are picked each time.
- **What they need:** the date the photo was taken, so only photos from [Immich](immich.md) are used. An uploaded photo's date is the day it was added, so uploads, shared albums and the built-in pictures are left out. For "where" questions, Immich has to know the place, and there have to be at least four different places among the photos. Otherwise the game asks about the year.
- **Not offered:** a screen without at least 3 dated photos shows Photo flashback grayed out, and says why.

Pick how many questions and whether to **Ask about** the year, the place or both. Scoring is the same as Household trivia: faster right answers score more.

### Games people made

You can add games other people wrote, from a file. They're off until you turn on **Games people made**, and they never pay points or TV time. See [Games people made](game-packages.md).

## What the Kids' quiz pays

Out of the box the quiz pays nothing. Under Household → Chores → **Games**, a grown-up can set:

- **Chore points a right answer**, and the **Most game points a day** for each child, counting all their quizzes together.
- **TV minutes for a pass**, given at most once a day when a child gets at least the **pass** share right (80% unless you change it). The minutes go into the child's [screen time](chores.md) for the day.
- **Each child's level**, from 1 to 4.

Only a child of the house earns anything, and only when they play on their own signed-in phone. Guests never earn anything. Every payout shows in the chores ledger as a game, approved by the grown-up who set the amounts.

## Games and TV time

If your kids have [TV time](chores.md#tv-time-for-kids), you pick whether games on the TV count toward it. Under Household → Chores → **Games**, set **Games on the TV and TV time**:

- **Don't count as TV time** (the default): Games opens on the TV whoever is watching, and none of the time spent in it comes off anyone's TV time. Running out of TV time, bedtime and chores first don't stop it.
- **Count as TV time**: on a TV that asks who's watching, Games works like any other app for a kid with TV time. It opens only if they have time left, it isn't bedtime, and their chores are done (when chores come first). The minutes on the Games screen come off their TV time. The heads-up shows before the end. When the time runs out, or at bedtime, the game closes and the TV goes back to Homeframe's home screen. A grown-up watching, or a kid without a daily limit, plays as before.

Only the TV counts. Games on a wall or tablet is never counted or stopped by TV time, because walls and tablets don't keep TV time. The Kids' quiz can still pay TV minutes either way.

The default is off because that's how Games has always worked, and because a quiz that pays TV minutes would otherwise use them up while it earns them.

## Privacy and safety

- **A join code only opens that one game.** It doesn't sign a phone in to Homeframe, doesn't reach the house's boards, cameras or controls, and never gives admin access. The QR code's link and the typed code stop working when the game ends.
- **Guests see only the game:** the questions, the other players' names and the scores. Guests' phones never see faces. Faces only show on the shared screen.
- **Photos stay on the shared screen.** In Photo flashback, no phone gets a photo, a family member's or a guest's. Phones get the question and the answers. The photo comes from the game itself, only while the game lasts.
- **Drawings are lines, not pictures.** A drawing goes from the phone to the screen as lines and points, kept to a set size and pace, and it's gone when the turn ends. What someone types as a guess only shows on their own phone.
- **Kid profiles count.** A child's phone joins as that child, plays at their level, and sees only what their profile allows.
- **Nothing leaves your house.** The games run on your Homeframe server, and the spelling words are spoken by the phone itself.
- **Games live in memory.** Restarting the server ends any game in progress. Scores aren't kept afterward, apart from the points and minutes a child earned.

## Something not right?

Games is in beta. If a phone can't join, a question looks wrong, or something on the TV doesn't respond to the remote, please say so on GitHub.
