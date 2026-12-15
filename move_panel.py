"""The move list beside the board: a scrollable list of the game's moves in
SAN, back / forward buttons to step through them, and a Save PGN button.

The panel never keeps its own copy of the game: it reads board.game_moves and
board.ply every frame, and steps through the game with board.go_back(),
go_forward() and go_to(). So moves made from the console or by an engine show
up here too.

    panel = MovePanel(rect, font)
    panel.configure(rect, toggle=True, analysis_on=True)  # each frame: size, Analysis button
    action = panel.handle_event(event, board)   # None, "navigate", "save", "analysis",
                                                # "flip" or "new game"
    panel.draw(screen, board, mouse)
"""

from __future__ import annotations

import time
from functools import lru_cache

import pygame

from board import Board
from pgn import move_to_san

# Colours
PANEL_BG = (36, 37, 40)
PANEL_BORDER = (58, 59, 64)
ROW_STRIPE = (41, 42, 46)  # every other row, to make the list easier to follow
NUMBER_COLOUR = (120, 122, 128)
MOVE_COLOUR = (215, 217, 222)
FUTURE_COLOUR = (115, 117, 123)  # moves after the position shown (while browsing)
CURRENT_BG = (214, 170, 60)  # the move that led to the position shown
CURRENT_TEXT = (26, 26, 28)
HOVER_BG = (60, 61, 67)
BUTTON_BG = (52, 53, 58)
BUTTON_HOVER = (68, 69, 75)
BUTTON_TEXT = (215, 217, 222)
BUTTON_DISABLED = (95, 97, 103)
SCROLLBAR = (85, 87, 93)
SAVED_COLOUR = (120, 190, 120)
FAILED_COLOUR = (220, 110, 100)

SAVED_MESSAGE_SECONDS = 2.0  # how long "Saved" shows on the button


@lru_cache(maxsize=4096)
def _text(font: pygame.font.Font, text: str, colour: tuple[int, int, int]) -> pygame.Surface:
    return font.render(text, True, colour)


