"""python3 test_hindi.py"""
import re

import brain
import hindi
import server
import swiggy

for en, hi in {
    "Alarm set for 6:00 AM tomorrow.": "कल सुबह 6 बजे का अलार्म लग गया।", "Alarm set for 6:30 AM every Monday, Wednesday.": "हर सोमवार और बुधवार सुबह 6:30 बजे का अलार्म लग गया।", "Alarm set for 7:00 AM every day.": "रोज़ सुबह 7 बजे का अलार्म लग गया।",
    "Alarm set for 12:00 AM today.": "आज रात 12 बजे का अलार्म लग गया।", "Alarm set for 12:00 PM Friday January 1.": "शुक्रवार, 1 जनवरी को दोपहर 12 बजे का अलार्म लग गया।",
    "I will remind you at 5:00 PM tomorrow: dentist jana.": "कल शाम 5 बजे याद दिलाया जाएगा: dentist jana।", "I will remind you to call mummy at 6:00 PM today.": "आज शाम 6 बजे याद दिलाया जाएगा: call mummy।",
    "I will ask you about BP tablet at 9:00 PM today, until you have taken it.": "आज रात 9 बजे BP tablet के लिए पूछा जाएगा, जब तक आप ले नहीं लेते।", "Timer set for 1 hour 30 minutes.": "1 घंटा 30 मिनट का टाइमर लग गया।",
    "Changed: Alarm is now at 6:30 AM tomorrow.": "बदल दिया: अलार्म अब कल सुबह 6:30 बजे है।",
    "You have 2: dentist jana at 5:00 PM tomorrow, 10 minutes timer, 9 minutes 5 seconds left.": "कुल 2 हैं: dentist jana कल शाम 5 बजे, 10 मिनट का टाइमर, 9 मिनट 5 सेकंड बाकी।",
    "You have 1 tomorrow: Meeting with Ravi at 4 PM.": "कल आपका 1 काम है: Meeting with Ravi शाम 4 बजे।", "Saved: Meeting with Ravi tomorrow at 4 PM. I will remind you 30 minutes before.": "लिख लिया: Meeting with Ravi कल शाम 4 बजे। 30 मिनट पहले याद दिलाया जाएगा।",
    "Your shopping list has 2: दूध, ब्रेड.": "शॉपिंग लिस्ट में 2 चीज़ें हैं: दूध, ब्रेड।", "Cancelled. Alarm set for 6:30 AM tomorrow.": "हटा दिया। कल सुबह 6:30 बजे का अलार्म लग गया।", "Your calendar is free tomorrow.": "कल आपका कैलेंडर खाली है।",
    "Tomorrow in Pune: partly cloudy, 16 to 27 degrees Celsius. Rain is unlikely, the chance is 8 percent.": "कल Pune में: हल्के बादल, 16 से 27 डिग्री। बारिश की उम्मीद कम है, 8 प्रतिशत।",
    "In Delhi, it is currently -2 degrees Celsius with Smoke.": "In Delhi, it is currently -2 degrees Celsius with Smoke.", "Hello there. नमस्ते।": "Hello there. नमस्ते।", "": "", "Fan is off.": "Fan बंद है।"}.items():
    want = hi
    if "-2" in en: want = "Delhi में अभी -2 डिग्री है, धुआँ।"  # frost in the hills
    assert hindi.say(en) == want, (en, hindi.say(en))
# What is said about safety and money is all there
for t in (brain.CARE, brain.CHILD, brain.NO, brain.ASK_PARENT, brain.CALL_112, server.AI_DOWN, server.KEPT, swiggy.CARE, server.receptionist_says("Ravi")):
    assert not re.search(r"\b(?:the|you|is|are|now|please)\b", hindi.say(t), re.I), hindi.say(t)
