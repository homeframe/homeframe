# Games people made

Add games other people wrote to [Games](party-games.md). Each one is a single file, and it plays like the built-in games: a shared screen shows it, and phones join by scanning a code.

Games people made is a beta feature, off until you turn it on.

## Turn it on

1. Open **Features** in the admin and turn on **Games**, then **Games people made**.
2. Open **Household → Chores** and find **Games people made**.

## Add a game from the gallery

Games in the [community gallery](community-gallery.md) were read and played by a Homeframe maintainer, who signed the exact file.

1. Turn on **Community gallery** under **Features**.
2. Under **Games people made**, press **Find games in the gallery**.
3. Each game shows a picture, how many can play, who made it, and whether its words are in your house's language. Press **Install…** on one.
4. Read what it can and can't do, and press **Add this game**.

When a newer version is out, the gallery says so and the button reads **Update…**. It shows what changed before you take it. Nothing updates by itself.

## Add a game from a file

1. Press **Add a game from a file…** and choose the `.hfgame` file.
2. Read what it says: the name, who made it, how many can play, and the file's fingerprint. Nothing is kept yet.
3. Press **Add this game**.

Open **Games** on a screen and the game is in the list, with "by" and its author's name. Adding a newer file of the same game takes the place of the old one.

To take one away, press **Remove** next to it. A round being played ends.

## Which screens can show one

The shared screen has to be a wall screen or a computer with Chrome, Edge, Firefox or a similar browser. The game is grayed out on a TV, in the tablet app and in Safari, because the sandbox isn't strong enough there.

Any phone can join, iPhones included.

## What a game can and can't do

A game someone else wrote runs in a sandbox. It **can't**:

- reach the internet, your network, or anything in your house
- see or change other games
- learn the players' names: it only knows them as player 1, player 2
- show a box to type in
- pay chore points or TV time, whatever it scores

It **can** show any words it likes on the shared screen and the phones while it's played, and it decides who wins. Don't enter a real PIN or code in one, even if it shows a keypad. A game marked **From a file** was reviewed by nobody, so add files only from people you trust. **Reviewed and signed** means a maintainer read and played it, not that it's perfect.

The details, and how to write a game of your own, are in [Games people write](../GAME-PACKAGES.md).

## Something not right?

- **"The game was stopped"**: it broke one of the sandbox's rules, or the screen's browser couldn't start it. The reason is next to the game under **Household → Chores → Games people made**. Try again, and if it keeps happening, remove the game and tell its author.
- **A game is marked Withdrawn**: the gallery took it back, and the reason is next to it. It can't be played any more. Remove it, or look in the gallery for a newer version.
- **"This game doesn't match what the gallery's maintainers signed"**: the file isn't the one that was reviewed. Nothing was added.
- **A game is missing after restoring a backup**: the restore says so when a game's copy in the backup was damaged or changed. Add it again from its file.
