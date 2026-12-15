"""Internal board representation: a flat array of 64 piece values.

Square indices run from a1 = 0 to h8 = 63, rank by rank:

    56 57 58 59 60 61 62 63   <- rank 8
    ...
     8  9 10 11 12 13 14 15   <- rank 2
     0  1  2  3  4  5  6  7   <- rank 1
     a  b  c  d  e  f  g  h

    index = rank * 8 + file      (rank and file both 0-7)

A square can be given either as its index (28) or its coordinate ("e4"):

    board[28] = Piece.WHITE | Piece.QUEEN
    board["e4"] = Piece.WHITE | Piece.QUEEN     # same thing

Positions can be loaded from and saved to FEN (Forsyth-Edwards Notation):

    board.load_fen(STARTING_FEN)
    board.to_fen()   # 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

Playing moves (the rules themselves live in piece.py):

    board.legal_moves()            # every legal move for the side to move (cached)
    board.moves_from("e2")         # legal moves of the piece on e2
    board.make_move(move)          # play a Move
    board.unmake_move()            # take the last one back
    board.status()                 # "playing", "checkmate", "stalemate", ...

Browsing a game (the move list's back / forward buttons):

    board.go_back()                # step back one move, remembering it
    board.go_forward()             # replay the next remembered move
    board.go_to(ply)               # jump to the position after `ply` moves
    board.game_moves               # the whole game: played + remembered moves
    board.start_fen                # the position the game started from
"""

import random

from piece import (
    CASTLE_ROOK,
    RIGHTS_LOST,
    Move,
    Piece,
    generate_legal_moves,
    in_check,
)

FILES = "abcdefgh"
RANKS = "12345678"

STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# --- Zobrist hashing ---------------------------------------------------------
# Each position gets a 64-bit number, `board.hash`, made by XOR-ing together
# a fixed random number for every (piece, square), the castling rights, the
# en passant square and the side to move. A move only changes a few of those,
# so make_move updates the hash with a few XORs instead of rereading the board.
# Equal positions always have equal hashes (different positions colliding is
# astronomically unlikely). Used for repetition detection, and useful for
# engines' transposition tables.
_rng = random.Random(20261207)  # fixed seed: the same hashes every run
ZOBRIST_PIECE = tuple(tuple(_rng.getrandbits(64) for _ in range(64)) for _ in range(32))
ZOBRIST_BLACK = _rng.getrandbits(64)  # XOR-ed in when Black is to move
ZOBRIST_EN_PASSANT = tuple(_rng.getrandbits(64) for _ in range(64))
ZOBRIST_CASTLING = {
    "".join(c for i, c in enumerate("KQkq") if bits >> i & 1): _rng.getrandbits(64)
    for bits in range(16)
}
_PROMOTED_TYPE = (0, 0, 0, 0, Piece.QUEEN, Piece.ROOK, Piece.BISHOP, Piece.KNIGHT)  # by Move flag


