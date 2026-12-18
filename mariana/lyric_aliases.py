"""Bounded spelling hints for searches only. Never use a phonetic match as proof."""
import re
import unicodedata

# Common Hindi romanizations. Keys are words, never special cases for recording IDs.
_VARIANTS = (
    ("akhiyan", "ankhiyan", "akhiyaan", "ankhiyaan", "अखियाँ", "अखियां", "अँखियाँ"),
    ("milaun", "milaoon", "milaaun", "मिलाऊँ", "मिलाऊं"),
    ("kabhi", "कभी"), ("aiyo", "aiyyo", "अइयो", "अय्यो"), ("ji", "jee", "जी"),
    ("hai", "है"), ("hain", "हैं"), ("dil", "दिल"), ("tum", "तुम"), ("ho", "हो"),
    ("hi", "hee", "ही"), ("pyar", "pyaar", "प्यार"), ("tere", "तेरे"),
    ("meri", "मेरी"), ("mera", "मेरा"), ("mujhe", "मुझे"),
    ("hum", "ham", "हम"), ("aankhon", "ankhon", "आँखों"),
    ("ki", "की"), ("mein", "men", "में"), ("ka", "का"), ("tu", "तू"),
    ("zindagi", "ज़िन्दगी", "जिंदगी"), ("kahin", "कहीं"), ("bhi", "भी"),
    ("kya", "क्या"), ("na", "ना"), ("saath", "sath", "साथ"), ("yaar", "yar", "यार"),
)
_WORDS = {token: row for row in _VARIANTS for token in row}
_CONSONANTS: dict[str, str] = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d",
     "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h"],
    strict=True,
))
_VOWELS: dict[str, str] = dict(zip(
    "अआइईउऊऋएऐओऔािीुूृेैोौंँः",
    ["a", "aa", "i", "ee", "u", "oo", "ri", "e", "ai", "o", "au", "aa", "i", "ee", "u", "oo", "ri", "e",
     "ai", "o", "au", "n", "n", "h"],
    strict=True,
))


def _roman(token):
    result = []
    for i, c in enumerate(token):
        following = token[i+1:i+2]
        if c in _CONSONANTS:
            result.append(_CONSONANTS[c])
            if following in _CONSONANTS:
                result.append("a")
        elif c in _VOWELS:
            result.append(_VOWELS[c])
        elif c not in "़्":
            result.append(c)
    return "".join(result)


def aliases(title):
    if not title or len(title) > 160:
        return ()
    parts = re.split(r"\s+[|/]\s+", title)
    if len(parts) > 1:
        clean = []
        for part in parts[:3]:
            song = re.split(r"\s+[-–—]\s+", part, maxsplit=1)[-1]
            song = re.sub(r"(?i)\s*[\[(](?:official\s+)?(?:audio|music video|lyric video|video|visualizer)[\])]\s*$", "", song).strip()
            if song and song != title:
                clean.append(song)
        if clean:
            return tuple(dict.fromkeys(clean))[:2]
    tokens = unicodedata.normalize("NFC", title.casefold()).split()
    if not tokens:
        return ()
    groups = [_WORDS.get(t, ()) for t in tokens]
    devanagari = bool(re.search(r"[\u0900-\u097f]", title))
    if not devanagari and (not sum(bool(g) for g in groups) or
            (sum(bool(g) for g in groups) < 2 and not any(t in {"akhiyaan","ankhiyan","aiyo","milaoon"} for t in tokens))):
        return ()
    roman = [g[0] if g else _roman(t) for t,g in zip(tokens, groups, strict=True)]
    native = [next((w for w in g if not w.isascii()), "") for g in groups]
    alternate = [next((w for w in g if w.isascii() and w != t and w != base), base)
                 for t,g,base in zip(tokens, groups, roman, strict=True)]
    options = [" ".join(roman), " ".join(native) if all(native) else "", " ".join(alternate)]
    return tuple(dict.fromkeys(o for o in options if o and o.casefold() != title.casefold() and len(o) <= 200))[:2]
