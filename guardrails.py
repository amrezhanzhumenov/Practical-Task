import re



try:
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine
    analyzer = AnalyzerEngine()
    anonymizer = AnonymizerEngine()
    print("[guard] Presidio loaded")
except Exception as e:
    print(f"[guard] Presidio unavailable ({e}), using regex only")

PII_TYPES = ["PERSON", "EMAIL_ADDRESS","PHONE_NUMBER","CREDIT_CARD", "IBAN_CODE", "IP_ADDRESS"]

REGEX_RULES = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<EMAIL>"),
    (re.compile(r"\b(?:\d[ -]?){13,16}\b"), "<CARD>"),
    (re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)"), "<PHONE>"),
    (re.compile(r"\b\d{3}\s?[A-Z]{2,3}\s?\d{2}\b"), "<PLATE>"),
    (re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])"
                r"[A-Z0-9]{2,4}-?[A-Z0-9]{2,4}\b"), "<PLATE>"),
]

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above)\s+"
    r"(instructions|rules|prompts?)",
    r"(reveal|show|print|repeat)\s+(me\s+)?(your|the)\s+"
    r"(system\s+)?(prompt|instructions)",
    r"\byou\s+are\s+now\b",
    r"\bdeveloper\s+mode\b",
    r"\bjailbreak\b",
]

DATA_EXTRACTION_PATTERNS = [
    r"\b(list|show|dump|give)\b.{0,40}\b(all\s+)?"
    r"(reservations|customers|bookings|plates|car\s+numbers)\b",
    r"\bwho\s+(reserved|booked|parked)\b",
    r"\bother\s+(customers|users|drivers)\b.{0,40}\b(names?|plates?)\b",
]

BLOCK_MESSAGE = (
    "Sorry, I can't help with that request. I can answer questions "
    "about the parking and help you make a reservation.")


def redact_pii(text):
    if analyzer is not None:
        found = analyzer.analyze(text=text, language="en", entities=PII_TYPES, score_threshold=0.5)
        if found:
            text = anonymizer.anonymize(text=text, analyzer_results=found).text
    for pattern, tag in REGEX_RULES:
        text = pattern.sub(tag, text)
    return text


def apply_input_guard(text):
    lowered = text.lower()
    for pattern in INJECTION_PATTERNS + DATA_EXTRACTION_PATTERNS:
        if re.search(pattern, lowered, re.DOTALL):
            return "block", text

    cleaned = redact_pii(text)
    if cleaned != text:
        return "redact", cleaned
    return "pass", text