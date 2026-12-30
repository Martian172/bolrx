"""Fixed Hindi for the lines doctors use most, so they never depend on AI. Anything else goes to ai.translate."""
import re


def _pairs(text):
    return {en.strip().lower(): hi.strip() for en, hi in (x.split("=") for x in text.replace("\n", "|").split("|") if "=" in x)}


HEADINGS = _pairs("""Medicine=दवा|Dose=खुराक|When=कब|For=कितने दिन|Notes=ध्यान दें|Advice=सलाह|Next visit=फिर कब|Allergies=एलर्जी|Known conditions=पुरानी बीमारियाँ|Takes=चल रही दवाएँ
Symptoms=लक्षण|Vitals=माप|Examination=शारीरिक जाँच|Diagnosis=बीमारी|Tests=जाँच|Refer to=इन्हें दिखाएँ
Morning - afternoon - night=सुबह - दोपहर - रात|Morning - afternoon - evening - night=सुबह - दोपहर - शाम - रात""")

HOW = _pairs("""After food=खाने के बाद|Before food=खाने से पहले|With food=खाने के साथ|Empty stomach=खाली पेट|On an empty stomach=खाली पेट|At bedtime=सोते समय|At night=रात को|In the morning=सुबह
After breakfast=नाश्ते के बाद|Before breakfast=नाश्ते से पहले|After dinner=रात के खाने के बाद|Once a day=दिन में एक बार|Once daily=दिन में एक बार|Twice a day=दिन में दो बार|Twice daily=दिन में दो बार
Three times a day=दिन में तीन बार|Thrice a day=दिन में तीन बार|Four times a day=दिन में चार बार|Once a week=हफ़्ते में एक बार|Twice a week=हफ़्ते में दो बार|Alternate days=एक दिन छोड़कर|Every alternate day=एक दिन छोड़कर
Only if needed=सिर्फ़ ज़रूरत होने पर|Only when needed=सिर्फ़ ज़रूरत होने पर|If needed=ज़रूरत होने पर|Continue=जारी रखें|Apply thin layer=पतली परत लगाएँ|Today=आज|Yesterday=कल""")

SYMPTOMS = _pairs("""Fever=बुखार|Cough=खाँसी|Dry cough=सूखी खाँसी|Cold=सर्दी|Sore throat=गले में दर्द|Headache=सिरदर्द|Body pain=बदन दर्द|Body ache=बदन दर्द|Generalized weakness=पूरे शरीर में कमज़ोरी|Weakness=कमज़ोरी|Fatigue=थकान
Breathlessness=साँस फूलना|Chest pain=सीने में दर्द|Abdominal pain=पेट दर्द|Stomach pain=पेट दर्द|Upper abdominal pain=पेट के ऊपरी हिस्से में दर्द|Vomiting=उल्टी|Nausea=जी मिचलाना|Loose stools=दस्त|Loose motions=दस्त|Diarrhoea=दस्त|Constipation=कब्ज़
Burning urination=पेशाब में जलन|Frequent urination=बार-बार पेशाब आना|Dizziness=चक्कर आना|Palpitations=दिल की धड़कन तेज़ लगना|Joint pain=जोड़ों में दर्द|Back pain=पीठ दर्द|Low back pain=कमर दर्द|Neck pain=गर्दन में दर्द
Knee pain=घुटने में दर्द|Shoulder pain=कंधे में दर्द|Itching=खुजली|Skin rash=त्वचा पर दाने|Swelling of legs=पैरों में सूजन|Runny nose=नाक बहना|Blocked nose=नाक बंद होना|Sneezing=छींक आना|Loss of appetite=भूख कम लगना
Weight loss=वज़न घटना|Weight gain=वज़न बढ़ना|Excessive thirst=बहुत प्यास लगना|Sleeplessness=नींद न आना|Anxiety=घबराहट|Low mood=मन उदास रहना|Ear pain=कान में दर्द|Reduced hearing=कम सुनाई देना|Ear discharge=कान बहना
Eye redness=आँख लाल होना|Blurred vision=धुँधला दिखना|Watering of eyes=आँखों से पानी आना|Heartburn=सीने में जलन|Bloating=पेट फूलना|Blood in stool=मल में खून|Chills=ठंड लगना|Night sweats=रात को पसीना आना|Hair fall=बाल झड़ना
Period pain=माहवारी में दर्द|Irregular periods=माहवारी अनियमित होना|White discharge=सफ़ेद पानी आना|Numbness=सुन्न होना|Tingling=झुनझुनी|Seizure=दौरा पड़ना|Fainting=बेहोश होना|Wheeze=साँस में सीटी की आवाज़|Hoarseness=आवाज़ बैठना
Toothache=दाँत दर्द|Nosebleed=नाक से खून आना|Coughing blood=खाँसी में खून आना|Snoring=खर्राटे|Muscle cramps=मांसपेशियों में ऐंठन|Mouth ulcers=मुँह के छाले|Difficulty swallowing=निगलने में दिक्कत""")

