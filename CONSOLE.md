# Debug console

Running `python main.py` opens the game window **and** a Python prompt (`>>>`) in
the terminal you launched it from. The prompt shares the same board the window
draws, so any change you make appears on screen straight away.

- Type `commands()` at the prompt to print the quick reference.
- `Ctrl-D` closes the console; the game keeps running.
- Closing the window (or pressing `Esc`) ends everything: the console closes
  too and the terminal is returned to normal, even if you were mid-way through
  typing at `>>>`.
- Up/down arrows recall previous commands.

## Squares

Anywhere a square is needed you can use a **coordinate** or an **index**:

| Coordinate | Index |
|-----------:|------:|
| `"a1"`     | 0     |
| `"h1"`     | 7     |
| `"a2"`     | 8     |
| `"e4"`     | 28    |
| `"h8"`     | 63    |

`index = rank * 8 + file`, with rank and file both counted from 0.

## Pieces

Pieces can be given as a **letter** (standard FEN letters) or a **number**:

| Piece  | White | Black | Type value |
|--------|:-----:|:-----:|:----------:|
| King   | `K`   | `k`   | 1          |
| Pawn   | `P`   | `p`   | 2          |
| Knight | `N`   | `n`   | 3          |
| Bishop | `B`   | `b`   | 4          |
| Rook   | `R`   | `r`   | 5          |
| Queen  | `Q`   | `q`   | 6          |

Colour values: `White = 8`, `Black = 16`. A piece's number is colour + type,
e.g. white queen = `8 | 6 = 14` (`01110`), black knight = `16 | 3 = 19` (`10011`).
Empty squares are `0`.

## Commands

| Command                 | What it does                               | Example              |
|-------------------------|--------------------------------------------|----------------------|
| `place(square, piece)`  | Put a piece on a square                    | `place("e4", "Q")`   |
| `remove(square)`        | Empty a square                             | `remove("e4")`       |
| `clear()`               | Empty the whole board                      | `clear()`            |
| `show()`                | Print the board as letters (rank 8 on top) | `show()`             |
| `show(raw=True)`        | Print the board as the stored numbers      | `show(raw=True)`     |
| `info(square)`          | Index, value, binary and name of a square  | `info("e4")`         |
| `fen()`                 | Print the current position as FEN          | `fen()`              |
| `fen("<FEN>")`          | Set the board to a FEN position            | `fen("8/8/8/8/8/8/8/K6k w - - 0 1")` |
| `start()`               | Reset to the standard starting position    | `start()`            |
| `moves()`               | All legal moves for the side to move       | `moves()`            |
| `moves(square)`         | Legal moves of one piece                   | `moves("g1")`        |
| `move(uci)`             | Play a move (must be legal)                | `move("e2e4")`, `move("e7e8n")` |
| `undo()`                | Take back the last move (same as Ctrl+Z)   | `undo()`             |
| `status()`              | Turn, check, result and moves played       | `status()`           |
| `pgn()`                 | Print the whole game as PGN                | `pgn()`              |
| `save_pgn()`            | Save the game to `games/` (like the Save PGN button) | `save_pgn()` |
| `load_pgn(path)`        | Load the first game in a PGN file, at its end | `load_pgn("games/x.pgn")` |
| `goto(n)`               | Show the position after n moves (0 = start), like clicking the move list | `goto(10)` |
| `perft(depth)`          | Count move sequences (move-generator test) and time it. Runs on a copy, so the window doesn't change. Returns `(nodes, seconds)` | `perft(4)` |
| `perft_divide(depth)`   | perft split by first move, `{"e2e4": 13160, ...}` | `perft_divide(3)` |
| `engines()`             | List the engines in `engines/`             | `engines()`          |
| `play(engine, colour)`  | Let an engine play a side (re-reads its file) | `play("random_engine", "black")` |
| `human(colour)`         | Play a side yourself again                 | `human("black")`     |
| `players()`             | Show who plays each side                   | `players()`          |
| `match(a, b, games=10)` | Engine v engine without the window, alternating colours | `match("random_engine", "random_engine", 20)` |
| `debug()`               | Pause the game loop in pdb (see below)     | `debug()`            |
| `pm()`                  | pdb at the last error raised at `>>>`      | `pm()`               |
| `commands()`            | Print the quick reference                  | `commands()`         |

