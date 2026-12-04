"""Move notation and PGN files.

SAN (Standard Algebraic Notation) is how moves are written for people and in
PGN files: "e4", "Nxf3+", "O-O", "exd8=Q#". PGN (Portable Game Notation) is
the standard text format for a whole game: a few [Tag "value"] lines, then the
moves in SAN.

    move_to_san(board, move)          'Nf3' (board = the position before the move)
    parse_san(board, "Nf3")           the Move it means
    game_to_pgn(board, "Human", "Random")      the whole game as PGN text
    save_game(board, "Human", "Random")        ...written to games/<date>_....pgn
    read_pgn_file("games/x.pgn")      PgnGame(headers, start_fen, moves, result)
    load_game(board, game)            set the board to that game (at its end)

Like board.py and piece.py, this file has nothing to do with drawing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from board import FILES, STARTING_FEN, Board
from piece import Move, Piece

GAMES_DIR = Path(__file__).resolve().parent / "games"  # where saved games go

SAN_LETTERS = {Piece.KNIGHT: "N", Piece.BISHOP: "B", Piece.ROOK: "R", Piece.QUEEN: "Q", Piece.KING: "K"}
_LETTER_TYPES = {v: k for k, v in SAN_LETTERS.items()}


# --- SAN ---------------------------------------------------------------------
def move_to_san(board: Board, move: Move) -> str:
    """The SAN for a legal move, in the position on `board` (before the move)."""
    if move.flag == Move.CASTLE:
        san = "O-O" if Board.file_of(move.target) == 6 else "O-O-O"
    else:
        piece = board[move.start]
        kind = Piece.piece_type(piece)
        capture = board[move.target] != Piece.NONE or move.flag == Move.EN_PASSANT
        target = Board.square_name(move.target)
        if kind == Piece.PAWN:
            san = (FILES[Board.file_of(move.start)] + "x" if capture else "") + target
            if move.is_promotion:
                san += "=" + SAN_LETTERS[move.promotion_type]
        else:
            san = SAN_LETTERS[kind] + _disambiguation(board, move, piece)
            san += ("x" if capture else "") + target

    # Check (+) or checkmate (#): look at the position after the move
    board.make_move(move, _record=False)
    try:
        if board.in_check():
            san += "+" if board.legal_moves() else "#"
    finally:
        board.unmake_move(_record=False)
    return san


def _disambiguation(board: Board, move: Move, piece: int) -> str:
    """'' normally; the start file, rank or both when another piece of the
    same kind could also move to the target (e.g. 'Nbd2', 'R1e2', 'Qh4e1')."""
    rivals = [m.start for m in board.legal_moves()
              if m.target == move.target and m.start != move.start and board[m.start] == piece]
    if not rivals:
        return ""
    name = Board.square_name(move.start)
    if all(Board.file_of(s) != Board.file_of(move.start) for s in rivals):
        return name[0]
    if all(Board.rank_of(s) != Board.rank_of(move.start) for s in rivals):
        return name[1]
    return name


_SAN_PATTERN = re.compile(r"^([NBRQK])?([a-h])?([1-8])?(x)?([a-h][1-8])(?:=?([NBRQnbrq]))?$")


def parse_san(board: Board, san: str) -> Move:
    """The legal move that `san` describes in the position on `board`.

    Accepts the usual variations: check marks and annotations ("Nf3+", "e4!?"),
    "0-0" for "O-O", promotions with or without "=". Raises ValueError if the
    move is illegal, ambiguous or not SAN.
    """
    text = san.strip().replace("e.p.", "").rstrip("+#!?")
    legal = board.legal_moves()

    if text.replace("0", "O") in ("O-O", "O-O-O"):
        file = 6 if text.replace("0", "O") == "O-O" else 2
        for move in legal:
            if move.flag == Move.CASTLE and Board.file_of(move.target) == file:
                return move
        raise ValueError(f"{san!r}: castling that way is not legal here")

    match = _SAN_PATTERN.match(text)
    if not match:
        raise ValueError(f"{san!r} is not a move in SAN (e.g. 'e4', 'Nf3', 'O-O')")
    letter, from_file, from_rank, _, target, promotion = match.groups()
    kind = _LETTER_TYPES[letter] if letter else Piece.PAWN
    target = Board.square_index(target)
    promotion = _LETTER_TYPES[promotion.upper()] if promotion else None

    candidates = []
    for move in legal:
        if move.target != target or Piece.piece_type(board[move.start]) != kind:
            continue
        if from_file and FILES[Board.file_of(move.start)] != from_file:
            continue
        if from_rank and str(Board.rank_of(move.start) + 1) != from_rank:
            continue
        if move.is_promotion != (promotion is not None):
            continue
        if promotion is not None and move.promotion_type != promotion:
            continue
        candidates.append(move)

    if not candidates:
        raise ValueError(f"{san!r} is not a legal move here")
    if len(candidates) > 1:
        raise ValueError(f"{san!r} is ambiguous here (could be {', '.join(m.uci() for m in candidates)})")
    return candidates[0]


def annotate(start_fen: str, moves: list[Move]) -> tuple[list[str], Board]:
    """The SAN of each move of a game, and a board at the game's end."""
    board = Board.from_fen(start_fen)
    sans = []
    for move in moves:
        sans.append(move_to_san(board, move))
        board.make_move(move)
    return sans, board


