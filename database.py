"""Set up the BookNest database and manage books, members, and loans."""

from datetime import date, timedelta
from pathlib import Path
import sqlite3
from unicodedata import normalize


DATABASE_PATH = Path(__file__).resolve().with_name("booknest.db")
MAX_ACTIVE_LOANS = 3
LOAN_PERIOD_DAYS = 14
SCHEMA_VERSION = 1

BOOKS_SCHEMA = """
    CREATE TABLE {table} (
        book_id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL CHECK (length(trim(title)) > 0),
        author TEXT NOT NULL CHECK (length(trim(author)) > 0),
        genre TEXT NOT NULL CHECK (length(trim(genre)) > 0),
        total_copies INTEGER NOT NULL
            CHECK (typeof(total_copies) = 'integer' AND total_copies >= 0),
        last_copies_changed_on TEXT
    )
"""

MEMBERS_SCHEMA = """
    CREATE TABLE {table} (
        member_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL CHECK (length(trim(name)) > 0),
        email TEXT NOT NULL CHECK (length(trim(email)) > 0)
    )
"""

LOANS_SCHEMA = """
    CREATE TABLE loans (
        loan_id INTEGER PRIMARY KEY,
        book_id INTEGER NOT NULL REFERENCES books(book_id) ON DELETE RESTRICT,
        member_id INTEGER NOT NULL REFERENCES members(member_id) ON DELETE RESTRICT,
        borrow_date TEXT NOT NULL,
        due_date TEXT NOT NULL CHECK (due_date >= borrow_date),
        return_date TEXT CHECK (return_date >= borrow_date)
    )
"""

BOOKS_QUERY = """
    SELECT books.book_id, books.title, books.author, books.genre,
           books.total_copies, books.last_copies_changed_on,
           books.total_copies - (
               SELECT COUNT(*)
               FROM loans
               WHERE loans.book_id = books.book_id AND loans.return_date IS NULL
           ) AS available_copies
    FROM books
"""

LOANS_QUERY = """
    SELECT loans.loan_id, loans.book_id, loans.member_id, books.title, members.name,
           loans.borrow_date, loans.due_date, loans.return_date
    FROM loans
    JOIN books ON books.book_id = loans.book_id
    JOIN members ON members.member_id = loans.member_id
"""


def connect_database():
    """Open the database and enable foreign key checks for this connection."""
    connection = sqlite3.connect(DATABASE_PATH)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error:
        connection.close()
        raise

    connection.row_factory = sqlite3.Row
    return connection


def upgrade_catalog_tables(connection):
    """Rebuild the legacy catalog tables with non-reusable IDs."""
    connection.execute(BOOKS_SCHEMA.format(table="books_new"))
    connection.execute(MEMBERS_SCHEMA.format(table="members_new"))
    for table, columns in (
        ("books", "book_id, title, author, genre, total_copies, last_copies_changed_on"),
        ("members", "member_id, name, email"),
    ):
        connection.execute(f"INSERT INTO {table}_new ({columns}) SELECT {columns} FROM {table}")
        connection.execute(f"DROP TABLE {table}")
        connection.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


def initialize_database(connection):
    """Create the schema or upgrade a legacy database in one transaction."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if version != 0:
        raise sqlite3.DatabaseError("This BookNest database uses an unsupported schema version.")

    # Replacing the legacy parent tables requires foreign keys to be off until commit.
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            # Another process may have completed setup while this process waited.
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == SCHEMA_VERSION:
                return
            if version != 0:
                raise sqlite3.DatabaseError("This BookNest database uses an unsupported schema version.")
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT GLOB 'sqlite_*'"
            )}
            if tables == {"books", "members", "loans"}:
                upgrade_catalog_tables(connection)
            elif not tables:
                connection.execute(BOOKS_SCHEMA.format(table="books"))
                connection.execute(MEMBERS_SCHEMA.format(table="members"))
                connection.execute(LOANS_SCHEMA)
            else:
                raise sqlite3.DatabaseError("This file does not have a recognized BookNest schema.")

            connection.execute(
                "CREATE INDEX loans_open_book ON loans(book_id) WHERE return_date IS NULL"
            )
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise sqlite3.IntegrityError("Loan references are invalid. The schema upgrade was cancelled.")
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def list_books(connection):
    """Read the catalog and subtract the open loans from each book's copies."""
    return connection.execute(BOOKS_QUERY + " ORDER BY books.book_id").fetchall()


def get_book(connection, book_id):
    """Find a book by ID and include its current availability."""
    book = connection.execute(
        BOOKS_QUERY + " WHERE books.book_id = ?", (book_id,)
    ).fetchone()
    if book is None:
        raise ValueError(f"Book ID {book_id} was not found.")
    return book


def search_key(text):
    """Normalize equivalent text and make Turkish I variants easy to search."""
    return normalize("NFC", text).casefold().replace("i\u0307", "i").replace("ı", "i")


