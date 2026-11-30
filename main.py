"""Run BookNest commands from the terminal."""

import argparse
from contextlib import closing
from datetime import date
import re
import sqlite3
import sys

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


def print_books(books):
    """Print book records and their copy counts."""
    if not books:
        print("No books found.")
        return

    for book in books:
        title = display_text(book["title"])
        author = display_text(book["author"])
        genre = display_text(book["genre"])
        print(
            f"[{book['book_id']}] {title} by {author} | "
            f"Genre: {genre} | "
            f"Available: {book['available_copies']}/{book['total_copies']}"
        )


def print_member(member):
    """Print one member record."""
    name = display_text(member["name"])
    email = display_text(member["email"])
    print(f"[{member['member_id']}] {name} | Email: {email}")


def add_book_command(connection, args):
    book_id = database.add_book(connection, args.title, args.author, args.genre, args.copies)
    print(f"Book added. ID: {book_id}.")


def list_books_command(connection, _args):
    print_books(database.list_books(connection))


def search_books_command(connection, args):
    print_books(database.search_books(connection, title=args.title, author=args.author))


def update_book_command(connection, args):
    database.update_book(
        connection, args.book_id,
        title=args.title, author=args.author, genre=args.genre, copies=args.copies,
    )
    print(f"Book ID {args.book_id} updated.")


def delete_book_command(connection, args):
    database.delete_book(connection, args.book_id)
    print(f"Book ID {args.book_id} deleted.")


def add_member_command(connection, args):
    member_id = database.add_member(connection, args.name, args.email)
    print(f"Member registered. ID: {member_id}.")


def list_members_command(connection, _args):
    members = database.list_members(connection)
    if not members:
        print("No members found.")
        return

    for member in members:
        print_member(member)


def get_member_command(connection, args):
    print_member(database.get_member(connection, args.member_id))


def update_member_command(connection, args):
    database.update_member(connection, args.member_id, name=args.name, email=args.email)
    print(f"Member ID {args.member_id} updated.")


def delete_member_command(connection, args):
    database.delete_member(connection, args.member_id)
    print(f"Member ID {args.member_id} deleted.")


def borrow_command(connection, args):
    loan_id, due_date = database.borrow_book(connection, args.book_id, args.member_id, args.date)
    print(f"Loan created. ID: {loan_id}. Due date: {due_date}.")


def return_book_command(connection, args):
    return_date = database.return_book(connection, args.loan_id)
    print(f"Loan ID {args.loan_id} returned on {return_date}.")


def list_loans_command(connection, _args):
    loans = database.list_loans(connection)
    if not loans:
        print("No loans found.")
        return

    for loan in loans:
        title = display_text(loan["title"])
        name = display_text(loan["name"])
        if loan["return_date"] is None:
            status = "Active"
        else:
            status = f"Returned: {loan['return_date']}"
        print(
            f"[{loan['loan_id']}] {title} (book {loan['book_id']}) | "
            f"{name} (member {loan['member_id']}) | "
            f"Borrowed: {loan['borrow_date']} | Due: {loan['due_date']} | {status}"
        )


def overdue_command(connection, _args):
    loans = database.list_overdue_loans(connection)
    if not loans:
        print("No overdue loans found.")
        return

    for loan, late_days in loans:
        title = display_text(loan["title"])
        name = display_text(loan["name"])
        print(
            f"[{loan['loan_id']}] {title} | {name} | "
            f"Due: {loan['due_date']} | Days overdue: {late_days}"
        )


def stats_command(connection, _args):
    stats = database.get_library_stats(connection)
    print(f"Total book titles: {stats['book_titles']}")
    print(f"Total physical copies: {stats['total_copies']}")
    print(f"Available copies: {stats['available_copies']}")
    print(f"Registered members: {stats['registered_members']}")
    print(f"Active loans: {stats['active_loans']}")
    print(f"Overdue loans: {stats['overdue_loans']}")


def add_book_fields(parser, required=False):
    """Add the fields shared by the add-book and update-book commands."""
    parser.add_argument("--title", type=nonempty_text, required=required, help="Book title.")
    parser.add_argument("--author", type=nonempty_text, required=required, help="Book author.")
    parser.add_argument("--genre", type=nonempty_text, required=required, help="Book genre.")
    parser.add_argument("--copies", type=copy_count, required=required, help="Total physical copies.")


def add_member_fields(parser, required=False):
    """Add the fields shared by the add-member and update-member commands."""
    parser.add_argument("--name", type=nonempty_text, required=required, help="Member's full name.")
    parser.add_argument("--email", type=email_address, required=required, help="Member's email address.")


