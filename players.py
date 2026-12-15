"""Who plays each side, and how engines are run.

Each side is played either by a human (with the mouse) or by an engine from
the engines/ folder. See engines/random_engine.py for how to write an engine.

    players = Players()
    players.set(Piece.BLACK, "random_engine")    # an engine plays Black
    players.set(Piece.BLACK, None)               # a human plays Black again

The game loop asks an EngineRunner each frame whether an engine has a move
ready; the runner thinks in a background thread so the window never freezes.

    play_game(white_engine, black_engine)        # one game without the window
    match("random_engine", "random_engine", 20)  # several, with a summary
"""

from __future__ import annotations

import copy
import importlib
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from board import STARTING_FEN, Board
from piece import Move, Piece

PROJECT_DIR = Path(__file__).resolve().parent
ENGINES_DIR = PROJECT_DIR / "engines"

# Engines import board/piece by name, so the project folder must be importable
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

# An engine move is shown no sooner than this after it became the engine's
# turn, so moves stay visible (an instant reply is hard to follow).
ENGINE_MIN_MOVE_TIME = 0.0  # seconds # 0.0 to show speed of calculation


# --- Loading engines ---------------------------------------------------------
def available_engines() -> list[str]:
    """Names of the engines in engines/ (file names without .py)."""
    return sorted(p.stem for p in ENGINES_DIR.glob("*.py") if not p.stem.startswith("_"))


def load_engine(name: str):
    """Create the Engine from engines/<name>.py.

    The file is re-read every time, so edits to an engine take effect without
    restarting the game.
    """
    name = name.removesuffix(".py")
    if name not in available_engines():
        raise ValueError(f"no engine {name!r} in engines/ (have: {', '.join(available_engines())})")
    module_name = f"engines.{name}"
    if module_name in sys.modules:
        module = importlib.reload(sys.modules[module_name])
    else:
        module = importlib.import_module(module_name)

    engine_class = getattr(module, "Engine", None)
    if engine_class is None:
        raise TypeError(f"engines/{name}.py has no class called Engine")
    engine = engine_class()
    if not callable(getattr(engine, "choose_move", None)):
        raise TypeError(f"engines/{name}.py: Engine has no choose_move(board) method")
    if not hasattr(engine, "name"):
        engine.name = name
    return engine


def parse_colour(colour: str | int) -> int:
    """'white' / 'w' / Piece.WHITE -> Piece.WHITE, and likewise for black."""
    if colour in (Piece.WHITE, Piece.BLACK):
        return colour
    text = str(colour).strip().lower()
    if text in ("w", "white"):
        return Piece.WHITE
    if text in ("b", "black"):
        return Piece.BLACK
    raise ValueError(f"colour must be 'white' or 'black', not {colour!r}")


def colour_name(colour: int) -> str:
    return "White" if colour == Piece.WHITE else "Black"


# --- Players -----------------------------------------------------------------
class Players:
    """Who plays White and Black: None means a human, otherwise an engine object."""

    def __init__(self) -> None:
        self._engines: dict[int, object | None] = {Piece.WHITE: None, Piece.BLACK: None}
        # The engines/ file each engine came from ("stockfish"), None if not from a file
        self._sources: dict[int, str | None] = {Piece.WHITE: None, Piece.BLACK: None}

    def set(self, colour: str | int, engine: str | object | None) -> None:
        """Give a side to an engine (by file name or as an object), or None for a human.
        A name loads engines/<name>.py fresh; if that fails nothing changes."""
        source = None
        if isinstance(engine, str):
            source = engine.removesuffix(".py")
            engine = load_engine(source)
        colour = parse_colour(colour)
        if engine is not None:
            engine.colour = colour  # tell the engine which side it plays (Piece.WHITE/BLACK)
        self._engines[colour] = engine
        self._sources[colour] = source

    def source(self, colour: int) -> str | None:
        """File name (without .py) of the engine playing `colour`, if it came from engines/."""
        return self._sources[colour] if self._engines[colour] is not None else None

    def engine(self, colour: int):
        return self._engines[colour]

    def is_human(self, colour: int) -> bool:
        return self._engines[colour] is None

    def any_human(self) -> bool:
        return any(e is None for e in self._engines.values())

    def label(self, colour: int) -> str:
        engine = self._engines[colour]
        return "Human" if engine is None else str(engine.name)


