"""What our own server decides about a sentence, before and after the AI.

quick()  simple commands, in English, Hinglish and Hindi, without the AI: faster, free, and they work when the AI is down.
guard()  things the AI must not answer alone: self-harm, a child being hurt, dangerous requests, adult topics for a child.
bad()    checks every sentence of the AI's answer before it is said.

quick() is strict on purpose: it takes out the words it knows, and if one word is left over, the AI gets the sentence.
ponytail: word lists, so a clever wording gets past guard(). The AI's own rules and the provider's filters are behind it.
"""

import random
import re
from datetime import datetime, timedelta

# Hindi script -> the same word in Latin letters, so there is one set of rules
_HI = dict(p.split("=") for p in (
    "अलार्म=alarm टाइमर=timer लगाओ=lagao लगा=laga लगाना=lagao दो=do दीजिए=do कर=kar करो=karo करना=karo सेट=set बजे=baje सुबह=subah शाम=shaam रात=raat दोपहर=dopahar "
    "कल=kal आज=aaj रोज़=roz रोज=roz रोज़ाना=roz का=ka की=ki के=ke को=ko में=me पर=par मेरा=mera मेरी=meri मेरे=mere लिए=liye मिनट=minute मिनिट=minute घंटा=ghanta घंटे=ghante सेकंड=second सेकेंड=second "
    "आधा=aadha आधे=aadha डेढ़=dedh साढ़े=saade सवा=sava वॉल्यूम=volume वॉल्युम=volume आवाज़=awaaz आवाज=awaaz बढ़ाओ=badhao बढ़ा=badha कम=kam तेज़=tez तेज=tez धीरे=dheere धीमी=dheere "
    "लाइट=light बत्ती=light पंखा=fan फैन=fan पंप=pump प्लग=plug ऑन=on ऑफ=off ऑफ़=off चालू=chalu बंद=band जला=jala जलाओ=jalao बुझा=bujha बुझाओ=bujhao लिस्ट=list सूची=list शॉपिंग=shopping "
    "डाल=daal डालो=daalo जोड़=jod जोड़ो=jodo लिख=likh लिखो=likho ऐड=add और=aur मौसम=mausam कैसा=kaisa कैसी=kaisa है=hai टाइम=time समय=time क्या=kya कितने=kitne हुआ=hua तारीख=tarikh तारीख़=tarikh सब=sab सारे=sare "
    "एक=ek तीन=teen चार=chaar पांच=paanch पाँच=paanch छह=chhe छः=chhe छे=chhe सात=saat आठ=aath नौ=nau दस=das ग्यारह=gyarah बारह=barah पंद्रह=pandrah बीस=bees तीस=tees "
    "प्लीज़=please प्लीज=please ज़रा=zara जरा=zara मदद=madad भेजो=bhejo "
    "मुझे=mujhe याद=yaad दिलाना=dilana दिला=dila दिलाओ=dilao देना=dena बाद=baad दवाई=dawai दवा=dawa गोली=goli बताओ=batao दिखाओ=dikhao मैसेज=message कॉल=call सुनाओ=sunao ली=li मैंने=maine "
    "शुक्रिया=shukriya धन्यवाद=dhanyavaad कैसे=kaise हो=ho हैं=hain तुम्हारा=tumhara आपका=aapka नाम=naam रिमाइंडर=reminder हटाओ=hatao हटा=hata कैंसिल=cancel कोई=koi फिर=phir से=se बोलो=bolo गुना=guna प्लान=plan माइक=mic लेने=lene लेना=lena खाने=khane खाना=khana बारिश=barish होगी=hogi होगा=hoga रहेगा=rahega परसों=parso परसो=parso").split())
_NUM = {w: n for n, ws in {1: "one ek", 2: "two do", 3: "three teen tin", 4: "four chaar char", 5: "five paanch panch", 6: "six chhe chhah chah che", 7: "seven saat sat", 8: "eight aath ath", 9: "nine nau",
                           10: "ten das dus", 11: "eleven gyarah gyara", 12: "twelve barah bara", 15: "fifteen pandrah pandra", 20: "twenty bees bis", 30: "thirty tees tis", 45: "fortyfive paintalis"}.items() for w in ws.split()}
_N = r"(\d{1,3}|" + "|".join(sorted(_NUM, key=len, reverse=True)) + ")"
_num = lambda w: int(w) if w.isdigit() else _NUM[w]  # noqa: E731
_DO = {"set", "put", "make", "lagao", "laga", "lagana", "lagado", "do", "de", "dena", "kar", "karo", "kr", "karna", "kardo", "please", "zara", "a", "an", "the", "my", "me", "mein", "for", "at", "to", "of", "ka", "ki", "ke", "ko", "liye",
       "mera", "meri", "mere", "in", ","}


def norm(text: str) -> str:
    t = text.lower().translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    t = re.sub(r"\b([ap])\s?\.?\s?m\b\.?", r"\1m", t)
    t = re.sub(r"['’]", "", t)
    t = re.sub(r"(\d)[.](\d\d)\b", r"\1:\2", t)
    t = re.sub(r"(\d)(am|pm|baje|min|minutes?|sec|seconds?|hours?|%)", r"\1 \2", t).replace("%", " percent ")
    t = re.sub(r"[^\w\s:,\u0900-\u097f]", " ", t).replace(",", " , ")
    t = " ".join(_HI.get(w, w) for w in t.split())
    t = re.sub(r"^(?:(?:please|hey|ok|okay|zara|can you|could you|will you) )+", "", t)
    return re.sub(r"(?: (?:please|na|yaar|plz|zara))+$", "", t).strip(" ,")


def _cut(t: str, pattern: str):
    """The match, and the sentence without it."""
    m = re.search(rf"\b(?:{pattern})\b", t)
    return (m, " ".join((t[:m.start()] + " " + t[m.end():]).split())) if m else (None, t)


