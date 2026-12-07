"""Pieces and the rules for moving them.

Piece encoding
--------------
A piece is a single int that combines a type (low 3 bits) and a colour (bits 3-4):

    type   : None=0, King=1, Pawn=2, Knight=3, Bishop=4, Rook=5, Queen=6   -> 0b00111
    colour : White=8, Black=16                                             -> 0b11000

e.g. a white bishop is  WHITE | BISHOP = 8 | 4  = 12 = 0b01100
     a black queen is   BLACK | QUEEN  = 16 | 6 = 22 = 0b10110

Legal moves
-----------
Usually reached through the board, which caches them until the position changes:

    board.legal_moves()          # list[Move] for the side to move
    board.moves_from("e2")       # just the moves of the piece on e2
    [m.uci() for m in board.moves_from("g1")]    # ['g1f3', 'g1h3']

The functions in this file do the work, built for speed (engines and perft
look at millions of positions):

1. Lookup tables are computed once, when this module is imported: where a
   knight, king or pawn can go from every square, the rays a slider walks
   along, bitmasks of those squares, and every possible Move object (so
   generating moves creates no new objects).
2. generate_legal_moves() finds, once per position, the squares the opponent
   attacks, any pieces giving check and any of our pieces that are pinned.
   It then generates each piece's moves (from the board's piece lists, not by
   scanning all 64 squares) with those restrictions applied. Every move it
   produces is legal; nothing is played and taken back (except en passant).
3. generate_pseudo_legal_moves() / _generate_legal_moves_slow() are the simple
   "generate everything, play it, drop moves that leave the king in check"
   method: the fallback for set-ups without exactly one king, and the
   reference the fast generator is tested against.

Castling, en passant and promotion are all handled. Castling also checks that
the king isn't in check and doesn't pass through or land on an attacked square.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from board import Board


class Piece:
    # Piece types
    NONE = 0
    KING = 1
    PAWN = 2
    KNIGHT = 3
    BISHOP = 4
    ROOK = 5
    QUEEN = 6

    # Colours
    WHITE = 8
    BLACK = 16

    # Bit masks for pulling a piece apart
    TYPE_MASK = 0b00111
    COLOUR_MASK = 0b11000

    @staticmethod
    def make(colour: int, piece_type: int) -> int:
        """Combine a colour and a type into one piece value."""
        return colour | piece_type

    @staticmethod
    def piece_type(piece: int) -> int:
        return piece & Piece.TYPE_MASK

    @staticmethod
    def colour(piece: int) -> int:
        return piece & Piece.COLOUR_MASK

    @staticmethod
    def is_colour(piece: int, colour: int) -> bool:
        return Piece.colour(piece) == colour

    @staticmethod
    def opponent(colour: int) -> int:
        """Piece.WHITE -> Piece.BLACK and vice versa."""
        return Piece.BLACK if colour == Piece.WHITE else Piece.WHITE

    # Standard letters (as used in FEN): uppercase = White, lowercase = Black
    _TYPE_TO_LETTER = {KING: "k", PAWN: "p", KNIGHT: "n", BISHOP: "b", ROOK: "r", QUEEN: "q"}
    _LETTER_TO_TYPE = {v: k for k, v in _TYPE_TO_LETTER.items()}

    @staticmethod
    def from_symbol(symbol: str) -> int:
        """'Q' -> white queen, 'n' -> black knight."""
        if len(symbol) != 1 or symbol.lower() not in Piece._LETTER_TO_TYPE:
            raise ValueError(f"not a piece letter: {symbol!r} (use one of KQRBNP / kqrbnp)")
        colour = Piece.WHITE if symbol.isupper() else Piece.BLACK
        return colour | Piece._LETTER_TO_TYPE[symbol.lower()]

    @staticmethod
    def symbol(piece: int) -> str:
        """White queen -> 'Q', black knight -> 'n', empty -> '.'."""
        if piece == Piece.NONE:
            return "."
        letter = Piece._TYPE_TO_LETTER[Piece.piece_type(piece)]
        return letter.upper() if Piece.is_colour(piece, Piece.WHITE) else letter

    @staticmethod
    def name(piece: int) -> str:
        """Human-readable name, e.g. 'White Bishop'. Useful for debugging."""
        if piece == Piece.NONE:
            return "Empty"
        colour = {Piece.WHITE: "White", Piece.BLACK: "Black"}[Piece.colour(piece)]
        kind = {
            Piece.KING: "King",
            Piece.PAWN: "Pawn",
            Piece.KNIGHT: "Knight",
            Piece.BISHOP: "Bishop",
            Piece.ROOK: "Rook",
            Piece.QUEEN: "Queen",
        }[Piece.piece_type(piece)]
        return f"{colour} {kind}"


# --- Moves -------------------------------------------------------------------
class Move(NamedTuple):
    """One move. `flag` marks the special kinds of move."""

    start: int  # square index the piece moves from
    target: int  # square index it moves to
    flag: int = 0

    # Flags
    NORMAL = 0
    DOUBLE_PAWN_PUSH = 1  # pawn moves two squares (creates an en passant square)
    EN_PASSANT = 2  # pawn captures en passant (the captured pawn isn't on `target`)
    CASTLE = 3  # king move of a castle; the rook moves too
    PROMOTE_QUEEN = 4
    PROMOTE_ROOK = 5
    PROMOTE_BISHOP = 6
    PROMOTE_KNIGHT = 7

    @property
    def is_promotion(self) -> bool:
        return self.flag >= Move.PROMOTE_QUEEN

    @property
    def promotion_type(self) -> int:
        """Piece type promoted to (Piece.QUEEN ...), or Piece.NONE."""
        return _PROMOTION_TYPES.get(self.flag, Piece.NONE)

    def uci(self) -> str:
        """Move in UCI notation: 'e2e4', 'e7e8q' (promotion)."""
        text = _square_name(self.start) + _square_name(self.target)
        if self.is_promotion:
            text += Piece.symbol(Piece.BLACK | self.promotion_type)  # lowercase letter
        return text

    def __repr__(self) -> str:
        return f"Move({self.uci()})"


def _square_name(square: int) -> str:
    return "abcdefgh"[square % 8] + "12345678"[square // 8]


_PROMOTION_TYPES = {
    Move.PROMOTE_QUEEN: Piece.QUEEN,
    Move.PROMOTE_ROOK: Piece.ROOK,
    Move.PROMOTE_BISHOP: Piece.BISHOP,
    Move.PROMOTE_KNIGHT: Piece.KNIGHT,
}
PROMOTION_FLAGS = tuple(_PROMOTION_TYPES)  # queen, rook, bishop, knight


# --- Precomputed tables (built once at import) -------------------------------
# Everything that depends only on a square is worked out here once, so move
# generation is mostly table lookups.
#
# Bitmasks: a set of squares can be stored in one Python int, bit n standing
# for square n (BIT[n] == 1 << n). Combining sets is then a single | or &, e.g.
# "is square t attacked?" is `attacked & BIT[t]`.

# Square offsets for the 8 directions. Index 0-3 are rook-like, 4-7 bishop-like.
#                N   S   W   E   NW  SE  NE  SW
DIRECTIONS = (8, -8, -1, 1, 7, -7, 9, -9)
ROOK_DIRECTIONS = range(0, 4)
BISHOP_DIRECTIONS = range(4, 8)
QUEEN_DIRECTIONS = range(0, 8)

BIT = tuple(1 << square for square in range(64))
ALL_SQUARES = (1 << 64) - 1


def _mask(squares) -> int:
    mask = 0
    for square in squares:
        mask |= 1 << square
    return mask


def _build_tables():
    edge_distance = []  # edge_distance[square][direction] = squares until the edge
    knight_targets = []  # knight_targets[square] = squares a knight can jump to
    king_targets = []  # king_targets[square] = squares a king can step to
    rays = []  # rays[square][direction] = squares in that direction, nearest first
    jumps = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
    for square in range(64):
        file, rank = square % 8, square // 8
        north, south, west, east = 7 - rank, rank, file, 7 - file
        distances = (
            north, south, west, east,
            min(north, west), min(south, east), min(north, east), min(south, west),
        )
        edge_distance.append(distances)
        rays.append(tuple(
            tuple(square + DIRECTIONS[d] * i for i in range(1, distances[d] + 1))
            for d in QUEEN_DIRECTIONS
        ))
        knight_targets.append(tuple(
            (rank + dr) * 8 + file + df
            for df, dr in jumps
            if 0 <= file + df < 8 and 0 <= rank + dr < 8
        ))
        king_targets.append(tuple(
            (rank + dr) * 8 + file + df
            for df in (-1, 0, 1) for dr in (-1, 0, 1)
            if (df or dr) and 0 <= file + df < 8 and 0 <= rank + dr < 8
        ))
    return tuple(edge_distance), tuple(knight_targets), tuple(king_targets), tuple(rays)


EDGE_DISTANCE, KNIGHT_TARGETS, KING_TARGETS, RAYS = _build_tables()
KNIGHT_MASK = tuple(_mask(t) for t in KNIGHT_TARGETS)
KING_MASK = tuple(_mask(t) for t in KING_TARGETS)

# Sliding rays per square, leaving out empty ones (rays off the board edge)
ROOK_RAYS = tuple(tuple(r for r in RAYS[s][:4] if r) for s in range(64))
BISHOP_RAYS = tuple(tuple(r for r in RAYS[s][4:] if r) for s in range(64))
QUEEN_RAYS = tuple(ROOK_RAYS[s] + BISHOP_RAYS[s] for s in range(64))

# The same rays as (square, mask of the ray up to and including that square)
# pairs, for building attack maps and pin lines with one | per ray.
def _with_prefix(ray):
    pairs, mask = [], 0
    for square in ray:
        mask |= 1 << square
        pairs.append((square, mask))
    return tuple(pairs)


ROOK_RAYS_MASKED = tuple(tuple(_with_prefix(r) for r in ROOK_RAYS[s]) for s in range(64))
BISHOP_RAYS_MASKED = tuple(tuple(_with_prefix(r) for r in BISHOP_RAYS[s]) for s in range(64))
ROOK_RAY_MASK = tuple(_mask(sq for r in ROOK_RAYS[s] for sq in r) for s in range(64))
BISHOP_RAY_MASK = tuple(_mask(sq for r in BISHOP_RAYS[s] for sq in r) for s in range(64))

# PAWN_CAPTURES[colour][square]: squares a pawn of that colour on `square` attacks.
# Indexed by the colour value itself (Piece.WHITE = 8, Piece.BLACK = 16).
PAWN_CAPTURES = [()] * 17
PAWN_ATTACK_MASK = [()] * 17
for _colour, _forward in ((Piece.WHITE, 1), (Piece.BLACK, -1)):
    PAWN_CAPTURES[_colour] = tuple(
        tuple((s // 8 + _forward) * 8 + s % 8 + df for df in (-1, 1)
              if 0 <= s % 8 + df < 8 and 0 <= s // 8 + _forward < 8)
        for s in range(64)
    )
    PAWN_ATTACK_MASK[_colour] = tuple(_mask(t) for t in PAWN_CAPTURES[_colour])
PROMOTION_RANK_MASK = [0] * 17
PROMOTION_RANK_MASK[Piece.WHITE] = _mask(range(56, 64))
PROMOTION_RANK_MASK[Piece.BLACK] = _mask(range(0, 8))

# Castling: right letter -> (king from, king to, rook from, rook to,
#                            squares that must be empty, squares the king crosses)
CASTLING = {
    "K": (4, 6, 7, 5, (5, 6), (5, 6)),
    "Q": (4, 2, 0, 3, (1, 2, 3), (3, 2)),
    "k": (60, 62, 63, 61, (61, 62), (61, 62)),
    "q": (60, 58, 56, 59, (57, 58, 59), (59, 58)),
}
# A move from or to one of these squares removes these castling rights
CASTLING_RIGHTS_LOST = {4: "KQ", 7: "K", 0: "Q", 60: "kq", 63: "k", 56: "q"}
# The same as a 64-entry tuple (faster than a dict lookup in make_move)
RIGHTS_LOST = tuple(CASTLING_RIGHTS_LOST.get(s, "") for s in range(64))
# King's target square of a castle -> (rook from, rook to)
CASTLE_ROOK = {king_to: (rook_from, rook_to)
               for _, king_to, rook_from, rook_to, _, _ in CASTLING.values()}


# --- Interned moves ----------------------------------------------------------
# Every move that can ever occur is created once here and reused, instead of
# building a new Move tuple each time a position's moves are generated.
# (They are ordinary Move objects: equal to Move(start, target, flag).)
NORMAL_MOVES = tuple(tuple(Move(s, t) for t in range(64)) for s in range(64))
DOUBLE_PUSHES = {s: Move(s, s + step, Move.DOUBLE_PAWN_PUSH)
                 for step, squares in ((16, range(8, 16)), (-16, range(48, 56))) for s in squares}
EN_PASSANT_MOVES = {(s, t): Move(s, t, Move.EN_PASSANT)
                    for s in range(24, 40) for t in PAWN_CAPTURES[Piece.WHITE if s >= 32 else Piece.BLACK][s]}
CASTLE_MOVES = {right: Move(kf, kt, Move.CASTLE) for right, (kf, kt, *_) in CASTLING.items()}
_CASTLE_EMPTY = {right: c[4] for right, c in CASTLING.items()}
_CASTLE_PATH_MASK = {right: _mask(c[5]) for right, c in CASTLING.items()}
PROMOTIONS = {}  # (start, target) -> the 4 promotion moves (queen, rook, bishop, knight)
for _colour, _step, _from in ((Piece.WHITE, 8, range(48, 56)), (Piece.BLACK, -8, range(8, 16))):
    for _s in _from:
        for _t in (_s + _step,) + PAWN_CAPTURES[_colour][_s]:
            PROMOTIONS[(_s, _t)] = tuple(Move(_s, _t, f) for f in PROMOTION_FLAGS)


# --- Attacks -----------------------------------------------------------------
def is_square_attacked(squares: list[int], square: int, by_colour: int) -> bool:
    """True if any piece of `by_colour` attacks `square`."""
    knight = by_colour | Piece.KNIGHT
    for s in KNIGHT_TARGETS[square]:
        if squares[s] == knight:
            return True

    king = by_colour | Piece.KING
    for s in KING_TARGETS[square]:
        if squares[s] == king:
            return True

    # Pawns: a pawn of by_colour attacks `square` from the squares that a pawn
    # of the *other* colour on `square` would attack
    pawn = by_colour | Piece.PAWN
    for s in PAWN_CAPTURES[by_colour ^ Piece.COLOUR_MASK][square]:
        if squares[s] == pawn:
            return True

    # Sliding pieces: walk each ray until something blocks it
    queen = by_colour | Piece.QUEEN
    for slider, rays in ((by_colour | Piece.ROOK, ROOK_RAYS[square]),
                         (by_colour | Piece.BISHOP, BISHOP_RAYS[square])):
        for ray in rays:
            for s in ray:
                piece = squares[s]
                if piece:
                    if piece == slider or piece == queen:
                        return True
                    break
    return False


def attacked_squares(board: Board, colour: int, ignore: int | None = None) -> int:
    """Bitmask of every square `colour`'s pieces attack (see / defend).

    Uses the board's piece lists, so only squares with pieces are visited.
    `ignore` is a square treated as empty: move generation passes the defending
    king's square, so the king can't "hide" from a slider by stepping back
    along the line it's attacked on. Square n is attacked if mask & BIT[n].
    Also handy for engines (mobility, king safety, ...).
    """
    pieces = board.pieces
    squares = board.squares
    attacked = 0
    pawn_mask = PAWN_ATTACK_MASK[colour]
    for s in pieces[colour | Piece.PAWN]:
        attacked |= pawn_mask[s]
    for s in pieces[colour | Piece.KNIGHT]:
        attacked |= KNIGHT_MASK[s]
    for s in pieces[colour | Piece.KING]:
        attacked |= KING_MASK[s]

    queens = pieces[colour | Piece.QUEEN]
    straight = pieces[colour | Piece.ROOK] | queens if queens else pieces[colour | Piece.ROOK]
    diagonal = pieces[colour | Piece.BISHOP] | queens if queens else pieces[colour | Piece.BISHOP]
    if straight or diagonal:
        # `ignore` (-1 for none) counts as empty: rays carry on through it.
        # The board itself is only read, never changed.
        ignore = -1 if ignore is None else ignore
        for table, sliders in ((ROOK_RAYS_MASKED, straight), (BISHOP_RAYS_MASKED, diagonal)):
            for s in sliders:
                for ray in table[s]:
                    for t, mask in ray:
                        if squares[t] and t != ignore:
                            attacked |= mask  # up to and including the blocker
                            break
                    else:
                        attacked |= mask  # the whole ray to the edge
    return attacked


def find_king(squares: list[int], colour: int) -> int | None:
    try:
        return squares.index(colour | Piece.KING)  # a C-speed scan
    except ValueError:
        return None


def in_check(board: Board, colour: int | None = None) -> bool:
    """Is `colour`'s king (default: the side to move) attacked?"""
    colour = board.side_to_move if colour is None else colour
    king = find_king(board.squares, colour)
    return king is not None and is_square_attacked(board.squares, king, Piece.opponent(colour))


