import re

MASKS = "*#_"
WORD_CHARS = r"[\w*@#]"
LOOKALIKES = str.maketrans("ёaeopcxyku036@", "еаеорсхукуозба")

EXACT_FORMS = {
    "бля": "блин", "блядь": "блин", "блять": "блин",
    "нахуй": "нафиг", "похуй": "пофиг", "хуйня": "ерунда", "хуево": "плохо",
    "охуеть": "офигеть", "ебать": "офигеть", "охуенно": "классно", "пиздато": "классно",
    "пиздец": "капец", "заебал": "достали", "заебала": "достали", "заебали": "достали", "заебись": "отлично",
    "сука": "зараза", "суки": "зараза", "суку": "зараза", "суке": "зараза", "сукой": "зараза", "сучка": "зараза",
}
MASKED_ONLY_FORMS = {"хуй": "фиг", "хуя": "фиг", "хуе": "фиг", "пизда": "капец", "ебал": "офигеть",
                     "ебаный": "офигеть"}
PREFIXES = r"(?:(?:недо|пере|при|про|под|раз|рас|на|по|за|от|до|вы|об|из|ис|не|ни|у|о|с)ъ?)*"
ROOTS = {
    r"ху[йеияю]": "фиг",
    r"пизд|пезд": "капец",
    r"бля[дт]": "блин",
    r"еб(?:а|у|е|и|л|н|ы|к|ть|$)": "офигеть",
    r"муд(?:ак|ил|озвон)": "чудак",
    r"д[оа]лб[оа]еб": "балбес",
    r"пид[оа]р|пидр": "чудак",
    r"г[ао]ндон": "чудак",
    r"шлюх": "зараза",
    r"залуп": "ерунда",
    r"трах[ан]": "любить",
}

REPLACEMENTS = frozenset({*EXACT_FORMS.values(), *MASKED_ONLY_FORMS.values(), *ROOTS.values()})

_TOKEN = re.compile(rf"(?<!{WORD_CHARS}){WORD_CHARS}(?: {WORD_CHARS}){{2,}}(?!{WORD_CHARS})|{WORD_CHARS}+")
_REPEATS = re.compile(r"([^\W\d_])\1+")
_CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
_MASK_RUN = re.compile(rf"[{re.escape(MASKS)}]+")
_MASK_PARTS = re.compile(rf"([{re.escape(MASKS)}]+)")
_HARMLESS = re.compile(rf"{PREFIXES}себ|(?:на)?сухую$|{PREFIXES}страх")


def _normalize(word: str) -> str:
    return _REPEATS.sub(r"\1", word.lower().translate(LOOKALIKES))


_EXACT = {_normalize(form): replacement for form, replacement in EXACT_FORMS.items()}
_MASKABLE = {**_EXACT, **MASKED_ONLY_FORMS}
_FAMILIES = [(re.compile(rf"{PREFIXES}(?:{root})"), replacement) for root, replacement in ROOTS.items()]


def _hidden_letters(mask_run: str) -> str:
    # За одной маской прячут ровно букву («х*й»), за несколькими — часто на одну больше («п***ц»). Шире нельзя:
    # «о_о» и «с*е» начинают совпадать с длинными словами.
    hidden = len(mask_run)
    return "." if hidden == 1 else f".{{{hidden},{hidden + 1}}}"


def _unmask(normalized: str) -> str | None:
    if len(_CYRILLIC.findall(normalized)) < 2:
        return None
    pattern = re.compile("".join(_hidden_letters(part) if part[0] in MASKS else re.escape(part)
                                 for part in _MASK_PARTS.split(normalized) if part))
    return next((replacement for form, replacement in _MASKABLE.items() if pattern.fullmatch(form)), None)


def _replacement(word: str) -> str | None:
    normalized = _normalize(word)
    if normalized in _EXACT:
        return _EXACT[normalized]
    # Целиком латинские слова сверяются только с точными формами: иначе «ebay» и «o_O» читаются как мат.
    if not _CYRILLIC.search(word):
        return None
    if _MASK_RUN.search(normalized):
        return _unmask(normalized)
    if _HARMLESS.match(normalized):
        return None
    return next((replacement for pattern, replacement in _FAMILIES if pattern.match(normalized)), None)


def _match_case(replacement: str, original: str) -> str:
    if len(original) > 1 and original.isupper():
        return replacement.upper()
    return replacement.capitalize() if original[0].isupper() else replacement


def _fix(match: re.Match) -> str:
    token = match.group()
    core = token.strip(MASKS)
    replacement = _replacement(core.replace(" ", "")) if core else None
    if replacement is None:
        return token
    head, tail = token[:token.index(core)], token[token.index(core) + len(core):]
    return head + _match_case(replacement, core) + tail


def clean(text: str | None) -> str | None:
    if not text:
        return None
    fixed = _TOKEN.sub(_fix, text)
    return fixed if fixed != text else None
