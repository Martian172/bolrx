"""Built-in note formats, languages and the medical word list.

`rx` says which part of the prescription a section feeds.
A section of type "meds" is a medicines table; everything else is text.
"""


def s(title, instruction, rx="", type="text"):
    return {"title": title, "instruction": instruction, "rx": rx, "type": type}


MEDS = s("Medicines", "Every medicine the doctor prescribes, continues, changes or stops today.", "meds", "meds")
TESTS = s("Tests", "Investigations ordered today, one per line.", "tests")
ADVICE = s("Advice", "Home care, diet, activity and warning signs the doctor explained, one per line.", "advice")
FOLLOW = s("Follow-up", "When to come back, and what to bring.", "followup")


def t(id, name, group, about, sections, starter=False, plain=False):
    return {"id": id, "name": name, "group": group, "about": about, "sections": sections,
            "starter": starter, "plain": plain, "kind": "sections", "instructions": ""}


BUILT_IN = [
    {"id": "pad", "name": "Rx pad", "group": "Everyday", "about": "Fills every part of the prescription pad: symptoms, vitals, diagnosis, medicines and more.",
     "sections": [], "starter": True, "plain": False, "kind": "pad", "instructions": ""},
    t("opd", "OPD prescription", "Everyday", "Complaints to follow-up, ready to print as a prescription.", [
        s("Complaints", "Presenting complaints with duration, one per line.", "complaints"),
        s("History", "Relevant history of the present illness, important negatives, past illnesses, allergies and current medicines.", "history"),
        s("Vitals and examination", "Vitals with units, then examination findings, one per line.", "exam"),
        s("Diagnosis", "Diagnosis or working impression as stated by the doctor.", "diagnosis"),
        MEDS, TESTS, ADVICE, FOLLOW,
    ], starter=True),
    t("soap", "SOAP note", "Everyday", "Subjective, objective, assessment and plan.", [
        s("Subjective", "What the patient reports: complaints, course, relevant history and negatives.", "complaints"),
        s("Objective", "Vitals, examination findings and results that were discussed.", "exam"),
        s("Assessment", "The doctor's impression for each problem.", "diagnosis"),
        s("Plan", "Tests, advice, referrals and follow-up. Put medicines in the medicines table instead.", "advice"),
        MEDS,
    ], starter=True),
    t("followup", "Follow-up visit", "Everyday", "What changed since last time and what happens next.", [
        s("Since last visit", "Improvement, new symptoms, and whether medicines were taken as advised.", "complaints"),
        s("Findings today", "Vitals, examination and new results.", "exam"),
        s("Current status", "The doctor's view of each ongoing problem.", "diagnosis"),
        MEDS, TESTS, ADVICE, FOLLOW,
    ], starter=True),
    t("patient", "Patient instructions", "For the patient", "Simple take-home instructions in plain words.", [
        s("What you have", "Explain the condition to the patient in one or two very simple sentences."),
        s("How to take your medicines", "One line per medicine in everyday words: what it is called, how much, when, for how long."),
        s("What to do at home", "The home care the doctor advised, in simple words."),
        s("Come back sooner if", "Warning signs the doctor mentioned."),
        s("Next visit", "When to return and what to bring."),
    ], starter=True, plain=True),
    t("referral", "Referral letter", "Letters", "A short letter to another doctor.", [
        s("Reason for referral", "Who the patient is referred to and the question being asked."),
        s("Clinical summary", "A concise paragraph covering history, findings and results."),
        s("Working diagnosis", "As stated by the doctor.", "diagnosis"),
        {**MEDS, "title": "Current medicines", "instruction": "Medicines the patient is on now, including any started today."},
        s("Request", "What the referring doctor would like done."),
    ], starter=True),
    t("case", "Detailed case history", "Everyday", "A full first-visit work-up.", [
        s("Chief complaint", "Main complaint with duration.", "complaints"),
        s("History of present illness", "Chronological account with onset, character, severity, triggers and relevant negatives.", "history"),
        s("Past history", "Past illnesses, operations and admissions."),
        s("Medicines and allergies", "What the patient already takes, and any allergies."),
        s("Family and personal history", "Family illnesses, smoking, alcohol, diet, sleep and work."),
        s("Examination", "Vitals and system-wise findings.", "exam"),
        s("Impression", "Provisional and differential diagnoses the doctor mentioned.", "diagnosis"),
        MEDS, TESTS, ADVICE, FOLLOW,
    ]),
    t("child", "Child visit", "Specialty", "Growth, feeding, vaccines and doses as spoken.", [
        s("Complaints", "As told by the parent, with duration.", "complaints"),
        s("Feeding, sleep and activity", "Only what was discussed.", "history"),
        s("Growth and vaccines", "Weight, height, milestones and vaccine status."),
        s("Examination", "Vitals and findings, including hydration.", "exam"),
        s("Diagnosis", "As stated by the doctor.", "diagnosis"),
        {**MEDS, "instruction": "Medicines given today. Keep doses exactly as spoken, including ml and mg."},
        {**ADVICE, "title": "Advice to parents"}, FOLLOW,
    ]),
    t("antenatal", "Antenatal visit", "Specialty", "Pregnancy check-up with dates, fetal findings and plan.", [
        s("Pregnancy details", "Gravida, para, LMP, EDD and weeks of gestation.", "history"),
        s("Complaints", "Including fetal movements, bleeding, pain or swelling.", "complaints"),
        s("Examination", "BP, weight, fundal height, fetal heart rate, presentation.", "exam"),
        s("Scans and results", "Results that were discussed."),
        s("Impression", "Including any risk factors stated.", "diagnosis"),
        MEDS, TESTS, ADVICE, FOLLOW,
    ]),
    t("chronic", "Diabetes and BP review", "Specialty", "Readings, control and changes in treatment.", [
        s("Home readings and symptoms", "Sugar and BP readings, low-sugar episodes and symptoms.", "complaints"),
        s("Taking medicines", "Missed doses and side effects.", "history"),
        s("Findings today", "BP, weight, foot check and recent results with units.", "exam"),
        s("Control", "The doctor's view of how well each condition is controlled.", "diagnosis"),
        MEDS, TESTS, {**ADVICE, "title": "Diet and lifestyle"}, FOLLOW,
    ]),
    t("injury", "Bone, joint and injury", "Specialty", "Mechanism, movement, imaging and rehab.", [
        s("Complaint", "Site, side, duration and how it happened.", "complaints"),
        s("Pain and function", "Severity, what makes it better or worse, what the patient cannot do.", "history"),
        s("Examination", "Swelling, tenderness, range of movement, nerve and blood supply. Always keep the side.", "exam"),
        s("Imaging", "X-ray, MRI or CT findings that were discussed."),
        s("Diagnosis", "As stated by the doctor, with the side.", "diagnosis"),
        MEDS, TESTS, {**ADVICE, "title": "Support and physiotherapy"}, FOLLOW,
    ]),
    t("skin", "Skin visit", "Specialty", "Lesion description, triggers and topical treatment.", [
        s("Complaint", "Site, duration, itching or pain, spread.", "complaints"),
        s("Triggers and past treatment", "Products, exposures and what has been tried.", "history"),
        s("Skin findings", "Type, colour, size, distribution.", "exam"),
        s("Diagnosis", "As stated by the doctor.", "diagnosis"),
        {**MEDS, "instruction": "Creams and tablets, with where and how to apply."}, ADVICE, FOLLOW,
    ]),
    t("mind", "Mental health session", "Specialty", "Concerns, mental state, safety and plan.", [
        s("Concerns", "What the patient wants help with, in their words where useful.", "complaints"),
        s("Background", "Relevant past, family, work and substance use.", "history"),
        s("Mental state", "Appearance, mood, speech, thought, sleep and appetite as observed or stated.", "exam"),
        s("Safety", "Any discussion of self-harm or harm to others, exactly as said, including clear denials."),
        s("Impression", "As stated by the doctor.", "diagnosis"),
        MEDS, s("Therapy plan", "Goals, exercises and referrals.", "advice"), FOLLOW,
    ]),
    t("dental", "Dental visit", "Specialty", "Tooth-wise findings, work done and next steps.", [
        s("Complaint", "With tooth or area and duration.", "complaints"),
        s("Oral findings", "Tooth numbers exactly as spoken.", "exam"),
        s("Diagnosis", "As stated by the dentist.", "diagnosis"),
        s("Work done today", "Procedures and materials."),
        MEDS, ADVICE, {**FOLLOW, "title": "Next appointment"},
    ]),
    t("discharge", "Discharge summary", "Letters", "Stay, treatment given and going-home plan.", [
        s("Reason for admission", "With dates if stated.", "complaints"),
        s("Hospital course", "What was found and done, in order.", "history"),
        s("Final diagnosis", "As stated by the doctor.", "diagnosis"),
        s("Condition at discharge", "Vitals and general state.", "exam"),
        {**MEDS, "title": "Medicines at discharge"}, ADVICE, FOLLOW,
    ]),
]

