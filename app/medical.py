"""Built-in medical lists: common complaints and diagnoses with ICD-10 codes, medicines, tests, and basic safety rules.

Codes come only from this list. The AI is never asked to produce a code, because it can make one up.
"""
import re
from difflib import get_close_matches

from . import brands

_SYMPTOMS = """Fever R50.9|Cough R05|Sore throat R07.0|Headache R51|Body pain R52.9|Generalized weakness R53|Fatigue R53|Breathlessness R06.0|Chest pain R07.4
Abdominal pain R10.4|Upper abdominal pain R10.1|Vomiting R11|Nausea R11|Loose stools|Constipation K59.0|Burning urination R30.0|Frequent urination R35|Dizziness R42
Palpitations R00.2|Joint pain M25.5|Back pain M54.9|Low back pain M54.5|Neck pain M54.2|Knee pain M25.5|Shoulder pain M25.5|Itching L29.9|Skin rash R21|Swelling of legs R60.0
Runny nose|Blocked nose|Sneezing|Loss of appetite R63.0|Weight loss R63.4|Weight gain R63.5|Excessive thirst R63.1|Sleeplessness G47.0|Anxiety F41.9|Low mood
Ear pain H92.0|Reduced hearing H91.9|Ear discharge H92.1|Eye redness|Blurred vision H53.8|Watering of eyes H04.2|Heartburn R12|Bloating R14|Blood in stool|Chills
Night sweats R61.9|Hair fall L65.9|Period pain N94.6|Irregular periods N92.6|White discharge N89.8|Numbness R20.0|Tingling R20.2|Seizure R56.8|Fainting R55
Wheeze R06.2|Hoarseness R49.0|Toothache K08.8|Nosebleed R04.0|Coughing blood R04.2|Snoring R06.5|Muscle cramps R25.2|Mouth ulcers K12.0|Difficulty swallowing R13"""

_DIAGNOSES = """Acute upper respiratory infection J06.9|Common cold J00|Acute pharyngitis J02.9|Acute tonsillitis J03.9|Acute sinusitis J01.9|Acute bronchitis J20.9|Pneumonia J18.9
Asthma J45.9|COPD J44.9|Allergic rhinitis J30.4|Influenza J11.1|COVID-19 U07.1|Viral fever B34.9|Dengue fever A97.9|Malaria B54|Typhoid fever A01.0|Chikungunya A92.0
Acute gastroenteritis A09|Food poisoning A05.9|Gastro-oesophageal reflux disease K21.9|Gastritis K29.7|Peptic ulcer K27.9|Irritable bowel syndrome K58.9|Constipation K59.0
Haemorrhoids K64.9|Anal fissure K60.2|Gallstones K80.2|Fatty liver K76.0|Viral hepatitis B19.9|Acute appendicitis K35.8|Urinary tract infection N39.0|Kidney stone N20.0
Chronic kidney disease N18.9|Benign prostatic hyperplasia N40|Type 2 diabetes mellitus E11.9|Type 1 diabetes mellitus E10.9|Prediabetes R73.0|Hypothyroidism E03.9
Hyperthyroidism E05.9|Obesity E66.9|Dyslipidaemia E78.5|Vitamin D deficiency E55.9|Vitamin B12 deficiency E53.8|Iron deficiency anaemia D50.9|Anaemia D64.9|Gout M10.9
Hypertension I10|Ischaemic heart disease I25.9|Angina I20.9|Heart failure I50.9|Stroke I64|Varicose veins I83.9|Migraine G43.9|Tension headache G44.2
Benign positional vertigo H81.1|Epilepsy G40.9|Parkinson disease G20|Sciatica M54.3|Carpal tunnel syndrome G56.0|Bell palsy G51.0|Osteoarthritis of knee M17.9
Rheumatoid arthritis M06.9|Osteoporosis M81.9|Cervical spondylosis M47.8|Lumbar spondylosis M47.8|Frozen shoulder M75.0|Plantar fasciitis M72.2|Ankle sprain S93.4
Low back pain M54.5|Acute otitis media H66.9|Otitis externa H60.9|Ear wax H61.2|Conjunctivitis H10.9|Stye H00.0|Cataract H26.9|Dry eye H04.1|Acne L70.9|Eczema L30.9
Atopic dermatitis L20.9|Psoriasis L40.9|Tinea corporis B35.4|Scabies B86|Urticaria L50.9|Cellulitis L03.9|Impetigo L01.0|Chickenpox B01.9|Herpes zoster B02.9|Viral warts B07
Alopecia L65.9|Polycystic ovarian syndrome E28.2|Dysmenorrhoea N94.6|Vaginal candidiasis B37.3|Menopausal symptoms N95.1|Anxiety disorder F41.9|Depression F32.9
Insomnia G47.0|Alcohol dependence F10.2|Dental caries K02.9|Gingivitis K05.1|Hand, foot and mouth disease B08.4|Worm infestation B82.0|Measles B05.9|Mumps B26.9|Dehydration E86"""