# --- Move generation ---------------------------------------------------------
def generate_legal_moves(board: Board) -> list[Move]:
    """Every legal move for the side to move, generated directly.

    Instead of trying each move and taking it back, the position is examined
    once to find everything that restricts our pieces:

    1. attacked: every square the opponent attacks (king moves must avoid them)
    2. checkers: pieces giving check. In double check only the king can move;
       in single check other pieces must capture the checker or block it, so
       their targets are limited to `check_mask`.
    3. pins: our pieces standing between our king and an enemy slider. A pinned
       piece may only move along the line from the king to the pinner.

    Then each piece's moves are generated from the board's piece lists with
    these restrictions applied, so every move produced is legal. En passant
    is the one rare case still checked by playing it (taking a pawn can
    uncover the king along the rank, which isn't an ordinary pin).
    """
    us = board.side_to_move
    them = us ^ Piece.COLOUR_MASK
    pieces = board.pieces
    kings = pieces[us | Piece.KING]
    if len(kings) != 1:  # no king or several (console set-ups): do it the slow way
        return _generate_legal_moves_slow(board)
    for king in kings:
        pass
    squares = board.squares
    moves: list[Move] = []
    append = moves.append

    # 1. Squares the opponent attacks, looking through our king
    attacked = attacked_squares(board, them, ignore=king)

    # 2 + 3. Checkers and pins
    checkers = 0
    check_mask = ALL_SQUARES  # squares that resolve the check (all, if not in check)
    pins: dict[int, int] = {}  # pinned square -> mask of squares it may move to
    if attacked & BIT[king]:
        pawn, knight = them | Piece.PAWN, them | Piece.KNIGHT
        for s in PAWN_CAPTURES[us][king]:
            if squares[s] == pawn:
                checkers += 1
                check_mask = BIT[s]
        for s in KNIGHT_TARGETS[king]:
            if squares[s] == knight:
                checkers += 1
                check_mask = BIT[s]
    queens = pieces[them | Piece.QUEEN]
    for rays, ray_mask, slider in (
        (ROOK_RAYS_MASKED[king], ROOK_RAY_MASK[king], them | Piece.ROOK),
        (BISHOP_RAYS_MASKED[king], BISHOP_RAY_MASK[king], them | Piece.BISHOP),
    ):
        enemies = pieces[slider] | queens if queens else pieces[slider]
        if not any(BIT[s] & ray_mask for s in enemies):
            continue  # no enemy slider on any of these lines from the king
        queen = them | Piece.QUEEN
        for ray in rays:
            blocker = -1
            for s, mask in ray:
                piece = squares[s]
                if not piece:
                    continue
                if piece & Piece.COLOUR_MASK == us:
                    if blocker >= 0:
                        break  # two of our pieces: no pin on this line
                    blocker = s
                    continue
                if piece == slider or piece == queen:
                    if blocker < 0:
                        checkers += 1
                        check_mask = mask  # capture the slider or block the line
                    else:
                        pins[blocker] = mask
                break

    # King moves: to any square not attacked and not holding one of our pieces
    king_row = NORMAL_MOVES[king]
    for t in KING_TARGETS[king]:
        if squares[t] & Piece.COLOUR_MASK != us and not attacked & BIT[t]:
            append(king_row[t])
    if checkers > 1:
        return moves  # double check: only the king can move
    if not checkers and board.castling:
        _castling_moves(board, king, us, attacked, append)

    # Knights (a pinned knight can never move)
    for s in pieces[us | Piece.KNIGHT]:
        if s in pins:
            continue
        row = NORMAL_MOVES[s]
        for t in KNIGHT_TARGETS[s]:
            if squares[t] & Piece.COLOUR_MASK != us and BIT[t] & check_mask:
                append(row[t])

    # Sliders
    queens = pieces[us | Piece.QUEEN]
    for rays_of, group in (
        (BISHOP_RAYS, pieces[us | Piece.BISHOP]),
        (ROOK_RAYS, pieces[us | Piece.ROOK]),
        (QUEEN_RAYS, queens),
    ):
        for s in group:
            allowed = check_mask & pins[s] if s in pins else check_mask
            row = NORMAL_MOVES[s]
            if allowed == ALL_SQUARES:  # the common case: no restriction to test
                for ray in rays_of[s]:
                    for t in ray:
                        piece = squares[t]
                        if piece:
                            if piece & Piece.COLOUR_MASK != us:
                                append(row[t])
                            break
                        append(row[t])
            elif allowed:
                for ray in rays_of[s]:
                    for t in ray:
                        piece = squares[t]
                        if piece:
                            if piece & Piece.COLOUR_MASK != us and BIT[t] & allowed:
                                append(row[t])
                            break
                        if BIT[t] & allowed:
                            append(row[t])

    # Pawns
    pawns = pieces[us | Piece.PAWN]
    if pawns:
        _pawn_moves(board, pawns, us, them, king, check_mask, pins, append)
    return moves


