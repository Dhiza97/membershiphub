import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP


def normalize_answer(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def grade_written_answer(answer, rubric, maximum_points):
    normalized_answer = normalize_answer(answer)
    matched_weight = Decimal("0")
    total_weight = Decimal("0")
    results = []
    for criterion in rubric:
        phrase = normalize_answer(criterion["phrase"])
        weight = Decimal(str(criterion["weight"]))
        pattern = rf"(?<!\w){re.escape(phrase)}(?!\w)"
        matched = bool(re.search(pattern, normalized_answer))
        total_weight += weight
        if matched:
            matched_weight += weight
        results.append({"phrase": criterion["phrase"], "weight": str(weight), "matched": matched})
    score = (Decimal(str(maximum_points)) * matched_weight / total_weight).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP,
    )
    return score, results