class Board:
    def __init__(self) -> None:
        self.squares: list[int] = [Piece.NONE] * 64

        # Game state carried by a FEN string alongside the piece placement
        self.side_to_move: int = Piece.WHITE  # Piece.WHITE or Piece.BLACK
        self.castling: str = "KQkq"  # subset of "KQkq" in that order, or "" for none
        self.en_passant: int | None = None  # square a pawn can capture onto, if any
        self.halfmove_clock: int = 0  # moves since last capture or pawn move (50-move rule)
        self.fullmove_number: int = 1  # starts at 1, +1 after each Black move

        # Undo information for every move played, most recent last
        self._undo: list[tuple] = []
        # Moves stepped back over with go_back(), next one last (see go_forward)
        self._future: list[Move] = []
        # Positions seen since the last reset, for threefold repetition
        self._position_counts: dict[int, int] = {}  # position hash -> times seen
        # The position the move history starts from (set by _reset_history)
        self.start_fen: str = ""
        # Legal moves are generated once per position and kept until it changes
        self._legal_cache_key: tuple | None = None
        self._legal_cache: list[Move] = []
        # pieces[piece value] = the set of squares holding that piece, e.g.
        # pieces[Piece.WHITE | Piece.KNIGHT] == {1, 6} at the start. Kept in step
        # with `squares` by make_move / unmake_move, so move generation visits
        # only the squares that have pieces. (Indexed 0-31: any 5-bit value.)
        self.pieces: list[set[int]] = [set() for _ in range(32)]
        self.hash: int = 0  # Zobrist hash of the position (see above)
        self._reset_history()  # also builds the piece lists and hash

    @classmethod
    def from_fen(cls, fen: str = STARTING_FEN) -> "Board":
        """Create a new board from a FEN string (default: the starting position)."""
        board = cls()
        board.load_fen(fen)
        return board

    def copy(self) -> "Board":
        """An independent copy, including move history (so undo and repetition
        detection work on it too). Changes to the copy don't affect this board."""
        new = Board.__new__(Board)
        new.squares = self.squares.copy()
        new.side_to_move = self.side_to_move
        new.castling = self.castling
        new.en_passant = self.en_passant
        new.halfmove_clock = self.halfmove_clock
        new.fullmove_number = self.fullmove_number
        new._undo = self._undo.copy()  # entries are immutable tuples
        new.pieces = [s.copy() for s in self.pieces]
        new.hash = self.hash
        new._future = self._future.copy()
        new.start_fen = self.start_fen
        new._position_counts = self._position_counts.copy()
        new._legal_cache_key = None
        new._legal_cache = []
        return new

    def __getitem__(self, square: int | str) -> int:
        return self.squares[Board.to_index(square)]

    def __setitem__(self, square: int | str, piece: int) -> None:
        """Set a square directly (e.g. from the console). Clears the move history,
        since moves played before an edit can't be cleanly taken back."""
        self.squares[Board.to_index(square)] = piece
        self._reset_history()

    # --- Square conversions --------------------------------------------------
    @staticmethod
    def index(file: int, rank: int) -> int:
        """Square index from 0-based file (a=0) and rank (1st rank = 0)."""
        return rank * 8 + file

    @staticmethod
    def file_of(square: int) -> int:
        return square % 8

    @staticmethod
    def rank_of(square: int) -> int:
        return square // 8

    @staticmethod
    def square_index(name: str) -> int:
        """'e4' -> 28. Case-insensitive."""
        name = name.strip().lower()
        if len(name) != 2 or name[0] not in FILES or name[1] not in RANKS:
            raise ValueError(f"not a square: {name!r} (expected e.g. 'e4')")
        return Board.index(FILES.index(name[0]), RANKS.index(name[1]))

    @staticmethod
    def square_name(square: int) -> str:
        """28 -> 'e4'."""
        if not 0 <= square < 64:
            raise ValueError(f"square index out of range: {square}")
        return FILES[Board.file_of(square)] + RANKS[Board.rank_of(square)]

    @staticmethod
    def to_index(square: int | str) -> int:
        """Accept either an index (28) or a coordinate ('e4') and return the index."""
        if isinstance(square, str):
            return Board.square_index(square)
        if not 0 <= square < 64:
            raise ValueError(f"square index out of range: {square}")
        return square

    # --- FEN -----------------------------------------------------------------
    def load_fen(self, fen: str) -> None:
        """Set this board to the position in a FEN string.

        Only the placement field is required; missing fields default to
        "w - - 0 1". The string is fully checked before anything changes, so an
        invalid FEN raises ValueError and leaves the board as it was.
        """
        fields = fen.split()
        if not fields:
            raise ValueError("empty FEN string")
        if len(fields) > 6:
            raise ValueError(f"FEN has {len(fields)} fields, expected at most 6")
        defaults = ["w", "-", "-", "0", "1"]
        placement, side, castling, en_passant, halfmove, fullmove = (
            fields + defaults[len(fields) - 1 :]
        )

        squares = Board._parse_placement(placement)

        if side not in ("w", "b"):
            raise ValueError(f"side to move must be 'w' or 'b', not {side!r}")

        if castling != "-" and (
            not castling
            or any(c not in "KQkq" for c in castling)
            or len(set(castling)) != len(castling)
        ):
            raise ValueError(f"castling rights must be '-' or a subset of 'KQkq', not {castling!r}")

        if en_passant == "-":
            ep_square = None
        else:
            ep_square = Board.square_index(en_passant)
            if Board.rank_of(ep_square) not in (2, 5):  # ranks 3 and 6
                raise ValueError(f"en passant square must be on rank 3 or 6, not {en_passant!r}")

        try:
            halfmove_clock, fullmove_number = int(halfmove), int(fullmove)
        except ValueError:
            raise ValueError(
                f"move counters must be whole numbers, not {halfmove!r} {fullmove!r}"
            ) from None
        if halfmove_clock < 0 or fullmove_number < 1:
            raise ValueError("halfmove clock must be >= 0 and fullmove number >= 1")

        # Everything is valid: apply it. Slice-assign so anything holding a
        # reference to self.squares (the renderer, the console) sees the change.
        self.squares[:] = squares
        self.side_to_move = Piece.WHITE if side == "w" else Piece.BLACK
        self.castling = "".join(c for c in "KQkq" if c in castling)
        self.en_passant = ep_square
        self.halfmove_clock = halfmove_clock
        self.fullmove_number = fullmove_number
        self._reset_history()

    def to_fen(self) -> str:
        """Return the current position as a FEN string."""
        rows = []
        for rank in range(7, -1, -1):  # FEN lists rank 8 first
            row, empty = "", 0
            for file in range(8):
                piece = self.squares[Board.index(file, rank)]
                if piece == Piece.NONE:
                    empty += 1
                    continue
                if empty:
                    row += str(empty)
                    empty = 0
                row += Piece.symbol(piece)
            if empty:
                row += str(empty)
            rows.append(row)

        side = "w" if self.side_to_move == Piece.WHITE else "b"
        en_passant = "-" if self.en_passant is None else Board.square_name(self.en_passant)
        return " ".join(
            [
                "/".join(rows),
                side,
                self.castling or "-",
                en_passant,
                str(self.halfmove_clock),
                str(self.fullmove_number),
            ]
        )

    @staticmethod
    def _parse_placement(placement: str) -> list[int]:
        """Turn the first FEN field into a list of 64 piece values."""
        rows = placement.split("/")
        if len(rows) != 8:
            raise ValueError(f"placement needs 8 ranks separated by '/', got {len(rows)}")

        squares = [Piece.NONE] * 64
        for row_number, row in enumerate(rows):
            rank = 7 - row_number  # first row in the FEN is rank 8
            file = 0
            for char in row:
                if char.isdigit():
                    if char in "09":
                        raise ValueError(f"rank {rank + 1}: empty-square count must be 1-8")
                    file += int(char)
                else:
                    if file >= 8:
                        raise ValueError(f"rank {rank + 1} ({row!r}) has more than 8 squares")
                    try:
                        squares[Board.index(file, rank)] = Piece.from_symbol(char)
                    except ValueError:
                        raise ValueError(
                            f"rank {rank + 1}: {char!r} is not a piece letter (KQRBNP / kqrbnp)"
                        ) from None
                    file += 1
            if file != 8:
                raise ValueError(f"rank {rank + 1} ({row!r}) covers {file} squares, not 8")
        return squares

    # --- Playing moves -------------------------------------------------------
    def legal_moves(self) -> list[Move]:
        """All legal moves for the side to move.

        Generated once per position and cached: calling this every frame is
        cheap. The cache key is the full position, so it also notices changes
        made directly to `squares` (e.g. from the console).
        """
        key = self._position_key()
        if key != self._legal_cache_key:
            self._resync()  # in case `squares` or the state was edited directly
            self._legal_cache = generate_legal_moves(self)
            self._legal_cache_key = key
        return self._legal_cache

    def moves_from(self, square: int | str) -> list[Move]:
        """Legal moves of the piece on `square` (empty if it isn't that side's turn)."""
        start = Board.to_index(square)
        return [m for m in self.legal_moves() if m.start == start]

    def find_move(self, start: int | str, target: int | str, promotion: int = Piece.QUEEN) -> Move | None:
        """The legal move from start to target, or None. For a promotion, picks
        the move that promotes to `promotion` (a piece type, default queen)."""
        start, target = Board.to_index(start), Board.to_index(target)
        for move in self.legal_moves():
            if move.start == start and move.target == target:
                if not move.is_promotion or move.promotion_type == promotion:
                    return move
        return None

    def make_move(self, move: Move, _record: bool = True) -> None:
        """Play a move, updating every part of the game state.

        The move is assumed to be legal (use legal_moves() / find_move()).
        `_record=False` is used internally while searching for legal moves, to
        skip repetition bookkeeping.

        While browsing an earlier position (after go_back), playing the next
        move of the game keeps the rest of it; any other move replaces it.
        """
        if _record and self._future:
            if self._future[-1] == move:
                self._future.pop()
            else:
                self._future.clear()

        start, target, flag = move
        squares = self.squares
        pieces = self.pieces
        piece = squares[start]
        us = self.side_to_move
        captured_square = target
        if flag == Move.EN_PASSANT:
            captured_square = target - 8 if us == Piece.WHITE else target + 8
        captured = squares[captured_square]
        h = self.hash

        self._undo.append((
            move, piece, captured, captured_square, self.castling,
            self.en_passant, self.halfmove_clock, self.fullmove_number, _record, h,
        ))

        # Move the piece (and whatever it captures), keeping the piece lists
        # and the hash in step with the squares
        if captured:
            squares[captured_square] = Piece.NONE
            pieces[captured].discard(captured_square)
            h ^= ZOBRIST_PIECE[captured][captured_square]
        squares[start] = Piece.NONE
        pieces[piece].discard(start)
        placed = us | _PROMOTED_TYPE[flag] if flag >= Move.PROMOTE_QUEEN else piece
        squares[target] = placed
        pieces[placed].add(target)
        h ^= ZOBRIST_PIECE[piece][start] ^ ZOBRIST_PIECE[placed][target]

        if flag == Move.CASTLE:
            rook_from, rook_to = CASTLE_ROOK[target]
            rook = squares[rook_from]
            squares[rook_to] = rook
            squares[rook_from] = Piece.NONE
            rooks = pieces[rook]
            rooks.discard(rook_from)
            rooks.add(rook_to)
            h ^= ZOBRIST_PIECE[rook][rook_from] ^ ZOBRIST_PIECE[rook][rook_to]

        # Castling rights: lost when the king or a rook moves, or a rook is captured
        castling = self.castling
        if castling:
            lost = RIGHTS_LOST[start] + RIGHTS_LOST[target]
            if lost:
                new_rights = "".join(c for c in castling if c not in lost)
                if new_rights != castling:
                    h ^= ZOBRIST_CASTLING[castling] ^ ZOBRIST_CASTLING[new_rights]
                    self.castling = new_rights

        if self.en_passant is not None:
            h ^= ZOBRIST_EN_PASSANT[self.en_passant]
        if flag == Move.DOUBLE_PAWN_PUSH:
            self.en_passant = (start + target) // 2  # the square passed over
            h ^= ZOBRIST_EN_PASSANT[self.en_passant]
        else:
            self.en_passant = None

        if piece & Piece.TYPE_MASK == Piece.PAWN or captured:
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1
        if us == Piece.BLACK:
            self.fullmove_number += 1
        self.side_to_move = us ^ Piece.COLOUR_MASK
        self.hash = h ^ ZOBRIST_BLACK

        if _record:
            self._count_position()

    def unmake_move(self, _record: bool = True) -> Move | None:
        """Take back the last move played. Returns it, or None if there is none.

        The move is forgotten (and so is the rest of the game, if browsing an
        earlier position). Use go_back() to step back and keep it.
        """
        if self._undo and self._undo[-1][8]:  # a real move, not a search move
            self._future.clear()
        return self._unmake()

    def _unmake(self) -> Move | None:
        if not self._undo:
            return None
        (move, piece, captured, captured_square, castling,
         en_passant, halfmove, fullmove, recorded, h) = self._undo.pop()

        if recorded:
            key = self.hash
            self._position_counts[key] -= 1
            if not self._position_counts[key]:
                del self._position_counts[key]

        start, target, flag = move
        squares = self.squares
        pieces = self.pieces
        placed = squares[target]
        squares[target] = Piece.NONE
        pieces[placed].discard(target)
        squares[start] = piece  # puts back a pawn if it promoted
        pieces[piece].add(start)
        if captured:
            squares[captured_square] = captured
            pieces[captured].add(captured_square)

        if flag == Move.CASTLE:
            rook_from, rook_to = CASTLE_ROOK[target]
            rook = squares[rook_to]
            squares[rook_from] = rook
            squares[rook_to] = Piece.NONE
            rooks = pieces[rook]
            rooks.discard(rook_to)
            rooks.add(rook_from)

        self.castling = castling
        self.en_passant = en_passant
        self.halfmove_clock = halfmove
        self.fullmove_number = fullmove
        self.side_to_move = piece & Piece.COLOUR_MASK
        self.hash = h
        return move

    @property
    def last_move(self) -> Move | None:
        return self._undo[-1][0] if self._undo else None

    @property
    def move_history(self) -> list[Move]:
        """Moves played since the position was loaded or edited, oldest first."""
        return [entry[0] for entry in self._undo]

    @property
    def captured_pieces(self) -> list[int]:
        """Pieces captured in the game up to the position shown, in the order they
        were taken (each undo entry keeps the piece its move captured, 0 for none)."""
        return [entry[2] for entry in self._undo if entry[2]]

    @property
    def position_hashes(self) -> list[int]:
        """Hashes of every position from the start up to the one shown, oldest
        first (the last one is self.hash). Each undo entry keeps the hash from
        before its move."""
        return [entry[9] for entry in self._undo] + [self.hash]

    # --- Browsing the game ---------------------------------------------------
    @property
    def game_moves(self) -> list[Move]:
        """The whole game from start_fen: moves played up to the position shown,
        then any moves stepped back over with go_back()."""
        return self.move_history + self._future[::-1]

    @property
    def ply(self) -> int:
        """How many moves of the game lead to the position shown."""
        return len(self._undo)

    @property
    def browsing(self) -> bool:
        """True when showing an earlier position (there are moves to go forward to)."""
        return bool(self._future)

    def go_back(self) -> bool:
        """Step back one move, remembering it for go_forward(). False at the start."""
        move = self._unmake()
        if move is None:
            return False
        self._future.append(move)
        return True

    def go_forward(self) -> bool:
        """Replay the next move stepped back over. False if there is none."""
        if not self._future:
            return False
        self.make_move(self._future[-1])
        return True

    def go_to(self, ply: int) -> None:
        """Show the position after `ply` moves of the game (0 = start_fen)."""
        ply = max(0, min(ply, len(self._undo) + len(self._future)))
        while self.ply > ply:
            self.go_back()
        while self.ply < ply:
            self.go_forward()

    # --- Game state ----------------------------------------------------------
    def in_check(self) -> bool:
        """Is the side to move in check?"""
        return in_check(self)

    def status(self) -> str:
        """'playing', 'checkmate', 'stalemate', 'fifty-move rule',
        'threefold repetition' or 'insufficient material'."""
        if not self.legal_moves():
            return "checkmate" if self.in_check() else "stalemate"
        if self.halfmove_clock >= 100:
            return "fifty-move rule"
        if self._position_counts.get(self._repetition_key(), 0) >= 3:
            return "threefold repetition"
        if self._insufficient_material():
            return "insufficient material"
        return "playing"

    def is_game_over(self) -> bool:
        return self.status() != "playing"

    def _insufficient_material(self) -> bool:
        """Neither side can possibly checkmate: K v K, K+minor v K, or
        K+B v K+B with both bishops on the same colour squares."""
        others = [(s, p) for s, p in enumerate(self.squares)
                  if p and Piece.piece_type(p) != Piece.KING]
        if not others:
            return True
        if len(others) == 1:
            return Piece.piece_type(others[0][1]) in (Piece.KNIGHT, Piece.BISHOP)
        if len(others) == 2 and all(Piece.piece_type(p) == Piece.BISHOP for _, p in others):
            (s1, p1), (s2, p2) = others
            same_square_colour = (s1 // 8 + s1 % 8) % 2 == (s2 // 8 + s2 % 8) % 2
            return Piece.colour(p1) != Piece.colour(p2) and same_square_colour
        return False

    # --- Internals -----------------------------------------------------------
    def _position_key(self) -> tuple:
        return (tuple(self.squares), self.side_to_move, self.castling, self.en_passant)

    def _repetition_key(self) -> int:
        return self.hash

    def _count_position(self) -> None:
        key = self.hash
        self._position_counts[key] = self._position_counts.get(key, 0) + 1

    def _compute_hash(self) -> int:
        """The Zobrist hash worked out from scratch (make_move updates it incrementally)."""
        h = ZOBRIST_CASTLING[self.castling]
        for square, piece in enumerate(self.squares):
            if piece:
                h ^= ZOBRIST_PIECE[piece][square]
        if self.en_passant is not None:
            h ^= ZOBRIST_EN_PASSANT[self.en_passant]
        if self.side_to_move == Piece.BLACK:
            h ^= ZOBRIST_BLACK
        return h

    def _rebuild(self) -> None:
        """Rebuild the piece lists and the hash from `squares` and the state."""
        pieces = [set() for _ in range(32)]
        for square, piece in enumerate(self.squares):
            if piece:
                pieces[piece & 31].add(square)
        self.pieces[:] = pieces
        self.hash = self._compute_hash()

    def _resync(self) -> None:
        """Rebuild the piece lists and hash if something changed the board
        without going through make_move / load_fen / board[sq] = ..., such as
        `board.squares[28] = ...` or `board.side_to_move = ...` typed at the
        console. Called when the legal-move cache misses, before generating."""
        if self._compute_hash() != self.hash or any(
            self.squares[s] != piece for piece, group in enumerate(self.pieces) for s in group
        ):
            self._rebuild()

    def _reset_history(self) -> None:
        self._rebuild()  # squares were set wholesale (FEN) or edited
        self._undo = []
        self._future = []
        self._position_counts = {}
        self._count_position()
        self.start_fen = self.to_fen()