def _codes(text):
    out = {}
    for item in re.split(r"[|\n]", text):
        m = re.fullmatch(r"(.+?)(?: ([A-Z]\d\d(?:\.\d)?))?", item.strip())
        out[m[1]] = m[2] or ""
    return out


SYMPTOMS, DIAGNOSES = _codes(_SYMPTOMS), _codes(_DIAGNOSES)

# class: medicines with the forms and strengths usually stocked
_MEDS = """fever and pain (paracetamol)=Tab. Paracetamol 500 mg|Tab. Paracetamol 650 mg|Syp. Paracetamol 250 mg/5 ml
NSAID=Tab. Ibuprofen 400 mg|Tab. Diclofenac 50 mg|Tab. Aceclofenac 100 mg|Tab. Naproxen 250 mg|Tab. Etoricoxib 60 mg|Tab. Etoricoxib 90 mg|Cap. Indomethacin 25 mg|Tab. Mefenamic acid 500 mg|Tab. Ketorolac 10 mg
opioid=Cap. Tramadol 50 mg
penicillin=Cap. Amoxicillin 500 mg|Tab. Amoxicillin + Clavulanate 625 mg|Syp. Amoxicillin 125 mg/5 ml|Inj. Ampicillin 500 mg|Inj. Piperacillin + Tazobactam 4.5 g
cephalosporin=Tab. Cefixime 200 mg|Tab. Cefuroxime 500 mg|Tab. Cefpodoxime 200 mg|Cap. Cephalexin 500 mg|Inj. Ceftriaxone 1 g
macrolide=Tab. Azithromycin 500 mg|Tab. Clarithromycin 500 mg|Tab. Erythromycin 500 mg
quinolone=Tab. Ciprofloxacin 500 mg|Tab. Levofloxacin 500 mg|Tab. Ofloxacin 200 mg|Tab. Norfloxacin 400 mg
tetracycline=Cap. Doxycycline 100 mg|Cap. Minocycline 100 mg
sulfonamide=Tab. Cotrimoxazole 960 mg|Tab. Sulfasalazine 500 mg
nitroimidazole=Tab. Metronidazole 400 mg|Tab. Tinidazole 500 mg|Tab. Ornidazole 500 mg
other antibiotic=Cap. Nitrofurantoin 100 mg|Tab. Linezolid 600 mg|Sachet Fosfomycin 3 g
antifungal=Cap. Fluconazole 150 mg|Cap. Itraconazole 100 mg|Tab. Terbinafine 250 mg
antiviral=Tab. Acyclovir 800 mg|Tab. Valacyclovir 1 g|Cap. Oseltamivir 75 mg
worm medicine=Tab. Albendazole 400 mg|Tab. Ivermectin 12 mg
antihistamine=Tab. Cetirizine 10 mg|Tab. Levocetirizine 5 mg|Tab. Fexofenadine 120 mg|Tab. Fexofenadine 180 mg|Tab. Bilastine 20 mg|Tab. Loratadine 10 mg|Tab. Hydroxyzine 25 mg
allergy and asthma=Tab. Montelukast 10 mg
cough medicine=Syp. Ambroxol 30 mg/5 ml|Syp. Dextromethorphan 10 mg/5 ml
inhaler=Inh. Salbutamol 100 mcg|Inh. Budesonide 200 mcg|Inh. Formoterol + Budesonide 200 mcg|Inh. Tiotropium 18 mcg
steroid=Tab. Prednisolone 10 mg|Tab. Methylprednisolone 8 mg|Tab. Dexamethasone 4 mg|Tab. Deflazacort 6 mg
diabetes=Tab. Metformin 500 mg|Tab. Metformin 1000 mg|Tab. Glimepiride 1 mg|Tab. Glimepiride 2 mg|Tab. Gliclazide 60 mg|Tab. Sitagliptin 100 mg|Tab. Vildagliptin 50 mg|Tab. Teneligliptin 20 mg|Tab. Dapagliflozin 10 mg|Tab. Empagliflozin 10 mg|Tab. Pioglitazone 15 mg|Inj. Insulin glargine 100 IU/ml
ARB=Tab. Telmisartan 40 mg|Tab. Losartan 50 mg|Tab. Olmesartan 20 mg|Tab. Valsartan 80 mg
ACE inhibitor=Tab. Ramipril 5 mg|Tab. Enalapril 5 mg|Tab. Lisinopril 5 mg|Tab. Perindopril 4 mg
calcium channel blocker=Tab. Amlodipine 5 mg|Tab. Cilnidipine 10 mg|Tab. Nifedipine 20 mg
beta blocker=Tab. Metoprolol 25 mg|Tab. Metoprolol 50 mg|Tab. Bisoprolol 5 mg|Tab. Atenolol 50 mg|Tab. Carvedilol 6.25 mg|Tab. Propranolol 20 mg|Tab. Propranolol 40 mg
diuretic=Tab. Hydrochlorothiazide 12.5 mg|Tab. Chlorthalidone 12.5 mg|Tab. Furosemide 40 mg|Tab. Torsemide 10 mg
potassium-sparing diuretic=Tab. Spironolactone 25 mg|Tab. Eplerenone 25 mg
statin=Tab. Atorvastatin 10 mg|Tab. Atorvastatin 20 mg|Tab. Atorvastatin 40 mg|Tab. Rosuvastatin 10 mg|Tab. Simvastatin 20 mg
antiplatelet=Tab. Aspirin 75 mg|Tab. Clopidogrel 75 mg|Tab. Ticagrelor 90 mg
anticoagulant=Tab. Warfarin 5 mg|Tab. Apixaban 5 mg|Tab. Rivaroxaban 20 mg|Cap. Dabigatran 110 mg
nitrate=Tab. Isosorbide mononitrate 20 mg|Tab. Nitroglycerin 2.6 mg
PDE5 inhibitor=Tab. Sildenafil 50 mg|Tab. Tadalafil 10 mg
thyroid=Tab. Levothyroxine 25 mcg|Tab. Levothyroxine 50 mcg|Tab. Levothyroxine 100 mcg|Tab. Carbimazole 10 mg
acid reducer (PPI)=Tab. Pantoprazole 40 mg|Cap. Omeprazole 20 mg|Tab. Rabeprazole 20 mg|Tab. Esomeprazole 40 mg
stomach=Tab. Domperidone 10 mg|Tab. Ondansetron 4 mg|Syp. Sucralfate 1 g/10 ml|Tab. Dicyclomine 20 mg|Tab. Drotaverine 80 mg|Tab. Famotidine 20 mg|Syp. Lactulose 10 g/15 ml|Sachet ORS|Cap. Loperamide 2 mg|Tab. Mebeverine 200 mg
nerve pain=Cap. Pregabalin 75 mg|Tab. Gabapentin 300 mg|Tab. Amitriptyline 10 mg
SSRI=Tab. Escitalopram 10 mg|Tab. Sertraline 50 mg|Cap. Fluoxetine 20 mg|Tab. Paroxetine 12.5 mg
benzodiazepine=Tab. Clonazepam 0.5 mg|Tab. Alprazolam 0.25 mg|Tab. Lorazepam 1 mg
epilepsy=Tab. Levetiracetam 500 mg|Tab. Sodium valproate 500 mg|Tab. Carbamazepine 200 mg|Tab. Phenytoin 100 mg
vertigo and migraine=Tab. Betahistine 16 mg|Tab. Cinnarizine 25 mg|Tab. Sumatriptan 50 mg
urology=Cap. Tamsulosin 0.4 mg|Tab. Finasteride 5 mg|Tab. Solifenacin 5 mg
gout=Tab. Febuxostat 40 mg|Tab. Allopurinol 100 mg|Tab. Colchicine 0.5 mg
immune modifier=Tab. Methotrexate 7.5 mg|Tab. Hydroxychloroquine 200 mg
vitamin=Cap. Vitamin D3 60000 IU|Tab. Calcium + Vitamin D3 500 mg|Tab. Methylcobalamin 1500 mcg|Tab. Ferrous sulphate 200 mg|Tab. Folic acid 5 mg|Tab. Zinc 20 mg
skin=Cream Clotrimazole 1%|Cream Mupirocin 2%|Cream Mometasone 0.1%|Cream Clobetasol 0.05%|Lotion Permethrin 5%|Lotion Calamine|Gel Adapalene 0.1%|Cap. Isotretinoin 20 mg
eye and ear=Drops Moxifloxacin 0.5%|Drops Carboxymethylcellulose 0.5%|Drops Ofloxacin 0.3%"""

