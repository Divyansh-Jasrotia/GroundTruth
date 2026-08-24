"""Multilingual phrasings for the synthetic demand corpus (S3).

Not district-specific: this is keyed by language, and each district config chooses which
languages it expects. Spec section 3 requires nothing district-specific in src/.

Every phrase carries an English gloss and a baseline severity. Because the generator knows
which phrase it picked, it also knows the true category, language and severity of every
message it emits - which is what turns this corpus into S4's labelled golden set for free.

TRANSLATION CAVEAT: the Telugu set was read and passed by a native speaker on 2026-08-23.
Marathi and Hindi have NOT been reviewed. They are ordinary civic-complaint phrasings, not
idiomatic regional speech. Before showing Pune on camera, get a speaker of each language to
read them - a judge who speaks Marathi will notice awkward phrasing faster than they will
notice a good ranking algorithm.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundtruth.contracts import DemandCategory


@dataclass(frozen=True)
class Phrase:
    text: str
    gloss: str
    severity: int  # baseline 1-5; the generator jitters this


C = DemandCategory

PHRASES: dict[str, dict[DemandCategory, tuple[Phrase, ...]]] = {
    # ---------------------------------------------------------------- Marathi
    "mr": {
        C.DRAINAGE: (
            Phrase("आमच्या रस्त्यावर गटार नाही, दर पावसाळ्यात पाणी साचते",
                   "no drainage on our street, water collects every monsoon", 4),
            Phrase("पावसाळ्यात संपूर्ण गल्ली पाण्याखाली जाते",
                   "the whole lane goes under water during the monsoon", 5),
            Phrase("नाली तुंबली आहे, खूप दुर्गंधी येते",
                   "the drain is blocked and it smells badly", 3),
            Phrase("गटाराचे पाणी घरात शिरते, मुले आजारी पडतात",
                   "drain water enters the house, the children fall ill", 5),
        ),
        C.WATER_SUPPLY: (
            Phrase("तीन दिवसांपासून नळाला पाणी आलेले नाही",
                   "there has been no tap water for three days", 4),
            Phrase("पाणी आठवड्यातून फक्त दोनदा येते",
                   "water comes only twice a week", 3),
            Phrase("नळाचे पाणी गढूळ येते, पिण्यायोग्य नाही",
                   "the tap water is muddy and not drinkable", 5),
        ),
        C.ROAD: (
            Phrase("रस्त्यावर मोठे खड्डे आहेत, अपघात होतात",
                   "there are big potholes on the road, accidents happen", 4),
            Phrase("शाळेजवळचा रस्ता खराब आहे, मुलांसाठी धोकादायक",
                   "the road near the school is bad, dangerous for children", 4),
            Phrase("रस्ता अजून बांधलेला नाही, फक्त माती आहे",
                   "the road is still not built, it is only mud", 3),
        ),
        C.SANITATION: (
            Phrase("कचरा आठवड्यापासून उचलला नाही",
                   "the garbage has not been collected for a week", 3),
            Phrase("सार्वजनिक शौचालय बंद आहे",
                   "the public toilet is closed", 4),
        ),
        C.STREET_LIGHTING: (
            Phrase("रस्त्यावरचे दिवे महिनाभर बंद आहेत",
                   "the street lights have been off for a month", 3),
            Phrase("अंधारात चालणे असुरक्षित वाटते, विशेषतः महिलांना",
                   "walking in the dark feels unsafe, especially for women", 4),
        ),
        C.HEALTH: (
            Phrase("जवळच्या दवाखान्यात डॉक्टर नसतात",
                   "there is no doctor at the nearby clinic", 4),
        ),
    },
    # ---------------------------------------------------------------- Hindi
    "hi": {
        C.DRAINAGE: (
            Phrase("बारिश में पूरा मोहल्ला डूब जाता है, नाली बनवाइए",
                   "the whole neighbourhood floods in the rain, please build a drain", 5),
            Phrase("नाली जाम है, गंदा पानी सड़क पर बहता है",
                   "the drain is clogged, dirty water flows on the road", 4),
            Phrase("हर साल बरसात में यही हाल होता है, कोई सुनता नहीं",
                   "it is the same every monsoon and nobody listens", 4),
        ),
        C.WATER_SUPPLY: (
            Phrase("नल में पानी नहीं आ रहा, टैंकर भी नहीं आता",
                   "no water in the tap and no tanker comes either", 5),
            Phrase("पानी हफ्ते में सिर्फ दो बार आता है",
                   "water comes only twice a week", 3),
            Phrase("पानी में बदबू आती है",
                   "the water smells", 4),
        ),
        C.ROAD: (
            Phrase("सड़क पर बड़े गड्ढे हैं, रोज़ कोई गिरता है",
                   "there are big potholes, someone falls every day", 4),
            Phrase("सड़क कच्ची है, बारिश में कीचड़ हो जाता है",
                   "the road is unpaved and turns to mud in the rain", 3),
        ),
        C.SANITATION: (
            Phrase("कूड़ा हफ्तों से नहीं उठाया गया",
                   "the garbage has not been collected for weeks", 4),
            Phrase("खुले में कचरा जलाया जाता है",
                   "garbage is burned in the open", 3),
        ),
        C.STREET_LIGHTING: (
            Phrase("गली की लाइटें खराब हैं",
                   "the street lights are broken", 2),
            Phrase("अंधेरे में चलना असुरक्षित है",
                   "it is unsafe to walk in the dark", 3),
        ),
        C.HEALTH: (
            Phrase("अस्पताल बहुत दूर है, एम्बुलेंस नहीं आती",
                   "the hospital is far and no ambulance comes", 5),
        ),
    },
    # ---------------------------------------------------------------- English
    "en": {
        C.DRAINAGE: (
            Phrase("there is no drainage on our street and it floods every monsoon",
                   "there is no drainage on our street and it floods every monsoon", 4),
            Phrase("the storm drain has been blocked for months, sewage is on the road",
                   "the storm drain has been blocked for months, sewage is on the road", 5),
        ),
        C.WATER_SUPPLY: (
            Phrase("no piped water for four days now",
                   "no piped water for four days now", 4),
            Phrase("water pressure is so low the tap barely runs",
                   "water pressure is so low the tap barely runs", 3),
        ),
        C.ROAD: (
            Phrase("the road near the school has huge potholes, unsafe for children",
                   "the road near the school has huge potholes, unsafe for children", 4),
            Phrase("this stretch was dug up months ago and never resurfaced",
                   "this stretch was dug up months ago and never resurfaced", 3),
        ),
        C.SANITATION: (
            Phrase("garbage has been piling up at the corner for two weeks",
                   "garbage has been piling up at the corner for two weeks", 3),
        ),
        C.STREET_LIGHTING: (
            Phrase("street lights on this lane have not worked since last year",
                   "street lights on this lane have not worked since last year", 3),
        ),
        C.HEALTH: (
            Phrase("the primary health centre has no staff after 2pm",
                   "the primary health centre has no staff after 2pm", 4),
        ),
    },
    # ---------------------------------------------------------------- Tamil
    "ta": {
        C.DRAINAGE: (
            Phrase("எங்கள் தெருவில் வடிகால் இல்லை, மழைக்காலத்தில் தண்ணீர் தேங்குகிறது",
                   "there is no drain on our street, water stagnates in the rainy season", 4),
            Phrase("கழிவுநீர் சாலையில் ஓடுகிறது",
                   "sewage flows on the road", 5),
        ),
        C.WATER_SUPPLY: (
            Phrase("குடிநீர் நான்கு நாட்களாக வரவில்லை",
                   "there has been no drinking water for four days", 4),
            Phrase("தண்ணீர் லாரி வாரத்திற்கு ஒருமுறை மட்டுமே வருகிறது",
                   "the water lorry comes only once a week", 3),
        ),
        C.ROAD: (
            Phrase("சாலையில் பெரிய குழிகள் உள்ளன",
                   "there are big potholes on the road", 4),
        ),
        C.SANITATION: (
            Phrase("குப்பை பல நாட்களாக அள்ளப்படவில்லை",
                   "the garbage has not been cleared for many days", 3),
        ),
        C.STREET_LIGHTING: (
            Phrase("தெரு விளக்குகள் எரியவில்லை",
                   "the street lights are not working", 3),
        ),
        C.HEALTH: (
            Phrase("ஆரம்ப சுகாதார நிலையத்தில் மருத்துவர் இல்லை",
                   "there is no doctor at the primary health centre", 4),
        ),
    },
    # ---------------------------------------------------------------- Bengali
    "bn": {
        C.DRAINAGE: (
            Phrase("আমাদের রাস্তায় নর্দমা নেই, বর্ষায় জল জমে যায়",
                   "there is no drain on our street, water logs during the monsoon", 4),
            Phrase("নর্দমা বন্ধ, নোংরা জল রাস্তায় বইছে",
                   "the drain is blocked, dirty water flows on the road", 5),
        ),
        C.WATER_SUPPLY: (
            Phrase("কলে জল আসছে না তিন দিন ধরে",
                   "no water in the tap for three days", 4),
            Phrase("জল শুধু ভোরবেলা এক ঘণ্টা আসে",
                   "water comes only for an hour at dawn", 3),
        ),
        C.ROAD: (
            Phrase("রাস্তায় বড় গর্ত, প্রতিদিন দুর্ঘটনা হয়",
                   "big potholes on the road, accidents happen daily", 4),
            Phrase("রাস্তা কাঁচা, বর্ষায় কাদা হয়ে যায়",
                   "the road is unpaved and turns to mud in the monsoon", 3),
        ),
        C.SANITATION: (
            Phrase("আবর্জনা সপ্তাহখানেক ধরে পড়ে আছে",
                   "the garbage has been lying there for about a week", 3),
        ),
        C.STREET_LIGHTING: (
            Phrase("রাস্তার আলো অনেকদিন ধরে জ্বলে না",
                   "the street lights have not been on for a long time", 3),
        ),
        C.HEALTH: (
            Phrase("স্বাস্থ্যকেন্দ্রে ওষুধ পাওয়া যায় না",
                   "medicines are not available at the health centre", 4),
        ),
    },
    # ---------------------------------------------------------------- Telugu
    # Added for the Nalgonda demo constituency (Telangana). RURAL phrasing on purpose:
    # Nalgonda's works are village link roads and mandal-level services, not city drains, so
    # "our village has no proper road" is the shape a real complaint takes here.
    # Reviewed and passed by a native Telugu speaker on 2026-08-23 (PROGRESS.md, honesty debt 5).
    "te": {
        C.DRAINAGE: (
            Phrase("మా వీధిలో మురుగు కాలువ లేదు, ప్రతి వర్షానికి నీరు నిలుస్తుంది",
                   "there is no drain in our street, water collects with every rain", 4),
            Phrase("కాలువ పూడుకుపోయింది, చాలా దుర్వాసన వస్తోంది",
                   "the drain is silted up and it smells badly", 3),
            Phrase("వర్షం పడితే ఇళ్లలోకి నీరు వస్తుంది",
                   "when it rains the water comes into the houses", 5),
        ),
        C.WATER_SUPPLY: (
            Phrase("మూడు రోజులుగా నల్లా నీరు రావడం లేదు",
                   "there has been no tap water for three days", 4),
            Phrase("వారానికి రెండుసార్లు మాత్రమే నీరు వస్తుంది",
                   "water comes only twice a week", 3),
            Phrase("నల్లా నీరు మురికిగా ఉంది, తాగడానికి పనికిరాదు",
                   "the tap water is dirty and not fit to drink", 5),
        ),
        C.ROAD: (
            Phrase("రోడ్డు మీద పెద్ద గుంతలు ఉన్నాయి, ప్రమాదాలు జరుగుతున్నాయి",
                   "there are big potholes on the road and accidents happen", 4),
            Phrase("మా గ్రామానికి సరైన రోడ్డు లేదు, మట్టి దారి మాత్రమే ఉంది",
                   "our village has no proper road, only a mud track", 4),
            Phrase("పాఠశాల దగ్గర రోడ్డు పాడైంది, పిల్లలకు ప్రమాదం",
                   "the road near the school is damaged, dangerous for the children", 4),
        ),
        C.SANITATION: (
            Phrase("చెత్తను వారాలుగా తీయడం లేదు",
                   "the rubbish has not been cleared for weeks", 3),
            Phrase("మా వీధిలో చెత్త కుప్పలు పేరుకుపోయాయి",
                   "heaps of rubbish have piled up in our street", 4),
            Phrase("మరుగుదొడ్లు లేవు, బహిరంగ మలవిసర్జన సమస్యగా ఉంది",
                   "there are no toilets and open defecation is a problem", 4),
        ),
        C.STREET_LIGHTING: (
            Phrase("వీధి దీపాలు చాలా నెలలుగా వెలగడం లేదు",
                   "the street lights have not come on for many months", 3),
            Phrase("రాత్రి పూట చీకటిగా ఉంటుంది, ఆడవాళ్లకు భయంగా ఉంది",
                   "it is dark at night and women feel unsafe", 4),
            Phrase("మా వీధిలో ఒక్క దీపం కూడా లేదు",
                   "there is not a single light in our street", 3),
        ),
        C.HEALTH: (
            Phrase("ఆరోగ్య కేంద్రంలో వైద్యుడు ఉండటం లేదు",
                   "there is no doctor at the health centre", 4),
            Phrase("దగ్గరలో ఆసుపత్రి లేదు, చాలా దూరం వెళ్లాలి",
                   "there is no hospital nearby, we have to travel a long way", 4),
            Phrase("ఆరోగ్య కేంద్రంలో మందులు దొరకడం లేదు",
                   "medicines are not available at the health centre", 3),
        ),
    },
}

SUPPORTED_LANGUAGES: tuple[str, ...] = tuple(PHRASES)


def phrases_for(language: str, category: DemandCategory) -> tuple[Phrase, ...]:
    """Phrasings for a language and category, falling back across languages if absent.

    A district config may legitimately list a language for which we have no phrasing of a
    given category. Falling back to another language is wrong - it would put Bengali text in
    a Tamil district. Falling back to English is the honest option: it is widely used in
    Indian civic complaints and it does not misrepresent the speaker.
    """
    bank = PHRASES.get(language)
    if bank and category in bank:
        return bank[category]
    english = PHRASES["en"]
    if category in english:
        return english[category]
    return english[C.DRAINAGE]


def coverage() -> dict[str, int]:
    """How many phrasings exist per language. Used by the corpus tests."""
    return {lang: sum(len(v) for v in cats.values()) for lang, cats in PHRASES.items()}
