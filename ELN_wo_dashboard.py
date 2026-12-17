import importlib
import tkinter as tk
import ttkbootstrap as tb
from ttkbootstrap.constants import *
from tkinter import filedialog, messagebox
import json
import uuid
import os
import threading
from datetime import datetime, timedelta
import re
import CAS_functions as cas_fn

# --- RDKit and PIL Imports for Image Generation ---
from PIL import Image, ImageTk
from rdkit import Chem
from rdkit.Chem import Draw
from rdkit.Chem import rdDepictor

try:
    ScrolledFrame = importlib.import_module("ttkbootstrap.widgets.scrolled").ScrolledFrame
except ImportError:
    ScrolledFrame = importlib.import_module("ttkbootstrap.scrolled").ScrolledFrame

class ReactionCalculator(tb.Window):
    def __init__(self):
        super().__init__(themename="cosmo")
        self.title("Reaction Stoichiometry Calculator")
        self.geometry("1500x720")
        
        self.categories = ["Starting Materials", "Reactants", "Solvents", "Products"]
        self.rows = {cat: [] for cat in self.categories}
        
        self.main_var = tk.StringVar(value="")
        self.reaction_code_var = tk.StringVar(value="")
        self.reaction_name_var = tk.StringVar(value="")  # Added Reaction Name Variable
        
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.duration_var = tk.StringVar()
        self.temp_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Planned")
        
        self.db_path = os.path.join(os.path.dirname(__file__), "compounds_db.json")
        self.load_compound_db()
        
        # Store references to PhotoImages to prevent garbage collection
        self.overview_images = []
        
        self.columns = [
            ("Main", 5), ("Auto", 6), ("Compound Name", 18), ("CAS no", 11), ("SMILES", 14),
            ("MW", 8), ("Mass", 8), ("Volume", 8), 
            ("Density", 8), ("Moles", 8), ("Eq", 8), ("% Yield", 8),
            ("Save", 5), ("Del", 5), ("Status", 7)
        ]
        
        self.create_widgets()
        self.add_row("Starting Materials")

    # --- Spinner / Loading Animation Logic ---
    def start_spinner(self, row_data):
        """Starts the turning circle animation in the row's status column."""
        if row_data.get("is_loading"):
            return
            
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
        """Stops the animation and shows a temporary success checkmark."""
        row_data["is_loading"] = False
        spinner_lbl = row_data["spinner_label"]
        
        if success:
            spinner_lbl.configure(text="✓", bootstyle="success")
            self.after(2000, lambda: spinner_lbl.configure(text="") if not row_data.get("is_loading") else None)
        else:
            spinner_lbl.configure(text="")

    def load_compound_db(self):
        """Loads saved compounds from local JSON file."""
        if os.path.exists(self.db_path):
            with open(self.db_path, 'r') as f:
                try:
                    self.compound_db = json.load(f)
                except json.JSONDecodeError:
                    self.compound_db = {}
        else:
            self.compound_db = {}

    def create_widgets(self):
        control_frame = tb.Frame(self, padding=10)
        control_frame.pack(fill=X)

        # Reaction Code
        tb.Label(control_frame, text="Reaction Code:", font=("Helvetica", 10, "bold")).pack(side=LEFT, padx=(0, 5))
        tb.Entry(control_frame, textvariable=self.reaction_code_var, width=12).pack(side=LEFT, padx=(0, 15))

        # Reaction Name (Added)
        tb.Label(control_frame, text="Reaction Name:", font=("Helvetica", 10, "bold")).pack(side=LEFT, padx=(0, 5))
        tb.Entry(control_frame, textvariable=self.reaction_name_var, width=25).pack(side=LEFT, padx=(0, 20))
        
        tb.Button(control_frame, text="Calculate", bootstyle=PRIMARY, command=self.calculate).pack(side=LEFT, padx=5)
        tb.Button(control_frame, text="Generate Overview", bootstyle=SUCCESS, command=self.generate_overview).pack(side=LEFT, padx=5)
        
        tb.Button(control_frame, text="Save Reaction", bootstyle=INFO, command=self.save_data).pack(side=RIGHT, padx=5)
        tb.Button(control_frame, text="Load Reaction", bootstyle=INFO, command=self.load_data).pack(side=RIGHT, padx=5)
        
        self.scroll_frame = ScrolledFrame(self, padding=10)
        self.scroll_frame.pack(fill=BOTH, expand=True)

        # Overview Frame
        self.overview_frame = tb.Frame(self.scroll_frame)
        self.overview_frame.pack(fill=X, pady=(0, 10))

        self.section_frames = {}
        for cat in self.categories:
            self.create_section(cat)
            
        self.create_eln_section()

    def get_mol_image(self, smiles, size=(150, 150)):
        """Generates a PhotoImage of the molecule from SMILES using RDKit."""
        if not smiles or smiles.strip() == "" or smiles == "N/A":
            return None
        try:
            mol = Chem.MolFromSmiles(smiles)
            if mol:
                rdDepictor.Compute2DCoords(mol)
                rdDepictor.StraightenDepiction(mol)
                pil_image = Draw.MolToImage(mol, size=size)
                return ImageTk.PhotoImage(pil_image)
        except Exception:
            pass
        return None

    def generate_overview(self):
        """Generates the visual overview of the reaction."""
        for widget in self.overview_frame.winfo_children():
            widget.destroy()
        self.overview_images.clear()

        main_container = tb.Frame(self.overview_frame)
        main_container.pack(pady=10)

        # --- 1. Starting Materials (Left side) ---
        sm_frame = tb.Frame(main_container)
        sm_frame.grid(row=0, column=0, sticky="e", padx=10)

        sm_rows = [r for r in self.rows["Starting Materials"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(sm_rows):
            if idx > 0:
                tb.Label(sm_frame, text="+", font=("Helvetica", 20, "bold")).pack(side=LEFT, padx=10)
            
            mol_frame = tb.Frame(sm_frame)
            mol_frame.pack(side=LEFT)
            
            tk_img = self.get_mol_image(row["smiles"].get(), size=(150, 150))
            if tk_img:
                self.overview_images.append(tk_img)
                tb.Label(mol_frame, image=tk_img).pack()
            
            name = row["name"].get()
            if name:
                tb.Label(mol_frame, text=name, font=("Helvetica", 10, "bold")).pack()

        # --- 2. Arrow & Conditions (Middle) ---
        arrow_container = tb.Frame(main_container)
        arrow_container.grid(row=0, column=1, sticky="nsew", padx=20)
        
        top_frame = tb.Frame(arrow_container)
        top_frame.pack(side=TOP, pady=(0, 2))
        
        rs_rows = [r for r in self.rows["Reactants"] + self.rows["Solvents"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(rs_rows):
            if idx > 0:
                tb.Label(top_frame, text="+", font=("Helvetica", 12)).pack(side=LEFT, padx=5)
            
            mol_frame = tb.Frame(top_frame)
            mol_frame.pack(side=LEFT)
            
            tk_img = self.get_mol_image(row["smiles"].get(), size=(80, 80))
            if tk_img:
                self.overview_images.append(tk_img)
                tb.Label(mol_frame, image=tk_img).pack()
            
            name = row["name"].get()
            if name:
                tb.Label(mol_frame, text=name, font=("Helvetica", 8)).pack()

        canvas = tk.Canvas(arrow_container, height=20, width=200, bg=self.style.colors.bg, highlightthickness=0)
        canvas.pack(fill=X, expand=True, pady=5)
        
        def draw_arrow(event, c=canvas):
            c.delete("all")
            w = event.width
            h = event.height
            c.create_line(10, h/2, w-10, h/2, arrow=tk.LAST, width=3, fill=self.style.colors.fg)
            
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

        # --- 3. Products (Right Side) ---
        prod_frame = tb.Frame(main_container)
        prod_frame.grid(row=0, column=2, sticky="w", padx=10)

        prod_rows = [r for r in self.rows["Products"] if r["name"].get() or r["smiles"].get()]
        for idx, row in enumerate(prod_rows):
            if idx > 0:
                tb.Label(prod_frame, text="+", font=("Helvetica", 20, "bold")).pack(side=LEFT, padx=10)
            
            mol_frame = tb.Frame(prod_frame)
            mol_frame.pack(side=LEFT)
            
            tk_img = self.get_mol_image(row["smiles"].get(), size=(150, 150))
            if tk_img:
                self.overview_images.append(tk_img)
                tb.Label(mol_frame, image=tk_img).pack()
            
            name = row["name"].get()
            if name:
                tb.Label(mol_frame, text=name, font=("Helvetica", 10, "bold")).pack()
                
            yld = row["yield_val"].get()
            if yld:
                tb.Label(mol_frame, text=f"Yield: {yld}%", font=("Helvetica", 9, "italic")).pack()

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
        
        days = total_seconds // 86400
        rem = total_seconds % 86400
        hours = rem // 3600
        rem %= 3600
        minutes = rem // 60
        seconds = rem % 60
        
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
            num = int(match.group(1))
            content = match.group(2)
            if not content:
                self.desc_text.delete("insert linestart", "insert lineend")
                return
            next_num = num + 1
            self.desc_text.insert(tk.INSERT, f"\n{next_num}. ")
            return "break"

    # --- Compound Row Logic & Auto-Lookup ---
    def add_row(self, category, data=None):
        grid_frame = self.section_frames[category]
        row_id = str(uuid.uuid4())
        
        if not self.rows[category]:
            current_grid_row = 1
        else:
            current_grid_row = max(r["grid_row"] for r in self.rows[category]) + 1
        
        row_data = {
            "id": row_id,
            "category": category,
            "grid_row": current_grid_row,
            "widgets": [], 
            "auto_lookup": tk.BooleanVar(value=True),
            "is_loading": False,
            "spinner_label": None,
            "name": tk.StringVar(),
            "cas": tk.StringVar(),
            "smiles": tk.StringVar(),
            "mw": tk.StringVar(),
            "mass": tk.StringVar(),
            "volume": tk.StringVar(),
            "density": tk.StringVar(),
            "moles": tk.StringVar(),
            "eq": tk.StringVar(),
            "yield_val": tk.StringVar()
        }
        
        if data:
            for key in ["name", "cas", "smiles", "mw", "mass", "volume", "density", "moles", "eq", "yield_val"]:
                if key in data and data[key]:
                    row_data[key].set(data[key])
            if "auto_lookup" in data:
                row_data["auto_lookup"].set(data["auto_lookup"])
            if data.get("is_main"):
                self.main_var.set(row_id)
        
        if not self.main_var.get():
            self.main_var.set(row_id)

        # Col 0: Main Radiobutton
        rb = tb.Radiobutton(grid_frame, variable=self.main_var, value=row_id, bootstyle="primary")
        rb.grid(row=current_grid_row, column=0, pady=2)
        row_data["widgets"].append(rb)
        
        # Col 1: Auto / Manual Toggle Button
        toggle_btn = tb.Checkbutton(
            grid_frame, 
            text="Auto", 
            variable=row_data["auto_lookup"], 
            bootstyle="success-square-toggle"
        )
        toggle_btn.grid(row=current_grid_row, column=1, padx=2, pady=2)
        row_data["widgets"].append(toggle_btn)
        
        # Cols 2-11: Data Entries
        keys = ["name", "cas", "smiles", "mw", "mass", "volume", "density", "moles", "eq", "yield_val"]
        for col_idx, key in enumerate(keys, start=2):
            width = self.columns[col_idx][1]
            
            if key == "name":
                cb = tb.Combobox(grid_frame, textvariable=row_data[key], values=list(self.compound_db.keys()), width=width-2)
                cb.grid(row=current_grid_row, column=col_idx, padx=2, pady=2)
                cb.bind('<<ComboboxSelected>>', lambda event, r=row_data: self.autofill_compound(r))
                row_data["widgets"].append(cb)
            else:
                entry = tb.Entry(grid_frame, textvariable=row_data[key], width=width, justify="center")
                if key == "yield_val" and category != "Products":
                    entry.configure(state="disabled")
                
                if key == "cas":
                    entry.bind("<FocusOut>", lambda e, r=row_data: self.on_cas_entered(r))
                    entry.bind("<Return>", lambda e, r=row_data: self.on_cas_entered(r))
                elif key == "smiles":
                    entry.bind("<FocusOut>", lambda e, r=row_data: self.on_smiles_entered(r))
                    entry.bind("<Return>", lambda e, r=row_data: self.on_smiles_entered(r))
                    
                entry.grid(row=current_grid_row, column=col_idx, padx=2, pady=2)
                row_data["widgets"].append(entry)
            
        # Col 12: Save Compound Button
        btn_db = tb.Button(grid_frame, text="💾", bootstyle="info-outline", width=3,
                            command=lambda r=row_data: self.save_to_db(r))
        btn_db.grid(row=current_grid_row, column=12, padx=2, pady=2)
        row_data["widgets"].append(btn_db)

        # Col 13: Delete Row Button
        btn_del = tb.Button(grid_frame, text="🗑", bootstyle="danger-outline", width=3,
                            command=lambda r=row_data: self.delete_row(r))
        btn_del.grid(row=current_grid_row, column=13, padx=2, pady=2)
        row_data["widgets"].append(btn_del)
        
        # Col 14: Turning Circle Status Indicator Label
        lbl_status = tb.Label(grid_frame, text="", font=("Helvetica", 12, "bold"), anchor="center", width=7)
        lbl_status.grid(row=current_grid_row, column=14, padx=2, pady=2)
        row_data["spinner_label"] = lbl_status
        row_data["widgets"].append(lbl_status)
        
        self.rows[category].append(row_data)

    def lookup_local_db(self, cas=None, smiles=None):
        """Checks local JSON database before attempting online API resolution."""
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
        if not row_data["auto_lookup"].get():
            return
            
        cas_val = row_data["cas"].get().strip()
        if not cas_val or cas_val == "N/A":
            return

        # 1. Check local DB first
        local_match = self.lookup_local_db(cas=cas_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["smiles"].get().strip():
                self.stop_spinner(row_data, success=True)
                return

        # 2. Trigger spinner and start async online lookup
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
        if not row_data["auto_lookup"].get():
            return
            
        smiles_val = row_data["smiles"].get().strip()
        if not smiles_val:
            return

        # 1. Check local DB first
        local_match = self.lookup_local_db(smiles=smiles_val)
        if local_match:
            self.apply_resolved_data(row_data, local_match)
            if row_data["cas"].get().strip():
                self.stop_spinner(row_data, success=True)
                return

        # 2. Trigger spinner and start async online lookup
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
        """Populates UI entries with resolved compound information."""
        if not data:
            return

        if data.get("smiles") and not row_data["smiles"].get().strip():
            row_data["smiles"].set(str(data["smiles"]))

        if data.get("cas") and not row_data["cas"].get().strip():
            row_data["cas"].set(str(data["cas"]))

        if data.get("mw") is not None and not row_data["mw"].get().strip():
            row_data["mw"].set(str(data["mw"]))

        if data.get("density") is not None and not row_data["density"].get().strip():
            row_data["density"].set(str(data["density"]))

        if data.get("name") and not row_data["name"].get().strip():
            row_data["name"].set(str(data["name"]))

    def autofill_compound(self, row_data):
        name = row_data["name"].get()
        if name in self.compound_db:
            data = self.compound_db[name]
            row_data["cas"].set(data.get("cas", ""))
            row_data["smiles"].set(data.get("smiles", ""))
            row_data["mw"].set(data.get("mw", ""))
            row_data["density"].set(data.get("density", ""))

    def save_to_db(self, row_data):
        name = row_data["name"].get().strip()
        if not name:
            messagebox.showwarning("Warning", "Please enter a compound name to save.")
            return
            
        self.compound_db[name] = {
            "cas": row_data["cas"].get(),
            "smiles": row_data["smiles"].get(),
            "mw": row_data["mw"].get(),
            "density": row_data["density"].get()
        }
        
        with open(self.db_path, "w") as f:
            json.dump(self.compound_db, f, indent=4)
            
        for cat in self.categories:
            for row in self.rows[cat]:
                for widget in row["widgets"]:
                    if isinstance(widget, tb.Combobox):
                        widget.configure(values=list(self.compound_db.keys()))
                        
        messagebox.showinfo("Database", f"'{name}' has been saved to the database.")

    def delete_row(self, row_data):
        for widget in row_data["widgets"]:
            widget.destroy()
            
        category = row_data["category"]
        self.rows[category].remove(row_data)
        
        if self.main_var.get() == row_data["id"]:
            self.main_var.set("")

    def get_all_rows(self):
        all_rows = []
        for cat in self.categories:
            all_rows.extend(self.rows[cat])
        return all_rows

    def calculate(self):
        all_rows = self.get_all_rows()
        main_id = self.main_var.get()
        
        if not main_id:
            messagebox.showwarning("Missing Data", "Please select a Main compound using the radio buttons.")
            return

        def get_f(var):
            try: return float(var.get())
            except ValueError: return None

        def set_f(var, val):
            if val is not None:
                var.set(f"{val:.4f}".rstrip('0').rstrip('.'))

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

        main_row = next((r for r in all_rows if r["id"] == main_id), None)
        if not main_row: return
        
        main_moles = get_f(main_row["moles"])
        main_row["eq"].set("1")

        if main_moles is None:
            messagebox.showwarning("Missing Data", "The main compound needs enough data (Mass + MW) to calculate moles.")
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

    def save_data(self):
        code = self.reaction_code_var.get().strip()
        name = self.reaction_name_var.get().strip()

        # Combine code and name for the filename
        if code and name:
            raw_filename = f"{code} - {name}"
        elif code:
            raw_filename = code
        elif name:
            raw_filename = name
        else:
            raw_filename = "reaction"

        # Sanitize filename (strip invalid path characters like :)
        clean_filename = re.sub(r'[\\/*?:"<>|]', "", raw_filename)
        default_filename = f"{clean_filename}.json"

        filepath = filedialog.asksaveasfilename(
            initialfile=default_filename,
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if not filepath: return
            
        save_data = {
            "reaction_code": code,
            "reaction_name": name,
            "main_id": self.main_var.get(), 
            "start_time": self.start_var.get(),
            "end_time": self.end_var.get(),
            "duration": self.duration_var.get(),
            "temperature": self.temp_var.get(),
            "status": self.status_var.get(),
            "description": self.desc_text.get("1.0", tk.END).strip(),
            "categories": {}
        }
        
        for cat in self.categories:
            save_data["categories"][cat] = []
            for row in self.rows[cat]:
                row_dict = {
                    "is_main": row["id"] == self.main_var.get(),
                    "auto_lookup": row["auto_lookup"].get(),
                    "name": row["name"].get(),
                    "cas": row["cas"].get(),
                    "smiles": row["smiles"].get(),
                    "mw": row["mw"].get(),
                    "mass": row["mass"].get(),
                    "volume": row["volume"].get(),
                    "density": row["density"].get(),
                    "moles": row["moles"].get(),
                    "eq": row["eq"].get(),
                    "yield_val": row["yield_val"].get()
                }
                save_data["categories"][cat].append(row_dict)
                
        with open(filepath, 'w') as f:
            json.dump(save_data, f, indent=4)

    def load_data(self):
        filepath = filedialog.askopenfilename(
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if not filepath: return
            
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
        desc = data.get("description", "")
        if not desc: 
            desc = "1. "
        self.desc_text.insert("1.0", desc)
        
        for cat in self.categories:
            for row in list(self.rows[cat]):
                self.delete_row(row)
                
        for cat in self.categories:
            saved_rows = data.get("categories", {}).get(cat, [])
            for row_data in saved_rows:
                self.add_row(cat, row_data)


if __name__ == "__main__":
    app = ReactionCalculator()
    app.mainloop()