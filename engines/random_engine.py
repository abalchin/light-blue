"""Random engine: plays a uniformly random legal move.

This is the first engine, and also the template for new ones. To make a new
engine, copy this file within engines/ (e.g. engines/my_engine.py), change
`name`, and rewrite `choose_move`. Nothing else in the project needs to change:
the game finds every .py file in engines/ automatically.

-------------------------------------------------------------------------------
THE ENGINE CONTRACT
-------------------------------------------------------------------------------
An engine file must define a class called `Engine` with:

    name: str                         shown in the window and in match results
    choose_move(board) -> Move        given the position, return the move to play

That's all. The class is created with no arguments: Engine().

Optional extras:

    colour                            set BY THE GAME to Piece.WHITE or Piece.BLACK,
                                      the side this engine plays
    eval                              set it yourself in choose_move (a number or
                                      text) and the window shows it beside the
                                      engine's player menu, e.g. "Eval  +1.00"
    info                              set it yourself in choose_move to a NEW
                                      players.SearchInfo each time, and the
                                      window's analysis box (above the move list)
                                      shows it:

        from players import SearchInfo
        self.info = SearchInfo(
            depth=3,          # plies searched ahead
            nodes=12345,      # positions searched
            time=0.25,        # seconds taken
            lines=[           # the best line (the window shows the first one)
                (0.5, [move, reply, ...]),   # (evaluation, moves); evaluation from
            ],                               # White's point of view, or None
        )

    The line starts from the position choose_move was given. The window shows it
    in SAN ("12. Nf3 Nc6 13. Bb5") on up to 2 rows of text, no longer than
    `depth` moves, and stops it early at any move that isn't legal. The box only
    appears when an engine plays, and can be hidden with its button. This engine
    shows the minimum: the move it picked, with no evaluation.
    engines/engine_zero.py shows a search's best line (its search() collects it).

`choose_move` is only called when it is this engine's turn and the game is not
over, so there is always at least one legal move. The move you return must be
one of board.legal_moves(): anything else is rejected, the error is printed in
the terminal, and that side goes back to being played by a human.

-------------------------------------------------------------------------------
WHAT YOU CAN DO WITH THE BOARD
-------------------------------------------------------------------------------
`board` is a private COPY of the game, so you're free to play moves on it and
take them back while searching. The real game is never affected.

    board.legal_moves()       list[Move] for the side to move (cached per position)
    board.side_to_move        Piece.WHITE or Piece.BLACK: the side you're playing
    board.make_move(move)     play a move on the copy...
    board.unmake_move()       ...and take it back again (always pair these up)
    board.in_check()          is the side to move in check?
    board.status()            'playing', 'checkmate', 'stalemate', 'fifty-move rule',
                              'threefold repetition', 'insufficient material'
    board.squares             list of 64 ints; index 0 = a1, 63 = h8
    board[square]             same, by index (28) or name ("e4")
    board.move_history        moves played so far in the game, oldest first
    board.to_fen()            the position as a FEN string
    board.pieces[piece]       set of squares holding that piece, e.g.
                              board.pieces[Piece.WHITE | Piece.KNIGHT] -> {1, 6}
                              (read only: make_move keeps it up to date)
    board.hash                64-bit number identifying the position (Zobrist);
                              equal positions have equal hashes. Handy as a
                              key for remembering positions you've searched.

From piece.py, for evaluation:

    attacked_squares(board, colour)   bitmask of squares colour attacks;
                                      square n is attacked if mask >> n & 1

Pieces are ints (see piece.py):

    Piece.piece_type(p)       Piece.KING, PAWN, KNIGHT, BISHOP, ROOK, QUEEN (or NONE)
    Piece.colour(p)           Piece.WHITE or Piece.BLACK
    Piece.is_colour(p, c)     True if piece p is colour c

A Move is a small tuple (see piece.py):

    move.start, move.target   square indices
    move.flag                 Move.NORMAL, CASTLE, EN_PASSANT, DOUBLE_PAWN_PUSH,
                              PROMOTE_QUEEN / _ROOK / _BISHOP / _KNIGHT
    move.is_promotion         True for promotions
    move.uci()                text form, e.g. "e2e4", "e7e8q"

-------------------------------------------------------------------------------
TRYING AN ENGINE
-------------------------------------------------------------------------------
In the window, click the player menu beside the board ("Black   Human") and
pick your engine: every .py file in engines/ is listed. Choosing it loads the
file fresh, so after editing your engine just pick it again.

From the terminal, choose who plays each side when the game starts:

    python main.py --black random_engine        you play White against it
    python main.py --white random_engine --black random_engine   watch it play itself

Or switch at any time from the console (>>>) while the game is running:

    engines()                         list the engines in engines/
    play("random_engine", "black")    let an engine play Black
    human("black")                    take Black back yourself
    match("random_engine", "random_engine", games=20)
                                      play games without the window, print results

play() re-reads the engine's file each time, so you can edit your engine and
try the new version without restarting the game.

-------------------------------------------------------------------------------
DEBUGGING
-------------------------------------------------------------------------------
- print() output appears in the terminal.
- A breakpoint() inside choose_move stops in pdb at the console, with the
  engine's board and variables available (p board.to_fen(), l, n, c ...).
- If choose_move raises an error, the traceback is printed in the terminal and
  the game hands that side back to a human instead of crashing.
- choose_move runs in a background thread, so the window stays responsive
  while the engine thinks, however long it takes.
"""

# Standard library imports go first, as usual.
import random
import time

# Project imports. Engines are run with the project folder on the import path,
# so board.py and piece.py can be imported directly by name.
from board import Board
from piece import Move
from players import SearchInfo  # optional: for the window's analysis box


class Engine:
    """Plays a random legal move every turn.

    Every engine has the same shape: a `name`, and a `choose_move` method.
    The rest (helper methods, settings, state kept between moves) is up to you.
    """

    # Shown in the window next to the side the engine plays, and in match results.
    name = "Random"

    def __init__(self, seed: int | None = None) -> None:
        # Set up anything the engine needs once, before the game starts:
        # settings, lookup tables, opening books, and so on.
        #
        # Engines are created as Engine() with no arguments, so any arguments
        # must have defaults. This one takes an optional seed: Engine(seed=1)
        # plays the same "random" game every time, handy for reproducing bugs.
        #
        # Use a private random generator instead of the global `random`
        # functions, so this engine's randomness isn't affected by (and doesn't
        # affect) any other code.
        self.rng = random.Random(seed)

    def choose_move(self, board: Board) -> Move:
        """Return the move to play in this position.

        This is where all of an engine's thinking goes. A stronger engine would
        look at each move, perhaps play it on the board (board.make_move),
        evaluate the result, take it back (board.unmake_move) and pick the
        best. This one just picks any legal move at random.
        """
        start = time.perf_counter()

        # Every legal move for the side to move. There is always at least one,
        # because choose_move is never called once the game is over.
        moves = board.legal_moves()

        # Pick one, each equally likely.
        move = self.rng.choice(moves)

        # Optional: tell the window what the engine did, for its analysis box.
        # No search here: one position looked at, and one "line" (the move
        # picked) with no evaluation.
        self.info = SearchInfo(depth=0, nodes=1, time=time.perf_counter() - start,
                               lines=[(None, [move])])

        # The game checks it is legal, waits a moment so you can see it, and
        # plays it on the real board.
        return move
