"""Chess GUI - a window that displays the chessboard on a dark background."""

import os
from functools import cache

import pygame

from board import STARTING_FEN, Board
from console import poll_debug_request, shutdown_console, start_console
from piece import Piece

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
BOARD_ORIGIN = ((WINDOW_WIDTH//2)-(BOARD_PX//2),(WINDOW_HEIGHT//2)-(BOARD_PX//2) )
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


def square_at(pos: tuple[float, float]) -> int | None:
    """Board square index under a window position, or None if it's off the board."""
    ox, oy = BOARD_ORIGIN
    x, y = pos[0] - ox, pos[1] - oy
    if not (0 <= x < BOARD_PX and 0 <= y < BOARD_PX):
        return None
    col = int(x // SQUARE_SIZE)
    row = int(y // SQUARE_SIZE)
    return Board.index(col, BOARD_SIZE - 1 - row)


def square_rect(square: int) -> pygame.Rect:
    """Screen rectangle of a board square index (0 = a1, 63 = h8)."""
    ox, oy = BOARD_ORIGIN
    col = Board.file_of(square)
    row = BOARD_SIZE - 1 - Board.rank_of(square)  # rank 1 is drawn at the bottom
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

    def __init__(self, piece: int, origin: int, mouse: tuple[int, int]) -> None:
        self.piece = piece
        self.origin = origin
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


def start_drag(board: Board, mouse: tuple[int, int]) -> Drag | None:
    """Pick up the piece under the mouse, if there is one."""
    square = square_at(mouse)
    if square is None or board[square] == Piece.NONE:
        return None
    return Drag(board[square], square, mouse)


def finish_drag(board: Board, drag: Drag, mouse: tuple[int, int]) -> None:
    """Drop the held piece onto the square under its centre.

    Dropping off the board, or back on its own square, leaves it where it was.
    There are no chess rules yet: any piece can go to any square, and a piece
    already there is replaced (captured).
    """
    target = drag.target(mouse)
    if target is None or target == drag.origin:
        return
    if board[drag.origin] != drag.piece:
        return  # the board changed under us (e.g. from the console) - cancel
    board[target] = drag.piece
    board[drag.origin] = Piece.NONE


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


def draw_held_piece(screen: pygame.Surface, drag: Drag, mouse: tuple[int, int]) -> None:
    """Draw the held piece following the mouse, on top of everything else."""
    image = _piece_image(drag.piece)
    screen.blit(image, image.get_rect(center=drag.centre(mouse)))


_cursor = None  # the system cursor currently shown


def update_cursor(board: Board, drag: Drag | None, mouse: tuple[int, int]) -> None:
    """Hand cursor over pieces and while dragging; normal arrow elsewhere."""
    square = square_at(mouse)
    over_piece = square is not None and board[square] != Piece.NONE
    wanted = pygame.SYSTEM_CURSOR_HAND if drag or over_piece else pygame.SYSTEM_CURSOR_ARROW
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
        # Ranks: 8 at the top down to 1 at the bottom
        text = font.render(RANKS[BOARD_SIZE - 1 - i], True, LABEL_COLOR)
        center = (ox - gap + BORDER_WIDTH // 2, oy + i * SQUARE_SIZE + SQUARE_SIZE // 2)
        screen.blit(text, text.get_rect(center=center))

        # Files: a on the left to h on the right
        text = font.render(FILES[i], True, LABEL_COLOR)
        center = (ox + i * SQUARE_SIZE + SQUARE_SIZE // 2, oy + BOARD_PX + gap - BORDER_WIDTH // 2)
        screen.blit(text, text.get_rect(center=center))


def main() -> None:

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Chess")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("dejavusans,arial,helvetica", LABEL_FONT_SIZE)

    board = Board()
    board.load_fen(STARTING_FEN)
    start_console(board)  # live Python prompt in the terminal (see CONSOLE.md)

    drag: Drag | None = None  # the piece being dragged, if any

    running = True
    while running:
        poll_debug_request()  # stops here in pdb if debug() was typed in the console
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                drag = start_drag(board, event.pos)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == pygame.BUTTON_LEFT:
                if drag:
                    finish_drag(board, drag, event.pos)
                    drag = None
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_RIGHT:
                drag = None  # right-click cancels a drag: the piece goes back
            elif event.type == pygame.WINDOWFOCUSLOST:
                drag = None  # e.g. alt-tab mid-drag: don't leave a piece stuck to the mouse

        mouse = pygame.mouse.get_pos()
        update_cursor(board, drag, mouse)

        draw_background(screen)
        draw_board(screen)
        draw_coordinates(screen, font)
        if drag:
            draw_drag_highlights(screen, drag, mouse)
        draw_pieces(screen, board, hidden=drag.origin if drag else None)
        if drag:
            draw_held_piece(screen, drag, mouse)
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()


if __name__ == "__main__":
    exit_code = 0
    try:
        main()
    except KeyboardInterrupt:  # Ctrl-C in the terminal
        exit_code = 130
    except Exception:
        import traceback

        traceback.print_exc()  # show the crash, then still exit cleanly
        exit_code = 1
    finally:
        shutdown_console(exit_code)  # stop the console and restore the terminal
