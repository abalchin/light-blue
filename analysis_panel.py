"""The engine analysis box beside the board, above the move list.

It shows the search behind the position being looked at: which engine, how
deep it searched, how many positions and how long it took, then its best line
in SAN with its evaluation (at most LINE_ROWS rows of text, and no more moves
than the depth searched). The data comes from an engine's
optional `info` (players.SearchInfo), stored per position by
players.AnalysisHistory, so browsing back through the game shows the analysis
from then. Like the move list, the box keeps no game state of its own.

    panel = AnalysisPanel(rect, font)          # rect height: AnalysisPanel.height_for(font)
    panel.draw(screen, board, analysis_history)
"""

from __future__ import annotations

import math
from functools import cache

import pygame

from board import Board
from move_panel import BUTTON_BG, MOVE_COLOUR, NUMBER_COLOUR, PANEL_BG, PANEL_BORDER, _text
from pgn import move_to_san
from piece import Piece
from players import Analysis, AnalysisHistory, colour_name

LINE_ROWS = 2  # rows of text the best line may wrap onto
SEPARATOR = PANEL_BORDER  # line between the figures and the best line


def format_eval(value) -> str:
    """An evaluation as shown in the window: +1.25, -0.50, +∞ / -∞ for a forced
    mate, "–" for none. Anything that isn't a number is shown as it is."""
    if value is None:
        return "–"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isinf(value):
            return "+∞" if value > 0 else "-∞"
        # Round first, then "+ 0.0" turns a negative zero into +0.0: Black's
        # eval is -score, and -0.0 (or -0.001) would otherwise show as "-0.00".
        return f"{round(value, 2) + 0.0:+.2f}"
    return str(value)


def format_time(seconds) -> str:
    if not isinstance(seconds, (int, float)):
        return "–"
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.2f} s" if seconds < 10 else f"{seconds:.1f} s"


def line_to_san(fen: str, moves) -> list[str]:
    """A line's moves from the position `fen` as SAN with move numbers, one
    token each: ["12.", "Nf3", "Nc6", "13.", "Bb5"], or ["12...", "Nc6", ...]
    if Black moves first. Stops at the first move that isn't legal there (an
    engine mistake), so a bad line is cut short rather than crashing the window."""
    board = Board.from_fen(fen)
    tokens = []
    for index, move in enumerate(moves):
        if move not in board.legal_moves():
            break
        if board.side_to_move == Piece.WHITE:
            tokens.append(f"{board.fullmove_number}.")
        elif index == 0:
            tokens.append(f"{board.fullmove_number}...")
        tokens.append(move_to_san(board, move))
        board.make_move(move, _record=False)
    return tokens


@cache
def _small_font(size: int) -> pygame.font.Font:
    return pygame.font.SysFont("dejavusans,arial,helvetica", size)


