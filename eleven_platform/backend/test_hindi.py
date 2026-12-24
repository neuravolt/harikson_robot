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
print("all Hindi checks passed")
