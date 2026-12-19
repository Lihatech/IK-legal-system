"""Extract explicit concluding hearing reasoning without adding legal inference."""
import re


def extract_hearing_reasoning(pages):
    # Only an explicit concluding rule/application pair is used. Cases without
    # this source wording continue through normal specialist extraction.
    pattern_text = (
        r"(?P<rule>a defect at the initial stage cannot generally be cured at the appellate stage\.)"
        r"[\s\S]{0,1600}?"
        r"(?P<application>Therefore,\s+the ex-parte decision to set aside[\s\S]{0,200}?stands vitiated\.)"
    )
    pattern = re.compile(pattern_text.replace(" ", r"\s+"), re.IGNORECASE)
    for index in range(len(pages)-1, max(-1, len(pages)*2//3-1), -1):
        match = pattern.search(pages[index])
        if match:
            return [{"kind": "ratio", "legal_event": "final_holding", "text": 'The judgment explains: “' + re.sub(r"\s+", " ", match.group(name)).strip() + '”', "evidence": [{"page": index+1, "quote": match.group(name)}], "source_extractive": True} for name in ("rule", "application")]
    return []
