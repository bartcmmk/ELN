# ELN – Electronic Lab Notebook

A desktop electronic lab notebook for planning and recording organic chemistry reactions. It is written in Python with a `ttkbootstrap` (Tkinter) interface. With it you can:

- keep all your reactions on one **dashboard**, with a mini reaction scheme for each
- enter reagents by **CAS number or SMILES**; the name, SMILES/CAS, molecular weight and density are filled in automatically from a local compound database or from online sources (PubChem, NCI CACTUS, CAS Common Chemistry)
- **calculate** moles, equivalents, mass, volume and yield from the main starting material
- draw a **reaction overview** (structures, arrow and conditions) with RDKit and save it as a PNG next to the reaction
- record times, temperature, status, a numbered procedure, and **analysis files** (NMR, LCMS, TLC, …) for each reaction

## Requirements

- Python 3.10 or newer (the code uses `str | None` type hints; tested with 3.12)
- The packages listed in [requirements.txt](requirements.txt):

```powershell
pip install -r requirements.txt
```

Online compound lookup needs an internet connection. Without one, the app still works with the local compound database and values you type in yourself.

## Running

```powershell
python ELN.py
```

`ELN_wo_dashboard.py` is an older, single-window version of the editor without the dashboard, kept for reference.

## Using the app

### Dashboard
When the app starts it shows every saved reaction as a card.

- **+ New Reaction** opens an empty editor.
- Click a card to select it, and double-click it to open the reaction.
- **📋 Copy** duplicates the selected reaction under a new code and name. This is handy for repeating a reaction or scaling it up.
- **🗑 Delete** removes the selected reaction.

### Editor
1. Fill in a **Reaction Code** (e.g. `BCK014-02`) and a **Reaction Name**. The file is saved as `<code> - <name>.json`.
2. Add compounds under **Starting Materials**, **Reactants**, **Solvents** and **Products**:
   - Pick a compound you saved before from the *Compound Name* dropdown, **or**
   - type a **CAS no** or **SMILES** and press **Enter**. When *Auto* is ticked, the other fields are looked up: first in `compounds_db.json`, then online. A spinner shows the lookup is running.
   - **Save** stores the compound in the local database so you can reuse it next time.
3. Use the **Main** radio button to choose the reference compound (1 eq), and enter its mass (or its volume and density).
4. Press **Calculate**:
   - For each compound, moles come from mass ÷ MW, and mass comes from volume × density.
   - Reagents: enter *eq* to get moles, mass and volume, or enter a mass to get *eq*.
   - Products: an isolated mass gives the % yield, and a % yield gives the expected mass (eq defaults to 1).
   - Use consistent units throughout. For example mg, g/mol and g/mL give mmol and µL; g, g/mol and g/mL give mol and mL.
5. **Generate Overview** draws the reaction scheme. It is stored as `<reaction>_overview.png` and shown on the dashboard.
6. In the notebook section, record the start and end time ("now" buttons, with the duration calculated for you), temperature, status and the procedure. Pressing Enter on a numbered line starts the next number.
7. Under **Analyses**, add an analysis type and attach files. Save the reaction first, because the files are copied into a folder named after it. New analysis types are remembered in `analysis_types.json`.
8. **Save Reaction**.

## Project layout

```
requirements.txt       Python package dependencies
ELN.py                 Main application (dashboard + editor)
ELN_wo_dashboard.py    Older editor-only version
CAS_functions.py       CAS/SMILES lookups (PubChem, CACTUS, CAS Common Chemistry) and MW/density helpers
compounds_db.json      Local compound database (name, trivial name, CAS, SMILES, MW, density)
analysis_types.json    List of analysis types offered in the editor
Reactions/
  <code> - <name>.json            Reaction data
  <code> - <name>_overview.png    Cached reaction overview image
  <code> - <name>/<analysis>/     Attached analysis files
```

## Notes

- The code refers to the reactions folder as `reactions` (lower case). This makes no difference on Windows, but on a case-sensitive file system (Linux) the app creates a new, empty `reactions/` next to the existing `Reactions/`.
- The `Reactions/` folder is ignored by git except for one example reaction (`BCK_test_01`), so your own lab data stays out of the repository.
- Online lookups are best-effort: check auto-filled values, especially density, against a trusted source before using them.
