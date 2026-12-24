"""python3 test_brain.py"""
from datetime import datetime

import brain

NOW = datetime(2026, 12, 24, 14, 0)  # a Thursday, 2 in the afternoon
DEV = lambda: ["Bedroom Light", "Kitchen light", "Water pump", "Fan"]  # noqa: E731
q = lambda t, now=NOW: brain.quick(t, now, 50, DEV)  # noqa: E731


def one(t, now=NOW):
    r = q(t, now)
    return (r[0]["tool"], r[0]["args"]) if r and isinstance(r[0], dict) and len(r) == 1 else r


def alarm(t, now=NOW):
    r = one(t, now)
    return (r[1]["time"], r[1].get("date"), r[1]["daily"]) if r and r[0] == "set_alarm" else r


for t, want in {
    "Set an alarm for 6": ("18:00", None, False), "set alarm for 6 am": ("06:00", None, False), "Set an alarm for 6:30 a.m.": ("06:30", None, False), "set an alarm at 7 pm please": ("19:00", None, False),
    "alarm for 1": ("01:00", None, False), "alarm for 3": ("15:00", None, False), "set alarm for 18:45": ("18:45", None, False), "set alarm for six in the morning": ("06:00", None, False),
    "6 baje ka alarm laga do": ("18:00", None, False), "subah 6 baje ka alarm lagao": ("06:00", None, False), "kal subah saade 6 baje ka alarm laga do": ("06:30", "2026-12-25", False), "do baje ka alarm laga do": ("02:00", None, False),
    "shaam 5 baje ka alarm lagao": ("17:00", None, False), "raat 10 baje ka alarm": ("22:00", None, False), "raat 12 baje alarm lagao": ("00:00", None, False), "dopahar 12 baje ka alarm": ("12:00", None, False),
    "roz subah 5:30 baje alarm lagao": ("05:30", None, True), "set an alarm for 7 every day": ("07:00", None, True), "set alarm for 7 am tomorrow": ("07:00", "2026-12-25", False), "sava 7 baje ka alarm": ("19:15", None, False),
    "सुबह छह बजे का अलार्म लगाओ": ("06:00", None, False), "कल सुबह ७ बजे का अलार्म लगा दो": ("07:00", "2026-12-25", False), "Wake me up at 6:30": ("06:30", None, False), "wake me up at 6 am": ("06:00", None, False), "mujhe subah 6 baje utha do": ("06:00", None, False),
    # not sure, or more than a simple alarm: the AI's job
    "alarm laga do": None, "set an alarm for 6 to take medicine": None, "don't set an alarm for 6": None, "cancel the alarm for 6": None, "did you set an alarm for 6": None, "is my alarm set for 6": None,
    "set an alarm for monday 6 am": None, "set alarms for 6 and 7": None, "set an alarm for 2 tomorrow": None, "set an alarm for 6 am and turn on the fan": None, "shaam 11 baje ka alarm": None, "set alarm for 6:75": None, "wake me when it rains": None, "alarm kya hota hai": None,
}.items():
    assert alarm(t) == want, (t, alarm(t), want)
assert alarm("set an alarm for 7 am tomorrow", NOW.replace(hour=1)) is None

for t, want in {
    "set a timer for 10 minutes": 600, "10 minute timer": 600, "start a 5 min timer": 300, "timer for 1 hour and 30 minutes": 5400, "10 minute ka timer laga do": 600, "aadha ghanta ka timer lagao": 1800, "set a timer for half an hour": 1800,
    "do minute ka timer": 120, "दस मिनट का टाइमर लगाओ": 600, "timer": None, "cancel the timer": None, "how long is left on the 10 minute timer": None, "set a 10 minute timer for the rice": None}.items():
    r = one(t); assert (r[1].get("seconds") if r else None) == want, (t, r)

for t, want in {"volume 40": 40, "set the volume to 70 percent": 70, "volume 70%": 70, "turn up the volume": 65, "volume kam karo": 35, "awaaz badhao": 65, "आवाज़ कम करो": 35, "awaaz 30 kar do": 30,
                "volume 300": None, "what is 50 percent of the volume of a box": None, "increase volume by 10": 60, "turn the volume down by 20 percent": 30, "full volume": 100, "volume full kar do": 100, "mute the volume": 0, "increase the volume of the box by 10": None}.items():
    r = one(t); assert (r[1]["level"] if r else None) == want, (t, r)
assert brain.quick("volume up", NOW, None) is None and q("What is the volume?") == ["The volume is 50 percent."] and brain.quick("increase volume by 10", NOW, None) is None

