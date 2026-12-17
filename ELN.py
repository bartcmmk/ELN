import json
import os
import re
import shutil
import threading
import tkinter as tk
import uuid
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

import chem_backend
import CAS_functions as cas_fn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REACTIONS_DIR = os.path.join(BASE_DIR, "Reactions")
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")
os.makedirs(REACTIONS_DIR, exist_ok=True)


# =============================================================================
# Look & feel
# =============================================================================
# Every colour is a (light mode, dark mode) pair; CustomTkinter picks the right one.
TEAL = ("#0F766E", "#0D9488")
TEAL_HOVER = ("#115E59", "#0F766E")
TEAL_SOFT = ("#CCFBF1", "#134E4A")
APP_BG = ("#F3F5F7", "#15181B")
HEADER_BG = ("#FFFFFF", "#1C2024")
CARD_BG = ("#FFFFFF", "#22262B")
CARD_HOVER = ("#F7FAFA", "#272C31")
CARD_BORDER = ("#E2E6EA", "#30363C")
TEXT = ("#1F2933", "#E6EAEE")
MUTED = ("#5F6B76", "#9AA4AE")
SECONDARY = ("#E8ECEF", "#2E3439")
SECONDARY_HOVER = ("#D9DEE3", "#3A4147")
DANGER = ("#DC2626", "#DC2626")
DANGER_HOVER = ("#B91C1C", "#B91C1C")
SUCCESS_TEXT = ("#15803D", "#4ADE80")
WARNING_BG = ("#FEF3C7", "#4A3B12")
WARNING_TEXT = ("#92400E", "#FCD34D")
PAPER = "#FFFFFF"  # structures are always drawn on white "paper", also in dark mode

STATUSES = ["Planned", "Running", "Done", "Analyses Pending", "Successful", "Not successful"]
STATUS_COLORS = {  # status -> (badge background, badge text)
    "Planned": (("#E5E7EB", "#374151"), ("#374151", "#E5E7EB")),
    "Running": (("#DBEAFE", "#1E3A5F"), ("#1D4ED8", "#93C5FD")),
    "Done": (("#CCFBF1", "#134E4A"), ("#0F766E", "#5EEAD4")),
    "Analyses Pending": (("#FEF3C7", "#4A3B12"), ("#B45309", "#FCD34D")),
    "Successful": (("#DCFCE7", "#14532D"), ("#15803D", "#86EFAC")),
    "Not successful": (("#FEE2E2", "#4C1D1D"), ("#B91C1C", "#FCA5A5")),
}

ENGINE_LABELS = {chem_backend.RDKIT: "RDKit (offline)", chem_backend.PUBCHEM: "PubChem (online)"}
ENGINE_FROM_LABEL = {v: k for k, v in ENGINE_LABELS.items()}


def apply_theme():
    """Start from CustomTkinter's built-in theme and recolour the accents teal."""
    ctk.set_default_color_theme("green")
    theme = ctk.ThemeManager.theme
    theme["CTk"]["fg_color"] = list(APP_BG)
    theme["CTkToplevel"]["fg_color"] = list(APP_BG)
    theme["CTkButton"].update(fg_color=list(TEAL), hover_color=list(TEAL_HOVER), corner_radius=8,
                              text_color=["#FFFFFF", "#FFFFFF"])
    for name in ("CTkCheckBox", "CTkRadioButton"):
        theme[name].update(fg_color=list(TEAL), hover_color=list(TEAL_HOVER))
    theme["CTkSwitch"]["progress_color"] = list(TEAL)
    theme["CTkSegmentedButton"].update(selected_color=list(TEAL), selected_hover_color=list(TEAL_HOVER),
                                       corner_radius=8)
    for name in ("CTkEntry", "CTkComboBox"):
        theme[name].update(corner_radius=7, border_width=1,
                           border_color=["#CDD3D9", "#3B4248"], fg_color=["#FFFFFF", "#2A2F34"])
    theme["CTkComboBox"].update(button_color=["#CDD3D9", "#3B4248"], button_hover_color=["#AEB6BE", "#4A5259"])
    theme["CTkTextbox"].update(corner_radius=8, border_width=1,
                               border_color=["#CDD3D9", "#3B4248"], fg_color=["#FFFFFF", "#2A2F34"])
    theme["CTkFrame"]["corner_radius"] = 12
    theme["CTkScrollableFrame"]["label_fg_color"] = list(APP_BG)


_fonts = {}


def font(kind="body"):
    """Shared CTkFont objects (they can only be created once the window exists)."""
    if not _fonts:
        _fonts.update(
            title=ctk.CTkFont(size=20, weight="bold"),
            h2=ctk.CTkFont(size=15, weight="bold"),
            card_title=ctk.CTkFont(size=14, weight="bold"),
            body=ctk.CTkFont(size=13),
            bold=ctk.CTkFont(size=13, weight="bold"),
            small=ctk.CTkFont(size=12),
            small_bold=ctk.CTkFont(size=11, weight="bold"),
            icon=ctk.CTkFont(size=14),
            status=ctk.CTkFont(size=15, weight="bold"),
        )
    return _fonts[kind]


def secondary_button(master, text, command, **kw):
    kw.setdefault("height", 32)
    return ctk.CTkButton(master, text=text, command=command, fg_color=SECONDARY,
                         hover_color=SECONDARY_HOVER, text_color=TEXT, font=font("bold"), **kw)


def primary_button(master, text, command, **kw):
    kw.setdefault("height", 32)
    return ctk.CTkButton(master, text=text, command=command, font=font("bold"), **kw)


def danger_button(master, text, command, **kw):
    kw.setdefault("height", 32)
    return ctk.CTkButton(master, text=text, command=command, fg_color=DANGER,
                         hover_color=DANGER_HOVER, font=font("bold"), **kw)


def icon_button(master, text, command, danger=False):
    """Small square, rounded, outlined button for per-row actions (save / delete)."""
    color = DANGER if danger else TEAL
    return ctk.CTkButton(master, text=text, command=command, width=30, height=28, corner_radius=7,
                         fg_color="transparent", border_width=1, border_color=color, text_color=color,
                         hover_color=("#FDECEC", "#3A2222") if danger else ("#E6F6F4", "#1E3532"),
                         font=font("icon"))


def card(master, **kw):
    return ctk.CTkFrame(master, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, **kw)


def label(master, text="", kind="body", muted=False, **kw):
    return ctk.CTkLabel(master, text=text, font=font(kind), text_color=MUTED if muted else TEXT, **kw)


class Tooltip:
    """Minimal hover tooltip."""
    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        # tk-level bind: works on any widget, also CTk ones that refuse .bind()
        tk.Misc.bind(widget, "<Enter>", self.show, "+")
        tk.Misc.bind(widget, "<Leave>", self.hide, "+")

    def show(self, _event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, justify="left", background="#1F2933", foreground="#FFFFFF",
                 padx=10, pady=6, wraplength=420, font=("Segoe UI", 9)).pack()

    def hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


def clear_image(ctk_label, text=""):
    """Remove a CTkImage from a CTkLabel. CTkLabel(image=None) leaves the old Tk image on the
    inner label, which then errors once that image is garbage-collected."""
    ctk_label.configure(image=None, text=text)
    ctk_label._label.configure(image="")
    ctk_label.image = None


def bind_tree(widget, sequence, func):
    """Bind an event on a widget and all its children (so a whole card is clickable)."""
    widget.bind(sequence, func, add="+")
    for child in widget.winfo_children():
        bind_tree(child, sequence, func)