FORMS = r"^(tab|cap|syp|syr|inj|inh|drops?|cream|gel|oint|ointment|lotion|sachet|tablet|capsule|syrup|injection|inhaler|susp|neb|spray)\b\.?\s*"


def generic(name):
    """'Tab. Paracetamol 650 mg' becomes 'paracetamol'."""
    name = re.sub(FORMS, "", (name or "").strip().lower())
    return re.sub(r"\s+", " ", re.split(r"\s\d|\s*\(", name)[0]).strip()


MEDICINES, CLASS_OF = [], {}
for _line in _MEDS.split("\n"):
    _group, _items = _line.split("=")
    for _m in _items.split("|"):
        MEDICINES.append(_m)
        for _part in generic(_m).split(" + "):
            CLASS_OF.setdefault(_part, _group)

TESTS = """Complete blood count|Fasting blood sugar|Post-meal blood sugar|Random blood sugar|HbA1c|Lipid profile|Liver function test|Kidney function test|Serum creatinine|Serum electrolytes
Thyroid profile (T3, T4, TSH)|TSH|Urine routine|Urine culture|Stool routine|ESR|CRP|Dengue NS1 and antibodies|Malaria parasite smear|Typhoid blood culture|Vitamin D|Vitamin B12|Serum ferritin
Serum uric acid|Chest X-ray|ECG|2D Echo|Ultrasound abdomen|X-ray knee|X-ray lumbar spine|MRI brain|MRI lumbar spine|CT brain|Spirometry|Pregnancy test|HBsAg|HIV test|Pap smear|PSA""".replace("\n", "|").split("|")

