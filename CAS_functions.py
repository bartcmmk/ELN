import json
import re
import urllib.request
import cirpy
import pubchempy as pcp
from rdkit import Chem
from rdkit.Chem import Descriptors
import requests

def get_smiles(cas_number: str) -> str | None:
    """Retrieves Canonical SMILES from CAS number using PubChem or CIR."""
    try:
        results = pcp.get_compounds(cas_number, 'name')
        if results and results[0].canonical_smiles:
            return results[0].canonical_smiles
    except Exception:
        pass
    try:
        smiles = cirpy.resolve(cas_number, 'smiles')
        if smiles:
            return smiles
    except Exception:
        pass
    return None

def get_molecular_weight(cas_number: str) -> float | None:
    """Retrieves Molecular Weight from CAS number using PubChem or CIR."""
    try:
        results = pcp.get_compounds(cas_number, 'name')
        if results and results[0].molecular_weight:
            return float(results[0].molecular_weight)
    except Exception:
        pass
    try:
        mw = cirpy.resolve(cas_number, 'mw')
        return float(mw) if mw else None
    except Exception:
        pass
    return None

def get_name_from_cas(cas_number: str) -> str | None:
    """Attempts to find a common IUPAC or chemical name from CAS."""
    try:
        results = pcp.get_compounds(cas_number, 'name')
        if results and results[0].iupac_name:
            return results[0].iupac_name
    except Exception:
        pass
    try:
        name = cirpy.resolve(cas_number, 'iupac_name')
        if name:
            return name
    except Exception:
        pass
    return None

def smiles_to_inchikey(smiles: str) -> str | None:
    """Converts a SMILES string into a standardized InChIKey using RDKit."""
    try:
        mol = Chem.MolFromSmiles(smiles)
        return Chem.MolToInchiKey(mol) if mol else None
    except Exception:
        return None