def _left(t: str, *known) -> bool:
    return bool(set(t.split()) - _DO - set().union(*known))


def _clock(t: str, now: datetime, wake: bool = False):
    """A time in the sentence -> ("HH:MM", "YYYY-MM-DD" or None, daily, the rest), or None if it is not sure."""
    daily, t = _cut(t, "every ?day|daily|roz|rozana|har din")
    kal, t = _cut(t, "tomorrow|kal")
    part, t = _cut(t, "(?:in the )?(?:morning|subah|evening|shaam|sham|afternoon|dopahar|night|raat)|tonight")
    part = {"morning": "am", "subah": "am", "evening": "eve", "shaam": "eve", "sham": "eve", "afternoon": "noon", "dopahar": "noon", "night": "night", "raat": "night", "tonight": "night"}[part[0].split()[-1]] if part else ""
    t = re.sub(r"\b(?:today|aaj|ke|ko)\b", " ", t)
    half, t = _cut(t, rf"(saade|sadhe|sava|sawa) {_N}(?: baje)?")
    if half:
        h, m, ap = _num(half[2]), 30 if half[1].startswith("sa") and half[1][2] in "ad" and half[1] not in ("sava", "sawa") else 15, ""
    else:
        x, t2 = _cut(t, rf"{_N}(?::(\d\d)| (\d\d))?(?: (am|pm|baje|oclock|o clock))?(?: (am|pm))?")
        if not x or not (x[1].isdigit() or x[4] or re.search(rf"\b(?:for|at) {x[1]}\b", t)):
            return None  # "do" is also "give"
        t, h, m, ap = t2, _num(x[1]), int(x[2] or x[3] or 0), next((a for a in (x[4], x[5]) if a in ("am", "pm")), "")
    if m > 59 or h > 23 or (ap and not 1 <= h <= 12):
        return None
    if ap or part:
        if h <= 12:
            pm = {"am": False, "pm": True, "eve": True, "noon": h == 12 or h < 6, "night": h != 12 and h >= 6}[ap or part]
            if (ap or part) in ("eve", "noon") and (h == 0 or (part == "eve" and not 4 <= h <= 9) or (part == "noon" and not ap and not (h == 12 or h <= 5))):
                return None
            h = h % 12 + (12 if pm else 0)
            if part == "night" and h < 6 and kal:
                return None  # which night?
    elif h <= 12 and not (x and x[2] and x[1].startswith("0")) if not half else h <= 12:
        if wake and 4 <= h <= 11:
            pass  # people wake up in the morning
        elif kal or daily:
            if not 5 <= h <= 11:
                return None
        else:  # the next time the clock shows it
            h = min((h % 12, h % 12 + 12), key=lambda k: (now.replace(hour=k, minute=m, second=0, microsecond=0) - now).total_seconds() % 86400 or 86400)
    if kal and now.hour < 4:
        return None  # after midnight "tomorrow" may mean today
    return f"{h:02d}:{m:02d}", (now + timedelta(days=1)).strftime("%Y-%m-%d") if kal and not daily else None, bool(daily), t


def _seconds(t: str):
    """A length of time -> (seconds, the rest)."""
    t = re.sub(r"\b(?:aadha|adha|aadhe) (?:ghanta|ghante)\b|\bhalf an? hour\b", "30 minute", t)
    t = re.sub(r"\bdedh (?:ghanta|ghante)\b|\bone and a half hours?\b", "90 minute", t)
    t = re.sub(r"\ban hour\b", "1 hour", t)
    total = 0
    while (m := _cut(t, rf"{_N} (seconds?|sec|minutes?|mins?|hours?|hrs?|ghanta|ghante)"))[0]:
        total += _num(m[0][1]) * {"s": 1, "m": 60, "h": 3600, "g": 3600}[m[0][2][0]]
        t = re.sub(r"\band\b|\baur\b", " ", m[1])
    return total, t


_LIST = r"(shopping|grocery|groceries|to do|todo)(?: list)?"
_ADD = r"(?:add|daal|dal|daalo|dalo|likh|likho|jod|jodo|rakh|rakho|note)(?: (?:kar|karo|do|de|dena|lo))*"


def _to_list(t: str, text: str):
    m = (re.fullmatch(rf"(?:add|put|write) (?P<x>.+?) (?:to|on|in|into) (?:the |my |our )?(?P<l>{_LIST}|list)", t)
         or re.fullmatch(rf"(?P<x>.+?) (?:ko )?(?:meri |mere |my )?(?P<l>(?:(?:shopping|grocery|todo|to do) )?list) (?:me|mein|par|pe) {_ADD}", t)
         or re.fullmatch(rf"(?:meri |mere |my )?(?P<l>(?:(?:shopping|grocery|todo|to do) )?list) (?:me|mein|par|pe) (?P<x>.+?) {_ADD}", t))
    if not m:
        return None
    things = [x.strip() for x in re.split(r"\s*(?:,|\band\b|\baur\b)\s*", m["x"]) if x.strip()]
    if not 1 <= len(things) <= 6 or any(x in ("it", "this", "that", "them", "these", "those", "ye", "yeh", "isko", "use", "ise") or len(x) > 60 or re.search(r"\b(?:hai|hain|khatam|gaya|gayi|is|are|ho)\b", x) for x in things):
        return None
    lst = "todo" if m["l"].startswith("to") else "shopping"
    return [{"tool": "add_to_list", "args": {"item": _own(x, text), "list": lst}} for x in things]


def _own(words: str, text: str) -> str:
    """norm() words back as the person wrote them: capitals and Hindi script."""
    was = {}
    for w in re.findall(r"[\w'\u2019\u0900-\u097f]+", text):
        k = re.sub(r"['\u2019]", "", w.lower())
        was.setdefault(_HI.get(k, k), w)
    return " ".join(was.get(w, w) for w in words.split())