RX_FIELDS = [
    {"key": "complaints", "title": "Complaints"}, {"key": "history", "title": "History"},
    {"key": "exam", "title": "Vitals and examination"}, {"key": "diagnosis", "title": "Diagnosis"},
    {"key": "meds", "title": "Medicines"}, {"key": "tests", "title": "Tests"},
    {"key": "advice", "title": "Advice"}, {"key": "followup", "title": "Follow-up"},
]

# code is ISO 639-1 (Whisper); bcp is what Gemini Transcribe expects.
BOTH = "English + Hindi"  # prints each English line with its Hindi below it
LANGUAGES = [{"code": c, "name": n, "bcp": b} for c, n, b in [
    ("en", "English", "en-IN"), ("hi", "Hindi", "hi-IN"), ("pa", "Punjabi", "pa-Guru-IN"), ("bn", "Bengali", "bn-IN"),
    ("mr", "Marathi", "mr-IN"), ("gu", "Gujarati", "gu-IN"), ("ta", "Tamil", "ta-IN"), ("te", "Telugu", "te-IN"),
    ("kn", "Kannada", "kn-IN"), ("ml", "Malayalam", "ml-IN"), ("or", "Odia", "or-IN"), ("as", "Assamese", "as-IN"),
    ("ne", "Nepali", "ne-NP"), ("ar", "Arabic", "ar-EG"), ("es", "Spanish", "es-419"), ("fr", "French", "fr-FR"),
]]