# --- What an engine found ----------------------------------------------------
@dataclass
class SearchInfo:
    """What an engine found while choosing its move, shown in the window's
    analysis box. Optional: in choose_move, set a NEW one each time,

        self.info = SearchInfo(depth=3, nodes=1234, time=0.05, lines=[(0.5, [move, reply, ...]), ...])

    depth   how many plies ahead it searched
    nodes   how many positions it searched
    time    how long it took, in seconds
    lines   its best lines, best first (the window shows the first, on up to 2
            rows and no more than `depth` moves), each as
            (evaluation, moves). The evaluation is from White's point of view
            (positive = good for White, math.inf / -math.inf for a forced mate),
            or None if the engine has none. The moves start from the position
            choose_move was given, so the first one is a move it could play.
    """

    depth: int = 0
    nodes: int = 0
    time: float = 0.0
    lines: list[tuple[float | None, list[Move]]] = field(default_factory=list)


class Analysis(NamedTuple):
    """A SearchInfo with what it's about: the position searched and who searched it."""

    fen: str  # the position the engine was given (its lines start here)
    colour: int  # the side the engine was playing
    engine: str  # its name
    info: SearchInfo


class AnalysisHistory:
    """Each engine's SearchInfo for every position it searched, kept by position
    (board.hash) so the analysis box can show the search for the position being
    looked at, also while browsing back through the game.

        history.record(board, colour, engine_name, info)
        history.lookup(board)       # Analysis for the position on `board`, or None
    """

    def __init__(self) -> None:
        self._entries: dict[int, Analysis] = {}

    def record(self, board: Board, colour: int, engine: str, info) -> None:
        if info is not None:  # a copy, so the engine changing it later changes nothing here
            info = copy.copy(info)
            info.lines = list(getattr(info, "lines", []))
            self._entries[board.hash] = Analysis(board.to_fen(), colour, engine, info)

    def lookup(self, board: Board) -> Analysis | None:
        """The search of the position on `board` or, if no engine searched it
        (e.g. a human is to move, or the engine is still thinking), of the latest
        earlier position in this game that was searched."""
        for position in reversed(board.position_hashes):  # this position first
            if position in self._entries:
                return self._entries[position]
        return None


# --- Evaluations through the game --------------------------------------------
class EvalHistory:
    """Each side's engine evaluation (its `eval` attribute) for every position it
    has played a move from, kept so the window can show the evaluation of the
    position being looked at, also while browsing back through the game,
    without asking the engine again.

        history.record(board, colour, value)  # just before that engine's move is played
        history.lookup(board, colour)         # for the position on `board`, or None

    Values are stored by position (board.hash) in a dict per side, so looking one
    up is instant, and a position reached again keeps its evaluation.
    """

    def __init__(self) -> None:
        self._values: dict[int, dict[int, object]] = {Piece.WHITE: {}, Piece.BLACK: {}}

    def record(self, board: Board, colour: int, value) -> None:
        """Store `colour`'s evaluation of the position on `board` (None: nothing to store)."""
        if value is not None:
            self._values[colour][board.hash] = value

    def lookup(self, board: Board, colour: int):
        """`colour`'s evaluation of the position on `board`. If it has none for
        this position (e.g. it's the other side's turn), the latest one from an
        earlier position in this game; None if there is none at all."""
        values = self._values[colour]
        for position in reversed(board.position_hashes):  # this position first
            if position in values:
                return values[position]
        return None


# --- Running engines in the game ---------------------------------------------
class EngineRunner:
    """Runs engines in a background thread and hands their moves to the game loop.

    Call update() once per frame. When it's an engine's turn, it starts that
    engine thinking on a copy of the board, and returns its move once it's
    ready (and ENGINE_MIN_MOVE_TIME has passed). If the position changes while
    an engine is thinking (undo, a FEN loaded from the console ...), the stale
    answer is thrown away and the engine is asked again.

    Given an EvalHistory and an AnalysisHistory, it stores each engine's `eval`
    and `info` for the position as soon as the engine has finished thinking
    about it.
    """

    def __init__(self, evals: EvalHistory | None = None,
                 analysis: AnalysisHistory | None = None) -> None:
        self.evals = evals
        self.analysis = analysis
        self._job_key = None  # the position the current job is for
        self._job_started = 0.0
        # (key, move or None, error text or None, the engine's eval and info afterwards)
        self._result: tuple | None = None
        self._recorded = None  # the job whose eval and info have been stored
        self._lock = threading.Lock()

    def update(self, board: Board, players: Players) -> Move | None:
        colour = board.side_to_move
        engine = players.engine(colour)
        # Engines wait while an earlier position is shown in the move list
        if engine is None or board.browsing or board.is_game_over():
            self._job_key = None
            return None

        key = (board.to_fen(), len(board.move_history), id(engine))
        if key != self._job_key:
            self._start(board.copy(), engine, key)
            return None

        with self._lock:
            result = self._result
        if result is None or result[0] != key:
            return None  # still thinking
        _, move, error, evaluation, info = result
        if error is None and self._recorded != key:  # shown from now on
            self._recorded = key
            if self.evals is not None:
                self.evals.record(board, colour, evaluation)
            if self.analysis is not None:
                self.analysis.record(board, colour, str(engine.name), info)
        if time.monotonic() - self._job_started < ENGINE_MIN_MOVE_TIME:
            return None  # ready, but let the position be seen first

        self._job_key = None
        if error is None and move not in board.legal_moves():
            error = f"returned {move!r}, which is not a legal move here ({board.to_fen()})"
        if error is not None:
            print(f"\n[{engine.name} ({colour_name(colour)})] {error}")
            print(f"{colour_name(colour)} is now played by a human.")
            players.set(colour, None)
            return None
        return move

    def _start(self, board: Board, engine, key) -> None:
        with self._lock:
            self._job_key = key
            self._result = None
        self._recorded = None
        self._job_started = time.monotonic()

        def think() -> None:
            try:
                move = engine.choose_move(board)
                outcome = (key, move, None, getattr(engine, "eval", None),
                           getattr(engine, "info", None))
            except Exception:
                outcome = (key, None, "raised an error:\n" + traceback.format_exc(), None, None)
            with self._lock:
                if self._job_key == key:  # ignore answers for positions we've left
                    self._result = outcome

        threading.Thread(target=think, daemon=True, name=f"engine {engine.name}").start()


