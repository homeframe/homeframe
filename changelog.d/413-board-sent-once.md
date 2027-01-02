- **A screen is sent its new board once (#413):** changing a screen's board
  could send the move twice, and in a rare order could send the board before it
  last. A screen that was reconnecting at that moment still gets its new board.