def search_books(connection, title=None, author=None):
    """Find books containing all supplied search terms, ignoring case."""
    title_term = search_key(title or "")
    author_term = search_key(author or "")
    matches = []
    for book in list_books(connection):
        if title_term in search_key(book["title"]) and author_term in search_key(book["author"]):
            matches.append(book)
    return matches


def add_book(connection, title, author, genre, copies):
    """Insert a book and return its assigned ID."""
    with connection:
        cursor = connection.execute(
            "INSERT INTO books (title, author, genre, total_copies) VALUES (?, ?, ?, ?)",
            (title, author, genre, copies),
        )
    return cursor.lastrowid


def update_book(connection, book_id, title=None, author=None, genre=None, copies=None):
    """Update the supplied fields while keeping enough copies for open loans."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        book = get_book(connection, book_id)
        copies_changed_on = None
        if copies is not None:
            borrowed_copies = book["total_copies"] - book["available_copies"]
            if copies < borrowed_copies:
                raise ValueError(f"Book ID {book_id} has {borrowed_copies} borrowed copies.")
            if copies != book["total_copies"]:
                copies_changed_on = date.today().isoformat()
                previous_change = book["last_copies_changed_on"]
                if previous_change is not None and copies_changed_on < previous_change:
                    raise ValueError("The current date is before the last stock change.")

        connection.execute(
            """
            UPDATE books
            SET title = COALESCE(?, title),
                author = COALESCE(?, author),
                genre = COALESCE(?, genre),
                total_copies = COALESCE(?, total_copies),
                last_copies_changed_on = COALESCE(?, last_copies_changed_on)
            WHERE book_id = ?
            """,
            (title, author, genre, copies, copies_changed_on, book_id),
        )


def delete_book(connection, book_id):
    """Delete a book only if its ID exists and has no loan history."""
    try:
        with connection:
            cursor = connection.execute("DELETE FROM books WHERE book_id = ?", (book_id,))
            if cursor.rowcount == 0:
                raise ValueError(f"Book ID {book_id} was not found.")
    except sqlite3.IntegrityError as error:
        raise ValueError(f"Cannot delete book ID {book_id} because it has loan history.") from error


def email_parts(email):
    """Split an address and convert its domain to lowercase ASCII."""
    name, _, domain = email.strip().partition("@")
    return name, domain.encode("idna").decode("ascii").lower()


def email_key(email):
    """Normalize an address for case-insensitive comparison."""
    try:
        name, domain = email_parts(email)
    except UnicodeError:
        # Older versions could store addresses with malformed domain names.
        return normalize("NFC", email.strip()).casefold()
    return f"{normalize('NFC', name).casefold()}@{domain}"


def check_member_email(connection, email, member_id=None):
    """Reject an address already used by a different member."""
    key = email_key(email)
    for member in connection.execute("SELECT member_id, email FROM members"):
        if member["member_id"] != member_id and email_key(member["email"]) == key:
            raise ValueError("Email address is already registered to another member.")


def add_member(connection, name, email):
    """Register a member and return their assigned ID."""
    with connection:
        # Reserve the write transaction before checking for duplicates.
        connection.execute("BEGIN IMMEDIATE")
        check_member_email(connection, email)
        cursor = connection.execute(
            "INSERT INTO members (name, email) VALUES (?, ?)", (name, email)
        )
    return cursor.lastrowid


def list_members(connection):
    """Read all members in ID order."""
    return connection.execute(
        "SELECT member_id, name, email FROM members ORDER BY member_id"
    ).fetchall()


def get_member(connection, member_id):
    """Find a registered member by ID."""
    member = connection.execute(
        "SELECT member_id, name, email FROM members WHERE member_id = ?", (member_id,)
    ).fetchone()
    if member is None:
        raise ValueError(f"Member ID {member_id} was not found.")
    return member


def update_member(connection, member_id, name=None, email=None):
    """Update the supplied fields for one member."""
    with connection:
        if email is not None:
            connection.execute("BEGIN IMMEDIATE")
            get_member(connection, member_id)
            check_member_email(connection, email, member_id)
        cursor = connection.execute(
            """
            UPDATE members
            SET name = COALESCE(?, name), email = COALESCE(?, email)
            WHERE member_id = ?
            """,
            (name, email, member_id),
        )
        if cursor.rowcount == 0:
            raise ValueError(f"Member ID {member_id} was not found.")


def delete_member(connection, member_id):
    """Delete a member only if their ID exists and has no loan history."""
    try:
        with connection:
            cursor = connection.execute("DELETE FROM members WHERE member_id = ?", (member_id,))
            if cursor.rowcount == 0:
                raise ValueError(f"Member ID {member_id} was not found.")
    except sqlite3.IntegrityError as error:
        raise ValueError(
            f"Cannot delete member ID {member_id} because they have loan history."
        ) from error


def check_loan_history(connection, book, member_id, borrow_date):
    """Reject a date before already recorded stock or loan activity."""
    last_stock_change = book["last_copies_changed_on"]
    if last_stock_change is not None and borrow_date < last_stock_change:
        raise ValueError(f"Borrow date cannot be before the stock change on {last_stock_change}.")

    later_activity = connection.execute(
        """
        SELECT loan_id
        FROM loans
        WHERE (book_id = ? OR member_id = ?)
          AND (borrow_date > ? OR return_date > ?)
        LIMIT 1
        """,
        (book["book_id"], member_id, borrow_date, borrow_date),
    ).fetchone()
    if later_activity is not None:
        raise ValueError("Borrow date cannot be before an existing loan or return for this book or member.")


def days_overdue(due_date, today):
    """Count late days and return zero for a due date of today or later."""
    return max(0, (today - date.fromisoformat(due_date)).days)


def borrow_book(connection, book_id, member_id, borrow_date=None):
    """Check lending rules and return the new loan ID and due date."""
    with connection:
        # Reserve the write transaction before reading availability.
        connection.execute("BEGIN IMMEDIATE")
        today = date.today()
        if borrow_date is None:
            borrow_date = today
        if borrow_date > today:
            raise ValueError("Borrow date cannot be in the future.")

        book = get_book(connection, book_id)
        get_member(connection, member_id)
        if book["available_copies"] < 1:
            raise ValueError(f"Book ID {book_id} has no copies available.")

        active_loans = connection.execute(
            "SELECT due_date FROM loans WHERE member_id = ? AND return_date IS NULL",
            (member_id,),
        ).fetchall()
        if len(active_loans) >= MAX_ACTIVE_LOANS:
            raise ValueError(f"Member ID {member_id} already has {MAX_ACTIVE_LOANS} active loans.")
        for loan in active_loans:
            if days_overdue(loan["due_date"], today) > 0:
                raise ValueError(f"Member ID {member_id} has overdue loans.")

        borrow_date_text = borrow_date.isoformat()
        check_loan_history(connection, book, member_id, borrow_date_text)
        due_date = (borrow_date + timedelta(days=LOAN_PERIOD_DAYS)).isoformat()
        cursor = connection.execute(
            "INSERT INTO loans (book_id, member_id, borrow_date, due_date) VALUES (?, ?, ?, ?)",
            (book_id, member_id, borrow_date_text, due_date),
        )
    return cursor.lastrowid, due_date


def return_book(connection, loan_id):
    """Record today's date on an open loan and return the recorded date."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        loan = connection.execute(
            "SELECT borrow_date, return_date FROM loans WHERE loan_id = ?", (loan_id,)
        ).fetchone()
        if loan is None:
            raise ValueError(f"Loan ID {loan_id} was not found.")
        if loan["return_date"] is not None:
            raise ValueError(f"Loan ID {loan_id} was already returned.")

        return_date = date.today().isoformat()
        if return_date < loan["borrow_date"]:
            raise ValueError("The current date is before the loan's borrow date.")

        connection.execute(
            "UPDATE loans SET return_date = ? WHERE loan_id = ?", (return_date, loan_id)
        )
    return return_date