`help(place)` (or any command) prints that command's docstring.

## Moves

Moves use **UCI** notation: from-square then to-square, plus the piece letter for
a promotion. Examples: `e2e4`, `g1f3`, castling `e1g1`, promotion `e7e8q`.

```
>>> moves("g1")
2 move(s): g1h3 g1f3
>>> moves("e7")
(not this side's turn)
0 move(s): -
>>> move("e2e4"); move("e7e5")
>>> move("e4e6")
ValueError: 'e4e6' is not a legal move here (see moves())
>>> status()
White to move, move 2
check: False   status: playing
legal moves: 29
moves played: e2e4 e7e5
>>> undo()
took back e7e5
```

- `move()` without a promotion letter promotes to a queen.
- Against an engine, `undo()` (like Ctrl+Z) takes back moves until it's your
  turn, so the engine's reply goes too.

## Games and PGN

```
>>> goto(5)
move 5 of 33
>>> pgn()
[Event "Casual game"]
...
1. e4 e5 2. Nf3 d6 3. d4 Bg4 ...
>>> save_pgn()
saved to /home/.../Chess/games/2026-12-04_17-40-02_Human-vs-Human.pgn
>>> load_pgn("games/2026-12-04_17-40-02_Human-vs-Human.pgn")
Human vs Human: 33 moves, result 1-0
```

- `goto()` keeps the rest of the game, like the move list's ◀ / ▶ buttons.
  `undo()` removes moves.
- `move(...)` from an earlier position keeps the rest of the game if it's the
  move that was played next; any other move replaces the rest.
- `load_pgn` checks the whole file before changing the board. A bad move
  raises `ValueError` naming it, and the board is left as it was.

## Engines

```
>>> engines()
engines: random_engine
>>> play("random_engine", "black")
Black is now played by Random
>>> players()
White: Human
Black: Random
>>> human("black")
Black is now played by a human
>>> match("random_engine", "random_engine", games=20)
```