assert "14416" in hindi.say(brain.CARE) and "112" in hindi.say(brain.CARE) and "1098" in hindi.say(brain.CHILD)
o = {"items": [{"quantity": 2, "name": "Amul Milk 500 ml", "own": False}, {"quantity": 1, "name": "Bread", "own": True}], "total": 107, "missing": ["Kinley"], "note": "", "stop": "", "address": "Home, 12 M.G. Road"}
assert hindi.say(swiggy.ask(o)) == f"Instamart से: 2 Amul Milk 500 ml। कार्ट में पहले से: 1 Bread। कुल {swiggy.money(107)}। Kinley नहीं मिला। पैसे सामान मिलने पर देने हैं, पता Home, 12 M.G. Road। क्या ऑर्डर कर दूँ?", hindi.say(swiggy.ask(o))
assert server.spoken("Cancelled.", {"tts_voice": "hi-IN-SwaraNeural"}) == "हटा दिया।" and server.spoken("Cancelled.", {"tts_voice": "en-IN-NeerjaNeural"}) == "Cancelled."
# What the robot says by itself, and reunions
for en, hi in {
    "Attention! Your alarm for Alarm is ringing now.": "अलार्म बज रहा है।", "Attention! Your reminder for call mummy is ringing now.": "याद दिलाना था: call mummy।", "Attention! Your timer for 10 minutes timer is ringing now.": "10 मिनट का टाइमर पूरा हो गया।",
    "It is time for BP tablet. Tell me when you have taken it.": "BP tablet का समय हो गया है। लेने के बाद मुझे बताइए।", "Reminder, in 30 minutes: Puja.": "Puja, 30 मिनट में शुरू है।", "Reminder, Puja today at 6 PM.": "याद दिलाना था: Puja आज शाम 6 बजे।",
    "Good morning, Ravi! You have 2 reminders today. You have 1 new message. Say play my messages. How can I help?": "सुप्रभात, Ravi! आज 2 रिमाइंडर हैं। आपका 1 नया मैसेज है। सुनने के लिए कहिए, मेरे मैसेज सुनाओ। बताइए, क्या मदद चाहिए?",
    "Call from Priya. Say answer, or say decline.": "Priya की कॉल है। उठाने के लिए हाँ कहिए, काटने के लिए नहीं।", "Neha, how did your goals go today? This week you finished 3 of 5.": "Neha, आज आपके लक्ष्य कैसे रहे? इस हफ़्ते 5 में से 3 पूरे हुए।",
    "Today: gym, done, call bank, open.": "आज: gym: हो गया, call bank: बाकी।", "Saved: Mummy ka birthday on Friday March 5, every year. I will remind you that morning.": "लिख लिया: Mummy ka birthday शुक्रवार, 5 मार्च को, हर साल। उस सुबह याद दिलाया जाएगा।",
    "Removed Yoga tomorrow at 6 AM, and every week after it.": "हटा दिया: Yoga कल सुबह 6 बजे, और उसके बाद हर हफ़्ते वाले भी।",
    "I asked 3 people in College Gang to vote: Friday 15 January or Saturday 16 January. Voting is open for a week.": "College Gang में 3 लोगों से वोट माँगा है: शुक्रवार, 15 जनवरी या शनिवार, 16 जनवरी। वोट एक हफ़्ते तक दे सकते हैं।",
    "For the Gang reunion in Goa: Friday 15 January has 2 votes, Saturday 16 January has 1 vote. Friday 15 January is leading. 2 still to vote.": "Goa में Gang के मिलने के लिए: शुक्रवार, 15 जनवरी को 2 वोट, शनिवार, 16 जनवरी को 1 वोट। शुक्रवार, 15 जनवरी सबसे आगे है। 2 लोगों का वोट बाकी है।",
    "Done. Gang reunion in Goa on Friday 15 January at 17:00. I told everyone and will remind you all the evening before.": "तय हो गया। Gang का मिलना Goa में, शुक्रवार, 15 जनवरी शाम 5 बजे। सबको बता दिया, और एक शाम पहले सबको याद दिलाया जाएगा।",
    # a person's own words stay as they are
    "Message from Ravi: Cancelled. Timer set for 5 minutes.": "Ravi का मैसेज: Cancelled. Timer set for 5 minutes.", "Message from Ravi in College Gang: Dinner at 8": "College Gang से Ravi का मैसेज: Dinner at 8",
    "A photo from Neha, March 2024. Cancelled.": "Neha की फ़ोटो, मार्च 2024। Cancelled.", "On December 5 you said: Alarm set. Okay. And I answered: Okay.": "5 दिसंबर को आपने कहा था: Alarm set. Okay। और जवाब था: Okay.",
}.items():
    assert hindi.say(en) == hi, (en, hindi.say(en))
