"""Deterministic Devanagari / Urdu to Latin-script Hindustani conversion.

Provides ``to_roman(text, style)`` for two styles:

* ``"roman_urdu"`` - Pakistani WhatsApp-style Roman Urdu
* ``"hinglish"``   - Indian WhatsApp-style Hinglish

The converter is pure, dependency-free and never raises on odd input.
Punctuation, numbers, Latin words and mixed-script text stay intact.
English loanwords that speech models write in native script are restored
to English through a small built-in dictionary.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

VALID_STYLES = ("roman_urdu", "hinglish")
DEFAULT_STYLE = "roman_urdu"

# ---------------------------------------------------------------------------
# Word tables. Each value is (roman_urdu, hinglish).
# ---------------------------------------------------------------------------

# English words that Whisper writes in Devanagari / Urdu. Kept as English.
LOANWORDS: Dict[str, Tuple[str, str]] = {
    # Devanagari
    "मीटिंग": ("meeting", "meeting"),
    "मीटिंग्स": ("meetings", "meetings"),
    "ऑफिस": ("office", "office"),
    "ऑफ़िस": ("office", "office"),
    "प्रोजेक्ट": ("project", "project"),
    "प्रोजेक्ट्स": ("projects", "projects"),
    "लैपटॉप": ("laptop", "laptop"),
    "कंप्यूटर": ("computer", "computer"),
    "मोबाइल": ("mobile", "mobile"),
    "फोन": ("phone", "phone"),
    "फ़ोन": ("phone", "phone"),
    "ईमेल": ("email", "email"),
    "इमेल": ("email", "email"),
    "डॉक्यूमेंट": ("document", "document"),
    "डॉक्यूमेंट्स": ("documents", "documents"),
    "फाइल": ("file", "file"),
    "फ़ाइल": ("file", "file"),
    "फाइलें": ("files", "files"),
    "फाइल्स": ("files", "files"),
    "इंटरनेट": ("internet", "internet"),
    "वेबसाइट": ("website", "website"),
    "सॉफ्टवेयर": ("software", "software"),
    "हार्डवेयर": ("hardware", "hardware"),
    "एप्लिकेशन": ("application", "application"),
    "ऐप": ("app", "app"),
    "ऐप्स": ("apps", "apps"),
    "डेडलाइन": ("deadline", "deadline"),
    "रिपोर्ट": ("report", "report"),
    "क्लाइंट": ("client", "client"),
    "टीम": ("team", "team"),
    "मैनेजर": ("manager", "manager"),
    "मैसेज": ("message", "message"),
    "मैसेजेस": ("messages", "messages"),
    "व्हाट्सएप": ("WhatsApp", "WhatsApp"),
    "व्हाट्सऐप": ("WhatsApp", "WhatsApp"),
    "कॉल": ("call", "call"),
    "कैंसल": ("cancel", "cancel"),
    "सेव": ("save", "save"),
    "डिलीट": ("delete", "delete"),
    "अपडेट": ("update", "update"),
    "अपलोड": ("upload", "upload"),
    "डाउनलोड": ("download", "download"),
    "चार्ज": ("charge", "charge"),
    "बैटरी": ("battery", "battery"),
    "स्क्रीन": ("screen", "screen"),
    "कीबोर्ड": ("keyboard", "keyboard"),
    "माउस": ("mouse", "mouse"),
    "चार्जर": ("charger", "charger"),
    "इंटरव्यू": ("interview", "interview"),
    "सैलरी": ("salary", "salary"),
    "ऑर्डर": ("order", "order"),
    "डिलीवरी": ("delivery", "delivery"),
    "शॉप": ("shop", "shop"),
    "मार्केट": ("market", "market"),
    "बजट": ("budget", "budget"),
    "टिकट": ("ticket", "ticket"),
    "बुकिंग": ("booking", "booking"),
    "पासवर्ड": ("password", "password"),
    "नंबर": ("number", "number"),
    "चेक": ("check", "check"),
    "कॉफ़ी": ("coffee", "coffee"),
    "कॉफी": ("coffee", "coffee"),
    "अकाउंट": ("account", "account"),
    "बैंक": ("bank", "bank"),
    "ट्रेन": ("train", "train"),
    "फ्लाइट": ("flight", "flight"),
    "एयरपोर्ट": ("airport", "airport"),
    "होटल": ("hotel", "hotel"),
    "रेस्टोरेंट": ("restaurant", "restaurant"),
    "कार": ("car", "car"),
    "ऑटो": ("auto", "auto"),
    "डॉक्टर": ("doctor", "doctor"),
    "हॉस्पिटल": ("hospital", "hospital"),
    "मेडिसिन": ("medicine", "medicine"),
    "स्कूल": ("school", "school"),
    "कॉलेज": ("college", "college"),
    "टीचर": ("teacher", "teacher"),
    "स्टूडेंट": ("student", "student"),
    "एग्ज़ाम": ("exam", "exam"),
    "एग्जाम": ("exam", "exam"),
    "क्लास": ("class", "class"),
    "फोटो": ("photo", "photo"),
    "वीडियो": ("video", "video"),
    "टीवी": ("TV", "TV"),
    "गूगल": ("Google", "Google"),
    "यूट्यूब": ("YouTube", "YouTube"),
    "फेसबुक": ("Facebook", "Facebook"),
    "इंस्टाग्राम": ("Instagram", "Instagram"),
    "क्रेडिट": ("credit", "credit"),
    "एक्सपीरियंस": ("experience", "experience"),
    "प्रॉब्लम": ("problem", "problem"),
    "फीचर": ("feature", "feature"),
    "फीचर्स": ("features", "features"),
    "बिज़ी": ("busy", "busy"),
    "बिजी": ("busy", "busy"),
    "प्लीज़": ("please", "please"),
    "प्लीज": ("please", "please"),
    "थैंक्स": ("thanks", "thanks"),
    "सॉरी": ("sorry", "sorry"),
    "ओके": ("okay", "okay"),
    "ऑके": ("okay", "okay"),
    # Urdu script
    "میٹنگ": ("meeting", "meeting"),
    "آفس": ("office", "office"),
    "آفيس": ("office", "office"),
    "پروجیکٹ": ("project", "project"),
    "لیپٹاپ": ("laptop", "laptop"),
    "کمپیوٹر": ("computer", "computer"),
    "موبائل": ("mobile", "mobile"),
    "فون": ("phone", "phone"),
    "ایمیل": ("email", "email"),
    "فائل": ("file", "file"),
    "انٹرنیٹ": ("internet", "internet"),
    "ویبسائٹ": ("website", "website"),
    "میسج": ("message", "message"),
    "واٹسایپ": ("WhatsApp", "WhatsApp"),
    "کال": ("call", "call"),
    "ٹیم": ("team", "team"),
    "کلائنٹ": ("client", "client"),
    "رپورٹ": ("report", "report"),
    "بجٹ": ("budget", "budget"),
    "ٹکٹ": ("ticket", "ticket"),
    "ڈاکٹر": ("doctor", "doctor"),
    "اسکول": ("school", "school"),
    "کالج": ("college", "college"),
    "بینک": ("bank", "bank"),
    "اکاؤنٹ": ("account", "account"),
    "پاسورڈ": ("password", "password"),
    "فوٹو": ("photo", "photo"),
    "ویڈیو": ("video", "video"),
    "کار": ("car", "car"),
    "ٹرین": ("train", "train"),
    "ہوٹل": ("hotel", "hotel"),
}

# Common Hindustani words where the natural spelling differs per style.
STYLE_WORDS: Dict[str, Tuple[str, str]] = {
    # Devanagari
    "है": ("hai", "hai"),
    "हैं": ("hain", "hain"),
    "हूँ": ("hoon", "hoon"),
    "हूं": ("hoon", "hoon"),
    "हो": ("ho", "ho"),
    "हों": ("hon", "hon"),
    "मैं": ("main", "main"),
    "मैंने": ("maine", "maine"),
    "मुझे": ("mujhe", "mujhe"),
    "मुझको": ("mujhko", "mujhko"),
    "मेरा": ("mera", "mera"),
    "मेरी": ("meri", "meri"),
    "मेरे": ("mere", "mere"),
    "हम": ("hum", "hum"),
    "हमको": ("hamko", "hamko"),
    "हमारा": ("hamara", "hamara"),
    "हमारी": ("hamari", "hamari"),
    "हमारे": ("hamare", "hamare"),
    "तुम": ("tum", "tum"),
    "तुम्हें": ("tumhein", "tumhe"),
    "तुम्हारा": ("tumhara", "tumhara"),
    "तुम्हारी": ("tumhari", "tumhari"),
    "तुम्हारे": ("tumhare", "tumhare"),
    "आप": ("aap", "aap"),
    "आपका": ("aapka", "aapka"),
    "आपकी": ("aapki", "aapki"),
    "आपके": ("aapke", "aapke"),
    "आपको": ("aapko", "aapko"),
    "यह": ("yeh", "ye"),
    "ये": ("ye", "ye"),
    "वह": ("woh", "wo"),
    "वो": ("wo", "vo"),
    "इस": ("is", "is"),
    "उस": ("us", "us"),
    "इन": ("in", "in"),
    "उन": ("un", "un"),
    "इसको": ("isko", "isko"),
    "उसको": ("usko", "usko"),
    "इसका": ("iska", "iska"),
    "उसका": ("uska", "uska"),
    "इसकी": ("iski", "iski"),
    "उसकी": ("uski", "uski"),
    "इसके": ("iske", "iske"),
    "उसके": ("uske", "uske"),
    "इसलिए": ("isliye", "isliye"),
    "उसलिए": ("usliye", "usliye"),
    "नहीं": ("nahi", "nahi"),
    "नहिं": ("nahi", "nahi"),
    "नही": ("nahi", "nahi"),
    "ना": ("na", "na"),
    "न": ("na", "na"),
    "हाँ": ("haan", "haan"),
    "हां": ("haan", "haan"),
    "हा": ("ha", "ha"),
    "और": ("aur", "aur"),
    "या": ("ya", "ya"),
    "लेकिन": ("lekin", "lekin"),
    "मगर": ("magar", "magar"),
    "पर": ("par", "par"),
    "परंतु": ("parantu", "parantu"),
    "क्योंकि": ("kyunke", "kyunki"),
    "क्यूंकि": ("kyunke", "kyunki"),
    "कि": ("ki", "ki"),
    "के": ("ke", "ke"),
    "का": ("ka", "ka"),
    "की": ("ki", "ki"),
    "को": ("ko", "ko"),
    "से": ("se", "se"),
    "में": ("mein", "mein"),
    "तक": ("tak", "tak"),
    "ने": ("ne", "ne"),
    "कोई": ("koi", "koi"),
    "कुछ": ("kuch", "kuch"),
    "सब": ("sab", "sab"),
    "सभी": ("sabhi", "sabhi"),
    "लोग": ("log", "log"),
    "लोगों": ("logon", "logon"),
    "बहुत": ("bohat", "bahut"),
    "थोड़ा": ("thoda", "thoda"),
    "थोड़ी": ("thodi", "thodi"),
    "थोड़े": ("thode", "thode"),
    "ज़्यादा": ("zyada", "zyada"),
    "ज्यादा": ("zyada", "zyada"),
    "अच्छा": ("achha", "acha"),
    "अच्छी": ("achhi", "achi"),
    "अच्छे": ("achhe", "ache"),
    "ठीक": ("theek", "thik"),
    "फिर": ("phir", "fir"),
    "फ़िर": ("phir", "fir"),
    "सही": ("sahi", "sahi"),
    "गलत": ("galat", "galat"),
    "क्या": ("kya", "kya"),
    "क्यों": ("kyun", "kyun"),
    "क्यूँ": ("kyun", "kyun"),
    "कैसे": ("kaise", "kaise"),
    "कैसा": ("kaisa", "kaisa"),
    "कैसी": ("kaisi", "kaisi"),
    "कब": ("kab", "kab"),
    "कहाँ": ("kahan", "kahan"),
    "कहां": ("kahan", "kahan"),
    "यहाँ": ("yahan", "yahan"),
    "यहां": ("yahan", "yahan"),
    "वहाँ": ("wahan", "vahan"),
    "वहां": ("wahan", "vahan"),
    "जहाँ": ("jahan", "jahan"),
    "कितना": ("kitna", "kitna"),
    "कितने": ("kitne", "kitne"),
    "कितनी": ("kitni", "kitni"),
    "कौन": ("kaun", "kaun"),
    "कौनसा": ("kaunsa", "kaunsa"),
    "किस": ("kis", "kis"),
    "किसको": ("kisko", "kisko"),
    "किसे": ("kise", "kise"),
    "कभी": ("kabhi", "kabhi"),
    "हमेशा": ("hamesha", "hamesha"),
    "अभी": ("abhi", "abhi"),
    "आज": ("aaj", "aaj"),
    "कल": ("kal", "kal"),
    "परसों": ("parson", "parson"),
    "सुबह": ("subah", "subah"),
    "शाम": ("shaam", "sham"),
    "रात": ("raat", "raat"),
    "दोपहर": ("dopahar", "dopahar"),
    "दिन": ("din", "din"),
    "हफ्ते": ("hafte", "hafte"),
    "हफ़्ता": ("hafta", "hafta"),
    "महीने": ("mahine", "mahine"),
    "साल": ("saal", "saal"),
    "बार": ("baar", "baar"),
    "देर": ("der", "der"),
    "जल्दी": ("jaldi", "jaldi"),
    "बाद": ("baad", "baad"),
    "पहले": ("pehle", "pehle"),
    "पहली": ("pehli", "pehli"),
    "पहला": ("pehla", "pehla"),
    "आखिरी": ("aakhri", "akhri"),
    "अगला": ("agla", "agla"),
    "अगली": ("agli", "agli"),
    "अगले": ("agle", "agle"),
    "पूरा": ("poora", "pura"),
    "पूरी": ("poori", "puri"),
    "पूरे": ("poore", "pure"),
    "आधा": ("aadha", "adha"),
    "आधी": ("aadhi", "adhi"),
    "नाम": ("naam", "naam"),
    "काम": ("kaam", "kaam"),
    "बात": ("baat", "baat"),
    "बातें": ("baatein", "baatein"),
    "मतलब": ("matlab", "matlab"),
    "पता": ("pata", "pata"),
    "समझ": ("samajh", "samajh"),
    "समझना": ("samajhna", "samajhna"),
    "सोच": ("soch", "soch"),
    "देखो": ("dekho", "dekho"),
    "देखा": ("dekha", "dekha"),
    "देखना": ("dekhna", "dekhna"),
    "सुनो": ("suno", "suno"),
    "सुना": ("suna", "suna"),
    "सुनना": ("sunna", "sunna"),
    "बोलो": ("bolo", "bolo"),
    "बोला": ("bola", "bola"),
    "बोलना": ("bolna", "bolna"),
    "कहो": ("kaho", "kaho"),
    "कहा": ("kaha", "kaha"),
    "कहना": ("kehna", "kehna"),
    "कहता": ("kehta", "kehta"),
    "कहती": ("kehti", "kehti"),
    "रहा": ("raha", "raha"),
    "रही": ("rahi", "rahi"),
    "रहे": ("rahe", "rahe"),
    "रहना": ("rehna", "rehna"),
    "रहता": ("rehta", "rehta"),
    "रहती": ("rehti", "rehti"),
    "रहते": ("rehte", "rehte"),
    "बारिश": ("barish", "barish"),
    "छूट": ("chhoot", "chhut"),
    "गया": ("gaya", "gaya"),
    "गई": ("gayi", "gai"),
    "गए": ("gaye", "gaye"),
    "हुआ": ("hua", "hua"),
    "हुई": ("hui", "hui"),
    "हुए": ("hue", "hue"),
    "होगा": ("hoga", "hoga"),
    "होगी": ("hogi", "hogi"),
    "होंगे": ("honge", "honge"),
    "था": ("tha", "tha"),
    "थी": ("thi", "thi"),
    "थे": ("the", "the"),
    "करना": ("karna", "karna"),
    "करता": ("karta", "karta"),
    "करती": ("karti", "karti"),
    "करते": ("karte", "karte"),
    "करें": ("karein", "karen"),
    "करेंगे": ("karenge", "karenge"),
    "करो": ("karo", "karo"),
    "किया": ("kiya", "kiya"),
    "किये": ("kiye", "kiye"),
    "कर": ("kar", "kar"),
    "दो": ("do", "do"),
    "देना": ("dena", "dena"),
    "दिया": ("diya", "diya"),
    "दी": ("di", "di"),
    "दे": ("de", "de"),
    "लेना": ("lena", "lena"),
    "लिया": ("liya", "liya"),
    "ली": ("li", "li"),
    "जाना": ("jana", "jana"),
    "जाता": ("jata", "jata"),
    "जाती": ("jati", "jati"),
    "जाते": ("jate", "jate"),
    "जाएगा": ("jayega", "jayega"),
    "जाएगी": ("jayegi", "jayegi"),
    "जाओ": ("jao", "jao"),
    "रखो": ("rakho", "rakho"),
    "रखना": ("rakhna", "rakhna"),
    "रखा": ("rakha", "rakha"),
    "मिलना": ("milna", "milna"),
    "मिलेगा": ("milega", "milega"),
    "मिलेंगे": ("milenge", "milenge"),
    "मिलते": ("milte", "milte"),
    "चाहिए": ("chahiye", "chahiye"),
    "चाहता": ("chahta", "chahta"),
    "चाहती": ("chahti", "chahti"),
    "आता": ("aata", "aata"),
    "आते": ("aate", "aate"),
    "आना": ("aana", "aana"),
    "आओ": ("aao", "aao"),
    "आएगा": ("ayega", "ayega"),
    "आएगी": ("ayegi", "ayegi"),
    "चलो": ("chalo", "chalo"),
    "चलना": ("chalna", "chalna"),
    "चले": ("chale", "chale"),
    "चल": ("chal", "chal"),
    "रुको": ("ruko", "ruko"),
    "बताओ": ("batao", "batao"),
    "बताना": ("batana", "batana"),
    "बताया": ("bataya", "bataya"),
    "पूछो": ("poocho", "pucho"),
    "पूछा": ("poocha", "pucha"),
    "सकता": ("sakta", "sakta"),
    "सकती": ("sakti", "sakti"),
    "सकते": ("sakte", "sakte"),
    "सको": ("sako", "sako"),
    "लगता": ("lagta", "lagta"),
    "लगती": ("lagti", "lagti"),
    "लगे": ("lage", "lage"),
    "भेज": ("bhej", "bhej"),
    "भेजना": ("bhejna", "bhejna"),
    "भेजो": ("bhejo", "bhejo"),
    "भेजा": ("bheja", "bheja"),
    "ले": ("le", "le"),
    "लो": ("lo", "lo"),
    "कृपया": ("kripya", "kripya"),
    "शुक्रिया": ("shukriya", "shukriya"),
    "धन्यवाद": ("dhanyavaad", "dhanyavad"),
    "सलाम": ("salaam", "salam"),
    "हैलो": ("hello", "hello"),
    "जी": ("ji", "ji"),
    "भाई": ("bhai", "bhai"),
    "यार": ("yaar", "yaar"),
    "अहमद": ("ahmad", "ahmad"),
    "कराची": ("karachi", "karachi"),
    "लाहौर": ("lahore", "lahore"),
    "इस्लामाबाद": ("islamabad", "islamabad"),
    "पाकिस्तान": ("pakistan", "pakistan"),
    "भारत": ("bharat", "bharat"),
    "उर्दू": ("urdu", "urdu"),
    "हिंदी": ("hindi", "hindi"),
    "अंग्रेज़ी": ("angrezi", "angrezi"),
    "अंग्रेजी": ("angrezi", "angrezi"),
    "वक्त": ("waqt", "vakt"),
    "वक़्त": ("waqt", "vakt"),
    "समय": ("samay", "samay"),
    "किताब": ("kitaab", "kitab"),
    "खराब": ("kharab", "kharab"),
    "बाहर": ("bahar", "bahar"),
    "शहर": ("sheher", "shahar"),
    "पढ़ना": ("parhna", "padhna"),
    "पढ़ाई": ("parhai", "padhai"),
    "पढ़ो": ("parho", "padho"),
    "पढ़ा": ("parha", "padha"),
    "भीड़": ("bheed", "bhid"),
    "वापस": ("wapas", "vapas"),
    "वरना": ("warna", "varna"),
    "वहीं": ("wahin", "vahin"),
    "वैसे": ("waise", "vaise"),
    "वैसा": ("waisa", "vaisa"),
    "क़िस्मत": ("qismat", "kismat"),
    "ख़याल": ("khayal", "khayal"),
    "ख्याल": ("khayal", "khayal"),
    "ख़बर": ("khabar", "khabar"),
    "खबर": ("khabar", "khabar"),
    "सिर्फ़": ("sirf", "sirf"),
    "सिर्फ": ("sirf", "sirf"),
    "तो": ("to", "to"),
    "भी": ("bhi", "bhi"),
    "ही": ("hi", "hi"),
    "बिना": ("bina", "bina"),
    "साथ": ("saath", "saath"),
    "अंदर": ("andar", "andar"),
    "ऊपर": ("oopar", "upar"),
    "नीचे": ("neeche", "niche"),
    "सामने": ("saamne", "samne"),
    "पास": ("paas", "pas"),
    "दूर": ("door", "dur"),
    "धीरे": ("dheere", "dhire"),
    "ज़रूर": ("zaroor", "zarur"),
    "ज़रूरी": ("zaroori", "zaruri"),
    "जरूरी": ("zaroori", "zaruri"),
    "शायद": ("shayad", "shayad"),
    "बिल्कुल": ("bilkul", "bilkul"),
    "एकदम": ("ekdum", "ekdum"),
    "काफ़ी": ("kaafi", "kafi"),
    "काफी": ("kaafi", "kafi"),
    "कम": ("kam", "kam"),
    "सच": ("sach", "sach"),
    "झूठ": ("jhooth", "jhuth"),
    "प्यार": ("pyaar", "pyar"),
    "दिल": ("dil", "dil"),
    "ज़िंदगी": ("zindagi", "zindagi"),
    "जिंदगी": ("zindagi", "zindagi"),
    "उम्मीद": ("umeed", "umid"),
    "तकलीफ़": ("takleef", "taklif"),
    "मज़ा": ("maza", "maza"),
    "मजा": ("maza", "maza"),
    "सवाल": ("sawal", "sawal"),
    "जवाब": ("jawab", "jawab"),
    "इंतज़ार": ("intezar", "intezar"),
    "इंतजार": ("intezar", "intezar"),
    "शुरू": ("shuru", "shuru"),
    "खत्म": ("khatam", "khatam"),
    "तैयार": ("tayyar", "tayyar"),
    "कामयाब": ("kaamyab", "kamyab"),
}

# Common Urdu-script words. Whisper writes Urdu when language="ur".
URDU_WORDS: Dict[str, Tuple[str, str]] = {
    "میں": ("mein", "mein"),
    "مجھ": ("mujh", "mujh"),
    "مجھے": ("mujhe", "mujhe"),
    "مجھکو": ("mujhko", "mujhko"),
    "میرا": ("mera", "mera"),
    "میری": ("meri", "meri"),
    "میرے": ("mere", "mere"),
    "ہم": ("hum", "hum"),
    "ہمارا": ("hamara", "hamara"),
    "ہماری": ("hamari", "hamari"),
    "ہمارے": ("hamare", "hamare"),
    "تم": ("tum", "tum"),
    "تمہیں": ("tumhein", "tumhe"),
    "تمہارا": ("tumhara", "tumhara"),
    "تمہاری": ("tumhari", "tumhari"),
    "تمہارے": ("tumhare", "tumhare"),
    "آپ": ("aap", "aap"),
    "آپکا": ("aapka", "aapka"),
    "آپکی": ("aapki", "aapki"),
    "آپکے": ("aapke", "aapke"),
    "آپکو": ("aapko", "aapko"),
    "یہ": ("yeh", "ye"),
    "یہاں": ("yahan", "yahan"),
    "وہ": ("woh", "wo"),
    "وہاں": ("wahan", "vahan"),
    "اس": ("is", "is"),
    "اسے": ("ise", "ise"),
    "اسکا": ("iska", "iska"),
    "اسکی": ("iski", "iski"),
    "اسکے": ("iske", "iske"),
    "اسکو": ("isko", "isko"),
    "ان": ("in", "in"),
    "انہیں": ("unhein", "unhe"),
    "انکا": ("unka", "unka"),
    "انکی": ("unki", "unki"),
    "انکے": ("unke", "unke"),
    "ہے": ("hai", "hai"),
    "ہیں": ("hain", "hain"),
    "ہوں": ("hoon", "hoon"),
    "ہو": ("ho", "ho"),
    "ہونا": ("hona", "hona"),
    "تھا": ("tha", "tha"),
    "تھی": ("thi", "thi"),
    "تھے": ("the", "the"),
    "نہیں": ("nahi", "nahi"),
    "نہ": ("na", "na"),
    "نا": ("na", "na"),
    "ہاں": ("haan", "haan"),
    "اور": ("aur", "aur"),
    "یا": ("ya", "ya"),
    "لیکن": ("lekin", "lekin"),
    "مگر": ("magar", "magar"),
    "کیونکہ": ("kyunke", "kyunki"),
    "کہ": ("ke", "ki"),
    "کی": ("ki", "ki"),
    "کا": ("ka", "ka"),
    "کے": ("ke", "ke"),
    "کو": ("ko", "ko"),
    "سے": ("se", "se"),
    "نے": ("ne", "ne"),
    "تک": ("tak", "tak"),
    "پر": ("par", "par"),
    "کچھ": ("kuch", "kuch"),
    "سب": ("sab", "sab"),
    "کوئی": ("koi", "koi"),
    "لوگ": ("log", "log"),
    "لوگوں": ("logon", "logon"),
    "بہت": ("bohat", "bahut"),
    "تھوڑا": ("thoda", "thoda"),
    "تھوڑی": ("thodi", "thodi"),
    "زیادہ": ("zyada", "zyada"),
    "اچھا": ("achha", "acha"),
    "اچھی": ("achhi", "achi"),
    "اچھے": ("achhe", "ache"),
    "ٹھیک": ("theek", "thik"),
    "پھر": ("phir", "fir"),
    "سہی": ("sahi", "sahi"),
    "غلط": ("galat", "galat"),
    "کیا": ("kya", "kya"),
    "کیوں": ("kyun", "kyun"),
    "کیسے": ("kaise", "kaise"),
    "کیسا": ("kaisa", "kaisa"),
    "کب": ("kab", "kab"),
    "کہاں": ("kahan", "kahan"),
    "جہاں": ("jahan", "jahan"),
    "کتنا": ("kitna", "kitna"),
    "کتنے": ("kitne", "kitne"),
    "کون": ("kaun", "kaun"),
    "کس": ("kis", "kis"),
    "کبھی": ("kabhi", "kabhi"),
    "ہمیشہ": ("hamesha", "hamesha"),
    "ابھی": ("abhi", "abhi"),
    "آج": ("aaj", "aaj"),
    "کل": ("kal", "kal"),
    "صبح": ("subah", "subah"),
    "شام": ("shaam", "sham"),
    "رات": ("raat", "raat"),
    "دن": ("din", "din"),
    "سال": ("saal", "saal"),
    "بار": ("baar", "baar"),
    "دیر": ("der", "der"),
    "جلدی": ("jaldi", "jaldi"),
    "بعد": ("baad", "baad"),
    "پہلے": ("pehle", "pehle"),
    "پہلی": ("pehli", "pehli"),
    "پہلا": ("pehla", "pehla"),
    "آخری": ("aakhri", "akhri"),
    "اگلا": ("agla", "agla"),
    "اگلی": ("agli", "agli"),
    "پورا": ("poora", "pura"),
    "پوری": ("poori", "puri"),
    "نیم": ("neem", "neem"),
    "نام": ("naam", "naam"),
    "کام": ("kaam", "kaam"),
    "بات": ("baat", "baat"),
    "مطلب": ("matlab", "matlab"),
    "پتہ": ("pata", "pata"),
    "سمجھ": ("samajh", "samajh"),
    "دیکھو": ("dekho", "dekho"),
    "دیکھا": ("dekha", "dekha"),
    "سنو": ("suno", "suno"),
    "بولو": ("bolo", "bolo"),
    "کہو": ("kaho", "kaho"),
    "کہا": ("kaha", "kaha"),
    "کہنا": ("kehna", "kehna"),
    "رہا": ("raha", "raha"),
    "رہی": ("rahi", "rahi"),
    "رہے": ("rahe", "rahe"),
    "رہنا": ("rehna", "rehna"),
    "گیا": ("gaya", "gaya"),
    "گئی": ("gayi", "gai"),
    "گئے": ("gaye", "gaye"),
    "ہوا": ("hua", "hua"),
    "ہوئی": ("hui", "hui"),
    "ہوگا": ("hoga", "hoga"),
    "ہوگی": ("hogi", "hogi"),
    "کرنا": ("karna", "karna"),
    "کرتا": ("karta", "karta"),
    "کرتی": ("karti", "karti"),
    "کرتے": ("karte", "karte"),
    "کریں": ("karein", "karen"),
    "کرو": ("karo", "karo"),
    "کیا": ("kiya", "kiya"),
    "کر": ("kar", "kar"),
    "دو": ("do", "do"),
    "دینا": ("dena", "dena"),
    "دیا": ("diya", "diya"),
    "دی": ("di", "di"),
    "دے": ("de", "de"),
    "لینا": ("lena", "lena"),
    "لیا": ("liya", "liya"),
    "لی": ("li", "li"),
    "جانا": ("jana", "jana"),
    "جاتا": ("jata", "jata"),
    "جاتی": ("jati", "jati"),
    "جائے": ("jaye", "jaye"),
    "جائے گا": ("jayega", "jayega"),
    "جاؤ": ("jao", "jao"),
    "رکھو": ("rakho", "rakho"),
    "رکھنا": ("rakhna", "rakhna"),
    "ملنا": ("milna", "milna"),
    "ملیں": ("milein", "milne"),
    "ملے": ("mile", "mile"),
    "چاہیے": ("chahiye", "chahiye"),
    "چاہتا": ("chahta", "chahta"),
    "آتا": ("aata", "aata"),
    "آنا": ("aana", "aana"),
    "آؤ": ("aao", "aao"),
    "چلو": ("chalo", "chalo"),
    "چل": ("chal", "chal"),
    "بتاؤ": ("batao", "batao"),
    "بتانا": ("batana", "batana"),
    "سکتا": ("sakta", "sakta"),
    "سکتی": ("sakti", "sakti"),
    "لگتا": ("lagta", "lagta"),
    "بھیج": ("bhej", "bhej"),
    "بھیجو": ("bhejo", "bhejo"),
    "بھیجا": ("bheja", "bheja"),
    "لو": ("lo", "lo"),
    "لے": ("le", "le"),
    "شکریہ": ("shukriya", "shukriya"),
    "سلام": ("salaam", "salam"),
    "جی": ("ji", "ji"),
    "بھائی": ("bhai", "bhai"),
    "یار": ("yaar", "yaar"),
    "احمد": ("ahmad", "ahmad"),
    "لاہور": ("lahore", "lahore"),
    "اسلام آباد": ("islamabad", "islamabad"),
    "پاکستان": ("pakistan", "pakistan"),
    "وقت": ("waqt", "vakt"),
    "کتاب": ("kitaab", "kitab"),
    "خراب": ("kharab", "kharab"),
    "باہر": ("bahar", "bahar"),
    "شہر": ("sheher", "shahar"),
    "پڑھنا": ("parhna", "padhna"),
    "پڑھائی": ("parhai", "padhai"),
    "پڑھو": ("parho", "padho"),
    "بھیڑ": ("bheed", "bhid"),
    "واپس": ("wapas", "vapas"),
    "ورنہ": ("warna", "varna"),
    "ویسے": ("waise", "vaise"),
    "قسمت": ("qismat", "kismat"),
    "خیال": ("khayal", "khayal"),
    "خبر": ("khabar", "khabar"),
    "صرف": ("sirf", "sirf"),
    "تو": ("to", "to"),
    "بھی": ("bhi", "bhi"),
    "ہی": ("hi", "hi"),
    "بغیر": ("baghair", "bagair"),
    "ساتھ": ("saath", "saath"),
    "اندر": ("andar", "andar"),
    "اوپر": ("oopar", "upar"),
    "نیچے": ("neeche", "niche"),
    "سامنے": ("saamne", "samne"),
    "پاس": ("paas", "pas"),
    "دور": ("door", "dur"),
    "آہستہ": ("aahista", "ahista"),
    "ضرور": ("zaroor", "zarur"),
    "ضروری": ("zaroori", "zaruri"),
    "شاید": ("shayad", "shayad"),
    "بالکل": ("bilkul", "bilkul"),
    "کافی": ("kaafi", "kafi"),
    "کم": ("kam", "kam"),
    "سچ": ("sach", "sach"),
    "محبت": ("mohabbat", "mohabbat"),
    "دل": ("dil", "dil"),
    "زندگی": ("zindagi", "zindagi"),
    "امید": ("umeed", "umid"),
    "تکلیف": ("takleef", "taklif"),
    "مزہ": ("maza", "maza"),
    "سوال": ("sawal", "sawal"),
    "جواب": ("jawab", "jawab"),
    "انتظار": ("intezar", "intezar"),
    "شروع": ("shuru", "shuru"),
    "ختم": ("khatam", "khatam"),
    "تیار": ("tayyar", "tayyar"),
    "کمرہ": ("kamra", "kamra"),
    "دفتر": ("daftar", "daftar"),
    "گاڑی": ("gaari", "gadi"),
    "پانی": ("paani", "pani"),
    "چائے": ("chai", "chai"),
    "کھانا": ("khana", "khana"),
    "خود": ("khud", "khud"),
    "بھول": ("bhool", "bhul"),
    "یاد": ("yaad", "yad"),
    "خوش": ("khush", "khush"),
}

_WORD_MAP: Dict[str, Tuple[str, str]] = {}
_WORD_MAP.update(LOANWORDS)
_WORD_MAP.update(STYLE_WORDS)
_WORD_MAP.update(URDU_WORDS)

# ---------------------------------------------------------------------------
# Devanagari tables
# ---------------------------------------------------------------------------

_INDEPENDENT_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ॠ": "ri", "ऌ": "li", "ए": "e", "ऐ": "ai", "ओ": "o",
    "औ": "au", "ऑ": "o", "ऍ": "e", "ऎ": "e", "ऒ": "o",
}

_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "ॄ": "ri", "ॢ": "li", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ॉ": "o", "ॅ": "e", "ॆ": "e", "ॊ": "o",
}

# Base consonant mappings (without inherent vowel). Style-dependent ones are
# resolved in _consonant_latin().
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}

_NUKTA_CONSONANTS: Dict[str, Tuple[str, str]] = {
    # base+nukta -> (roman_urdu, hinglish)
    "क": ("q", "k"),
    "ख": ("kh", "kh"),
    "ग": ("gh", "gh"),
    "ज": ("z", "z"),
    "ड": ("r", "r"),
    "ढ": ("rh", "dh"),
    "फ": ("f", "f"),
    "य": ("y", "y"),
    "र": ("r", "r"),
}

_HALANT = "्"
_NUKTA = "़"
_ANUSVARA = "ं"
_CHANDRABINDU = "ँ"
_VISARGA = "ः"
_IGNORED = {"\u200c", "\u200d", "\ufe00", "\ufe01", "ऽ"}

_DEVANAGARI_DIGITS = {chr(0x0966 + i): str(i) for i in range(10)}

_DEVA_RUN = re.compile(r"[\u0900-\u0939\u093C-\u094D\u0950-\u0963\u0966-\u097F\u200c\u200d]+")
_URDU_RUN = re.compile(
    r"[\u0621-\u063A\u0640-\u064A\u0651-\u065F\u066E-\u06D3\u200c\u200d]+"
)


# ---------------------------------------------------------------------------
# Devanagari syllable engine
# ---------------------------------------------------------------------------

def _consonant_latin(base: str, has_nukta: bool, style: str) -> str:
    idx = 0 if style == "roman_urdu" else 1
    if has_nukta and base in _NUKTA_CONSONANTS:
        return _NUKTA_CONSONANTS[base][idx]
    if base == "व":
        return "w" if style == "roman_urdu" else "v"
    return _CONSONANTS[base]


def _parse_devanagari(word: str, style: str) -> List[dict]:
    """Turn a Devanagari word into a list of phonetic units."""
    chars = [c for c in word if c not in _IGNORED]
    units: List[dict] = []
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i]
        if ch == _NUKTA or ch == _HALANT:
            # Stray combining mark.
            i += 1
            continue
        if ch in _INDEPENDENT_VOWELS:
            units.append({"kind": "vowel", "text": _INDEPENDENT_VOWELS[ch]})
            i += 1
            continue
        if ch in _CONSONANTS:
            base = ch
            has_nukta = False
            j = i + 1
            if j < n and chars[j] == _NUKTA:
                has_nukta = True
                j += 1
            latin = _consonant_latin(base, has_nukta, style)
            vowel = None  # "a" = inherent schwa
            if j < n and chars[j] == _HALANT:
                vowel = ""
                j += 1
            elif j < n and chars[j] in _MATRAS:
                vowel = _MATRAS[chars[j]]
                j += 1
                if j < n and chars[j] == _NUKTA:
                    j += 1
            if vowel is None:
                vowel = "a"
            units.append({
                "kind": "cons",
                "base": latin,
                "vowel": vowel,
                "inherent": vowel == "a" and j == i + (2 if has_nukta else 1),
            })
            i = j
            continue
        if ch in _MATRAS:
            # Matra without a consonant: standalone vowel.
            units.append({"kind": "vowel", "text": _MATRAS[ch]})
            i += 1
            continue
        if ch in (_ANUSVARA, _CHANDRABINDU):
            units.append({"kind": "nasal", "text": "n"})
            i += 1
            continue
        if ch == _VISARGA:
            units.append({"kind": "vowel", "text": "h"})
            i += 1
            continue
        if ch in _DEVANAGARI_DIGITS:
            units.append({"kind": "raw", "text": _DEVANAGARI_DIGITS[ch]})
            i += 1
            continue
        # Unknown Devanagari character: keep it.
        units.append({"kind": "raw", "text": ch})
        i += 1
    return units


def _apply_schwa_deletion(units: List[dict]) -> None:
    """Drop word-final inherent 'a' and medial schwas that Hindi speech drops."""
    # Word-final consonant with inherent 'a' loses it ("नाम" -> naam).
    if units and units[-1]["kind"] == "cons" and units[-1].get("inherent"):
        units[-1]["vowel"] = ""

    # Right-to-left: a medial schwa drops when the next consonant keeps its
    # vowel (कमरा -> kamra, समझता -> samajhta, तुमने -> tumne). Word-initial
    # consonants and consonants before a dead consonant keep the schwa.
    dropped = [False] * len(units)
    for i in range(len(units) - 1, -1, -1):
        unit = units[i]
        if unit["kind"] != "cons" or not unit.get("inherent"):
            continue
        if i == 0:
            continue
        next_unit = units[i + 1] if i + 1 < len(units) else None
        if next_unit is None or next_unit["kind"] != "cons":
            continue
        next_dropped = i + 1 < len(dropped) and dropped[i + 1]
        if next_unit["vowel"] == "" or next_dropped:
            continue
        dropped[i] = True
        unit["vowel"] = ""


def _shorten_final(units: List[dict]) -> None:
    """WhatsApp-style final long vowels: meraa -> mera, betii -> beti."""
    if not units:
        return
    last = units[-1]
    if last["kind"] == "cons":
        v = last["vowel"]
        if v == "aa":
            last["vowel"] = "a"
        elif v == "ee":
            last["vowel"] = "i"
        elif v == "oo":
            last["vowel"] = "u"


def _transliterate_devanagari_word(word: str, style: str) -> str:
    units = _parse_devanagari(word, style)
    _apply_schwa_deletion(units)
    _shorten_final(units)

    out: List[str] = []
    prev_vowel = ""
    for idx, unit in enumerate(units):
        kind = unit["kind"]
        if kind == "cons":
            out.append(unit["base"])
            v = unit["vowel"]
            if v:
                # Glide: "hi" + "e" -> "hiye", "hu" + "a" -> "huwa".
                next_unit = units[idx + 1] if idx + 1 < len(units) else None
                if next_unit and next_unit["kind"] == "vowel":
                    nv = next_unit["text"]
                    if v in ("i", "ee") and nv[0] in "aeo":
                        out.append("y")
                    elif v in ("u", "oo") and nv[0] in "aeo":
                        out.append("w" if style == "roman_urdu" else "v")
                out.append(v)
                prev_vowel = v
            else:
                prev_vowel = ""
        elif kind == "vowel":
            out.append(unit["text"])
            prev_vowel = unit["text"]
        elif kind == "nasal":
            out.append("n")
        elif kind == "raw":
            out.append(unit["text"])
    result = "".join(out)
    # Future forms: karunga / dunga (not karoonga / doonga).
    if result.endswith("oonga"):
        result = result[:-5] + "unga"
    return result


# ---------------------------------------------------------------------------
# Urdu script engine (best effort, dictionary-backed)
# ---------------------------------------------------------------------------

_URDU_DIACRITICS = set("\u064B\u064C\u064D\u064E\u064F\u0650\u0652\u0653\u0654\u0655\u0670\u06D6\u06D7\u06D8\u06D9\u06DA\u06DB\u06DC\u06DF\u06E0\u06E1\u06E2\u06E3\u06E4\u06E7\u06E8\u06EA\u06EB\u06EC\u06ED")
_URDU_TATWEEL = "\u0640"

_URDU_LETTERS = {
    "ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t",
    "ث": "s", "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d",
    "ڈ": "d", "ذ": "z", "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh",
    "س": "s", "ش": "sh", "ص": "s", "ض": "z", "ط": "t", "ظ": "z",
    "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ک": "k", "ك": "k",
    "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "ہ": "h",
    "ھ": "h", "ء": "", "ؤ": "o", "ئ": "i", "ى": "i", "ئ": "i",
}
_URDU_VOWEL_LETTERS = set("اآویےىؤئ")


def _normalize_urdu(word: str) -> str:
    out = []
    for c in word:
        if c in _IGNORED or c in _URDU_DIACRITICS or c == _URDU_TATWEEL:
            continue
        if c == "ي":
            c = "ی"
        elif c == "ك":
            c = "ک"
        elif c == "ﻩ" or c == "ه":
            c = "ہ"
        out.append(c)
    return "".join(out)


def _transliterate_urdu_word(word: str, style: str) -> str:
    letters = _normalize_urdu(word)
    if not letters:
        return ""
    out: List[str] = []
    n = len(letters)
    for i, ch in enumerate(letters):
        prev_ch = letters[i - 1] if i > 0 else ""
        next_ch = letters[i + 1] if i + 1 < n else ""
        is_last = i == n - 1

        if ch == "ھ":
            # Do-chashmi he: aspiration mark for the previous consonant.
            if out:
                out[-1] = out[-1] + "h"
            else:
                out.append("h")
            continue

        if ch == "ا":
            if i == 0:
                out.append("a")
            elif next_ch == "" and not is_last:
                out.append("aa")
            elif is_last:
                out.append("aa")
            elif prev_ch in ("و", "ی"):
                out.append("a")
            else:
                out.append("aa")
            continue
        if ch == "آ":
            out.append("aa")
            continue
        if ch == "و":
            if i == 0:
                out.append("wa" if next_ch and next_ch not in _URDU_VOWEL_LETTERS else "w")
            elif is_last:
                out.append("o")
            elif next_ch in ("ا", "آ", "ے"):
                out.append("u")
            elif prev_ch in _URDU_VOWEL_LETTERS:
                out.append("w")
            elif next_ch in _URDU_VOWEL_LETTERS:
                out.append("o")
            else:
                out.append("o")
            continue
        if ch == "ی":
            if is_last:
                out.append("i")
            elif next_ch in ("ا", "آ", "و", "ے"):
                out.append("iy")
            elif prev_ch in _URDU_VOWEL_LETTERS:
                out.append("y")
            else:
                out.append("i")
            continue
        if ch == "ے":
            out.append("e")
            continue
        if ch == "ہ":
            if is_last and i > 0 and prev_ch not in _URDU_VOWEL_LETTERS and prev_ch != "ہ":
                out.append("a")
            else:
                out.append("h")
            continue
        if ch in _URDU_VOWEL_LETTERS:
            out.append(_URDU_LETTERS.get(ch, ""))
            continue
        latin = _URDU_LETTERS.get(ch)
        if latin is None:
            out.append(ch)
            continue
        out.append(latin)
        # Unvocalized script: insert a short "a" between consonant clusters.
        if next_ch and next_ch not in _URDU_VOWEL_LETTERS and next_ch != "ھ":
            if next_ch in _URDU_LETTERS and not latin.endswith(("a", "e", "i", "o", "u")):
                out.append("a")

    result = "".join(out)
    if result.endswith("aa"):
        result = result[:-1]
    elif result.endswith("ee"):
        result = result[:-1]
    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalize_style(style: Optional[str]) -> str:
    """Return a valid style; unknown or empty values fall back to roman_urdu."""
    if isinstance(style, str):
        s = style.strip().lower()
        if s in VALID_STYLES:
            return s
    return DEFAULT_STYLE


def to_roman(text: str, style: str = DEFAULT_STYLE) -> str:
    """Convert Devanagari / Urdu script text to Roman Urdu or Hinglish.

    Pure and deterministic. Punctuation, numbers, English words and any
    other characters are kept exactly as they are. Never raises on bad input.
    """
    if not text or not isinstance(text, str):
        return ""
    style = normalize_style(style)
    idx = 0 if style == "roman_urdu" else 1

    def _replace_deva(match: "re.Match[str]") -> str:
        word = match.group(0)
        cleaned = word.replace("\u200c", "").replace("\u200d", "")
        if not cleaned:
            return word
        entry = _WORD_MAP.get(cleaned)
        if entry is not None:
            return entry[idx]
        return _transliterate_devanagari_word(cleaned, style)

    def _replace_urdu(match: "re.Match[str]") -> str:
        word = match.group(0)
        cleaned = _normalize_urdu(word)
        if not cleaned:
            return word
        entry = _WORD_MAP.get(word) or _WORD_MAP.get(cleaned)
        if entry is not None:
            return entry[idx]
        return _transliterate_urdu_word(cleaned, style)

    try:
        result = _DEVA_RUN.sub(_replace_deva, text)
        result = _URDU_RUN.sub(_replace_urdu, result)
        return result
    except Exception:
        # Never break dictation because of an unusual character.
        return text
