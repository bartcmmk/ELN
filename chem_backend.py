"""Chemistry backend: structure drawings, molecular weight and InChIKey from SMILES.

Two interchangeable engines:
  * "rdkit"   - local and offline, using RDKit.
  * "pubchem" - online, using the PubChem PUG-REST service (NCI CACTUS as a fallback).

RDKit ships compiled DLLs, which some managed computers (e.g. university PCs with an
Application Control policy) refuse to load. Importing RDKit is therefore attempted once,
here, and any failure simply makes RDKit unavailable: the app then runs on PubChem.

Set the environment variable ELN_DISABLE_RDKIT=1 to act as if RDKit could not be loaded
(handy to test the PubChem mode on a computer where RDKit does work).
"""
import io
import os
import threading
from urllib.parse import quote

import requests
from PIL import Image

RDKIT = "rdkit"
PUBCHEM = "pubchem"

RDKIT_AVAILABLE = False
RDKIT_ERROR = ""

if os.environ.get("ELN_DISABLE_RDKIT"):
    RDKIT_ERROR = "RDKit disabled by the ELN_DISABLE_RDKIT environment variable."
else:
    try:
        from rdkit import Chem
        from rdkit.Chem import Descriptors, Draw, rdDepictor
        from rdkit import RDLogger

        RDLogger.DisableLog("rdApp.*")  # keep invalid-SMILES warnings out of the console
        RDKIT_AVAILABLE = True
    except Exception as exc:  # ImportError, or OSError when a DLL is blocked
        RDKIT_ERROR = f"{type(exc).__name__}: {exc}"

_mode = RDKIT if RDKIT_AVAILABLE else PUBCHEM

_PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/smiles"
_CACTUS = "https://cactus.nci.nih.gov/chemical/structure"
_HEADERS = {"User-Agent": "Python/ELN"}
_TIMEOUT = 10

_cache = {}
_cache_lock = threading.Lock()


def get_mode() -> str:
    return _mode


def set_mode(mode: str) -> str:
    """Select the engine. RDKit can only be selected when it actually loaded."""
    global _mode
    _mode = RDKIT if (mode == RDKIT and RDKIT_AVAILABLE) else PUBCHEM
    return _mode


def _valid(smiles) -> bool:
    return bool(smiles) and str(smiles).strip() not in ("", "N/A")


def _cached(key, compute):
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    value = compute()
    if value is not None:
        with _cache_lock:
            _cache[key] = value
    return value


# --------------------------------------------------------------------------- images
def mol_image(smiles, size=(200, 200)):
    """PIL image (RGB, white background) of the structure, or None."""
    if not _valid(smiles):
        return None
    smiles = str(smiles).strip()
    size = (int(size[0]), int(size[1]))
    if _mode == RDKIT:
        return _rdkit_image(smiles, size)
    img = _cached(("img", smiles, size), lambda: _online_image(smiles, size))
    return img.copy() if img is not None else None


def _rdkit_image(smiles, size):
    try:
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            return None
        rdDepictor.Compute2DCoords(mol)
        rdDepictor.StraightenDepiction(mol)
        return Draw.MolToImage(mol, size=size).convert("RGB")
    except Exception:
        return None


def _to_rgb(content):
    img = Image.open(io.BytesIO(content))
    img.load()
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        background = Image.new("RGB", img.size, "white")
        background.paste(img, mask=img.split()[-1])
        img = background
    # PubChem draws on light grey (#F5F5F5); make the background pure white like RDKit
    return img.convert("RGB").point(lambda v: 255 if v >= 236 else v)


def _online_image(smiles, size):
    try:
        r = requests.post(f"{_PUBCHEM}/PNG", data={"smiles": smiles},
                          params={"image_size": f"{size[0]}x{size[1]}"},
                          headers=_HEADERS, timeout=_TIMEOUT)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return _to_rgb(r.content)
    except Exception:
        pass
    try:
        r = requests.get(f"{_CACTUS}/{quote(smiles, safe='')}/image",
                         params={"width": size[0], "height": size[1], "format": "png"},
                         headers=_HEADERS, timeout=_TIMEOUT)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return _to_rgb(r.content)
    except Exception:
        pass
    return None


# ----------------------------------------------------------------------- properties
def _pubchem_properties(smiles):
    """{'MolecularWeight': ..., 'InChIKey': ...} for a SMILES from PubChem, or {}."""
    def compute():
        try:
            r = requests.post(f"{_PUBCHEM}/property/MolecularWeight,InChIKey/JSON",
                              data={"smiles": smiles}, headers=_HEADERS, timeout=_TIMEOUT)
            if r.status_code == 200:
                props = r.json()["PropertyTable"]["Properties"][0]
                if props.get("CID"):
                    return props
        except Exception:
            pass
        return None
    return _cached(("props", smiles), compute) or {}


def _cactus(smiles, representation):
    try:
        r = requests.get(f"{_CACTUS}/{quote(smiles, safe='')}/{representation}",
                         headers=_HEADERS, timeout=_TIMEOUT)
        if r.status_code == 200 and r.text.strip():
            return r.text.strip().splitlines()[0]
    except Exception:
        pass
    return None


def molecular_weight(smiles):
    """Average molecular weight (g/mol) from SMILES, or None."""
    if not _valid(smiles):
        return None
    smiles = str(smiles).strip()
    if _mode == RDKIT:
        try:
            mol = Chem.MolFromSmiles(smiles)
            if mol is not None:
                return round(Descriptors.MolWt(mol), 4)
        except Exception:
            pass
        return None
    mw = _pubchem_properties(smiles).get("MolecularWeight")
    if mw is None:
        mw = _cactus(smiles, "mw")  # PubChem has no entry for new compounds
    try:
        return round(float(mw), 4) if mw is not None else None
    except ValueError:
        return None


def inchikey(smiles):
    """Standard InChIKey from SMILES, or None."""
    if not _valid(smiles):
        return None
    smiles = str(smiles).strip()
    if _mode == RDKIT:
        try:
            mol = Chem.MolFromSmiles(smiles)
            return Chem.MolToInchiKey(mol) if mol is not None else None
        except Exception:
            return None
    key = _pubchem_properties(smiles).get("InChIKey")
    if key:
        return key
    key = _cactus(smiles, "stdinchikey")
    return key.replace("InChIKey=", "") if key else None
