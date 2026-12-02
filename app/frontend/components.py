
"""Hand-drawn visual components for BioSentry."""

import random
import tkinter as tk
import customtkinter as ctk

PAPER = "#F8F3E8"
INK = "#26251F"
MUTED = "#777166"
PINK = "#F4B9C8"
GREEN = "#C9EDBE"
YELLOW = "#F6E59B"
PANEL = "#FFFDF7"
LINE = "#D8D0C1"


def make_card(parent, title, doodle="✳", accent=None):
    """Create a paper-like card with a hand-drawn heading."""
    card = ctk.CTkFrame(
        parent,
        fg_color=PANEL,
        corner_radius=14,
        border_width=1,
        border_color=INK,
    )
    card.grid_columnconfigure(0, weight=1)

    header = ctk.CTkFrame(card, fg_color="transparent")
    header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
    header.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(
        header,
        text=doodle,
        font=("Segoe UI Emoji", 23),
        text_color=INK,
    ).grid(row=0, column=0, padx=(0, 8))

    ctk.CTkLabel(
        header,
        text=title,
        font=("Comic Sans MS", 18, "bold"),
        text_color=INK,
        anchor="w",
    ).grid(row=0, column=1, sticky="w")

    underline = tk.Canvas(
        card,
        height=7,
        bg=PANEL,
        highlightthickness=0,
        bd=0,
    )
    underline.grid(row=1, column=0, sticky="ew", padx=14)
    underline.bind(
        "<Configure>",
        lambda event: draw_scribble(event.widget, event.width),
    )

    body = ctk.CTkFrame(card, fg_color="transparent")
    body.grid(row=2, column=0, sticky="nsew", padx=13, pady=(5, 12))
    card.body = body
    return card


def draw_scribble(canvas, width):
    canvas.delete("all")
    if width < 10:
        return
    points = []
    for x in range(0, width, 5):
        y = 3 + random.choice([-1, 0, 1])
        points.extend((x, y))
    points.extend((width, 3))
    canvas.create_line(
        *points,
        fill=INK,
        width=1.5,
        smooth=True,
    )


def make_button(parent, text, command, color=PANEL):
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        fg_color=color,
        hover_color=PINK,
        text_color=INK,
        border_color=INK,
        border_width=1,
        corner_radius=18,
        height=38,
        font=("Comic Sans MS", 13, "bold"),
    )


def make_doodle_strip(parent, text):
    label = ctk.CTkLabel(
        parent,
        text=text,
        font=("Comic Sans MS", 13),
        text_color=INK,
        wraplength=230,
        justify="center",
    )
    return label


def make_metric(parent, title, value="--", color=GREEN):
    """A small highlighted metric with a real value label."""
    frame = ctk.CTkFrame(
        parent,
        fg_color=PANEL,
        border_width=1,
        border_color=INK,
        corner_radius=12,
    )

    ctk.CTkLabel(
        frame,
        text=title,
        font=("Comic Sans MS", 12),
        text_color=MUTED,
    ).pack(anchor="w", padx=10, pady=(8, 0))

    value_label = ctk.CTkLabel(
        frame,
        text=value,
        fg_color=color,
        corner_radius=9,
        text_color=INK,
        font=("Comic Sans MS", 17, "bold"),
    )
    value_label.pack(fill="x", padx=9, pady=(4, 9))
    frame.value_label = value_label
    return frame