# Names speech models often mishear. The doctor's own words are added in front of these.
VOCAB = """paracetamol ibuprofen diclofenac aceclofenac naproxen tramadol etoricoxib amoxicillin clavulanate azithromycin
cefixime cefuroxime cefpodoxime ceftriaxone ciprofloxacin levofloxacin ofloxacin doxycycline metronidazole nitrofurantoin
linezolid fluconazole itraconazole acyclovir albendazole ivermectin cetirizine levocetirizine fexofenadine montelukast
bilastine chlorpheniramine phenylephrine ambroxol guaifenesin dextromethorphan salbutamol levosalbutamol budesonide
formoterol tiotropium prednisolone methylprednisolone dexamethasone hydrocortisone metformin glimepiride gliclazide
sitagliptin vildagliptin teneligliptin dapagliflozin empagliflozin pioglitazone insulin glargine telmisartan losartan
olmesartan ramipril enalapril amlodipine cilnidipine metoprolol bisoprolol atenolol carvedilol hydrochlorothiazide
chlorthalidone furosemide torsemide spironolactone atorvastatin rosuvastatin aspirin clopidogrel ticagrelor apixaban
rivaroxaban warfarin levothyroxine carbimazole pantoprazole rabeprazole omeprazole esomeprazole domperidone ondansetron
famotidine sucralfate dicyclomine drotaverine loperamide lactulose mebeverine gabapentin pregabalin amitriptyline
escitalopram sertraline fluoxetine clonazepam alprazolam zolpidem levetiracetam valproate carbamazepine betahistine
cinnarizine propranolol sumatriptan tamsulosin finasteride solifenacin febuxostat allopurinol colchicine
hydroxychloroquine methotrexate sulfasalazine cholecalciferol methylcobalamin clotrimazole mupirocin clobetasol
mometasone ketoconazole HbA1c creatinine SpO2 ECG echocardiography ultrasonography hemoglobin bilirubin SGOT SGPT TSH
hypertension hypothyroidism dyslipidemia pharyngitis bronchitis gastritis cellulitis spondylosis""".split()