ADVICE = """Drink plenty of fluids|Rest well|Warm salt water gargles|Steam inhalation|Avoid oily and spicy food|Eat small, frequent meals|Reduce salt|Avoid sugar and sweets|Walk 30 minutes daily
Do not skip medicines|Finish the full course of antibiotics|Stop smoking|Avoid alcohol|Check blood pressure at home|Check blood sugar at home|Avoid painkillers without advice
Do not lie down for 2 hours after meals|Keep the area clean and dry|Wash hands often|Come back at once if you feel worse""".replace("\n", "|").split("|")

for _inside in brands.CONTAINS.values():
    for _part in _inside:
        CLASS_OF.setdefault(_part, brands.CLASSES.get(_part, "other"))
for _part, _group in brands.CLASSES.items():
    CLASS_OF.setdefault(_part, _group)

CLASS_OF["clavulanate"] = CLASS_OF["tazobactam"] = "helper"  # given with a penicillin, but not one


def ingredients(name):
    """What a written medicine contains: 'Tab. Augmentin 625' gives ['amoxicillin', 'clavulanate']. Empty when BolRx does not know it."""
    text = re.sub(FORMS, "", (name or "").strip().lower())
    text = re.split(r"[\s-]\d|\s*\(", text)[0].strip()
    words = re.split(r"[\s-]+", text)
    for n in range(len(words), 0, -1):  # the longest brand name wins, so Telma-H is not read as Telma
        if " ".join(words[:n]) in brands.CONTAINS:
            return list(brands.CONTAINS[" ".join(words[:n])])
    found = []
    for part in re.split(r"\s*(?:\+|/|&|,|\band\b|\bwith\b)\s*", text):
        part = brands.SAME.get(part, part)
        # Salts such as "diclofenac sodium" are found by looking for the known name inside.
        for one in part.split(" + "):
            found += [one] if one in CLASS_OF else [k for k in {**CLASS_OF, **brands.SAME} if re.search(rf"\b{re.escape(k)}\b", one)]
    return list(dict.fromkeys(brands.SAME.get(f, f) for f in found))


