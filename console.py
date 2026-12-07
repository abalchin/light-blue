"""Live debug console.

Runs a Python prompt in the terminal that launched the game, sharing the same
Board object the window draws. Anything you change shows up on screen
immediately. See CONSOLE.md for the full reference, or type commands() at
the prompt.

Debugging with pdb
------------------
The console thread is the only thing that reads the terminal. When the game
thread stops in pdb (via debug() or a breakpoint() in the code), the console
forwards each line you type to pdb instead of running it, and hands the prompt
back to >>> once pdb continues. This avoids two readers fighting over stdin.
"""

import code
import os
import pdb
import queue
import sys
import threading
import time

try:
    import termios  # Unix only: used to restore the terminal on exit
except ImportError:
    termios = None

from board import STARTING_FEN, Board
from piece import Piece, perft_divide, timed_perft
from pgn import game_to_pgn, load_game, read_pgn_file, save_game
from players import Players, available_engines, colour_name, match, parse_colour, take_back

HELP = """
Chess debug console
-------------------
Squares can be given as coordinates ("e4") or indices (0 = a1 ... 63 = h8).
Pieces can be given as letters ("Q" = white queen, "n" = black knight)
or as numbers (Piece.WHITE | Piece.QUEEN).

  place(square, piece)   put a piece on a square        place("e4", "Q")
  remove(square)         empty a square                 remove("e4")
  clear()                empty the whole board
  show()                 print the board as letters
  show(raw=True)         print the board as stored numbers
  info(square)           details of one square          info("e4")
  fen()                  print the current position as a FEN string
  fen("<FEN>")           set the board to a FEN position
  start()                reset to the standard starting position
  moves()                all legal moves for the side to move
  moves(square)          legal moves of one piece            moves("g1")
  move("e2e4")           play a move (UCI; "e7e8n" promotes)
  undo()                 take back the last move (to your turn, vs an engine)
  status()               side to move, check, game result
  perft(depth)           count move sequences, timed (runs on a copy)  perft(4)
  perft_divide(depth)    perft split by first move                    perft_divide(3)

Games (PGN files):
  pgn()                  print the game as PGN
  save_pgn()             save the game to games/ (like the Save PGN button)
  load_pgn(path)         load the first game in a PGN file   load_pgn("games/x.pgn")
  goto(n)                show the position after n moves (0 = start); like the move list

Engines (files in engines/):
  engines()              list the engines
  play(engine, colour)   let an engine play a side       play("random_engine", "black")
  human(colour)          play a side yourself again        human("black")
  players()              show who plays each side
  match(a, b, games=10)  engine v engine without the window
  debug()                pause the game loop in pdb (l, n, s, p, c ...)
  pm()                   post-mortem pdb on the last console error
  commands()             print this help

breakpoint() anywhere in the game code also stops in pdb here.
In pdb, c (or q / Ctrl-D) resumes the game and returns to >>>.

Also available: board, Piece, Board, STARTING_FEN  (e.g. board.squares, board["e4"])
Ctrl-D at >>> closes the console; the game window keeps running.
"""

# How long the console waits after pdb resumes before showing >>> again.
# Covers the gap between two pdb stops when stepping with n / s.
_SETTLE_SECONDS = 0.3


# --- pdb plumbing ------------------------------------------------------------
class _DebuggerLink:
    """Shared state between the game thread's pdb and the console thread."""

    def __init__(self) -> None:
        self.lines: queue.Queue[str] = queue.Queue()
        self.waiting = threading.Event()  # pdb is blocked waiting for a line
        self.stopped = threading.Event()  # pdb is in an interaction (game frozen)
        self.pause_requested = threading.Event()  # set by debug()
        self.at_prompt = False  # console is showing ">>> " and waiting for input

    # pdb calls readline() on this object for each command
    def readline(self) -> str:
        self.waiting.set()
        try:
            return self.lines.get()
        finally:
            self.waiting.clear()


_link = _DebuggerLink()
_console_thread: threading.Thread | None = None