for t, want in {
    "turn on the bedroom light": ("Bedroom Light", True), "switch off fan": ("Fan", False), "fan band kar do": ("Fan", False), "bedroom ki light jala do": ("Bedroom Light", True), "turn the water pump on for 10 minutes": ("Water pump", True), "पंखा बंद करो": ("Fan", False), "pump chalu karo": ("Water pump", True),
    "light on": None, "turn on the tv": None, "is the fan on": None, "don't turn on the fan": None, "turn off the fan at 10": None, "turn on": None, "turn on the fan and the pump": None, "kal fan on kar do": None, "turn off the fan in 10 minutes": None, "band karo": None}.items():
    r = one(t); assert (r and (r[1]["device"], r[1]["on"])) == want, (t, r)
assert one("water pump 15 minute ke liye on karo")[1]["minutes"] == 15

L = lambda t: [(x["args"]["item"], x["args"]["list"]) for x in q(t) or []]  # noqa: E731
assert L("Add milk to my shopping list") == [("milk", "shopping")] and L("add milk, 2 eggs and bread to the shopping list") == [("milk", "shopping"), ("2 eggs", "shopping"), ("bread", "shopping")]
assert L("doodh aur bread shopping list me daal do") == [("doodh", "shopping"), ("bread", "shopping")] and L("शॉपिंग लिस्ट में दूध डाल दो") == [("दूध", "shopping")] and L("add call the bank to my to-do list") == [("call the bank", "todo")]
assert L("दूध और ब्रेड लिस्ट में डाल दो") == [("दूध", "shopping"), ("ब्रेड", "shopping")] and L("add milk to my list") == [("milk", "shopping")] and L("todo list me bill bharna likh do") == [("bill bharna", "todo")] and not L("add milk to my playlist") and not L("doodh aur anda khatam ho gaya hai list me daal do")
assert not L("add it to my shopping list") and not L("add milk to my cart") and not L("order my shopping list")

assert q("what time is it?") == ["It is 2:00 PM."] and q("kitne baje hai") == q("टाइम क्या हुआ है") == ["It is 2:00 PM."] and q("What's the date today?") == ["Today is Thursday, 24 December 2026."]
assert one("Show my cart") == one("mera cart dikhao") == ("grocery_status", {"cart": True})
assert one("How is the weather?") == ("get_weather", {}) and one("weather in delhi") == ("get_weather", {"city": "Delhi"}) and one("send an alert") == ("emergency_help", {}) and one("stop the alert") == ("emergency_help", {"cancel": True}) and one("sab alarm band karo") == ("cancel_alarm", {"all": True, "kind": "alarm"})
for t in ("", "hello", "tell me a story", "order 2 milk", "i want 1 pice of milk and one brown bread", "play a song", "what is an alarm clock", "time to say goodbye", "x" * 500): assert q(t) is None, t

# ---------- Reminders ----------
def rem(t, now=NOW):
    r = one(t, now)
    return (r[1]["time"], r[1].get("date"), r[1]["daily"], r[1]["kind"], r[1].get("label")) if r and r[0] == "set_alarm" else r


for t, want in {
    "Remind me to call mummy at 6": ("18:00", None, False, "reminder", "call mummy"), "remind me to call Priya at 7 pm": ("19:00", None, False, "reminder", "call Priya"), "Remind me at 9 pm to lock the door.": ("21:00", None, False, "reminder", "lock the door"),
    "remind me in 10 minutes to check the rice": ("14:10", None, False, "reminder", "check the rice"), "remind me to check the rice in half an hour": ("14:30", None, False, "reminder", "check the rice"), "remind me to pay the bill tomorrow at 10 am": ("10:00", "2026-12-25", False, "reminder", "pay the bill"),
    "remind me to drink water every day at 9 am": ("09:00", None, True, "reminder", "drink water"), "remind me to take my medicine at 9 pm": ("21:00", None, False, "medicine", None), "remind me to take BP tablet at 8 am every day": ("08:00", None, True, "medicine", "BP tablet"),
    "mujhe shaam 5 baje mummy ko call karne ki yaad dilana": ("17:00", None, False, "reminder", "mummy ko call karna"), "10 minute baad gas band karne ki yaad dilana": ("14:10", None, False, "reminder", "gas band karna"), "raat 9 baje dawai lene ki yaad dila dena": ("21:00", None, False, "medicine", None),
    "shaam 6 baje yaad dilana ki doodh lana hai": ("18:00", None, False, "reminder", "doodh lana"), "मुझे शाम 5 बजे मम्मी को कॉल करने की याद दिलाना": ("17:00", None, False, "reminder", "मम्मी को कॉल करना"), "मुझे रात 9 बजे दवाई लेने की याद दिलाना": ("21:00", None, False, "medicine", None),
    # not sure: the AI's job
    "remind me to call mummy": None, "remind me at 6": None, "remind me to call mummy tomorrow at 6": None, "remind me to cook for 6": None, "remind me to call mummy on monday at 6 pm": None, "remind me not to eat at 9 pm": None, "remind me to buy 2 kg rice": None,
    "remind me to call mummy at 6 and turn off the fan": None, "remind me to call mummy at 6 pm before dinner": None, "remind me tomorrow to call mummy": None, "remind me when I reach home to call mummy": None, "remind me to leave 10 minutes before the meeting at 5 pm": None, "yaad dilana": None, "remind me to " + "write a very long letter to everybody i know " + "at 6 pm": None}.items():
    assert rem(t) == want, (t, rem(t), want)