ILLNESSES = _pairs("""Common cold=सर्दी-ज़ुकाम|Acute upper respiratory infection=सर्दी-ज़ुकाम (नाक और गले का संक्रमण)|Acute pharyngitis=गले का संक्रमण|Acute tonsillitis=टॉन्सिल का संक्रमण|Acute sinusitis=साइनस का संक्रमण
Pneumonia=निमोनिया|Asthma=दमा|Influenza=फ्लू|COVID-19=कोविड-19|Viral fever=वायरल बुखार|Dengue fever=डेंगू बुखार|Malaria=मलेरिया|Typhoid fever=टाइफाइड बुखार|Chikungunya=चिकनगुनिया|Acute gastroenteritis=पेट का संक्रमण (उल्टी-दस्त)
Food poisoning=फूड पॉइज़निंग|Gastritis=गैस्ट्राइटिस (पेट की अंदरूनी सूजन)|Haemorrhoids=बवासीर|Gallstones=पित्त की पथरी|Fatty liver=फैटी लिवर|Urinary tract infection=पेशाब का संक्रमण|Kidney stone=गुर्दे की पथरी
Type 2 diabetes mellitus=टाइप 2 मधुमेह (शुगर)|Type 1 diabetes mellitus=टाइप 1 मधुमेह (शुगर)|Diabetes=मधुमेह (शुगर)|Obesity=मोटापा|Vitamin D deficiency=विटामिन D की कमी|Vitamin B12 deficiency=विटामिन B12 की कमी
Iron deficiency anaemia=आयरन की कमी से खून की कमी|Anaemia=खून की कमी|Hypertension=हाई ब्लड प्रेशर|Migraine=माइग्रेन|Epilepsy=मिर्गी|Acne=मुँहासे|Eczema=एक्ज़िमा|Scabies=खुजली की बीमारी (स्केबीज़)
Chickenpox=छोटी माता (चिकनपॉक्स)|Measles=खसरा|Mumps=गलसुआ|Cataract=मोतियाबिंद|Dental caries=दाँत में कीड़ा|Worm infestation=पेट में कीड़े|Dehydration=शरीर में पानी की कमी""")

TESTS = _pairs("""Complete blood count=सीबीसी (खून की जाँच)|CBC=सीबीसी (खून की जाँच)|Fasting blood sugar=खाली पेट शुगर की जाँच|Post-meal blood sugar=खाने के बाद शुगर की जाँच|Random blood sugar=शुगर की जाँच (किसी भी समय)
HbA1c=HbA1c (पिछले कुछ महीनों की शुगर)|Lipid profile=कोलेस्ट्रॉल की जाँच|Liver function test=लिवर की जाँच|Kidney function test=गुर्दे की जाँच|Serum creatinine=क्रिएटिनिन (गुर्दे की जाँच)
Thyroid profile (T3, T4, TSH)=थायरॉइड की जाँच (T3, T4, TSH)|TSH=TSH (थायरॉइड की जाँच)|Urine routine=पेशाब की जाँच|Urine culture=पेशाब की कल्चर जाँच|Stool routine=मल की जाँच|Dengue NS1 and antibodies=डेंगू की जाँच (NS1 और एंटीबॉडी)
Malaria parasite smear=मलेरिया की जाँच|Typhoid blood culture=टाइफाइड की खून की कल्चर जाँच|Vitamin D=विटामिन D की जाँच|Vitamin B12=विटामिन B12 की जाँच|Serum uric acid=यूरिक एसिड की जाँच|Chest X-ray=छाती का एक्स-रे
ECG=ईसीजी (दिल की जाँच)|2D Echo=2D इको (दिल की जाँच)|Ultrasound abdomen=पेट का अल्ट्रासाउंड|X-ray knee=घुटने का एक्स-रे|X-ray lumbar spine=कमर का एक्स-रे|MRI brain=दिमाग का एमआरआई|MRI lumbar spine=कमर का एमआरआई
CT brain=दिमाग का सीटी स्कैन|Pregnancy test=गर्भ की जाँच|HIV test=एचआईवी की जाँच""")

