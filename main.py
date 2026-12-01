"""Run BookNest commands from the terminal."""

import argparse
from contextlib import closing
import sqlite3
import sys

import database
from commands import (
    add_book_command, add_member_command, borrow_command, delete_book_command,
    delete_member_command, get_member_command, list_books_command,
    list_loans_command, list_members_command, overdue_command, return_book_command,
    search_books_command, stats_command, update_book_command, update_member_command,
)
from validation import (
    copy_count, email_address, nonempty_text, parse_borrow_date, positive_id,
)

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
