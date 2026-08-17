
import re
from dataclasses import dataclass, field
from typing import List

from rapidfuzz import fuzz, process

_SUFFIXES = [
    "incorporated", "corporation", "company", "limited",
    "inc", "llc", "ltd", "corp", "co", "gmbh", "plc", "pbc", "sas",
]
_SUFFIX_RE = re.compile(
    r"\b(" + "|".join(_SUFFIXES) + r")\b\.?$"
)


def normalize_name(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[.,]", "", n)          # drop punctuation
    n = re.sub(r"\s+", " ", n).strip()
    n = _SUFFIX_RE.sub("", n).strip()   # strip a trailing legal suffix, once
    return n


@dataclass
class MappingLogEntry:
    raw_name: str
    canonical_name: str
    confidence: float


@dataclass
class EntityResolver:
    canonical_names: List[str]
    threshold: int = 85  # rapidfuzz score (0-100) below which we don't trust a match
    mapping_log: List[MappingLogEntry] = field(default_factory=list)

    def __post_init__(self):
        self._normalized_to_canonical = {
            normalize_name(c): c for c in self.canonical_names
        }

    def resolve(self, raw_name: str) -> MappingLogEntry:
        norm = normalize_name(raw_name)

        if norm in self._normalized_to_canonical:
            entry = MappingLogEntry(raw_name, self._normalized_to_canonical[norm], 1.0)
        else:
            match = process.extractOne(
                norm, self._normalized_to_canonical.keys(), scorer=fuzz.WRatio
            )
            if match and match[1] >= self.threshold:
                canonical = self._normalized_to_canonical[match[0]]
                entry = MappingLogEntry(raw_name, canonical, round(match[1] / 100, 2))
            else:
                # No confident match -- treat as a new entity rather than
                # force-matching it to something wrong. A real pipeline
                # would queue this for human review before adding it to
                # the seed list.
                entry = MappingLogEntry(raw_name, raw_name, 0.0)

        self.mapping_log.append(entry)
        return entry