class _GamePdb(pdb.Pdb):
    """pdb that reads its commands from the console and never kills the game."""

    def __init__(self) -> None:
        # settrace backend traces only the thread that calls set_trace
        super().__init__(stdin=_link, nosigint=True, backend="settrace")
        self.prompt = "(Pdb) "

    def interaction(self, frame, tb_or_exc, *args, **kwargs):
        _link.stopped.set()
        if _link.at_prompt:
            print()  # move off the ">>> " prompt left on the line
        try:
            return super().interaction(frame, tb_or_exc, *args, **kwargs)
        finally:
            _link.stopped.clear()

    # q / exit / Ctrl-D would normally raise BdbQuit and crash the game:
    # resume instead.
    def do_quit(self, arg):
        self.message("(resuming game - close the window to exit)")
        self.clear_all_breaks()
        return self.do_continue(arg)

    do_q = do_exit = do_EOF = do_quit


def _in_console_thread() -> bool:
    return threading.current_thread() is _console_thread


def _set_trace(frame) -> None:
    if _in_console_thread():
        # Called from code run at >>>: the console thread reads stdin itself,
        # so ordinary pdb works (and routing through the console would deadlock).
        pdb.Pdb(backend="settrace").set_trace(frame)
    else:
        _GamePdb().set_trace(frame)


def _breakpointhook(*args, **kwargs) -> None:
    _set_trace(sys._getframe(1))


def poll_debug_request() -> None:
    """Call once per frame from the game loop. Stops in pdb there if debug() was used."""
    if _link.pause_requested.is_set():
        _link.pause_requested.clear()
        _GamePdb().set_trace(sys._getframe(1))  # stop in the caller (the game loop)


# --- Console -----------------------------------------------------------------
class _Console(code.InteractiveConsole):
    def raw_input(self, prompt: str = "") -> str:
        while True:
            if _link.waiting.is_set():
                # pdb has printed "(Pdb) " and wants a command
                self._feed_pdb(lambda: input())
                continue

            _link.at_prompt = True
            try:
                line = input(prompt)
            except EOFError:
                if _link.waiting.is_set():  # Ctrl-D meant for pdb
                    self._feed_pdb(lambda: "EOF")
                    continue
                raise
            finally:
                _link.at_prompt = False

            if _link.waiting.is_set():
                # A breakpoint was hit while we sat at ">>> ": the line is for pdb
                self._feed_pdb(lambda: line)
                continue
            return line

    def _feed_pdb(self, get_line) -> None:
        try:
            line = get_line()
        except EOFError:
            line = "EOF"
        except KeyboardInterrupt:
            print()
            line = ""
        # Clear before handing over, so we never mistake pdb's previous
        # request for a new one (that would swallow the next >>> line).
        _link.waiting.clear()
        _link.lines.put(line)
        self._settle()

    @staticmethod
    def _settle() -> None:
        """Wait until pdb asks for its next line, or has clearly let the game run on."""
        _link.waiting.wait(0.05)  # let pdb pick the line up
        idle_since = None
        while not _link.waiting.is_set():
            if _link.stopped.is_set():
                idle_since = None
            else:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since > _SETTLE_SECONDS:
                    return
            time.sleep(0.01)


# --- Shortcut commands -------------------------------------------------------
def _piece_value(piece: int | str) -> int:
    return Piece.from_symbol(piece) if isinstance(piece, str) else piece


