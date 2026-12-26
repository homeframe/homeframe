# House guide on the TV, from Homedocs

[Homedocs](https://github.com/wendevlin/homedocs) is a Home Assistant app where you write pages about your home: what to do when the water is off, how the heating is set, what the doorbell does. Connected to Homeframe, those pages can be read on the TV with the remote, by anyone at home, with no phone and no sign-in.

## What it adds

- **A Guide button** on the TV's home screen, beside the calendar and the lists. It appears once a guide is connected.
- **The guide itself.** The pages are on one side and the open page on the other. Up and Down move along the pages and OK opens one. Right goes into the page, Up and Down scroll it, and Left goes back to the pages. Links to other pages of the guide are buttons under the text. Back closes it.
- **The page that fits the moment.** A Home Assistant automation can open one page on the TV (below).

## Connect it

1. In Homedocs, put the guide's pages in a folder. Homedocs can share a folder or one page, not everything at once.
2. In Homedocs, share that folder and copy the link. It looks like `http://homedocs.example:8098/s/…`. Your Homedocs must be a version that can share folders.
3. In Homeframe: **Settings → Connections → Homedocs**. Paste the link and choose **Connect**. Homeframe reads the folder first and saves the link only when it has pages.

Anyone who has the link and can reach Homedocs can read the pages, so keep passwords, codes and keys out of the guide. Homeframe stores the link's secret part encrypted, never shows it again, and never sends it to a TV.

## Open a page from an automation

```yaml
action: homeframe.tv_command
data:
  command: show_guide
  data: {page: water leaks}
  rooms: [kitchen]
```

`page` is the page's title or its file name. Without it, or when no page has that name, the guide opens at its first page. If something is playing on the TV the guide waits, unless `force: true` is in the data too.

## What a page shows

Headings, paragraphs, lists, bold words and links between the guide's pages. Pictures are left out, a table is shown a line for each row, and a link to a website is only its words.

An edit in Homedocs shows on the TV within a minute, the next time the page is opened. If Homedocs stops answering, pages the TV has opened since Homeframe started can still be read.

A TV with the Guest or Kid profile has no guide, because a guide can say how the doors work and when nobody is home. To let one read it, turn on **Show the guide on a Guest TV** or **Show the guide on a Kid TV** under Settings → Connections → Homedocs. Connecting a different link turns both off again.

A very long page is cut: a TV shows the first 300 paragraphs and list items of a page.

## Common problems

- **"That is not a Homedocs share link"**: copy the whole link from Homedocs' sharing page, with its `/s/` part. The address of Homedocs inside Home Assistant is not a share link.
- **"Homedocs does not share that any more"**: the link was turned off or deleted, or the folder was moved out of Homedocs. Make a new link and connect again.
- **"Homedocs is not answering at that address"**: check that Homedocs is running, and that its share port (8098 unless you changed it) is on under the app's Network settings.
- **No Guide button on the TV**: the TV's app may be older than this page (Screens → the TV → update), or the TV may have the Guest or Kid profile ([above](#what-a-page-shows)).