def _pawn_moves(board, pawns, us, them, king, check_mask, pins, append) -> None:
    squares = board.squares
    forward = 8 if us == Piece.WHITE else -8
    double_from = range(8, 16) if us == Piece.WHITE else range(48, 56)
    promotion_rank = PROMOTION_RANK_MASK[us]
    captures = PAWN_CAPTURES[us]
    en_passant = board.en_passant
    en_passant_candidates = []
    for s in pawns:
        allowed = check_mask & pins[s] if s in pins else check_mask
        if not allowed and en_passant is None:
            continue
        row = NORMAL_MOVES[s]
        one = s + forward
        if 0 <= one < 64 and not squares[one]:
            if BIT[one] & allowed:
                if BIT[one] & promotion_rank:
                    for move in PROMOTIONS[(s, one)]:
                        append(move)
                else:
                    append(row[one])
            if s in double_from:
                two = one + forward
                if not squares[two] and BIT[two] & allowed:
                    append(DOUBLE_PUSHES[s])
        for t in captures[s]:
            piece = squares[t]
            if piece:
                if piece & Piece.COLOUR_MASK == them and BIT[t] & allowed:
                    if BIT[t] & promotion_rank:
                        for move in PROMOTIONS[(s, t)]:
                            append(move)
                    else:
                        append(row[t])
            elif t == en_passant:
                en_passant_candidates.append(EN_PASSANT_MOVES[(s, t)])

    # En passant is rare and tricky (the captured pawn may be the checker, or
    # removing it may expose the king along the rank), so play it and see.
    # Done after the loop: playing a move changes the `pawns` set, which must
    # not happen while iterating over it.
    for move in en_passant_candidates:
        board.make_move(move, _record=False)
        safe = not is_square_attacked(squares, king, them)
        board._unmake()
        if safe:
            append(move)


