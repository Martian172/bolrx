# BolRx user guide

Talk to your patient. BolRx writes the prescription.

BolRx runs a whole clinic day on your own computer: the queue, the prescription pad, a scribe that listens and fills the pad, reports, payments, a ward list and simple analytics. The name is "bol" (speak) and Rx (prescription).

## Start

1. **Windows:** double-click `start.bat`. **Mac or Linux:** run `sh start.sh`. You need Python 3.10 or newer. The first start takes a little longer because it installs what it needs.
2. Your browser opens at http://localhost:4800. Keep the black window open while you work.

## For whoever provides BolRx to doctors

Doctors never see which AI is used, or that keys exist. All of that is here:

- **Keys** go in the `.env` file in this folder: `GEMINI_API_KEY` (https://aistudio.google.com/api-keys) and `GROQ_API_KEY` (https://console.groq.com/keys). No restart is needed.
- **Check:** double-click `check-ai.bat`. It shows if both are connected, how much was used today and the latest trouble. It never shows a key.
- **Trouble** is written to `problems.log` in the data folder. The doctor only reads "The AI is very busy" or "contact BolRx support".
- **The `.env` file is on the same computer as the app.** Anyone who can open files on that computer can read the keys. Do not hand this folder with your keys to a clinic you do not trust with them. To offer BolRx as a service, run it on your own server, with sign-ins for each clinic: see [DEPLOY.md](../DEPLOY.md).

## Before it is used with real patients

- **Free plans are for trying it out.** On 30 December 2026 Gemini's best model allowed 20 requests a day for free. After that BolRx uses a faster, weaker model, then Groq. Google also says it may use what is sent on its free plan to improve its products. For real patients, turn on billing for the Gemini key and check the privacy rules that apply to you.
- **Consent.** Tell the patient you are recording, and that outside AI services write the note. Get their agreement. BolRx asks once for each patient, with words to read out in English and Hindi, and notes the time. Those words ask only about recording, so tell patients about the AI services yourself, for example on a notice in the clinic.
- **Check every prescription.** AI can mishear a medicine or a dose. Two different models listen to each visit. Lines where they disagree on a number or a length of time are marked in yellow. So are lines where the days, the dose or how often is not what was heard. Both models can still make the same mistake. Press the quote mark on a line to see the words that were said.
- **Safety warnings are a help, not a guarantee.** BolRx checks common allergies, interactions and age limits, and knows about 300 common Indian brand names. It does not check whether a dose is right for a child's weight. The list was written for this app and has not been checked against an official drug database. When it does not know a medicine, it says "Not checked".
- **Lock it.** Set a passcode in **Settings**, **Privacy and lock**. The passcode does not encrypt the files, so use a computer with disk encryption.

## Made for India

- **UPI.** Add the clinic's UPI ID in **Settings**. The payment box then shows a QR code for the exact fee. BolRx cannot see if the money arrived.
- **Generic names** in capitals under each brand name on the prescription, for the brands BolRx knows. Turn it off under **Prescription print**.
- **Tuberculosis.** When it is a diagnosis, BolRx reminds the doctor to register the patient on Ni-kshay.
- **Receipts** with a number and the amount in words, in lakh and crore.

## A visit

1. **Queue:** check in the patient, then press **Start visit**. The red microphone beside it starts recording at once.
2. **Talk as usual.** Press **Start recording**, then **Stop and write**.
3. **Copy to Rx pad.** Fix anything marked in yellow. You can also type in the bar at the top: "fever 3 days, Dolo 650 twice a day for 3 days".
4. **Finish.** Check the preview, then print it, save it as a PDF or open it in WhatsApp.

## What is where

| Page | What it does |
| --- | --- |
| Queue | Tokens, check-in, bookings, week view, vitals, fees, follow-ups due with a WhatsApp reminder in English or Hindi |
| A visit | Overview, Rx pad, drawing, diet plan, reports, scores, past visits, Ask |
| Scribe | All recordings and notes, with or without a patient, and audio files |
| Patients | Every visit, report, score and recording for each person |
| Payments | Fees collected and due, a UPI QR code for the exact fee, receipts, a list for Excel |
| Analytics | Visits, money, waiting time, common diagnoses and medicines |
| Ward | Admitted patients, daily notes, discharge summary |
| Formats | Note formats, your own formats, saved prescription sets |
| Settings | Letterhead, doctors, services, print look, privacy, backup |

What it does not do: send WhatsApp messages by itself (it opens the message for you to send), move money, run video calls, or share data between computers when it runs on one doctor's own computer (the online version does). The ABHA number is only stored: BolRx is not connected to ABDM.

## Using it beside another website

The `extension` folder is a Chrome extension that opens the scribe in a small window next to your own record system.

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Press **Load unpacked** and choose the `extension` folder.
3. Open your record system and click the BolRx icon.
4. Click inside a text box there, then press **Put in the page** on the note.

For the online version, run `python -m app.extension https://your-address` and use the `extension-online` folder it makes.

BolRx must be running. The extension only reaches the page where you clicked its icon, and it never types into password boxes.

## Forgot the passcode?

In `.env`, change `RESET_PASSCODE=no` to `yes`, close BolRx and start it once. Then change it back to `no`.

## Backup

**Settings**, **Data and backup**, **Download a backup** gives one zip file with every patient, prescription, note and report. Sound recordings are not included. The file is not encrypted, so keep it somewhere safe.

To restore: close BolRx, put the backup zip in the data folder without unzipping it, and start BolRx again. What was there before is moved to a folder named `before-restore-` with the date, never deleted.

The data folder is `%LOCALAPPDATA%\BolRx\data` on Windows and `~/.bolrx/data` elsewhere.

## Which AI does what

| Job | First choice | If that is unavailable |
| --- | --- | --- |
| Speech to text | Gemini `gemini-transcribe-1` | Groq `whisper-large-v3` |
| Second listening | Groq `whisper-large-v3-turbo` | Skipped |
| Writing, Best | Gemini `gemini-helium` | Gemini `gemini-3.5-flash-lite`, then Groq |
| Writing, Fast | Groq `openai/gpt-oss-120b` | Gemini |
| Reading reports and photos | Gemini | None, so this needs the Gemini key |

**Language of the prescription.** New visits print in English + Hindi. To change one visit, use **Patient's language** at the bottom of the pad. Check the Hindi in the preview before you print. A line that could not be translated safely stays in English. WhatsApp messages follow the same choice. If the clinic's notes are written in another language, new visits print in that language.

**Printing on your own pad.** BolRx's design is used until you change it. Each doctor can choose their own pad:

1. Open **Settings**, then **My prescription pad**, and press **Add a picture of my pad**. Use a scan, or a straight photo in good light, of one empty page (JPG or PNG).
2. BolRx finds the empty part of the page. The dashed line in the preview shows where the prescription will go. Change the four numbers if it is not right.
3. Choose the paper size, and what is in the printer: **Plain white** prints your pad and the prescription together, **My printed pad** prints only the prescription.
4. Press **Print a test page**, and keep the scale at 100% in the print window.

It is used for prescriptions, diet plans and notes. Receipts keep BolRx's design. Press **BolRx design** to go back.

With only a Groq key, one recording can be about 13 minutes long in English and about 5 minutes in Hindi. With Gemini there is no such limit in practice for a normal visit. If Gemini is slow or busy, BolRx moves on to the next model by itself.

To try things without talking, `samples/` has a made-up recording (`visit.wav`) and a made-up lab report (`lab-report.png`).

All of these have a free plan. Free plans have daily limits, and Google and Groq change them from time to time. When a limit is reached the recording is kept, and you can press **Try again** later. Showing words while you talk uses extra requests. You can turn that off in **Settings**, **Scribe**.

## For developers

FastAPI and SQLite in `app/`, plain JavaScript in `web/` with no build step.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r tests\requirements.txt
.venv\Scripts\python -m pytest
```

`BOLRX_ONLINE=1` turns on the online version: `app/accounts.py` (people and passwords), `app/online.py` (sign-in, staff, who may do what), `app/here.py` (which clinic a request belongs to), `app/admin.py` (provider commands). Doctors of one clinic are kept apart by `db.mine()` in every list and `common.apart()` before every address with an id in it; `tests/test_doctors.py` tries them all. Each clinic has its own database under `data/clinics`. Run one server process only.

The tests use a stand-in AI (`tests/fake_ai.py`), so they need no keys and send nothing out. Settings through the environment: `BOLRX_PORT`, `BOLRX_DATA`, `BOLRX_ENV`, and the model names at the top of `app/ai.py`.
