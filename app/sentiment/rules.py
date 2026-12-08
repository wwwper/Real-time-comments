import re

POSITIVE = (
    "很好",
    "真好",
    "良好",
    "好用",
    "满意",
    "顺畅",
    "顺利",
    "感谢",
    "谢谢",
    "喜欢",
    "推荐",
    "方便",
    "便捷",
    "清晰",
    "高效",
    "节省",
    "改进",
    "改善",
    "稳定",
    "及时",
    "解决了",
    "更快",
    "优秀",
    "不错",
    "赞",
    "很好用",
    "体验好",
    "好",
)
NEGATIVE = (
    "不稳定",
    "不满意",
    "不好用",
    "不方便",
    "打不开",
    "不能用",
    "无法",
    "失败",
    "很差",
    "太差",
    "糟糕",
    "失望",
    "拖延",
    "拖了",
    "拖慢",
    "卡顿",
    "崩溃",
    "麻烦",
    "难用",
    "很慢",
    "太慢",
    "重复填写",
    "闪退",
    "不合理",
    "出错",
    "差",
)
EN_POSITIVE = (
    "great",
    "excellent",
    "love",
    "helpful",
    "good",
    "smooth",
    "better",
    "improved",
    "thanks",
    "thank you",
)
EN_NEGATIVE = (
    "bad",
    "poor",
    "terrible",
    "slow",
    "broken",
    "fail",
    "fails",
    "failing",
    "failure",
    "frustrating",
    "unreliable",
    "crash",
    "crashes",
    "difficult",
)
WORDS = {**dict.fromkeys(POSITIVE + EN_POSITIVE, 1), **dict.fromkeys(NEGATIVE + EN_NEGATIVE, -1)}
CN = "|".join(sorted(POSITIVE + NEGATIVE, key=len, reverse=True))
EN = "|".join(sorted(EN_POSITIVE + EN_NEGATIVE, key=len, reverse=True))
TERMS = re.compile(f"(?:{CN})|(?:\\b(?:{EN})\\b)")
NEGATION = re.compile(
    r"(?:并未|不是|没有|从未|并不|不太|很不|不够|未|没|不|not\s+|never\s+|no\s+)(?:很|太|够|再|very\s+)?$"
)
INTENSITY = re.compile(r"(?:非常|特别|极其|十分|really\s+|extremely\s+)$")
CHINESE = re.compile(r"[\u3400-\u9fff]")


def signal(content):
    text = content.casefold()
    score = 0
    previous_end = 0
    for match in TERMS.finditer(text):
        prefix = text[max(previous_end, match.start() - 18) : match.start()]
        weight = WORDS[match.group()]
        if NEGATION.search(prefix):
            weight = -weight
        if INTENSITY.search(prefix):
            weight *= 2
        score += weight
        previous_end = match.end()
    return score


def rule_label(content):
    score = signal(content)
    if score > 0:
        return "positive"
    if score < 0:
        return "negative"
    return "neutral"


def choose_label(content, probabilities):
    ranked = sorted(probabilities, key=probabilities.get, reverse=True)
    best, next_best = ranked[:2]
    probability = probabilities[best]
    if (
        best == "neutral"
        or probability < 0.65
        or probability - probabilities[next_best] < 0.15
        or not any(character.isalpha() for character in content)
    ):
        return "neutral"
    # In the calibration sample, factual Chinese announcements often scored 0.65–0.80 positive.
    if best == "positive" and probability < 0.80 and CHINESE.search(content) and signal(content) <= 0:
        return "neutral"
    return best