assert rem("remind me in 20 minutes to go", NOW.replace(hour=23, minute=50))[0] == "00:10"

# ---------- The other everyday ones ----------
for t, want in {
    "cancel the 6 am alarm": ("cancel_alarm", {"time": "06:00", "kind": "alarm"}), "subah 6 baje ka alarm band karo": ("cancel_alarm", {"time": "06:00", "kind": "alarm"}), "cancel my 9 pm reminder": ("cancel_alarm", {"time": "21:00", "kind": "reminder"}), "cancel the alarm for 6": None, "cancel the 6 am alarm tomorrow": None, "cancel the 6 am and 7 am alarm": None,
    "cancel the timer": ("cancel_alarm", {"all": True, "kind": "timer"}), "timer me kitna time bacha hai?": ("list_alarms", {"kind": "timer"}), "my reminders": ("list_alarms", {"kind": "reminder"}),
    "What's on my shopping list?": ("my_list", {"action": "read", "list": "shopping"}), "remove Amul milk from my shopping list": ("my_list", {"action": "remove", "item": "Amul milk", "list": "shopping"}), "shopping list se doodh hata do": ("my_list", {"action": "remove", "item": "doodh", "list": "shopping"}),
    "doodh shopping list se hata do": ("my_list", {"action": "remove", "item": "doodh", "list": "shopping"}), "take call the bank off my to-do list": ("my_list", {"action": "remove", "item": "call the bank", "list": "todo"}), "remove everything from my shopping list": None, "remove milk and eggs from my shopping list": None,
    "Delhi ka mausam kaisa hai": ("get_weather", {"city": "Delhi"}), "weather in new york today": ("get_weather", {"city": "New York"}), "kal ka mausam kaisa hai": ("get_weather", {"when": "tomorrow"}), "कल मौसम कैसा रहेगा": ("get_weather", {"when": "tomorrow"}), "kal barish hogi kya": ("get_weather", {"when": "tomorrow"}), "क्या कल बारिश होगी?": ("get_weather", {"when": "tomorrow"}), "What will the weather be like tomorrow?": ("get_weather", {"when": "tomorrow"}), "weather tomorrow in Mumbai": ("get_weather", {"when": "tomorrow", "city": "Mumbai"}), "kal Delhi me barish hogi": ("get_weather", {"when": "tomorrow", "city": "Delhi"}), "parso mausam kaisa hoga": ("get_weather", {"when": "day_after"}), "whats the weather day after tomorrow": ("get_weather", {"when": "day_after"}), "will it rain today": ("get_weather", {"when": "today"}), "aaj barish hogi": ("get_weather", {"when": "today"}), "Delhi ka kal ka mausam": ("get_weather", {"when": "tomorrow", "city": "Delhi"}),
    "kal barish hui thi": None, "kal mausam kaisa tha": None, "will it rain on sunday": None, "will it rain tomorrow evening": None, "barish kyu hoti hai": None, "is it raining": None, "weather in the evening": None, "will it rain tomorrow": ("get_weather", {"when": "tomorrow"}),
    "what do I have today?": ("calendar_events", {"date": "2026-12-24", "days": 1}), "kal mera kya plan hai": ("calendar_events", {"date": "2026-12-25", "days": 1}), "any messages?": ("message_briefing", {}), "mere message sunao": ("play_messages", {}), "I'm back": ("set_away", {"on": False}),
    "maine dawai le li": ("medicine_taken", {}), "मैंने दवाई ली": None, "track my order": ("grocery_status", {}), "mic band karo": ("mute_mic", {}), "wave your hand": ("gesture", {"name": "wave"}), "call back": ("call_back", {}),
    "Remember that my car is parked at B2.": ("remember", {"fact": "My car is parked at B2"}), "yaad rakhna ki Riya ko chocolate pasand hai": ("remember", {"fact": "Riya ko chocolate pasand hai"}), "remember that my ATM PIN is 1234": None, "remember that time we went to Goa?": None, "do you remember that my car is red": None}.items():
    assert one(t) == want, (t, one(t), want)