def load_settings():
    try:
        with open(SETTINGS_PATH, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(settings):
    try:
        with open(SETTINGS_PATH, "w") as f:
            json.dump(settings, f, indent=4)
    except Exception:
        pass


# =============================================================================
# Files and scheme images
# =============================================================================
def overview_preview_path(json_path):
    """Path of the cached overview-snapshot PNG that sits next to a reaction's JSON file."""
    base, _ = os.path.splitext(json_path)
    return base + "_overview.png"


def analysis_folder_for(json_path):
    """Per-reaction folder (under REACTIONS_DIR) holding uploaded analysis files."""
    base = os.path.splitext(os.path.basename(json_path))[0]
    return os.path.join(REACTIONS_DIR, base)


def clean_filename(code, name):
    raw = f"{code} - {name}" if code and name else (code or name or "reaction")
    return re.sub(r'[\\/*?:"<>|]', "", raw) + ".json"


# "DejaVuSans.ttf" is a Linux font and is usually NOT resolvable by bare filename via
# PIL's ImageFont.truetype() on Windows or macOS. When that lookup fails, PIL silently
# falls back to a fixed ~10px bitmap font, so probe fonts that actually exist instead.
_REGULAR_FONT_CANDIDATES = [
    "C:\\Windows\\Fonts\\segoeui.ttf", "C:\\Windows\\Fonts\\arial.ttf",
    "DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc",
]
_BOLD_FONT_CANDIDATES = [
    "C:\\Windows\\Fonts\\segoeuib.ttf", "C:\\Windows\\Fonts\\arialbd.ttf",
    "DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Helvetica-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]
_ITALIC_FONT_CANDIDATES = [
    "C:\\Windows\\Fonts\\segoeuii.ttf", "C:\\Windows\\Fonts\\ariali.ttf",
    "DejaVuSans-Oblique.ttf", "Arial Italic.ttf", "ariali.ttf", "Helvetica-Oblique.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
    "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
]
_resolved_font_paths = {}


def _resolve_font(candidates):
    key = id(candidates)
    if key not in _resolved_font_paths:
        found = None
        for name in candidates:
            try:
                ImageFont.truetype(name, 10)
                found = name
                break
            except Exception:
                continue
        _resolved_font_paths[key] = found
    return _resolved_font_paths[key]


def load_scaled_font(size, bold=False, italic=False):
    candidates = _ITALIC_FONT_CANDIDATES if italic else _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    path = _resolve_font(candidates)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def build_scheme_image(sm, rs, prod, cond_text="", scale=1.0, px_per_pt=1.333):
    """Draws a reaction scheme as one PIL image.

    sm / rs / prod are lists of {"smiles", "name", "yield"} for starting materials,
    reagents+solvents (above the arrow) and products. Pure function: safe in a thread.
    """
    if not sm and not prod:
        return None

    def pt_px(pt):
        return max(1, round(pt * px_per_pt))

    f_name_bold = load_scaled_font(pt_px(11), bold=True)
    f_name_reg = load_scaled_font(pt_px(10))
    f_yield = load_scaled_font(pt_px(10), italic=True)
    f_cond = load_scaled_font(pt_px(10), bold=True)
    f_plus_big = load_scaled_font(pt_px(24), bold=True)
    f_plus_small = load_scaled_font(pt_px(12))

    FG = "#333333"
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def wh(text, fnt):
        if not text:
            return 0, 0
        box = probe.textbbox((0, 0), text, font=fnt)
        return box[2] - box[0], box[3] - box[1]

    def make_item(entry, size, name_font):
        img = chem_backend.mol_image(entry.get("smiles"), size=size)
        name = entry.get("name", "")
        yld = f"Yield: {entry['yield']}%" if entry.get("yield") else ""
        nw, nh = wh(name, name_font)
        yw, yh = wh(yld, f_yield)
        width = max(img.width if img else 0, nw, yw, 30)
        height = (img.height if img else 0) + (nh + 4 if name else 0) + (yh + 2 if yld else 0)
        return {"img": img, "name": name, "yld": yld, "name_font": name_font, "w": width, "h": height}

    def make_row(entries, size, name_font, plus_font):
        items = [make_item(e, size, name_font) for e in entries]
        if not items:
            return items, 0, 0
        plus_w, _ = wh("+", plus_font)
        width = sum(it["w"] for it in items) + (plus_w + 24) * (len(items) - 1)
        return items, width, max(it["h"] for it in items)

    big = (round(220 * scale), round(220 * scale))
    small = (round(140 * scale), round(140 * scale))
    sm_items, sm_w, sm_h = make_row(sm, big, f_name_bold, f_plus_big)
    prod_items, prod_w, prod_h = make_row(prod, big, f_name_bold, f_plus_big)
    rs_items, rs_w, rs_h = make_row(rs, small, f_name_reg, f_plus_small)
    cond_w, cond_h = wh(cond_text, f_cond)

    mid_w = max(rs_w, cond_w, round(150 * scale)) + 20
    mid_h = (rs_h + 10 if rs_items else 0) + 24 + (cond_h + 6 if cond_text else 0)

    pad = round(18 * scale)
    row_h = max(sm_h, mid_h, prod_h)
    canvas_w = max(pad * 4 + sm_w + mid_w + prod_w, 260)
    canvas_h = max(pad * 2 + row_h, 140)

    img = Image.new("RGB", (canvas_w, canvas_h), PAPER)
    draw = ImageDraw.Draw(img)
    mid_y = canvas_h // 2

    def draw_row(items, x0, cy, plus_font):
        x = x0
        plus_w, plus_h = wh("+", plus_font)
        for i, it in enumerate(items):
            if i > 0:
                draw.text((x, cy - plus_h // 2), "+", font=plus_font, fill=FG)
                x += plus_w + 24
            cx = x + it["w"] // 2
            y = cy - it["h"] // 2
            if it["img"]:
                img.paste(it["img"], (cx - it["img"].width // 2, y))
                y += it["img"].height + 4
            if it["name"]:
                nw, nh = wh(it["name"], it["name_font"])
                draw.text((cx - nw // 2, y), it["name"], font=it["name_font"], fill=FG)
                y += nh + 4
            if it["yld"]:
                yw, _ = wh(it["yld"], f_yield)
                draw.text((cx - yw // 2, y), it["yld"], font=f_yield, fill=FG)
            x += it["w"]
        return x

    x = draw_row(sm_items, pad, mid_y, f_plus_big) + pad
    mid_x0 = x
    top_y = mid_y - mid_h // 2
    if rs_items:
        draw_row(rs_items, mid_x0, top_y + rs_h // 2, f_plus_small)
        arrow_y = top_y + rs_h + 10 + 12
    else:
        arrow_y = mid_y

    arrow_x1 = mid_x0 + mid_w - 15
    draw.line([(mid_x0, arrow_y), (arrow_x1 - 12, arrow_y)], fill=FG, width=3)
    draw.polygon([(arrow_x1, arrow_y), (arrow_x1 - 12, arrow_y - 6), (arrow_x1 - 12, arrow_y + 6)], fill=FG)
    if cond_text:
        draw.text((mid_x0 + (mid_w - cond_w) // 2, arrow_y + 8), cond_text, font=f_cond, fill=FG)

    draw_row(prod_items, mid_x0 + mid_w, mid_y, f_plus_big)
    return img


def scheme_entries_from_data(data):
    """Scheme input lists from a saved reaction dict (used for dashboard thumbnails)."""
    cats = data.get("categories", {})

    def entries(names, with_yield=False):
        out = []
        for cat in names:
            for r in cats.get(cat, []):
                if r.get("name") or r.get("smiles"):
                    out.append({"smiles": r.get("smiles", ""),
                                "name": r.get("trivial_name") or r.get("name", ""),
                                "yield": r.get("yield_val", "") if with_yield else ""})
        return out

    return entries(["Starting Materials"]), entries(["Reactants", "Solvents"]), entries(["Products"], True)


def fit_size(img, max_w, max_h):
    """Display size (logical px) that fits img inside max_w x max_h, keeping aspect ratio."""
    ratio = min(max_w / img.width, max_h / img.height, 1.0)
    return max(1, round(img.width * ratio)), max(1, round(img.height * ratio))


# =============================================================================
# Dialogs
# =============================================================================
class CopyDialog(ctk.CTkToplevel):
    """Asks for the new Reaction Code and Name when copying a reaction."""
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Copy reaction")
        self.resizable(False, False)
        self.result = None

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=20)

        label(body, "Copy reaction", "h2").pack(anchor="w")
        label(body, "Give the copy a new code and/or name.", "small", muted=True).pack(anchor="w", pady=(0, 12))

        label(body, "New reaction code", "small_bold", muted=True).pack(anchor="w")
        self.code_entry = ctk.CTkEntry(body, width=320, height=34, placeholder_text="e.g. BCK014-03")
        self.code_entry.pack(fill="x", pady=(2, 10))

        label(body, "New reaction name", "small_bold", muted=True).pack(anchor="w")
        self.name_entry = ctk.CTkEntry(body, width=320, height=34)
        self.name_entry.pack(fill="x", pady=(2, 16))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(fill="x")
        primary_button(btns, "Save copy", self.on_submit, width=110).pack(side="right")
        secondary_button(btns, "Cancel", self.destroy, width=90).pack(side="right", padx=8)

        self.bind("<Return>", lambda e: self.on_submit())
        self.bind("<Escape>", lambda e: self.destroy())

        self.transient(parent)
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.after(50, self._grab)

    def _grab(self):
        try:
            self.lift()
            self.grab_set()
            self.code_entry.focus_set()
        except tk.TclError:
            pass

    def on_submit(self):
        code = self.code_entry.get().strip()
        name = self.name_entry.get().strip()
        if not code and not name:
            messagebox.showwarning("Warning", "Please provide a code or name for the copied reaction.", parent=self)
            return
        self.result = (code, name)
        self.destroy()


# =============================================================================
# Dashboard
# =============================================================================
class DashboardFrame(ctk.CTkFrame):
    """Start page showing all saved reactions as cards with scheme thumbnails."""
    THUMB_W, THUMB_H = 320, 140

    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.controller = controller
        self.selected_file = None
        self.cards = {}  # fpath -> card frame (in display order)
        self.search_index = {}  # fpath -> {"text": searchable text, "compounds": [(display, text)]}
        self.match_labels = {}  # fpath -> "Contains: …" label shown while searching
        self.no_match = None
        self._search_job = None
        self.generation = 0  # bumps on every refresh so late thumbnail threads are ignored

        self.create_toolbar()
        self.list_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.list_frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.refresh_dashboard()

    def create_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(18, 10))

        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.pack(side="left")
        label(titles, "Reactions", "title").pack(anchor="w")
        self.count_label = label(titles, "", "small", muted=True)
        self.count_label.pack(anchor="w")

        search = ctk.CTkFrame(bar, fg_color="transparent")
        search.pack(side="left", padx=(36, 0))
        self.search_entry = ctk.CTkEntry(search, width=380, height=36, font=font("body"),
                                         placeholder_text="🔍  Search code, title or chemical (name, CAS, SMILES)")
        self.search_entry.pack(side="left")
        self.search_entry.bind("<KeyRelease>", self._schedule_filter)
        self.search_entry.bind("<Escape>", lambda e: self.clear_search())
        self.btn_clear = ctk.CTkButton(search, text="✕", width=32, height=32, corner_radius=8,
                                       fg_color="transparent", hover_color=SECONDARY_HOVER,
                                       text_color=MUTED, font=font("icon"), command=self.clear_search)
        self.controller.bind_all("<Control-f>", lambda e: self.focus_search(), add="+")

        self.btn_delete = danger_button(bar, "Delete", self.on_delete_reaction, width=90)
        self.btn_delete.pack(side="right", padx=(8, 0))
        self.btn_copy = secondary_button(bar, "Copy", self.on_copy_reaction, width=90)
        self.btn_copy.pack(side="right", padx=(8, 0))
        self.btn_open = secondary_button(bar, "Open", self.on_open_reaction, width=90)
        self.btn_open.pack(side="right", padx=(8, 0))
        primary_button(bar, "+  New reaction", self.on_new_reaction, width=140).pack(side="right", padx=(8, 16))

    def refresh_dashboard(self, preserve_selection=False):
        preserved = self.selected_file if preserve_selection else None
        self.selected_file = None
        self.cards.clear()
        self.search_index.clear()
        self.match_labels.clear()
        self.generation += 1
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        json_files = sorted(f for f in os.listdir(REACTIONS_DIR) if f.endswith(".json"))
        self.no_match = card(self.list_frame)
        label(self.no_match, "No matching reactions", "h2").pack(pady=(28, 4))
        label(self.no_match, "Try another code, title or chemical, or press Esc to clear the search.",
              muted=True).pack(pady=(0, 28))

        if not json_files:
            empty = card(self.list_frame)
            empty.pack(fill="x", padx=12, pady=40)
            label(empty, "No reactions yet", "h2").pack(pady=(28, 4))
            label(empty, "Click “+ New reaction” to plan your first one.", muted=True).pack(pady=(0, 28))

        for fname in json_files:
            fpath = os.path.join(REACTIONS_DIR, fname)
            try:
                with open(fpath, "r") as f:
                    data = json.load(f)
            except Exception:
                continue
            self.create_reaction_card(fpath, data)

        self.apply_filter()
        if preserved in self.cards and self.cards[preserved].winfo_ismapped():
            self.select_card(preserved)
        self.update_action_buttons()

    # ------------------------------------------------------------------ search
    def focus_search(self):
        if self.winfo_ismapped():
            self.search_entry.focus_set()
            self.search_entry.select_range(0, "end")
        return "break"

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.apply_filter()
        self.focus_set()  # lets the placeholder text come back

    def _schedule_filter(self, _event=None):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(150, self.apply_filter)

    def build_search_index(self, fpath, data):
        compounds = []
        for cat in data.get("categories", {}).values():
            for r in cat:
                fields = [r.get(k, "") for k in ("name", "trivial_name", "cas", "smiles")]
                text = " ".join(str(f) for f in fields if f).lower()
                if text:
                    compounds.append((r.get("trivial_name") or r.get("name") or r.get("cas") or r.get("smiles"), text))
        head = f"{data.get('reaction_code', '')} {data.get('reaction_name', '')}".lower()
        self.search_index[fpath] = {"head": head, "compounds": compounds,
                                    "text": head + " " + " ".join(t for _, t in compounds)}

    def apply_filter(self):
        """Show only the cards whose code, title or chemicals contain every search word."""
        self._search_job = None
        terms = self.search_entry.get().lower().split()
        if terms:
            self.btn_clear.pack(side="left", padx=(4, 0))
        else:
            self.btn_clear.pack_forget()

        shown = 0
        for fpath, c in self.cards.items():
            idx = self.search_index[fpath]
            match = all(t in idx["text"] for t in terms)
            c.pack_forget()
            hint = self.match_labels[fpath]
            if not match:
                if fpath == self.selected_file:
                    self.select_card(None)
                continue
            c.pack(fill="x", padx=12, pady=6)
            shown += 1
            hits = []
            for display, text in idx["compounds"]:
                if any(t in text for t in terms) and display not in hits:
                    hits.append(display)
            if hits:
                more = f" +{len(hits) - 3} more" if len(hits) > 3 else ""
                hint.configure(text="Contains: " + ", ".join(hits[:3]) + more)
                hint.pack(anchor="w", pady=(8, 0))
            else:
                hint.pack_forget()

        total = len(self.cards)
        if terms:
            text = f"{shown} of {total} reactions match"
        else:
            text = f"{total} saved reaction{'s' if total != 1 else ''}  ·  double-click a card to open it"
        self.count_label.configure(text=text)

        self.no_match.pack_forget()
        if terms and shown == 0 and total:
            self.no_match.pack(fill="x", padx=12, pady=40)
        self.list_frame._parent_canvas.yview_moveto(0)

    def create_reaction_card(self, fpath, data):
        code = data.get("reaction_code", "")
        name = data.get("reaction_name", "")
        status = data.get("status", "Planned")

        c = card(self.list_frame)
        c.pack(fill="x", padx=12, pady=6)
        c.grid_columnconfigure(0, weight=1)

        info = ctk.CTkFrame(c, fg_color="transparent")
        info.grid(row=0, column=0, sticky="nsew", padx=(20, 10), pady=16)

        if code:
            label(info, code, "small_bold", muted=True).pack(anchor="w")
        label(info, name or code or "Unnamed reaction", "card_title", anchor="w", justify="left",
              wraplength=560).pack(anchor="w", fill="x")

        meta = ctk.CTkFrame(info, fg_color="transparent")
        meta.pack(anchor="w", pady=(10, 0))
        bg, fg = STATUS_COLORS.get(status, (WARNING_BG, WARNING_TEXT))
        ctk.CTkLabel(meta, text=status, fg_color=bg, text_color=fg, corner_radius=10, height=24,
                     font=font("small_bold"), padx=10).pack(side="left")

        details = []
        if data.get("start_time"):
            details.append(f"Started {data['start_time']}")
        n_compounds = sum(len(v) for v in data.get("categories", {}).values())
        if n_compounds:
            details.append(f"{n_compounds} compound{'s' if n_compounds != 1 else ''}")
        n_files = sum(len(a.get("files", [])) for a in data.get("analyses", []))
        if n_files:
            details.append(f"{n_files} analysis file{'s' if n_files != 1 else ''}")
        if details:
            label(meta, "   ·   ".join(details), "small", muted=True).pack(side="left", padx=12)

        self.match_labels[fpath] = ctk.CTkLabel(info, text="", fg_color=TEAL_SOFT, text_color=TEAL,
                                                corner_radius=8, height=24, padx=10, font=font("small_bold"))
        self.build_search_index(fpath, data)

        # Scheme thumbnail on a white "paper" tile
        paper = ctk.CTkFrame(c, fg_color=PAPER, corner_radius=10, border_width=1, border_color=CARD_BORDER,
                             width=self.THUMB_W + 16, height=self.THUMB_H + 16)
        paper.grid(row=0, column=1, padx=14, pady=12)
        paper.grid_propagate(False)
        paper.pack_propagate(False)
        thumb = ctk.CTkLabel(paper, text="", fg_color=PAPER, text_color="#9AA4AE", font=font("small"))
        thumb.pack(expand=True)

        preview_path = overview_preview_path(fpath)
        if os.path.exists(preview_path):
            try:
                self.set_thumbnail(thumb, Image.open(preview_path).convert("RGB"))
            except Exception:
                thumb.configure(text="No preview")
        else:
            sm, rs, prod = scheme_entries_from_data(data)
            if sm or prod:
                thumb.configure(text="Drawing scheme…")
                self.draw_thumbnail_async(thumb, sm, prod)
            else:
                thumb.configure(text="No structures yet")

        bind_tree(c, "<Enter>", lambda e, w=c: self._hover(w, True))
        bind_tree(c, "<Leave>", lambda e, w=c: self._hover(w, False))
        bind_tree(c, "<Button-1>", lambda e, fp=fpath: self.select_card(fp))
        bind_tree(c, "<Double-Button-1>", lambda e, fp=fpath: self.controller.open_editor(fp))
        self.cards[fpath] = c

    def set_thumbnail(self, thumb_label, pil_img):
        size = fit_size(pil_img, self.THUMB_W, self.THUMB_H)
        img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=size)
        thumb_label.configure(image=img, text="")
        thumb_label.image = img

    def draw_thumbnail_async(self, thumb_label, sm, prod):
        """Mini scheme for reactions without a saved overview; PubChem needs the network,
        so this runs in the background and the card shows a placeholder meanwhile."""
        generation = self.generation

        def task():
            try:
                img = build_scheme_image(sm, [], prod, scale=0.6)
            except Exception:
                img = None

            def done():
                if generation != self.generation or not thumb_label.winfo_exists():
                    return
                if img is not None:
                    self.set_thumbnail(thumb_label, img)
                else:
                    thumb_label.configure(text="No preview")
            self.after(0, done)

        threading.Thread(target=task, daemon=True).start()

    def _hover(self, card_widget, inside):
        if self.cards.get(self.selected_file) is card_widget or not card_widget.winfo_exists():
            return
        if not inside:  # moving onto a child widget also fires <Leave>: ignore that
            under = self.winfo_containing(*self.winfo_pointerxy())
            if under is not None and str(under).startswith(str(card_widget)):
                return
        card_widget.configure(fg_color=CARD_HOVER if inside else CARD_BG)

    def select_card(self, fpath):
        old = self.cards.get(self.selected_file)
        if old is not None and old.winfo_exists():
            old.configure(border_color=CARD_BORDER, border_width=1, fg_color=CARD_BG)
        self.selected_file = fpath
        new = self.cards.get(fpath) if fpath else None
        if new is not None:
            new.configure(border_color=TEAL, border_width=2, fg_color=CARD_BG)
        self.update_action_buttons()

    def update_action_buttons(self):
        state = "normal" if self.selected_file else "disabled"
        for btn in (self.btn_open, self.btn_copy, self.btn_delete):
            btn.configure(state=state)
        self.btn_delete.configure(fg_color=DANGER if self.selected_file else SECONDARY,
                                  text_color_disabled=("#AEB6BE", "#5F6B76"))

    def on_new_reaction(self):
        self.controller.open_editor(filepath=None)

    def on_open_reaction(self):
        if self.selected_file:
            self.controller.open_editor(self.selected_file)

    def on_copy_reaction(self):
        if not self.selected_file or not os.path.exists(self.selected_file):
            return
        dialog = CopyDialog(self)
        self.wait_window(dialog)
        if not dialog.result:
            return
        new_code, new_name = dialog.result
        try:
            with open(self.selected_file, "r") as f:
                data = json.load(f)
            data["reaction_code"] = new_code
            data["reaction_name"] = new_name

            fname = clean_filename(new_code, new_name)
            new_filepath = os.path.join(REACTIONS_DIR, fname)
            if os.path.exists(new_filepath):
                messagebox.showwarning("Already exists", f"A reaction called '{fname}' already exists.")
                return
            with open(new_filepath, "w") as f:
                json.dump(data, f, indent=4)

            old_preview = overview_preview_path(self.selected_file)
            if os.path.exists(old_preview):
                shutil.copyfile(old_preview, overview_preview_path(new_filepath))
            old_analysis_dir = analysis_folder_for(self.selected_file)
            if os.path.isdir(old_analysis_dir):
                shutil.copytree(old_analysis_dir, analysis_folder_for(new_filepath))

            self.selected_file = new_filepath
            self.refresh_dashboard(preserve_selection=True)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to copy reaction: {e}")

    def on_delete_reaction(self):
        if not self.selected_file:
            return
        name = os.path.splitext(os.path.basename(self.selected_file))[0]
        if not messagebox.askyesno("Delete reaction",
                                   f"Delete '{name}'?\n\nThis also deletes its overview image and "
                                   "attached analysis files. This cannot be undone."):
            return
        try:
            os.remove(self.selected_file)
            preview_path = overview_preview_path(self.selected_file)
            if os.path.exists(preview_path):
                os.remove(preview_path)
            analysis_dir = analysis_folder_for(self.selected_file)
            if os.path.isdir(analysis_dir):
                shutil.rmtree(analysis_dir)
            self.refresh_dashboard()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete file: {e}")


# =============================================================================
# Editor
# =============================================================================
class EditorFrame(ctk.CTkFrame):
    """The ELN calculator and stoichiometry interface."""
    ROW_KEYS = ["name", "trivial_name", "cas", "smiles", "mw", "mass", "volume",
                "density", "moles", "eq", "yield_val"]

    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.controller = controller
        self.current_filepath = None

        self.categories = ["Starting Materials", "Reactants", "Solvents", "Products"]
        self.rows = {cat: [] for cat in self.categories}

        self.main_var = tk.StringVar(value="")
        self.reaction_code_var = tk.StringVar(value="")
        self.reaction_name_var = tk.StringVar(value="")
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.duration_var = tk.StringVar()
        self.temp_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Planned")

        self.db_path = os.path.join(BASE_DIR, "compounds_db.json")
        self.load_compound_db()
        self.last_overview_image = None  # PIL snapshot of the last generated overview
        self.overview_generation = 0

        self.analyses = []
        self.analysis_types_path = os.path.join(BASE_DIR, "analysis_types.json")
        self.load_analysis_types()

        # (header, width in px, grid weight) - the weighted columns stretch with the window
        self.columns = [
            ("Main", 34, 0), ("Auto", 48, 0), ("Compound name", 150, 3), ("Trivial name", 120, 2),
            ("CAS no", 92, 0), ("SMILES", 130, 3), ("MW", 62, 0), ("Mass", 62, 0), ("Volume", 62, 0),
            ("Density", 62, 0), ("Moles", 70, 0), ("Eq", 52, 0), ("Yield %", 58, 0),
            ("", 30, 0), ("", 30, 0), ("", 24, 0),
        ]
        self.create_widgets()

    # ------------------------------------------------------------------ data files
    def load_compound_db(self):
        try:
            with open(self.db_path, "r") as f:
                self.compound_db = json.load(f)
        except (OSError, json.JSONDecodeError):
            self.compound_db = {}

    def compound_display_name(self, compound_name):
        entry = self.compound_db.get(compound_name, {})
        return str(entry.get("trivial_name") or compound_name)

    def compound_display_names(self):
        names = []
        for compound_name in self.compound_db:
            display_name = self.compound_display_name(compound_name)
            if display_name and display_name not in names:
                names.append(display_name)
        return sorted(names, key=str.lower)

    def compound_from_display_name(self, display_name):
        if display_name in self.compound_db:
            return display_name, self.compound_db[display_name]
        for compound_name, entry in self.compound_db.items():
            if entry.get("trivial_name") == display_name:
                return compound_name, entry
        return None, None

    def overview_name(self, row):
        return row["trivial_name"].get().strip() or row["name"].get().strip()

    def load_analysis_types(self):
        try:
            with open(self.analysis_types_path, "r") as f:
                self.analysis_types = json.load(f)
        except (OSError, json.JSONDecodeError):
            self.analysis_types = []

    def register_analysis_type(self, type_name):
        """Adds a new analysis method to the reusable, persisted list of analysis types."""
        type_name = (type_name or "").strip()
        if not type_name or type_name in self.analysis_types:
            return
        self.analysis_types.append(type_name)
        self.analysis_types.sort(key=str.lower)
        with open(self.analysis_types_path, "w") as f:
            json.dump(self.analysis_types, f, indent=4)
        for entry in self.analyses:
            entry["combobox"].configure(values=self.analysis_types)

    # ------------------------------------------------------------------ layout
    def create_widgets(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(16, 8))

        secondary_button(bar, "←  Dashboard", self.controller.show_dashboard, width=120).pack(side="left")

        fields = ctk.CTkFrame(bar, fg_color="transparent")
        fields.pack(side="left", padx=(24, 0))
        label(fields, "Code", "small_bold", muted=True).grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(fields, textvariable=self.reaction_code_var, width=130, height=34,
                     font=font("bold")).grid(row=1, column=0, padx=(0, 12))
        label(fields, "Reaction name", "small_bold", muted=True).grid(row=0, column=1, sticky="w")
        ctk.CTkEntry(fields, textvariable=self.reaction_name_var, width=340, height=34,
                     font=font("bold")).grid(row=1, column=1)

        primary_button(bar, "Save reaction", self.save_data, width=130, height=34).pack(side="right")
        secondary_button(bar, "Generate overview", self.generate_overview, width=150,
                         height=34).pack(side="right", padx=8)
        secondary_button(bar, "Calculate", self.calculate, width=100, height=34).pack(side="right")

        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll_frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        # Overview (hidden until there is something to show)
        self.overview_card = card(self.scroll_frame)
        header = ctk.CTkFrame(self.overview_card, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(14, 6))
        label(header, "Reaction overview", "h2").pack(side="left")
        self.overview_hint = label(header, "", "small", muted=True)
        self.overview_hint.pack(side="left", padx=12)
        self.overview_paper = ctk.CTkFrame(self.overview_card, fg_color=PAPER, corner_radius=10)
        self.overview_paper.pack(fill="x", padx=18, pady=(0, 18))
        self.overview_label = ctk.CTkLabel(self.overview_paper, text="", fg_color=PAPER,
                                           text_color="#5F6B76", font=font("body"))
        self.overview_label.pack(padx=10, pady=10)

        self.section_frames = {}
        self.section_counts = {}
        for cat in self.categories:
            self.create_section(cat)
        self.create_eln_section()

    def show_overview_card(self):
        if not self.overview_card.winfo_ismapped():
            self.overview_card.pack(fill="x", padx=12, pady=(6, 6), before=self.section_cards[0])

    def create_section(self, category):
        if not hasattr(self, "section_cards"):
            self.section_cards = []
        sec = card(self.scroll_frame)
        sec.pack(fill="x", padx=12, pady=6)
        self.section_cards.append(sec)

        header = ctk.CTkFrame(sec, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(14, 4))
        label(header, category, "h2").pack(side="left")
        count = label(header, "", "small", muted=True)
        count.pack(side="left", padx=10)
        self.section_counts[category] = count
        ctk.CTkButton(header, text="+  Add", width=80, height=28, font=font("bold"),
                      fg_color=TEAL_SOFT, hover_color=SECONDARY_HOVER, text_color=TEAL,
                      command=lambda c=category: self.add_row(c)).pack(side="right")

        grid = ctk.CTkFrame(sec, fg_color="transparent")
        grid.pack(fill="x", padx=14, pady=(0, 14))
        for col_idx, (col_name, width, weight) in enumerate(self.columns):
            grid.grid_columnconfigure(col_idx, weight=weight, minsize=width)
            label(grid, col_name, "small_bold", muted=True, anchor="center").grid(
                row=0, column=col_idx, padx=2, pady=(0, 2), sticky="ew")
        self.section_frames[category] = grid
        self.update_section_count(category)

    def update_section_count(self, category):
        n = len(self.rows[category])
        self.section_counts[category].configure(text=f"{n} compound{'s' if n != 1 else ''}" if n else "")

    def create_eln_section(self):
        sec = card(self.scroll_frame)
        sec.pack(fill="x", padx=12, pady=6)
        inner = ctk.CTkFrame(sec, fg_color="transparent")
        inner.pack(fill="x", padx=18, pady=14)

        label(inner, "Lab notebook", "h2").pack(anchor="w", pady=(0, 10))

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x")

        def field(col, title, var, width, on_focus_out=None, now_cmd=None):
            label(row, title, "small_bold", muted=True).grid(row=0, column=col, sticky="w", padx=(0, 6))
            cell = ctk.CTkFrame(row, fg_color="transparent")
            cell.grid(row=1, column=col, sticky="w", padx=(0, 22))
            e = ctk.CTkEntry(cell, textvariable=var, width=width, height=32)
            e.pack(side="left")
            if on_focus_out:
                e.bind("<FocusOut>", on_focus_out)
                e.bind("<Return>", on_focus_out)
            if now_cmd:
                secondary_button(cell, "Now", now_cmd, width=52, height=32).pack(side="left", padx=(6, 0))
            return e

        field(0, "Start (dd-mm-yyyy hh:mm)", self.start_var, 140, self.calculate_duration_from_dates,
              self.set_now_start)
        field(1, "End", self.end_var, 140, self.calculate_duration_from_dates, self.set_now_end)
        field(2, "Duration (e.g. 2h 30m)", self.duration_var, 190, self.calculate_end_from_duration)
        field(3, "Temperature (°C)", self.temp_var, 90)

        label(row, "Status", "small_bold", muted=True).grid(row=0, column=4, sticky="w")
        ctk.CTkComboBox(row, variable=self.status_var, values=STATUSES, state="readonly",
                        width=180, height=32).grid(row=1, column=4, sticky="w")

        label(inner, "Procedure / description", "small_bold", muted=True).pack(anchor="w", pady=(16, 4))
        self.desc_text = ctk.CTkTextbox(inner, height=240, wrap="word", font=font("body"))
        self.desc_text.pack(fill="x")
        self.desc_text.insert("1.0", "1. ")
        self.desc_text.bind("<Return>", self.auto_number_list)
        label(inner, "Tip: press Enter on a numbered line to start the next step.", "small",
              muted=True).pack(anchor="w", pady=(4, 0))

        self.create_analyses_section()

    def create_analyses_section(self):
        sec = card(self.scroll_frame)
        sec.pack(fill="x", padx=12, pady=(6, 18))
        header = ctk.CTkFrame(sec, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(14, 4))
        label(header, "Analyses", "h2").pack(side="left")
        label(header, "NMR, LCMS, TLC … files are copied into the reaction's folder", "small",
              muted=True).pack(side="left", padx=10)
        ctk.CTkButton(header, text="+  Add", width=80, height=28, font=font("bold"),
                      fg_color=TEAL_SOFT, hover_color=SECONDARY_HOVER, text_color=TEAL,
                      command=self.add_analysis).pack(side="right")

        self.analyses_list_frame = ctk.CTkFrame(sec, fg_color="transparent")
        self.analyses_list_frame.pack(fill="x", padx=18, pady=(0, 14))

    # ------------------------------------------------------------------ form state
    def reset_form(self):
        self.current_filepath = None
        for var in (self.reaction_code_var, self.reaction_name_var, self.start_var, self.end_var,
                    self.duration_var, self.temp_var, self.main_var):
            var.set("")
        self.status_var.set("Planned")

        self.desc_text.delete("1.0", "end")
        self.desc_text.insert("1.0", "1. ")

        for cat in self.categories:
            for row in list(self.rows[cat]):
                self.delete_row(row)

        self.overview_generation += 1
        self.overview_card.pack_forget()
        clear_image(self.overview_label)
        self.last_overview_image = None

        for entry in list(self.analyses):
            entry["frame"].destroy()
        self.analyses.clear()

    # ------------------------------------------------------------------ analyses
    def _format_file_list(self, files):
        return ", ".join(files) if files else "No files attached"

    def add_analysis(self, data=None):
        row_frame = ctk.CTkFrame(self.analyses_list_frame, fg_color=APP_BG, corner_radius=10)
        row_frame.pack(fill="x", pady=4)

        type_var = tk.StringVar(value=(data or {}).get("type", ""))
        entry = {"id": str(uuid.uuid4()), "type_var": type_var,
                 "files": list((data or {}).get("files", [])), "frame": row_frame}

        cb = ctk.CTkComboBox(row_frame, variable=type_var, values=self.analysis_types, width=220, height=32,
                             command=lambda v: self.register_analysis_type(v))
        cb.pack(side="left", padx=(10, 12), pady=8)
        cb.bind("<FocusOut>", lambda e, v=type_var: self.register_analysis_type(v.get()))
        entry["combobox"] = cb

        files_label = label(row_frame, self._format_file_list(entry["files"]), "small", muted=True,
                            anchor="w", justify="left", wraplength=620)
        files_label.pack(side="left", fill="x", expand=True)
        entry["files_label"] = files_label

        icon_button(row_frame, "🗑", lambda e=entry: self.delete_analysis(e), danger=True).pack(
            side="right", padx=(4, 10))
        secondary_button(row_frame, "📎  Add files", lambda e=entry: self.upload_analysis_files(e),
                         width=110, height=30).pack(side="right", padx=4)

        self.analyses.append(entry)
        return entry

    def delete_analysis(self, entry):
        entry["frame"].destroy()
        self.analyses.remove(entry)
        if self.current_filepath:
            self.save_data(silent=True)

    def get_analysis_dir(self, analysis_type):
        safe_type = re.sub(r'[\\/*?:"<>|]', "", analysis_type).strip() or "Misc"
        return os.path.join(analysis_folder_for(self.current_filepath), safe_type)

    def upload_analysis_files(self, entry):
        if not self.current_filepath:
            messagebox.showinfo("Save first", "Please save the reaction before attaching analysis files "
                                              "(the files are stored in a folder named after the reaction).",
                                parent=self)
            return
        analysis_type = entry["type_var"].get().strip()
        if not analysis_type:
            messagebox.showwarning("Missing type", "Please enter an analysis type before attaching files.",
                                   parent=self)
            return
        self.register_analysis_type(analysis_type)

        filepaths = filedialog.askopenfilenames(title=f"Select files for '{analysis_type}'")
        if not filepaths:
            return
        dest_dir = self.get_analysis_dir(analysis_type)
        os.makedirs(dest_dir, exist_ok=True)
        for src in filepaths:
            fname = os.path.basename(src)
            try:
                shutil.copyfile(src, os.path.join(dest_dir, fname))
                if fname not in entry["files"]:
                    entry["files"].append(fname)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to copy '{fname}': {e}", parent=self)
        entry["files_label"].configure(text=self._format_file_list(entry["files"]))
        self.save_data(silent=True)

    # ------------------------------------------------------------------ times
    def set_now_start(self):
        self.start_var.set(datetime.now().strftime("%d-%m-%Y %H:%M"))
        self.calculate_duration_from_dates()

    def set_now_end(self):
        self.end_var.set(datetime.now().strftime("%d-%m-%Y %H:%M"))
        self.calculate_duration_from_dates()

    def calculate_duration_from_dates(self, event=None):
        fmt = "%d-%m-%Y %H:%M"
        start_str, end_str = self.start_var.get().strip(), self.end_var.get().strip()
        if start_str and end_str:
            try:
                start_dt = datetime.strptime(start_str, fmt)
                end_dt = datetime.strptime(end_str, fmt)
                if end_dt >= start_dt:
                    self.duration_var.set(self.format_timedelta(end_dt - start_dt))
            except ValueError:
                pass

    def calculate_end_from_duration(self, event=None):
        fmt = "%d-%m-%Y %H:%M"
        start_str, dur_str = self.start_var.get().strip(), self.duration_var.get().strip()
        if start_str and dur_str:
            try:
                start_dt = datetime.strptime(start_str, fmt)
                td = self.parse_duration(dur_str)
                if td:
                    self.end_var.set((start_dt + td).strftime(fmt))
                    self.duration_var.set(self.format_timedelta(td))
            except ValueError:
                pass

    def format_timedelta(self, td):
        total_seconds = int(td.total_seconds())
        if total_seconds == 0:
            return "0 seconds"
        days, rem = divmod(total_seconds, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)
        parts = []
        if days > 0: parts.append(f"{days} day{'s' if days != 1 else ''}")
        if hours > 0: parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
        if minutes > 0: parts.append(f"{minutes} min{'s' if minutes != 1 else ''}")
        if seconds > 0: parts.append(f"{seconds} sec{'s' if seconds != 1 else ''}")
        return ", ".join(parts)

    def parse_duration(self, d_str):
        days = sum(map(int, re.findall(r'(\d+)\s*d', d_str, re.I)))
        hours = sum(map(int, re.findall(r'(\d+)\s*h', d_str, re.I)))
        mins = sum(map(int, re.findall(r'(\d+)\s*m', d_str, re.I)))
        secs = sum(map(int, re.findall(r'(\d+)\s*s', d_str, re.I)))
        if days == 0 and hours == 0 and mins == 0 and secs == 0:
            match = re.match(r'^\s*(\d+)\s*$', d_str)
            if match:
                mins = int(match.group(1))
            else:
                return None
        return timedelta(days=days, hours=hours, minutes=mins, seconds=secs)

    def auto_number_list(self, event):
        current_line = self.desc_text.get("insert linestart", "insert lineend")
        match = re.match(r'^(\d+)\.\s*(.*)', current_line)
        if match:
            num, content = int(match.group(1)), match.group(2)
            if not content:
                self.desc_text.delete("insert linestart", "insert lineend")
                return
            self.desc_text.insert("insert", f"\n{num + 1}. ")
            return "break"

    # ------------------------------------------------------------------ compound rows
    def add_row(self, category, data=None):
        grid = self.section_frames[category]
        row_id = str(uuid.uuid4())
        grid_row = max((r["grid_row"] for r in self.rows[category]), default=0) + 1

        row_data = {
            "id": row_id, "category": category, "grid_row": grid_row, "widgets": [],
            "auto_lookup": tk.BooleanVar(value=True), "is_loading": False, "spinner_label": None,
        }
        for key in self.ROW_KEYS:
            row_data[key] = tk.StringVar()

        if data:
            for key in self.ROW_KEYS:
                if data.get(key):
                    row_data[key].set(data[key])
            if "auto_lookup" in data:
                row_data["auto_lookup"].set(data["auto_lookup"])
            if category == "Starting Materials" and data.get("is_main"):
                self.main_var.set(row_id)

        compound_entry = self.compound_db.get(row_data["name"].get())
        if compound_entry and not row_data["trivial_name"].get():
            row_data["trivial_name"].set(compound_entry.get("trivial_name", ""))

        if category == "Starting Materials" and not self.main_var.get():
            self.main_var.set(row_id)

        def place(widget, col, sticky="ew"):
            widget.grid(row=grid_row, column=col, padx=2, pady=3, sticky=sticky)
            row_data["widgets"].append(widget)

        if category == "Starting Materials":
            place(ctk.CTkRadioButton(grid, text="", variable=self.main_var, value=row_id, width=22,
                                     radiobutton_width=18, radiobutton_height=18), 0, "")

        place(ctk.CTkSwitch(grid, text="", variable=row_data["auto_lookup"], width=40,
                            switch_width=34, switch_height=17), 1, "")

        for col_idx, key in enumerate(self.ROW_KEYS, start=2):
            width = self.columns[col_idx][1]
            if key == "name":
                w = ctk.CTkComboBox(grid, variable=row_data["name"], values=self.compound_display_names(),
                                    width=width, height=30,
                                    command=lambda v, r=row_data: self.autofill_compound(r))
            else:
                w = ctk.CTkEntry(grid, textvariable=row_data[key], width=width, height=30,
                                 justify="left" if key in ("trivial_name", "smiles") else "center")
                if key == "yield_val" and category != "Products":
                    w.configure(state="disabled", fg_color=APP_BG, border_color=CARD_BORDER)
                if key == "cas":
                    w.bind("<FocusOut>", lambda e, r=row_data: self.on_cas_entered(r))
                    w.bind("<Return>", lambda e, r=row_data: self.on_cas_entered(r))
                elif key == "smiles":
                    w.bind("<FocusOut>", lambda e, r=row_data: self.on_smiles_entered(r))
                    w.bind("<Return>", lambda e, r=row_data: self.on_smiles_entered(r))
            place(w, col_idx)

        btn_db = icon_button(grid, "💾", lambda r=row_data: self.save_to_db(r))
        place(btn_db, 13, "")
        Tooltip(btn_db, "Save this compound to the local compound database")
        btn_del = icon_button(grid, "✕", lambda r=row_data: self.delete_row(r), danger=True)
        place(btn_del, 14, "")
        Tooltip(btn_del, "Remove this row")

        lbl_status = ctk.CTkLabel(grid, text="", width=24, font=font("status"), text_color=TEAL)
        place(lbl_status, 15, "")
        row_data["spinner_label"] = lbl_status

        self.rows[category].append(row_data)
        self.update_section_count(category)
        return row_data

    def start_spinner(self, row_data):
        if row_data.get("is_loading"):
            return
        row_data["is_loading"] = True
        spinner = row_data["spinner_label"]
        spinner.configure(text_color=TEAL)
        frames = ["◐", "◓", "◑", "◒"]

        def animate(idx=0):
            if row_data.get("is_loading") and spinner.winfo_exists():
                spinner.configure(text=frames[idx % len(frames)])
                self.after(120, animate, idx + 1)
        animate()

    def stop_spinner(self, row_data, success=True):
        row_data["is_loading"] = False
        spinner = row_data["spinner_label"]
        if not spinner.winfo_exists():
            return
        if success:
            spinner.configure(text="✓", text_color=SUCCESS_TEXT)
            self.after(2000, lambda: spinner.configure(text="")
                       if spinner.winfo_exists() and not row_data.get("is_loading") else None)
        else:
            spinner.configure(text="")

    def lookup_local_db(self, cas=None, smiles=None):
        cas_clean = cas.strip() if cas else None
        smiles_clean = smiles.strip() if smiles else None
        for name, entry in self.compound_db.items():
            if (cas_clean and str(entry.get("cas", "")).strip() == cas_clean) or \
               (smiles_clean and str(entry.get("smiles", "")).strip() == smiles_clean):
                result = entry.copy()
                result["name"] = name
                return result
        return None

    def _lookup_online(self, row_data, resolver, value, success_keys):
        self.start_spinner(row_data)

        def task():
            try:
                resolved = resolver(value)
            except Exception:
                resolved = None

            def update_ui():
                if row_data not in self.rows[row_data["category"]]:
                    return  # row was deleted meanwhile
                self.apply_resolved_data(row_data, resolved)
                self.stop_spinner(row_data, success=bool(resolved and any(resolved.get(k) for k in success_keys)))
            self.after(0, update_ui)

        threading.Thread(target=task, daemon=True).start()

    def on_cas_entered(self, row_data):
        if not row_data["auto_lookup"].get() or row_data.get("is_loading"):
            return
        cas_val = row_data["cas"].get().strip()
        if not cas_val or cas_val == "N/A":
            return
        local_match = self.lookup_local_db(cas=cas_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["smiles"].get().strip():
                self.stop_spinner(row_data, success=True)
                return
        self._lookup_online(row_data, cas_fn.resolve_from_cas, cas_val, ("smiles", "mw"))

    def on_smiles_entered(self, row_data):
        if not row_data["auto_lookup"].get() or row_data.get("is_loading"):
            return
        smiles_val = row_data["smiles"].get().strip()
        if not smiles_val:
            return
        local_match = self.lookup_local_db(smiles=smiles_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["cas"].get().strip():
                self.stop_spinner(row_data, success=True)
                return
        self._lookup_online(row_data, cas_fn.resolve_from_smiles, smiles_val, ("cas", "mw"))

    def apply_resolved_data(self, row_data, data):
        if not data:
            return
        for key in ("smiles", "cas", "mw", "density", "trivial_name", "name"):
            value = data.get(key)
            if value not in (None, "") and not row_data[key].get().strip():
                row_data[key].set(str(value))

    def autofill_compound(self, row_data):
        name, data = self.compound_from_display_name(row_data["name"].get())
        if data:
            row_data["name"].set(name)
            for key in ("trivial_name", "cas", "smiles", "mw", "density"):
                row_data[key].set(data.get(key, ""))

    def save_to_db(self, row_data):
        name = row_data["name"].get().strip()
        canonical_name, _ = self.compound_from_display_name(name)
        if canonical_name:
            name = canonical_name
        if not name:
            messagebox.showwarning("Warning", "Please enter a compound name to save.", parent=self)
            return
        self.compound_db[name] = {
            "trivial_name": row_data["trivial_name"].get().strip(),
            "cas": row_data["cas"].get(), "smiles": row_data["smiles"].get(),
            "mw": row_data["mw"].get(), "density": row_data["density"].get(),
        }
        row_data["name"].set(name)
        with open(self.db_path, "w") as f:
            json.dump(self.compound_db, f, indent=4)

        values = self.compound_display_names()
        for row in self.get_all_rows():
            for widget in row["widgets"]:
                if isinstance(widget, ctk.CTkComboBox):
                    widget.configure(values=values)
        messagebox.showinfo("Database", f"'{name}' saved.", parent=self)

    def delete_row(self, row_data):
        for widget in row_data["widgets"]:
            widget.destroy()
        self.rows[row_data["category"]].remove(row_data)
        if self.main_var.get() == row_data["id"]:
            self.main_var.set("")
        self.update_section_count(row_data["category"])

    def get_all_rows(self):
        return [row for cat in self.categories for row in self.rows[cat]]

    # ------------------------------------------------------------------ stoichiometry
    def calculate(self):
        all_rows = self.get_all_rows()
        main_id = self.main_var.get()
        main_row = next((r for r in self.rows["Starting Materials"] if r["id"] == main_id), None)
        if not main_row:
            messagebox.showwarning("Missing data", "Please select a Main compound using the radio buttons.",
                                   parent=self)
            return

        def get_f(var):
            try:
                return float(var.get())
            except ValueError:
                return None

        def set_f(var, val):
            if val is not None:
                var.set(f"{val:.4f}".rstrip('0').rstrip('.'))

        for row in all_rows:
            mw, mass = get_f(row["mw"]), get_f(row["mass"])
            vol, den = get_f(row["volume"]), get_f(row["density"])
            if mass is None and vol is not None and den is not None:
                mass = vol * den
                set_f(row["mass"], mass)
            if mass is not None and mw is not None:
                set_f(row["moles"], mass / mw)

        main_moles = get_f(main_row["moles"])
        main_row["eq"].set("1")
        if main_moles is None:
            messagebox.showwarning("Missing data", "The main compound needs enough data (Mass + MW) to "
                                                   "calculate moles.", parent=self)
            return

        for row in all_rows:
            if row["id"] == main_id:
                continue
            mw, mass, moles = get_f(row["mw"]), get_f(row["mass"]), get_f(row["moles"])
            den, eq, yield_val = get_f(row["density"]), get_f(row["eq"]), get_f(row["yield_val"])

            if row["category"] == "Products":
                if eq is None:
                    eq = 1.0
                    set_f(row["eq"], eq)
                theoretical_moles = main_moles * eq
                if moles is not None:
                    set_f(row["yield_val"], moles / theoretical_moles * 100)
                elif yield_val is not None:
                    moles = theoretical_moles * (yield_val / 100.0)
                    set_f(row["moles"], moles)
                    if mw is not None:
                        mass = moles * mw
                        set_f(row["mass"], mass)
            else:
                if moles is None and eq is not None:
                    moles = eq * main_moles
                    set_f(row["moles"], moles)
                    if mw is not None:
                        mass = moles * mw
                        set_f(row["mass"], mass)
                elif moles is not None:
                    set_f(row["eq"], moles / main_moles)

            if get_f(row["volume"]) is None and mass is not None and den is not None:
                set_f(row["volume"], mass / den)

    # ------------------------------------------------------------------ overview
    def overview_inputs(self):
        """Snapshot of what the scheme needs, read on the GUI thread."""
        def entries(cats, with_yield=False):
            return [{"smiles": r["smiles"].get(), "name": self.overview_name(r),
                     "yield": r["yield_val"].get() if with_yield else ""}
                    for cat in cats for r in self.rows[cat] if r["name"].get() or r["smiles"].get()]

        cond = []
        if self.temp_var.get():
            cond.append(f"{self.temp_var.get()} \u00b0C")
        if self.duration_var.get():
            cond.append(self.duration_var.get())
        return (entries(["Starting Materials"]), entries(["Reactants", "Solvents"]),
                entries(["Products"], True), " / ".join(cond))

    def show_overview_image(self, pil_img, hint=""):
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        avail = max(600, self.scroll_frame.winfo_width() / scale - 90)
        size = fit_size(pil_img, avail, 520)
        if pil_img.width / scale < size[0]:  # never blow the image up beyond its own pixels
            size = (round(pil_img.width / scale), round(pil_img.height / scale))
        img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=size)
        self.overview_label.configure(image=img, text="")
        self.overview_label.image = img
        self.overview_hint.configure(text=hint)
        self.show_overview_card()

    def generate_overview(self):
        sm, rs, prod, cond = self.overview_inputs()
        if not sm and not prod:
            messagebox.showinfo("Nothing to draw", "Add at least one starting material or product first.",
                                parent=self)
            return
        self.overview_generation += 1
        generation = self.overview_generation
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        px_per_pt = self.winfo_fpixels("1p")
        engine = ENGINE_LABELS[chem_backend.get_mode()]

        clear_image(self.overview_label, f"Drawing structures with {engine}…")
        self.overview_hint.configure(text="")
        self.show_overview_card()

        def task():
            try:
                img = build_scheme_image(sm, rs, prod, cond, scale=scale, px_per_pt=px_per_pt)
            except Exception:
                img = None

            def done():
                if generation != self.overview_generation:
                    return  # another reaction was opened meanwhile
                self.last_overview_image = img
                if img is None:
                    self.overview_label.configure(text="Could not draw the scheme.")
                else:
                    self.show_overview_image(img, f"Drawn with {engine} · saved with the reaction")
            self.after(0, done)

        threading.Thread(target=task, daemon=True).start()

    # ------------------------------------------------------------------ save / load
    def save_data(self, silent=False):
        code = self.reaction_code_var.get().strip()
        name = self.reaction_name_var.get().strip()
        fname = clean_filename(code, name)
        filepath = os.path.join(REACTIONS_DIR, fname)

        data = {
            "reaction_code": code, "reaction_name": name,
            "main_id": self.main_var.get(), "start_time": self.start_var.get(),
            "end_time": self.end_var.get(), "duration": self.duration_var.get(),
            "temperature": self.temp_var.get(), "status": self.status_var.get(),
            "description": self.desc_text.get("1.0", "end").strip(),
            "categories": {}, "analyses": [],
        }
        for cat in self.categories:
            data["categories"][cat] = [{
                "is_main": row["id"] == self.main_var.get(),
                "auto_lookup": row["auto_lookup"].get(),
                **{key: row[key].get() for key in self.ROW_KEYS},
            } for row in self.rows[cat]]
        for entry in self.analyses:
            data["analyses"].append({"type": entry["type_var"].get(), "files": entry["files"]})

        with open(filepath, "w") as f:
            json.dump(data, f, indent=4)

        if self.last_overview_image is not None:
            try:
                self.last_overview_image.save(overview_preview_path(filepath))
            except Exception:
                pass

        self.current_filepath = filepath
        if not silent:
            messagebox.showinfo("Saved", f"Reaction saved as:\n{fname}", parent=self)

    def load_data(self, filepath):
        self.reset_form()
        self.current_filepath = filepath
        with open(filepath, "r") as f:
            data = json.load(f)

        self.reaction_code_var.set(data.get("reaction_code", ""))
        self.reaction_name_var.set(data.get("reaction_name", ""))
        self.start_var.set(data.get("start_time", ""))
        self.end_var.set(data.get("end_time", ""))
        self.duration_var.set(data.get("duration", ""))
        self.temp_var.set(data.get("temperature", ""))
        self.status_var.set(data.get("status", "Planned"))
        self.desc_text.delete("1.0", "end")
        self.desc_text.insert("1.0", data.get("description", "1. "))

        for cat in self.categories:
            for row_data in data.get("categories", {}).get(cat, []):
                self.add_row(cat, row_data)
        for analysis_data in data.get("analyses", []):
            self.add_analysis(analysis_data)

        # Show the saved overview straight away (fast and works offline); regenerate otherwise.
        preview = overview_preview_path(filepath)
        if os.path.exists(preview):
            try:
                self.update_idletasks()
                self.show_overview_image(Image.open(preview).convert("RGB"),
                                         "Saved overview · press “Generate overview” to redraw")
                return
            except Exception:
                pass
        if any(r["smiles"].get() or r["name"].get() for r in self.get_all_rows()):
            self.generate_overview()


# =============================================================================
# Main window
# =============================================================================
class ELNApp(ctk.CTk):
    """Main window: shared header bar plus the dashboard and editor views."""
    def __init__(self):
        self.settings = load_settings()
        ctk.set_appearance_mode(self.settings.get("appearance", "light"))
        apply_theme()
        super().__init__()
        self.title("Electronic Lab Notebook")
        self.geometry("1440x880")
        self.minsize(1100, 650)

        chem_backend.set_mode(self.settings.get("engine", chem_backend.RDKIT))

        self.create_header()
        self.container = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.container.pack(fill="both", expand=True)

        self.dashboard_frame = DashboardFrame(self.container, self)
        self.editor_frame = EditorFrame(self.container, self)
        self.show_dashboard()

        if os.name == "nt":
            self.after(0, lambda: self.state("zoomed"))

    def create_header(self):
        header = ctk.CTkFrame(self, fg_color=HEADER_BG, corner_radius=0, height=58,
                              border_width=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=CARD_BORDER, height=1, corner_radius=0).pack(fill="x")

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.pack(side="left", padx=24)
        ctk.CTkLabel(brand, text="⚗", font=ctk.CTkFont(size=22), text_color=TEAL).pack(side="left")
        label(brand, "Electronic Lab Notebook", "h2").pack(side="left", padx=(8, 0))

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=24)

        self.dark_var = tk.BooleanVar(value=ctk.get_appearance_mode().lower() == "dark")
        ctk.CTkSwitch(right, text="Dark mode", variable=self.dark_var, command=self.toggle_appearance,
                      font=font("body"), text_color=TEXT).pack(side="right", padx=(24, 0))

        self.engine_seg = ctk.CTkSegmentedButton(
            right, values=[ENGINE_LABELS[chem_backend.RDKIT], ENGINE_LABELS[chem_backend.PUBCHEM]],
            command=self.on_engine_changed, font=font("bold"), height=32,
            unselected_color=("#8D969E", "#3A4147"), unselected_hover_color=("#77818A", "#465057"),
            fg_color=("#8D969E", "#3A4147"), text_color=("#FFFFFF", "#FFFFFF"),
            text_color_disabled=("#E5E7EB", "#9AA4AE"))
        self.engine_seg.pack(side="right")
        self.engine_seg.set(ENGINE_LABELS[chem_backend.get_mode()])
        self.engine_label = label(right, "Structures & MW", "small_bold", muted=True)
        self.engine_label.pack(side="right", padx=(0, 10))

        if not chem_backend.RDKIT_AVAILABLE:
            self.engine_seg.configure(state="disabled")
            pill = ctk.CTkLabel(right, text="⚠  RDKit disabled", fg_color=WARNING_BG, text_color=WARNING_TEXT,
                                corner_radius=10, height=26, padx=10, font=font("small_bold"))
            pill.pack(side="right", padx=(0, 14))
            Tooltip(pill, "RDKit could not be loaded on this computer, so structures and molecular "
                          "weights come from PubChem (internet needed).\n\n"
                          f"Reason: {chem_backend.RDKIT_ERROR}")
            Tooltip(self.engine_seg, "RDKit is not available on this computer, so PubChem is used.")
        else:
            Tooltip(self.engine_seg, "RDKit draws structures and calculates MW on this computer (offline). "
                                     "PubChem does it online.")

    def toggle_appearance(self):
        mode = "dark" if self.dark_var.get() else "light"
        ctk.set_appearance_mode(mode)
        self.settings["appearance"] = mode
        save_settings(self.settings)

    def on_engine_changed(self, value):
        mode = chem_backend.set_mode(ENGINE_FROM_LABEL.get(value, chem_backend.PUBCHEM))
        self.engine_seg.set(ENGINE_LABELS[mode])
        self.settings["engine"] = mode
        save_settings(self.settings)
        if self.editor_frame.winfo_ismapped() and self.editor_frame.overview_card.winfo_ismapped():
            self.editor_frame.generate_overview()

    def show_dashboard(self):
        self.editor_frame.pack_forget()
        self.dashboard_frame.refresh_dashboard(preserve_selection=True)
        self.dashboard_frame.pack(fill="both", expand=True)

    def open_editor(self, filepath=None):
        self.dashboard_frame.pack_forget()
        self.editor_frame.pack(fill="both", expand=True)
        if filepath:
            self.editor_frame.load_data(filepath)
        else:
            self.editor_frame.reset_form()
            self.editor_frame.add_row("Starting Materials")
        self.editor_frame.scroll_frame._parent_canvas.yview_moveto(0)


if __name__ == "__main__":
    app = ELNApp()
    app.mainloop()