Colours can be given as `"white"` / `"black"` or `"w"` / `"b"`. A
`breakpoint()` inside an engine's `choose_move` stops in pdb here, like one in
the game code. See the README's "Chess engines" section and
`engines/random_engine.py` for writing engines.
- `place`, `remove` and `clear` edit the board directly, which **clears the
  move history** (so `undo()` can't step back past an edit). `clear()` also
  resets the turn to White and removes castling rights.

## FEN positions

FEN (Forsyth-Edwards Notation) describes a whole position in one line. The game
starts from the standard position:

```
rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1
```

| Field | Example | Meaning |
|-------|---------|---------|
| 1. Placement  | `rnbqkbnr/.../RNBQKBNR` | Ranks 8 → 1 separated by `/`; letters are pieces, digits 1–8 are runs of empty squares |
| 2. Side to move | `w` | `w` or `b` |
| 3. Castling   | `KQkq` | Which castles are still allowed (`K` = White kingside ...), or `-` |
| 4. En passant | `-` / `e3` | The square a pawn could capture onto en passant, or `-` |
| 5. Halfmove clock | `0` | Moves since the last capture or pawn move (50-move rule) |
| 6. Fullmove number | `1` | Starts at 1, goes up after each Black move |

- `fen("<FEN>")` snaps the window to the position immediately and prints it back.
- Only the placement field is required: `fen("4k3/8/8/8/8/8/8/4K3")` fills in
  `w - - 0 1` for the rest.
- An invalid FEN gives an error saying what's wrong and **leaves the board unchanged**.
- `fen()` reflects edits made with `place` / `remove`, so you can set up a
  position by hand and then copy its FEN.

```
>>> fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1
>>> fen("8/8/8")
ValueError: placement needs 8 ranks separated by '/', got 3
>>> start(); fen()
rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1
```

## Direct access

These objects are also available at the prompt for anything the shortcuts
don't cover:

| Name     | What it is                                            |
|----------|-------------------------------------------------------|
| `board`  | The live `Board`. `board.squares` is the 64-number list. |
| `Piece`  | Piece constants and helpers (`Piece.WHITE`, `Piece.name(14)`, ...) |
| `Board`  | Square helpers (`Board.square_index("e4")`, `Board.square_name(28)`) |
| `STARTING_FEN` | The standard starting position as a FEN string |

```python
>>> board["e4"] = Piece.WHITE | Piece.QUEEN   # same as place("e4", "Q")
>>> board["e4"]
14
>>> board.squares[28]
14
>>> Piece.name(board["e4"])
'White Queen'
>>> board.side_to_move == Piece.WHITE, board.castling
(True, 'KQkq')
```

## Debugging with pdb

The game can be paused in the standard Python debugger (`pdb`) from the console.
While paused, the window freezes and the prompt changes to `(Pdb)`; every line
you type goes to pdb. When you continue, the game runs again and the prompt
returns to `>>>`.

### Three ways in

| How                                   | Where pdb stops                                   |
|---------------------------------------|---------------------------------------------------|
| Type `debug()` at `>>>`               | At the top of the game loop in `main()`           |
| Put `breakpoint()` in the game code   | On that line, the next time it runs               |
| Type `pm()` after an error at `>>>`   | Where that error was raised (post-mortem)         |

`breakpoint()` lines are ignored if you start the game with
`PYTHONBREAKPOINT=0 python main.py`, so you can leave them in temporarily.

### Useful pdb commands

| Command          | What it does                                               |
|------------------|------------------------------------------------------------|
| `l`              | List the source around the current line (`->` marks it)    |
| `ll`             | List the whole current function                            |
| `n`              | Run the current line, stop at the next one                 |
| `s`              | Step *into* the function called on this line               |
| `r`              | Run until the current function returns                     |
| `w`              | Show the call stack (where you are)                        |
| `u` / `d`        | Move up / down the call stack                              |
| `p expr`         | Print a value, e.g. `p board["e4"]`, `p Piece.name(12)`    |
| `pp expr`        | Pretty-print, e.g. `pp board.squares`                      |
| `b file:line`    | Set a breakpoint, e.g. `b main.py:120`                     |
| `b function`     | Break when a function is called, e.g. `b draw_pieces`      |
| `cl`             | Clear all breakpoints                                      |
| `c`              | Continue: resume the game and return to `>>>`             |
| `q` / `Ctrl-D`   | Same as `c` here, but also clears all breakpoints          |

Any other line is run as Python in the paused frame, e.g. `board["e4"] = 14`.

### Example

```
>>> debug()
Pausing the game loop...
> /home/anthony/Chess/main.py(148)main()
-> poll_debug_request()  # stops here in pdb if debug() was typed in the console
(Pdb) l
143  	    board["a1"] = Piece.WHITE | Piece.BISHOP  # example: white bishop on a1
144  	    start_console(board)  # live Python prompt in the terminal (see CONSOLE.md)
145  	
146  	    running = True
147  	    while running:
148  ->	        poll_debug_request()  # stops here in pdb if debug() was typed in the console
149  	        for event in pygame.event.get():
150  	            if event.type == pygame.QUIT:
151  	                running = False
152  	            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
153  	                running = False
(Pdb) p board["a1"]
12
(Pdb) n
> /home/anthony/Chess/main.py(149)main()
-> for event in pygame.event.get():
(Pdb) c
>>>
```

### Notes

- The game loop must call `poll_debug_request()` once per frame for `debug()`
  to work (it's the first line of the loop in `main.py`).
- In this setup `q` does **not** stop the program as it normally would in pdb;
  it resumes the game. Close the window (or press `Esc`) to exit.
- If you call a function at `>>>` that hits a `breakpoint()`, ordinary pdb runs
  in the console itself; `c` returns to `>>>` as usual.

## Example session

```
>>> clear()
>>> place("a1", "B"); place("e1", "K"); place("e8", "k"); place("d4", "n")
>>> show()
8  . . . . k . . .
7  . . . . . . . .
6  . . . . . . . .
5  . . . . . . . .
4  . . . n . . . .
3  . . . . . . . .
2  . . . . . . . .
1  B . . . K . . .
   a b c d e f g h
>>> show(raw=True)
8   0  0  0  0 17  0  0  0
7   0  0  0  0  0  0  0  0
6   0  0  0  0  0  0  0  0
5   0  0  0  0  0  0  0  0
4   0  0  0 19  0  0  0  0
3   0  0  0  0  0  0  0  0
2   0  0  0  0  0  0  0  0
1  12  0  0  0  9  0  0  0
    a  b  c  d  e  f  g  h
>>> info("d4")
square  d4 (index 27)
value   19  (binary 10011)
piece   Black Knight
```