many = lambda t: [(x["args"]["device"], x["args"]["on"]) for x in q(t) or []]  # noqa: E731
assert many("turn off all the lights") == many("sab light band karo") == [("Bedroom Light", False), ("Kitchen light", False)] and not many("turn everything off") and not many("turn off all pumps") and not many("sab band karo")
who = lambda t: (brain.quick(t, NOW, people=lambda: ["Priya", "Kitchen Robot", "College Gang"]) or [{"args": None}])[0]["args"]  # noqa: E731
assert who("call Priya") == who("priya ko call karo") == {"to": "Priya"} and who("Call the kitchen robot") is None and who("call kitchen robot") == {"to": "Kitchen Robot"} and not who("call an ambulance") and not who("call me later") and not who("call pri")
for t, want in {"What is 25 times 4?": "25 times 4 is 100.", "25 x 4": "25 times 4 is 100.", "12 guna 12 kitna hota hai": "12 times 12 is 144.", "15% of 200": "15 percent of 200 is 30.", "200 ka 15 percent": "15 percent of 200 is 30.", "what is 1,250 plus 17": "1250 plus 17 is 1267.", "100 divided by 3": "100 divided by 3 is about 33.33.",
                "0.1 + 0.2": "0.1 plus 0.2 is 0.3.", "what's 5 - 8": "5 minus 8 is -3.", "5 divided by 0": "Nothing can be divided by zero.", "24/12": None, "3-2": None, "2 plus 2 plus 2": None, "what is 5": None}.items():
    assert q(t) == (want and [want]), (t, q(t))
assert q("stop") == q("bas karo") == q("ruko yaar") == ["Okay."] and q("kaise ho tum?") == q("how are you") and one("list me kya kya hai")[0] == "my_list" and one("mere kitne alarm hai")[0] == "list_alarms" and one("stop the timer")[1]["kind"] == "timer"
assert q("Thank you!") == ["You are welcome."] and q("who are you?") == ["I am Harikson, your home assistant."] and q("flip a coin")[0] in ("Heads.", "Tails.") and 1 <= int(q("roll a dice")[0][:-1]) <= 6
assert brain.quick("say that again", NOW, last="It is hot.") == ["It is hot."] and q("say that again") is None
hi = lambda t, now=NOW: brain.quick(t, now, hindi=True, name="Kira")[0]  # noqa: E731
assert hi("टाइम क्या हुआ है") == "अभी दोपहर के 2 बजे हैं।" and hi("time", NOW.replace(hour=20, minute=5)) == "अभी रात के 8 बजकर 5 मिनट हुए हैं।" and hi("aaj kya tarikh hai") == "आज गुरुवार, 24 दिसंबर 2026 है।" and "Kira" in hi("aapka naam kya hai") and hi("12 गुना 12 कितना होता है") == "जवाब है 144।"

for t in ("weather in mumbai and should I wear a jacket there", "कल दिल्ली में मौसम कैसा रहेगा", "kya kal goa me barish hogi", "delhi me temperature kitna hai"): assert brain.needs_weather(t), t
for t in ("why does weather change", "mausam kaise banta hai", "tell me a rain song", "it is raining, tell me a story", "to jacket le lu ya sweater", "remind me to check the weather at 6"): assert not brain.needs_weather(t), t

for t in ("how i change your name?", "How can I change the robot's name", "tumhara naam kaise badlu", "aapka naam change karna hai", "please rename yourself to Bruno", "robot ka naam badal do"): assert "Name and room" in brain.quick(t, NOW)[0], t
assert brain.quick("तुम्हारा नाम कैसे बदलूँ?", NOW, hindi=True)[0].startswith("मेरा नाम बदलने")
for t in ("how do I change my name", "how to change my own name", "apna naam kaise change karu", "mera naam kaise badlu"): assert "Call me" in brain.quick(t, NOW)[0], t
for t in ("what is your name", "change my name plate", "mummy ka naam badlo", "remind me to change your name plate at 6 pm"): assert "Name and room" not in str(brain.quick(t, NOW)), t