def make_namespace(board: Board, players: Players) -> dict:
    """Build the set of names available at the console prompt."""

    def place(square: int | str, piece: int | str) -> None:
        """Put a piece on a square: place("e4", "Q") or place(28, Piece.WHITE | Piece.QUEEN)."""
        board[square] = _piece_value(piece)

    def remove(square: int | str) -> None:
        """Empty a square: remove("e4")."""
        board[square] = Piece.NONE

    def clear() -> None:
        """Empty every square (and reset turn, castling and move history)."""
        board.load_fen("8/8/8/8/8/8/8/8 w - - 0 1")

    def show(raw: bool = False) -> None:
        """Print the board with rank 8 at the top. raw=True prints the stored numbers."""
        width = 3 if raw else 2
        for rank in range(7, -1, -1):
            cells = []
            for file in range(8):
                piece = board[Board.index(file, rank)]
                cells.append(str(piece) if raw else Piece.symbol(piece))
            print(f"{rank + 1} " + "".join(c.rjust(width) for c in cells))
        print("  " + "".join(f.rjust(width) for f in "abcdefgh"))

    def info(square: int | str) -> None:
        """Print everything about one square: info("e4")."""
        index = Board.to_index(square)
        piece = board[index]
        print(f"square  {Board.square_name(index)} (index {index})")
        print(f"value   {piece}  (binary {piece:05b})")
        print(f"piece   {Piece.name(piece)}")

    def fen(fen_string: str | None = None) -> None:
        """fen() prints the position as FEN; fen("<FEN>") sets the board to it."""
        if fen_string is not None:
            board.load_fen(fen_string)
        print(board.to_fen())

    def start() -> None:
        """Reset the board to the standard starting position."""
        board.load_fen(STARTING_FEN)

    def moves(square: int | str | None = None) -> None:
        """moves() lists every legal move; moves("g1") just that piece's moves."""
        legal = board.legal_moves() if square is None else board.moves_from(square)
        if square is not None and board[square] and not Piece.is_colour(
            board[square], board.side_to_move
        ):
            print("(not this side's turn)")
        print(f"{len(legal)} move(s):", " ".join(m.uci() for m in legal) or "-")

    def move(uci: str) -> None:
        """Play a move in UCI notation: move("e2e4"), move("e7e8q") to promote."""
        uci = uci.strip().lower()
        promotion = Piece.from_symbol(uci[4]) & Piece.TYPE_MASK if len(uci) == 5 else Piece.QUEEN
        found = board.find_move(uci[:2], uci[2:4], promotion)
        if found is None:
            raise ValueError(f"{uci!r} is not a legal move here (see moves())")
        board.make_move(found)

    def undo() -> None:
        """Take back the last move (and the engine's reply, when playing an engine)."""
        before = len(board.move_history)
        take_back(board, players)
        taken = before - len(board.move_history)
        print(f"took back {taken} move(s)" if taken else "no moves to take back")

    def status() -> None:
        """Print whose turn it is, check, and the game result."""
        side = "White" if board.side_to_move == Piece.WHITE else "Black"
        print(f"{side} to move, move {board.fullmove_number}")
        print(f"check: {board.in_check()}   status: {board.status()}")
        print(f"legal moves: {len(board.legal_moves())}")
        if board.move_history:
            print("moves played:", " ".join(m.uci() for m in board.move_history))

    def pgn() -> None:
        """Print the whole game as PGN."""
        print(game_to_pgn(board, players.label(Piece.WHITE), players.label(Piece.BLACK)), end="")

    def save_pgn() -> None:
        """Save the game to a new file in games/."""
        path = save_game(board, players.label(Piece.WHITE), players.label(Piece.BLACK))
        print(f"saved to {path}")

    def load_pgn(path: str) -> None:
        """Load the first game in a PGN file, showing its final position."""
        game = read_pgn_file(path)  # checks every move before the board changes
        load_game(board, game)
        tags = game.headers
        print(f"{tags.get('White', '?')} vs {tags.get('Black', '?')}: "
              f"{len(game.moves)} moves, result {game.result}")

    def goto(ply: int) -> None:
        """Show the position after `ply` moves of the game (0 = the start)."""
        board.go_to(ply)
        print(f"move {board.ply} of {len(board.game_moves)}")

    def engines() -> None:
        """List the engines in the engines/ folder."""
        names = available_engines()
        print("engines:", ", ".join(names) if names else "none (add a .py file to engines/)")

    def play(engine: str, colour: str) -> None:
        """Let an engine play a side: play("random_engine", "black").
        Re-reads the engine's file, so edits take effect immediately."""
        players.set(colour, engine)
        side = colour_name(parse_colour(colour))
        print(f"{side} is now played by {players.label(parse_colour(colour))}")

    def human(colour: str) -> None:
        """Play a side yourself again: human("black")."""
        players.set(colour, None)
        print(f"{colour_name(parse_colour(colour))} is now played by a human")

    def show_players() -> None:
        """Show who plays each side."""
        for colour in (Piece.WHITE, Piece.BLACK):
            print(f"{colour_name(colour)}: {players.label(colour)}")

    def debug() -> None:
        """Pause the game loop in pdb. Use l, n, s, p ..., and c to resume."""
        _link.pause_requested.set()
        print("Pausing the game loop...")
        # Wait for pdb to take over so the next prompt is "(Pdb)", not ">>>"
        if not _link.waiting.wait(2):
            print("Game loop did not respond (is poll_debug_request() in the loop?)")

    def pm() -> None:
        """Post-mortem: open pdb where the last error at the console happened."""
        exc = getattr(sys, "last_exc", None) or getattr(sys, "last_value", None)
        if exc is None:
            print("No error to inspect yet.")
            return
        pdb.post_mortem(exc)

    def commands() -> None:
        """Print the console help."""
        print(HELP)

    return {
        "board": board,
        "Piece": Piece,
        "Board": Board,
        "STARTING_FEN": STARTING_FEN,
        "place": place,
        "remove": remove,
        "clear": clear,
        "show": show,
        "info": info,
        "fen": fen,
        "start": start,
        "moves": moves,
        "move": move,
        "undo": undo,
        "status": status,
        "pgn": pgn,
        "save_pgn": save_pgn,
        "load_pgn": load_pgn,
        "goto": goto,
        "engines": engines,
        "play": play,
        "human": human,
        "players": show_players,
        "match": match,
        "perft": lambda depth: timed_perft(board, depth),  # on a copy: the window doesn't change
        "perft_divide": lambda depth: perft_divide(board, depth),
        "debug": debug,
        "pm": pm,
        "commands": commands,
    }