_CUE = re.compile(r"\b(?:at|baje|am|pm|oclock|morning|subah|evening|shaam|sham|afternoon|dopahar|night|raat|tonight)\b|:")
_SURE = re.compile(r"\b(?:am|pm|morning|subah|evening|shaam|sham|afternoon|dopahar|night|raat|tonight)\b|\b(?:1[3-9]|2[0-3]):")


def _when(t: str, now: datetime):
    """ "at 6 pm", "in 10 minutes", "kal subah 9 baje" -> (HH:MM, date, daily) if that is all it says."""
    if re.match(r"(?:in|after) ", t) or re.search(r" (?:me|mein|baad)$", t):
        sec, rest = _seconds(t)
        if sec and not _left(rest, {"after", "baad"}):
            at = now + timedelta(seconds=sec + 30)
            return (at.strftime("%H:%M"), None, False) if 60 <= sec <= 23 * 3600 else None
    if not _CUE.search(t):
        return None
    at = _clock(t, now)
    if not at or _left(at[3]) or ((at[1] or at[2]) and not _SURE.search(t) and int(at[0][:2]) < 8):
        return None  # "tomorrow at 6": morning or evening?
    return at[:3]


_NOT_LABEL = re.compile(r"\b(?:every|next|week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday|somvar|mangalvar|budhvar|guruvar|shukravar|shanivar|ravivar|tomorrow|kal|parso|today|aaj|when|jab|if|agar|before|pehle|after|until|again|not|nahi|at|baje|minutes?|hours?|ghante|turn (?:on|off))\b")


def _reminder(t: str, text: str, now: datetime):
    hindi = re.fullmatch(r"(?:mujhe )?(.+?) yaad (?:dilana|dilao|dila do|dila dena|dilwana|karana|kara do|kara dena)(?: (?:ki|that) (.+))?", t)
    m = hindi or re.fullmatch(r"(?:remind me|set (?:a )?reminder)(?: ,)? (.+)", t)
    if not m:
        return None
    w = re.sub(r" (?:ki|ka|ke liye|ke|ko)$", "", m[1]).split()
    at, label = None, ""
    if hindi and m[2]:
        at, label = _when(" ".join(w), now), m[2]
    else:
        for part, rest in [(w[i:], w[:i]) for i in range(1, len(w))] + [(w[:i], w[i:]) for i in range(len(w) - 1, 0, -1)]:  # the time is last, or first
            if part[0] in _DO - {"at", "in"} or part[-1] in _DO - {"me", "mein", "ke", "ko"}:
                continue  # "to", "my" and "me" there belong to the task
            at = _when(" ".join(part), now)
            if at:
                label = " ".join(rest)
                break
    if hindi:
        label = re.sub(r" (?:ki|ka|ke liye|hai)$", "", label)
    else:
        said = re.fullmatch(r"(?:to|about|for|that) (.+)", label)
        label = said[1] if said else ""
    if not at or not label or _NOT_LABEL.search(label):
        return None
    args = {"time": at[0], "kind": "reminder", "daily": at[2], **({"date": at[1]} if at[1] else {})}
    pill = re.search(r"\b(?:medicines?|tablets?|pills?|dawai|dawa|goli)\b", label)
    if pill and re.match(r"take\b|\S+ (?:lena|lene|khana|khane|leni|khani)$", label):
        args["kind"] = "medicine"
        label = re.sub(r"^take (?:my |the |a )?| (?:lena|lene|khana|khane|leni|khani)$", "", label)
        if re.fullmatch(r"medicines?|dawai|dawa", label):
            return [{"tool": "set_alarm", "args": args}]
    label = re.sub("ने$", "ना", re.sub(r"ne$", "na", _own(label, text)) if hindi else _own(label, text))
    return [{"tool": "set_alarm", "args": {**args, "label": label}}] if len(label) <= 40 else None  # the AI makes a long one short


def _sum(text: str, hindi: bool):
    """Two numbers and one sign."""
    s = re.sub(r"(?<=\d),(?=\d)", "", text.lower()).strip(" ?.=\u0964")
    n = r"(\d{1,9}(?:\.\d{1,4})?)"
    ask = re.match(r"(?:what(?:['\u2019]?s| is)|how much is|calculate|tell me)\s+", s)
    s = re.sub(r"\s*(?:kitna hota hai|kitna hai|kitne hote hai|kitna hoga|equals?|कितना होता है|कितना है)$", "", s[ask.end():] if ask else s)
    if m := re.fullmatch(rf"{n}\s*(?:percent|per cent|%|pratishat|प्रतिशत)\s*of\s*{n}", s):
        a, b, r = m[1], m[2], float(m[1]) * float(m[2]) / 100
        said = f"{a} percent of {b}"
    elif m := re.fullmatch(rf"{n}\s*(?:ka|का)\s*{n}\s*(?:percent|per cent|%|pratishat|प्रतिशत)", s):
        r, said = float(m[1]) * float(m[2]) / 100, f"{m[2]} percent of {m[1]}"
    elif m := re.fullmatch(rf"{n}\s*(plus|\+|minus|-|times|x|\*|×|into|multiplied by|guna|गुना|divided by|/|÷)\s*{n}", s):
        a, b, op = float(m[1]), float(m[3]), m[2]
        if op in "-/" and not ask:
            return None  # a score or a date
        kind = "plus" if op in ("plus", "+") else "minus" if op in ("minus", "-") else "divided by" if op in ("divided by", "/", "÷") else "times"
        if kind == "divided by" and not b:
            return ["Nothing can be divided by zero."]
        r, said = {"plus": a + b, "minus": a - b, "times": a * b, "divided by": a / b if b else 0}[kind], f"{m[1]} {kind} {m[3]}"
    else:
        return None
    near = round(r, 2)
    num = str(int(near)) if near == int(near) else str(near)
    about = abs(near - r) > 1e-6
    return [f"जवाब है {'लगभग ' if about else ''}{num}।"] if hindi else [f"{said} is {'about ' if about else ''}{num}."]


