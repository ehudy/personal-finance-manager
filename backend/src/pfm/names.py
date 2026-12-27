"""Names that the user types: of accounts, categories and payees.

Two names are the same if they differ only in spaces, capital letters, invisible characters, or in the shape
of a quotation mark or dash. Hebrew abbreviations, for example, are written with several kinds of marks.
"""

import unicodedata

from pfm.errors import Problem

LONGEST = 100
# Joiners change how some scripts and emoji look, so they stay in the name.
_JOINERS = "\u200c\u200d"
# Letters and signs that show nothing. NFKC turns the other Korean fillers into the second one.
_BLANK = "\u115f\u1160\u2800"
SAME_MARKS = str.maketrans(
    dict.fromkeys("\u2018\u2019\u201a\u201b\u05f3\u2032\u00b4\u0060", "'")
    | dict.fromkeys("\u201c\u201d\u201e\u201f\u05f4\u2033", '"')
    | dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u05be\u2212", "-")
)


def clean(text: str) -> str:
    """The name as it is saved and shown: one space between words, nothing invisible, no half characters."""
    unseen = {"Cc", "Cf", "Cs"}
    visible = (c for c in text if c.isspace() or c in _JOINERS or unicodedata.category(c) not in unseen)
    return " ".join(unicodedata.normalize("NFC", "".join(visible)).split())


def comparable(text: str) -> str:
    """Equal for two names that are the same. Payees are found by it, so a change needs a migration."""
    text = unicodedata.normalize("NFKC", clean(text).translate(SAME_MARKS))
    text = unicodedata.normalize("NFKC", text.casefold()).translate(SAME_MARKS)
    return clean("".join(c for c in text if c not in _JOINERS))


def required(text: str) -> str:
    """A cleaned name that is not empty and can be seen."""
    name = clean(text)
    if all(unicodedata.category(c)[0] in "MZ" or c in _BLANK for c in comparable(name)):
        raise Problem("name_missing", "Enter a name.", field="name")
    if len(name) > LONGEST:
        raise Problem("name_too_long", f"The name is longer than {LONGEST} characters.", field="name")
    return name


def quoted(name: str) -> str:
    """The name within a sentence for the user. Its invisible marks keep everything in order if the name is Hebrew."""
    return f'"\u2068{name}\u2069"'
