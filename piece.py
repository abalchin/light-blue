"""Binary piece encoding.

A piece is a single int that combines a type (low 3 bits) and a colour (bits 3-4):

    type   : None=0, King=1, Pawn=2, Knight=3, Bishop=4, Rook=5, Queen=6   -> 0b00111
    colour : White=8, Black=16                                             -> 0b11000

e.g. a white bishop is  WHITE | BISHOP = 8 | 4  = 12 = 0b01100
     a black queen is   BLACK | QUEEN  = 16 | 6 = 22 = 0b10110
"""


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