def smiles_to_cas_via_inchikey(smiles: str) -> str | None:
    """Resolves a SMILES string to its primary CAS using InChIKey lookup."""
    inchikey = smiles_to_inchikey(smiles)
    if not inchikey:
        return None

    try:
        url = f"https://commonchemistry.cas.org/api/search?q={inchikey}"
        response = requests.get(url, headers={"User-Agent": "Python/CASResolver"}, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get("count", 0) > 0:
                return data["results"][0]["rn"]
    except Exception:
        pass

    try:
        cas = cirpy.resolve(inchikey, 'cas')
        if cas:
            return cas[0] if isinstance(cas, list) else cas
    except Exception:
        pass

    return None

def smiles_to_cas(smiles: str) -> str | None:
    """
    Resolves a SMILES string to its primary active CAS registry number.
    Prioritizes official CAS Common Chemistry API, InChIKey, CIR, and PubChem.
    """
    try:
        url = f"https://commonchemistry.cas.org/api/search?q={requests.utils.quote(smiles)}"
        response = requests.get(url, headers={"User-Agent": "Python/CASResolver"}, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get("count", 0) > 0:
                return data["results"][0]["rn"]
    except Exception:
        pass

    cas_via_ik = smiles_to_cas_via_inchikey(smiles)
    if cas_via_ik:
        return cas_via_ik

    try:
        cas_list = cirpy.resolve(smiles, 'cas')
        if cas_list:
            if isinstance(cas_list, str):
                return cas_list
            cas_pattern = re.compile(r'^\d{2,7}-\d{2}-\d$')
            valid_cas = [c for c in cas_list if cas_pattern.match(c)]
            if valid_cas:
                return valid_cas[0]
    except Exception:
        pass

    try:
        compounds = pcp.get_compounds(smiles, 'smiles')
        if compounds:
            cid = compounds[0].cid
            synonyms = pcp.get_synonyms(cid, 'cid')
            if synonyms and 'Synonym' in synonyms[0]:
                cas_pattern = re.compile(r'^\d{2,7}-\d{2}-\d$')
                cas_matches = [s for s in synonyms[0]['Synonym'] if cas_pattern.match(s)]
                
                if cas_matches:
                    primary_candidates = [c for c in cas_matches if len(c.split('-')[0]) <= 6]
                    return primary_candidates[0] if primary_candidates else cas_matches[0]
    except Exception:
        pass

    return None

def parse_to_metric_density(raw_text: str) -> dict:
    """Parses raw PubChem density text and standardizes values to g/cm³."""
    if not raw_text:
        return {"density_g_cm3": None, "temperature_C": None, "formatted": None}

    density_val = None
    unit_pattern = r'([\d\.]+)\s*(g/cm³|g/cm3|g/cc|g/ml|g/mL|kg/m³|kg/m3|kg/l|kg/L|lbs?/gal|lb/gal)'
    match_unit = re.search(unit_pattern, raw_text, re.IGNORECASE)

    if match_unit:
        val = float(match_unit.group(1))
        unit = match_unit.group(2).lower()
        if 'kg/m' in unit:
            val /= 1000.0
        elif 'lb' in unit:
            val *= 0.119826
        density_val = round(val, 4)
    else:
        sg_pattern = r'^\s*([\d\.]+)\s*(?:at|@|\(|\b)(?!\s*(?:°|deg|degrees|[CF]\b))'
        match_sg = re.search(sg_pattern, raw_text, re.IGNORECASE)
        if match_sg:
            density_val = round(float(match_sg.group(1)), 4)

    temp_c = None
    temp_pattern = r'([\d\.\-]+)\s*(?:°|deg|degrees)?\s*([CF])\b'
    match_temp = re.search(temp_pattern, raw_text, re.IGNORECASE)

    if match_temp:
        t_val = float(match_temp.group(1))
        t_unit = match_temp.group(2).upper()
        if t_unit == 'F':
            t_val = (t_val - 32) * 5 / 9
        temp_c = round(t_val, 1)

    formatted_str = None
    if density_val is not None:
        formatted_str = f"{density_val} g/cm³"
        if temp_c is not None:
            formatted_str += f" at {temp_c} °C"

    return {
        "density_g_cm3": density_val,
        "temperature_C": temp_c,
        "formatted": formatted_str or raw_text
    }

def get_density_metric(cas_number: str) -> dict:
    """Queries PubChem by CAS number to retrieve metric density values."""
    try:
        compounds = pcp.get_compounds(cas_number, 'name')
        if not compounds:
            return {"error": f"CAS number {cas_number} not found."}

        cid = compounds[0].cid
        url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON?heading=Density"

        req = urllib.request.Request(url, headers={'User-Agent': 'Python/3.x'})
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode('utf-8'))

            def extract_text_from_value(value: dict) -> str | None:
                if not value:
                    return None
                parts = []
                for item in value.get('StringWithMarkup', []):
                    if isinstance(item, dict):
                        text = item.get('String')
                        if text:
                            parts.append(text)
                if not parts:
                    text = value.get('String')
                    if text:
                        parts.append(text)
                return ''.join(parts).strip() if parts else None

            def find_density_string(sections):
                for sec in sections:
                    if sec.get('TOCHeading', '').strip().lower() == 'density':
                        for info in sec.get('Information', []):
                            raw = extract_text_from_value(info.get('Value', {}))
                            if raw:
                                return raw
                    for subsection in sec.get('Section', []):
                        found = find_density_string([subsection])
                        if found:
                            return found
                return None

            raw_str = find_density_string(data.get('Record', {}).get('Section', []))
            return parse_to_metric_density(raw_str)
    except Exception as e:
        return {"error": str(e)}

def smiles_to_molecular_weight(smiles: str) -> float | None:
    """Calculates molecular weight from SMILES using RDKit, PubChem, or CIR."""
    try:
        mol = Chem.MolFromSmiles(smiles)
        if mol:
            return round(Descriptors.MolWt(mol), 4)
    except Exception:
        pass

    try:
        compounds = pcp.get_compounds(smiles, 'smiles')
        if compounds and compounds[0].molecular_weight:
            return float(compounds[0].molecular_weight)
    except Exception:
        pass

    try:
        mw = cirpy.resolve(smiles, 'mw')
        if mw:
            return float(mw)
    except Exception:
        pass

    return None

def resolve_from_cas(cas_number: str) -> dict:
    """Convenience lookup when CAS number is provided."""
    smiles = get_smiles(cas_number)
    mw = get_molecular_weight(cas_number)
    density_info = get_density_metric(cas_number)
    density = density_info.get("density_g_cm3") if isinstance(density_info, dict) else None
    name = get_name_from_cas(cas_number)
    
    return {
        "cas": cas_number,
        "smiles": smiles,
        "mw": mw,
        "density": density,
        "name": name
    }

def resolve_from_smiles(smiles: str) -> dict:
    """Convenience lookup when SMILES string is provided."""
    cas = smiles_to_cas(smiles)
    mw = smiles_to_molecular_weight(smiles)
    
    density = None
    name = None
    if cas:
        density_info = get_density_metric(cas)
        density = density_info.get("density_g_cm3") if isinstance(density_info, dict) else None
        name = get_name_from_cas(cas)
    else:
        cas = "N/A"

    return {
        "cas": cas,
        "smiles": smiles,
        "mw": mw,
        "density": density,
        "name": name
    }