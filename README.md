# Chess

A desktop chess board written in Python with pygame, for playing chess against
yourself on one computer, and for developing chess engines to play against.
There is no online play or multiplayer.

**Current state:** the window draws a board, coordinates and pieces from an
internal 64-square array, starting in the standard position. Positions can be
loaded from and saved as FEN strings. Pieces can be placed and inspected from a
live Python console in the terminal, which also supports full `pdb` debugging
of the running game. Pieces are moved by dragging them with the mouse, and the
full rules of chess are enforced: legal moves only, turns, castling, en passant,
promotion, check, checkmate and the standard draws. Allowed moves are shown as
faded circles while a piece is held. Either side can be handed to a chess
engine from the `engines/` folder; writing a new engine means adding one file.

---

## Contents

- [Requirements and setup](#requirements-and-setup)
- [Running](#running)
- [Project layout](#project-layout)
- [How the board is represented](#how-the-board-is-represented)
- [Chess engines](#chess-engines)
- [Move list and PGN files](#move-list-and-pgn-files)
- [The window](#the-window)
- [The debug console](#the-debug-console)
- [Configuration](#configuration)
- [Known issues](#known-issues)
- [Roadmap](#roadmap)

---

## Requirements and setup

| Thing       | Version / detail                                     |
|-------------|------------------------------------------------------|
| Python      | 3.15 (conda environment named `chess`)               |
| pygame-ce   | 2.5.8 (community edition of pygame; same `import pygame`) |
| OS          | Developed on Linux; nothing Linux-specific in the code |

The `chess` conda environment already exists. To recreate it elsewhere:

```bash
conda create -n chess python=3.15
conda activate chess
pip install pygame-ce
```

`pygame-ce` is used instead of the original `pygame` because it ships wheels for
new Python versions and has extra features used here
(`pygame.transform.gaussian_blur`, SVG loading, font outlines).
Do not install both `pygame` and `pygame-ce` in the same environment; they
conflict.

## Running

```bash
conda activate chess
cd ~/Chess          # must be run from the project folder (see Known issues)
python main.py
```

- A window opens with the board. Close it or press **Esc** to quit.
- The terminal shows a `>>>` prompt: the [debug console](#the-debug-console).

To play against an engine, pick it from the **player menu** beside the board.
Click the box at the top, "Black   Human ▾", and choose an engine. Every `.py`
file in `engines/` is listed. You can also name engines when starting (each
side is a human unless given an engine):

```bash
python main.py --black random_engine                        # you play White
python main.py --white random_engine --black random_engine  # engine v engine
python main.py --pgn games/my_game.pgn                      # load a saved game
python main.py --help                                       # lists the engines
```

### Controls

| Action | Effect |
|--------|--------|
| Left-click a piece and drag | Pick it up (only the side to move's pieces); faded circles show where it may go |
| Release on an allowed square | The move is played; the piece snaps to the square's centre |
| Release anywhere else | The piece returns to where it was |
| Right-click while dragging | Cancel: the piece returns |
| Pawn dropped on the last rank | A picker shows queen, knight, rook, bishop; click one (click elsewhere / Esc / right-click cancels) |
| Ctrl+Z | Take back the last move (it's removed from the game) |
| ◀ / ▶ buttons, or ← / → keys | Step back / forward through the game's moves |
| Click a move in the list | Show the position after that move |
| Home / End | Jump to the start / the latest move |
| Mouse wheel over the list | Scroll the move list |
| Save PGN button, or Ctrl+S | Save the game to `games/` |
| Flip Board button, or Ctrl+F | Turn the board around (Black at the bottom); the coordinates and player menus follow |
| Player menu ("Black   Human ▾") | Choose who plays that side: Human or any engine in `engines/`. Esc, right-click or clicking elsewhere closes it |
| Engine analysis box (above the move list) | The search behind the position shown: engine and side, depth, positions searched, time taken, and its best line in SAN with its evaluation (White's point of view), on up to 2 rows and no longer than the depth. Filled by engines that set `self.info` (see below); while browsing it shows the analysis from then. Only there when an engine plays |
| Show / Hide Analysis button (beside Save PGN) | Show or hide the analysis box. Hidden, or with two humans, the window is laid out as before the box existed: the move list at full height, and with two humans Save PGN at full width and no button |
| Above the board | Icons of the pieces captured so far: white pieces from the board's left edge, black pieces up to its right edge. Several of a kind show once with a count (`♟×3`). They follow the position shown, so browsing back shows the captures up to then |
| New Game button, or Ctrl+N | Reset to the starting position and clear the move list (unsaved moves are lost) |
| Esc / close window | Quit |

On screen:

- **Faded circles** mark the squares the held piece may move to. Squares where
  it would capture get a faded **ring** around the enemy piece instead (a dot
  would be hidden behind it).
- The square the piece was lifted from is tinted, and the square it would land
  on is outlined.
- The **last move**'s two squares are tinted yellow; a king **in check** sits on
  a red square.
- **Whose turn it is** is shown by a small circle in that side's colour (white
  or black) just outside the board's top-right corner. It's hidden once the
  game is over.
- The line above the board shows **"Check"** or the result ("Checkmate — White
  wins", "Draw — stalemate", ...). It's empty during normal play.
- The **move list** to the right of the board shows the game in standard
  notation. The move that led to the position on the board is highlighted;
  moves after it (when you've stepped back) are dimmed.

## Project layout

```
Chess/
├── main.py         Window, drawing and the game loop
├── piece.py        Piece encoding, Move, and the rules: legal move generation
├── board.py        Board: the 64-number array, game state, FEN, make/unmake, results
├── console.py      Live Python console + pdb integration (runs in a thread)
├── players.py      Human or engine per side; loads and runs engines; headless matches
├── pgn.py          Move notation (SAN) and PGN files: write, save, read, load
├── move_panel.py   The move list beside the board, its buttons, scrolling
├── dropdown.py     The dropdown menus used to choose who plays each side
├── games/          Saved games (.pgn), created by the first save
├── engines/        One file per chess engine
│   └── random_engine.py   Plays random legal moves; the annotated template
├── PieceImages/    12 SVG piece images, named "<Colour> <Type>.svg"
├── CONSOLE.md      Full reference for the console and pdb debugging
├── README.md       This file
└── CLAUDE.md       Notes for AI assistants continuing the project
```

Dependencies between modules: `piece` has none at runtime (it refers to
`Board` for type hints only), `board` imports `piece`,
`players` and `pgn` import `board` and `piece` (`players` also loads engines),
`move_panel` imports `board` and `pgn`, `console` imports `board`, `piece`,
`players` and `pgn`, and `main` imports all of them. Engines import `board`
and `piece` only.
The board model (`piece.py`, `board.py`) and `pgn.py` have no pygame dependency.

## How the board is represented

### Pieces: one integer each (`piece.py`)

A piece is a single `int` made of a **type** (low 3 bits) and a **colour**
(next 2 bits), combined with bitwise OR:

| Type   | Value | Binary  |     | Colour | Value | Binary  |
|--------|:-----:|:-------:|-----|--------|:-----:|:-------:|
| None   | 0     | `00000` |     | White  | 8     | `01000` |
| King   | 1     | `00001` |     | Black  | 16    | `10000` |
| Pawn   | 2     | `00010` |     |        |       |         |
| Knight | 3     | `00011` |     |        |       |         |
| Bishop | 4     | `00100` |     |        |       |         |
| Rook   | 5     | `00101` |     |        |       |         |
| Queen  | 6     | `00110` |     |        |       |         |

```python
from piece import Piece

wb = Piece.WHITE | Piece.BISHOP     # 12  (0b01100)
Piece.piece_type(wb)                # 4   -> Piece.BISHOP   (wb & 0b00111)
Piece.colour(wb)                    # 8   -> Piece.WHITE    (wb & 0b11000)
Piece.is_colour(wb, Piece.WHITE)    # True
Piece.name(wb)                      # 'White Bishop'
Piece.symbol(wb)                    # 'B'   (FEN letter; lowercase = black)
Piece.from_symbol("n")              # 19  = black knight
```

`Piece` is a namespace of constants and static methods; pieces are never
instantiated as objects. The board stores the raw ints.

### Board: a list of 64 ints (`board.py`)

`Board().squares` is a `list[int]` of length 64, all `0` (empty) by default.
Square **0 is a1** and **63 is h8**, counting along each rank from White's side:

```
56 57 58 59 60 61 62 63   rank 8
48 49 50 51 52 53 54 55   rank 7
 ...
 8  9 10 11 12 13 14 15   rank 2
 0  1  2  3  4  5  6  7   rank 1
 a  b  c  d  e  f  g  h

index = rank * 8 + file        (both 0-based)
```

Squares can be addressed by index **or** coordinate:

```python
from board import Board

board = Board()
board["e4"] = Piece.WHITE | Piece.QUEEN     # same as board[28] = 14
board[28]                                   # 14
Board.square_index("e4")                    # 28
Board.square_name(28)                       # 'e4'
Board.index(file=4, rank=3)                 # 28
Board.file_of(28), Board.rank_of(28)        # (4, 3)
```

Invalid squares (`"z9"`, `64`) raise `ValueError`.

### Game state

Besides `squares`, a `Board` holds the rest of what a FEN string describes:

| Attribute         | Type          | Starting value | Meaning |
|-------------------|---------------|----------------|---------|
| `side_to_move`    | `int`         | `Piece.WHITE`  | `Piece.WHITE` or `Piece.BLACK` |
| `castling`        | `str`         | `"KQkq"`       | Castles still allowed, always in `KQkq` order; `""` for none |
| `en_passant`      | `int \| None` | `None`         | Square index a pawn can capture onto en passant |
| `halfmove_clock`  | `int`         | `0`            | Moves since last capture or pawn move |
| `fullmove_number` | `int`         | `1`            | Incremented after each Black move |

### FEN

```python
from board import Board, STARTING_FEN

board = Board.from_fen()                 # new board in the starting position
board = Board.from_fen("8/8/8/8/8/8/8/K6k w - - 0 1")
board.load_fen(STARTING_FEN)             # change an existing board in place
board.to_fen()                           # 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
```

- `load_fen` changes the board **in place**, so the window and console (which
  hold the same `Board`) update immediately.
- Only the placement field is required; missing fields default to `w - - 0 1`.
- The whole string is checked first. An invalid FEN raises `ValueError` with a
  specific message, and the board is left unchanged.
- `to_fen()` of a loaded FEN gives back the same string, apart from castling
  letters being put in `KQkq` order.

## The rules

### Where the rules live

Move generation is in **`piece.py`**. Playing moves and the game state are in
**`board.py`**. The usual way in is through the board:

```python
board.legal_moves()          # list[Move]: every legal move for the side to move
board.moves_from("g1")       # [Move(g1h3), Move(g1f3)]: one piece's moves
board.find_move("e2", "e4")  # the matching legal Move, or None
board.make_move(move)        # play it (updates turn, castling, en passant, clocks)
board.unmake_move()          # take the last move back
board.in_check()             # is the side to move in check?
board.status()               # 'playing', 'checkmate', 'stalemate', 'fifty-move rule',
                             # 'threefold repetition' or 'insufficient material'
board.move_history           # moves played since the position was loaded
board.pieces[Piece.WHITE | Piece.KNIGHT]   # {1, 6}: squares holding that piece
board.hash                   # 64-bit Zobrist hash of the position
```

**Legal moves are cached.** `legal_moves()` generates them once per position
and returns the stored list until the position changes. It's cheap to call every
frame, which the window does. The cache key is the whole position, so edits made
directly to `squares` from the console are noticed too. In that case the piece
lists and hash are rebuilt before generating.

### Moves

A `Move` (in `piece.py`) is a small immutable tuple `(start, target, flag)`:

| Flag | Meaning |
|------|---------|
| `Move.NORMAL` | Ordinary move or capture |
| `Move.DOUBLE_PAWN_PUSH` | Pawn moves two squares; sets the en passant square |
| `Move.EN_PASSANT` | En passant capture (the captured pawn is beside `target`) |
| `Move.CASTLE` | King's move of a castle; the rook moves too |
| `Move.PROMOTE_QUEEN` / `_ROOK` / `_BISHOP` / `_KNIGHT` | Pawn promotes |

`move.uci()` gives the standard text form (`"e2e4"`, `"e7e8q"`);
`move.is_promotion` and `move.promotion_type` describe promotions.

### How moves are generated

`generate_legal_moves(board)` produces only legal moves directly. It doesn't
try each move and take it back. Speed matters because engines and perft
generate moves for millions of positions.

1. **Piece lists.** `board.pieces[piece]` is the set of squares holding that
   piece, kept up to date by `make_move` / `unmake_move`. Generation visits
   only the squares that have pieces, never all 64.
2. **Precomputed tables**, built once when `piece.py` is imported:
   - `KNIGHT_TARGETS`, `KING_TARGETS` and `PAWN_CAPTURES`: where each piece
     can go from each square.
   - `ROOK_RAYS` / `BISHOP_RAYS` / `QUEEN_RAYS`: the squares along each
     direction, nearest first, so sliders just walk a tuple until blocked.
   - **Bitmasks**: a set of squares stored as one int (bit *n* = square *n*,
     `BIT[n] == 1 << n`). Examples are `KNIGHT_MASK[sq]` and
     `PAWN_ATTACK_MASK[colour][sq]`. Combining sets of squares is then one `|`
     or `&`.
   - **Interned moves**: every possible `Move` is created once
     (`NORMAL_MOVES[start][target]`, `PROMOTIONS`, ...) and reused, so
     generation allocates nothing.
3. **What restricts our pieces**, worked out once per position:
   - **Attacked squares**: `attacked_squares(board, colour)` gives a bitmask of
     every square the opponent's pieces attack. It's computed with our king
     removed, so the king can't step back along the line it's checked on.
   - **Checkers**: walking out from our king along the rays and knight jumps
     finds any piece giving check. In double check only the king moves. In
     single check, other pieces may only move to `check_mask`: the checker's
     square or the squares between it and the king.
   - **Pins**: one of our pieces between our king and an enemy slider may only
     move along that line.
4. **Moves**, piece by piece, from the piece lists with those restrictions
   applied:
   - **King:** only to squares that aren't attacked.
   - **Castling:** needs the right, the rook in place, empty squares between
     them, and no attacked square on the king's path. It isn't allowed in check.
   - **Pawns:** push, double-push, capture, and promote (one move per
     promotion piece).
   - **En passant** is the only move still checked by playing it. It's rare,
     and removing two pawns from one rank can expose the king in a way an
     ordinary pin doesn't.

`generate_pseudo_legal_moves` and `_generate_legal_moves_slow` keep the simple
approach: generate everything, play each move, and drop those that leave the
king attacked. That is the fallback for console positions without exactly one
king. It is also the reference that the fast generator was fuzz-tested against:
the two agreed in 62,890 positions from random games.

**Zobrist hash.** `board.hash` is a 64-bit number identifying the position.
It's built by XOR-ing a fixed random number for each piece on each square,
plus the castling rights, the en passant square and the side to move.
`make_move` updates it with a few XORs. Threefold repetition counts positions
by hash, and engines can use it as a transposition-table key.

### Game results

`board.status()` reports, in this order:

- **checkmate**: no legal moves and in check
- **stalemate**: no legal moves and not in check
- **fifty-move rule**: 100 half-moves without a capture or pawn move
- **threefold repetition**: the same position (pieces, turn, castling, en
  passant square) has occurred 3 times since it was loaded
- **insufficient material**: K v K, K + bishop or knight v K, or K+B v K+B
  with both bishops on the same colour squares

The draws are applied automatically (no claiming). Once the game is over, no
piece can be moved; Ctrl+Z still takes moves back.

### Correctness: perft

The move generator is checked with **perft**, which counts every sequence of
legal moves to a given depth and compares the total with published reference
values. A single wrong move anywhere changes the count. All of these match:

| Position | Depth | Count | Time |
|----------|------:|------:|-----:|
| Start position | 5 | 4,865,609 | 1.3 s |
| "Kiwipete" (castling, pins, en passant, promotions) | 4 | 4,085,603 | 0.8 s |
| Position 3 (en passant pins, rook endgame) | 6 | 11,030,083 | 2.7 s |
| Position 4 (promotions with capture, castling rights) | 4 | 422,333 | 0.1 s |
| Position 5 | 4 | 2,103,487 | 0.5 s |
| Position 6 | 4 | 3,894,594 | 0.7 s |

That's about 3.5 to 6 million nodes per second. The old generator, which played
and took back every move, managed about 0.45 million.

perft counts the moves at the last level without playing them ("bulk
counting").

**perft never changes the board you give it.** It makes one copy at the start
and searches that. Running it on the game's board doesn't move anything in the
window, and an engine can call it on its own board safely. Move generation
itself only reads the board. The one exception is en passant, which is briefly
played and taken back to check it's legal.

| Function (`piece.py`) | Returns |
|---|---|
| `perft(board, depth)` | The node count |
| `timed_perft(board, depth)` | `(nodes, seconds)`, and prints e.g. `perft(5): 4,865,609 nodes in 1.36s (3.58M nodes/s)` |
| `perft_divide(board, depth)` | The count split by first move, `{'e2e4': 13160, ...}`. When a count is wrong, compare it with another program's divide to find the move that's mishandled |

From the console, `perft(4)` is `timed_perft` on the game's board, and
`perft_divide(3)` is also available.

### Notes

- Editing the board directly (`board["e4"] = ...`, `place()` / `remove()` in the
  console) clears the move history, because moves played before an edit can't
  be cleanly taken back. `load_fen` resets it too.
- Positions without a king (possible from the console) are allowed; nothing
  counts as check for a side with no king.
- After a double pawn push, the en passant square is always set, even if no
  enemy pawn can capture. This matches most chess software.

## Chess engines

### Writing an engine

An engine is one file in `engines/` that defines a class called `Engine`:

```python
from board import Board
from piece import Move

class Engine:
    name = "My Engine"                   # shown in the window and in match results

    def choose_move(self, board: Board) -> Move:
        return board.legal_moves()[0]    # your thinking goes here
```

To start a new engine, copy `engines/random_engine.py` to
`engines/my_engine.py` and rewrite `choose_move`. That file is the annotated
template: its header covers the full contract, everything the board offers an
engine, how to try it, and how to debug it. Nothing else needs changing; every
`.py` file in `engines/` (not starting with `_`) is found automatically.

The rules an engine can rely on:

- `choose_move` is only called on the engine's turn with the game not over, so
  there's always at least one legal move.
- The `board` it gets is a **private copy**, with move history, so it can
  `make_move` / `unmake_move` freely while searching.
- It must return one of `board.legal_moves()`. An illegal move or an error is
  reported in the terminal. In the window that side goes back to a human; in a
  headless match that engine loses the game.
- `Engine()` is created with no arguments (give any parameters defaults).
- The game sets `engine.colour` (`Piece.WHITE` or `Piece.BLACK`) to the side it
  plays, both in the window and in `match()`.
- Optional: set `self.eval` (a number or text) in `choose_move` and the window
  shows it beside that engine's player menu, e.g. `Eval  +1.00` (above the top
  menu, below the bottom one). Engine Zero shows its material evaluation
  (White minus Black) this way, and keeps `self.score`, the same value from its
  own side's point of view, for choosing moves. Infinite values show as `+∞` /
  `-∞`, and on checkmate the window shows `+∞` (White won) or `-∞` (Black won)
  for every engine with an `eval`, since no engine moves once the game is over.
- Optional: set `self.info` to a new `players.SearchInfo(depth, nodes, time,
  lines)` in `choose_move`, and the **analysis box** above the move list shows
  it. `lines` is a list of `(evaluation, moves)`, best first; the box shows
  the first. Each evaluation is from White's point of view, or `None`. The
  moves start from the position `choose_move` was given. The window converts
  them to SAN, shows at most `depth` moves on at most 2 rows (ending in "…" if
  longer), and cuts a line short at any illegal move. `random_engine.py` shows
  the minimum (its one move, no evaluation). Engine Zero's `search()` takes
  optional `line` (filled with the best line found) and `info` (counts
  positions). Collecting them costs about 2% of search time.
- Engine Zero's search ends in a **quiescence search**: when `depth` runs
  out it keeps following captures (and promotions) until the position is quiet,
  with the option to "stand pat", before evaluating. Without it, a capture on
  the last ply looked like won material because the recapture was past the
  horizon (e.g. `+1.00` after 5...Qe7 from 6. Ng5 ... 7. Nxh7). Moves are
  ordered **captures first** (most valuable victim, least valuable attacker),
  which keeps it fast: depth 4 with quiescence is quicker than depth 4 was
  without it.
- The window keeps every evaluation an engine makes, stored by position, as
  soon as it has finished thinking. Browsing back through the game (← / →,
  Home / End, the move list) shows each engine's evaluation **of the position
  shown**. In a position where it was the other side's turn, an engine shows
  its latest earlier evaluation. Nothing is recomputed while browsing.

### Playing and testing engines

| Where | How |
|-------|-----|
| The window | The player menu by each side's end of the board: Human, or any engine file. Choosing an engine loads its file fresh, so pick it again after editing |
| Starting the game | `python main.py --white ENGINE --black ENGINE` |
| Console, mid-game | `play("random_engine", "black")`, `human("black")`, `players()`, `engines()` |
| Console, no window | `match("my_engine", "random_engine", games=20)`: alternates colours, prints each game and the score |
| Code | `from players import play_game, match, load_engine` |

- **Edits take effect without restarting:** `play()` and `match()` re-read the
  engine's file each time.
- **Engines think in a background thread,** so the window stays responsive. Each
  engine move is shown no sooner than `ENGINE_MIN_MOVE_TIME` (0.4 s, in
  `players.py`) after its turn starts, so fast engines stay watchable.
- **Ctrl+Z** (or `undo()`) against an engine takes back moves until it's your
  turn again, so the engine's reply is undone along with yours.
- **Debugging:** `print()` goes to the terminal, and `breakpoint()` inside
  `choose_move` stops in pdb at the console with the engine's variables. `c`
  lets it carry on.

```
>>> match("random_engine", "random_engine", games=4)
game   1: Random (random_engine) #1 vs Random (random_engine) #2: 1/2-1/2 threefold repetition, 370 plies
game   2: Random (random_engine) #2 vs Random (random_engine) #1: 1/2-1/2 stalemate, 307 plies
...
4 games in 0.1s
  Random (random_engine) #1: 2 / 4
  Random (random_engine) #2: 2 / 4
  endings: fifty-move rule 1, stalemate 2, threefold repetition 1
```

`play_game(white, black)` plays one game between two engine objects and returns
`(result, board)`, with the full `board.move_history`. `match(..., max_moves=N)`
calls a game a draw after N full moves, for engines that wander.

## Move list and PGN files

### Browsing a game

The board keeps the whole game, so you can step back through it and forward
again. Stepping back doesn't delete anything: `Board` remembers the moves
stepped over until you go forward, or play something else.

| `Board` member | Meaning |
|----------------|---------|
| `go_back()` | Step back one move, remembering it. `False` at the start |
| `go_forward()` | Replay the next remembered move. `False` if there is none |
| `go_to(ply)` | Show the position after `ply` moves (0 = the start) |
| `ply` | How many moves lead to the position shown |
| `game_moves` | The whole game: moves played up to here, then the remembered ones |
| `browsing` | `True` while an earlier position is shown |
| `start_fen` | The position the game started from (set by `load_fen` and edits) |

- **Playing a move from an earlier position:** if it's the move that was
  played in the game, the rest of the game is kept (it's the same as ▶).
  Any other move starts a new line from there, and the old continuation is
  dropped.
- **Ctrl+Z / `undo()`** takes moves back *and removes them*, including any
  moves after the position shown.
- **Engines wait while you browse.** An engine doesn't move while an earlier
  position is shown. It carries on when you return to the latest move, or when
  you play a different move from there.

### Saving and loading

**Save PGN** (or Ctrl+S, or `save_pgn()` at the console) writes the whole game
to a new file in `games/`, named by date, time and players, e.g.
`games/2026-12-04_17-36-25_Human-vs-Random.pgn`. It always saves the whole game,
even when an earlier position is shown. The terminal prints the path, and the
button shows "Saved" for a moment.

```
[Event "Casual game"]
[Site "?"]
[Date "2026.12.04"]
[Round "-"]
[White "Human"]
[Black "Random"]
[Result "*"]

1. e4 b5 2. Nf3 h5 *
```

- `White` / `Black` are the players' labels ("Human" or the engine's `name`).
- `Result` is `1-0`, `0-1` or `1/2-1/2` if the game is over on the board, and
  `*` otherwise.
- A game that didn't start from the standard position also gets
  `[SetUp "1"]` and a `[FEN "..."]` tag.

**Loading** with `python main.py --pgn <file>` (or `load_pgn(path)` at the
console) reads the first game in the file and shows its final position. Use ◀
or Home to step back through it.

- Comments `{...}`, variations `(...)`, annotation symbols (`!?`, `$1`) and a
  `FEN` tag are all handled. Variations are skipped: only the main line is loaded.
- Every move is checked against the rules. If a move can't be read or is
  illegal, the program stops before opening the window, naming the move, e.g.
  `could not load x.pgn: move 16. Qb9+: 'Qb9+' is not a move in SAN`.
- The PGN's player names aren't used: each side is a human unless `--white` /
  `--black` say otherwise.

### In code (`pgn.py`)

| Function | Returns |
|----------|---------|
| `move_to_san(board, move)` | `"Nf3"`, `"O-O"`, `"exd8=Q#"` (board = the position before the move) |
| `parse_san(board, "Nf3")` | The `Move` (raises `ValueError` if illegal or ambiguous) |
| `game_to_pgn(board, white, black)` | The game as PGN text |
| `save_game(board, white, black, directory=GAMES_DIR)` | The path of the new file |
| `read_pgn_file(path)` / `parse_pgn(text)` | `PgnGame(headers, start_fen, moves, result)` |
| `load_game(board, game)` | Sets the board to the game, at its final position |

SAN generation and parsing were checked by converting every legal move in
40 random games (205,933 moves) to SAN and back.

## The window

`main.py` draws, in order, every frame:

1. **`draw_background`**: dark grey vertical gradient with a soft drop shadow
   under the board. Built once and cached (`_build_background`), then blitted.
2. **`draw_board`**: the 8×8 squares with a thin dark border. White is at the
   bottom; a1 is a dark square.
3. **`draw_coordinates`**: rank numbers to the left and file letters below the
   board, in the margin.
4. **`draw_pieces`**: each non-zero entry of `board.squares`, centred in its
   square. Images come from `PieceImages/` via `_piece_image`, which loads the
   SVG named after `Piece.name(piece)` and caches the scaled result.

5. **`draw_status`**: the check or result line above the board (nothing during
   normal play), and **`draw_turn_indicator`**: the side-to-move circle outside
   the top-right corner (`TURN_RADIUS`, `TURN_GAP`, `TURN_COLOURS` set its look).
6. **`draw_game_highlights`**: last-move and check tints (drawn under the pieces).
7. While dragging: **`draw_move_hints`** (circles and capture rings, drawn over
   the pieces) and **`draw_held_piece`**. While choosing a promotion:
   **`draw_promotion_picker`**.

The **engine analysis box** (`AnalysisPanel` in `analysis_panel.py`) sits right
of the board from its second row (`analysis_panel_rect(font)`, as tall as
`AnalysisPanel.height_for(font)` needs), with the **move list** below it. It is
only drawn when an engine plays and the Show/Hide Analysis button has it on;
each frame `main` works this out and calls `panel.configure(...)`, which lays
the move list out again (full height without the box) only when it changes. It
draws `AnalysisHistory.lookup(board)`: the search of the position shown, or of
the latest earlier position an engine searched. SAN for its lines is worked
out once per analysis, not every frame. `format_eval` there is shared with the
Eval display.

The **move list** (`MovePanel` in `move_panel.py`) is drawn after the player
menus, in `move_panel_rect(font, with_analysis)`: from the board's second row,
or under the analysis box when that's shown, down to the bottom player menu. It
reads `board.game_moves` and `board.ply` each frame (SAN is worked out only for
new moves), so moves from the console or an engine appear too. Its colours
are constants at the top of `move_panel.py`.

The **player menus** (`PlayerMenus` in `main.py`, built on `Dropdown` in
`dropdown.py`) sit beside the board's first and last rows: Black's at the top,
or White's when the board is flipped. The options are Human plus every file in
`engines/`, read when the menu opens, so a new engine appears without a
restart. The top menu opens downwards over the move list and the bottom one
opens upwards. Choosing an option calls `set_player`, which loads the engine
fresh. If the file has an error, the traceback is printed and the side is left
as it was. The open list is drawn last, on top of everything.

**Captured pieces** are drawn just above the board by `draw_captured`, from
`board.captured_pieces` (the piece each move in the history captured, so
promotions and FEN start positions are handled, and browsing just works) via
`captured_counts(board, colour)`. Captured white pieces start at the board's
left edge and captured black pieces end at its right edge, each in the order
pawn, knight, bishop, rook, queen. Icons (`CAPTURED_ICON_SIZE`) are loaded from
the SVGs at that size (`_small_piece_image`), and black ones get a thin grey
outline (`_captured_icon`) so they show on the dark background. The status line
("Check", "Checkmate …") is centred higher up in the same margin.

`square_rect(square)` converts a square index to its on-screen `pygame.Rect`;
`square_at(pos)` does the reverse (window pixel → square index, or `None`).

**Dragging** is handled by the `Drag` class (the held piece, its origin square,
the grab offset and its legal moves) and `start_drag` / `finish_drag`, called
from the mouse events in `main()`. `start_drag` only picks up the side to move's
pieces (`can_pick_up`). `finish_drag` plays the move if the drop square is one
of the piece's legal targets. For a promotion it returns a `PromotionChoice`,
which the loop keeps until the player clicks a piece in the picker. Each frame while dragging, `draw_drag_highlights` runs before
the pieces, `draw_pieces` skips the origin square, and `draw_held_piece` draws
the piece at the mouse on top of everything. `update_cursor` shows a hand over
pieces.

## The debug console

While the game runs, the terminal it was started from is a live Python prompt
sharing the same `board` object. Changes show up in the window immediately.

```
>>> place("e4", "Q")          # white queen on e4 (uppercase = White)
>>> place(60, "k")            # black king on e8, by index
>>> show()                    # print the board as letters
>>> show(raw=True)            # print the stored numbers
>>> info("e4")                # index, value, binary, name
>>> fen()                     # print the position as FEN
>>> fen("<FEN>")              # snap the board to a FEN position
>>> start()                   # back to the starting position
>>> remove("e4"); clear()
>>> board.squares             # the raw list
>>> commands()                # quick reference
```

It also integrates the standard Python debugger:

- `debug()` pauses the game loop in `pdb` (`l`, `n`, `s`, `p`, `w`, `c`, ...).
- `breakpoint()` anywhere in the game code stops in `pdb` at that line.
- `pm()` opens post-mortem `pdb` on the last error raised at `>>>`.
- `c` (or `q` / `Ctrl-D`) resumes the game and returns to `>>>`.

Run with `PYTHONBREAKPOINT=0 python main.py` to ignore `breakpoint()` calls.

**See [CONSOLE.md](CONSOLE.md) for the full command and pdb reference.**

## Configuration

All settings are constants at the top of `main.py`:

| Constant                  | Meaning                                       | Current |
|---------------------------|-----------------------------------------------|---------|
| `SQUARE_SIZE`             | Square size in pixels; most sizes derive from it | 160  |
| `PIECE_SIZE`              | Piece image size in pixels                    | 150     |
| `MARGIN`                  | Base spacing unit around the board            | `SQUARE_SIZE // 2` |
| `WINDOW_WIDTH` / `HEIGHT` | Window size; board + move list are centred in it | 1280+9·margin × 1280+6·margin |
| `PANEL_WIDTH`             | Width of the move list                        | `SQUARE_SIZE * 11 // 4` (440) |
| `MOVE_FONT_SIZE`          | Text size in the move list                    | `SQUARE_SIZE // 6` |
| `LIGHT_SQUARE` / `DARK_SQUARE` | Square colours                           | beige / brown |
| `BG_TOP` / `BG_BOTTOM`    | Background gradient colours                   | dark greys |
| `LABEL_COLOR`             | Coordinate label colour                       | light grey |
| `FPS`                     | Frame rate cap                                | 60      |

## Known issues

- **Must be run from the project folder.** `_piece_image` builds the image path
  from `os.getcwd()`, so `python ~/Chess/main.py` from another directory fails
  with "No such file or directory: .../PieceImages/...". Fix by building the path
  from `Path(__file__).parent` instead.
- `requirements.txt` lists `pygame==2.6.1`, but the project uses **pygame-ce**
  (2.5.8). Installing from it would add the original pygame alongside pygame-ce,
  and the two conflict. It should read `pygame-ce==2.5.8`.
- `PIECE_SIZE` is set by hand rather than derived from `SQUARE_SIZE`, so changing
  `SQUARE_SIZE` alone will make pieces overflow or float in their squares.
- SVGs are rasterised at their native size and then scaled. pygame-ce's
  `pygame.image.load_sized_svg(path, (w, h))` would render them directly at the
  target size and look sharper.

## Roadmap

Done:

- [x] Window with board, coordinates, background and shadow
- [x] Binary piece encoding and 64-square board array
- [x] Pieces drawn from SVG images
- [x] Live console with shortcuts and coordinate-based squares
- [x] pdb debugging through the console
- [x] FEN import/export; game starts in the standard position
- [x] Drag and drop pieces with the mouse (snap to square on release)
- [x] Full rules: legal moves (perft-verified), turns, castling, en passant,
      promotion with a picker, check, checkmate, stalemate, 50-move,
      threefold repetition, insufficient material
- [x] Move hints (faded circles), last-move and check highlights, status line
- [x] Undo (Ctrl+Z / `undo()`)
- [x] Engine framework: one file per engine in `engines/`, human/engine per side,
      background thinking, headless matches; random-move engine as the template
- [x] Move list in SAN with back / forward browsing; save and load PGN files

Next, roughly in order:

- [ ] Click-to-move as well as drag
- [x] New game and flip board buttons
- [ ] Sounds for moves, captures and check
- [ ] Engines: material evaluation → minimax / alpha-beta search → move ordering,
      piece-square tables, iterative deepening with a time limit