def _castling_moves(board: Board, king: int, us: int, attacked: int, append) -> None:
    """Castles for a side that is not in check (the caller checks that)."""
    squares = board.squares
    rook = us | Piece.ROOK
    for right in ("KQ" if us == Piece.WHITE else "kq"):
        if right not in board.castling:
            continue
        king_from, _, rook_from, _, _, _ = CASTLING[right]
        if king != king_from or squares[rook_from] != rook:
            continue
        if any(squares[s] for s in _CASTLE_EMPTY[right]):
            continue
        if attacked & _CASTLE_PATH_MASK[right]:
            continue  # can't castle through or into check
        append(CASTLE_MOVES[right])


# --- The simple generator (reference and fallback) ---------------------------
def generate_pseudo_legal_moves(board: Board) -> list[Move]:
    """Every move the side to move's pieces can make, ignoring check.

    Not used for normal play any more (generate_legal_moves works out legality
    directly). Kept as the fallback for positions without exactly one king,
    and as a simple reference to compare the fast generator against.
    """
    squares = board.squares
    us = board.side_to_move
    moves: list[Move] = []
    for start, piece in enumerate(squares):
        if not piece or piece & Piece.COLOUR_MASK != us:
            continue
        kind = piece & Piece.TYPE_MASK
        row = NORMAL_MOVES[start]
        if kind == Piece.PAWN:
            forward = 8 if us == Piece.WHITE else -8
            last = PROMOTION_RANK_MASK[us]
            one = start + forward
            targets = []
            if 0 <= one < 64 and not squares[one]:
                targets.append(one)
                if start in (range(8, 16) if us == Piece.WHITE else range(48, 56)) and not squares[one + forward]:
                    moves.append(DOUBLE_PUSHES[start])
            for t in PAWN_CAPTURES[us][start]:
                if squares[t] and squares[t] & Piece.COLOUR_MASK != us:
                    targets.append(t)
                elif t == board.en_passant and not squares[t]:
                    moves.append(EN_PASSANT_MOVES[(start, t)])
            for t in targets:
                moves.extend(PROMOTIONS[(start, t)] if BIT[t] & last else (row[t],))
        elif kind == Piece.KNIGHT or kind == Piece.KING:
            for t in (KNIGHT_TARGETS if kind == Piece.KNIGHT else KING_TARGETS)[start]:
                if squares[t] & Piece.COLOUR_MASK != us:
                    moves.append(row[t])
            if kind == Piece.KING and not in_check(board):
                them = us ^ Piece.COLOUR_MASK
                for right in ("KQ" if us == Piece.WHITE else "kq"):
                    king_from, _, rook_from, _, empty, path = CASTLING[right]
                    if (right in board.castling and start == king_from
                            and squares[rook_from] == us | Piece.ROOK
                            and not any(squares[s] for s in empty)
                            and not any(is_square_attacked(squares, s, them) for s in path)):
                        moves.append(CASTLE_MOVES[right])
        else:
            rays = ROOK_RAYS if kind == Piece.ROOK else BISHOP_RAYS if kind == Piece.BISHOP else QUEEN_RAYS
            for ray in rays[start]:
                for t in ray:
                    if squares[t] & Piece.COLOUR_MASK == us:
                        break
                    moves.append(row[t])
                    if squares[t]:
                        break
    return moves


