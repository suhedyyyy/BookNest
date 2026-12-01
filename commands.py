"""CLI command handlers and record display functions for BookNest."""

import database
from validation import display_text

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

