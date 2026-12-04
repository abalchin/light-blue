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

To play against an engine, or watch engines play each other, name them when
starting (each side is a human unless given an engine):

```bash
python main.py --black random_engine                        # you play White
python main.py --white random_engine --black random_engine  # engine v engine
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
| Ctrl+Z | Take back the last move |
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

## Project layout

```
Chess/
├── main.py         Window, drawing and the game loop
├── piece.py        Piece encoding, Move, and the rules: legal move generation
├── board.py        Board: the 64-number array, game state, FEN, make/unmake, results
├── console.py      Live Python console + pdb integration (runs in a thread)
├── players.py      Human or engine per side; loads and runs engines; headless matches
├── engines/        One file per chess engine
│   └── random_engine.py   Plays random legal moves; the annotated template
├── PieceImages/    12 SVG piece images, named "<Colour> <Type>.svg"
├── CONSOLE.md      Full reference for the console and pdb debugging
├── README.md       This file
└── CLAUDE.md       Notes for AI assistants continuing the project
```

Dependencies between modules: `piece` has none at runtime (it refers to
`Board` for type hints only), `board` imports `piece`,
`players` imports `board` and `piece` (and loads engines), `console` imports
`board`, `piece` and `players`, and `main` imports all of them. Engines import
`board` and `piece` only.
The board model (`piece.py`, `board.py`) has no pygame dependency.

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
```

**Legal moves are cached.** `legal_moves()` generates them once per position
and returns the stored list until the position changes. It's cheap to call every
frame, which the window does. The cache key is the whole position, so edits made
directly to `squares` from the console are noticed too.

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

1. **Precomputed tables**, built once when `piece.py` is imported:
   - `KNIGHT_TARGETS[square]` and `KING_TARGETS[square]`: the squares a knight
     or king can jump to from each square.
   - `EDGE_DISTANCE[square][direction]`: how many squares to the board edge in
     each of the 8 directions, so sliding pieces never wrap around the board.
2. **Pseudo-legal moves** (`generate_pseudo_legal_moves`): every move the pieces
   can physically make. Pawns push, double-push, capture, capture en passant and
   promote (one move per promotion piece). Knights and kings use the tables.
   Bishops, rooks and queens slide until blocked. Castling requires the right,
   the rook in place, empty squares between them, and that the king isn't in
   check and doesn't cross or land on an attacked square.
3. **Legal moves** (`generate_legal_moves`): each pseudo-legal move is played
   with `make_move`, kept only if the mover's king isn't attacked afterwards
   (`is_square_attacked`), then taken back with `unmake_move`. This handles
   pins, discovered checks and en passant edge cases without special code.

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

| Position | Depth | Count |
|----------|------:|------:|
| Start position | 4 | 197,281 |
| "Kiwipete" (castling, pins, en passant, promotions) | 3 | 97,862 |
| Position 3 (en passant pins, rook endgame) | 4 | 43,238 |
| Position 4 (promotions with capture, castling rights) | 3 | 9,467 |
| Position 5 | 3 | 62,379 |
| Position 6 | 3 | 89,890 |

Run it from the console with `perft(3)`, or in code with
`from piece import perft; perft(board, depth)`.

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

### Playing and testing engines

| Where | How |
|-------|-----|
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
| `WINDOW_WIDTH` / `HEIGHT` | Window size; board is centred in it           | 1280+9·margin × 1280+6·margin |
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

Next, roughly in order:

- [ ] Click-to-move as well as drag
- [ ] Move list panel in standard notation (e.g. "Nf3", "O-O", "exd6 e.p.")
- [ ] Redo, flip board, new game button
- [ ] Sounds for moves, captures and check
- [ ] Engines: material evaluation → minimax / alpha-beta search → move ordering,
      piece-square tables, iterative deepening with a time limit