def build_parser():
    """Set up the command-line interface."""
    parser = argparse.ArgumentParser(description="Manage the BookNest library.")
    commands = parser.add_subparsers(dest="command", required=True)

    add_book_parser = commands.add_parser("add-book", help="Add a book to the catalog.")
    add_book_fields(add_book_parser, required=True)
    add_book_parser.set_defaults(handler=add_book_command)

    list_books_parser = commands.add_parser(
        "list-books",
        help="List the catalog and available copy counts.",
        description="Show every book with its available and total copy counts.",
    )
    list_books_parser.set_defaults(handler=list_books_command)

    search_books_parser = commands.add_parser(
        "search-books",
        help="Find books by title or author.",
        description="Match part of a title, author, or both. Supply at least one term.",
    )
    search_books_parser.add_argument("--title", type=nonempty_text, help="Part of a title.")
    search_books_parser.add_argument("--author", type=nonempty_text, help="Part of an author name.")
    search_books_parser.set_defaults(handler=search_books_command)

    update_book_parser = commands.add_parser("update-book", help="Update a book's fields.")
    update_book_parser.add_argument("--book-id", type=positive_id, required=True, help="Book ID.")
    add_book_fields(update_book_parser)
    update_book_parser.set_defaults(handler=update_book_command)

    delete_book_parser = commands.add_parser("delete-book", help="Delete a book without loan history.")
    delete_book_parser.add_argument("--book-id", type=positive_id, required=True, help="Book ID.")
    delete_book_parser.set_defaults(handler=delete_book_command)

    add_member_parser = commands.add_parser("add-member", help="Register a new library member.")
    add_member_fields(add_member_parser, required=True)
    add_member_parser.set_defaults(handler=add_member_command)

    list_members_parser = commands.add_parser("list-members", help="List all registered members.")
    list_members_parser.set_defaults(handler=list_members_command)

    get_member_parser = commands.add_parser("get-member", help="Find a member by ID.")
    get_member_parser.add_argument("--member-id", type=positive_id, required=True, help="Member ID.")
    get_member_parser.set_defaults(handler=get_member_command)

    update_member_parser = commands.add_parser("update-member", help="Update a member's details.")
    update_member_parser.add_argument("--member-id", type=positive_id, required=True, help="Member ID.")
    add_member_fields(update_member_parser)
    update_member_parser.set_defaults(handler=update_member_command)

    delete_member_parser = commands.add_parser("delete-member", help="Delete a member without loan history.")
    delete_member_parser.add_argument("--member-id", type=positive_id, required=True, help="Member ID.")
    delete_member_parser.set_defaults(handler=delete_member_command)

    borrow_parser = commands.add_parser("borrow", help="Lend an available copy to a member.")
    borrow_parser.add_argument("--book-id", type=positive_id, required=True, help="Book ID.")
    borrow_parser.add_argument("--member-id", type=positive_id, required=True, help="Member ID.")
    borrow_parser.add_argument(
        "--date", type=parse_borrow_date, metavar="YYYY-MM-DD",
        help="Borrow date, defaulting to today. Past dates are subject to loan and stock history.",
    )
    borrow_parser.set_defaults(handler=borrow_command)

    return_book_parser = commands.add_parser("return-book", help="Record the return of a loan.")
    return_book_parser.add_argument("--loan-id", type=positive_id, required=True, help="Loan ID.")
    return_book_parser.set_defaults(handler=return_book_command)

    list_loans_parser = commands.add_parser("list-loans", help="List active and returned loans.")
    list_loans_parser.set_defaults(handler=list_loans_command)

    overdue_parser = commands.add_parser("overdue", help="List overdue loans and how many days late they are.")
    overdue_parser.set_defaults(handler=overdue_command)

    stats_parser = commands.add_parser("stats", help="Show library totals for books, members, and loans.")
    stats_parser.set_defaults(handler=stats_command)

    return parser


def main():
    """Run the requested command and return an exit status."""
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "search-books" and args.title is None and args.author is None:
        parser.error("search-books requires --title or --author")
    if args.command == "update-book" and all(
        value is None for value in (args.title, args.author, args.genre, args.copies)
    ):
        parser.error("update-book requires at least one of --title, --author, --genre, or --copies")
    if args.command == "update-member" and args.name is None and args.email is None:
        parser.error("update-member requires --name or --email")

    try:
        with closing(database.connect_database()) as connection:
            database.initialize_database(connection)
            args.handler(connection, args)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except sqlite3.Error as error:
        print(f"Database error: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        sys.exit(130)