def result_of(board: Board) -> str:
    """PGN result of the position on `board`: '1-0', '0-1', '1/2-1/2', or '*'
    if the game isn't over."""
    status = board.status()
    if status == "checkmate":
        return "0-1" if board.side_to_move == Piece.WHITE else "1-0"
    return "*" if status == "playing" else "1/2-1/2"


# --- Writing PGN -------------------------------------------------------------
def game_to_pgn(board: Board, white: str = "?", black: str = "?", event: str = "Casual game") -> str:
    """The game on `board` as PGN text: every move from board.start_fen,
    including ones stepped back over while browsing."""
    sans, end = annotate(board.start_fen, board.game_moves)
    result = result_of(end)

    headers = {
        "Event": event,
        "Site": "?",
        "Date": datetime.now().strftime("%Y.%m.%d"),
        "Round": "-",
        "White": white,
        "Black": black,
        "Result": result,
    }
    if board.start_fen != STARTING_FEN:
        headers["SetUp"] = "1"
        headers["FEN"] = board.start_fen
    lines = [f'[{key} "{_escape(value)}"]' for key, value in headers.items()]

    # Movetext: "1. e4 e5 2. Nf3 ...", or "12... Nf6" if Black moves first
    start = Board.from_fen(board.start_fen)
    number, white_to_move = start.fullmove_number, start.side_to_move == Piece.WHITE
    tokens = [] if white_to_move or not sans else [f"{number}..."]
    for san in sans:
        if white_to_move:
            tokens.append(f"{number}.")
        tokens.append(san)
        if not white_to_move:
            number += 1
        white_to_move = not white_to_move
    tokens.append(result)

    return "\n".join(lines) + "\n\n" + _wrap(tokens) + "\n"


def _escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _wrap(tokens: list[str], width: int = 80) -> str:
    """Join tokens with spaces, breaking lines before they pass `width` (PGN's limit)."""
    lines, line = [], ""
    for token in tokens:
        if line and len(line) + 1 + len(token) > width:
            lines.append(line)
            line = token
        else:
            line = f"{line} {token}" if line else token
    lines.append(line)
    return "\n".join(lines)


def save_game(board: Board, white: str = "?", black: str = "?", directory: Path | str = GAMES_DIR) -> Path:
    """Write the game to a new PGN file in `directory` (created if needed),
    named by date, time and players. Returns the file's path."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    name = f"{stamp}_{_file_safe(white)}-vs-{_file_safe(black)}"
    path = directory / f"{name}.pgn"
    counter = 2
    while path.exists():  # two saves within a second
        path = directory / f"{name}_{counter}.pgn"
        counter += 1
    path.write_text(game_to_pgn(board, white, black), encoding="utf-8")
    return path


def _file_safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", text) or "Unknown"


# --- Reading PGN -------------------------------------------------------------
@dataclass
class PgnGame:
    headers: dict[str, str] = field(default_factory=dict)
    start_fen: str = STARTING_FEN
    moves: list[Move] = field(default_factory=list)
    result: str = "*"


_TOKEN = re.compile(
    r"""
      (?P<tag>\[\s*(?P<key>\w+)\s+"(?P<value>(?:[^"\\]|\\.)*)"\s*\])
    | (?P<comment>\{[^}]*\}|;[^\n]*)
    | (?P<open>\()
    | (?P<close>\))
    | (?P<nag>\$\d+)
    | (?P<result>1-0|0-1|1/2-1/2|\*)
    | (?P<number>\d+\.+)
    | (?P<word>[^\s(){};\[\]]+)
    """,
    re.VERBOSE,
)


def parse_pgn(text: str) -> PgnGame:
    """Read the first game in PGN text. Comments, variations (in brackets) and
    annotation symbols are skipped. Raises ValueError for an illegal or
    unreadable move, naming it."""
    game = PgnGame()
    sans: list[str] = []
    depth = 0  # inside how many (variation) brackets
    for token in _TOKEN.finditer(text.lstrip("﻿")):
        if token.group("tag"):
            if sans:
                break  # the tags of the next game
            game.headers[token.group("key")] = re.sub(r"\\(.)", r"\1", token.group("value"))
        elif token.group("open"):
            depth += 1
        elif token.group("close"):
            depth = max(0, depth - 1)
        elif depth:
            continue
        elif token.group("result"):
            game.result = token.group("result")
            break
        elif token.group("word"):
            sans.append(token.group("word"))
        # comments, NAGs and move numbers are skipped

    if "FEN" in game.headers:
        game.start_fen = game.headers["FEN"]
    try:
        board = Board.from_fen(game.start_fen)
    except ValueError as error:
        raise ValueError(f"bad FEN tag: {error}") from None

    for san in sans:
        number = board.fullmove_number
        dots = "." if board.side_to_move == Piece.WHITE else "..."
        try:
            move = parse_san(board, san)
        except ValueError as error:
            raise ValueError(f"move {number}{dots} {san}: {error}") from None
        game.moves.append(move)
        board.make_move(move)
    return game


def read_pgn_file(path: Path | str) -> PgnGame:
    """Read the first game in a PGN file (see parse_pgn)."""
    return parse_pgn(Path(path).read_text(encoding="utf-8", errors="replace"))


def load_game(board: Board, game: PgnGame) -> None:
    """Set `board` to a game: its start position, then all of its moves.
    The board shows the final position; go_back() / go_to() step through it."""
    board.load_fen(game.start_fen)
    for move in game.moves:
        board.make_move(move)
