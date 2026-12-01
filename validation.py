"""Input validation and safe display helpers for BookNest."""

import argparse
from datetime import date
import re

import database

MAX_SQLITE_INTEGER = 2**63 - 1

DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")

def nonempty_text(text):
    """Trim surrounding whitespace and require printable text on one line."""
    text = text.strip()
    if not text:
        raise argparse.ArgumentTypeError("value cannot be blank")
    if not text.isprintable():
        raise argparse.ArgumentTypeError("use printable text on one line")
    return text

def email_address(text):
    """Check the basic name@example.com form of an email address."""
    email = nonempty_text(text)
    error_message = "use an email address like name@example.com"
    try:
        name, domain = database.email_parts(email)
    except UnicodeError as error:
        raise argparse.ArgumentTypeError(error_message) from error
    domain_parts = domain.split(".")
    name_symbols = ".!#$%&'*+-/=?^_`{|}~"
    if (
        not name
        or name.startswith(".")
        or name.endswith(".")
        or ".." in name
        or any(not (character.isalnum() or character in name_symbols) for character in name)
        or len(domain_parts) < 2
        or any(not DOMAIN_LABEL.fullmatch(part) for part in domain_parts)
    ):
        raise argparse.ArgumentTypeError(error_message)
    return email

def copy_count(text):
    """Parse a nonnegative integer that SQLite can store."""
    try:
        count = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("copy count must be a whole number") from error
    if not 0 <= count <= MAX_SQLITE_INTEGER:
        raise argparse.ArgumentTypeError(
            f"copy count must be between 0 and {MAX_SQLITE_INTEGER}"
        )
    return count

def positive_id(text):
    """Parse a positive record ID that SQLite can store."""
    try:
        record_id = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("ID must be a positive whole number") from error
    if not 1 <= record_id <= MAX_SQLITE_INTEGER:
        raise argparse.ArgumentTypeError(f"ID must be between 1 and {MAX_SQLITE_INTEGER}")
    return record_id

def parse_borrow_date(text):
    """Parse a calendar date written as YYYY-MM-DD."""
    try:
        borrow_date = date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use a valid date in YYYY-MM-DD format") from error
    if borrow_date.isoformat() != text:
        raise argparse.ArgumentTypeError("use a valid date in YYYY-MM-DD format")
    return borrow_date

def display_text(text):
    """Keep existing records printable even if older input allowed control characters."""
    return "".join(character if character.isprintable() else " " for character in text)