def _sound(name):
    """How a name sounds, roughly: "Shalkal" and "Shelcal" are the same."""
    name = re.sub(r"[^a-z]", "", name.lower().replace("ph", "f").replace("ck", "k").replace("x", "ks"))
    return re.sub(r"(.)\1+", r"\1", name.translate(str.maketrans("cqzeiouy", "kksaaaaa")))


def nearest(name):
    """A known medicine that sounds like an unknown one, or "". Only ever offered as a question, never put in by itself."""
    mine = _sound(re.sub(r"\b(tab|tablets?|cap|capsules?|syrup|syp|injection|drops?|cream|gel|suspension)\b", "", generic(name)))
    if len(mine) < 4 or ingredients(name):
        return ""
    known = {_sound(k): k for k in [*CLASS_OF, *brands.NAMES]}
    close = get_close_matches(mine, [k for k in known if k[:1] == mine[0]], 1, 0.86)
    return known[close[0]][:1].upper() + known[close[0]][1:] if close else ""


EXAM = ["General condition", "Throat", "Chest", "Heart sounds", "Abdomen", "Nervous system", "Skin", "Ears", "Eyes", "Joints", "Spine", "Lymph nodes", "Swelling of feet", "Pallor", "Jaundice"]
ALLERGIES = ["Penicillin", "Sulfa drugs", "NSAIDs", "Aspirin", "Cephalosporins", "Ibuprofen", "Dust", "Pollen", "Peanuts", "Milk", "Eggs", "Seafood", "Latex"]
LIFESTYLE = ["Smoking", "Tobacco chewing", "Alcohol", "Vegetarian", "No exercise", "Night shifts", "Poor sleep"]
FAMILY = ["Diabetes", "Hypertension", "Heart disease", "Stroke", "Cancer", "Asthma", "Thyroid disorder", "Kidney disease"]
SURGERIES = ["Appendix removal", "Caesarean section", "Gallbladder removal", "Hernia repair", "Heart stent", "Heart bypass", "Hysterectomy", "Cataract surgery", "Knee replacement"]

LISTS = {
    "symptoms": SYMPTOMS, "diagnosis": DIAGNOSES, "conditions": DIAGNOSES, "meds": MEDICINES, "medications": MEDICINES, "tests": TESTS, "advice": ADVICE,
    "exam": EXAM, "allergies": ALLERGIES, "lifestyle": LIFESTYLE, "family": FAMILY, "surgeries": SURGERIES,
}


