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
import math
import random
import time

# Project imports. Engines are run with the project folder on the import path,
# so board.py and piece.py can be imported directly by name.
from board import Board
from piece import Move, Piece
from players import SearchInfo  # what the window's analysis box shows

PIECE_VALUES = {
    Piece.PAWN: 100,
    Piece.KNIGHT: 300,
    Piece.BISHOP: 300,
    Piece.ROOK: 500,
    Piece.QUEEN: 900
}

def count_material(board: Board, colour: int) -> float:

    material = 0
    num = 0
    pieces = board.pieces

    for piece_name, value in PIECE_VALUES.items():
        num_pieces = len(pieces[colour | piece_name])
        material += num_pieces * value
        num += num_pieces

    return num, round(material/100, 3)

def evaluation(board: Board) -> int:
    """Score the position on `board` from the point of view of the side to
    move: positive = good for board.side_to_move, negative = good for the
    opponent. (So count_material should return the side to move's material
    minus the opponent's.)"""

    us = board.side_to_move
    them = Piece.opponent(us)

    my_num, my_material = count_material(board, us)
    their_num, their_material = count_material(board, them)

    material_eval = my_material - their_material
    material_num = my_num + their_num

    # Endgame measures
    endgame_bonus = 0 
    endgame_weight = max(0.0, 1-material_num/10)
    # Are we losing endgame
    if their_num > my_num + 2:
        endgame_weight = 0.0

    # Push their king to the side of the board
    their_king = next(iter(board.pieces[them | Piece.KING]))
    their_king_file, their_king_rank = their_king % 8, their_king // 8

    their_king_dist_from_center_file = max(3-their_king_file, their_king_file-4)
    their_king_dist_from_center_rank = max(3-their_king_rank, their_king_rank-4)
    their_king_dist_from_center = their_king_dist_from_center_file + their_king_dist_from_center_rank
    endgame_bonus += their_king_dist_from_center

    # Get our king close to help checkmate
    my_king = next(iter(board.pieces[us| Piece.KING]))
    my_king_file, my_king_rank = my_king % 8, my_king // 8

    dist_between_kings_file = abs(my_king_file - their_king_file)
    dist_between_kings_rank = abs(my_king_rank - their_king_rank)
    dist_between_kings = dist_between_kings_file + dist_between_kings_rank

    endgame_bonus += 14-dist_between_kings

    eval = material_eval + (10*endgame_weight*endgame_bonus)

    return eval

def is_capture(board: Board, move: Move) -> bool:
    """Does `move` capture a piece (including en passant)? Promotions are not
    counted here: check move.is_promotion for those."""
    return board.squares[move.target] != 0 or move.flag == Move.EN_PASSANT


def capture_order(board: Board, move: Move) -> tuple[int, int]:
    """Sort key to try captures in a good order: the most valuable piece
    captured first, and of those, the least valuable capturing piece first
    (so-called MVV-LVA). Good captures first make alpha-beta prune more."""

    captured = board.squares[move.target]
    victim = PIECE_VALUES.get(Piece.piece_type(captured), 0)
    if move.flag == Move.EN_PASSANT:
        victim = PIECE_VALUES[Piece.PAWN]
    if move.is_promotion:
        victim += PIECE_VALUES[Piece.QUEEN]
    attacker = PIECE_VALUES.get(Piece.piece_type(board.squares[move.start]), 0)  # king: 0
    return victim, -attacker


def order_moves(board: Board, moves) -> list[Move]:
    """Captures first (best first, see capture_order), then promotions, then
    the rest in their original order. One pass: each move is checked once and
    goes into exactly one group, so nothing is searched twice."""
    captures, promotions, rest = [], [], []
    for m in moves:
        if is_capture(board, m):
            captures.append(m)
        elif m.is_promotion:
            promotions.append(m)
        else:
            rest.append(m)

    captures.sort(key=lambda m: capture_order(board, m), reverse=True)

    return captures + promotions + rest