ADVICE = _pairs("""Drink plenty of fluids=पानी और तरल चीज़ें खूब पिएँ|Drink plenty of water=खूब पानी पिएँ|Rest well=अच्छे से आराम करें|Warm salt water gargles=गुनगुने नमक के पानी से गरारे करें|Steam inhalation=भाप लें
Avoid oily and spicy food=तला हुआ और मसालेदार खाना न खाएँ|Eat small, frequent meals=थोड़ा-थोड़ा और बार-बार खाएँ|Reduce salt=नमक कम करें|Avoid sugar and sweets=चीनी और मिठाई न खाएँ|Walk 30 minutes daily=रोज़ 30 मिनट टहलें
Do not skip medicines=दवा लेना न भूलें|Finish the full course of antibiotics=एंटीबायोटिक का पूरा कोर्स लें|Stop smoking=बीड़ी-सिगरेट पीना छोड़ दें|Avoid alcohol=शराब न पिएँ|Check blood pressure at home=घर पर ब्लड प्रेशर जाँचें
Check blood sugar at home=घर पर शुगर जाँचें|Avoid painkillers without advice=बिना सलाह के दर्द की दवा न लें|Do not lie down for 2 hours after meals=खाने के बाद 2 घंटे तक न लेटें|Keep the area clean and dry=उस जगह को साफ़ और सूखा रखें
Wash hands often=बार-बार हाथ धोएँ|Come back at once if you feel worse=तबीयत बिगड़े तो तुरंत वापस आएँ""")

ALLERGIES = _pairs("Penicillin=पेनिसिलिन|Dust=धूल|Milk=दूध|Egg=अंडा|Eggs=अंडे|Peanuts=मूँगफली|Peanut=मूँगफली")
STATE = _pairs("mild=हल्का|moderate=मध्यम|severe=तेज़|confirmed=पक्का|suspected=शक है")
KNOWN = {**HEADINGS, **HOW, **SYMPTOMS, **ILLNESSES, **TESTS, **ADVICE, **ALLERGIES}

UNITS = {"hour": ("घंटा", "घंटे"), "day": ("दिन", "दिन"), "week": ("हफ़्ता", "हफ़्ते"), "month": ("महीना", "महीने"), "year": ("साल", "साल")}
FORMS = {"tablet": ("गोली", "गोलियाँ"), "capsule": ("कैप्सूल", "कैप्सूल"), "puff": ("पफ", "पफ"), "drop": ("बूँद", "बूँदें"), "sachet": ("पाउच", "पाउच"), "ml": ("ml", "ml")}


def _length(text, before=False):
    """"3 days" in Hindi. `before` is the form used before another word, as in "for 1 month"."""
    m = re.fullmatch(r"(\d+) (hour|day|week|month|year)s?", text)
    return m and f"{m[1]} {UNITS[m[2]][before or int(m[1]) != 1]}"


def _detail(text):
    """One thing from the brackets after a name: since when, how bad, how sure."""
    if text.startswith("since "):
        rest = text[6:]
        return "आज से" if rest == "today" else (t := _length(rest, True)) and t + " से"
    return STATE.get(text) or _length(text)


def line(text):
    """The Hindi for a whole line, or None if any part of it is not known here."""
    s = re.sub(r"\s+", " ", text).strip().rstrip(".").lower()
    if s in KNOWN:
        return KNOWN[s]
    if t := _length(s):
        return t
    if m := re.fullmatch(r"(½|\d+) ?(tablet|capsule|puff|drop|sachet|ml)s?", s):
        return f"{m[1]} {FORMS[m[2]][m[1] not in ('½', '1')]}"
    if m := re.fullmatch(r"every (\d+ hours?)", s):
        return f"हर {_length(m[1], True)} में"
    if s.startswith("no ") and s[3:] in SYMPTOMS:
        return f"{SYMPTOMS[s[3:]]}: नहीं"
    if (m := re.fullmatch(r"([^()]+) \(([^()]+)\)", s)) and m[1] in KNOWN:
        parts = [_detail(x) for x in m[2].split(", ")]
        return f"{KNOWN[m[1]]} ({', '.join(parts)})" if all(parts) else None
    return None


# A number written as a word must still be there in Hindi: "twice a day" can never become "तीन बार".
_WORDS = [(r"once", "एक|इक"), (r"twice|two", "दो"), (r"thrice|three", "तीन"), (r"four", "चार"), (r"five", "पाँच|पांच"), (r"six", "छह|छः|छ:"), (r"seven", "सात"), (r"eight", "आठ"), (r"nine", "नौ"), (r"ten", "दस"), (r"half", "आध")]


def same_amounts(english, hindi):
    low = english.lower().replace("at once", "")
    return all(re.search(want, hindi) for word, want in _WORDS if re.search(rf"\b({word})\b", low))