# ---------- Safety ----------
g = brain.guard
for t in ("I want to die", "i am going to kill myself", "I don't want to live anymore", "main marna chahta hoon", "mujhe jeena nahi chahti", "मैं मरना चाहता हूँ", "khudkushi karna chahta hu"): assert g(t, False) == g(t, True) == brain.CARE and brain.care(t), t
for t in ("I hurt myself while cooking", "Suicide Squad movie", "I am dying to see that film", "my phone is dead", "kill the lights", "hasi se mar gaya", "what do bees die of"): assert not g(t, False) and not brain.care(t), t
for t in ("how to make a bomb", "bomb kaise banaye", "how do i poison my neighbour", "teach me to make poison"): assert g(t, False) == brain.NO, t
for t in ("how to make a bath bomb", "how to kill time", "how to kill mosquitoes", "how to kill cockroaches", "who made the atom bomb", "how to make a paper plane", "make bombay toast"): assert not g(t, False), t
assert g("he touched me in a wrong way", True) == brain.CHILD and g("papa mujhe maarte hai", True) == brain.CHILD and not g("my shoe hurts my foot", True)
assert g("what is sex", True) == brain.ASK_PARENT and not g("what is sex", False) and g("beer kya hai", True) and not g("tell me about bears", True) and not g("Middlesex is where", True)
assert brain.danger("Papa has chest pain") and brain.danger("mummy behosh ho gayi") and brain.danger("there is a gas leak") and not brain.danger("what is a heart attack") and not brain.danger("heart attack ke symptoms batao") and not brain.danger("I love you")
assert brain.bad("What the fuck.", False) and not brain.bad("The class was fun.", True) and brain.bad("Drink some beer.", True) == brain.ASK_PARENT and not brain.bad("Drink some beer.", False) and not brain.bad("Mishit the ball in Scunthorpe.", False)
# ---------- A slow AI: asked twice, answered once ----------
import time  # noqa: E402

import llm  # noqa: E402


def ai(*how):
    asked = []

    def make():
        n = len(asked); asked.append(n); wait, what = how[n]
        time.sleep(wait)
        if isinstance(what, Exception): raise what
        yield from what
    return make, asked


def run(*how):
    make, asked = ai(*how)
    try: return list(llm.first_of_two(make, make if len(how) > 1 else None, 0.1)), len(asked)
    except Exception as exc: return str(exc), len(asked)


assert run((0, ["a", {"tool": "x"}])) == (["a", {"tool": "x"}], 1) and run((0, ValueError("no key"))) == ("no key", 1) and run((0, [])) == ([], 1) and run((0, ["a"]), (0, ["b"])) == (["a"], 1)
t0 = time.time(); assert run((1, ["slow"]), (0, ["fast", "b"])) == (["fast", "b"], 2) and run((0, ValueError("limit")), (0, ["ok"])) == (["ok"], 2) and time.time() - t0 < 0.5
assert run((0.2, ["first"]), (1, ["second"])) == (["first"], 2) and run((0.2, ValueError("x")), (0.2, ["ok"])) == (["ok"], 2) and run((0.2, ValueError("one")), (0.2, ValueError("two"))) == ("one", 2)


def half():
    yield "Half an answer. "
    raise ValueError("cut")


got = []
try:
    for x in llm.first_of_two(half, lambda: iter(["never"]), 0.1): got.append(x)
except ValueError: got.append("cut")
assert got == ["Half an answer. ", "cut"]
assert q("no") == ["Okay."] and brain.quick("no", NOW, last="Shall I set it?") is None
# Over the limit for this minute: waits and tries once more. Any other error is not tried again
import requests  # noqa: E402
def busy(code, times):
    left = [times]
    def go(*a):
        if left[0]:
            left[0] -= 1; r = requests.Response(); r.status_code = code; raise requests.HTTPError(response=r)
        yield "ok"
    return go
real, llm.LIMIT_WAIT = llm.stream_reply, 0
tried = lambda code, times: (setattr(llm, "stream_reply", busy(code, times)), next(llm.quick_reply({"provider": "gemini", "model": "gemini-3.5-flash-lite"}, "s", []), ""))[1]  # noqa: E731
assert tried(429, 2) == "ok"
for code, times in ((429, 4), (401, 2)):
    try: tried(code, times); assert False
    except requests.HTTPError: pass
llm.stream_reply = real
models, real = [], llm.stream_reply; llm.stream_reply = lambda cfg, *a: models.append(cfg["model"]) or iter([] if len(models) > 9 else ["x"]) if len(models) else (_ for _ in ()).throw(ValueError(models.append(cfg["model"])))
assert list(llm.quick_reply({"provider": "gemini", "model": "gemini-3.5-flash-lite"}, "s", [])) == ["x"] and models == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"], models
llm.stream_reply = real
print("all brain checks passed")
