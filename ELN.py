import importlib
import tkinter as tk
from tkinter import simpledialog, filedialog, messagebox
import ttkbootstrap as tb
from ttkbootstrap.constants import *
import json
import uuid
import os
import shutil
import threading
from datetime import datetime, timedelta
import re
import CAS_functions as cas_fn

# --- RDKit and PIL Imports for Image Generation ---
from PIL import Image, ImageTk, ImageDraw, ImageFont
from rdkit import Chem
from rdkit.Chem import Draw
from rdkit.Chem import rdDepictor

try:
    ScrolledFrame = importlib.import_module("ttkbootstrap.widgets.scrolled").ScrolledFrame
except ImportError:
    ScrolledFrame = importlib.import_module("ttkbootstrap.scrolled").ScrolledFrame

REACTIONS_DIR = os.path.join(os.path.dirname(__file__), "reactions")
os.makedirs(REACTIONS_DIR, exist_ok=True)


def overview_preview_path(json_path):
    """Path of the cached overview-snapshot PNG that sits next to a reaction's JSON file."""
    base, _ = os.path.splitext(json_path)
    return base + "_overview.png"


# "DejaVuSans.ttf" is a Linux font and is usually NOT resolvable by bare filename via
# PIL's ImageFont.truetype() on Windows or macOS. When that lookup fails, PIL silently
# falls back to ImageFont.load_default(), which (on most Pillow versions) renders a
# fixed ~10px bitmap font that ignores whatever size was requested -- this is why the
# reaction-overview snapshot can come out with tiny, non-scaling text on some machines
# even though the size passed to truetype() looks correct in the code. Probe a list of
# fonts that are actually present on the current OS instead of assuming DejaVu exists.
_REGULAR_FONT_CANDIDATES = [
    "DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arial.ttf", "C:\\Windows\\Fonts\\segoeui.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc",
]
_BOLD_FONT_CANDIDATES = [
    "DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Helvetica-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf", "C:\\Windows\\Fonts\\segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]
_ITALIC_FONT_CANDIDATES = [
    "DejaVuSans-Oblique.ttf", "Arial Italic.ttf", "ariali.ttf", "Helvetica-Oblique.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
    "C:\\Windows\\Fonts\\ariali.ttf", "C:\\Windows\\Fonts\\segoeuii.ttf",
    "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
]
_resolved_font_paths = {}


def _resolve_font(candidates):
    """Return the first font name/path in `candidates` that PIL can actually load,
    caching the result so we only probe the filesystem once per run."""
    key = id(candidates)
    if key in _resolved_font_paths:
        return _resolved_font_paths[key]
    found = None
    for name in candidates:
        try:
            ImageFont.truetype(name, 10)
            found = name
            break
        except Exception:
            continue
    _resolved_font_paths[key] = found
    return found


def load_scaled_font(size, bold=False, italic=False):
    """Load a TrueType font at an exact pixel size, falling back gracefully (and still
    honoring `size`) if no scalable font can be found on this system."""
    if italic:
        candidates = _ITALIC_FONT_CANDIDATES
    elif bold:
        candidates = _BOLD_FONT_CANDIDATES
    else:
        candidates = _REGULAR_FONT_CANDIDATES
    path = _resolve_font(candidates)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()  # older Pillow: ignores size, small bitmap font


def analysis_folder_for(json_path):
    """Per-reaction folder (under REACTIONS_DIR) holding uploaded analysis files."""
    base = os.path.splitext(os.path.basename(json_path))[0]
    return os.path.join(REACTIONS_DIR, base)


class CopyDialog(tb.Toplevel):
    """Custom dialog to request new Reaction Code and Name for copying."""
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Copy Reaction")
        self.resizable(False, False)
        self.result = None

        tb.Label(self, text="New Reaction Code:").pack(anchor=W, padx=15, pady=(15, 2))
        self.code_entry = tb.Entry(self)
        self.code_entry.pack(fill=X, padx=15)

        tb.Label(self, text="New Reaction Name:").pack(anchor=W, padx=15, pady=(10, 2))
        self.name_entry = tb.Entry(self)
        self.name_entry.pack(fill=X, padx=15)

        btn_frame = tb.Frame(self)
        btn_frame.pack(fill=X, padx=15, pady=15)
        tb.Button(btn_frame, text="Cancel", bootstyle=SECONDARY, command=self.destroy).pack(side=RIGHT, padx=5)
        tb.Button(btn_frame, text="Save Copy", bootstyle=SUCCESS, command=self.on_submit).pack(side=RIGHT)

        self.update_idletasks()
        width = max(380, self.winfo_reqwidth())
        height = max(180, self.winfo_reqheight())
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

        self.transient(parent)
        self.grab_set()

    def on_submit(self):
        code = self.code_entry.get().strip()
        name = self.name_entry.get().strip()
        if not code and not name:
            messagebox.showwarning("Warning", "Please provide a code or name for the copied reaction.", parent=self)
            return
        self.result = (code, name)
        self.destroy()


class DashboardFrame(tb.Frame):
    """Start page showing all saved reactions, scheme thumbnails, and quick action buttons."""
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.selected_file = None
        self.selected_card = None
        self.card_references = {}
        self.preview_images = []  # Prevents garbage collection of PhotoImages

        self.create_top_bar()
        
        self.scroll_frame = ScrolledFrame(self, padding=15)
        self.scroll_frame.pack(fill=BOTH, expand=True)

        self.refresh_dashboard()

    def create_top_bar(self):
        top_bar = tb.Frame(self, padding=10, bootstyle="secondary")
        top_bar.pack(fill=X)

        tb.Label(top_bar, text="Reaction Dashboard", font=("Helvetica", 14, "bold"), bootstyle="inverse-secondary").pack(side=LEFT, padx=10)

        self.btn_new = tb.Button(top_bar, text="+ New Reaction", bootstyle=SUCCESS, command=self.on_new_reaction)
        self.btn_new.pack(side=LEFT, padx=15)

        self.btn_copy = tb.Button(top_bar, text="📋 Copy", bootstyle=SECONDARY, state=DISABLED, command=self.on_copy_reaction)
        self.btn_copy.pack(side=RIGHT, padx=5)

        self.btn_delete = tb.Button(top_bar, text="🗑 Delete", bootstyle=SECONDARY, state=DISABLED, command=self.on_delete_reaction)
        self.btn_delete.pack(side=RIGHT, padx=5)

    def refresh_dashboard(self, preserve_selection=False):
        preserved_file = self.selected_file if preserve_selection else None
        self.selected_file = None
        self.selected_card = None
        self.update_action_buttons()
        self.preview_images.clear()
        self.card_references.clear()

        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        json_files = [f for f in os.listdir(REACTIONS_DIR) if f.endswith(".json")]
        
        if not json_files:
            empty_lbl = tb.Label(self.scroll_frame, text="No saved reactions found in /reactions folder.", font=("Helvetica", 11, "italic"))
            empty_lbl.pack(pady=40)
            return

        for fname in sorted(json_files):
            fpath = os.path.join(REACTIONS_DIR, fname)
            try:
                with open(fpath, "r") as f:
                    data = json.load(f)
            except Exception:
                continue

            self.create_reaction_card(fpath, data)

        if preserved_file and preserved_file in self.card_references:
            self.select_card(preserved_file, self.card_references[preserved_file])

    def generate_mini_scheme(self, data):
        """Generates a small reaction scheme preview from saved SMILES data."""
        sm_smiles = [r.get("smiles") for r in data.get("categories", {}).get("Starting Materials", []) if r.get("smiles")]
        prod_smiles = [r.get("smiles") for r in data.get("categories", {}).get("Products", []) if r.get("smiles")]

        if not sm_smiles and not prod_smiles:
            return None

        combined_smiles = ".".join(sm_smiles) + ">>" + ".".join(prod_smiles)
        try:
            rxn = Chem.rdChemReactions.ReactionFromSmarts(combined_smiles, useSmiles=True)
            if rxn:
                pil_img = Draw.ReactionToImage(rxn, subImgSize=(120, 100))
                return ImageTk.PhotoImage(pil_img)
        except Exception:
            pass
        return None

    def create_reaction_card(self, fpath, data):
        code = data.get("reaction_code", "")
        name = data.get("reaction_name", "")
        full_title = f"{code}: {name}" if code and name else (code or name or "Unnamed Reaction")
        status = data.get("status", "Planned")

        card = tb.Frame(self.scroll_frame, bootstyle="light", padding=10)
        card.pack(fill=X, pady=5)

        # Content container
        info_frame = tb.Frame(card, bootstyle="light")
        info_frame.pack(side=LEFT, fill=BOTH, expand=True, padx=10)

        lbl_title = tb.Label(info_frame, text=full_title, font=("Helvetica", 12, "bold"), bootstyle="light-inverse")
        lbl_title.pack(anchor=W)

        # Status badge
        status_color = {
            "Done": "success",
            "Successful": "success",
            "Running": "info",
            "Planned": "secondary",
            "Not successful": "danger"
        }.get(status, "warning")
        lbl_status = tb.Label(info_frame, text=f"Status: {status}", font=("Helvetica", 9), bootstyle=f"{status_color}-inverse")
        lbl_status.pack(anchor=W, pady=(5, 0))

        # Scheme Image: prefer a cached "Generate Overview" snapshot if one was saved,
        # otherwise fall back to the auto-generated mini reaction scheme.
        scheme_img = None
        preview_path = overview_preview_path(fpath)
        if os.path.exists(preview_path):
            try:
                pil_img = Image.open(preview_path)
                pil_img.thumbnail((260, 150))
                scheme_img = ImageTk.PhotoImage(pil_img)
            except Exception:
                scheme_img = None
        if scheme_img is None:
            scheme_img = self.generate_mini_scheme(data)
        if scheme_img:
            self.preview_images.append(scheme_img)
            lbl_scheme = tb.Label(card, image=scheme_img, bootstyle="light")
            lbl_scheme.pack(side=RIGHT, padx=10)

        # Binds for Selection and Double-click Load
        elements = [card, info_frame, lbl_title, lbl_status]
        if scheme_img:
            elements.append(lbl_scheme)

        for el in elements:
            el.bind("<Button-1>", lambda e, fp=fpath, c=card: self.select_card(fp, c))
            el.bind("<Double-Button-1>", lambda e, fp=fpath: self.controller.open_editor(fp))

        self.card_references[fpath] = card

    def select_card(self, fpath, card_widget):
        if self.selected_card:
            self.selected_card.configure(bootstyle="light")
            for w in self.selected_card.winfo_children():
                w.configure(bootstyle="light")

        self.selected_file = fpath
        self.selected_card = card_widget
        self.selected_card.configure(bootstyle="primary")

        self.update_action_buttons()

    def update_action_buttons(self):
        if self.selected_file:
            self.btn_copy.configure(state=NORMAL, bootstyle=INFO)
            self.btn_delete.configure(state=NORMAL, bootstyle=DANGER)
        else:
            self.btn_copy.configure(state=DISABLED, bootstyle=SECONDARY)
            self.btn_delete.configure(state=DISABLED, bootstyle=SECONDARY)

    def on_new_reaction(self):
        self.controller.open_editor(filepath=None)

    def on_copy_reaction(self):
        if not self.selected_file or not os.path.exists(self.selected_file):
            return

        dialog = CopyDialog(self)
        self.wait_window(dialog)

        if dialog.result:
            new_code, new_name = dialog.result
            
            try:
                with open(self.selected_file, "r") as f:
                    data = json.load(f)

                data["reaction_code"] = new_code
                data["reaction_name"] = new_name

                raw_filename = f"{new_code} - {new_name}" if new_code and new_name else (new_code or new_name)
                clean_filename = re.sub(r'[\\/*?:"<>|]', "", raw_filename) + ".json"
                new_filepath = os.path.join(REACTIONS_DIR, clean_filename)

                with open(new_filepath, "w") as f:
                    json.dump(data, f, indent=4)

                old_preview = overview_preview_path(self.selected_file)
                if os.path.exists(old_preview):
                    shutil.copyfile(old_preview, overview_preview_path(new_filepath))

                old_analysis_dir = analysis_folder_for(self.selected_file)
                if os.path.isdir(old_analysis_dir):
                    shutil.copytree(old_analysis_dir, analysis_folder_for(new_filepath))

                self.refresh_dashboard()
                messagebox.showinfo("Success", f"Reaction copied to '{clean_filename}'")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to copy reaction: {str(e)}")

    def on_delete_reaction(self):
        if not self.selected_file:
            return

        confirm = messagebox.askyesno("Confirm Delete", "Are you sure you want to delete this reaction file?")
        if confirm:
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
                messagebox.showerror("Error", f"Failed to delete file: {str(e)}")


class EditorFrame(tb.Frame):
    """The ELN calculator and stoichiometry interface."""
    def __init__(self, parent, controller):
        super().__init__(parent)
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
        
        self.db_path = os.path.join(os.path.dirname(__file__), "compounds_db.json")
        self.load_compound_db()
        self.overview_images = []
        self.last_overview_image = None  # cached PIL snapshot of the last generated overview

        self.analyses = []  # list of {"id", "type_var", "files": [...], "frame", "files_label"}
        self.analysis_types_path = os.path.join(os.path.dirname(__file__), "analysis_types.json")
        self.load_analysis_types()

        self.columns = [
            ("Main", 5), ("Auto", 6), ("Compound Name", 18), ("Trivial Name", 18),
            ("CAS no", 11), ("SMILES", 14), ("MW", 8), ("Mass", 8), ("Volume", 8),
            ("Density", 8), ("Moles", 8), ("Eq", 8), ("% Yield", 8),
            ("Save", 5), ("Del", 5), ("Status", 7)
        ]
        
        self.create_widgets()

    def load_compound_db(self):
        if os.path.exists(self.db_path):
            with open(self.db_path, 'r') as f:
                try:
                    self.compound_db = json.load(f)
                except json.JSONDecodeError:
                    self.compound_db = {}
        else:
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
        return names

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
        if os.path.exists(self.analysis_types_path):
            with open(self.analysis_types_path, 'r') as f:
                try:
                    self.analysis_types = json.load(f)
                except json.JSONDecodeError:
                    self.analysis_types = []
        else:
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

    def create_widgets(self):
        nav_bar = tb.Frame(self, padding=5, bootstyle="secondary")
        nav_bar.pack(fill=X)
        tb.Button(nav_bar, text="← Back to Dashboard", bootstyle="secondary-outline", command=self.controller.show_dashboard).pack(side=LEFT, padx=5)

        control_frame = tb.Frame(self, padding=10)
        control_frame.pack(fill=X)

        tb.Label(control_frame, text="Reaction Code:", font=("Helvetica", 10, "bold")).pack(side=LEFT, padx=(0, 5))
        tb.Entry(control_frame, textvariable=self.reaction_code_var, width=12).pack(side=LEFT, padx=(0, 15))

        tb.Label(control_frame, text="Reaction Name:", font=("Helvetica", 10, "bold")).pack(side=LEFT, padx=(0, 5))
        tb.Entry(control_frame, textvariable=self.reaction_name_var, width=25).pack(side=LEFT, padx=(0, 20))
        
        tb.Button(control_frame, text="Calculate", bootstyle=PRIMARY, command=self.calculate).pack(side=LEFT, padx=5)
        tb.Button(control_frame, text="Generate Overview", bootstyle=SUCCESS, command=self.generate_overview).pack(side=LEFT, padx=5)
        
        tb.Button(control_frame, text="Save Reaction", bootstyle=INFO, command=self.save_data).pack(side=RIGHT, padx=5)
        
        self.scroll_frame = ScrolledFrame(self, padding=10)
        self.scroll_frame.pack(fill=BOTH, expand=True)

        self.overview_frame = tb.Frame(self.scroll_frame)
        self.overview_frame.pack(fill=X, pady=(0, 10))

        self.section_frames = {}
        for cat in self.categories:
            self.create_section(cat)
            
        self.create_eln_section()

    def reset_form(self):
        self.current_filepath = None
        self.reaction_code_var.set("")
        self.reaction_name_var.set("")
        self.start_var.set("")
        self.end_var.set("")
        self.duration_var.set("")
        self.temp_var.set("")
        self.status_var.set("Planned")
        self.main_var.set("")
        
        self.desc_text.delete("1.0", tk.END)
        self.desc_text.insert("1.0", "1. ")

        for cat in self.categories:
            for row in list(self.rows[cat]):
                self.delete_row(row)

        for widget in self.overview_frame.winfo_children():
            widget.destroy()
        self.overview_images.clear()
        self.last_overview_image = None

        for entry in list(self.analyses):
            entry["frame"].destroy()
        self.analyses.clear()

    def create_section(self, category):
        section_container = tb.Frame(self.scroll_frame)
        section_container.pack(fill=X, pady=(0, 20))
        
        header_frame = tb.Frame(section_container)
        header_frame.pack(fill=X, pady=5)
        
        add_btn = tb.Button(header_frame, text=f"+ {category}", bootstyle="success-outline", 
                            command=lambda c=category: self.add_row(c))
        add_btn.pack(side=LEFT)
        
        grid_frame = tb.Frame(section_container)
        grid_frame.pack(fill=X)
        
        for col_idx, (col_name, width) in enumerate(self.columns):
            lbl = tb.Label(grid_frame, text=col_name, font=("Helvetica", 9, "bold"), anchor="center", width=width)
            lbl.grid(row=0, column=col_idx, padx=2, pady=5)
            
        self.section_frames[category] = grid_frame

    def create_eln_section(self):
        eln_frame = tb.Frame(self.scroll_frame)
        eln_frame.pack(fill=BOTH, expand=True, pady=(10, 20))
        
        tb.Separator(eln_frame, orient="horizontal").pack(fill=X, pady=(0, 15))
        tb.Label(eln_frame, text="Electronic Lab Notebook Data", font=("Helvetica", 12, "bold")).pack(anchor=NW, pady=(0, 10))

        time_frame = tb.Frame(eln_frame)
        time_frame.pack(fill=X, pady=5)
        
        tb.Label(time_frame, text="Start:").pack(side=LEFT, padx=(0, 5))
        start_entry = tb.Entry(time_frame, textvariable=self.start_var, width=16)
        start_entry.pack(side=LEFT)
        start_entry.bind("<FocusOut>", self.calculate_duration_from_dates)
        tb.Button(time_frame, text="Now", bootstyle="secondary-outline", command=self.set_now_start).pack(side=LEFT, padx=5)
        
        tb.Label(time_frame, text="End:").pack(side=LEFT, padx=(15, 5))
        end_entry = tb.Entry(time_frame, textvariable=self.end_var, width=16)
        end_entry.pack(side=LEFT)
        end_entry.bind("<FocusOut>", self.calculate_duration_from_dates)
        tb.Button(time_frame, text="Now", bootstyle="secondary-outline", command=self.set_now_end).pack(side=LEFT, padx=5)
        
        tb.Label(time_frame, text="Duration:").pack(side=LEFT, padx=(15, 5))
        dur_entry = tb.Entry(time_frame, textvariable=self.duration_var, width=22)
        dur_entry.pack(side=LEFT)
        dur_entry.bind("<FocusOut>", self.calculate_end_from_duration)
        
        meta_frame = tb.Frame(eln_frame)
        meta_frame.pack(fill=X, pady=10)
        
        tb.Label(meta_frame, text="Temperature (°C):").pack(side=LEFT, padx=(0, 5))
        tb.Entry(meta_frame, textvariable=self.temp_var, width=10).pack(side=LEFT)
        
        tb.Label(meta_frame, text="Status:").pack(side=LEFT, padx=(20, 5))
        statuses = ["Planned", "Running", "Done", "Analyses Pending", "Successful", "Not successful"]
        tb.Combobox(meta_frame, textvariable=self.status_var, values=statuses, state="readonly", width=18).pack(side=LEFT)
        
        desc_frame = tb.Frame(eln_frame)
        desc_frame.pack(fill=BOTH, expand=True, pady=10)
        
        tb.Label(desc_frame, text="Procedure / Description:").pack(anchor=NW, pady=(0, 5))
        self.desc_text = tb.Text(desc_frame, height=12, wrap=WORD)
        self.desc_text.pack(fill=BOTH, expand=True)
        self.desc_text.insert("1.0", "1. ")
        self.desc_text.bind("<Return>", self.auto_number_list)

        self.create_analyses_section(eln_frame)

    def create_analyses_section(self, parent):
        analyses_frame = tb.Frame(parent)
        analyses_frame.pack(fill=X, pady=(10, 10))

        header_frame = tb.Frame(analyses_frame)
        header_frame.pack(fill=X, pady=(0, 5))
        tb.Label(header_frame, text="Analyses:", font=("Helvetica", 10, "bold")).pack(side=LEFT)
        tb.Button(header_frame, text="+ Analysis", bootstyle="success-outline",
                  command=self.add_analysis).pack(side=LEFT, padx=10)

        self.analyses_list_frame = tb.Frame(analyses_frame)
        self.analyses_list_frame.pack(fill=X)

    def _format_file_list(self, files):
        if not files:
            return "No files attached"
        return ", ".join(files)

    def add_analysis(self, data=None):
        row_frame = tb.Frame(self.analyses_list_frame, bootstyle="light", padding=6)
        row_frame.pack(fill=X, pady=3)

        type_var = tk.StringVar(value=(data or {}).get("type", ""))

        entry = {
            "id": str(uuid.uuid4()),
            "type_var": type_var,
            "files": list((data or {}).get("files", [])),
            "frame": row_frame,
        }

        tb.Label(row_frame, text="Type:").pack(side=LEFT, padx=(0, 5))
        cb = tb.Combobox(row_frame, textvariable=type_var, values=self.analysis_types, width=22)
        cb.pack(side=LEFT, padx=(0, 10))
        cb.bind("<FocusOut>", lambda e, v=type_var: self.register_analysis_type(v.get()))
        cb.bind("<<ComboboxSelected>>", lambda e, v=type_var: self.register_analysis_type(v.get()))
        entry["combobox"] = cb

        files_label = tb.Label(row_frame, text=self._format_file_list(entry["files"]),
                                font=("Helvetica", 9), bootstyle="secondary", wraplength=400, justify=LEFT)
        files_label.pack(side=LEFT, padx=10, fill=X, expand=True)
        entry["files_label"] = files_label

        tb.Button(row_frame, text="📎 Add Files", bootstyle="info-outline",
                  command=lambda e=entry: self.upload_analysis_files(e)).pack(side=RIGHT, padx=5)
        tb.Button(row_frame, text="🗑", bootstyle="danger-outline", width=3,
                  command=lambda e=entry: self.delete_analysis(e)).pack(side=RIGHT, padx=5)

        self.analyses.append(entry)
        return entry

    def delete_analysis(self, entry):
        entry["frame"].destroy()
        self.analyses.remove(entry)
        if self.current_filepath:
            self.save_data(silent=True)

    def get_analysis_dir(self, analysis_type):
        """Folder for a given analysis type's files, under a per-reaction folder in REACTIONS_DIR."""
        safe_type = re.sub(r'[\\/*?:"<>|]', "", analysis_type).strip() or "Misc"
        return os.path.join(analysis_folder_for(self.current_filepath), safe_type)

    def upload_analysis_files(self, entry):
        if not self.current_filepath:
            messagebox.showinfo("Save First", "Please save the reaction before attaching analysis files "
                                               "(the files are stored in a folder named after the reaction).",
                                 parent=self)
            return

        analysis_type = entry["type_var"].get().strip()
        if not analysis_type:
            messagebox.showwarning("Missing Type", "Please enter an analysis type before attaching files.", parent=self)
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

    def set_now_start(self):
        self.start_var.set(datetime.now().strftime("%d-%m-%Y %H:%M"))
        self.calculate_duration_from_dates()

    def set_now_end(self):
        self.end_var.set(datetime.now().strftime("%d-%m-%Y %H:%M"))
        self.calculate_duration_from_dates()

    def calculate_duration_from_dates(self, event=None):
        fmt = "%d-%m-%Y %H:%M"
        start_str = self.start_var.get().strip()
        end_str = self.end_var.get().strip()
        
        if start_str and end_str:
            try:
                start_dt = datetime.strptime(start_str, fmt)
                end_dt = datetime.strptime(end_str, fmt)
                if end_dt >= start_dt:
                    diff = end_dt - start_dt
                    self.duration_var.set(self.format_timedelta(diff))
            except ValueError:
                pass

    def calculate_end_from_duration(self, event=None):
        fmt = "%d-%m-%Y %H:%M"
        start_str = self.start_var.get().strip()
        dur_str = self.duration_var.get().strip()
        
        if start_str and dur_str:
            try:
                start_dt = datetime.strptime(start_str, fmt)
                td = self.parse_duration(dur_str)
                if td:
                    end_dt = start_dt + td
                    self.end_var.set(end_dt.strftime(fmt))
                    self.duration_var.set(self.format_timedelta(td))
            except ValueError:
                pass

    def format_timedelta(self, td):
        total_seconds = int(td.total_seconds())
        if total_seconds == 0: return "0 seconds"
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
            if match: mins = int(match.group(1))
            else: return None
        return timedelta(days=days, hours=hours, minutes=mins, seconds=secs)

    def auto_number_list(self, event):
        current_line = self.desc_text.get("insert linestart", "insert lineend")
        match = re.match(r'^(\d+)\.\s*(.*)', current_line)
        if match:
            num = int(match.group(1))
            content = match.group(2)
            if not content:
                self.desc_text.delete("insert linestart", "insert lineend")
                return
            self.desc_text.insert(tk.INSERT, f"\n{num + 1}. ")
            return "break"

    def add_row(self, category, data=None):
        grid_frame = self.section_frames[category]
        row_id = str(uuid.uuid4())
        
        if not self.rows[category]:
            current_grid_row = 1
        else:
            current_grid_row = max(r["grid_row"] for r in self.rows[category]) + 1
        
        row_data = {
            "id": row_id, "category": category, "grid_row": current_grid_row, "widgets": [], 
            "auto_lookup": tk.BooleanVar(value=True), "is_loading": False, "spinner_label": None,
            "name": tk.StringVar(), "trivial_name": tk.StringVar(),
            "cas": tk.StringVar(), "smiles": tk.StringVar(),
            "mw": tk.StringVar(), "mass": tk.StringVar(), "volume": tk.StringVar(),
            "density": tk.StringVar(), "moles": tk.StringVar(), "eq": tk.StringVar(), "yield_val": tk.StringVar()
        }
        
        if data:
            for key in ["name", "trivial_name", "cas", "smiles", "mw", "mass", "volume", "density", "moles", "eq", "yield_val"]:
                if key in data and data[key]: row_data[key].set(data[key])
            if "auto_lookup" in data: row_data["auto_lookup"].set(data["auto_lookup"])
            if category == "Starting Materials" and data.get("is_main"):
                self.main_var.set(row_id)

        compound_entry = self.compound_db.get(row_data["name"].get())
        if compound_entry and not row_data["trivial_name"].get():
            row_data["trivial_name"].set(compound_entry.get("trivial_name", ""))

        if category == "Starting Materials" and not self.main_var.get():
            self.main_var.set(row_id)

        if category == "Starting Materials":
            rb = tb.Radiobutton(grid_frame, variable=self.main_var, value=row_id, bootstyle="info")
            rb.grid(row=current_grid_row, column=0, pady=2)
            row_data["widgets"].append(rb)
        
        toggle_btn = tb.Checkbutton(grid_frame, text="Auto", variable=row_data["auto_lookup"], bootstyle="success-square-toggle")
        toggle_btn.grid(row=current_grid_row, column=1, padx=2, pady=2)
        row_data["widgets"].append(toggle_btn)
        
        keys = ["name", "trivial_name", "cas", "smiles", "mw", "mass", "volume", "density", "moles", "eq", "yield_val"]
        for col_idx, key in enumerate(keys, start=2):
            width = self.columns[col_idx][1]
            if key == "name":
                cb = tb.Combobox(grid_frame, textvariable=row_data["name"],
                                 values=self.compound_display_names(), width=width-2)
                cb.grid(row=current_grid_row, column=col_idx, padx=2, pady=2)
                cb.bind('<<ComboboxSelected>>', lambda event, r=row_data: self.autofill_compound(r))
                row_data["widgets"].append(cb)
            else:
                entry = tb.Entry(grid_frame, textvariable=row_data[key], width=width, justify="center")
                if key == "yield_val" and category != "Products": entry.configure(state="disabled")
                
                if key == "cas":
                    entry.bind("<FocusOut>", lambda e, r=row_data: self.on_cas_entered(r))
                    entry.bind("<Return>", lambda e, r=row_data: self.on_cas_entered(r))
                elif key == "smiles":
                    entry.bind("<FocusOut>", lambda e, r=row_data: self.on_smiles_entered(r))
                    entry.bind("<Return>", lambda e, r=row_data: self.on_smiles_entered(r))
                    
                entry.grid(row=current_grid_row, column=col_idx, padx=2, pady=2)
                row_data["widgets"].append(entry)
            
        btn_db = tb.Button(grid_frame, text="💾", bootstyle="info-outline", width=3, command=lambda r=row_data: self.save_to_db(r))
        btn_db.grid(row=current_grid_row, column=13, padx=2, pady=2)
        row_data["widgets"].append(btn_db)

        btn_del = tb.Button(grid_frame, text="🗑", bootstyle="danger-outline", width=3, command=lambda r=row_data: self.delete_row(r))
        btn_del.grid(row=current_grid_row, column=14, padx=2, pady=2)
        row_data["widgets"].append(btn_del)
        
        lbl_status = tb.Label(grid_frame, text="", font=("Helvetica", 12, "bold"), anchor="center", width=7)
        lbl_status.grid(row=current_grid_row, column=15, padx=2, pady=2)
        row_data["spinner_label"] = lbl_status
        row_data["widgets"].append(lbl_status)
        
        self.rows[category].append(row_data)

    def start_spinner(self, row_data):
        if row_data.get("is_loading"): return
        row_data["is_loading"] = True
        spinner_lbl = row_data["spinner_label"]
        spinner_lbl.configure(bootstyle="primary")
        frames = ["◐", "◓", "◑", "◒"]
        
        def animate(idx=0):
            if row_data.get("is_loading"):
                spinner_lbl.configure(text=frames[idx % len(frames)])
                self.after(120, animate, idx + 1)
        animate()

    def stop_spinner(self, row_data, success=True):
        row_data["is_loading"] = False
        spinner_lbl = row_data["spinner_label"]
        if success:
            spinner_lbl.configure(text="✓", bootstyle="success")
            self.after(2000, lambda: spinner_lbl.configure(text="") if not row_data.get("is_loading") else None)
        else:
            spinner_lbl.configure(text="")

    def lookup_local_db(self, cas=None, smiles=None):
        cas_clean = cas.strip() if cas else None
        smiles_clean = smiles.strip() if smiles else None

        for name, entry in self.compound_db.items():
            db_cas = str(entry.get("cas", "")).strip()
            db_smiles = str(entry.get("smiles", "")).strip()

            if cas_clean and db_cas == cas_clean:
                result = entry.copy()
                result["name"] = name
                return result
            if smiles_clean and db_smiles == smiles_clean:
                result = entry.copy()
                result["name"] = name
                return result
        return None

    def on_cas_entered(self, row_data):
        if not row_data["auto_lookup"].get(): return
        cas_val = row_data["cas"].get().strip()
        if not cas_val or cas_val == "N/A": return

        local_match = self.lookup_local_db(cas=cas_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["smiles"].get().strip():
                self.stop_spinner(row_data, success=True)
                return

        self.start_spinner(row_data)
        
        def task():
            resolved = cas_fn.resolve_from_cas(cas_val)
            def update_ui():
                self.apply_resolved_data(row_data, resolved)
                has_data = bool(resolved and (resolved.get("smiles") or resolved.get("mw")))
                self.stop_spinner(row_data, success=has_data)
            self.after(0, update_ui)
            
        threading.Thread(target=task, daemon=True).start()

    def on_smiles_entered(self, row_data):
        if not row_data["auto_lookup"].get(): return
        smiles_val = row_data["smiles"].get().strip()
        if not smiles_val: return

        local_match = self.lookup_local_db(smiles=smiles_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["cas"].get().strip():
                self.stop_spinner(row_data, success=True)
                return

        self.start_spinner(row_data)
        
        def task():
            resolved = cas_fn.resolve_from_smiles(smiles_val)
            def update_ui():
                self.apply_resolved_data(row_data, resolved)
                has_data = bool(resolved and (resolved.get("cas") or resolved.get("mw")))
                self.stop_spinner(row_data, success=has_data)
            self.after(0, update_ui)
            
        threading.Thread(target=task, daemon=True).start()

    def apply_resolved_data(self, row_data, data):
        if not data: return
        if data.get("smiles") and not row_data["smiles"].get().strip(): row_data["smiles"].set(str(data["smiles"]))
        if data.get("cas") and not row_data["cas"].get().strip(): row_data["cas"].set(str(data["cas"]))
        if data.get("mw") is not None and not row_data["mw"].get().strip(): row_data["mw"].set(str(data["mw"]))
        if data.get("density") is not None and not row_data["density"].get().strip(): row_data["density"].set(str(data["density"]))
        if data.get("trivial_name") and not row_data["trivial_name"].get().strip(): row_data["trivial_name"].set(str(data["trivial_name"]))
        if data.get("name") and not row_data["name"].get().strip(): row_data["name"].set(str(data["name"]))

    def autofill_compound(self, row_data):
        name, data = self.compound_from_display_name(row_data["name"].get())
        if data:
            row_data["name"].set(name)
            row_data["trivial_name"].set(data.get("trivial_name", ""))
            row_data["cas"].set(data.get("cas", ""))
            row_data["smiles"].set(data.get("smiles", ""))
            row_data["mw"].set(data.get("mw", ""))
            row_data["density"].set(data.get("density", ""))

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
            "mw": row_data["mw"].get(), "density": row_data["density"].get()
        }
        row_data["name"].set(name)
        
        with open(self.db_path, "w") as f:
            json.dump(self.compound_db, f, indent=4)
            
        # Update comboboxes in all active rows to show the new compound
        for cat in self.categories:
            for row in self.rows[cat]:
                for widget in row["widgets"]:
                    if isinstance(widget, tb.Combobox):
                        widget.configure(values=self.compound_display_names())
                        
        messagebox.showinfo("Database", f"'{name}' saved.", parent=self)

    def delete_row(self, row_data):
        for widget in row_data["widgets"]: widget.destroy()
        self.rows[row_data["category"]].remove(row_data)
        if self.main_var.get() == row_data["id"]: self.main_var.set("")

    def get_all_rows(self):
        all_rows = []
        for cat in self.categories:
            all_rows.extend(self.rows[cat])
        return all_rows

    def calculate(self):
        all_rows = self.get_all_rows()
        starting_materials = self.rows["Starting Materials"]
        main_id = self.main_var.get()
        
        main_row = next((r for r in starting_materials if r["id"] == main_id), None)
        if not main_row:
            messagebox.showwarning("Missing Data", "Please select a Main compound using the radio buttons.", parent=self)
            return

        def get_f(var):
            try: return float(var.get())
            except ValueError: return None

        def set_f(var, val):
            if val is not None: var.set(f"{val:.4f}".rstrip('0').rstrip('.'))

        for row in all_rows:
            mw = get_f(row["mw"])
            mass = get_f(row["mass"])
            vol = get_f(row["volume"])
            den = get_f(row["density"])
            
            if mass is None and vol is not None and den is not None:
                mass = vol * den
                set_f(row["mass"], mass)
                
            if mass is not None and mw is not None:
                moles = mass / mw
                set_f(row["moles"], moles)

        main_moles = get_f(main_row["moles"])
        main_row["eq"].set("1")

        if main_moles is None:
            messagebox.showwarning("Missing Data", "The main compound needs enough data (Mass + MW) to calculate moles.", parent=self)
            return

        for row in all_rows:
            if row["id"] == main_id: continue
                
            mw = get_f(row["mw"])
            mass = get_f(row["mass"])
            moles = get_f(row["moles"])
            den = get_f(row["density"])
            eq = get_f(row["eq"])
            yield_val = get_f(row["yield_val"])

            if row["category"] == "Products":
                if eq is None:
                    eq = 1.0 
                    set_f(row["eq"], eq)
                
                theoretical_moles = main_moles * eq
                
                if moles is not None:
                    calculated_yield = (moles / theoretical_moles) * 100
                    set_f(row["yield_val"], calculated_yield)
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
                    eq = moles / main_moles
                    set_f(row["eq"], eq)

            vol = get_f(row["volume"])
            if vol is None and mass is not None and den is not None:
                vol = mass / den
                set_f(row["volume"], vol)

    def get_mol_image_pil(self, smiles, size=(150, 150)):
        """Generates a raw PIL Image (no Tk wrapping) of the molecule from SMILES using RDKit."""
        if not smiles or smiles.strip() == "" or smiles == "N/A": return None
        try:
            mol = Chem.MolFromSmiles(smiles)
            if mol:
                rdDepictor.Compute2DCoords(mol)
                rdDepictor.StraightenDepiction(mol)
                return Draw.MolToImage(mol, size=size)
        except Exception: pass
        return None

    def get_mol_image(self, smiles, size=(150, 150)):
        pil_image = self.get_mol_image_pil(smiles, size=size)
        return ImageTk.PhotoImage(pil_image) if pil_image else None

    def generate_overview(self):
        for widget in self.overview_frame.winfo_children(): widget.destroy()
        self.overview_images.clear()

        main_container = tb.Frame(self.overview_frame)
        main_container.pack(pady=10)

        # Left (Starting Materials)
        sm_frame = tb.Frame(main_container)
        sm_frame.grid(row=0, column=0, sticky="e", padx=10)
        sm_rows = [r for r in self.rows["Starting Materials"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(sm_rows):
            if idx > 0: tb.Label(sm_frame, text="+", font=("Helvetica", 24, "bold")).pack(side=LEFT, padx=10)
            mf = tb.Frame(sm_frame); mf.pack(side=LEFT)
            img = self.get_mol_image(row["smiles"].get(), size=(200, 200))
            if img: self.overview_images.append(img); tb.Label(mf, image=img).pack()
            name = self.overview_name(row)
            if name: tb.Label(mf, text=name, font=("Helvetica", 11, "bold")).pack()

        # Arrow & Conditions
        arrow_container = tb.Frame(main_container)
        arrow_container.grid(row=0, column=1, sticky="nsew", padx=25)
        
        top_frame = tb.Frame(arrow_container)
        top_frame.pack(side=TOP, pady=(0, 2))
        
        rs_rows = [r for r in self.rows["Reactants"] + self.rows["Solvents"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(rs_rows):
            if idx > 0:
                tb.Label(top_frame, text="+", font=("Helvetica", 12)).pack(side=LEFT, padx=5)
            
            mol_frame = tb.Frame(top_frame)
            mol_frame.pack(side=LEFT)
            
            tk_img = self.get_mol_image(row["smiles"].get(), size=(120, 120))
            if tk_img:
                self.overview_images.append(tk_img)
                tb.Label(mol_frame, image=tk_img).pack()
            
            name = self.overview_name(row)
            if name:
                tb.Label(mol_frame, text=name, font=("Helvetica", 10)).pack()

        canvas = tk.Canvas(arrow_container, height=20, width=200, bg=self.controller.style.colors.bg, highlightthickness=0)
        canvas.pack(fill=X, expand=True, pady=5)
        
        def draw_arrow(event, c=canvas):
            c.delete("all")
            w = event.width
            h = event.height
            c.create_line(10, h/2, w-10, h/2, arrow=tk.LAST, width=3, fill=self.controller.style.colors.fg)
            
        canvas.bind("<Configure>", draw_arrow)

        cond_frame = tb.Frame(arrow_container)
        cond_frame.pack(side=TOP, pady=(2, 0))
        
        cond_texts = []
        if self.temp_var.get():
            cond_texts.append(f"{self.temp_var.get()} °C")
        if self.duration_var.get():
            cond_texts.append(self.duration_var.get())
            
        if cond_texts:
            tb.Label(cond_frame, text=" / ".join(cond_texts), font=("Helvetica", 10, "bold")).pack()


        # Right (Products)
        prod_frame = tb.Frame(main_container)
        prod_frame.grid(row=0, column=2, sticky="w", padx=10)
        prod_rows = [r for r in self.rows["Products"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(prod_rows):
            if idx > 0: tb.Label(prod_frame, text="+", font=("Helvetica", 24, "bold")).pack(side=LEFT, padx=10)
            mf = tb.Frame(prod_frame); mf.pack(side=LEFT)
            img = self.get_mol_image(row["smiles"].get(), size=(200, 200))
            if img: self.overview_images.append(img); tb.Label(mf, image=img).pack()
            name = self.overview_name(row)
            if name: tb.Label(mf, text=name, font=("Helvetica", 11, "bold")).pack()
            
            yld = row["yield_val"].get()
            if yld:
                tb.Label(mf, text=f"Yield: {yld}%", font=("Helvetica", 10, "italic")).pack()

        # Cache a flattened snapshot so it can be saved as a dashboard preview thumbnail.
        self.last_overview_image = self.build_overview_image()

    def build_overview_image(self):
        """Builds a static PIL composite of the current overview (molecules, names, arrow,
        conditions, yields) for use as a cached dashboard preview thumbnail."""
        sm_rows = [r for r in self.rows["Starting Materials"] if r["name"].get() or r["smiles"].get()]
        rs_rows = [r for r in self.rows["Reactants"] + self.rows["Solvents"] if r["name"].get() or r["smiles"].get()]
        prod_rows = [r for r in self.rows["Products"] if r["name"].get() or r["smiles"].get()]

        if not sm_rows and not prod_rows:
            return None

        # Match the live "Generate Overview" widgets exactly (same point sizes/weights),
        # converted to pixels using the widget's actual pixels-per-point so the cached
        # PNG (shown when reopening a saved reaction) looks identical to the live view:
        #   sm/prod name  -> Helvetica 11 bold      rs/solvent name -> Helvetica 10
        #   yield          -> Helvetica 10 italic     conditions      -> Helvetica 10 bold
        #   sm/prod "+"    -> Helvetica 24 bold       rs "+"          -> Helvetica 12
        px_per_pt = self.winfo_fpixels('1p')

        def pt_px(pt):
            return max(1, round(pt * px_per_pt))

        f_name_bold = load_scaled_font(pt_px(11), bold=True)   # sm/prod compound names
        f_name_reg = load_scaled_font(pt_px(10))                # reactant/solvent names
        f_yield = load_scaled_font(pt_px(10), italic=True)      # yield
        f_cond = load_scaled_font(pt_px(10), bold=True)         # temperature/duration
        f_plus_big = load_scaled_font(pt_px(24), bold=True)     # "+" between sm/prod
        f_plus_small = load_scaled_font(pt_px(12))              # "+" between reactants/solvents

        BG, FG = "#ffffff", "#333333"
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))

        def wh(text, font):
            if not text:
                return 0, 0
            box = probe.textbbox((0, 0), text, font=font)
            return box[2] - box[0], box[3] - box[1]

        def make_item(row, size, name_font, with_yield=False):
            img = self.get_mol_image_pil(row["smiles"].get(), size=size)
            name = self.overview_name(row)
            yld = f"Yield: {row['yield_val'].get()}%" if with_yield and row["yield_val"].get() else ""
            nw, nh = wh(name, name_font)
            yw, yh = wh(yld, f_yield)
            width = max(img.width if img else 0, nw, yw, 30)
            height = (img.height if img else 0) + (nh + 4 if name else 0) + (yh + 2 if yld else 0)
            return {"img": img, "name": name, "yld": yld, "name_font": name_font, "w": width, "h": height}

        def make_row(rows, size, name_font, plus_font, with_yield=False):
            items = [make_item(r, size, name_font, with_yield) for r in rows]
            if not items:
                return items, 0, 0
            plus_w, _ = wh("+", plus_font)
            width = sum(it["w"] for it in items) + (plus_w + 24) * (len(items) - 1)
            height = max(it["h"] for it in items)
            return items, width, height

        sm_items, sm_w, sm_h = make_row(sm_rows, (220, 220), f_name_bold, f_plus_big)
        prod_items, prod_w, prod_h = make_row(prod_rows, (220, 220), f_name_bold, f_plus_big, with_yield=True)
        rs_items, rs_w, rs_h = make_row(rs_rows, (140, 140), f_name_reg, f_plus_small)

        cond_bits = []
        if self.temp_var.get():
            cond_bits.append(f"{self.temp_var.get()} \u00b0C")
        if self.duration_var.get():
            cond_bits.append(self.duration_var.get())
        cond_text = " / ".join(cond_bits)
        cond_w, cond_h = wh(cond_text, f_cond)

        mid_w = max(rs_w, cond_w, 150) + 20
        mid_h = (rs_h + 10 if rs_items else 0) + 24 + (cond_h + 6 if cond_text else 0)

        pad = 18
        row_h = max(sm_h, mid_h, prod_h)
        canvas_w = max(pad * 4 + sm_w + mid_w + prod_w, 260)
        canvas_h = max(pad * 2 + row_h, 140)

        img = Image.new("RGB", (canvas_w, canvas_h), BG)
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
                    img.paste(it["img"].convert("RGB"), (cx - it["img"].width // 2, y))
                    y += it["img"].height + 4
                if it["name"]:
                    nw, nh = wh(it["name"], it["name_font"])
                    draw.text((cx - nw // 2, y), it["name"], font=it["name_font"], fill=FG)
                    y += nh + 4
                if it["yld"]:
                    yw, yh = wh(it["yld"], f_yield)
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

    def save_data(self, silent=False):
        code = self.reaction_code_var.get().strip()
        name = self.reaction_name_var.get().strip()

        raw_filename = f"{code} - {name}" if code and name else (code or name or "reaction")
        clean_filename = re.sub(r'[\\/*?:"<>|]', "", raw_filename) + ".json"
        
        filepath = os.path.join(REACTIONS_DIR, clean_filename)
        
        save_data = {
            "reaction_code": code, "reaction_name": name,
            "main_id": self.main_var.get(), "start_time": self.start_var.get(),
            "end_time": self.end_var.get(), "duration": self.duration_var.get(),
            "temperature": self.temp_var.get(), "status": self.status_var.get(),
            "description": self.desc_text.get("1.0", tk.END).strip(),
            "categories": {},
            "analyses": []
        }
        
        for cat in self.categories:
            save_data["categories"][cat] = []
            for row in self.rows[cat]:
                save_data["categories"][cat].append({
                    "is_main": row["id"] == self.main_var.get(),
                    "auto_lookup": row["auto_lookup"].get(), "name": row["name"].get(),
                    "trivial_name": row["trivial_name"].get(),
                    "cas": row["cas"].get(), "smiles": row["smiles"].get(),
                    "mw": row["mw"].get(), "mass": row["mass"].get(),
                    "volume": row["volume"].get(), "density": row["density"].get(),
                    "moles": row["moles"].get(), "eq": row["eq"].get(),
                    "yield_val": row["yield_val"].get()
                })

        for entry in self.analyses:
            save_data["analyses"].append({
                "type": entry["type_var"].get(),
                "files": entry["files"]
            })

        with open(filepath, 'w') as f:
            json.dump(save_data, f, indent=4)

        if self.last_overview_image is not None:
            try:
                self.last_overview_image.save(overview_preview_path(filepath))
            except Exception:
                pass

        self.current_filepath = filepath
        if not silent:
            messagebox.showinfo("Saved", f"Reaction successfully saved to:\n{clean_filename}", parent=self)

    def load_data(self, filepath):
        self.reset_form()
        self.current_filepath = filepath
        
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        self.reaction_code_var.set(data.get("reaction_code", ""))
        self.reaction_name_var.set(data.get("reaction_name", ""))
        self.start_var.set(data.get("start_time", ""))
        self.end_var.set(data.get("end_time", ""))
        self.duration_var.set(data.get("duration", ""))
        self.temp_var.set(data.get("temperature", ""))
        self.status_var.set(data.get("status", "Planned"))
        
        self.desc_text.delete("1.0", tk.END)
        self.desc_text.insert("1.0", data.get("description", "1. "))
        
        for cat in self.categories:
            for row_data in data.get("categories", {}).get(cat, []):
                self.add_row(cat, row_data)

        for analysis_data in data.get("analyses", []):
            self.add_analysis(analysis_data)

        self.generate_overview()


class ELNApp(tb.Window):
    """Main window controller holding stacked view frames."""
    def __init__(self):
        super().__init__(themename="cosmo")
        self.title("Electronic Lab Notebook (ELN)")
        self.geometry("1400x800")

        self.container = tb.Frame(self)
        self.container.pack(fill=BOTH, expand=True)

        self.dashboard_frame = DashboardFrame(self.container, self)
        self.editor_frame = EditorFrame(self.container, self)

        self.show_dashboard()

    def show_dashboard(self):
        self.editor_frame.pack_forget()
        self.dashboard_frame.refresh_dashboard(preserve_selection=True)
        self.dashboard_frame.pack(fill=BOTH, expand=True)

    def open_editor(self, filepath=None):
        self.dashboard_frame.pack_forget()
        if filepath:
            self.editor_frame.load_data(filepath)
        else:
            self.editor_frame.reset_form()
            self.editor_frame.add_row("Starting Materials")
        self.editor_frame.pack(fill=BOTH, expand=True)


if __name__ == "__main__":
    app = ELNApp()
    app.mainloop()