class AnalysisPanel:
    def __init__(self, rect: pygame.Rect, font: pygame.font.Font) -> None:
        self.rect = pygame.Rect(rect)
        self.font = font
        self.pad, self.row_height, self.small_font = self._metrics(font)
        self.radius = max(4, round(font.get_linesize() * 1.45) // 6)  # same as the move list
        # Every evaluation chip is as wide as the widest likely one
        self.chip_width = font.size("-99.99")[0] + self.pad * 2
        self._shown: Analysis | None = None  # the analysis the text below is for
        self._eval_text = ""
        self._line_rows: list[str] = []  # the best line, wrapped

    # --- Layout ------------------------------------------------------------
    @staticmethod
    def _metrics(font: pygame.font.Font) -> tuple[int, int, pygame.font.Font]:
        pad = max(4, round(font.get_linesize() * 1.45) // 5)  # same as the move list
        row_height = round(font.get_linesize() * 1.25)
        small = _small_font(max(10, round(font.get_height() * 0.62)))
        return pad, row_height, small

    @classmethod
    def height_for(cls, font: pygame.font.Font) -> int:
        """Height the box needs for `font`: title, figures, separator and the
        best line's LINE_ROWS rows, with padding."""
        pad, row_height, small = cls._metrics(font)
        figures = small.get_linesize() + font.get_linesize()
        return pad + row_height + figures + pad + 1 + pad + LINE_ROWS * font.get_linesize() + pad

    # --- Content -------------------------------------------------------------
    def _wrap(self, tokens: list[str], width: int) -> list[str]:
        """The line's tokens in rows of at most `width` pixels, at most
        LINE_ROWS of them; a move number stays with its move ("12. Nf3"). If
        the line doesn't fit, the last row ends with "…"."""
        units = []  # "12. Nf3", "Nc6", "13. Bb5" ...
        for token in tokens:
            if units and units[-1][-1] == ".":  # the previous unit is a move number
                units[-1] += " " + token
            else:
                units.append(token)
        fits = lambda text: self.font.size(text)[0] <= width
        rows: list[str] = []
        while units and len(rows) < LINE_ROWS:
            row = units.pop(0)
            while units and fits(row + " " + units[0]):
                row += " " + units.pop(0)
            rows.append(row)
        if units:  # more than fits: cut the last row short
            words = rows[-1].split(" ")
            while len(words) > 1 and not fits(" ".join(words + ["\u2026"])):
                words.pop()
            while len(words) > 1 and words[-1][-1] == ".":  # don't end on a move number
                words.pop()
            rows[-1] = " ".join(words + ["\u2026"])
        return rows

    def _update_text(self, analysis: Analysis, moves_width: int) -> None:
        """Work out the best line's text, once per analysis shown (SAN needs
        the moves played through on a board, too slow to redo every frame)."""
        if analysis is self._shown:
            return
        self._shown = analysis
        lines = getattr(analysis.info, "lines", None) or []
        if not lines:
            self._eval_text, self._line_rows = "", []
            return
        value, moves = lines[0]
        moves = list(moves or [])
        depth = getattr(analysis.info, "depth", None)
        if isinstance(depth, int) and depth > 0:
            moves = moves[:depth]  # never more moves than the engine searched
        self._eval_text = format_eval(value)
        self._line_rows = self._wrap(line_to_san(analysis.fen, moves), moves_width)

    # --- Drawing -------------------------------------------------------------
    def draw(self, screen: pygame.Surface, board: Board, history: AnalysisHistory) -> None:
        pygame.draw.rect(screen, PANEL_BG, self.rect, border_radius=self.radius)
        pygame.draw.rect(screen, PANEL_BORDER, self.rect, 1, border_radius=self.radius)
        pad, row_h, font, small = self.pad, self.row_height, self.font, self.small_font
        inner = self.rect.inflate(-2 * pad, -2 * pad)
        analysis = history.lookup(board)

        # Title: the engine and the side it played
        title_mid = inner.y + row_h // 2
        name = analysis.engine if analysis else "Engine analysis"
        image = _text(font, name, MOVE_COLOUR if analysis else NUMBER_COLOUR)
        screen.blit(image, image.get_rect(midleft=(inner.x, title_mid)))
        if analysis is None:
            message = _text(small, "Shown here when an engine plays", NUMBER_COLOUR)
            screen.blit(message, message.get_rect(center=inner.center))
            return
        side = _text(small, colour_name(analysis.colour), NUMBER_COLOUR)
        screen.blit(side, side.get_rect(midright=(inner.right, title_mid)))

        # Figures: depth, positions searched, time taken, in three columns
        info = analysis.info
        depth, nodes = getattr(info, "depth", None), getattr(info, "nodes", None)
        figures = (
            ("Depth", "–" if depth is None else str(depth)),
            ("Positions", f"{nodes:,}" if isinstance(nodes, int) else "–"),
            ("Time", format_time(getattr(info, "time", None))),
        )
        y = inner.y + row_h
        column_w = inner.w / len(figures)
        for index, (label, value) in enumerate(figures):
            centre_x = round(inner.x + column_w * (index + 0.5))
            label_image = _text(small, label, NUMBER_COLOUR)
            screen.blit(label_image, label_image.get_rect(midtop=(centre_x, y)))
            value_image = _text(font, value, MOVE_COLOUR)
            screen.blit(value_image, value_image.get_rect(midtop=(centre_x, y + small.get_linesize())))
        y += small.get_linesize() + font.get_linesize() + pad
        pygame.draw.line(screen, SEPARATOR, (inner.x, y), (inner.right, y))
        y += 1 + pad

        # The best line: evaluation chip, then the moves (wrapped)
        moves_x = inner.x + self.chip_width + pad
        self._update_text(analysis, inner.right - moves_x)
        if not self._line_rows:
            message = _text(small, "No line", NUMBER_COLOUR)
            screen.blit(message, message.get_rect(midtop=(inner.centerx, y + pad // 2)))
            return
        line_h = font.get_linesize()
        chip = pygame.Rect(inner.x, y, self.chip_width, line_h)
        pygame.draw.rect(screen, BUTTON_BG, chip, border_radius=self.radius)
        value_image = _text(font, self._eval_text, MOVE_COLOUR)
        screen.blit(value_image, value_image.get_rect(center=chip.center))
        for index, row in enumerate(self._line_rows):
            image = _text(font, row, MOVE_COLOUR)
            screen.blit(image, image.get_rect(midleft=(moves_x, y + index * line_h + line_h // 2)))