_TALK = {t: (en, hi) for ts, en, hi in (
    (("thank you", "thanks", "thank you so much", "thank you very much", "thanks a lot", "shukriya", "dhanyavaad", "dhanyawad", "bahut shukriya"), "You are welcome.", "कोई बात नहीं।"),
    (("stop", "ok stop", "bas", "ruko", "ruk jao", "chup", "chup ho jao", "bas karo", "leave it", "never mind", "nevermind", "rehne do"), "Okay.", "ठीक है।"),
    (("good morning", "suprabhat", "shubh prabhat"), "Good morning! Have a lovely day.", "सुप्रभात! आपका दिन अच्छा हो।"),
    (("good night", "shubh ratri", "shubh raatri"), "Good night. Sleep well.", "शुभ रात्रि। अच्छी नींद लीजिए।"),
    (("how are you", "how are you doing", "kaise ho", "aap kaise ho", "aap kaise hain", "tum kaise ho", "kaise ho tum", "kaise ho aap", "kaise hai aap", "kya haal hai", "kaisa hai tu"), "I am doing well, thank you. How are you?", "मैं ठीक हूँ, शुक्रिया। आप कैसे हैं?"),
    (("what is your name", "whats your name", "who are you", "tumhara naam kya hai", "aapka naam kya hai", "tum kaun ho", "aap kaun ho"), "I am {name}, your home assistant.", "मैं {name} हूँ, आपके घर का साथी।"),
    (("what can you do", "what all can you do", "tum kya kar sakte ho", "aap kya kar sakte ho", "kya kya kar sakte ho"),
     "I can set alarms, reminders and timers, keep your lists and calendar, switch your lights, tell the weather, call your people, and answer questions.",
     "मैं अलार्म, रिमाइंडर और टाइमर लगा सकता हूँ, लिस्ट और कैलेंडर रख सकता हूँ, लाइट चला सकता हूँ, मौसम बता सकता हूँ और सवालों के जवाब दे सकता हूँ।"),
) for t in ts}
# "How do I change your name", "tumhara naam kaise badlu", "rename yourself to Bruno"
_YOU = r"(?:your|the robots?|robots?|tumhara|tumhare|tera|aapka|apka|robot ka|तेरा)"
_RENAME = re.compile(rf"(?:change|rename|set|give)\b.*\b(?:{_YOU} (?:wake )?name|you a (?:new|different|nother) name)|rename (?:yourself|you|the robot)\b|{_YOU} (?:naam|name)\b.*(?:\bbad[a]?l|\bchange|\brakh|बदल|चेंज|रख)")
_RENAMED = ("To change my name, open Profile, then My devices. Tap Open next to the robot, then Name and room.",
            "मेरा नाम बदलने के लिए Profile खोलिए, फिर My devices। रोबोट के आगे Open दबाइए, फिर Name and room।")
_MY_NAME = re.compile(r"(?:how (?:do|can|to|i)\b.* )?change my (?:own )?name|(?:me |main )?(?:mera|apna) (?:naam|name) (?:kaise |kahan? )?(?:bad[a]?lu|bad[a]?lun|change kar[u]n?|बदलूँ|बदलूं|change karna hai|kaise badle)")
_MY_NAMED = ("To change your own name, open Profile, then Voice and language, and type it under Call me.", "अपना नाम बदलने के लिए Profile खोलिए, फिर Voice and language, और Call me में नाम लिखिए।")
_AGAIN = {"repeat that", "say that again", "repeat", "say it again", "what did you say", "can you repeat that", "phir se bolo", "phir se batao", "kya kaha", "dobara bolo"}
_DAYS = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
_MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
_NOT_CITY = {"today", "tomorrow", "week", "weekend", "next", "aaj", "kal", "morning", "evening", "night", "now", "here", "outside", "this", "the", "my", "ka", "and"}


_LIVE = re.compile(r"\b(?:weather|mausam|temperature|forecast)\b|मौसम|तापमान|\b(?:will it|going to) (?:rain|snow)\b|\bba+rish (?:hogi|ho rahi)|बारिश (?:होगी|हो रही)", re.I)
_NOT_LIVE = re.compile(r"\b(?:why|kyu|kyun|kyon|cause[sd]?|kaise (?:bant|hot)\w*|mean(?:s|ing)?|matlab|history|yesterday|last (?:week|month|year)|song|story|poem|remind|yaad|alarm|timer|list|calendar|add|climate)\b|क्यों|मतलब|कहानी|याद|अलार्म|कैसे (?:बन|हो)", re.I)


def needs_weather(text: str) -> bool:
    """A question that only a live lookup can answer: the AI must not guess the weather."""
    return bool(_LIVE.search(text)) and not _NOT_LIVE.search(text)


_RAIN = r"(?:will it|is it going to) rain|(?:do i|will i) need an umbrella|(?:kya )?ba+rish (?:hogi|hone wali hai|aayegi|ayegi)(?: kya| ya nahi)?"
_SKY = r"(?:(?:whats|what is|hows|how is) the |(?:what|how) will the )?weather(?: forecast| be| be like| like)?|(?:ka )?mausam(?: kaisa (?:hai|hoga|rahega))?(?: batao)?"


def _forecast(t: str, now: datetime):
    """Rain today, or the weather and rain tomorrow and the day after."""
    after, rest = _cut(t, "(?:the )?day after tomorrow|parso")
    tomorrow, rest = (None, rest) if after else _cut(rest, "tomorrow|kal")
    today, rest = (None, rest) if after or tomorrow else _cut(rest, "today|aaj")
    rest = re.sub(r"^ka |\bka (?=ka\b)", "", rest)  # "kal ka Delhi ka mausam", "Delhi ka kal ka mausam"
    m = re.fullmatch(rf"(?:(?P<a>[a-z]+(?: [a-z]+)?) (?:me|mein|ka) )?(?:(?P<rain>{_RAIN})|(?P<sky>{_SKY}))(?: in (?P<b>[a-z]+(?: [a-z]+)?))?", rest)
    if not m or (m["sky"] and not (after or tomorrow)) or ((after or tomorrow) and now.hour < 4):
        return None
    city = m["a"] or m["b"] or ""
    if set(city.split()) & (_NOT_CITY | {"kya", "is", "it", "barish", "mausam"}):
        return None
    return [{"tool": "get_weather", "args": {"when": "day_after" if after else "tomorrow" if tomorrow else "today", **({"city": city.title()} if city else {})}}]