def _run(namespace: dict) -> None:
    try:
        import readline  # noqa: F401  (arrow keys + history at the prompt)
    except ImportError:
        pass
    _Console(locals=namespace).interact(banner=HELP, exitmsg="Console closed.")


_saved_terminal = None  # terminal settings from before the console started


def start_console(board: Board, players: Players) -> None:
    """Start the console in a background thread. Call shutdown_console() on exit."""
    global _console_thread, _saved_terminal
    # Remember the terminal's normal settings: readline changes them while it
    # waits for input, and only puts them back when a line is entered.
    if termios and sys.stdin.isatty():
        try:
            _saved_terminal = termios.tcgetattr(sys.stdin.fileno())
        except termios.error:
            _saved_terminal = None
    # Route breakpoint() through the console, unless disabled (PYTHONBREAKPOINT=0)
    if os.environ.get("PYTHONBREAKPOINT") != "0":
        sys.breakpointhook = _breakpointhook
    _console_thread = threading.Thread(
        target=_run, args=(make_namespace(board, players),), daemon=True
    )
    _console_thread.start()


def shutdown_console(exit_code: int = 0) -> None:
    """End the program cleanly when the game window closes.

    If the console is still waiting at >>>, its thread is blocked reading the
    terminal and can't be interrupted. A normal interpreter exit would then
    hang (it waits for that read to finish), leaving the terminal in
    readline's no-echo mode. So instead: restore the terminal settings saved
    at startup and end the process immediately.

    Does nothing if the console was never started or was already closed with
    Ctrl-D; the program then exits normally.
    """
    if _console_thread is None or not _console_thread.is_alive():
        return
    if _saved_terminal is not None:
        try:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, _saved_terminal)
        except termios.error:
            pass
    reason = "game window was closed" if exit_code == 0 else "game stopped"
    print(f"\nConsole closed ({reason}).")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(exit_code)  # skip interpreter shutdown, which would wait on the console thread
