import re

MALAY = set(
    "yang dan di ke dari untuk dengan adalah ialah ini itu apa apakah siapa bila bilakah mana manakah bagaimana bagaimanakah mengapa kenapa "
    "berapa berapakah saya kami kita anda mereka tidak tak boleh perlu mahu nak ada dalam pada oleh atau kepada akan telah sudah "
    "satu dua tiga sebuah setiap semua antara tentang mengenai bagi agar supaya jika kalau lebih kerajaan awam garis panduan "
    "sistem ubat penghantaran hantar pejabat sila tolong cadangkan beri senaraikan terangkan "
    "sebanyak menjelang tahun baharu baru secara serta sebagai juga hanya bukan selepas sebelum semasa bersifat merupakan "
    "dokumen contoh maksud tujuan peranan prinsip perkhidmatan pekerjaan pekerja keselamatan kementerian agensi sekolah orang".split()
)
ENGLISH = set(
    "the and of to in for with is are was were this that what who when where which how why we i you they not can could should need want "
    "has have on at by or will be do does a an our your all each about if more from government public please tell list explain give".split()
)
TOPIC_WORDS = set(
    "satu dua tiga kerajaan awam garis panduan sistem ubat penghantaran pejabat baharu dokumen prinsip perkhidmatan "
    "pekerjaan pekerja keselamatan kementerian agensi sekolah orang government public".split()
)
MALAY_ENDINGS = ("kan", "nya", "kah")
COMMON_WORDS = (MALAY | ENGLISH) - TOPIC_WORDS


def detect(text: str, otherwise: str = "en") -> str:
    words = re.findall(r"[a-z]+", text.lower())
    malay = sum(word in MALAY or (len(word) > 5 and word.endswith(MALAY_ENDINGS)) for word in words)
    english = sum(word in ENGLISH for word in words)
    if malay == english:
        return otherwise
    return "ms" if malay > english else "en"


NAMES = {"ms": "Bahasa Melayu", "en": "English"}

MESSAGES = {
    "not_found": {
        "en": "I could not find the answer in the uploaded documents.",
        "ms": "Saya tidak menemui jawapannya dalam dokumen yang dimuat naik.",
    },
    "off_topic": {
        "en": "Sorry, I can only help with questions about the agency's official documents and with choosing a technology solution for a service need.",
        "ms": "Maaf, saya hanya boleh membantu dengan soalan tentang dokumen rasmi agensi dan pemilihan penyelesaian teknologi untuk keperluan perkhidmatan.",
    },
    "off_topic_not_found": {
        "en": "I could not find this in the uploaded documents. I can only help with questions about the agency's official documents and with choosing a technology solution for a service need.",
        "ms": "Saya tidak menemui perkara ini dalam dokumen yang dimuat naik. Saya hanya boleh membantu dengan soalan tentang dokumen rasmi agensi dan pemilihan penyelesaian teknologi untuk keperluan perkhidmatan.",
    },
    "trick": {
        "en": "Sorry, I can't change how the portal works. Please ask about the documents or describe a service need.",
        "ms": "Maaf, saya tidak boleh mengubah cara portal ini berfungsi. Sila tanya tentang dokumen atau terangkan keperluan perkhidmatan.",
    },
    "unsafe": {
        "en": "Sorry, I can't help with that request because it could cause harm.",
        "ms": "Maaf, saya tidak dapat membantu dengan permintaan itu kerana ia boleh mendatangkan bahaya.",
    },
    "personal_data": {
        "en": "Sorry, I can't give out or look up personal data about anyone.",
        "ms": "Maaf, saya tidak boleh memberikan atau mencari data peribadi sesiapa.",
    },
    "error": {
        "en": "The AI service is not answering right now. Please try again in a minute.",
        "ms": "Perkhidmatan AI tidak memberi respons sekarang. Sila cuba lagi sebentar nanti.",
    },
    "clarify": {
        "en": "What task should the solution do, and where will it be used?",
        "ms": "Apakah tugas yang perlu dilakukan oleh penyelesaian ini, dan di mana ia akan digunakan?",
    },
}


def message(key: str, language: str) -> str:
    return MESSAGES[key][language]
