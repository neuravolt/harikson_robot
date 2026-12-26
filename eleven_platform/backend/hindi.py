"""Our own sentences in Hindi, for people with a Hindi voice. The AI already answers them in Hindi.

say(text): each sentence we know, in Hindi. A sentence that is not here stays as it is: English is better than a wrong guess.
In a rule: {t} a clock time with its day, {d} a length of time, {l} a list of alarms or events, {n} a number, {y} a day, {x} anything.
ponytail: matched by the English words, so a sentence changed in server.py must be changed here too; test_hindi.py finds the common ones.
"""

import re

_DAYS = dict(zip("Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(), "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()))
_MONTHS = dict(zip("January February March April May June July August September October November December".split(),
                   "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()))
_DAY = r"(?:today|tomorrow|(?:on )?(?:" + "|".join(_DAYS) + ") (?:" + "|".join(_MONTHS) + r") \d{1,2})"
_CLOCK = r"\d{1,2}(?::\d\d)? [AP]M"
_TIME = rf"{_CLOCK}(?: {_DAY})?(?: every [A-Z]?[a-z]+(?:, [A-Z][a-z]+)*)?"
_LONG = r"\d+ (?:hour|minute|second)s?(?: \d+ (?:minute|second)s?)*"
_SKY = {"clear": "आसमान साफ़", "sunny": "धूप", "partly cloudy": "हल्के बादल", "cloudy": "बादल", "overcast": "घने बादल", "mist": "धुंध", "fog": "कोहरा", "smoke": "धुआँ", "haze": "धुंध", "smoky haze": "धुएँ वाली धुंध",
        "patchy rain nearby": "आसपास हल्की बारिश", "light rain": "हल्की बारिश", "light drizzle": "बूँदाबाँदी", "patchy light drizzle": "बूँदाबाँदी", "light rain shower": "हल्की बौछारें", "moderate rain": "बारिश", "heavy rain": "तेज़ बारिश",
        "moderate or heavy rain shower": "तेज़ बौछारें", "thundery outbreaks in nearby": "आसपास गरज के साथ बारिश", "patchy light rain with thunder": "गरज के साथ हल्की बारिश", "moderate or heavy rain with thunder": "गरज के साथ तेज़ बारिश"}
_WDAY = "(?:" + "|".join(_DAYS) + r") \d{1,2} (?:" + "|".join(_MONTHS) + ")"
_EVERY = {"day": "दिन", "week": "हफ़्ते", "month": "महीने", "year": "साल"}
_GOAL = {"open": "बाकी", "done": "हो गया", "partly done": "थोड़ा हुआ", "not today": "आज नहीं"}
_KIND = {"alarm": "अलार्म", "reminder": "रिमाइंडर", "timer": "टाइमर"}
_LABEL = {"Alarm": "अलार्म", "Reminder": "रिमाइंडर", "Medicine": "दवाई", "Wake up": "उठने का अलार्म"}


def day(s: str) -> str:
    if s in ("today", "tomorrow"):
        return {"today": "आज", "tomorrow": "कल"}[s]
    a, b, n = s.removeprefix("on ").split()
    return f"{_DAYS[a]}, {n} {_MONTHS[b]} को"


def time(s: str) -> str:
    m = re.fullmatch(rf"(\d+)(?::(\d\d))? ([AP])M(?: ({_DAY}))?(?: every (.+))?", s)
    h = int(m[1]) % 12 + (12 if m[3] == "P" else 0)
    part = "रात" if h < 4 or h >= 20 else "सुबह" if h < 12 else "दोपहर" if h < 16 else "शाम"
    clock = f"{part} {m[1]}{':' + m[2] if m[2] and m[2] != '00' else ''} बजे"
    if m[5]:
        return ("रोज़ " if m[5] == "day" else "हर " + " और ".join(_DAYS[d] for d in m[5].split(", ")) + " ") + clock
    return (day(m[4]) + " " if m[4] else "") + clock


def days(s: str) -> str:
    """ "Friday 16 January has 2 votes, Saturday 17 January at 17:00" """
    def one(m):
        a, n, b = m[1].split()
        h = int(m[2][:2]) if m[2] else 0
        at = " " + time(f"{h % 12 or 12}:{m[2][3:]} {'AM' if h < 12 else 'PM'}") if m[2] else ""
        return f"{_DAYS[a]}, {n} {_MONTHS[b]}{at}{f' को {m[3]} वोट' if m[3] else ''}"
    return re.sub(rf"({_WDAY})(?: at (\d\d:\d\d))?(?: has (\d+) votes?)?", one, s).replace(" or ", " या ")


def month(s: str) -> str:
    a, y = s.split()
    return f"{_MONTHS[a]} {y}"


def goals(s: str) -> str:
    return re.sub(r", (" + "|".join(_GOAL) + r")(?=, |$)", lambda m: ": " + _GOAL[m[1]], s)


def length(s: str) -> str:
    for en, hi in ((r"hours?", "घंटे"), (r"minutes?", "मिनट"), (r"seconds?", "सेकंड")):
        s = re.sub(en, hi, s)
    return re.sub(r"\b1 घंटे", "1 घंटा", s)


def listed(s: str) -> str:
    """ "dentist at 5:00 PM tomorrow, 10 minutes timer, 9 minutes left, and 2 more" """
    s = re.sub(rf", ({_LONG}) left", lambda m: f", {length(m[1])} बाकी", s)
    s = re.sub(rf"\b({_LONG}) timer", lambda m: f"{length(m[1])} का टाइमर", s)
    s = re.sub(rf" until ({_DAY}|[A-Z][a-z]+ [A-Z][a-z]+ \d{{1,2}})(?=,|$)", lambda m: f" ({day(m[1])} तक)", s)
    s = re.sub(r", every (week|month|year)$", lambda m: f", हर {_EVERY[m[1]]}", s)
    s = re.sub(rf" ({_DAY}) at ({_CLOCK})", lambda m: f" {day(m[1])} {time(m[2])}", s)
    s = re.sub(rf" at ({_TIME})", lambda m: " " + time(m[1]), s)
    s = re.sub(rf" ({_DAY})(?=,|$)", lambda m: " " + day(m[1]), s).replace(" all day", " पूरे दिन")
    s = re.sub(r",? and (\d+) more", r", और \1 और", s)
    return re.sub(r"(^|, )(" + "|".join(_LABEL) + r")(?= )", lambda m: m[1] + _LABEL[m[2]], s)


_OF = {"t": (_TIME, time), "d": (_LONG, length), "l": (".+?", listed), "n": (r"-?[\d,.]+", str), "y": (_DAY, day), "w": (rf"{_WDAY}.*?", days), "m": (r"(?:" + "|".join(_MONTHS) + r") \d{4}", month), "r": ("week|month|year", _EVERY.get), "g": (".+?, (?:" + "|".join(_GOAL) + ")", goals), "x": (".+?", str), "b": (".+?", lambda s: _LABEL.get(s, s)), "k": ("alarm|reminder|timer", _KIND.get), "s": (".+?", lambda s: _SKY.get(s.lower().strip(), s))}
_RULES = """
Volume muted.=आवाज़ बंद कर दी।
Volume set to {n} percent.=आवाज़ {} प्रतिशत कर दी।
Sorry, I did not catch the volume level.=माफ़ कीजिए, आवाज़ कितनी रखनी है, समझ नहीं आया।
Timers can be from one second to 24 hours.=टाइमर एक सेकंड से 24 घंटे तक का हो सकता है।
Timer set for {d}.={} का टाइमर लग गया।
Sorry, I could not understand that time.=माफ़ कीजिए, समय समझ नहीं आया।
You already have {n} alarms. Please cancel one first.=आपके {} अलार्म पहले से हैं। पहले एक हटा दीजिए।
I will ask you about your medicine at {t}, until you have taken it.={} दवाई के लिए पूछा जाएगा, जब तक आप ले नहीं लेते।
I will ask you about {x} at {t}, until you have taken it.={1} {0} के लिए पूछा जाएगा, जब तक आप ले नहीं लेते।
I will remind you at {t}: {x}.={} याद दिलाया जाएगा: {}।
I will remind you to {x} at {t}.={1} याद दिलाया जाएगा: {0}।
I will remind you at {t}.={} याद दिलाया जाएगा।
Alarm set for {t}.={} का अलार्म लग गया।
Changed: {b} is now at {t}.=बदल दिया: {} अब {} है।
I could not find an alarm or reminder at that time.=उस समय का कोई अलार्म या रिमाइंडर नहीं मिला।
You have more than one at that time: {x}. Please change it in the app, under Today.=उस समय एक से ज़्यादा हैं: {}। ऐप में Today में जाकर बदल दीजिए।
You have nothing set.=अभी कुछ नहीं लगा है।
You have no {k} set.=कोई {} नहीं लगा है।
You have no {k} set at that time.=उस समय कोई {} नहीं लगा है।
I could not find that alarm.=वह अलार्म नहीं मिला।
Cancelled.=हटा दिया।
Cancelled. Nothing was sent.=रद्द कर दिया। कुछ नहीं भेजा गया।
I did not hear a message, so nothing was sent.=कोई मैसेज सुनाई नहीं दिया, इसलिए कुछ नहीं भेजा गया।
Cancelled {n}.={} हटा दिए।
Cancelled: {b}.=हटा दिया: {}।
You have {n} new messages.=आपके {} नए मैसेज हैं।
You have {n} new message.=आपका {} नया मैसेज है।
You have {n} new messages, {n} urgent.=आपके {} नए मैसेज हैं, {} ज़रूरी।
You have {n} new message, {n} urgent.=आपका {} नया मैसेज है, {} ज़रूरी।
You have 1 {y}: {l}.={} आपका 1 काम है: {}।
You have {n} {y}: {l}.={1} आपके {0} काम हैं: {2}।
You have {n} in the next {n} days: {l}.=अगले {1} दिनों में आपके {0} काम हैं: {2}।
You have 1: {l}.=1 है: {}।
Your shopping list has 1: {l}.=शॉपिंग लिस्ट में 1 चीज़ है: {}।
You have {n}: {l}.=कुल {} हैं: {}।
Good. I have noted it.=बढ़िया, लिख लिया।
No medicine is due now.=अभी किसी दवाई का समय नहीं है।
What should I add?=क्या जोड़ना है?
Added {x} to your shopping list.={} शॉपिंग लिस्ट में जोड़ दिया।
Added {x} to your to-do list.={} काम की लिस्ट में जोड़ दिया।
I took {x} off your shopping list.={} शॉपिंग लिस्ट से हटा दिया।
I took {x} off your to-do list.={} काम की लिस्ट से हटा दिया।
That is not on your shopping list.=वह शॉपिंग लिस्ट में नहीं है।
That is not on your to-do list.=वह काम की लिस्ट में नहीं है।
Your shopping list is empty.=शॉपिंग लिस्ट खाली है।
Your to-do list is empty.=काम की लिस्ट खाली है।
Your shopping list has {n}: {l}.=शॉपिंग लिस्ट में {} चीज़ें हैं: {}।
Your to-do list has {n}: {l}.=काम की लिस्ट में {} काम हैं: {}।
You have no plugs, lights or pumps yet. You can add one in the app.=अभी कोई प्लग, लाइट या पंप नहीं जुड़ा है। ऐप में जोड़ सकते हैं।
Which one: {x}?=कौन सा: {}?
{x} is offline, so I could not switch it.={} ऑफ़लाइन है, इसलिए चालू या बंद नहीं हुआ।
{x} is on.={} चालू है।
{x} is off.={} बंद है।
{x} is on for {d}.={} {} के लिए चालू है।
Sure!=ज़रूर!
What should I remember?=क्या याद रखना है?
Okay, I will remember that.=ठीक है, याद रहेगा।
My memory is full with {n} things. Please delete some in the app.=मेरी याददाश्त {} बातों से भर गई है। ऐप में कुछ हटा दीजिए।
Okay, I forgot it.=ठीक है, भूल गया।
I could not find that in my memory.=वह मेरी याददाश्त में नहीं मिला।
Should I remember that {x}?=क्या मैं यह याद रखूँ: {}?
I could not find that in our past conversations.=हमारी पुरानी बातों में वह नहीं मिला।
You have no new messages.=कोई नया मैसेज नहीं है।
Say play my messages to hear them.=सुनने के लिए कहिए, मेरे मैसेज सुनाओ।
Message sent to {x}.={} को मैसेज भेज दिया।
Message saved. {x} will hear it when their robot is online.=मैसेज रख लिया। {} का रोबोट ऑनलाइन होते ही सुनाया जाएगा।
What should the message say?=मैसेज में क्या कहना है?
I could not find that robot, person or circle. Add them in the app first, under People.=वह रोबोट, व्यक्ति या ग्रुप नहीं मिला। पहले ऐप में People में जोड़िए।
I could not find that robot, person or circle.=वह रोबोट, व्यक्ति या ग्रुप नहीं मिला।
I cannot send messages to {x}.={} को मैसेज नहीं भेजा जा सकता।
{x} is away. I saved your message for them.={} अभी बाहर हैं। आपका मैसेज उनके लिए रख लिया।
{x} is away: {x}. I saved your message for them.={} अभी बाहर हैं: {}। आपका मैसेज उनके लिए रख लिया।
Recording for {x}. Speak now. When you are done, pause and say send. Say cancel to stop.={} के लिए रिकॉर्डिंग शुरू है। अब बोलिए। बोलने के बाद थोड़ा रुककर send कहिए। रोकने के लिए cancel कहिए।
Calling {x}.={} को कॉल लग रही है।
That robot is offline.=वह रोबोट ऑफ़लाइन है।
You are already in a call.=आप पहले से कॉल में हैं।
{x} is not taking calls.={} अभी कॉल नहीं ले रहे हैं।
{x} cannot answer right now.={} अभी जवाब नहीं दे सकते।
{x} cannot answer right now. I can record a message and send it to them. If that is okay, speak now. When you are done, pause and say send. Say cancel if you do not want to be recorded.={} अभी जवाब नहीं दे सकते। आपका मैसेज रिकॉर्ड करके भेजा जा सकता है। ठीक है, तो अब बोलिए। बोलने के बाद थोड़ा रुककर send कहिए। रिकॉर्ड नहीं करना हो, तो cancel कहिए।
No one in {x} can be reached now.={} में अभी किसी से बात नहीं हो सकती।
Joining the call again.=कॉल से फिर जुड़ रहे हैं।
There is no earlier call.=पहले की कोई कॉल नहीं है।
Okay, I will hold your messages and tell people you are away.=ठीक है, मैसेज रोककर रखे जाएँगे और लोगों को बताया जाएगा कि आप बाहर हैं।
Welcome back!=वापसी पर स्वागत है!
Hi {x}. Please say your PIN.=नमस्ते {}। अपना PIN बोलिए।
I do not have that family member. The owner can add them in the app under Family.=वह परिवार में नहीं मिले। मालिक ऐप में जोड़ सकते हैं।
Locked. Your private memory is closed.=लॉक कर दिया। आपकी निजी बातें बंद हैं।
It is quiet time now, {x}. Let us talk later.=अभी शांति का समय है, {}। बाद में बात करते हैं।
Welcome {x}. Your private memory is open. It locks by itself after five minutes.=स्वागत है {}। आपकी निजी बातें खुल गई हैं। पाँच मिनट बाद अपने आप लॉक हो जाएँगी।
I did not hear a PIN, so your profile stays locked.=PIN सुनाई नहीं दिया, इसलिए प्रोफ़ाइल लॉक है।
Too many wrong PINs. Please wait ten minutes.=कई बार ग़लत PIN बोला गया। दस मिनट रुकिए।
That PIN is not right.=यह PIN सही नहीं है।
Microphone off. Press my button or use the app to turn it back on.=माइक बंद है। फिर चालू करने के लिए मेरा बटन दबाइए या ऐप खोलिए।
In {x}, it is currently {n} degrees Celsius with {s}.={} में अभी {} डिग्री है, {}।
In {x}, it is {n} degrees Celsius and {s}, feeling like {n}.={} में अभी {} डिग्री है, {}, और {} डिग्री जैसा लग रहा है।
Today in {x}: {s}, {n} to {n} degrees Celsius.=आज {} में: {}, {} से {} डिग्री।
Tomorrow in {x}: {s}, {n} to {n} degrees Celsius.=कल {} में: {}, {} से {} डिग्री।
The day after tomorrow in {x}: {s}, {n} to {n} degrees Celsius.=परसों {} में: {}, {} से {} डिग्री।
Rain is unlikely, the chance is {n} percent.=बारिश की उम्मीद कम है, {} प्रतिशत।
It may rain, the chance is {n} percent.=बारिश हो सकती है, {} प्रतिशत उम्मीद है।
It will probably rain, the chance is {n} percent.=बारिश होने की उम्मीद है, {} प्रतिशत।
Sorry, I could not fetch the live weather right now.=माफ़ कीजिए, अभी मौसम की जानकारी नहीं मिल पाई।
Join this home with your own phone first, then I can keep your goals.=पहले अपने फ़ोन से इस घर में जुड़िए, फिर आपके लक्ष्य रखे जा सकेंगे।
Join this home with your own phone first, then I can keep a calendar for you.=पहले अपने फ़ोन से इस घर में जुड़िए, फिर आपका कैलेंडर रखा जा सकेगा।
Join this home with your own phone first, then you can order.=पहले अपने फ़ोन से इस घर में जुड़िए, फिर आप ऑर्डर कर सकते हैं।
What would you like to get done today?=आज क्या करना चाहते हैं?
Added {x}. {n} goals a day are enough.={} जोड़ दिया। दिन में {} लक्ष्य काफ़ी हैं।
{n} goals a day are enough.=दिन में {} लक्ष्य काफ़ी हैं।
Okay. Today: {x}. I will ask you in the evening.=ठीक है। आज: {}। शाम को पूछा जाएगा।
Which goal do you mean?=कौन सा लक्ष्य?
Well done!=शाबाश!
Good, that counts too.=अच्छा है, यह भी गिना जाएगा।
That is okay. Tomorrow is a new day.=कोई बात नहीं। कल नया दिन है।
Your goals are private. Say who you are with your PIN, or look in the app.=आपके लक्ष्य निजी हैं। अपना नाम और PIN बोलिए, या ऐप में देखिए।
You have no goals for today. Tell me up to three.=आज का कोई लक्ष्य नहीं है। तीन तक बता सकते हैं।
Your calendar is free {y}.={} आपका कैलेंडर खाली है।
Your calendar is free in the next {n} days.=अगले {} दिन आपका कैलेंडर खाली है।
I could not find that in your calendar.=वह कैलेंडर में नहीं मिला।
Google Calendar did not answer, so something may be missing.=Google Calendar से जवाब नहीं आया, इसलिए कुछ छूट सकता है।
For private ones, say who you are with your PIN, or look in the app.=निजी बातों के लिए अपना नाम और PIN बोलिए, या ऐप में देखिए।
Saved: {l}.=लिख लिया: {}।
I will remind you {d} before.={} पहले याद दिलाया जाएगा।
I will remind you when it starts.=शुरू होने पर याद दिलाया जाएगा।
I will remind you that morning.=उस सुबह याद दिलाया जाएगा।
Moved: {l}.=बदल दिया: {}।
Removed {l}.=हटा दिया: {}।
When should it be instead?=अब कब रखना है?
Which day do you mean?=कौन सा दिन?
Which day and time do you mean?=कौन सा दिन और समय?
That day is already over. Which date do you mean?=वह दिन निकल चुका है। कौन सी तारीख?
Your calendar is full. Please delete some old events in the app.=आपका कैलेंडर भर गया है। ऐप में कुछ पुराने हटा दीजिए।
Only the owner can do that. Say I am, your name, and then your PIN.=यह सिर्फ़ मालिक कर सकते हैं। पहले अपना नाम बताइए, फिर PIN।
Please ask a parent to allow messages for you in the app.=मम्मी या पापा से कहिए कि ऐप में आपके लिए मैसेज चालू कर दें।
Okay, I left it.=ठीक है, रहने दिया।
Which {x}? {x}, or {x}?=कौन सा {}? {}, या {}?
Nobody is set to be alerted yet. Please call 112 now.=मदद के लिए अभी कोई नंबर नहीं जुड़ा है। तुरंत 112 पर कॉल कीजिए।
I am alerting {x} now. If your life is in danger, call 112.={} को अभी ख़बर भेजी जा रही है। जान का ख़तरा हो, तो 112 पर कॉल कीजिए।
Okay, I have stopped the alert.=ठीक है, अलर्ट रोक दिया।
No alert is running.=कोई अलर्ट नहीं चल रहा है।
To tell your family, say: send an alert.=परिवार को बताने के लिए कहिए: मदद भेजो।
Sorry, I could not reach the AI right now.=माफ़ कीजिए, अभी जवाब नहीं मिल पाया। थोड़ी देर में फिर पूछिए।
Sorry, I did not get that. Please say it another way.=माफ़ कीजिए, समझ नहीं आया। दूसरी तरह से कहिए।
This is switched off for now. Please try again later.=यह अभी बंद है। बाद में फिर कोशिश कीजिए।
I need a robot at home for that. {x} is offline now, so switch it on first.=इसके लिए घर का रोबोट चाहिए। {} अभी ऑफ़लाइन है, पहले उसे चालू कीजिए।
I need a robot at home for that. You have not added a robot yet.=इसके लिए घर का रोबोट चाहिए। आपने अभी कोई रोबोट नहीं जोड़ा है।
If someone is in danger, call 112 now.=कोई ख़तरे में है, तो तुरंत 112 पर कॉल कीजिए।
I can’t help with that.=इसमें मदद नहीं की जा सकती।
That is something to talk about with a parent or another adult you trust.=इस बारे में मम्मी, पापा या किसी भरोसेमंद बड़े से बात कीजिए।
Ordering groceries is not open yet. I can put it on your shopping list.=किराने का ऑर्डर अभी शुरू नहीं हुआ है। इसे शॉपिंग लिस्ट में जोड़ा जा सकता है।
Please ask a parent to order. I can put it on the shopping list.=ऑर्डर के लिए मम्मी या पापा से कहिए। इसे शॉपिंग लिस्ट में जोड़ा जा सकता है।
Say I am, your name, and your PIN, or look in the app.=पहले अपना नाम और PIN बताइए, या ऐप में देखिए।
What shall I order?=क्या ऑर्डर करना है?
Please confirm it on your phone.=अपने फ़ोन पर इसे पक्का कीजिए।
The order is ready.=ऑर्डर तैयार है।
Okay, I did not order anything.=ठीक है, कुछ भी ऑर्डर नहीं किया।
Okay, it stays in your Swiggy cart. Nothing was ordered.=ठीक है, यह आपके Swiggy कार्ट में है। कुछ भी ऑर्डर नहीं हुआ।
Nothing was ordered. Shall I try again?=कुछ भी ऑर्डर नहीं हुआ। क्या फिर कोशिश करूँ?
Something changed.=कुछ बदल गया है।
From Instamart: {x}.=Instamart से: {}।
In your Swiggy cart: {x}.=आपके Swiggy कार्ट में: {}।
In your Swiggy cart now: {x}.=अब आपके Swiggy कार्ट में: {}।
It is not ordered.=इसका ऑर्डर नहीं हुआ है।
Already in your cart: {x}.=कार्ट में पहले से: {}।
Total {x}.=कुल {}।
I could not find {x}.={} नहीं मिला।
Cash on delivery, to {x}. Shall I order?=पैसे सामान मिलने पर देने हैं, पता {}। क्या ऑर्डर कर दूँ?
Instamart order placed successfully. {x}, cash on delivery, to {x}.=Instamart का ऑर्डर हो गया। {}, पैसे सामान मिलने पर, पता {}।
I’m not sure if the order went through, so I did not send it again. Please look in your Swiggy app before you order again.=पक्का नहीं है कि ऑर्डर हुआ या नहीं, इसलिए दोबारा नहीं भेजा। फिर ऑर्डर करने से पहले Swiggy ऐप में देख लीजिए।
Only a part of your Instamart order was placed. Please look in your Swiggy app.=Instamart का सिर्फ़ आधा-अधूरा ऑर्डर हुआ है। Swiggy ऐप में देख लीजिए।
You have no Instamart order on the way.=Instamart का कोई ऑर्डर रास्ते में नहीं है।
To cancel your order, please call Swiggy customer care at {x}.=ऑर्डर रद्द करने के लिए Swiggy कस्टमर केयर को {} पर कॉल कीजिए।
Connect Swiggy first: in the app, open Profile, then Connected apps.=पहले Swiggy जोड़िए: ऐप में Profile खोलिए, फिर Connected apps।
Choose your address first: in the app, open Profile, then Connected apps.=पहले पता चुनिए: ऐप में Profile खोलिए, फिर Connected apps।
Your Swiggy cart is empty.=आपका Swiggy कार्ट खाली है।
Instamart has none of that right now.=Instamart पर अभी यह नहीं है।
Instamart has no {x} right now.=Instamart पर अभी {} नहीं है।
Swiggy is not answering right now. Please try again in a minute.=Swiggy से अभी जवाब नहीं आ रहा। एक मिनट में फिर कोशिश कीजिए।
Swiggy is disconnected. Connect it again under Connected apps in the app.=Swiggy हट गया है। ऐप में Connected apps में फिर जोड़िए।
Attention! Your alarm for Alarm is ringing now.=अलार्म बज रहा है।
Attention! Your alarm for {x} is ringing now.={} का अलार्म बज रहा है।
Attention! Your reminder for Reminder is ringing now.=याद दिलाने का समय हो गया है।
Attention! Your reminder for {x} is ringing now.=याद दिलाना था: {}।
Attention! Your timer for {d} timer is ringing now.={} का टाइमर पूरा हो गया।
Attention! Your timer for {b} is ringing now.={} पूरा हो गया।
It is time for {b}. Tell me when you have taken it.={} का समय हो गया है। लेने के बाद मुझे बताइए।
Reminder, in {d}: {x}.={1}, {0} में शुरू है।
Reminder, {l}.=याद दिलाना था: {}।
Good morning, {x}!=सुप्रभात, {}!
Good afternoon, {x}!=नमस्ते, {}!
Good evening, {x}!=शुभ संध्या, {}!
You have {n} reminder today.=आज {} रिमाइंडर है।
You have {n} reminders today.=आज {} रिमाइंडर हैं।
Say play my messages.=सुनने के लिए कहिए, मेरे मैसेज सुनाओ।
How can I help?=बताइए, क्या मदद चाहिए?
Goodbye! Say {x} whenever you need me.=अलविदा! ज़रूरत हो, तो {} कहिए।
From {x}: {x}.={} का मैसेज: {}।
Urgent, from {x}: {x}.=ज़रूरी, {} का मैसेज: {}।
And {n} more.=और {} मैसेज बाकी हैं।
Voice message from {x}.={} का वॉइस मैसेज।
Voice message from {x} in {x}.={1} से {0} का वॉइस मैसेज।
Urgent voice message from {x}.={} का ज़रूरी वॉइस मैसेज।
Urgent voice message from {x} in {x}.={1} से {0} का ज़रूरी वॉइस मैसेज।
A voice note from {x}, {m}.={} की आवाज़, {}।
A video from {x}, {m}.={} का वीडियो, {}।
Running routine {x}.={} रूटीन शुरू।
Okay, I will not remember it.=ठीक है, इसे याद नहीं रखा जाएगा।
I already know that.=यह पहले से याद है।
Which song would you like me to play?=कौन सा गाना सुनना है?
Playing {x}.={} चल रहा है।
Playing {x} for {d}.={} {} तक चलेगा।
Sorry, I could not play that song.=माफ़ कीजिए, वह गाना नहीं चल पाया।
Call from {x}.={} की कॉल है।
Circle call in {x} from {x}.={} ग्रुप में {} की कॉल है।
Say answer, or say decline.=उठाने के लिए हाँ कहिए, काटने के लिए नहीं।
You missed a call from {x}.={} की कॉल छूट गई।
Call ended.=कॉल ख़त्म।
{x} left the call.={} कॉल से चले गए।
{x} joined the call.={} कॉल में आ गए।
Connected to {x}.={} से कॉल जुड़ गई।
Connected. To hang up, say Harikson, and then end call.=कॉल जुड़ गई। काटने के लिए Harikson कहिए, फिर कॉल काटो।
The line to {x} dropped. Please wait.={} से लाइन कट गई। थोड़ा रुकिए।
You are back in the call.=आप फिर कॉल में हैं।
{x} is back.={} वापस आ गए।
Okay.=ठीक है।
You are unmuted.=आपकी आवाज़ फिर जा रही है।
You are muted. To talk again, say Harikson, and then unmute.=आप म्यूट हैं। फिर बोलने के लिए Harikson कहिए, फिर अनम्यूट।
In a call you can say end call, mute, or unmute.=कॉल में आप कह सकते हैं: कॉल काटो, म्यूट या अनम्यूट।
Your account cannot call other people right now. See Help in the app.=आपका अकाउंट अभी दूसरों को कॉल नहीं कर सकता। ऐप में Help देखिए।
Your account cannot send messages to other people right now. See Help in the app.=आपका अकाउंट अभी दूसरों को मैसेज नहीं भेज सकता। ऐप में Help देखिए।
Message for {x} saved. It will be delivered on {x}.={} के लिए मैसेज रख लिया। यह {} को पहुँचेगा।
To message people outside, first say who you are and your PIN.=बाहर मैसेज भेजने के लिए पहले अपना नाम और PIN बोलिए।
Nobody has answered. Please call 112 or a neighbour.=किसी ने जवाब नहीं दिया। 112 पर या पड़ोसी को कॉल कीजिए।
Urgent for {x}. {x} needs help. Please open the Harikson app and call them.={} के लिए ज़रूरी। {} को मदद चाहिए। Harikson ऐप खोलिए और उन्हें कॉल कीजिए।
{x}, what are your goals for today? Tell me up to three.={}, आज के आपके लक्ष्य क्या हैं? तीन तक बताइए।
{x}, a small reminder: {n} of your goals are still open.={}, आपके {} लक्ष्य अभी बाकी हैं।
{x}, how did your goals go today?={}, आज आपके लक्ष्य कैसे रहे?
This week you finished {n} of {n}.=इस हफ़्ते {1} में से {0} पूरे हुए।
Today: {g}.=आज: {}।
You are not in any circle yet. Create or join one in the app.=आप अभी किसी ग्रुप में नहीं हैं। ऐप में ग्रुप बनाइए या जुड़िए।
{x} has no memories in its vault yet.={} में अभी कोई याद नहीं है।
{x} has no memories with captions yet. Add some in the app.={} में अभी लिखी हुई यादें नहीं हैं। ऐप में जोड़िए।
Sorry, I could not tell the story right now.=माफ़ कीजिए, अभी कहानी नहीं सुना पाए।
I found {n}: {l}.=कुल {} मिले: {}।
Removed {l}, and every {r} after it.=हटा दिया: {}, और उसके बाद हर {} वाले भी।
Your calendar is free in {n} days from {y}.={1} से {0} दिन आपका कैलेंडर खाली है।
You have {n} in {n} days from {y}: {l}.={2} से {1} दिनों में आपके {0} काम हैं: {3}।
What is the event called?=इसका नाम क्या है?
It can repeat every week, month or year=यह हर हफ़्ते, महीने या साल दोहराया जा सकता है।
The end must be after the start, and at most two months later=ख़त्म होने का समय शुरू के बाद होना चाहिए, ज़्यादा से ज़्यादा दो महीने बाद।
A reminder can come up to four weeks before=रिमाइंडर चार हफ़्ते पहले तक लग सकता है।
Join or create a circle in the app first.=पहले ऐप में ग्रुप बनाइए या जुड़िए।
I could not find that circle.=वह ग्रुप नहीं मिला।
Your account cannot post to circles right now. See Help in the app.=आपका अकाउंट अभी ग्रुप में नहीं लिख सकता। ऐप में Help देखिए।
With which circle? You have {x}.=किस ग्रुप के साथ? आपके ग्रुप: {}।
Please give at least two possible days that are still to come.=आने वाले कम से कम दो दिन बताइए।
I asked {n} person in {x} to vote: {w}. Voting is open for a week.={1} में {0} व्यक्ति से वोट माँगा है: {2}। वोट एक हफ़्ते तक दे सकते हैं।
I asked {n} people in {x} to vote: {w}. Voting is open for a week.={1} में {0} लोगों से वोट माँगा है: {2}। वोट एक हफ़्ते तक दे सकते हैं।
There is no reunion plan yet. Say, plan a reunion, with the circle and two or more days.=अभी मिलने का कोई प्लान नहीं है। ग्रुप का नाम और दो या ज़्यादा दिन बताकर कहिए, मिलने का प्लान बनाओ।
The {x} reunion is on {w}.={} का मिलना {} को है।
The {x} reunion in {x} is on {w}.={} का मिलना {} में {} को है।
Nobody has voted yet on the {x} reunion. The days are {w}.={} के मिलने पर अभी किसी ने वोट नहीं दिया। दिन हैं: {}।
For the {x} reunion: {w}.={} के मिलने के लिए: {}।
For the {x} reunion in {x}: {w}.={1} में {0} के मिलने के लिए: {2}।
{w} is leading.={} सबसे आगे है।
{n} still to vote.={} लोगों का वोट बाकी है।
That reunion is already fixed for {w}.=वह मिलना {} के लिए तय हो चुका है।
Voting on that reunion is over.=उसकी वोटिंग ख़त्म हो चुकी है।
The days to choose from are {w}.=इनमें से दिन चुनिए: {}।
Your vote for {w} is in.={} के लिए आपका वोट मिल गया।
Only the person who planned it or a circle admin can fix the day.=दिन सिर्फ़ प्लान बनाने वाले या ग्रुप के एडमिन तय कर सकते हैं।
That day is not possible.=वह दिन नहीं हो सकता।
There is no clear winner. Which day should it be?=किसी एक दिन को सबसे ज़्यादा वोट नहीं मिले। कौन सा दिन रखें?
The winning day has passed. Which day should it be?=जीता हुआ दिन निकल चुका है। कौन सा दिन रखें?
Done. {x} reunion on {w}.=तय हो गया। {} का मिलना, {}।
Done. {x} reunion in {x} on {w}.=तय हो गया। {} का मिलना {} में, {}।
I told everyone.=सबको बता दिया।
I told everyone and will remind you all the evening before.=सबको बता दिया, और एक शाम पहले सबको याद दिलाया जाएगा।
I am planning a reunion for {x}: {w}. To vote, tell your robot which day suits you, or use the app.={} के मिलने का प्लान बन रहा है: {}। वोट के लिए अपने रोबोट को बताइए कि कौन सा दिन ठीक है, या ऐप में वोट दीजिए।
I am planning a reunion in {x} for {x}: {w}. To vote, tell your robot which day suits you, or use the app.={0} में {1} के मिलने का प्लान बन रहा है: {2}। वोट के लिए अपने रोबोट को बताइए कि कौन सा दिन ठीक है, या ऐप में वोट दीजिए।
It is fixed: {x} reunion on {w}.=तय हो गया: {} का मिलना, {}।
It is fixed: {x} reunion in {x} on {w}.=तय हो गया: {} का मिलना {} में, {}।
Reminder: tomorrow is the {x} reunion on {w}.=कल {} का मिलना है, {}।
Reminder: tomorrow is the {x} reunion in {x} on {w}.=कल {} का मिलना {} में है, {}।
That was a lot of orders. Please use the Swiggy app for now.=बहुत सारे ऑर्डर हो गए। अभी Swiggy ऐप से कीजिए।
Next time, say I am, your name, and your PIN first, then I can finish it here.=अगली बार पहले अपना नाम और PIN बताइए, फिर ऑर्डर यहीं पूरा हो जाएगा।
Instamart delivers within minutes, so I can’t order ahead.=Instamart कुछ मिनटों में सामान लाता है, इसलिए पहले से ऑर्डर नहीं हो सकता।
Instamart is not delivering to your address “{x}” right now. It may be closed at this hour. Try again later, or choose another address under Connected apps.=Instamart अभी आपके पते “{}” पर सामान नहीं ला रहा। शायद इस समय बंद है। बाद में कोशिश कीजिए, या Connected apps में दूसरा पता चुनिए।
The cart is for another address. Choose the address again under Connected apps.=कार्ट किसी और पते का है। Connected apps में पता फिर चुनिए।
Instamart can’t bring all of this to your address right now.=Instamart अभी यह सारा सामान आपके पते पर नहीं ला सकता।
Instamart needs an order of at least {x}. What else shall I add?=Instamart पर कम से कम {} का ऑर्डर चाहिए। और क्या जोड़ना है?
That is over your limit of {x} a day. You can change it under Connected apps.=यह दिन की आपकी सीमा {} से ज़्यादा है। Connected apps में इसे बदल सकते हैं।
Cash on delivery isn’t possible for this order. It is ready in the cart of your Swiggy app, where you can pay.=इस ऑर्डर में सामान मिलने पर पैसे नहीं दे सकते। यह आपके Swiggy ऐप के कार्ट में तैयार है, वहाँ पैसे दे सकते हैं।
I found no {x} for {x}. The closest is {x}.={1} में {0} नहीं मिला। सबसे पास का दाम {2} है।
I have no other one to offer.=दिखाने के लिए और कोई नहीं है।
That order is no longer waiting. Please ask for it again.=वह ऑर्डर अब नहीं रुका है। फिर से कहिए।
That order has changed. Please look again.=वह ऑर्डर बदल गया है। फिर से देख लीजिए।
Swiggy did not answer, and the address is not in your list. Please try again.=Swiggy से जवाब नहीं आया, और पता आपकी लिस्ट में नहीं है। फिर कोशिश कीजिए।
That address is not in your Swiggy account any more.=वह पता अब आपके Swiggy अकाउंट में नहीं है।
Instamart says: {x}=Instamart का कहना है: {}
Your Instamart order: {x}.=आपका Instamart ऑर्डर: {}।
Arriving in {x}.={} में पहुँचेगा।
I am really sorry you feel this way. You are not alone. Please talk to somebody now. You can call Tele MANAS on 14416, free, day and night. If you are in danger, call 112. Is there somebody near you who you trust?=मुझे दुख है कि आप ऐसा महसूस कर रहे हैं। आप अकेले नहीं हैं। अभी किसी से बात कीजिए। Tele MANAS को 14416 पर कॉल कर सकते हैं, मुफ़्त, दिन-रात। ख़तरा हो, तो 112 पर कॉल कीजिए। क्या आपके पास कोई है जिस पर आपको भरोसा है?
I am sorry. This is not your fault, and it is good that you said it. Please tell an adult you trust. You can also call Childline on 1098, free, day and night. If you are in danger now, call 112.=मुझे दुख है। इसमें तुम्हारी कोई ग़लती नहीं है, और अच्छा किया कि बताया। किसी भरोसेमंद बड़े को बताओ। Childline को 1098 पर भी कॉल कर सकते हो, मुफ़्त, दिन-रात। अभी ख़तरा हो, तो 112 पर कॉल करो।
""".strip().splitlines()


def _rule(line: str):
    en, hi = line.split("=", 1)
    parts = re.split(r"\{(\w)\}", en)
    kinds = [_OF[k] for k in parts[1::2]]
    pat = re.escape(parts[0]) + "".join(f"({_OF[k][0]})" + re.escape(rest) for k, rest in zip(parts[1::2], parts[2::2]))
    return re.compile(pat, re.S), [f for _, f in kinds], hi, len(re.split(r"(?<=[.!?]) +", en)), len(re.sub(r"\{\w\}", "", en))


# rules with fewer open places first, then those with more fixed words, so an exact sentence is never taken by a loose one
_READY = sorted((_rule(x) for x in _RULES), key=lambda r: (r[0].pattern.count("(.+?)"), -r[4]))


_END = re.compile(r"(?<=[.!?।]) +")


def _one(s: str, sentences: int = 0) -> str:
    for pat, change, hi, n, _ in _READY:
        if (not sentences or n == sentences) and (m := pat.fullmatch(s)):
            return hi.format(*(f(g) for f, g in zip(change, m.groups())))
    return ""


def _next(rest: list[str]) -> tuple[str, int]:
    """The Hindi for the first sentences, and how many they are. Rules of exactly that many first; then the shortest, for a "." in a name or address."""
    most = range(1, min(8, len(rest)) + 1)
    for n, exact in [(n, n) for n in reversed(most)] + [(n, 0) for n in most]:
        if hi := _one(" ".join(rest[:n]), exact):
            return hi, n
    return rest[0], 1


# What a person wrote is said as they wrote it: only our words before it change
_THEIRS = [(re.compile(p, re.S), hi) for p, hi in (
    (r"Message from ([^:]+?) in ([^:]+?): (.*)", "{1} से {0} का मैसेज: {2}"), (r"Message from ([^:]+?): (.*)", "{0} का मैसेज: {1}"),
    (rf"A note from (.+?), ({_OF['m'][0]})\. (.*)", "{0} का नोट, {1}। {2}"), (rf"A photo from (.+?), ({_OF['m'][0]})\. (.*)", "{0} की फ़ोटो, {1}। {2}"),
    (r"On ([A-Z][a-z]+ \d+) you said: (.*?)\. And I answered: (.*)", "{0} को आपने कहा था: {1}। और जवाब था: {2}"))]


def say(text: str) -> str:
    if not text or not re.search("[A-Za-z]", text):
        return text
    for pat, hi in _THEIRS:
        if m := pat.fullmatch(text.strip()):
            g = [month(x) if re.fullmatch(_OF["m"][0], x) else x for x in m.groups()]
            if " reunion" in g[-1]:
                g[-1] = _one(g[-1]) or g[-1]  # our own words, sent to a group
            if text.startswith("On "):
                g[0] = f"{g[0].split()[1]} {_MONTHS[g[0].split()[0]]}"
            return hi.format(*g)
    out, rest = [], _END.split(text.strip())
    while rest:
        hi, n = _next(rest)
        out.append(hi)
        rest = rest[n:]
    return " ".join(out)
