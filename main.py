"""Chess GUI - a window that displays the chessboard on a dark background."""

import math
import os
from collections import Counter
from functools import cache

import pygame

from analysis_panel import AnalysisPanel, format_eval
from board import STARTING_FEN, Board
from console import poll_debug_request, shutdown_console, start_console
from dropdown import Dropdown
from move_panel import BUTTON_TEXT, NUMBER_COLOUR, MovePanel
from pgn import PgnGame, load_game, read_pgn_file, save_game
from piece import Move, Piece
from players import (AnalysisHistory, EngineRunner, EvalHistory, Players, available_engines,
                     colour_name, take_back)

# --- Configuration -----------------------------------------------------------
BOARD_SIZE = 8
SQUARE_SIZE = 160  # pixels
PIECE_SIZE = 160
BOARD_PX = BOARD_SIZE * SQUARE_SIZE
MARGIN = SQUARE_SIZE // 2  # space between the board and the window edge
#WINDOW_SIZE = BOARD_PX + 2 * MARGIN
WINDOW_HEIGHT = BOARD_PX + 6 * MARGIN
WINDOW_WIDTH = BOARD_PX + 9 * MARGIN
BOARD_ORIGIN = (MARGIN, MARGIN)  # top-left corner of the board in the window
# Move list to the right of the board (between the two player labels)
PANEL_WIDTH = SQUARE_SIZE * 11 // 4
PANEL_GAP = SQUARE_SIZE // 8 + max(2, SQUARE_SIZE // 40)  # board edge -> panel (TURN_GAP + BORDER_WIDTH)
PANEL_SPACING = SQUARE_SIZE // 10  # between the analysis box and the move list
# Board and move list together are centred in the window
BOARD_ORIGIN = ((WINDOW_WIDTH - (BOARD_PX + PANEL_GAP + PANEL_WIDTH)) // 2, (WINDOW_HEIGHT//2)-(BOARD_PX//2) )
MOVE_FONT_SIZE = max(14, SQUARE_SIZE // 6)
FPS = 60

# Board colours
LIGHT_SQUARE = (240, 217, 181)
DARK_SQUARE = (181, 136, 99)
BOARD_BORDER = (24, 24, 26)
BORDER_WIDTH = max(2, SQUARE_SIZE // 40)

# Dragging
DRAG_FROM_HIGHLIGHT = (255, 214, 80, 90)  # tint on the square a piece was lifted from (RGBA)
DRAG_TARGET_OUTLINE = (250, 250, 250, 150)  # outline on the square it would drop onto (RGBA)
DRAG_TARGET_WIDTH = max(2, SQUARE_SIZE // 32)

# Move hints and highlights (RGBA)
MOVE_DOT_COLOUR = (20, 20, 20, 70)  # faded circle on each square the held piece may go
MOVE_DOT_RADIUS = SQUARE_SIZE // 6
CAPTURE_RING_WIDTH = SQUARE_SIZE // 14  # captures get a ring around the piece instead
LAST_MOVE_HIGHLIGHT = (255, 214, 80, 70)  # tint on the last move's from/to squares
CHECK_HIGHLIGHT = (230, 40, 40, 120)  # tint under a king that is in check

# Promotion picker
PICKER_DIM = (0, 0, 0, 110)  # darkens the board while choosing
PICKER_BG = (245, 245, 245)
PICKER_HOVER = (255, 214, 80)
PROMOTION_CHOICES = (Piece.QUEEN, Piece.KNIGHT, Piece.ROOK, Piece.BISHOP)

# Engine evaluation beside its player menu (an engine's optional `eval` attribute)
EVAL_GAP = SQUARE_SIZE // 32  # space between the menu box and the evaluation

# Captured pieces: small piece icons in a line just above the board, captured
# white pieces from its left edge and captured black pieces from its right edge
# ("<knight> <pawn>×3")
CAPTURED_ICON_SIZE = SQUARE_SIZE // 4
CAPTURED_GAP = SQUARE_SIZE // 16  # between the board's frame and the icons
CAPTURED_COUNT_FONT_SIZE = max(10, MOVE_FONT_SIZE * 7 // 8)  # the "×3"
CAPTURED_ORDER = (Piece.PAWN, Piece.KNIGHT, Piece.BISHOP, Piece.ROOK, Piece.QUEEN)
CAPTURED_BLACK_OUTLINE = (150, 152, 158)  # keeps black icons visible on the dark background

# Status line above the board
STATUS_COLOR = (215, 217, 222)
STATUS_FONT_SIZE = max(16, SQUARE_SIZE // 4)


# Turn indicator: a small circle in the side to move's colour, outside the
# board's top-right corner
TURN_RADIUS = max(6, SQUARE_SIZE // 9)
TURN_GAP = SQUARE_SIZE // 8  # space between the board's corner and the circle
TURN_OUTLINE = max(1, SQUARE_SIZE // 60)
TURN_COLOURS = {  # side -> (fill, outline); outlines keep both visible on the background
    Piece.WHITE: ((245, 245, 245), (20, 20, 20)),
    Piece.BLACK: ((20, 20, 20), (150, 152, 158)),
}

# Background colours (vertical gradient, top -> bottom)
BG_TOP = (48, 49, 52)
BG_BOTTOM = (28, 29, 31)
SHADOW_ALPHA = 150
SHADOW_BLUR = max(4, SQUARE_SIZE // 6)
SHADOW_OFFSET = SQUARE_SIZE // 20

# Coordinate labels drawn in the margin
LABEL_COLOR = (150, 152, 158)
LABEL_FONT_SIZE = max(14, SQUARE_SIZE // 5)

FILES = "abcdefgh"
RANKS = "12345678"

@cache
def _build_background(width: int, height: int) -> pygame.Surface:
    """Render the static background once: gradient plus the board's drop shadow."""
    surface = pygame.Surface((width, height))

    # Subtle vertical gradient
    for y in range(height):
        t = y / max(1, height - 1)
        color = [round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)]
        pygame.draw.line(surface, color, (0, y), (width, y))

    # Soft drop shadow underneath where the board sits
    pad = SHADOW_BLUR * 2
    shadow = pygame.Surface((BOARD_PX + 2 * pad, BOARD_PX + 2 * pad), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (0, 0, 0, SHADOW_ALPHA), (pad, pad, BOARD_PX, BOARD_PX))
    shadow = pygame.transform.gaussian_blur(shadow, SHADOW_BLUR)
    surface.blit(
        shadow,
        (BOARD_ORIGIN[0] - pad + SHADOW_OFFSET, BOARD_ORIGIN[1] - pad + SHADOW_OFFSET),
    )
    return surface


def draw_background(screen: pygame.Surface) -> None:
    """Fill the window with the dark grey background the board sits on."""
    screen.blit(_build_background(*screen.get_size()), (0, 0))


def draw_board(screen: pygame.Surface) -> None:
    """Draw the 8x8 board with White at the bottom, framed by a thin border."""
    ox, oy = BOARD_ORIGIN

    border = pygame.Rect(ox, oy, BOARD_PX, BOARD_PX).inflate(2 * BORDER_WIDTH, 2 * BORDER_WIDTH)
    pygame.draw.rect(screen, BOARD_BORDER, border)

    for row in range(BOARD_SIZE):
        for col in range(BOARD_SIZE):
            # a1 (bottom-left) is a dark square
            color = LIGHT_SQUARE if (row + col) % 2 == 0 else DARK_SQUARE
            rect = pygame.Rect(
                ox + col * SQUARE_SIZE, oy + row * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE
            )
            pygame.draw.rect(screen, color, rect)


@cache
def _piece_image(piece: int) -> pygame.Surface:

    svg_path = os.getcwd() + "/PieceImages/"
    svg_path += f"{Piece.name(piece)}.svg"

    image = pygame.image.load(svg_path)

    return pygame.transform.smoothscale(image, (PIECE_SIZE, PIECE_SIZE))


@cache
def _small_piece_image(piece: int, size: int) -> pygame.Surface:
    """A piece drawn straight from its SVG at `size` pixels, so it stays sharp."""
    svg_path = os.getcwd() + f"/PieceImages/{Piece.name(piece)}.svg"
    try:
        return pygame.image.load_sized_svg(svg_path, (size, size))
    except (AttributeError, pygame.error):  # no SVG sizing: scale the board image down
        return pygame.transform.smoothscale(_piece_image(piece), (size, size))


@cache
def _captured_icon(piece: int, size: int) -> pygame.Surface:
    """A small piece icon for the captured-pieces line. Black pieces get a thin
    light outline (they'd be nearly invisible on the background otherwise)."""
    icon = _small_piece_image(piece, size)
    if Piece.colour(piece) != Piece.BLACK:
        return icon
    w = max(1, size // 24)  # outline width
    silhouette = pygame.mask.from_surface(icon).to_surface(
        setcolor=(*CAPTURED_BLACK_OUTLINE, 255), unsetcolor=(0, 0, 0, 0))
    outlined = pygame.Surface((size + 2 * w, size + 2 * w), pygame.SRCALPHA)
    for dx in (-w, 0, w):
        for dy in (-w, 0, w):
            outlined.blit(silhouette, (w + dx, w + dy))
    outlined.blit(icon, (w, w))
    return outlined


def captured_counts(board: Board, colour: int) -> list[tuple[int, int]]:
    """(piece, how many) for each kind of `colour`'s pieces captured in the game
    up to the position shown, pawns first and queens last."""
    counts = Counter(p for p in board.captured_pieces if Piece.colour(p) == colour)
    return [(colour | kind, counts[colour | kind]) for kind in CAPTURED_ORDER
            if counts[colour | kind]]


# Which way round the board is drawn: False = White at the bottom (a1 bottom-left),
# True = Black at the bottom (h8 bottom-left). Only the drawing and the mouse
# mapping change; the board array is always a1 = 0 ... h8 = 63.
_flipped = False


def flip_board() -> None:
    """Turn the board around (the Flip Board button / Ctrl+F)."""
    global _flipped
    _flipped = not _flipped


def is_flipped() -> bool:
    return _flipped


def _screen_cell(square: int) -> tuple[int, int]:
    """(column, row) on screen of a square index; row 0 is the top row."""
    col, row = Board.file_of(square), BOARD_SIZE - 1 - Board.rank_of(square)  # rank 1 at the bottom
    if _flipped:
        col, row = BOARD_SIZE - 1 - col, BOARD_SIZE - 1 - row
    return col, row


def square_at(pos: tuple[float, float]) -> int | None:
    """Board square index under a window position, or None if it's off the board."""
    ox, oy = BOARD_ORIGIN
    x, y = pos[0] - ox, pos[1] - oy
    if not (0 <= x < BOARD_PX and 0 <= y < BOARD_PX):
        return None
    col = int(x // SQUARE_SIZE)
    row = int(y // SQUARE_SIZE)
    if _flipped:
        col, row = BOARD_SIZE - 1 - col, BOARD_SIZE - 1 - row
    return Board.index(col, BOARD_SIZE - 1 - row)


def square_rect(square: int) -> pygame.Rect:
    """Screen rectangle of a board square index (0 = a1, 63 = h8)."""
    ox, oy = BOARD_ORIGIN
    col, row = _screen_cell(square)
    return pygame.Rect(ox + col * SQUARE_SIZE, oy + row * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE)


def draw_pieces(screen: pygame.Surface, board: Board, hidden: int | None = None) -> None:
    """Draw every non-empty square of the board array, except the `hidden` square."""
    for square, piece in enumerate(board.squares):
        if piece != Piece.NONE and square != hidden:
            image = _piece_image(piece)
            screen.blit(image, image.get_rect(center=square_rect(square).center))


# --- Dragging pieces ---------------------------------------------------------
class Drag:
    """A piece currently held by the mouse."""

    def __init__(
        self, piece: int, origin: int, mouse: tuple[int, int], moves: list[Move]
    ) -> None:
        self.piece = piece
        self.origin = origin
        self.moves = moves  # the legal moves of this piece
        # Keep the point where the piece was grabbed under the cursor, so it
        # doesn't jump to centre itself on the mouse when picked up.
        centre = square_rect(origin).center
        self.offset = (centre[0] - mouse[0], centre[1] - mouse[1])

    def centre(self, mouse: tuple[int, int]) -> tuple[int, int]:
        """Where the held piece's centre is for a given mouse position."""
        return mouse[0] + self.offset[0], mouse[1] + self.offset[1]

    def target(self, mouse: tuple[int, int]) -> int | None:
        """The square the piece would land on: the one under its centre."""
        return square_at(self.centre(mouse))


def can_pick_up(board: Board, players: Players, square: int | None) -> bool:
    """Only the side to move's pieces can be picked up, and only by a human."""
    return (
        square is not None
        and board[square] != Piece.NONE
        and Piece.is_colour(board[square], board.side_to_move)
        and players.is_human(board.side_to_move)
    )


def start_drag(board: Board, players: Players, mouse: tuple[int, int]) -> Drag | None:
    """Pick up the piece under the mouse, if a human may move it."""
    square = square_at(mouse)
    if not can_pick_up(board, players, square):
        return None
    return Drag(board[square], square, mouse, board.moves_from(square))


class PromotionChoice:
    """A pawn dropped on the last rank, waiting for the player to pick a piece."""

    def __init__(self, moves: list[Move], colour: int) -> None:
        self.moves = moves  # the 4 promotion moves (same start and target)
        self.colour = colour
        target = moves[0].target
        # Stack the choices from the promotion square towards the middle of the board
        step = -8 if colour == Piece.WHITE else 8
        self.squares = [target + i * step for i in range(len(PROMOTION_CHOICES))]

    def choice_at(self, mouse: tuple[int, int]) -> Move | None:
        square = square_at(mouse)
        if square not in self.squares:
            return None
        wanted = PROMOTION_CHOICES[self.squares.index(square)]
        return next(m for m in self.moves if m.promotion_type == wanted)


def finish_drag(board: Board, drag: Drag, mouse: tuple[int, int]) -> PromotionChoice | None:
    """Drop the held piece onto the square under its centre, if that's a legal move.

    Illegal drops, drops off the board and drops back on the same square all
    leave the piece where it was. A pawn reaching the last rank returns a
    PromotionChoice for the player to pick the new piece.
    """
    target = drag.target(mouse)
    if board[drag.origin] != drag.piece:
        return None  # the board changed under us (e.g. from the console) - cancel
    moves = [m for m in drag.moves if m.target == target]
    if not moves:
        return None
    if moves[0].is_promotion:
        return PromotionChoice(moves, board.side_to_move)
    board.make_move(moves[0])
    return None


def draw_drag_highlights(screen: pygame.Surface, drag: Drag, mouse: tuple[int, int]) -> None:
    """Tint the square the piece came from and outline the square it would land on."""
    overlay = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
    overlay.fill(DRAG_FROM_HIGHLIGHT)
    screen.blit(overlay, square_rect(drag.origin))

    target = drag.target(mouse)
    if target is not None and target != drag.origin:
        outline = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(outline, DRAG_TARGET_OUTLINE, outline.get_rect(), DRAG_TARGET_WIDTH)
        screen.blit(outline, square_rect(target))


def draw_move_hints(screen: pygame.Surface, board: Board, drag: Drag) -> None:
    """Faded circle in the centre of every square the held piece may move to.

    On a square with a piece to capture, a dot would be hidden behind the
    piece, so a faded ring around it is drawn instead.
    """
    for target in {m.target for m in drag.moves}:
        hint = _capture_ring() if board[target] else _move_dot()
        screen.blit(hint, hint.get_rect(center=square_rect(target).center))


@cache
def _move_dot() -> pygame.Surface:
    size = MOVE_DOT_RADIUS * 2 + 2
    dot = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(dot, MOVE_DOT_COLOUR, (size // 2, size // 2), MOVE_DOT_RADIUS)
    return dot


@cache
def _capture_ring() -> pygame.Surface:
    ring = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
    centre = (SQUARE_SIZE // 2, SQUARE_SIZE // 2)
    pygame.draw.circle(ring, MOVE_DOT_COLOUR, centre, SQUARE_SIZE // 2, CAPTURE_RING_WIDTH)
    return ring


def _tint(screen: pygame.Surface, square: int, colour: tuple[int, int, int, int]) -> None:
    overlay = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
    overlay.fill(colour)
    screen.blit(overlay, square_rect(square))


def draw_game_highlights(screen: pygame.Surface, board: Board) -> None:
    """Tint the last move's squares, and the king's square if it's in check."""
    last = board.last_move
    if last:
        _tint(screen, last.start, LAST_MOVE_HIGHLIGHT)
        _tint(screen, last.target, LAST_MOVE_HIGHLIGHT)
    if board.in_check():
        king = board.squares.index(board.side_to_move | Piece.KING)
        _tint(screen, king, CHECK_HIGHLIGHT)


def draw_promotion_picker(
    screen: pygame.Surface, choice: PromotionChoice, mouse: tuple[int, int]
) -> None:
    """Darken the board and show the four pieces a pawn can promote to."""
    ox, oy = BOARD_ORIGIN
    dim = pygame.Surface((BOARD_PX, BOARD_PX), pygame.SRCALPHA)
    dim.fill(PICKER_DIM)
    screen.blit(dim, (ox, oy))

    hovered = square_at(mouse)
    for square, kind in zip(choice.squares, PROMOTION_CHOICES):
        rect = square_rect(square)
        colour = PICKER_HOVER if square == hovered else PICKER_BG
        pygame.draw.rect(screen, colour, rect, border_radius=SQUARE_SIZE // 10)
        image = _piece_image(choice.colour | kind)
        screen.blit(image, image.get_rect(center=rect.center))


def status_text(board: Board) -> str:
    """Text for above the board: check or the result. Empty during normal play,
    when the turn indicator circle shows whose move it is."""
    status = board.status()
    if status == "checkmate":
        winner = "Black" if board.side_to_move == Piece.WHITE else "White"
        return f"Checkmate \u2014 {winner} wins"
    if status != "playing":
        return f"Draw \u2014 {status}"
    return "Check" if board.in_check() else ""


@cache
def _count_image(count: int) -> pygame.Surface:
    """The "×3" drawn after a captured piece's icon."""
    font = pygame.font.SysFont("dejavusans,arial,helvetica", CAPTURED_COUNT_FONT_SIZE)
    return font.render(f"\u00d7{count}", True, LABEL_COLOR)


def draw_captured(screen: pygame.Surface, board: Board) -> None:
    """The pieces captured so far (up to the position shown), as icons in a line
    just above the board: white pieces from the board's left edge, black pieces
    up to its right edge. Several of a kind show once with a count ("<pawn>×3")."""
    ox, oy = BOARD_ORIGIN
    centre_y = oy - BORDER_WIDTH - CAPTURED_GAP - CAPTURED_ICON_SIZE // 2
    for colour, edge, from_right in ((Piece.WHITE, ox, False),
                                     (Piece.BLACK, ox + BOARD_PX, True)):
        images = []  # (surface, space after it)
        for piece, count in captured_counts(board, colour):
            images.append([_captured_icon(piece, CAPTURED_ICON_SIZE), 0])
            if count > 1:
                images.append([_count_image(count), 0])
            images[-1][1] = CAPTURED_ICON_SIZE // 4  # between kinds
        if not images:
            continue
        images[-1][1] = 0
        x = edge - sum(image.get_width() + space for image, space in images) if from_right else edge
        for image, space in images:
            screen.blit(image, image.get_rect(midleft=(x, centre_y)))
            x += image.get_width() + space


def draw_status(screen: pygame.Surface, board: Board, font: pygame.font.Font) -> None:
    """One line above the board for check, checkmate or a draw."""
    message = status_text(board)
    if not message:
        return
    text = font.render(message, True, STATUS_COLOR)
    ox, oy = BOARD_ORIGIN
    centre = (ox + BOARD_PX // 2, (oy - BORDER_WIDTH) // 2)
    screen.blit(text, text.get_rect(center=centre))


def draw_turn_indicator(screen: pygame.Surface, board: Board) -> None:
    """Small circle in the side to move's colour, just outside the top-right
    corner of the board. Hidden once the game is over."""
    if board.is_game_over():
        return
    image = _turn_circle(board.side_to_move)
    ox, oy = BOARD_ORIGIN
    corner = (ox + BOARD_PX + BORDER_WIDTH, oy)  # outer top-right of the frame
    centre = (corner[0] + TURN_GAP + TURN_RADIUS, corner[1] + TURN_RADIUS)
    screen.blit(image, image.get_rect(center=centre))


@cache
def _turn_circle(colour: int) -> pygame.Surface:
    fill, outline = TURN_COLOURS[colour]
    size = TURN_RADIUS * 2 + 4
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    centre = (size // 2, size // 2)
    pygame.draw.aacircle(surface, outline, centre, TURN_RADIUS)
    pygame.draw.aacircle(surface, fill, centre, TURN_RADIUS - TURN_OUTLINE)
    return surface


class PlayerMenus:
    """Who plays each side, chosen from a dropdown beside that side's end of the
    board (Black at the top unless the board is flipped). The options are Human
    and every engine file in engines/, read again each time a menu opens."""

    def __init__(self, font: pygame.font.Font) -> None:
        ox, oy = BOARD_ORIGIN
        height = round(font.get_linesize() * 1.45 * 1.3)  # same as the panel's buttons
        x = ox + BOARD_PX + PANEL_GAP

        def box(row: int) -> pygame.Rect:
            centre_y = oy + row * SQUARE_SIZE + SQUARE_SIZE // 2
            return pygame.Rect(x, centre_y - height // 2, PANEL_WIDTH, height)

        self.top = Dropdown(box(0), font, opens_up=False)  # opens down over the move list
        self.bottom = Dropdown(box(BOARD_SIZE - 1), font, opens_up=True)  # opens up

    def sides(self) -> tuple[tuple[Dropdown, int], tuple[Dropdown, int]]:
        """(menu, colour) for the top and bottom menus, following the board's flip."""
        top, bottom = (Piece.WHITE, Piece.BLACK) if _flipped else (Piece.BLACK, Piece.WHITE)
        return (self.top, top), (self.bottom, bottom)

    @staticmethod
    def options() -> list[tuple[str, str]]:
        """("human", "Human"), then ("stockfish", "Stockfish") ... per engine file."""
        return [("human", "Human")] + [
            (name, name.replace("_", " ").title()) for name in available_engines()
        ]

    def is_open(self) -> bool:
        return self.top.is_open or self.bottom.is_open

    def close(self) -> None:
        self.top.close()
        self.bottom.close()

    def is_clickable(self, pos) -> bool:
        return self.top.is_clickable(pos) or self.bottom.is_clickable(pos)

    def handle_click(self, players: Players, pos) -> bool:
        """Open, choose from or close a menu. True if the click was used here
        (while a menu is open, every click is: clicking elsewhere closes it)."""
        for menu, colour in self.sides():
            if menu.is_open:
                choice = menu.option_at(pos)
                menu.close()
                if choice is not None:
                    set_player(players, colour, choice)
                return True
        for menu, _ in self.sides():
            if menu.rect.collidepoint(pos):
                menu.open_with(self.options())
                return True
        return False

    def draw(self, screen: pygame.Surface, board: Board, players: Players,
             evals: EvalHistory, mouse) -> None:
        """The two closed boxes ("Black   Stockfish  v"), each engine's
        evaluation of the position shown (looked up in `evals`, so browsing
        back through the game shows the evaluations from then)."""
        for menu, colour in self.sides():
            menu.draw_box(screen, mouse, colour_name(colour), players.label(colour))
        for (menu, colour), above in zip(self.sides(), (True, False)):
            value = None if players.is_human(colour) else evals.lookup(board, colour)
            self._draw_eval(screen, board, value, menu, above=above)

    @staticmethod
    def _draw_eval(screen: pygame.Surface, board: Board, evaluation, menu: Dropdown,
                   above: bool) -> None:
        """An engine's `eval` ("Eval  +1.00"), right-aligned just above the top
        menu or just below the bottom one. Nothing for humans or engines without one.
        On checkmate it shows +∞ (White won) or -∞ (Black won): no engine is asked
        to move once the game is over, so its own `eval` would be out of date."""
        if evaluation is None:
            return
        if board.status() == "checkmate":
            evaluation = -math.inf if board.side_to_move == Piece.WHITE else math.inf
        font = menu.font
        label = font.render("Eval", True, NUMBER_COLOUR)
        value = font.render(format_eval(evaluation), True, BUTTON_TEXT)  # "+1.00", "+∞"
        gap = EVAL_GAP
        y = menu.rect.top - gap - value.get_height() if above else menu.rect.bottom + gap
        value_rect = value.get_rect(topright=(menu.rect.right - menu.pad * 2, y))
        screen.blit(value, value_rect)
        screen.blit(label, label.get_rect(topright=(value_rect.left - menu.pad * 3, y)))

    def draw_open_list(self, screen: pygame.Surface, players: Players, mouse) -> None:
        """The open menu's list, if any: drawn last, on top of everything."""
        for menu, colour in self.sides():
            if menu.is_open:
                menu.draw_list(screen, mouse, players.source(colour) or "human")


def set_player(players: Players, colour: int, choice: str) -> None:
    """Hand a side to a human ("human") or to the engine in engines/<choice>.py.
    The file is loaded fresh, so choosing an engine again picks up your edits.
    If it fails to load, the error is printed and the side is left as it was."""
    try:
        players.set(colour, None if choice == "human" else choice)
    except Exception:
        import traceback

        print(f"\nCould not load engines/{choice}.py:")
        traceback.print_exc()
        return
    print(f"\n{colour_name(colour)} is now played by {players.label(colour)}")


def analysis_panel_rect(font: pygame.font.Font) -> pygame.Rect:
    """Where the engine analysis box goes: right of the board, from its second
    row down, as tall as the box needs for `font`."""
    ox, oy = BOARD_ORIGIN
    return pygame.Rect(ox + BOARD_PX + PANEL_GAP, oy + SQUARE_SIZE,
                       PANEL_WIDTH, AnalysisPanel.height_for(font))


def move_panel_rect(font: pygame.font.Font, with_analysis: bool = False) -> pygame.Rect:
    """Where the move list goes: right of the board, down to the top of its
    last row (the player menus sit beside the first and last rows). It starts
    at the board's second row, or under the analysis box when that's shown."""
    ox, oy = BOARD_ORIGIN
    top = oy + SQUARE_SIZE
    if with_analysis:
        top = analysis_panel_rect(font).bottom + PANEL_SPACING
    return pygame.Rect(ox + BOARD_PX + PANEL_GAP, top,
                       PANEL_WIDTH, oy + (BOARD_SIZE - 1) * SQUARE_SIZE - top)


def engine_playing(players: Players) -> bool:
    """Is either side played by an engine? (Only then is there analysis to show.)"""
    return not (players.is_human(Piece.WHITE) and players.is_human(Piece.BLACK))


def save_pgn(board: Board, players: Players, panel: MovePanel | None = None):
    """Save the game to games/ as PGN, report it in the terminal and on the button."""
    try:
        path = save_game(board, players.label(Piece.WHITE), players.label(Piece.BLACK))
    except OSError as error:
        print(f"\nCould not save the game: {error}")
        if panel:
            panel.show_message("Save failed", ok=False)
        return None
    print(f"\nGame saved to {path}")
    if panel:
        panel.show_message("Saved")
    return path


def new_game(board: Board) -> None:
    """Back to the starting position. load_fen clears the move history and the
    remembered moves, so the move list empties too. Players stay as they are."""
    board.load_fen(STARTING_FEN)


def draw_held_piece(screen: pygame.Surface, drag: Drag, mouse: tuple[int, int]) -> None:
    """Draw the held piece following the mouse, on top of everything else."""
    image = _piece_image(drag.piece)
    screen.blit(image, image.get_rect(center=drag.centre(mouse)))


_cursor = None  # the system cursor currently shown


def update_cursor(board: Board, players: Players, drag: Drag | None, mouse: tuple[int, int],
                  panel: MovePanel | None = None, menus: PlayerMenus | None = None) -> None:
    """Hand cursor over pieces, while dragging and over the move list's buttons
    and moves and the player menus; normal arrow elsewhere."""
    square = square_at(mouse)
    menu_open = menus is not None and menus.is_open()
    over_piece = can_pick_up(board, players, square) and not menu_open
    over_panel = (panel is not None and panel.is_clickable(board, mouse) and not menu_open) or (
        menus is not None and menus.is_clickable(mouse))
    wanted = pygame.SYSTEM_CURSOR_HAND if drag or over_piece or over_panel else pygame.SYSTEM_CURSOR_ARROW
    global _cursor
    if wanted != _cursor:  # only call into SDL when it actually changes
        try:
            pygame.mouse.set_cursor(wanted)
        except pygame.error:
            pass  # platform has no system cursors: keep the default one
        _cursor = wanted


def draw_coordinates(screen: pygame.Surface, font: pygame.font.Font) -> None:
    """Draw rank numbers left of the board and file letters below it."""
    ox, oy = BOARD_ORIGIN
    gap = BORDER_WIDTH + MARGIN // 2  # centre of the margin strip

    for i in range(BOARD_SIZE):
        # Ranks: 8 at the top down to 1 at the bottom (1 at the top if flipped)
        text = font.render(RANKS[i if _flipped else BOARD_SIZE - 1 - i], True, LABEL_COLOR)
        center = (ox - gap + BORDER_WIDTH // 2, oy + i * SQUARE_SIZE + SQUARE_SIZE // 2)
        screen.blit(text, text.get_rect(center=center))

        # Files: a on the left to h on the right (h to a if flipped)
        text = font.render(FILES[BOARD_SIZE - 1 - i if _flipped else i], True, LABEL_COLOR)
        center = (ox + i * SQUARE_SIZE + SQUARE_SIZE // 2, oy + BOARD_PX + gap - BORDER_WIDTH // 2)
        screen.blit(text, text.get_rect(center=center))


# Keys that step through the game shown in the move list
BROWSE_KEYS = {
    pygame.K_LEFT: Board.go_back,
    pygame.K_RIGHT: Board.go_forward,
    pygame.K_HOME: lambda board: board.go_to(0),
    pygame.K_END: lambda board: board.go_to(len(board.game_moves)),
}


def main(white: str | None = None, black: str | None = None, game: PgnGame | None = None) -> None:
    """Run the game. `white` / `black` name an engine in engines/ to play that
    side; None (the default) means a human plays it with the mouse. `game` (from
    read_pgn_file) is loaded instead of the starting position, showing its end."""

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Chess")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("dejavusans,arial,helvetica", LABEL_FONT_SIZE)

    board = Board()
    board.load_fen(STARTING_FEN)
    if game is not None:
        load_game(board, game)

    players = Players()
    players.set(Piece.WHITE, white)
    players.set(Piece.BLACK, black)
    evals = EvalHistory()  # each engine's evaluation per position, for browsing
    analysis = AnalysisHistory()  # each engine's search info per position, for the analysis box
    engine_runner = EngineRunner(evals, analysis)  # thinks for engine players in the background

    start_console(board, players)  # live Python prompt in the terminal (see CONSOLE.md)

    status_font = pygame.font.SysFont("dejavusans,arial,helvetica", STATUS_FONT_SIZE)
    move_font = pygame.font.SysFont("dejavusans,arial,helvetica", MOVE_FONT_SIZE)
    menus = PlayerMenus(move_font)  # who plays each side: Human or an engine
    panel = MovePanel(move_panel_rect(move_font), move_font)  # move list, back/forward, Save PGN, Flip Board, New Game
    analysis_panel = AnalysisPanel(analysis_panel_rect(move_font), move_font)  # engine depth, positions, time, best line
    show_analysis = True  # the Show/Hide Analysis button

    drag: Drag | None = None  # the piece being dragged, if any
    promotion: PromotionChoice | None = None  # waiting for a promotion piece to be picked

    running = True
    while running:
        poll_debug_request()  # stops here in pdb if debug() was typed in the console
        # The analysis box shows only when an engine plays and it's switched on;
        # otherwise the move list takes its original, full height and Save PGN
        # its full width (no Show/Hide Analysis button with two humans)
        with_engine = engine_playing(players)
        analysis_shown = with_engine and show_analysis
        panel.configure(move_panel_rect(move_font, analysis_shown),
                        toggle=with_engine, analysis_on=show_analysis)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                if menus.is_open():
                    menus.close()  # Esc closes an open player menu
                elif promotion:
                    promotion = None  # Esc cancels a promotion choice
                else:
                    running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_z and event.mod & pygame.KMOD_CTRL:
                drag = promotion = None
                take_back(board, players)  # Ctrl+Z: back to the last human turn
            elif event.type == pygame.KEYDOWN and event.key in BROWSE_KEYS:
                drag = promotion = None
                BROWSE_KEYS[event.key](board)  # step through the game's moves
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_s and event.mod & pygame.KMOD_CTRL:
                save_pgn(board, players, panel)  # Ctrl+S: same as the Save PGN button
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_f and event.mod & pygame.KMOD_CTRL:
                drag = None  # a held piece would jump: drop it back
                flip_board()  # Ctrl+F: same as the Flip Board button
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_n and event.mod & pygame.KMOD_CTRL:
                drag = promotion = None
                new_game(board)  # Ctrl+N: same as the New Game button
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT
                  and not promotion and not drag and menus.handle_click(players, event.pos)):
                pass  # a player menu was opened, used or closed
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_RIGHT and menus.is_open():
                menus.close()
            elif event.type == pygame.MOUSEWHEEL:
                panel.handle_event(event, board)  # scrolls the move list
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT and not promotion and panel.contains(event.pos):
                action = panel.handle_event(event, board)
                if action == "save":
                    save_pgn(board, players, panel)
                elif action == "analysis":
                    show_analysis = not show_analysis  # takes effect next frame
                elif action == "flip":
                    drag = None
                    flip_board()
                elif action == "new game":
                    drag = None
                    new_game(board)
                elif action == "navigate":
                    drag = None
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                if promotion:
                    move = promotion.choice_at(event.pos)
                    if move and board[move.start] == Piece.PAWN | promotion.colour:
                        board.make_move(move)
                    promotion = None  # clicking anywhere else cancels
                else:
                    drag = start_drag(board, players, event.pos)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == pygame.BUTTON_LEFT:
                if drag:
                    promotion = finish_drag(board, drag, event.pos)
                    drag = None
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_RIGHT:
                drag = promotion = None  # right-click cancels: the piece goes back
            elif event.type == pygame.WINDOWFOCUSLOST:
                drag = None  # e.g. alt-tab mid-drag: don't leave a piece stuck to the mouse

        engine_move = engine_runner.update(board, players)  # None until an engine is ready
        if engine_move:
            board.make_move(engine_move)

        mouse = pygame.mouse.get_pos()
        update_cursor(board, players, drag, mouse, panel, menus)

        draw_background(screen)
        draw_board(screen)
        draw_coordinates(screen, font)
        draw_status(screen, board, status_font)
        draw_captured(screen, board)
        draw_turn_indicator(screen, board)
        menus.draw(screen, board, players, evals, mouse)
        panel.draw(screen, board, mouse)
        if analysis_shown:
            analysis_panel.draw(screen, board, analysis)
        draw_game_highlights(screen, board)
        if drag:
            draw_drag_highlights(screen, drag, mouse)
        draw_pieces(screen, board, hidden=drag.origin if drag else None)
        if drag:
            draw_move_hints(screen, board, drag)
            draw_held_piece(screen, drag, mouse)
        if promotion:
            draw_promotion_picker(screen, promotion, mouse)
        menus.draw_open_list(screen, players, mouse)
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()


def parse_args():
    import argparse

    engines = available_engines()
    parser = argparse.ArgumentParser(
        description="Chess board. Each side is played by a human (mouse) unless an engine is given.",
        epilog="engines available: " + (", ".join(engines) or "none") + "  (files in engines/)",
    )
    parser.add_argument("--white", metavar="ENGINE", choices=engines, help="engine to play White")
    parser.add_argument("--black", metavar="ENGINE", choices=engines, help="engine to play Black")
    parser.add_argument("--pgn", metavar="FILE", help="load the (first) game in a PGN file")
    args = parser.parse_args()

    args.game = None
    if args.pgn:
        try:
            args.game = read_pgn_file(args.pgn)
        except (OSError, ValueError) as error:
            parser.error(f"could not load {args.pgn}: {error}")
        tags = args.game.headers
        print(f"Loaded {args.pgn}: {tags.get('White', '?')} vs {tags.get('Black', '?')}, "
              f"{len(args.game.moves)} moves, result {args.game.result}")
    return args


if __name__ == "__main__":
    args = parse_args()
    exit_code = 0
    try:
        main(white=args.white, black=args.black, game=args.game)
    except KeyboardInterrupt:  # Ctrl-C in the terminal
        exit_code = 130
    except Exception:
        import traceback

        traceback.print_exc()  # show the crash, then still exit cleanly
        exit_code = 1
    finally:
        shutdown_console(exit_code)  # stop the console and restore the terminal