def list_loans(connection):
    """Read active and returned loans with their book and member details."""
    return connection.execute(LOANS_QUERY + " ORDER BY loans.loan_id").fetchall()


def list_overdue_loans(connection):
    """Read open loans past their due date, along with the number of late days."""
    today = date.today()
    active_loans = connection.execute(
        LOANS_QUERY + " WHERE loans.return_date IS NULL ORDER BY loans.due_date, loans.loan_id"
    ).fetchall()
    overdue_loans = []
    for loan in active_loans:
        late_days = days_overdue(loan["due_date"], today)
        if late_days > 0:
            overdue_loans.append((loan, late_days))
    return overdue_loans


def get_library_stats(connection):
    """Read the catalog, member, and loan counts from a single database snapshot."""
    today = date.today()
    with connection:
        # Keep all three reads consistent if another command changes the database.
        connection.execute("BEGIN")
        books = connection.execute("SELECT total_copies FROM books").fetchall()
        member_count = connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        active_loans = connection.execute(
            "SELECT due_date FROM loans WHERE return_date IS NULL"
        ).fetchall()

    total_copies = sum(book["total_copies"] for book in books)
    overdue_count = 0
    for loan in active_loans:
        if days_overdue(loan["due_date"], today) > 0:
            overdue_count += 1

    return {
        "book_titles": len(books),
        "total_copies": total_copies,
        "available_copies": total_copies - len(active_loans),
        "registered_members": member_count,
        "active_loans": len(active_loans),
        "overdue_loans": overdue_count,
    }
