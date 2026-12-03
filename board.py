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
"""

from piece import Piece

FILES = "abcdefgh"
RANKS = "12345678"

STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class Board:
    def __init__(self) -> None:
        self.squares: list[int] = [Piece.NONE] * 64

        # Game state carried by a FEN string alongside the piece placement
        self.side_to_move: int = Piece.WHITE  # Piece.WHITE or Piece.BLACK
        self.castling: str = "KQkq"  # subset of "KQkq" in that order, or "" for none
        self.en_passant: int | None = None  # square a pawn can capture onto, if any
        self.halfmove_clock: int = 0  # moves since last capture or pawn move (50-move rule)
        self.fullmove_number: int = 1  # starts at 1, +1 after each Black move

    @classmethod
    def from_fen(cls, fen: str = STARTING_FEN) -> "Board":
        """Create a new board from a FEN string (default: the starting position)."""
        board = cls()
        board.load_fen(fen)
        return board

    def __getitem__(self, square: int | str) -> int:
        return self.squares[Board.to_index(square)]

    def __setitem__(self, square: int | str, piece: int) -> None:
        self.squares[Board.to_index(square)] = piece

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