def code_for(kind, name):
    table = SYMPTOMS if kind == "symptoms" else DIAGNOSES
    wanted = (name or "").strip().lower()
    return next((c for n, c in table.items() if n.lower() == wanted), "")


# ---------- Basic safety check ----------

_ALLERGY_CLASS = [("penicillin|amoxicillin|ampicillin", {"penicillin"}), ("cephalosporin|cef", {"cephalosporin"}), ("sulfa|sulpha|sulfon", {"sulfonamide"}),
                  ("nsaid|painkiller|ibuprofen|diclofenac|aspirin", {"NSAID"}), ("quinolone|floxacin", {"quinolone"}), ("macrolide|azithro|erythro", {"macrolide"})]

# (either side is a class or a medicine name, the other side, why it matters)
_PAIRS = [
    ("anticoagulant", "NSAID", "raises the risk of serious bleeding"), ("anticoagulant", "antiplatelet", "raises the risk of serious bleeding"),
    ("antiplatelet", "NSAID", "raises the risk of stomach bleeding"), ("nitrate", "PDE5 inhibitor", "can cause a dangerous fall in blood pressure"),
    ("ACE inhibitor", "ARB", "should not usually be used together (kidney injury, high potassium)"),
    ("ACE inhibitor", "potassium-sparing diuretic", "can raise potassium. Check levels"), ("ARB", "potassium-sparing diuretic", "can raise potassium. Check levels"),
    ("ACE inhibitor", "NSAID", "can harm the kidneys, more so with a diuretic"), ("ARB", "NSAID", "can harm the kidneys, more so with a diuretic"),
    ("SSRI", "opioid", "raises the risk of serotonin syndrome and seizures"), ("SSRI", "linezolid", "can cause serotonin syndrome"),
    ("SSRI", "NSAID", "raises the risk of bleeding"), ("methotrexate", "NSAID", "can raise methotrexate to toxic levels"),
    ("methotrexate", "cotrimoxazole", "can cause severe bone marrow suppression"), ("warfarin", "nitroimidazole", "strongly raises the effect of warfarin"),
    ("warfarin", "macrolide", "can raise the effect of warfarin"), ("warfarin", "quinolone", "can raise the effect of warfarin"),
    ("warfarin", "antifungal", "can raise the effect of warfarin"), ("simvastatin", "clarithromycin", "raises the risk of muscle breakdown"),
    ("atorvastatin", "clarithromycin", "raises the risk of muscle breakdown"), ("clopidogrel", "omeprazole", "can reduce the effect of clopidogrel"),
    ("clopidogrel", "esomeprazole", "can reduce the effect of clopidogrel"), ("opioid", "benzodiazepine", "can cause dangerous drowsiness and slow breathing"),
    ("allopurinol", "azathioprine", "can cause severe bone marrow suppression"), ("steroid", "NSAID", "raises the risk of stomach ulcers"),
]
_CONDITIONS = [
    ("asthma", {"propranolol", "carvedilol", "atenolol"}, "can trigger bronchospasm in asthma"), ("asthma", {"NSAID"}, "can trigger asthma in some patients"),
    ("kidney", {"NSAID"}, "can worsen kidney function"), ("kidney", {"metformin", "nitrofurantoin"}, "needs a kidney function check first"),
    ("peptic ulcer|gastric ulcer", {"NSAID"}, "can cause bleeding from an ulcer"), ("heart failure", {"NSAID", "pioglitazone"}, "can worsen heart failure"),
    ("pregnan", {"ACE inhibitor", "ARB", "statin", "warfarin", "methotrexate", "isotretinoin", "tetracycline", "quinolone", "sodium valproate", "NSAID"},
     "needs review in pregnancy"),
]


def _matches(name, rule):
    return rule == name or CLASS_OF.get(name) == rule


