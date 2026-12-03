# Chess

A desktop chess board written in Python with pygame, for playing chess against
yourself on one computer. There is no online play, multiplayer or engine.

**Current state:** the window draws a board, coordinates and pieces from an
internal 64-square array, starting in the standard position. Positions can be
loaded from and saved as FEN strings. Pieces can be placed and inspected from a
live Python console in the terminal, which also supports full `pdb` debugging
of the running game. Pieces can be dragged with the mouse; the rules of chess
are not implemented yet, so any piece can move anywhere.

---

## Contents

- [Requirements and setup](#requirements-and-setup)
- [Running](#running)
- [Project layout](#project-layout)
- [How the board is represented](#how-the-board-is-represented)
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

### Controls

| Action | Effect |
|--------|--------|
| Left-click a piece and drag | Pick it up; it follows the mouse from where you grabbed it |
| Release the mouse button | The piece snaps to the centre of the square under the piece's centre |
| Release off the board, or on its own square | The piece returns to where it was |
| Right-click while dragging | Cancel: the piece returns |
| Esc / close window | Quit |

While dragging, the square the piece came from is tinted and the square it would
land on is outlined. Dropping onto another piece replaces it (a capture). There
are no rules yet, and moves don't change the side to move or other FEN state.

## Project layout

```
Chess/
├── main.py         Window, drawing and the game loop
├── piece.py        Piece class: binary encoding of piece type and colour
├── board.py        Board class: the 64-number array, game state, squares, FEN
├── console.py      Live Python console + pdb integration (runs in a thread)
├── PieceImages/    12 SVG piece images, named "<Colour> <Type>.svg"
├── CONSOLE.md      Full reference for the console and pdb debugging
├── README.md       This file
└── CLAUDE.md       Notes for AI assistants continuing the project
```

Dependencies between modules: `piece` has none, `board` imports `piece`,
`console` imports `board` and `piece`, and `main` imports all three.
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

`square_rect(square)` converts a square index to its on-screen `pygame.Rect`;
`square_at(pos)` does the reverse (window pixel → square index, or `None`).

**Dragging** is handled by the `Drag` class (the held piece, its origin square
and the grab offset) and `start_drag` / `finish_drag`, called from the mouse
events in `main()`. Each frame while dragging, `draw_drag_highlights` runs before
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
- `PIECE_SIZE` is fixed at 150 rather than derived from `SQUARE_SIZE`, so changing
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

Next, roughly in order:

- [ ] Track side to move; highlight the last move; click-to-move as well as drag
- [ ] Legal move generation per piece type
- [ ] Special moves: castling, en passant, promotion
- [ ] Check, checkmate, stalemate and draw detection
- [ ] Move history, undo, flip board
