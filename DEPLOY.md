# Putting BolRx online

One server runs BolRx for all your clinics. Each clinic has its own sign-ins and its own separate records. Your AI keys stay on the server.

## Free start, for a client's test

AWS gives new customers $100 of credit, and up to $200. No payment is taken on its free plan. It lasts 6 months, or until the credit is used. The server below costs $12 of credit a month. This only works if you never had an AWS account. Checked on 30 December 2026: https://aws.amazon.com/free

**Before the free time ends, change the AWS account to its paid plan.** If you do not, AWS closes it and later deletes the records. The same server then goes on, for about $12 a month.

1. **Make the account** at https://aws.amazon.com: **Create account**, then **Sign up for AWS** (the new kind, not "advanced"). Give an Indian address; AWS then uses Mumbai. Your name must match your PAN card, voter ID or driving licence exactly, because AWS checks it. Stay on the **Free Plan**.
2. **Make the server.** Open **Lightsail**, press **Create instance**, and choose **Mumbai**, **Linux**, **OS only**, **Ubuntu 24.04** and the plan with **2 GB memory**.
3. **Fix its address.** In the server's **Networking** tab, attach a **static IP**. Under the IPv4 firewall, add **HTTPS (443)**. HTTP (80) is already there; keep it.
4. **Turn on automatic snapshots** in the **Snapshots** tab. This is your backup if the server is lost.
5. **Download the key.** On Lightsail's account page, under **SSH keys**, download the default key for Mumbai. Put it in this folder and name it `server.pem`. Never send it to anyone.
6. **On your computer**, double-click `pack-for-server.bat`. It makes `bolrx-server.tar.gz` without your keys. Then open PowerShell in this folder and copy it over, with your static IP in place of `1.2.3.4`:

   ```
   scp -i server.pem bolrx-server.tar.gz ubuntu@1.2.3.4:
   ```

7. **On the server** (press **Connect using SSH** in Lightsail), type:

   ```
   mkdir -p bolrx && tar -xzf bolrx-server.tar.gz -C bolrx && cd bolrx && sudo bash setup.sh
   ```

   It asks for your two AI keys and an address. Press Enter at the address to use a free one made from the static IP, such as `1-2-3-4.sslip.io`. At the end it shows the link and the **sign-up code**.
8. **Check the AI:** `sudo docker compose exec app python -m app.check`

If the free address does not get its https certificate, make a free name at https://www.duckdns.org, point it to the static IP, and run `sudo bash setup.sh` again. For selling, buy your own address (a domain), add an **A record** to the static IP, and run it again.

**The AI has its own limits.** On Gemini's free plan the best model allows about 20 requests a day, and one visit uses about 5. After that BolRx uses weaker models. Google may also use what is sent on its free plan. So turn on billing for the Gemini key before the client's test, and use made-up patients until you have.

## Any other server

You need Ubuntu, 2 GB memory, a 40 GB disk, ports 80 and 443 open, and an address that points to the server. Choose a data centre in India. Then do steps 6 to 8. Browsers only allow the microphone on a secure (https) address.

To change keys, the address or the sign-up code later, edit `.env` in the folder on the server and run `sudo docker compose up -d`, or run `sudo bash setup.sh` again.

## Add a clinic

Every note costs you money, so nobody can join without you. There are two ways:

**1. The doctor does it.** Send them the address and the sign-up code. They press **Create your clinic** on the sign-in page. These clinics start with 300 AI requests a day. Change `BOLRX_SIGNUP_CODE` in `.env` when too many people know the code, or empty it to close sign-up.

**2. You do it.** This starts with 1500 requests a day:

```
docker compose exec app python -m app.admin add "Sunrise Clinic" owner@example.com "Dr Asha Rao"
```

It prints a link. Send it to the doctor. They choose a password, fill in the clinic's details and start. They invite their own doctors and reception under **Settings**, **Staff**. On the AWS server, put `sudo` before every `docker` command.

| To do this | Put this after `python -m app.admin` |
| --- | --- |
| See clinics, people and AI use today | `list` |
| Help someone who forgot the password or lost the phone with the sign-in codes. Make sure it is really them first | `link owner@example.com` |
| Stop a clinic, or open it again | `pause "Sunrise Clinic"`, `resume "Sunrise Clinic"` |
| Change the daily AI limit | `limit "Sunrise Clinic" 800` |

One visit uses about 5, and more when words are shown while talking.

## Who can see what

- **Clinics** never see each other. Each has its own database file.
- **Doctors in one clinic** see only their own patients, notes, reports, admissions and income. When two doctors treat the same person, each has their own file. Only the name, contact details and **allergies** are common, because allergies keep the patient safe.
- **Sharing.** A doctor can share one patient with a colleague, who can then read but not change. When a doctor has left, the owner can give their patients to a colleague. Both are in the activity list.
- **Owners** see the queue, payments and visit counts of every doctor, but read prescriptions only of their own patients. **One exception: the backup file an owner downloads holds the records of every doctor.** The download is in the activity list.
- **You**, who run the server, can open everything. Say so in your agreement with each clinic.

## Move a clinic from their computer to online

They download a backup from **Settings**, **Data and backup**. Copy the file to the server, then:

```
docker compose cp bolrx-backup.zip app:/tmp/backup.zip
docker compose exec app python -m app.admin import "Sunrise Clinic" /tmp/backup.zip
docker compose exec -u root app rm /tmp/backup.zip
```

Each patient goes to the doctors who saw them. Patients nobody has seen yet go to the first doctor.

## Look after it

- **Backups.** BolRx makes a copy of each clinic every day and keeps 7. They are on the same server, so if the server is lost they are lost too. Turn on your hosting company's daily disk snapshots, or copy the folder somewhere else every day. Recordings are not in the daily copies.
- **Update.** Copy the new files over the old ones, then run `docker compose up -d --build`. Records are not touched. It is closed for a few seconds, and recordings in progress carry on by themselves.
- **Is it up?** Let a free uptime service open `https://clinic.example.com/healthz` every few minutes.
- **What went wrong?** `docker compose exec app python -m app.check` shows the latest trouble. `docker compose logs app` shows the rest.
- **Keep the server itself updated**, and sign in to it with an SSH key, not a password.
- **Never run** `docker compose down -v`. The `-v` deletes every record.

## Render, Railway and similar

They can run the `Dockerfile` directly, and they add https. You need a paid plan with a **disk attached at `/data`**; without it every record is lost at each restart. Set `GEMINI_API_KEY` and `GROQ_API_KEY` in their dashboard, and `BOLRX_HOST` if you use your own address. Use one instance only. Do not use Vercel or Netlify: they cannot keep the records.

## Before the first real patient

- You now hold other people's medical records. Ask a lawyer about India's data protection law (the DPDP Act), a written agreement with each clinic, and what to do if data leaks.
- Each clinic must tell patients that visits are recorded and that outside AI services write the note.
- The disk is not encrypted by BolRx. Turn on disk encryption at your hosting company.
- Ask every doctor to turn on **Sign-in codes** under **Settings**, **My account**. Without them, a stolen password is enough to get in.
- Have someone else test the security before many clinics use it.
