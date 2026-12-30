"""Bedside scores and questionnaires. Scoring is fixed here, never done by the AI."""

_FREQ = [["Not at all", 0], ["Several days", 1], ["More than half the days", 2], ["Nearly every day", 3]]
_YES = [["No", 0], ["Yes", 1]]


def _q(text, options=_YES):
    return {"text": text, "options": options}


ASSESSMENTS = [
    {"id": "phq9", "name": "PHQ-9", "about": "Low mood over the last 2 weeks", "questions": [_q(x, _FREQ) for x in [
        "Little interest or pleasure in doing things", "Feeling down, depressed or hopeless", "Trouble falling or staying asleep, or sleeping too much",
        "Feeling tired or having little energy", "Poor appetite or overeating", "Feeling bad about yourself, or that you are a failure or have let yourself or your family down",
        "Trouble concentrating on things, such as reading or watching television",
        "Moving or speaking so slowly that others noticed, or being so restless that you moved around much more than usual",
        "Thoughts that you would be better off dead, or of hurting yourself"]],
     "bands": [[0, "Minimal"], [5, "Mild"], [10, "Moderate"], [15, "Moderately severe"], [20, "Severe"]], "max": 27},
    {"id": "gad7", "name": "GAD-7", "about": "Anxiety over the last 2 weeks", "questions": [_q(x, _FREQ) for x in [
        "Feeling nervous, anxious or on edge", "Not being able to stop or control worrying", "Worrying too much about different things", "Trouble relaxing",
        "Being so restless that it is hard to sit still", "Becoming easily annoyed or irritable", "Feeling afraid as if something awful might happen"]],
     "bands": [[0, "Minimal"], [5, "Mild"], [10, "Moderate"], [15, "Severe"]], "max": 21},
    {"id": "centor", "name": "Sore throat score (Centor, McIsaac)", "about": "Chance of a streptococcal sore throat", "questions": [
        _q("Fever above 38 °C (100.4 °F)"), _q("No cough"), _q("Tender lymph nodes at the front of the neck"), _q("Swollen tonsils or pus on them"),
        _q("Age", [["3 to 14 years", 1], ["15 to 44 years", 0], ["45 years or older", -1]])],
     "bands": [[-1, "Low, about 1 to 10% strep"], [2, "Middle, about 11 to 35% strep. Consider a throat test"], [4, "High, about 50% strep. Consider a test or treatment"]], "max": 5},
    {"id": "curb65", "name": "CURB-65", "about": "Severity of pneumonia", "questions": [
        _q("New confusion"), _q("Urea above 7 mmol/L (BUN above 19 mg/dL)"), _q("Breathing rate 30 or more a minute"),
        _q("BP: systolic below 90, or diastolic 60 or lower"), _q("Age 65 or older")],
     "bands": [[0, "Low risk. Home treatment is often suitable"], [2, "Moderate risk. Consider hospital"], [3, "Severe. Hospital, consider intensive care"]], "max": 5},
    {"id": "chads", "name": "CHA₂DS₂-VASc", "about": "Stroke risk in atrial fibrillation", "questions": [
        _q("Heart failure"), _q("Hypertension"), _q("Age", [["Under 65", 0], ["65 to 74", 1], ["75 or older", 2]]), _q("Diabetes"),
        _q("Earlier stroke, TIA or clot", [["No", 0], ["Yes", 2]]), _q("Vascular disease (heart attack, leg arteries, aortic plaque)"), _q("Female")],
     "bands": [[0, "Low"], [1, "Low to moderate"], [2, "Raised. Consider a blood thinner"]], "max": 9},
    {"id": "mmrc", "name": "Breathlessness (mMRC)", "about": "How much breathlessness limits daily life", "questions": [
        _q("Which fits best?", [["Only with hard exercise", 0], ["When hurrying or walking up a slight hill", 1], ["Walks slower than others of the same age, or stops for breath", 2],
                                ["Stops for breath after about 100 metres", 3], ["Too breathless to leave the house", 4]])],
     "bands": [[0, "Grade 0 to 1, less limiting"], [2, "Grade 2 or more, limiting"]], "max": 4},
    {"id": "auditc", "name": "AUDIT-C", "about": "Alcohol use", "questions": [
        _q("How often do you have a drink containing alcohol?", [["Never", 0], ["Monthly or less", 1], ["2 to 4 times a month", 2], ["2 to 3 times a week", 3], ["4 or more times a week", 4]]),
        _q("How many drinks on a typical drinking day?", [["1 or 2, or none", 0], ["3 or 4", 1], ["5 or 6", 2], ["7 to 9", 3], ["10 or more", 4]]),
        _q("How often do you have 6 or more drinks on one occasion?", [["Never", 0], ["Less than monthly", 1], ["Monthly", 2], ["Weekly", 3], ["Daily or almost daily", 4]])],
     "bands": [[0, "Lower risk"], [3, "Raised for women (3 or more)"], [4, "Raised for men and women (4 or more)"]], "max": 12},
]


def score(id, picks):
    """`picks` holds the chosen option number for each question. Returns (name, result text, answers)."""
    a = next((x for x in ASSESSMENTS if x["id"] == id), None)
    if not a or len(picks) != len(a["questions"]) or not all(0 <= p < len(q["options"]) for p, q in zip(picks, a["questions"])):
        return None
    total = sum(q["options"][p][1] for p, q in zip(picks, a["questions"]))
    band = [text for at, text in a["bands"] if total >= at][-1]
    result = f"{total} of {a['max']}. {band}"
    alert = ""
    if id == "phq9" and picks[8] > 0:
        # Kept apart from the result, because the result can be printed and this is for the doctor only.
        alert = "Thoughts of self-harm reported. Ask about safety today."
    return a["name"], result, alert, [{"question": q["text"], "answer": q["options"][p][0]} for p, q in zip(picks, a["questions"])]