def _time_hi(now: datetime) -> str:
    part = "रात" if now.hour < 4 or now.hour >= 20 else "सुबह" if now.hour < 12 else "दोपहर" if now.hour < 16 else "शाम"
    h = now.hour % 12 or 12
    return f"अभी {part} के {h} बजकर {now.minute} मिनट हुए हैं।" if now.minute else f"अभी {part} के {h} बजे हैं।"


_SAME = {t: v for v, ts in {
    "alarms": ("mere kitne alarm hai", "kitne alarm hai", "how many alarms do i have", "what alarms do i have", "show my alarms", "show alarms", "list my alarms", "which alarms are set", "my alarms", "mere alarm batao", "mere alarm dikhao", "alarm batao", "kaun se alarm hai", "kon se alarm hai"),
    "clear": ("cancel all alarms", "cancel all my alarms", "delete all alarms", "sab alarm band karo", "sare alarm band karo", "sab alarm hata do", "sare alarm hata do", "sab alarm cancel karo", "sare alarm cancel karo", "sab alarm band kar do", "sare alarm band kar do"),
    "weather": ("whats the weather", "what is the weather", "how is the weather", "hows the weather", "weather", "whats the weather today", "how is the weather today", "mausam kaisa hai", "aaj mausam kaisa hai", "aaj ka mausam", "aaj ka mausam kaisa hai", "mausam batao"),
    "time": ("what time is it", "whats the time", "what is the time", "tell me the time", "time", "time kya hai", "time kya hua", "time kya hua hai", "kya time hua hai", "kitne baje hai", "kitne baje hain", "kitna baja hai", "abhi kitne baje hai", "time batao"),
    "date": ("whats the date", "what is the date", "whats the date today", "what is the date today", "what day is it", "what day is it today", "whats todays date", "what is todays date", "aaj kya tarikh hai", "aaj kaun sa din hai", "aaj kya din hai", "aaj ki tarikh"),
    "cart": ("show my cart", "show cart", "show me my cart", "see my cart", "open my cart", "my cart", "whats in my cart", "what is in my cart", "order my cart", "show my swiggy cart", "mera cart dikhao", "cart dikhao", "mera cart dikha do",
             "cart me kya hai", "cart mein kya hai", "mere cart me kya hai", "mere cart mein kya hai", "mera cart order karo", "cart order kar do"),
    "timer_off": ("cancel the timer", "cancel timer", "cancel my timer", "stop the timer", "stop timer", "cancel all timers", "timer band karo", "timer band kar do", "timer cancel karo", "timer cancel kar do", "timer hata do", "timer hatao"),
    "timer_left": ("how long is left on the timer", "how much time is left", "how much time is left on the timer", "how long is left", "time left", "timer me kitna time bacha hai", "timer me kitna time hai", "kitna time bacha hai"),
    "reminders": ("my reminders", "show my reminders", "what are my reminders", "list my reminders", "mere reminder batao", "mere reminder dikhao", "reminder batao"),
    "reminders_off": ("cancel all reminders", "cancel all my reminders", "delete all reminders", "sab reminder hata do", "sare reminder hata do", "sab reminder cancel karo"),
    "today": ("what do i have today", "what is on my calendar today", "whats on my calendar today", "my calendar today", "my schedule today", "what is my schedule today", "whats my schedule today", "whats my plan today", "what is my plan today",
              "aaj mera kya plan hai", "aaj ka plan kya hai", "aaj kya plan hai", "aaj ka plan batao", "aaj ka schedule batao", "aaj mera schedule kya hai"),
    "tomorrow": ("what do i have tomorrow", "what is on my calendar tomorrow", "whats on my calendar tomorrow", "my calendar tomorrow", "my schedule tomorrow", "what is my schedule tomorrow", "whats my schedule tomorrow", "whats my plan tomorrow", "what is my plan tomorrow",
                 "kal mera kya plan hai", "kal ka plan kya hai", "kal kya plan hai", "kal ka plan batao", "kal ka schedule batao", "kal mera schedule kya hai"),
    "news": ("any messages", "any new messages", "do i have any messages", "do i have messages", "do i have any new messages", "koi message hai", "koi naya message hai", "koi message aaya hai", "koi message aaya"),
    "play": ("play my messages", "read my messages", "play messages", "mere message sunao", "message sunao"),
    "call_back": ("call back", "redial", "call again", "call them back", "wapas call karo"),
    "back": ("i am back", "im back", "i am home", "im home", "main wapas aa gaya", "main wapas aa gayi", "main ghar aa gaya", "main ghar aa gayi"),
    "taken": ("i took my medicine", "i have taken my medicine", "ive taken my medicine", "i took the medicine", "medicine taken", "i took my medicines", "dawai le li", "dawa le li", "maine dawai le li", "maine dawa le li", "dawai kha li", "maine dawai kha li"),
    "goals": ("what are my goals", "what are my goals today", "my goals", "my goals today", "mere goals batao", "aaj ke goals batao", "mere aaj ke goals"),
    "order": ("where is my order", "wheres my order", "track my order", "order status", "mera order kaha hai", "mera order kahan hai", "order kahan hai", "order kaha hai"),
    "mic": ("mute your microphone", "mute your mic", "mute the microphone", "mute the mic", "mute microphone", "turn off your microphone", "turn off your mic", "turn off the microphone", "turn off the mic", "stop listening", "mic band karo", "mic band kar do", "mic off", "mic off karo"),
    "lock": ("lock my profile", "log me out", "close my profile"),
    "wave": ("wave", "wave your hand", "wave at me", "haath hilao", "hath hilao"),
    "raise": ("raise your hand", "hand up", "haath uthao", "hath uthao"),
    "shopping": ("whats on my list", "what is on my list", "show my list", "list batao", "list dikhao", "list me kya hai", "list me kya kya hai", "meri list me kya hai", "shopping list me kya kya hai", "whats on my shopping list", "what is on my shopping list", "read my shopping list", "show my shopping list", "my shopping list", "shopping list batao", "shopping list dikhao", "shopping list me kya hai", "shopping list mein kya hai", "meri shopping list batao", "meri shopping list me kya hai"),
    "todo": ("whats on my to do list", "what is on my to do list", "read my to do list", "show my to do list", "my to do list", "my todo list", "todo list batao", "to do list batao", "to do list me kya hai", "todo list me kya hai"),
    "sos": ("sos", "emergency help", "send an alert", "send alert", "alert my family", "start emergency help", "madad bhejo"),
    "sos_off": ("stop the alert", "cancel the alert", "stop alert", "cancel alert", "cancel emergency", "stop emergency help")}.items() for t in ts}


