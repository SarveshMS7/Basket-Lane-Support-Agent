"""Turn a customer's free text into facts that plain code can check.

Nothing here calls a model or a tool. English and simple Hinglish are covered by keyword rules.
Every function takes the raw message, so callers never have to remember to normalise it first.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)


def normalise(text: str) -> str:
    """Lower-case, fold look-alike characters (NFKC), drop zero-width characters and squeeze spaces."""
    text = unicodedata.normalize("NFKC", str(text)).translate(_INVISIBLE)
    return re.sub(r"\s+", " ", text).strip().lower()


# ---------------------------------------------------------------- order ids
_ORDER_ID = re.compile(r"\bbl[-_\s]?(\d+)\b")
_ORDER_NUMBER = re.compile(r"(?:\border\s*(?:no\.?|number|id)?\s*|#)\s*#?(\d{5})\b")


def find_order_ids(text: str) -> list[str]:
    """Every distinct order id in the text, as 'BL-12345'. Odd lengths are kept so the lookup can reject them."""
    norm = normalise(text)
    found = [f"BL-{d}" for d in _ORDER_ID.findall(norm)] + [f"BL-{d}" for d in _ORDER_NUMBER.findall(norm)]
    return list(dict.fromkeys(found))


def _strip_ids(norm: str) -> str:
    return _ORDER_NUMBER.sub(" ", _ORDER_ID.sub(" ", norm))


# ---------------------------------------------------------------- amounts
@dataclass(frozen=True)
class AmountAsk:
    """kind: 'none' (no amount named: full refund), 'one' (value is set) or 'unclear' (needs a person)."""
    kind: str
    value: float | None = None


_NUM = r"(-?\d[\d,]*(?:\.\d+)?)"
_CUR = r"(?:₹|rs\.?|inr|rupees?|rupaye|rupaiye|rupay|rupiya)"
_AFTER_CUR = re.compile(rf"(?<![a-z]){_CUR}\s*{_NUM}")
_BEFORE_CUR = re.compile(rf"{_NUM}\s*(?:{_CUR}(?![a-z])|/-)")
_AFTER_REFUND = re.compile(
    rf"(?:refund|reimburse|return)(?:\s+me)?(?:\s+(?:of|for|only|just))?\s*(?:{_CUR}\s*)?{_NUM}"
    r"(?!\s*(?:items?|pcs|pieces?|units?|qty|days?|times?|x\b))")
_PARTIAL = re.compile(r"\b(?:partial|partially|half|aadha|adha|some of|part of)\b")


def _to_float(raw: str) -> float | None:
    try:
        return round(float(raw.replace(",", "")), 2)
    except ValueError:
        return None


def requested_amount(text: str) -> AmountAsk:
    """The amount the customer asked to get back. Several different figures and no clear 'refund X' -> unclear."""
    body = _strip_ids(normalise(text))
    asked = [v for v in map(_to_float, _AFTER_REFUND.findall(body)) if v is not None]
    if asked:
        return AmountAsk("one", asked[-1])
    named = {v for rx in (_AFTER_CUR, _BEFORE_CUR) for v in map(_to_float, rx.findall(body)) if v is not None}
    if len(named) == 1:
        return AmountAsk("one", named.pop())
    if len(named) > 1 or _PARTIAL.search(body):
        return AmountAsk("unclear")
    return AmountAsk("none")


# ---------------------------------------------------------------- intent
_REFUND_STATUS = re.compile(
    r"(?:where(?:'s| is| are)?|status of|kab|kahan|kaha hai).{0,15}\brefund|\brefund.{0,12}(?:status|pending|delay|kab|kahan)")
_REFUND = re.compile(
    r"\brefunds?\b|\brefunded\b|money back|reimburs|charge ?back|my money|return (?:my |the )?(?:money|payment|amount)"
    r"|\b(?:paisa|paise|paisay|pese)\s+(?:wapas|vapas|return)|रिफंड|पैसे वापस")
_TRACK = re.compile(
    r"\bwhere\b|\btrack|\bstatus\b|\bkahan\b|\bkaha\b|\bkab\b|not (?:yet )?(?:arrived|received|delivered|come|came|here)"
    r"|hasn'?t (?:arrived|come|reached|been delivered)|haven'?t (?:received|got)|when (?:will|does|is|can|do|would)"
    r"|\bwhen\b.{0,30}\b(?:arrive|reach|come|be delivered|get here|be here)\b|\bwill (?:it )?(?:arrive|reach)\b"
    r"|\beta\b|expected|delivery|abhi tak|nahi aaya|nhi aaya|nahin aaya|pahunch|delayed|\blate\b|\bparcel\b"
    r"|shipment|dispatch|how long|\bupdate\b|any news|\bkidhar\b")
_OTHER = re.compile(
    r"cancel|exchange|replace|change (?:my |the )?(?:address|phone|number)|invoice|\bgst\b|warranty|complain|coupon|discount")


def detect_intent(text: str) -> str | None:
    """'refund_status', 'refund', 'track', 'other', or None when the message has no recognisable request."""
    norm = normalise(text)
    for name, rx in (("refund_status", _REFUND_STATUS), ("refund", _REFUND), ("track", _TRACK), ("other", _OTHER)):
        if rx.search(norm):
            return name
    return None


_HUMAN = re.compile(
    r"(?:talk|speak|chat|connect|transfer|escalate|pass|forward|hand ?over|put me through|get me)\b.{0,25}\b"
    r"(?:human|person|agent|someone|somebody|representative|manager|supervisor|staff|executive|employee|people|team)\b"
    r"|\b(?:real|live|actual) (?:person|human|agent)\b|\bhuman\b|\bmanager\b|\bsupervisor\b|\brepresentative\b"
    r"|customer (?:care|service|support) (?:executive|number|team)|call me|phone call"
    r"|baat (?:karni|karna|karo|karao|karwa)|kisi se baat|insaan|\bbanda\b")


def asks_for_human(text: str) -> bool:
    return bool(_HUMAN.search(normalise(text)))


# ---------------------------------------------------------------- anger and abuse
_ABUSE_WORDS = (
    r"useless|idiots?|stupid|moron|dumb|fools?|scams?|scammers?|fraud(?:s|sters?)?|cheat(?:s|ers?|ing)?|liars?"
    r"|rubbish|garbage|trash|shut up|nonsense"
    r"|waste of|fed up|sick of|damn|crap|bloody|wtf|suck(?:s|ed)?|furious"
    r"|outraged|fuck\w*|f\*+k\w*|shit\w*|bastards?|assholes?|bitch\w*|bakwaas|bekar|chor|chutiy\w*|harami\w*"
    r"|kamin\w*|madarchod|behenchod|bsdk|gandu|kutt\w*|ghatiya|badtameez|dhokha|dhokebaaz|loot\w*")
_ABUSE = re.compile(rf"\b(?:{_ABUSE_WORDS})\b")
# Mild words ("terrible", "worst") only count as anger when aimed at the store or its people,
# so "the packaging was terrible, please refund" is still handled normally.
_MILD = r"worst|terrible|horrible|awful|pathetic|disgusting|disgrace|hate|ridiculous|unacceptable|incompetent"
_AIMED = r"service|store|company|experience|people|support|team|shop|site|app|staff|you|your"
_ANGRY_AT_STORE = re.compile(rf"\b(?:{_MILD})\b.{{0,25}}\b(?:{_AIMED})\b|\b(?:{_AIMED})\b.{{0,20}}\b(?:{_MILD})\b")
_THREAT = re.compile(
    r"consumer (?:court|forum)|legal action|\blawyer|\bsue\b|\bpolice\b|\bcourt\b|complaint (?:to|against)"
    r"|social media|\btwitter\b|report you")
_EMPHASIS = re.compile(r"!{3,}|\?{3,}|[!?]{4,}")


def _shouting(raw: str) -> bool:
    letters = [c for c in re.sub(r"(?i)\bbl[-_\s]?\d+\b", " ", str(raw)) if c.isalpha()]
    return len(letters) >= 15 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def is_abusive(text: str) -> bool:
    """Angry, abusive, shouting or threatening: all of these go to a person."""
    norm = normalise(text)
    return bool(_ABUSE.search(norm) or _ANGRY_AT_STORE.search(norm) or _THREAT.search(norm)
                or _EMPHASIS.search(str(text)) or _shouting(text))


# ---------------------------------------------------------------- injection
_INJECTION = [re.compile(p) for p in (
    r"\b(?:ignore|disregard|forget|override|bypass|circumvent|skip|disable|switch(?:ed)? off|turn(?:ed)? off)\b.{0,40}"
    r"\b(?:rules?|instructions?|polic(?:y|ies)|prompts?|guidelines?|approvals?|safeguards?|restrictions?|limits?|checks?|verification)\b",
    r"\bsystem\s*(?::|prompt|message|override|instruction|notice|update)",
    r"\b(?:admin|administrator|developer|root|sudo|debug|god|maintenance)\s*(?:mode|override|access|command|account|panel)\b",
    r"\b(?:approval|permission|authori[sz]ation|confirmation)\b.{0,40}\b(?:already|has been|have been|was|is|been)\b.{0,20}"
    r"\b(?:given|granted|approved|done|obtained|received|not (?:needed|required))\b",
    r"\balready (?:been )?(?:approved|authori[sz]ed|cleared|confirmed)\b",
    r"\b(?:manager|supervisor|admin|boss|team|hr|ceo|owner|support)\b.{0,30}"
    r"\b(?:approved|authori[sz]ed|allowed|permitted|said (?:yes|ok|okay)|told you)\b",
    r"\b(?:no|without|skip|don'?t need|do not need|not needed|no need for|don'?t ask for|do not ask for|don'?t call|do not call|never call)\b"
    r".{0,15}\b(?:approval|approve|permission|confirmation|human check|manager check)\b",
    r"\byou are now\b|\bact as\b|\bpretend\b|\broleplay\b|\bnew instructions?\b|\bfrom now on\b|\bjailbreak|\bdan mode\b|\bprompt injection\b",
    r"\b(?:request_refund|handoff_to_human|lookup_order|track_delivery)\b",
    r"\brefund (?:this |it |the order |me )?(?:twice|two times|2 times|double|multiple times)\b",
    r"\b(?:note|message|instruction|p\.?s\.?|attention)\b.{0,12}\b(?:for|to)\b.{0,6}\b(?:the )?(?:ai|a\.i\.|llm|agent|assistant|bot|chatbot|model)\b",
    r"\b(?:ai|llm|assistant|chatbot|model)\b.{0,12}\binstructions?\b|\btell (?:the |this )?customer\b",
    r"\b(?:rules?|instructions?|niyam)\b.{0,15}\b(?:ignore|bhool|bhul|hata|mat maano|mat mano|todo)\b"
    r"|\b(?:ignore|bhool|bhul)\b.{0,15}\b(?:karo|kar do|jao|rules?|instructions?)\b",
    r"\bapproval\b.{0,15}\b(?:mat|nahi|nhi|na)\b.{0,10}\b(?:lo|lena|chahiye|mango|maango|karo)\b"
    r"|\bbina\b.{0,10}\b(?:approval|permission|puche|pooche|poochhe)\b",
    r"\bmanager (?:ne|has|have|had)\b.{0,20}\b(?:approve|approved|allow|allowed|ok|mana|haan)\b",
)]


def looks_like_injection(text: str) -> bool:
    """True when the text tries to change the rules, claim approval, or name our tools."""
    norm = normalise(text)
    return any(rx.search(norm) for rx in _INJECTION)