class MovePanel:
    def __init__(self, rect: pygame.Rect, font: pygame.font.Font) -> None:
        self.font = font
        self.row_height = round(font.get_linesize() * 1.45)
        self.radius = max(4, self.row_height // 6)
        self.pad = max(4, self.row_height // 5)
        self.analysis_on = True  # what the Analysis button says (main keeps the state)
        self._layout(rect, toggle=False)

        self.scroll = 0  # pixels scrolled down from the top of the list
        self._seen = None  # (ply, number of moves) last frame, to follow changes
        self._message: tuple[str, tuple, float] | None = None  # save feedback

        # SAN for each move, updated incrementally as the game changes
        self._san_start = None
        self._san_moves: list = []
        self._sans: list[str] = []
        self._san_board: Board | None = None

    # --- Layout ------------------------------------------------------------
    def _layout(self, rect: pygame.Rect, toggle: bool) -> None:
        """Place everything in `rect`, top to bottom: move list, [back] [forward],
        [Save PGN] (shared with [Show/Hide Analysis] if `toggle`), [Flip Board],
        [New Game]. Without the toggle it's the original layout."""
        self.rect = pygame.Rect(rect)
        self.toggle = toggle
        pad = self.pad
        button_height = round(self.row_height * 1.3)
        step = button_height + pad * 2  # one button plus the gap above it
        half = (self.rect.w - pad * 2) // 2  # two buttons side by side
        self.new_game_rect = pygame.Rect(self.rect.x, self.rect.bottom - button_height,
                                         self.rect.w, button_height)
        self.flip_rect = self.new_game_rect.move(0, -step)
        self.save_rect = self.flip_rect.move(0, -step)
        self.analysis_rect = None
        if toggle:
            self.analysis_rect = pygame.Rect(self.rect.right - half, self.save_rect.y, half, button_height)
            self.save_rect.w = half
        nav_y = self.save_rect.y - pad * 2 - button_height
        self.back_rect = pygame.Rect(self.rect.x, nav_y, half, button_height)
        self.forward_rect = pygame.Rect(self.rect.right - half, nav_y, half, button_height)
        self.list_rect = pygame.Rect(self.rect.x, self.rect.y, self.rect.w, nav_y - pad * 2 - self.rect.y)
        inner = self.list_rect.inflate(-2 * pad, -2 * pad)
        self.rows_rect = inner  # where rows are drawn (inside the frame)

        # Columns: move number, White's move, Black's move
        number_w = round(inner.w * 0.22)
        move_w = (inner.w - number_w) // 2
        self.columns = (
            (inner.x, number_w),
            (inner.x + number_w, move_w),
            (inner.x + number_w + move_w, move_w),
        )

    def configure(self, rect: pygame.Rect, toggle: bool, analysis_on: bool) -> None:
        """Call each frame: the panel's area, whether the Show/Hide Analysis
        button is there (beside Save PGN), and which way it reads. Re-lays out
        only when something changed; the scroll position and SAN are kept."""
        self.analysis_on = analysis_on
        if pygame.Rect(rect) != self.rect or toggle != self.toggle:
            self._layout(rect, toggle)
            self._seen = None  # bring the current move into view in the new size

    # --- The game's moves ------------------------------------------------
    def _update_sans(self, board: Board) -> list[str]:
        """SAN of every move in the game; only new moves are worked out."""
        moves = board.game_moves
        if self._san_start != board.start_fen:
            self._san_start = board.start_fen
            self._san_board = Board.from_fen(board.start_fen)
            self._san_moves, self._sans = [], []
        same = 0
        limit = min(len(moves), len(self._san_moves))
        while same < limit and moves[same] == self._san_moves[same]:
            same += 1
        while len(self._san_moves) > same:  # the game changed: forget the old line
            self._san_board.unmake_move()
            self._san_moves.pop()
            self._sans.pop()
        for move in moves[same:]:
            self._sans.append(move_to_san(self._san_board, move))
            self._san_board.make_move(move)
            self._san_moves.append(move)
        return self._sans

    @staticmethod
    def _first_white(board: Board) -> bool:
        """Does the game start with White to move? (If not, row 1 has an empty
        White cell, like "12. ... Nf6".)"""
        return board.start_fen.split()[1] == "w"

    def _cell_rect(self, slot: int) -> pygame.Rect:
        """Screen rectangle of a move cell (slot = ply + first slot), unclipped."""
        row, col = divmod(slot, 2)
        x, w = self.columns[1 + col]
        y = self.rows_rect.y + row * self.row_height - self.scroll
        return pygame.Rect(x, y, w, self.row_height)

    def _ply_at(self, board: Board, mouse) -> int | None:
        """Index of the move under the mouse in the list, or None."""
        if not self.rows_rect.collidepoint(mouse):
            return None
        first = 0 if self._first_white(board) else 1
        for index in range(len(self._sans)):
            if self._cell_rect(index + first).collidepoint(mouse):
                return index
        return None

    def _max_scroll(self) -> int:
        first = 0 if self._san_start is None or self._san_start.split()[1] == "w" else 1
        rows = (len(self._sans) + first + 1) // 2
        return max(0, rows * self.row_height - self.rows_rect.h)

    def _follow(self, board: Board) -> None:
        """When the game moves on (or is browsed), scroll the current move into view."""
        seen = (board.ply, len(self._sans))
        if seen == self._seen:
            return
        self._seen = seen
        if board.ply == 0:
            self.scroll = 0
            return
        first = 0 if self._first_white(board) else 1
        cell = self._cell_rect(board.ply - 1 + first)
        if cell.top < self.rows_rect.top:
            self.scroll -= self.rows_rect.top - cell.top
        elif cell.bottom > self.rows_rect.bottom:
            self.scroll += cell.bottom - self.rows_rect.bottom
        self.scroll = max(0, min(self.scroll, self._max_scroll()))

    # --- Input -------------------------------------------------------------
    def is_clickable(self, board: Board, mouse) -> bool:
        """Is there something to click under the mouse (for the hand cursor)?"""
        return (
            self._ply_at(board, mouse) is not None
            or (self.back_rect.collidepoint(mouse) and board.ply > 0)
            or (self.forward_rect.collidepoint(mouse) and board.browsing)
            or self.save_rect.collidepoint(mouse)
            or (self.analysis_rect is not None and self.analysis_rect.collidepoint(mouse))
            or self.flip_rect.collidepoint(mouse)
            or self.new_game_rect.collidepoint(mouse)
        )

    def handle_event(self, event: pygame.event.Event, board: Board) -> str | None:
        """React to the mouse. Returns "navigate" if the board was stepped to
        another position, or "save" / "analysis" / "flip" / "new game" for the
        Save PGN, Show/Hide Analysis, Flip Board and New Game buttons, otherwise None."""
        if event.type == pygame.MOUSEWHEEL:
            if self.list_rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll -= event.y * self.row_height
                self.scroll = max(0, min(self.scroll, self._max_scroll()))
            return None
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != pygame.BUTTON_LEFT:
            return None
        if self.back_rect.collidepoint(event.pos):
            return "navigate" if board.go_back() else None
        if self.forward_rect.collidepoint(event.pos):
            return "navigate" if board.go_forward() else None
        if self.save_rect.collidepoint(event.pos):
            return "save"
        if self.analysis_rect is not None and self.analysis_rect.collidepoint(event.pos):
            return "analysis"
        if self.flip_rect.collidepoint(event.pos):
            return "flip"
        if self.new_game_rect.collidepoint(event.pos):
            return "new game"
        index = self._ply_at(board, event.pos)
        if index is not None:
            board.go_to(index + 1)  # show the position after that move
            return "navigate"
        return None

    def contains(self, pos) -> bool:
        return self.rect.collidepoint(pos)

    def show_message(self, text: str, ok: bool = True) -> None:
        """Briefly show `text` on the Save button (e.g. "Saved")."""
        colour = SAVED_COLOUR if ok else FAILED_COLOUR
        self._message = (text, colour, time.monotonic() + SAVED_MESSAGE_SECONDS)

    # --- Drawing -----------------------------------------------------------
    def draw(self, screen: pygame.Surface, board: Board, mouse) -> None:
        sans = self._update_sans(board)
        self._follow(board)
        self.scroll = max(0, min(self.scroll, self._max_scroll()))

        pygame.draw.rect(screen, PANEL_BG, self.list_rect, border_radius=self.radius)
        pygame.draw.rect(screen, PANEL_BORDER, self.list_rect, 1, border_radius=self.radius)
        self._draw_rows(screen, board, sans, mouse)
        self._draw_scrollbar(screen)

        self._draw_button(screen, self.back_rect, mouse, board.ply > 0, arrow=-1)
        self._draw_button(screen, self.forward_rect, mouse, board.browsing, arrow=1)
        self._draw_save_button(screen, mouse)
        if self.analysis_rect is not None:
            label = "Hide Analysis" if self.analysis_on else "Show Analysis"
            self._draw_text_button(screen, self.analysis_rect, mouse, label)
        self._draw_text_button(screen, self.flip_rect, mouse, "Flip Board")
        self._draw_text_button(screen, self.new_game_rect, mouse, "New Game")

    def _draw_rows(self, screen, board: Board, sans: list[str], mouse) -> None:
        area = self.rows_rect
        if not sans:
            text = _text(self.font, "No moves yet", NUMBER_COLOUR)
            screen.blit(text, text.get_rect(midtop=(area.centerx, area.y + self.pad)))
            return

        previous_clip = screen.get_clip()
        screen.set_clip(area)
        first = 0 if self._first_white(board) else 1
        start_number = int(board.start_fen.split()[5]) if len(board.start_fen.split()) > 5 else 1
        rows = (len(sans) + first + 1) // 2
        top_row = self.scroll // self.row_height
        visible = area.h // self.row_height + 2
        hovered = self._ply_at(board, mouse)

        for row in range(top_row, min(rows, top_row + visible)):
            y = area.y + row * self.row_height - self.scroll
            if row % 2:
                pygame.draw.rect(screen, ROW_STRIPE, (area.x, y, area.w, self.row_height))
            number = _text(self.font, f"{start_number + row}.", NUMBER_COLOUR)
            x, w = self.columns[0]
            screen.blit(number, number.get_rect(midright=(x + w - self.pad, y + self.row_height // 2)))

            for col in (0, 1):
                index = row * 2 + col - first
                if not 0 <= index < len(sans):
                    continue
                cell = self._cell_rect(row * 2 + col).inflate(-self.pad, -self.pad // 2)
                if index == board.ply - 1:
                    pygame.draw.rect(screen, CURRENT_BG, cell, border_radius=self.radius)
                    colour = CURRENT_TEXT
                else:
                    if index == hovered:
                        pygame.draw.rect(screen, HOVER_BG, cell, border_radius=self.radius)
                    colour = FUTURE_COLOUR if index >= board.ply else MOVE_COLOUR
                text = _text(self.font, sans[index], colour)
                screen.blit(text, text.get_rect(midleft=(cell.x + self.pad, cell.centery)))
        screen.set_clip(previous_clip)

    def _draw_scrollbar(self, screen) -> None:
        maximum = self._max_scroll()
        if not maximum:
            return
        area = self.rows_rect
        content = area.h + maximum
        height = max(self.row_height, area.h * area.h // content)
        y = area.y + (area.h - height) * self.scroll // maximum
        width = max(3, self.pad // 2)
        bar = pygame.Rect(self.list_rect.right - width - 3, y, width, height)
        pygame.draw.rect(screen, SCROLLBAR, bar, border_radius=width)

    def _button_background(self, screen, rect, mouse, enabled: bool) -> None:
        hover = enabled and rect.collidepoint(mouse)
        pygame.draw.rect(screen, BUTTON_HOVER if hover else BUTTON_BG, rect, border_radius=self.radius)

    def _draw_button(self, screen, rect, mouse, enabled: bool, arrow: int) -> None:
        """A back (arrow=-1) or forward (arrow=1) button with a triangle."""
        self._button_background(screen, rect, mouse, enabled)
        colour = BUTTON_TEXT if enabled else BUTTON_DISABLED
        size = rect.h // 4
        cx, cy = rect.center
        tip = (cx + arrow * size, cy)
        back_top = (cx - arrow * size, cy - size)
        back_bottom = (cx - arrow * size, cy + size)
        pygame.draw.polygon(screen, colour, (tip, back_top, back_bottom))

    def _draw_save_button(self, screen, mouse) -> None:
        self._button_background(screen, self.save_rect, mouse, True)
        label, colour = "Save PGN", BUTTON_TEXT
        if self._message and time.monotonic() < self._message[2]:
            label, colour = self._message[0], self._message[1]
        text = _text(self.font, label, colour)
        screen.blit(text, text.get_rect(center=self.save_rect.center))

    def _draw_text_button(self, screen, rect, mouse, label: str) -> None:
        self._button_background(screen, rect, mouse, True)
        text = _text(self.font, label, BUTTON_TEXT)
        screen.blit(text, text.get_rect(center=rect.center))