assert "मिलने का प्लान बन रहा है" in hindi.say("Message from Ravi in Gang: I am planning a reunion in Goa for Gang: Friday 15 January or Saturday 16 January. To vote, tell your robot which day suits you, or use the app.")
import ast  # noqa: E402
import time  # noqa: E402
t0 = time.time(); [hindi.say("Reunion for the big family in Goa. " * 25 + "on: at, in? ") for _ in range(5)]; assert time.time() - t0 < 1, "slow"
# Every fixed sentence our tools can say has its Hindi: a new one in English is caught here
FUNCS = {"do_tool", "answer_which", "answer_order", "order_tool", "goals_tool", "reunion_tool", "send_robot_message", "start_call", "call_again", "calendar_tool", "event_tool", "profile_refuses", "call_turn", "sos_tick"}
left = set()
for fn in ast.walk(ast.parse(open(server.__file__).read())):
    if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef) and fn.name in FUNCS:
        parts = {id(v) for n in ast.walk(fn) if isinstance(n, ast.JoinedStr) for v in n.values} | {id(fn.body[0].value) if isinstance(fn.body[0], ast.Expr) else 0}
        for n in ast.walk(fn):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in parts and re.fullmatch(r"[A-Z][^{}%]* [^{}%]*[.?!]", n.value) and re.search(r"\b(?:the|you|your|is|are|to|not|I|it)\b", hindi.say(n.value)):
                left.add(n.value)
left -= {"Answer on your robot or in the app.", "Someone at your robot asked for groceries. Open to see it and decide.", "Tap to say you are on it."}  # on the phone, in English like the app
assert not left, left
# The robot itself: alarms, calls and messages come out in the language of its voice, a person's typed words unchanged
import asyncio  # noqa: E402
from unittest import mock  # noqa: E402
heard = []


async def _tts(text, voice=""): heard.append(text); return b"x"
async def _turn(*a, **k): pass
for voice in ("hi-IN-SwaraNeural", "en-IN-NeerjaNeural"):
    with mock.patch.multiple(server, tts_pcm_async=_tts, send_pcm_turn=_turn), mock.patch.object(server.db, "get_tenant_by_id", lambda t: {"tts_voice": voice}), \
            mock.patch.dict(server.ACTIVE_DEVICES, {"R": {"ws": None, "state": {"tenant_id": "t", "device_id": "R"}}}):
        for text, own in (("Attention! Your alarm for Alarm is ringing now.", False), ("Cancelled.", True)):
            asyncio.run(server.push_tts_to_device("R", text, as_is=own))
assert heard == ["अलार्म बज रहा है।", "Cancelled.", "Attention! Your alarm for Alarm is ringing now.", "Cancelled."], heard
# Hindi letters with an English voice: that voice is silent, so the Hindi one of the same kind speaks. A dropped connection is tried once more
import speech  # noqa: E402
used, drop = [], [0]


class _Edge:
    def __init__(self, text, voice, **k): used.append(voice)
    async def stream(self):
        if drop[0]: drop[0] -= 1; raise ConnectionError
        yield {"type": "audio", "data": b"x"}


async def _voice(text, voice): return b"".join([c async for c in speech._edge_mp3(text, voice)])
with mock.patch.object(speech.edge_tts, "Communicate", _Edge):
    for text, voice in (("मैं ठीक हूँ", "en-IN-NeerjaNeural"), ("Hello, आपका alarm", "en-IN-PrabhatNeural"), ("I am fine", "en-IN-NeerjaNeural"), ("मैं ठीक हूँ", "hi-IN-MadhurNeural")): assert asyncio.run(_voice(text, voice)) == b"x"
    assert used == ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural", "en-IN-NeerjaNeural", "hi-IN-MadhurNeural"], used
    drop[0] = 1; assert asyncio.run(_voice("Hello", "en-IN-NeerjaNeural")) == b"x"
    drop[0] = 2
    try: asyncio.run(_voice("Hello", "en-IN-NeerjaNeural")); assert False
    except ConnectionError: pass
print("all Hindi checks passed")