def _generate_legal_moves_slow(board: Board) -> list[Move]:
    """Try every pseudo-legal move and keep those that don't leave the king
    attacked. With no king (console set-ups) nothing counts as check."""
    us = board.side_to_move
    them = us ^ Piece.COLOUR_MASK
    legal = []
    for move in generate_pseudo_legal_moves(board):
        board.make_move(move, _record=False)
        king = find_king(board.squares, us)
        if king is None or not is_square_attacked(board.squares, king, them):
            legal.append(move)
        board._unmake()
    return legal


# --- perft -------------------------------------------------------------------
# perft never touches the board it's given: it searches a private copy (made
# once, at the top). So running it on the game's board doesn't move anything in
# the window, and an engine can call it on its board without disturbing it.

def perft(board: Board, depth: int) -> int:
    """Count all move sequences `depth` moves long (the standard move-generator test).

    Works on a copy of `board`; the board itself is left untouched.
    """
    return _perft(board.copy(), depth)


def _perft(board: Board, depth: int) -> int:
    """The perft recursion, playing moves on `board` (a private copy).

    At the last level the moves are only counted, not played ("bulk counting").
    """
    if depth <= 1:
        return 1 if depth <= 0 else len(generate_legal_moves(board))
    make, unmake = board.make_move, board._unmake
    total = 0
    for move in generate_legal_moves(board):
        make(move, False)
        total += _perft(board, depth - 1)
        unmake()
    return total


def timed_perft(board: Board, depth: int) -> tuple[int, float]:
    """perft and how long it took: (nodes, seconds). Also prints the speed."""
    start = time.perf_counter()
    nodes = perft(board, depth)
    seconds = time.perf_counter() - start
    rate = nodes / seconds / 1e6 if seconds else float("inf")
    print(f"perft({depth}): {nodes:,} nodes in {seconds:.2f}s ({rate:.2f}M nodes/s)")
    return nodes, seconds


def perft_divide(board: Board, depth: int) -> dict[str, int]:
    """perft split by first move: {'e2e4': 13160, ...}. When a count is wrong,
    compare this with another engine's to find the move that's mishandled.
    Works on a copy of `board`, like perft."""
    board = board.copy()
    result = {}
    for move in generate_legal_moves(board):
        board.make_move(move, _record=False)
        result[move.uci()] = _perft(board, depth - 1)
        board._unmake()
    return result