def quiescence(board: Board, alpha: float, beta: float, info: SearchInfo | None = None):
    """Search captures and promotions only, until the position is quiet, then
    evaluate.

    search() calls this instead of evaluation() when its depth runs out. Without
    it, a capture on the last move searched counts as won material even if it
    can be taken straight back, because the recapture is past the "horizon"
    (e.g. 6. Ng5 ... 7. Nxh7 looked like +1 because ...Nxh7 was never seen).

    The side to move may also "stand pat": not capture at all and keep the
    evaluation as it is, so it's never forced into a bad capture. Same point of
    view and alpha-beta rules as search().
    """
    moves = board.legal_moves()
    if len(moves) == 0:
        # Checkmate or stalemate, as in search()
        return -math.inf if board.in_check() else 0

    stand_pat = evaluation(board)
    if stand_pat >= beta:
        return beta  # already too good: the opponent won't allow this position
    alpha = max(alpha, stand_pat)

    # Captures and promotions: the moves that change the material. A pawn
    # queening just past the horizon would otherwise go unseen. capture_order
    # counts a promotion as winning a queen, so promotions sort near the top.
    captures = sorted((m for m in moves if is_capture(board, m) or m.is_promotion),
                      key=lambda m: capture_order(board, m), reverse=True)

    for move in captures:
        if info is not None:
            info.nodes += 1
        board.make_move(move, _record=False)
        score = -quiescence(board, -beta, -alpha, info)
        board.unmake_move()

        if score >= beta:
            return beta
        alpha = max(alpha, score)

    return alpha


def search(board: Board, depth: int, alpha: int, beta: int,
           line: list | None = None, info: SearchInfo | None = None):
    # Alpha-beta pruning
    # Optional extras for the window's analysis box:
    #   line  if given, filled with the best line of moves found from here
    #   info  if given, info.nodes counts every position searched

    if info is not None:
        info.nodes += 1

    # (Done before the depth check, so a mate is also seen at depth 0.)
    moves = board.legal_moves()
    if len(moves) == 0:
        if board.in_check():
            # The side to move has been checkmated.
            return -math.inf
        # No moves but not in check: stalemate, which is a draw.
        return 0

    if depth==0:
        # Not evaluation(board) straight away: first follow the captures, so a
        # capture just before the horizon can't hide its recapture.
        return quiescence(board, alpha, beta, info)

    # Captures first: good moves early make alpha-beta prune much more
    for move in order_moves(board, moves):
        # The best line after this move, if we're collecting lines
        reply_line = [] if line is not None else None

        board.make_move(move)
        # Negative because a position that is good for opponent is bad for us
        score = -search(board, depth=depth-1, alpha=-beta, beta=-alpha,
                        line=reply_line, info=info)
        
        board.unmake_move()

        if score >= beta:
            # Move too good, opponent will avoid this position
            return beta # Snip that branch

        if score > alpha:
            alpha = score
            if line is not None:
                # The best line from here: this move, then the best line after it
                line[:] = [move] + reply_line

    return alpha


class Engine:
    """Plays a random legal move every turn.

    Every engine has the same shape: a `name`, and a `choose_move` method.
    The rest (helper methods, settings, state kept between moves) is up to you.
    """

    # Shown in the window next to the side the engine plays, and in match results.
    name = "Engine One"

    # The side this engine plays: Piece.WHITE or Piece.BLACK. The game sets it
    # when the engine is given a side (menu, --white/--black, play(), match()).
    colour: int | None = None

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
        best. This one searches `depth` plies ahead with alpha-beta and plays
        the best move (a random one of the best, if several score the same).
        """
        # Every legal move for the side to move. There is always at least one,
        # because choose_move is never called once the game is over.
        # Shuffled so that moves with equal scores are chosen at random.

        moves = list(board.legal_moves())
        self.rng.shuffle(moves)
        # Captures first, for faster pruning (the sort keeps the shuffled order
        # among the rest, so equal moves are still picked at random)
        moves = order_moves(board, moves)

        depth = 4  # plies to look ahead, counting our own move
        start = time.perf_counter()
        info = SearchInfo(depth=depth, nodes=1)  # 1: this position
        # Fallback: if every move loses (all score -inf), still play something
        best_move = self.rng.choice(moves)

        best_line = [best_move]  # the best move, then the best replies found

        # The first ply of the search, done here so we know WHICH move was best:
        # search() itself only returns scores.
        alpha, beta = -math.inf, math.inf
        for move in moves:
            line = []  # search() fills this with the best line after the move
            board.make_move(move, _record=False)
            # The opponent replies: one ply less to go, and their score is minus ours
            score = -search(board, depth=depth - 1, alpha=-beta, beta=-alpha,
                            line=line, info=info)
            board.unmake_move()

            if score > alpha:  # better than every move tried so far
                alpha = score
                best_move = move
                best_line = [move] + line

        # Our own point of view - what we chose the move with
        self.score = alpha
        # White's POV - the window stores and shows this for the position
        self.eval = self.score if self.colour == Piece.WHITE else -self.score

        # For the analysis box: how the search went, and the best line
        info.time = time.perf_counter() - start
        info.lines = [(self.eval, best_line)]
        self.info = info

        return best_move
