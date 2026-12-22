# Harikson: test checklist

Everything below is built and deployed to https://harikson.neuravolt.in (server and website): landing page at `/`, customer app at `/app`, super admin at `/admin`.
The firmware is in the repo; flash it once (step 0). Tick each line as you go.

## Before testing (one time, on the VPS)

Add to `/etc/harikson.env`, then run `pm2 restart harikson`:

| Line | Needed for |
|---|---|
| `HARIKSON_ADMIN_EMAILS=you@example.com` | the admin panel at `/admin` (register this email at `/app` first, then add the line) |
| `GEMINI_API_KEY=...` (new key, the old one must be rotated) | AI answers (default provider) |
| `ANTHROPIC_API_KEY=...` / `OPENAI_API_KEY=...` | optional: other AI providers, OpenAI speech |
| `DEEPGRAM_API_KEY=...` | optional: faster paid listening |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` | "Forgot password" emails |

After this release everyone has to sign in once more (logins now end when a password changes).

## 0. Flash the firmware

- [ ] Arduino IDE, settings from `firmware/README.md` (ESP SR 16M, OPI PSRAM, Erase All Flash: Disabled)
- [ ] Compiles. (Not compiled on my side: macOS blocks access to `Documents/Arduino/libraries`.)
- [ ] Serial shows `[ID] PR-...` and connects

## 1. Wi-Fi setup without an app

- [ ] New robot / after BOOT 8 s reset: a Wi-Fi network `Harikson-XXXX` appears
- [ ] Join it from an Android phone: the setup page opens by itself; pick the Wi-Fi and enter the password; the robot restarts and connects
- [ ] Same on an iPhone
- [ ] Wrong password: after about 20 s the setup network comes back
- [ ] BOOT held 3–8 s: setup page opens again (to change Wi-Fi)

## 2. Factory, pairing and QR (admin panel)

- [ ] Admin → Factory: paste the robot ID → secret shown once + QR sticker download
- [ ] Serial: `F<secret>` → robot registers
- [ ] Robot speaks a pair code; scanning the QR opens the portal with the robot ID filled in; enter the code → paired

## 3. Voice commands (AI tools)

Say each after the wake word:

- [ ] "Set volume to 40" → volume changes. "What is 50 percent of 200?" → answers 100, volume unchanged
- [ ] "Make it louder" / "Mute the volume"
- [ ] "Set a timer for 2 minutes" → rings after 2 minutes, also with Wi-Fi off
- [ ] "Wake me up at 6:30 every day" → shows in the app's alarms
- [ ] "Remind me to take medicine at 9 pm"
- [ ] "What alarms do I have?" / "Cancel the 6:30 alarm" / "Cancel all alarms"
- [ ] "Add milk to my shopping list" / "Add call the plumber to my to-do list"
- [ ] "Turn on the bedroom light" (a smart device from the app)
- [ ] "Wave your hand" / "Raise your hand"
- [ ] "What's the weather in Mumbai?" / "What's the weather?" (home city)
- [ ] "Play Kesariya" / "Play a song" → asks which one

## 4. Hindi

- [ ] Personalize → Voice & Language → Swara or Madhur (Hindi) → Save
- [ ] Speak in Hindi: the robot understands and replies in Hindi
- [ ] "अरिजीत सिंह का गाना बजाओ" / "Arijit Singh ka gaana bajao" → plays
- [ ] Switch back to an English voice → replies in English again

## 5. Memory

- [ ] "Remember that my mother's birthday is 5 March" → "Okay, I will remember that"
- [ ] "When is my mother's birthday?" → 5 March
- [ ] Personalize → Memory shows it; add one from the app; ask the robot about it
- [ ] "Forget my mother's birthday" → gone from the app

## 6. Circles, messages and memory (needs two accounts)

- [ ] Account A: Circle tab → Create "College Gang" (graduation, college, batch, year) → Share link
- [ ] Account B opens the link → code is filled in → Join
- [ ] A's robot: "Send a message to College Gang: reunion on Sunday" → B's robot speaks it
- [ ] B's robot off, send again, turn it on → it speaks the message after connecting
- [ ] Two robots in one account: "Send a message to Kitchen Robot: come down"
- [ ] B ticks Mute → messages wait in the inbox; "Harikson, play my messages" reads them
- [ ] Personalize → Quiet Hours covering now → messages wait; Off → they are spoken
- [ ] A makes B admin, A leaves → B is the owner now; Block → messages refused
- [ ] Robot: "My sister's name is Priya" → it asks "Should I remember that?" → "yes" → appears in Memory
- [ ] After an hour of chatting, Memory shows 💡 suggestions → Keep / No; Edit a memory
- [ ] "What did I say about my exams?" → it finds the old conversation
- [ ] Devices → History shows made / registered / paired; Unpair → robot asks to be paired again

## 7. Mic mute and offline

- [ ] Short BOOT press → falling tone; the wake word only gives a low beep; the app shows Muted
- [ ] Short press again → rising tone, works again
- [ ] App → Mute Mic → robot mutes; robot restart → still muted
- [ ] "Turn off your microphone" → mutes; turn it back on from the app
- [ ] Unplug the router, say the wake word → "Sorry, I am offline right now..."
- [ ] An alarm is ringing → short press stops the alarm (does not mute)

## 8. Account (portal)

- [ ] Register with a 4-character password → refused (8+)
- [ ] Change password → other browsers/phones are signed out
- [ ] Sign out → Forgot password? → email arrives (needs SMTP) → link → new password → sign in
- [ ] Reset link used twice → second time refused
- [ ] Download My Data → JSON file with your data, no passwords
- [ ] Delete Account (test account only) → signed out; robot asks to be paired again

## 9. Super admin (`/admin`, your email in HARIKSON_ADMIN_EMAILS)

- [ ] Overview numbers and per-day voice turns
- [ ] Robots list: block a test robot → it goes offline and cannot reconnect; unblock → works
- [ ] Users list
- [ ] AI Provider: switch Gemini / Claude / OpenAI → robot still answers; Latency Check shows times
- [ ] Speech: switch listening to Deepgram or OpenAI (key needed) → robot still hears; break the key → falls back to free Google
- [ ] Firmware (OTA): Arduino Sketch → Export Compiled Binary → upload the app `.bin` with a higher `FW_VERSION` → idle robot updates and stays on the new version
- [ ] A non-admin account cannot sign in at `/admin`; the app at `/app` has no admin screens
- [ ] The admin login ends after 2 hours, or when the browser tab is closed

## 10. Lost robot

- [ ] Devices → mark lost → robot disconnects; BOOT 8 s reset does not let anyone pair it; mark found → works

## 11. Payments (Cashfree test keys first)

- [ ] Keys in /etc/harikson.env (see DEPLOY_HARIKSON.md), domain whitelisted in Cashfree
- [ ] Plan & Billing tab shows plans and "test mode"
- [ ] Enter mobile + state → Pay with Cashfree → pay with Cashfree's test UPI/card → back on the site: "Payment received", plan active until a date
- [ ] Cancel on the Cashfree page → "Payment not completed yet", plan unchanged
- [ ] Invoice opens: number HK/2026-27/00001, CGST+SGST for your own state, IGST for another
- [ ] Admin → Billing: revenue numbers; change a price → Plan & Billing shows it
- [ ] Admin → Give 7 free days to an account → it shows active
- [ ] Admin → Refund a test payment → status refunded, days removed, refund visible in Cashfree
- [ ] Cashfree dashboard → Webhooks: test delivery to /v1/cashfree/webhook returns 200

## 12. Memory Vault and Convocation (two accounts in one circle)

- [ ] Circle → 📸 Memory Vault → add a photo with caption and date → the other account sees it under that month
- [ ] Add a video (under 50 MB) and record a voice note in the browser → both play
- [ ] Write a note → shows as text; comment and react ❤️ from the other account
- [ ] Time capsule: pick a date next week → the other account sees only "opens on …", no content
- [ ] Archive hides an item; "Show archived" brings it back
- [ ] Delete → it moves to Recently deleted → Restore works
- [ ] 🔊 On robot: a voice note plays on the robot; a photo/note is read out
- [ ] Download all → zip with the files and memories.csv
- [ ] Leave the circle → what you shared stays for the others
- [ ] Message to the future (a few minutes ahead) → delivered to everyone at that time; Cancel works
- [ ] Add a birthday for today → at 9 am every member's robot announces it
- [ ] Poll: create, vote, change vote, results in %; others get a "New poll" message
- [ ] Robot: "Tell our college story" → short story from captions; "Play a memory from College Gang"

## 13. Light theme

- [ ] Sidebar (or Personalize → Account on a phone) → Theme: Light / Dark / Auto; Auto follows the phone

## 14. Voice messages, receptionist, family (two accounts in one circle)

- [ ] Circle → Messages → pick a person → 🎙 Send my voice → their robot plays your real voice
- [ ] Robot: "Send a voice message to Sunita" → speak, with pauses → pause, say "send" → she gets one recording
- [ ] Same again, but say "cancel" → nothing is sent
- [ ] A few seconds later the inbox shows transcript, short summary, and Urgent when it is
- [ ] "Any new messages?" → short briefing; "Play my messages" → urgent first
- [ ] "I am going out, back at 6" → sender hears "… is away: back at 6"; robot stays silent
- [ ] "I am back" → briefing of what came in
- [ ] Inbox → Remind me → the robot reminds you in 1 hour
- [ ] Personalize → Family → add yourself as Owner, then an Adult and a Child, each with a PIN
- [ ] "I am Priya" → PIN → "Remember that …" → "Lock my profile" → the robot no longer knows it
- [ ] Priya's memory is not in the account's Memory card; Family → Priya → PIN → Open shows it
- [ ] Five wrong PINs → ten minute wait
- [ ] Child: "Send a message to Sunita" → "ask a parent" until you tick May message; quiet time works
- [ ] Without a PIN: "Any new messages?" → "Only the owner can do that"

## 15. Help, notifications, admin desk

- [ ] Personalize → Notifications on This Phone → Turn on → a test notification arrives (iPhone: Add to Home Screen first)
- [ ] A friend sends you a message with the app closed → notification; tapping it opens Circle
- [ ] Sign out → no more notifications on that phone
- [ ] Help → ask a question → Admin → Support → reply → the answer and a notification arrive
- [ ] Help → Return or repair → Admin moves it: approved → received → replaced (old robot blocked, warranty moves)
- [ ] Report a message → Admin → Support → Suspend → that person cannot message or post, their own robot still works → they appeal → lift it
- [ ] Vault → Copy link → a member opens that memory; someone outside the circle cannot
- [ ] Admin → Robots → Diagnostics is refused until the owner taps Help → Share with support
- [ ] Admin → Overview → publish an incident → banner in every app → End → gone
- [ ] Admin → AI → cost per user; set the prices from your provider's page
- [ ] Admin → Log shows what you just did
- [ ] Firmware: publish to 10% → only some robots get it → raise to 100% → the rest get it at once if online

## 16. Robot calls (two robots in different rooms, firmware 0.3.0)

- [ ] "Harikson, call <name>" → the other robot rings and says who calls; their phone gets a notification
- [ ] Say "answer" → both hear "Connected"; both can talk at once. Also try answering with a short BOOT press and in the app (Circle → Calls)
- [ ] Both sides are clear, the first word is not cut, nobody hears their own voice back (echo)
- [ ] A quiet voice gets through and a fan or TV does not block the line. If not: set `HARIKSON_CALL_RMS` in `/etc/harikson.env` (default 150; lower = more sensitive) and restart
- [ ] "Harikson" + "mute", then "unmute", then "end call"
- [ ] Nobody answers for 25 s → the caller is told that the message will be recorded → speak → "send" → it arrives as a voice message; "cancel" sends nothing
- [ ] Say "decline" → the caller hears the same sentence as when nobody answers
- [ ] Switch the Wi-Fi off and on during a call (under 30 s) → "You are back in the call"
- [ ] Call a circle with three robots; one leaves and says "call back" → is in the call again
- [ ] Away, quiet hours or "Do not take calls" → their robot stays silent

## 17. Wake word, echo, Opus, reunion (firmware 0.3.0)

- [ ] Say "Harikson" 20 times from 2 m, by 3 people: at least 18 wake the robot. An hour of TV: at most 1 false wake
- [ ] If it misses: Serial `W` + your own spelling (like `Wharik son`), the robot restarts and knows it too. "Eleven" still works until this passes
- [ ] On each robot, once, in a quiet room: Serial `e` (22 s) → the best echo delay is saved; aim for 15 dB or more
- [ ] Two-robot call, both talk at once → both are understood, no echo. If there is echo: lower the volume, else `HARIKSON_DUPLEX=0` in `/etc/harikson.env` and restart (one side at a time again)
- [ ] Serial shows `[AUDIO] Opus` after login (needs the Opus library and `USE_OPUS 1`); replies and music sound clean
- [ ] "Harikson, plan a reunion with College Gang in Goa on 16 or 23 January" → friends' robots announce it
- [ ] Friend: "vote for the 16th". You: "how is the reunion going", then "fix the reunion at 5 pm" → everyone is told, and reminded at 18:00 the day before

## 18. Board V1.3: switch, chest button, motors (firmware 0.4.0)
- [ ] Mic-off switch off → falling tone, app shows Muted, "Harikson" does nothing; unmuting in the app goes back to Muted
- [ ] Switch on → rising tone, the wake word works again
- [ ] Power on with the switch already off → muted
- [ ] Chest button short press → the robot listens; while it speaks → it stops and listens
- [ ] Chest button during an alarm → alarm stops; on a ringing call → answers; in a call → ends it
- [ ] Chest button held 3 s → setup hotspot; held 15 s → factory reset
- [ ] Reset pinhole → restarts, pairing kept
- [ ] Mouth and hand motors move, do not stall, and stay cool after 5 minutes (serial `t`)

## 19. Button board: volume and reset (board V1.6, firmware 0.5.0)
- [ ] Volume + and - short press → 10% up or down with a short beep; the app's slider follows within about 10 seconds
- [ ] Hold volume - → goes down to 0; hold volume + → goes up to 100
- [ ] Press while music plays → the music gets louder or quieter at once
- [ ] Wi-Fi off, change the volume, Wi-Fi on → the robot keeps it and the app shows it
- [ ] Reset pinhole → restarts, pairing kept
- [ ] Motors running for a minute → no restarts and no volume change by themselves

## 20. RGB light (board V1.7, firmware 0.6.0)
- [ ] Idle: very dim white. Say "Harikson" → blue; thinking → blue goes round; speaking → green moves with the voice
- [ ] Colours are right (blue is blue, not green or red) and do not flicker while music plays
- [ ] Mic switch off → dim red. Wi-Fi off → dim orange. Chest button 3 s → orange blinks
- [ ] Volume + / - → white, more LEDs for louder, gone after about 1.5 seconds
- [ ] Alarm → white blinks; call → green slow blink
- [ ] With the light on, the wake word still works from 2 m (no noise on the mics)