def take_back(board: Board, players: Players) -> None:
    """Undo the last move; when playing an engine, keep undoing until it's a
    human's turn again (otherwise the engine would just reply instantly)."""
    board.unmake_move()
    if players.any_human():
        while board.move_history and not players.is_human(board.side_to_move):
            board.unmake_move()


# --- Games without the window ------------------------------------------------
RESULTS = {"1-0": "White wins", "0-1": "Black wins", "1/2-1/2": "Draw"}


def play_game(white, black, fen: str = STARTING_FEN, max_moves: int | None = None) -> tuple[str, Board]:
    """Play one game between two engine objects without the window.

    Returns (result, board): result is "1-0", "0-1" or "1/2-1/2", and the board
    holds the final position and move_history. `max_moves` (full moves) adjudicates
    a draw if reached. An illegal move or error loses the game for that engine.
    """
    board = Board.from_fen(fen)
    engines = {Piece.WHITE: white, Piece.BLACK: black}
    for colour, engine in engines.items():
        engine.colour = colour  # as Players.set does in the window
    while not board.is_game_over():
        if max_moves is not None and board.fullmove_number > max_moves:
            return "1/2-1/2", board
        mover = board.side_to_move
        loss = "0-1" if mover == Piece.WHITE else "1-0"
        try:
            move = engines[mover].choose_move(board.copy())
        except Exception:
            print(f"[{engines[mover].name}] raised an error (loses the game):")
            traceback.print_exc()
            return loss, board
        if move not in board.legal_moves():
            print(f"[{engines[mover].name}] illegal move {move!r} in {board.to_fen()} (loses the game)")
            return loss, board
        board.make_move(move)

    if board.status() == "checkmate":
        return ("0-1" if board.side_to_move == Piece.WHITE else "1-0"), board
    return "1/2-1/2", board


def match(engine_a: str, engine_b: str, games: int = 10, fen: str = STARTING_FEN,
          max_moves: int | None = None, verbose: bool = True) -> dict[str, float]:
    """Play `games` games between two engines (by name), alternating colours.

    Returns each engine's score (win = 1, draw = 0.5). Engines are loaded fresh,
    so the latest version of each file is used.
    """
    a, b = load_engine(engine_a), load_engine(engine_b)
    label_a, label_b = f"{a.name} ({engine_a})", f"{b.name} ({engine_b})"
    if label_a == label_b:
        label_a, label_b = label_a + " #1", label_b + " #2"
    score = {label_a: 0.0, label_b: 0.0}
    endings: dict[str, int] = {}
    start = time.monotonic()

    for game in range(1, games + 1):
        a_is_white = game % 2 == 1
        white, black = (a, b) if a_is_white else (b, a)
        result, board = play_game(white, black, fen, max_moves)
        white_label, black_label = (label_a, label_b) if a_is_white else (label_b, label_a)
        if result == "1-0":
            score[white_label] += 1
        elif result == "0-1":
            score[black_label] += 1
        else:
            score[white_label] += 0.5
            score[black_label] += 0.5
        ending = board.status() if board.is_game_over() else "move limit / forfeit"
        endings[ending] = endings.get(ending, 0) + 1
        if verbose:
            print(f"game {game:>3}: {white_label} vs {black_label}: {result:<8}"
                  f"{ending}, {len(board.move_history)} plies")

    if verbose:
        print(f"\n{games} games in {time.monotonic() - start:.1f}s")
        for label, points in score.items():
            print(f"  {label}: {points:g} / {games}")
        print("  endings:", ", ".join(f"{k} {v}" for k, v in sorted(endings.items())))
    return score