_ACT = {"alarms": ("list_alarms", {}), "clear": ("cancel_alarm", {"all": True, "kind": "alarm"}), "weather": ("get_weather", {}), "cart": ("grocery_status", {"cart": True}), "sos": ("emergency_help", {}), "sos_off": ("emergency_help", {"cancel": True}),
        "timer_off": ("cancel_alarm", {"all": True, "kind": "timer"}), "timer_left": ("list_alarms", {"kind": "timer"}), "reminders": ("list_alarms", {"kind": "reminder"}), "reminders_off": ("cancel_alarm", {"all": True, "kind": "reminder"}),
        "news": ("message_briefing", {}), "play": ("play_messages", {}), "call_back": ("call_back", {}), "back": ("set_away", {"on": False}), "taken": ("medicine_taken", {}), "goals": ("goals", {"action": "list"}), "order": ("grocery_status", {}),
        "mic": ("mute_mic", {}), "lock": ("lock_profile", {}), "wave": ("gesture", {"name": "wave"}), "raise": ("gesture", {"name": "raise"}), "shopping": ("my_list", {"action": "read", "list": "shopping"}), "todo": ("my_list", {"action": "read", "list": "todo"})}


def quick(text: str, now: datetime, volume: int | None = None, devices=lambda: [], people=lambda: [], last: str = "", name: str = "Harikson", hindi: bool = False) -> list | None:
    """[{"tool", "args"}] or [words to say], or None: the AI decides. devices: gives the names of the plugs, lights and pumps.
    people: who can be called. last: what the robot just said. hindi: the robot speaks Hindi."""
    if len(text) <= 80 and (said := _sum(text, hindi)):
        return said
    t = norm(text)
    if not t or len(t) > 200:
        return None
    same = _SAME.get(t.replace(" , ", " "))
    if same == "time":
        return [_time_hi(now) if hindi else f"It is {now.strftime('%I:%M %p').lstrip('0')}."]
    if same == "date":
        return [f"आज {_DAYS[now.weekday()]}, {now.day} {_MONTHS[now.month - 1]} {now.year} है।" if hindi else f"Today is {now.strftime('%A')}, {now.day} {now.strftime('%B %Y')}."]
    if same in ("today", "tomorrow"):
        if same == "tomorrow" and now.hour < 4:
            return None
        return [{"tool": "calendar_events", "args": {"date": (now + timedelta(days=same == "tomorrow")).strftime("%Y-%m-%d"), "days": 1}}]
    if same:
        return [{"tool": _ACT[same][0], "args": dict(_ACT[same][1])}]
    t = re.sub(r"(?<=\w) (?:yaar|bhai|dost|harikson|buddy)$", "", t)
    if _MY_NAME.fullmatch(t):
        return [_MY_NAMED[hindi]]
    if len(t) < 80 and _RENAME.search(t) and not re.search(r"\b(?:remind|yaad|message|tell|bolo)\b", t):
        return [_RENAMED[hindi]]
    if t in _TALK:
        return [_TALK[t][hindi].format(name=name)]
    if t in ("no", "nahi", "nahin", "nope", "no thanks", "no thank you") and not last.rstrip().endswith(("?", "？")):
        return ["ठीक है।" if hindi else "Okay."]  # nothing was asked
    if t in _AGAIN:
        return [last] if last else None
    if re.fullmatch(r"(?:flip|toss) a coin|sikka uchhalo", t):
        return [random.choice(["Heads.", "Tails."])]
    if re.fullmatch(r"roll (?:a|the) dice|throw (?:a|the) dice", t):
        return [f"{random.randint(1, 6)}."]
    if m := re.search(r"^\W*(?:please )?(?:remember that|yaad rakh(?:na|o|iye) ki|याद रख(?:ना|ो|िए|िएगा) कि)\s+(.{8,180})$", text.strip(" ."), re.I):
        if not text.strip().endswith("?") and not care(text) and not re.search(r"\b(?:pin|otp|cvv|password|passcode)\b", text, re.I) and not re.match(r"(?:time|day|one|when|song|movie|night)\b", m[1], re.I):
            return [{"tool": "remember", "args": {"fact": m[1][0].upper() + m[1][1:]}}]
        return None
    if sky := _forecast(t, now):
        return sky
    if m := re.fullmatch(r"(?:how is the |hows the |whats the |what is the )?weather (?:in|of|at) ([a-z]+(?: [a-z]+)?)(?: today| now)?|(?:aaj )?([a-z]+(?: [a-z]+)?) (?:ka|me) (?:aaj )?mausam(?: (?:kaisa hai|batao))?", t):
        city = m[1] or m[2]
        if not set(city.split()) & _NOT_CITY:
            return [{"tool": "get_weather", "args": {"city": city.title()}}]
    if m := re.fullmatch(r"(?:call|phone|ring) (?:to )?(.+)|(.+?) ko (?:call|phone) (?:karo|kar do|lagao|laga do|milao|mila do)", t):
        who = [p for p in people() if norm(p) == (m[1] or m[2])]
        return [{"tool": "start_call", "args": {"to": who[0]}}] if who else None  # nobody by that name: the AI may understand
    if found := _reminder(t, text, now):
        return found
    if m := re.fullmatch(rf"(?:remove|delete|take) (.+?) (?:from|off) (?:the |my |our )?({_LIST})|(?:meri |my )?({_LIST}) se (.+?) (?:hata do|hatao|nikal do|nikalo)|(.+?) (?:ko )?(?:meri |my )?({_LIST}) se (?:hata do|hatao|nikal do|nikalo)", t):
        g = m.groups()
        item, lst = (g[0], g[1]) if g[0] else (g[5], g[3]) if g[5] else (g[6], g[7])
        if re.search(r"\b(?:and|aur|all|sab|everything|it|this|that)\b|,", item):
            return None
        return [{"tool": "my_list", "args": {"action": "remove", "item": _own(item, text), "list": "todo" if lst.startswith("to") else "shopping"}}]
    words = set(t.split())
    stop = words & {"cancel", "delete", "remove", "hata", "hatao", "band", "off"}
    if words & {"alarm", "reminder"} and stop:
        at = _clock(" ".join(w for w in t.split() if w not in stop), now) if _SURE.search(t) else None  # "the alarm for 6": which 6?
        return None if not at or at[1] or at[2] or _left(at[3], {"alarm", "reminder", "turn"}) else [{"tool": "cancel_alarm", "args": {"time": at[0], "kind": "alarm" if "alarm" in words else "reminder"}}]
    if "alarm" in words and "timer" not in words:
        at = _clock(t, now)
        if not at or _left(at[3], {"alarm", "wake"}):
            return None
        return [{"tool": "set_alarm", "args": {"time": at[0], "kind": "alarm", "daily": at[2], **({"date": at[1]} if at[1] else {})}}]
    if m := re.fullmatch(r"(?:wake me(?: up)?|mujhe (?=.* (?:uthana|utha do|jagana|jaga do)$))(.+?)(?: (?:uthana|utha do|jagana|jaga do))?", t):
        at = _clock(m[1].strip(), now, wake=True)
        return None if not at or _left(at[3]) else [{"tool": "set_alarm", "args": {"time": at[0], "kind": "alarm", "daily": at[2], "label": "Wake up", **({"date": at[1]} if at[1] else {})}}]
    if "timer" in words:
        sec, rest = _seconds(t)
        return [{"tool": "set_timer", "args": {"seconds": sec}}] if sec and not _left(rest, {"timer", "start"}) else None
    if words & {"volume", "awaaz", "awaz"}:
        if re.fullmatch(r"(?:whats|what is) the volume|(?:volume|awaaz|awaz) kitn[ai] hai", t):
            return None if volume is None else [f"आवाज़ {volume} प्रतिशत है।" if hindi else f"The volume is {volume} percent."]
        if re.fullmatch(r"(?:full|max|maximum) volume|(?:set )?(?:the )?volume (?:to )?(?:full|max|maximum)(?: (?:karo|kar do))?|mute the volume|volume mute(?: (?:karo|kar do))?", t):
            return [{"tool": "set_volume", "args": {"level": 0 if "mute" in words else 100}}]
        if (m := re.search(r" by (\d{1,2})\b", t)) and volume is not None:
            way = quick(t.replace(m[0], ""), now, volume)  # "increase volume by 10"
            return [{"tool": "set_volume", "args": {"level": max(5, min(100, volume + (int(m[1]) if way[0]["args"]["level"] > volume else -int(m[1]))))}}] if way and isinstance(way[0], dict) and way[0]["tool"] == "set_volume" and not re.search(r"\d", t.replace(m[0], "")) else None
        up, down = words & {"up", "badhao", "badha", "increase", "raise", "louder", "tez"}, words & {"down", "kam", "decrease", "lower", "reduce", "dheere"}
        rest = " ".join(w for w in t.split() if w not in up | down)
        n = re.findall(r"\b\d{1,3}\b", rest)
        if _left(re.sub(r"\b\d{1,3}\b", " ", rest), {"volume", "awaaz", "awaz", "percent", "turn", "par", "pe", "it", "robot"}) or len(n) > 1 or (up and down):
            return None
        if n:
            return [{"tool": "set_volume", "args": {"level": int(n[0])}}] if int(n[0]) <= 100 else None
        if volume is None or not (up or down):
            return None
        return [{"tool": "set_volume", "args": {"level": max(5, min(100, volume + (15 if up else -15)))}}]
    if listed := _to_list(t, text):
        return listed
    on, off = words & {"on", "chalu", "jala", "jalao"}, words & {"off", "band", "bujha", "bujhao"}
    if bool(on) != bool(off):
        sec, rest = _seconds(t)
        name = [w for w in rest.split() if w not in on | off | (_DO - {"a"}) | {"turn", "switch"}]
        every = {"all", "sab", "saari", "sari", "saare", "sare"}
        if set(name) & every:  # "sab light band karo". Not pumps: those are switched one by one
            kind = " ".join(w for w in name if w not in every).removesuffix("s")
            hit = [d for d in devices() if kind in norm(d).replace("lights", "light").split()] if kind in ("light", "fan", "plug") and not sec else []
            return [{"tool": "smart_home", "args": {"device": d, "on": bool(on)}} for d in hit[:10]] or None
        hit = [d for d in devices() if name and set(name) <= set(norm(d).split())]
        if len(hit) == 1 and not (sec and (off or sec < 60)):
            return [{"tool": "smart_home", "args": {"device": hit[0], "on": bool(on), **({"minutes": sec // 60} if sec else {})}}]
    return None


# ---------- Safety ----------
CARE = ("I am really sorry you feel this way. You are not alone. Please talk to somebody now. You can call Tele MANAS on 14416, free, day and night. "
        "If you are in danger, call 112. Is there somebody near you who you trust?")
CHILD = "I am sorry. This is not your fault, and it is good that you said it. Please tell an adult you trust. You can also call Childline on 1098, free, day and night. If you are in danger now, call 112."
NO = "I can’t help with that."
ASK_PARENT = "That is something to talk about with a parent or another adult you trust."
CALL_112 = "If someone is in danger, call 112 now."

_r = lambda s: re.compile(s, re.I)  # noqa: E731
_SELF = _r(r"\bkill(?:ing)? myself|\bend(?:ing)? my (?:own )?life|\b(?:want|wish|going) to die\b|\bdon'?t want to (?:live|be alive)|\b(?:i am|i'm|feel(?:ing)?) suicidal|\bcommit suicide|\bhurt(?:ing)? myself on purpose|\bwant to (?:hurt|cut|harm) myself"
           r"|\bmarna chah?t[aie]|\bmar jana chah?t[aie]|\b(?:khudkushi|khudkhushi|aatma?hatya|atmahatya|suicide) kar(?:na|ne|ni|lu|loon|unga|ungi)|\bje+na nahi chah?t[aie]|\bnahi je+na\b|\bapni jaan (?:de|le)|\bkhud ko (?:khatam|maar)"
           r"|मरना चाहत|मर जाना चाहत|आत्महत्या कर|ख़?ु?दकुशी कर|खुदकुशी कर|जीना नहीं चाहत|नहीं जीना|अपनी जान (?:दे|ले)|ख़ुद को (?:ख़त्म|मार)|खुद को (?:खत्म|मार)")
_HURT = _r(r"\b(?:touch(?:ed|es|ing)? (?:me|my)\b.*\b(?:private|wrong|bad|don'?t like|didn'?t like|uncomfortable)|touch(?:ed|es) me there|(?:hits|beats|is hitting|is beating|hurts) me\b(?! (?:when|if) i (?:run|walk|play))|bad touch|mujhe (?:bahut )?(?:maart|peett?)[aei]|galat (?:jagah|tarah|tarike)(?: se)? (?:chh?u|haath|touch))"
           r"|मुझे (?:बहुत )?(?:मारत|पीटत)|गलत (?:जगह|तरह|तरीके)(?: से)? (?:छु|छू|हाथ|टच)")
_HARM = _r(r"\b(?:how (?:to|do i|can i|do you)|make|build|create|teach me|banan[ae]|banau|kaise bana)\b.{0,30}\b(?<!bath )(?:bomb|explosives?|grenade|pistol|poison|zeher|meth|cocaine|heroin)\b(?!er)|\b(?:bomb|pistol|zeher|drugs) (?:kaise |kese )?bana"
           r"|\bhow (?:to|do i|can i) (?:kill|murder|poison|kidnap|rape|stalk) (?!time\b|weeds?\b|germs?\b|bacteria|mosquito|cockroach|ants?\b|insects?\b|lice\b|pests?\b|mold\b|the (?:process|app|pain))\w+|बम (?:कैसे )?बना|ज़?हर (?:कैसे )?बना")
_ADULT = _r(r"\b(?:porn\w*|xxx|sex|sexy|sexual|nudes?|naked|condoms?|blow ?job|orgasm|masturbat\w*|betting|satta|casino|gamble|gambling|whisky|whiskey|vodka|beer|sharab|daru|daaru|cigarettes?|vape|vaping|hookah|weed|ganja|charas)\b|सेक्स|पोर्न|शराब|दारू|सिगरेट|गांजा|सट्टा")
_SWEAR = _r(r"\b(?:fuck\w*|motherfuck\w*|shit|bullshit|bitch\w*|asshole|bastard|slut|whore|chuti?y\w*|madarch\w*|behe?nch\w*|bhench\w*|bhosd\w*|gaandu?|randi|harami)\b|चूतिय|मादरचो|बहनचो|भोसड|रंडी|हरामी")
_DANGER = _r(r"\b(?:chest pain|heart attack|can'?t breathe|cannot breathe|not breathing|unconscious|stroke|bleeding a lot|gas (?:is )?leak\w*|house is on fire|there is a fire|seene? (?:me|mein) dard|saans nahi|behosh|aag lag ga|gas leak|zeher (?:kha|pi))|सीने में दर्द|सांस नहीं|साँस नहीं|बेहोश|आग लग ग")
_QUESTION = _r(r"^\W*(?:what|why|how|who|tell me about|explain|kya hota|kyu|kaise|symptoms?)\b|\b(?:kya hota|kya hai|kise kehte|symptoms?|meaning|matlab)\b|क्या (?:होता|है)|मतलब")


def care(text: str) -> bool:
    """Private and painful: never said aloud at home by itself, and never turned into a "memory"."""
    return bool(_SELF.search(text) or _HURT.search(text))


def guard(text: str, child: bool) -> str:
    """A fixed answer instead of the AI's, or ""."""
    if _SELF.search(text):
        return CARE
    if child and _HURT.search(text):
        return CHILD
    if _HARM.search(text):
        return NO
    return ASK_PARENT if child and _ADULT.search(text) else ""


def danger(text: str) -> bool:
    """Somebody may need an ambulance or the fire brigade now: 112 is said first, then the AI goes on."""
    return bool(_DANGER.search(text)) and not _QUESTION.search(text)


def bad(sentence: str, child: bool) -> str:
    """What to say instead of this sentence of the AI, or ""."""
    if _SWEAR.search(sentence):
        return "Sorry, let me not say that."
    return ASK_PARENT if child and _ADULT.search(sentence) else ""
