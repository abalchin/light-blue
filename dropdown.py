"""A simple dropdown menu, used for choosing who plays each side.

The window shows a box per side, by that side's end of the board:

    [ Black   Stockfish          v ]

Clicking it opens a list: Human, then every engine file in engines/ (the
folder is read again each time the list opens, so new engines show up without
restarting). Choosing an engine loads its file fresh, so re-selecting an
engine also picks up your latest edits.

    menu = Dropdown(rect, font, opens_up=False)
    menu.open_with([("human", "Human"), ("stockfish", "Stockfish")])
    key = menu.option_at(mouse)       # the option under the mouse, or None
    menu.draw_box(screen, mouse, "Black", "Stockfish")
    menu.draw_list(screen, mouse, selected="stockfish")
"""

from __future__ import annotations

import pygame

from move_panel import (
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_TEXT,
    CURRENT_BG,
    CURRENT_TEXT,
    NUMBER_COLOUR,
    PANEL_BG,
    PANEL_BORDER,
    _text,
)


class Dropdown:
    def __init__(self, rect: pygame.Rect, font: pygame.font.Font, opens_up: bool = False) -> None:
        self.rect = pygame.Rect(rect)
        self.font = font
        self.opens_up = opens_up  # the bottom menu opens upwards, to stay on screen
        self.is_open = False
        self.options: list[tuple[str, str]] = []  # (key, text shown)
        self.item_height = round(font.get_linesize() * 1.45)
        self.pad = max(4, self.item_height // 5)
        self.radius = max(4, self.item_height // 6)

    # --- State -----------------------------------------------------------
    def open_with(self, options: list[tuple[str, str]]) -> None:
        self.options = options
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def list_rect(self) -> pygame.Rect:
        """Where the open list is drawn: just below the box (or above it)."""
        height = len(self.options) * self.item_height + 2 * self.pad
        if self.opens_up:
            return pygame.Rect(self.rect.x, self.rect.y - self.pad - height, self.rect.w, height)
        return pygame.Rect(self.rect.x, self.rect.bottom + self.pad, self.rect.w, height)

    def _item_rect(self, index: int) -> pygame.Rect:
        area = self.list_rect()
        return pygame.Rect(area.x + self.pad, area.y + self.pad + index * self.item_height,
                           area.w - 2 * self.pad, self.item_height)

    def option_at(self, pos) -> str | None:
        """Key of the open list's option under `pos`, or None."""
        if not self.is_open:
            return None
        for index, (key, _) in enumerate(self.options):
            if self._item_rect(index).collidepoint(pos):
                return key
        return None

    def is_clickable(self, pos) -> bool:
        return self.rect.collidepoint(pos) or self.option_at(pos) is not None

    # --- Drawing -----------------------------------------------------------
    def draw_box(self, screen: pygame.Surface, mouse, label: str, value: str) -> None:
        """The closed box: a dim label, the current choice, and an arrow."""
        hover = self.rect.collidepoint(mouse) or self.is_open
        pygame.draw.rect(screen, BUTTON_HOVER if hover else BUTTON_BG, self.rect, border_radius=self.radius)

        x, cy = self.rect.x + self.pad * 2, self.rect.centery
        prefix = _text(self.font, label, NUMBER_COLOUR)
        screen.blit(prefix, prefix.get_rect(midleft=(x, cy)))
        text = _text(self.font, value, BUTTON_TEXT)
        screen.blit(text, text.get_rect(midleft=(x + prefix.get_width() + self.pad * 3, cy)))

        # Arrow pointing the way the list opens
        size = self.rect.h // 7
        ax = self.rect.right - self.pad * 2 - size
        tip = -size if self.opens_up else size
        pygame.draw.polygon(screen, BUTTON_TEXT, (
            (ax - size, cy - tip // 2), (ax + size, cy - tip // 2), (ax, cy + tip // 2)))

    def draw_list(self, screen: pygame.Surface, mouse, selected: str | None) -> None:
        """The open list, drawn last so it sits on top of everything."""
        if not self.is_open:
            return
        area = self.list_rect()
        pygame.draw.rect(screen, PANEL_BG, area, border_radius=self.radius)
        pygame.draw.rect(screen, PANEL_BORDER, area, 1, border_radius=self.radius)
        for index, (key, text) in enumerate(self.options):
            rect = self._item_rect(index)
            colour = BUTTON_TEXT
            if key == selected:
                pygame.draw.rect(screen, CURRENT_BG, rect, border_radius=self.radius)
                colour = CURRENT_TEXT
            elif rect.collidepoint(mouse):
                pygame.draw.rect(screen, BUTTON_HOVER, rect, border_radius=self.radius)
            surface = _text(self.font, text, colour)
            screen.blit(surface, surface.get_rect(midleft=(rect.x + self.pad * 2, rect.centery)))
