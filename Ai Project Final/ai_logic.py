# ai_logic.py
from difflib import get_close_matches

def fuzzy_match(query, items):
    """Return the best fuzzy match from a list of strings."""
    if not query or not items:
        return None
    matches = get_close_matches(query.lower(), [i.lower() for i in items], n=1, cutoff=0.5)
    return matches[0] if matches else None