def _years(age):
    m = re.match(r"\s*(\d+)\s*([a-z]*)", (age or "").lower())
    if not m:
        return None
    return 0 if m[2][:1] in ("m", "d", "w") else int(m[1])


def safety(meds, history, age):
    """Common, well-known problems only. The screen says so, too."""
    out, seen, unknown = [], [], []
    for rows, when in ((meds, "now"), (history.get("medications") or [], "takes")):
        for m in rows:
            if not (m.get("name") or "").strip():
                continue
            inside = ingredients(m["name"])
            if not inside and m["name"] not in unknown:
                unknown.append(m["name"])
            for part in inside:
                # A brand is shown with the ingredient that matters, so the reason is clear.
                seen.append((part, m["name"] if part in m["name"].lower() else f"{m['name']} (contains {part})", when))

    def add(level, text):
        if text not in [x["text"] for x in out]:
            out.append({"level": level, "text": text})

    years = _years(age)
    for part, full, when in seen:
        group = CLASS_OF.get(part, "")
        if when == "now":
            for a in history.get("allergies") or []:
                allergy = " ".join([a["name"].lower(), *ingredients(a["name"])])
                same = part in allergy or (len(a["name"]) > 3 and a["name"].lower() in part)
                related = any(re.search(p, allergy) and (group in c or ("NSAID" in c and part == "aspirin")) for p, c in _ALLERGY_CLASS)
                if same or related:
                    add("stop", f"{full}: patient is allergic to {a['name']}.")
                elif group == "cephalosporin" and re.search("penicillin|amoxi|ampi", allergy):
                    add("care", f"{full}: patient is allergic to {a['name']}. Cross-reaction is possible.")
            for word, rules, why in _CONDITIONS:
                if any(re.search(word, c["name"].lower()) and c.get("status", "Y") == "Y" for c in history.get("conditions") or []) and any(_matches(part, r) for r in rules):
                    add("care", f"{full} {why}.")
            if years is not None:
                if years < 16 and part == "aspirin":
                    add("stop", f"{full}: avoid aspirin under 16 years (Reye syndrome).")
                if years < 12 and part == "nimesulide":
                    add("stop", f"{full}: not allowed under 12 years in India (liver injury).")
                if years < 12 and group == "opioid":
                    add("stop", f"{full}: avoid under 12 years (dangerously slow breathing).")
                if years < 8 and group == "tetracycline":
                    add("stop", f"{full}: avoid under 8 years (tooth staining).")
                if years < 18 and group == "quinolone" and not full.lower().startswith("drops"):
                    add("care", f"{full}: use under 18 years only when there is no better choice.")
    for i, (a, fa, wa) in enumerate(seen):
        for b, fb, wb in seen[i + 1:]:
            if fa.split(" (contains")[0] == fb.split(" (contains")[0] and wa == wb or "now" not in (wa, wb):
                continue
            if a == b:
                if wa == wb:
                    add("care", f"{a.capitalize()} is in more than one medicine: {fa.split(' (contains')[0]} and {fb.split(' (contains')[0]}.")
                elif fa.lower() != fb.lower():
                    add("care", f"{fa}: the patient already takes {fb}.")
                continue
            if CLASS_OF.get(a) == CLASS_OF.get(b) in ("NSAID", "antihistamine", "acid reducer (PPI)", "statin", "ARB", "ACE inhibitor", "SSRI", "benzodiazepine", "beta blocker"):
                add("care", f"{fa} and {fb} are the same type of medicine ({CLASS_OF[a]}).")
            for x, y, why in _PAIRS:
                if (_matches(a, x) and _matches(b, y)) or (_matches(a, y) and _matches(b, x)):
                    add("stop" if "dangerous" in why or "severe" in why or "serious bleeding" in why else "care", f"{fa} with {fb} {why}.")
    if unknown:
        out.append({"level": "info", "text": f"Not checked, because BolRx does not know what is in: {', '.join(unknown)}."})
    return sorted(out, key=lambda x: ("stop", "care", "info").index(x["level"]))
