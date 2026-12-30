"""What Indian clinics need: UPI codes, generic names on prescriptions, and diseases that must be reported."""
import re
from urllib.parse import quote

import segno

from . import medical


def is_upi(text):
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,63}", text or ""))


def qr(text):
    """A QR code as a picture that can go straight into the page."""
    return segno.make(text, error="m").svg_data_uri(scale=5, border=3, light="#fff")


def upi_qr(to, name, rupees, about=""):
    return qr(f"upi://pay?pa={quote(to, safe='@.-_')}&pn={quote(name[:60])}&am={rupees}.00&cu=INR" + (f"&tn={quote(about)}" if about else ""))


def generics(meds):
    """Written name -> generic names, only where the written name does not say them already. Doctors here are asked to write generic names."""
    out = {}
    for m in meds:
        inside = medical.ingredients(m["name"])
        if inside and any(x not in m["name"].lower() for x in inside):
            out[m["name"]] = " + ".join(inside)
    return out


def must_report(diagnoses):
    """Every doctor in India, private ones too, must report tuberculosis to the government."""
    for d in diagnoses:
        if re.search(r"\b(tb|tuberculosis|tubercular|koch'?s?)\b", d["name"].lower()) and not re.search(r"\b(no|not|rule[d]? out|latent)\b", (d["name"] + " " + str(d.get("status") or "") + " " + str(d.get("details") or "")).lower()):
            return [{"level": "care", "text": "Tuberculosis must be reported to the government by law. Register the patient on Ni-kshay (nikshay.in)."}]
    return []
