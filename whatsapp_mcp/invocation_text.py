"""Shared trigger grammar for the isolated archive reader and responder routes."""
import re

MAX_INSTRUCTION = 4096
STEER_PAGE = 64


def command(text, names):
    text = text.strip()
    for name in sorted(names,key=len,reverse=True):
        name = name.strip()
        if name and text[:len(name)].casefold()==name.casefold() and text[len(name):len(name)+1] in (' ', ',', ':'):
            return text[len(name):].lstrip(' ,:').strip()
    return ''


def parse(text, names):
    match = re.fullmatch(r'(?:הסט|steer)\s+(.+)', command(text,names), re.I | re.S | re.ASCII)
    return (match[1].strip() or None) if match else None


def group_request(text, names):
    """Route candidate group texts. The assistant evaluates intent before calling."""
    body = command(text, names)
    return bool(re.search(r'קבוצ|\bgroups?\b|\d@g\.us\b', body, re.I))


def add_request(text, names):
    """Distinguish explicit additions from group creation on the same owner tool."""
    body = command(text, names)
    return bool(re.match(r'(?:(?:can you|could you|please|בבקשה|נא|תוכל|תוכלי)[, ]+){0,2}(?:add|להוסיף|תוסיף|תוסיפי|הוסף|הוסיפי|לצרף|צרף|צרפי|תצרף|תצרפי)\b',
                         body, re.I))
