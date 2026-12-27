"""
Take private details out of an address before it is published.

The street address and tower stay. Numbers of one home (apartment, garage, storage room,
registry) and anything that reaches a person (phone, email, link) do not.
"""

import re

_PRIVATE = re.compile(
    r"""
    \S+@\S+                                    # email
  | (?:https?://|www\.)\S+                     # link
  | (?<![a-z])(?:cel(?:ular)?|tel(?:[eé]fono)?|whatsapp)(?![a-z])
    [\s.:#+()-]*\d[\d\s.()-]*
  | (?<!\d)(?:\+?57[\s.-]?)?3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)   # mobile
  | \d{7,}                                     # any other long number
    # one home's number; "9AP 501" has no space before the word
  | (?<![a-z])(?:apartamentos?|aptos?|apts?|ap|apartaestudio|garajes?
        |parqueaderos?|dep[oó]sitos?|dep|gja?|unidad|matr[ií]cula)(?![a-z])
    [\s.:#°º()-]*(?:(?:no?|d[uú]plex)(?![a-z])[\s.:#-]*)?\d+[a-z]?(?:\s*(?:,|y|-)\s*\d+[a-z]?)*\)?
    """,
    re.IGNORECASE | re.VERBOSE,
)
# A home's number with no word of its own: after a tower ("Torre 9 - 501"),
# before one ("501 Torre 9") or after the door number ("# 45 - 12 501").
_UNNAMED = (
    re.compile(
        r"(?<![a-z])((?:torre|to|interior|int|bloque|bl)(?![a-z])[\s.:#-]*"
        r"(?:\d{1,2}(?!\d)|[a-z](?![a-z])))[\s.,:(-]+\d{3,4}[a-z]?(?!\w)\)?",
        re.IGNORECASE,
    ),
    re.compile(
        r"()(?<![\w#-])\d{3,4}(?=\s+(?:torre|interior|int)(?![a-z])\s*\d)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(#\s*\d+[a-z]?\s*-\s*\d+[a-z]?)[\s,(-]+\d{3,4}(?!\w)\)?",
        re.IGNORECASE,
    ),
)


def scrub_address(address: str | None) -> str | None:
    if address is None:
        return None
    cleaned = _PRIVATE.sub(" ", address)
    for pattern in _UNNAMED:
        cleaned = pattern.sub(r"\1 ", cleaned)
    cleaned = re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s+", " ", cleaned))
    cleaned = re.sub(r"([,;])(?:\s*[,;])+", r"\1", cleaned).strip(" ,;.-#")
    return cleaned or None
