<div align="center">

<img src="web/icon.svg" width="84" alt="BolRx logo">

# BolRx

**Talk to your patient. BolRx writes the prescription.**

An AI medical scribe and clinic app for doctors and small clinics in India.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

[Live app](https://bolrxclinic.duckdns.org) · [User guide](docs/USER_GUIDE.md) · [Deployment](DEPLOY.md)

</div>

![A visit: the prescription pad with the scribe beside it](docs/images/visit.png)

"Bol" means *speak* in Hindi, and Rx is the sign for a prescription. The doctor talks to the patient as usual. BolRx listens, drafts the prescription, and the doctor checks it before it is printed or shared.

> New clinics on the live app need a sign-up code. Please use made-up patients only.

## Features

| | |
| --- | --- |
| **AI scribe** | Records the visit, writes the note and fills the prescription pad |
| **Prescription pad** | Speak, or type one line such as `fever 3 days, Dolo 650 twice a day for 3 days` |
| **Safety help** | Warns about common allergies, interactions and age limits, and marks unclear numbers |
| **Queue** | Tokens, check-in, bookings, vitals and follow-ups |
| **Payments** | UPI QR code for the exact fee, and receipts with the amount in words |
| **Ward** | Admissions, daily notes and discharge summaries |
| **Reports** | Reads a photo of a lab report into results |
| **Analytics** | Visits, income, waiting time, common diagnoses and medicines |
| **Clinic accounts** | Owner, doctor and reception roles, invitations and optional sign-in codes |

**Made for India:** UPI, generic names under brand names, Ni-kshay reminder for tuberculosis, WhatsApp follow-up messages in English or Hindi, and consent words in both languages.

**Prescriptions in English and Hindi:** each English line has its Hindi just below it, so the chemist and the patient can both read it. Medicine names stay in English. Common lines use fixed Hindi. AI translates the rest, and a line whose numbers do not match is printed in English only.

**Your own prescription pad:** a doctor can add a picture of their pad, and prescriptions print on it. BolRx finds the empty part of the page and keeps the text inside it, on every page. It works on plain paper and on pads that are already printed. BolRx's own design stays the default.

## Screenshots

> **Everything in these pictures is made up:** the patients, doctors, clinics, phone numbers and prescriptions. The prescription is a sample only. It is not valid and must not be used to get or take any medicine.

| Queue | Analytics |
| --- | --- |
| ![Queue](docs/images/queue.png) | ![Analytics](docs/images/analytics.png) |

<div align="center">
<img src="docs/images/prescription.png" width="560" alt="A printed prescription with Hindi below each English line, marked as a sample with made-up data">

<img src="docs/images/own-pad.png" width="760" alt="Settings for printing on the doctor's own pad, with a made-up sample pad">
<br><em>Sample only. Not a real prescription.</em>

<img src="docs/images/phone.png" width="280" alt="The queue on a narrow screen">
<br><em>The layout adjusts to phones and tablets.</em>
</div>

All patients shown are made up.

## How it works

```mermaid
flowchart LR
    A[Doctor and patient talk] --> B[Speech to text]
    A --> C[Second model listens]
    B --> D[AI drafts the note]
    D --> E[Compare with what was said]
    C --> E
    E --> F[Unclear numbers marked in yellow]
    F --> G[Doctor checks and finishes]
    G --> H[Print, PDF or WhatsApp]
```

| Job | First choice | Backup |
| --- | --- | --- |
| Speech to text | Gemini | Groq Whisper |
| Second listening | Groq Whisper | Skipped |
| Writing | Gemini | Groq |
| Reading reports | Gemini | None |

If a service is slow or busy, BolRx tries the next one. The recording is kept, so the doctor can try again.

## Design decisions

- **The doctor decides.** AI only drafts. Each line can show the words it came from.
- **Two models listen.** One model can mishear a dose, so differences in numbers are shown to the doctor.
- **One database per clinic.** Clinics never share a database file. Doctors in a clinic see only their own patients unless one is shared.
- **Keys stay on the server.** They are never sent to the browser.
- **Small and simple.** SQLite and plain JavaScript with no build step, so one small server is enough to start.

## Run it on your computer

You need Python 3.10 or newer.

```bash
git clone https://github.com/Martian172/bolrx.git
cd bolrx
cp .env.example .env
```

Put your [Gemini](https://aistudio.google.com/api-keys) and [Groq](https://console.groq.com/keys) keys in `.env`. Then:

- **Windows:** double-click `start.bat`
- **Mac or Linux:** `sh start.sh`

BolRx opens at http://localhost:4800. To try it without talking, use the made-up recording and lab report in [`samples/`](samples).

To put it online for several clinics, with Docker and automatic https, see [DEPLOY.md](DEPLOY.md).

## Tests

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r tests/requirements.txt
.venv/bin/python -m pytest
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`. The 111 tests use a stand-in AI, so they need no keys and send nothing out.

## Project layout

```
app/         FastAPI server: scribe, prescription pad, clinic, accounts
web/         The pages, in plain JavaScript and CSS
extension/   Chrome extension to use the scribe beside another website
tests/       Automatic tests and the stand-in AI
samples/     A made-up recording and lab report
docs/        User guide and screenshots
```

## Limits

- Medicine warnings are a help, not a complete safety check. The list has not been checked against an official drug database.
- Audio and text are processed by Google Gemini and Groq. Use made-up patients on free AI plans.
- The focus is Hindi and English. Other languages have not been tested.
- There has been no outside security review yet.

**Next:** email verification, ABDM (ABHA) connection and automatic WhatsApp messages.

## Author

**Ansh Singh** · [@Martian172](https://github.com/Martian172)
