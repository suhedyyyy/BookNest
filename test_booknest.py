"""Test BookNest through its command-line interface and a temporary database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import database


class BookNestTests(unittest.TestCase):
    def setUp(self):
        temporary_folder = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_folder.cleanup)
        self.project = Path(temporary_folder.name)
        self.database_path = self.project / "booknest.db"
        self.today = date.today()

        source = Path(__file__).resolve().parent
        for filename in ("main.py", "database.py", "commands.py", "validation.py"):
            shutil.copyfile(source / filename, self.project / filename)

    def run_command(self, arguments):
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "main.py", *arguments],
            cwd=self.project,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )

    def cli(self, *arguments, status=0):
        result = self.run_command(arguments)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status == 0:
            return result.stdout.strip()
        return result.stderr.strip()

    def assigned_id(self, output):
        match = re.search(r"ID: (\d+)\.", output)
        self.assertIsNotNone(match, output)
        return match.group(1)

    def add_book(self, title="1984", copies=3, author="George Orwell"):
        output = self.cli(
            "add-book", "--title", title, "--author", author,
            "--genre", "Fiction", "--copies", str(copies),
        )
        return self.assigned_id(output)

    def add_member(self, name="John Smith", email="john@example.com"):
        return self.assigned_id(self.cli("add-member", "--name", name, "--email", email))

    def borrow(self, book_id, member_id, borrow_date=None, status=0):
        arguments = ["borrow", "--book-id", book_id, "--member-id", member_id]
        if borrow_date is not None:
            arguments.extend(["--date", borrow_date.isoformat()])
        return self.cli(*arguments, status=status)

    def assert_stats(self, titles, copies, available, members, active, overdue):
        self.assertEqual(
            self.cli("stats").splitlines(),
            [
                f"Total book titles: {titles}",
                f"Total physical copies: {copies}",
                f"Available copies: {available}",
                f"Registered members: {members}",
                f"Active loans: {active}",
                f"Overdue loans: {overdue}",
            ],
        )

    def create_legacy_schema(self, connection):
        connection.execute(database.BOOKS_SCHEMA.format(table="books").replace(" AUTOINCREMENT", ""))
        connection.execute(database.MEMBERS_SCHEMA.format(table="members").replace(" AUTOINCREMENT", ""))
        connection.execute(database.LOANS_SCHEMA)

    def test_empty_library_and_persistence(self):
        self.assertIn("list-books", self.cli("--help"))
        self.assertFalse(self.database_path.exists())
        self.assertEqual(self.cli("list-books"), "No books found.")
        self.assertEqual(self.cli("list-members"), "No members found.")
        self.assertEqual(self.cli("list-loans"), "No loans found.")
        self.assertEqual(self.cli("overdue"), "No overdue loans found.")
        self.assert_stats(0, 0, 0, 0, 0, 0)

        book_id = self.add_book()
        member_id = self.add_member()
        loan_id = self.assigned_id(self.borrow(book_id, member_id))
        self.assertTrue(self.database_path.is_file())
        self.assertIn(f"[{book_id}] 1984", self.cli("list-books"))
        self.assertIn("John Smith", self.cli("get-member", "--member-id", member_id))
        self.assertIn(f"[{loan_id}] 1984", self.cli("list-loans"))
        self.assert_stats(1, 3, 2, 1, 1, 0)

    def test_book_crud_and_search(self):
        first = self.add_book()
        second = self.add_book("  Şafak %  ", copies=0, author="Ana O'Neil")
        self.assertNotEqual(first, second)
        self.assertIn(f"[{first}] 1984", self.cli("search-books", "--title", "198"))
        self.assertIn(f"[{first}] 1984", self.cli("search-books", "--author", "ORWELL"))
        self.assertIn("Şafak % by Ana O'Neil", self.cli("search-books", "--title", "şAFAK %"))
        self.assertEqual(
            self.cli("search-books", "--title", "1984", "--author", "O'Neil"),
            "No books found.",
        )
        self.assertIn("Available: 0/0", self.cli("search-books", "--title", "%"))

        self.cli(
            "update-book", "--book-id", first, "--title", "New title", "--author",
            "New author", "--genre", "History", "--copies", "5",
        )
        self.assertIn(
            "New title by New author | Genre: History | Available: 5/5", self.cli("list-books")
        )
        self.cli("update-book", "--book-id", first, "--copies", "0")
        self.assertIn(
            "New title by New author | Genre: History | Available: 0/0", self.cli("list-books")
        )
        self.cli("delete-book", "--book-id", second)
        self.assertNotIn("Şafak %", self.cli("list-books"))

    def test_member_crud_and_duplicate_names(self):
        first = self.add_member()
        second = self.add_member(email="second@example.com")
        self.assertNotEqual(first, second)
        self.assertEqual(self.cli("list-members").count("John Smith"), 2)
        self.cli("update-member", "--member-id", second, "--name", "John Doe")
        self.assertIn(
            "John Doe | Email: second@example.com",
            self.cli("get-member", "--member-id", second),
        )
        self.cli("update-member", "--member-id", second, "--email", "updated@example.com")
        self.assertIn("updated@example.com", self.cli("get-member", "--member-id", second))
        self.assertIn("john@example.com", self.cli("get-member", "--member-id", first))
        self.cli("delete-member", "--member-id", second)
        self.assertNotIn("John Doe", self.cli("list-members"))
        self.assertIn(
            "was not found", self.cli("get-member", "--member-id", second, status=1)
        )

    def test_member_email_is_unique_on_add_and_update(self):
        first = self.add_member(email="  Reader@Example.COM  ")
        second = self.add_member("Other Reader", "other@example.com")
        self.assertIn("Reader@Example.COM", self.cli("get-member", "--member-id", first))
        self.assertIn("already registered", self.cli(
            "add-member", "--name", "Duplicate", "--email", "reader@example.com", status=1,
        ))
        self.assertIn("already registered", self.cli(
            "update-member", "--member-id", second, "--name", "Rejected",
            "--email", "READER@example.com", status=1,
        ))
        self.assertIn("Other Reader | Email: other@example.com",
                      self.cli("get-member", "--member-id", second))
        self.cli("update-member", "--member-id", first, "--email", "reader@EXAMPLE.COM")
        self.assertIn("reader@EXAMPLE.COM", self.cli("get-member", "--member-id", first))

    def test_international_email_domains_use_the_same_comparison(self):
        self.add_member(email="Éva@bücher.example")
        other = self.add_member("Other Reader", "other@example.com")
        equivalent = "éVA@XN--BCHER-KVA.EXAMPLE"
        self.assertIn("already registered", self.cli(
            "add-member", "--name", "Duplicate", "--email", equivalent, status=1,
        ))
        self.assertIn("already registered", self.cli(
            "update-member", "--member-id", other, "--email", equivalent, status=1,
        ))

    def test_legacy_duplicate_emails_are_preserved_and_can_be_resolved(self):
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            self.create_legacy_schema(connection)
            connection.execute("INSERT INTO books VALUES (1, 'Book', 'Author', 'Genre', 1, NULL)")
            connection.executemany("INSERT INTO members VALUES (?, ?, ?)", [
                (1, "First Reader", "Reader@Example.COM"),
                (2, "Second Reader", "reader@example.com"),
                (3, "Legacy Address", "invalid@bad..example"),
            ])
            connection.execute(
                "INSERT INTO loans VALUES (1, 1, 2, '2025-01-01', '2025-01-15', '2025-01-10')"
            )

        self.assertEqual(len(self.cli("list-members").splitlines()), 3)
        self.assertIn("already registered", self.cli(
            "add-member", "--name", "Duplicate", "--email", "READER@example.COM", status=1,
        ))
        self.cli("update-member", "--member-id", "2", "--name", "Renamed Reader")
        self.assertIn("already registered", self.cli(
            "update-member", "--member-id", "2", "--email", "Reader@example.com", status=1,
        ))
        self.cli("update-member", "--member-id", "2", "--email", "second@example.com")
        self.cli("update-member", "--member-id", "1", "--email", "reader@example.com")
        self.assertIn("Renamed Reader (member 2)", self.cli("list-loans"))
        self.assertIn("invalid@bad..example", self.cli("get-member", "--member-id", "3"))
        with closing(sqlite3.connect(self.database_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_concurrent_email_writes_allow_only_one_member(self):
        add_commands = [
            ("add-member", "--name", "Reader", "--email", email)
            for email in ("Reader@example.com", "reader@EXAMPLE.com")
        ]
        with ThreadPoolExecutor(max_workers=2) as executor:
            adds = list(executor.map(self.run_command, add_commands))
            self.assertEqual(sorted(result.returncode for result in adds), [0, 1])
            self.assertIn("already registered", next(result.stderr for result in adds if result.returncode))
            first = self.assigned_id(next(result.stdout for result in adds if not result.returncode))
            second = self.add_member("Other Reader", "other@example.com")
            update_commands = [
                ("update-member", "--member-id", member_id, "--email", email)
                for member_id, email in ((first, "New@example.com"), (second, "new@EXAMPLE.COM"))
            ]
            updates = list(executor.map(self.run_command, update_commands))
        self.assertEqual(sorted(result.returncode for result in updates), [0, 1])
        self.assertIn("already registered", next(result.stderr for result in updates if result.returncode))
        self.assertEqual(self.cli("list-members").lower().count("new@example.com"), 1)

    def test_hyphen_prefixed_text_uses_equals(self):
        self.cli("add-book", "--title=-A Book", "--author", "Author",
                 "--genre", "Fiction", "--copies", "1")
        self.assertIn("-A Book", self.cli("search-books", "--title=-A Book"))
        self.assertIn("expected one argument",
                      self.cli("search-books", "--title", "-Example", status=2))

    def test_keyboard_interrupt_exits_without_traceback(self):
        probe = """
import runpy
import sys
from unittest.mock import patch

def write_and_interrupt(connection, email):
    connection.execute("INSERT INTO members (name, email) VALUES (?, ?)", ("Test", email))
    raise KeyboardInterrupt

stage = sys.argv[1]
sys.argv = ["main.py", "add-member", "--name", "Test", "--email", "interrupt@example.com"]
if stage == "arguments":
    interrupt = patch("argparse.ArgumentParser.parse_args", side_effect=KeyboardInterrupt)
else:
    interrupt = patch("database.check_member_email", side_effect=write_and_interrupt)
with interrupt:
    runpy.run_path("main.py", run_name="__main__")
"""
        for stage in ("arguments", "transaction"):
            with self.subTest(stage=stage):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", "-c", probe, stage],
                    cwd=self.project, capture_output=True, encoding="utf-8", timeout=20,
                )
                self.assertEqual(result.returncode, 130, result.stderr)
                self.assertEqual(result.stderr.strip(), "Cancelled.")
                self.assertEqual(result.stdout, "")
                if stage == "arguments":
                    self.assertFalse(self.database_path.exists())
        self.assertEqual(self.cli("list-members"), "No members found.")

    def test_invalid_arguments_and_missing_records(self):
        invalid = (
            (),
            ("unknown-command",),
            ("list-books", "--unknown"),
            ("search-books",),
            ("search-books", "--title", " "),
            ("update-book", "--book-id", "1"),
            ("update-member", "--member-id", "1"),
            ("update-book", "--book-id", "1", "--copies", "-1"),
            ("update-book", "--book-id", "1", "--copies", "1.5"),
            ("update-book", "--book-id", "1", "--copies", str(2**63)),
            ("add-member", "--name", "Pat"),
            ("add-member", "--name", " ", "--email", "pat@example.com"),
            ("add-member", "--name", "Pat", "--email", "invalid"),
            ("get-member", "--member-id", "zero"),
            ("get-member", "--member-id", "0"),
            ("get-member", "--member-id", str(2**63)),
            ("borrow", "--book-id", "1"),
            ("return-book", "--loan-id", "-1"),
        )
        for arguments in invalid:
            with self.subTest(arguments=arguments):
                self.assertIn("error:", self.cli(*arguments, status=2))
        self.assertFalse(self.database_path.exists())

        missing = (
            ("get-member", "--member-id", "99"),
            ("update-member", "--member-id", "99", "--name", "Missing"),
            ("delete-member", "--member-id", "99"),
            ("update-book", "--book-id", "99", "--copies", "0"),
            ("delete-book", "--book-id", "99"),
            ("return-book", "--loan-id", "99"),
        )
        for arguments in missing:
            with self.subTest(arguments=arguments):
                self.assertIn("was not found", self.cli(*arguments, status=1))

    def test_capacity_loan_limit_and_return_history(self):
        first = self.add_book(copies=2)
        second = self.add_book("Second title")
        out_of_stock = self.add_book("No copies", copies=0)
        member = self.add_member()
        other = self.add_member("Second Reader", "second@example.com")
        self.assertIn("Book ID 99 was not found", self.borrow("99", member, status=1))
        self.assertIn("Member ID 99 was not found", self.borrow(first, "99", status=1))
        self.assertIn("no copies available", self.borrow(out_of_stock, member, status=1))

        output = self.borrow(first, member)
        first_loan = self.assigned_id(output)
        due_date = (self.today + timedelta(days=14)).isoformat()
        self.assertIn(f"Due date: {due_date}", output)
        self.borrow(first, member)
        self.borrow(second, member)
        self.assertIn("no copies available", self.borrow(first, other, status=1))
        self.assertIn("3 active loans", self.borrow(second, member, status=1))
        self.assertIn(
            "2 borrowed copies",
            self.cli("update-book", "--book-id", first, "--copies", "1",
                     "--title", "Rejected title", status=1),
        )
        self.assertIn("1984 by George Orwell | Genre: Fiction | Available: 0/2", self.cli("list-books"))
        self.assertEqual(len(self.cli("list-loans").splitlines()), 3)

        self.cli("return-book", "--loan-id", first_loan)
        self.assertIn("Returned: " + self.today.isoformat(), self.cli("list-loans"))
        self.assertIn("already returned", self.cli("return-book", "--loan-id", first_loan, status=1))
        self.assertIn("Available: 1/2", self.cli("search-books", "--title", "1984"))
        self.borrow(second, member)

        with closing(sqlite3.connect(self.database_path)) as connection:
            row = connection.execute(
                "SELECT borrow_date, due_date, return_date FROM loans WHERE loan_id = ?", (first_loan,)
            ).fetchone()
        self.assertEqual(row, (self.today.isoformat(), due_date, self.today.isoformat()))

    def test_overdue_boundary_and_stats(self):
        book = self.add_book(copies=5)
        late = self.add_member("Late Reader", "late@example.com")
        due_today = self.add_member("Due Today", "due@example.com")
        due_later = self.add_member("Due Later", "later@example.com")
        late_loan = self.assigned_id(self.borrow(book, late, self.today - timedelta(days=15)))
        self.borrow(book, due_today, self.today - timedelta(days=14))
        self.borrow(book, due_later)

        yesterday = (self.today - timedelta(days=1)).isoformat()
        self.assertEqual(
            self.cli("overdue"),
            f"[{late_loan}] 1984 | Late Reader | Due: {yesterday} | Days overdue: 1",
        )
        self.assert_stats(1, 5, 2, 3, 3, 1)
        self.assertIn("overdue loans", self.borrow(book, late, status=1))
        self.borrow(book, due_today)
        self.cli("return-book", "--loan-id", late_loan)
        self.assertEqual(self.cli("overdue"), "No overdue loans found.")
        self.assert_stats(1, 5, 2, 3, 3, 0)
        self.borrow(book, late)
        self.assert_stats(1, 5, 1, 3, 4, 0)

    def test_borrow_date_validation_and_history(self):
        first = self.add_book()
        second = self.add_book("Second title")
        stock_book = self.add_book("Stock change")
        member = self.add_member()
        other = self.add_member("Second Reader", "second@example.com")
        for invalid in ("2025-02-29", "20261117", "2026-1-2", "not-a-date"):
            with self.subTest(date=invalid):
                self.assertIn(
                    "YYYY-MM-DD",
                    self.cli("borrow", "--book-id", first, "--member-id", member,
                             "--date", invalid, status=2),
                )
        self.assertIn("future", self.borrow(first, member, self.today + timedelta(days=1), status=1))

        earlier = self.today - timedelta(days=4)
        later = self.today - timedelta(days=3)
        loan = self.assigned_id(self.borrow(first, member, later))
        self.assertIn("before an existing loan", self.borrow(first, other, earlier, status=1))
        self.assertIn("before an existing loan", self.borrow(second, member, earlier, status=1))
        self.borrow(second, other, earlier)
        self.cli("return-book", "--loan-id", loan)
        yesterday = self.today - timedelta(days=1)
        self.assertIn("before an existing loan or return", self.borrow(first, other, yesterday, status=1))
        self.borrow(first, other, self.today)

        self.cli("update-book", "--book-id", stock_book, "--copies", "5")
        self.assertIn("before the stock change", self.borrow(stock_book, member, yesterday, status=1))
        self.borrow(stock_book, member, self.today)

    def test_foreign_keys_preserve_returned_loans(self):
        book = self.add_book()
        member = self.add_member()
        loan = self.assigned_id(self.borrow(book, member))
        self.cli("return-book", "--loan-id", loan)
        self.assertIn("loan history", self.cli("delete-book", "--book-id", book, status=1))
        self.assertIn("loan history", self.cli("delete-member", "--member-id", member, status=1))

        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            for book_id, member_id in (("99", member), (book, "99")):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO loans (book_id, member_id, borrow_date, due_date) VALUES (?, ?, ?, ?)",
                        (book_id, member_id, self.today.isoformat(),
                         (self.today + timedelta(days=14)).isoformat()),
                    )
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM loans").fetchone()[0], 1)

    def test_concurrent_checkout_and_return(self):
        book = self.add_book(copies=1)
        first = self.add_member()
        second = self.add_member("Second Reader", "second@example.com")
        checkout_commands = [
            ("borrow", "--book-id", book, "--member-id", member_id)
            for member_id in (first, second)
        ]
        with ThreadPoolExecutor(max_workers=2) as executor:
            checkouts = list(executor.map(self.run_command, checkout_commands))
            self.assertEqual(sorted(result.returncode for result in checkouts), [0, 1])
            success = next(result for result in checkouts if result.returncode == 0)
            rejected = next(result for result in checkouts if result.returncode == 1)
            self.assertIn("no copies available", rejected.stderr)
            loan = self.assigned_id(success.stdout)

            return_command = ("return-book", "--loan-id", loan)
            returns = list(executor.map(self.run_command, (return_command, return_command)))
        self.assertEqual(sorted(result.returncode for result in returns), [0, 1])
        self.assertIn("already returned", next(result.stderr for result in returns if result.returncode == 1))
        self.assert_stats(1, 1, 1, 2, 0, 0)

    def test_invalid_database_reports_error(self):
        self.database_path.write_text("This is not an SQLite database.", encoding="utf-8")
        self.assertIn("Database error:", self.cli("list-books", status=1))

    def test_deleted_ids_are_not_reassigned(self):
        old_book = self.add_book()
        old_member = self.add_member()
        self.cli("delete-book", "--book-id", old_book)
        self.cli("delete-member", "--member-id", old_member)
        self.assertGreater(int(self.add_book("Replacement")), int(old_book))
        self.assertGreater(int(self.add_member("Replacement Member")), int(old_member))
        self.assertIn("was not found", self.cli("delete-book", "--book-id", old_book, status=1))
        self.assertIn("was not found", self.cli("get-member", "--member-id", old_member, status=1))

    def test_legacy_schema_upgrade_preserves_ids_and_history(self):
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            self.create_legacy_schema(connection)
            connection.execute("INSERT INTO books VALUES (12, ?, 'Author', 'Genre', 2, '2025-01-01')",
                               ("Older\nTitle",))
            connection.execute("INSERT INTO members VALUES (20, 'Reader', 'reader@example.com')")
            connection.execute(
                "INSERT INTO loans VALUES (41, 12, 20, '2025-01-02', '2025-01-16', '2025-01-10')"
            )
            connection.execute(
                "INSERT INTO loans VALUES (42, 12, 20, '2025-01-11', '2025-01-25', NULL)"
            )

        self.assertIn("Returned: 2025-01-10", self.cli("list-loans"))
        self.assertIn("Active", self.cli("list-loans"))
        listing = self.cli("list-books").splitlines()
        self.assertEqual(listing, ["[12] Older Title by Author | Genre: Genre | Available: 1/2"])
        self.assertIn("loan history", self.cli("delete-book", "--book-id", "12", status=1))
        self.assertIn("loan history", self.cli("delete-member", "--member-id", "20", status=1))
        self.assertEqual(self.add_book("New title"), "13")
        self.assertEqual(self.add_member("New reader"), "21")
        self.cli("delete-book", "--book-id", "13")
        self.cli("delete-member", "--member-id", "21")
        self.assertEqual(self.add_book("Replacement title"), "14")
        self.assertEqual(self.add_member("Replacement member"), "22")

        with closing(sqlite3.connect(self.database_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(
                connection.execute(
                    "SELECT title, last_copies_changed_on FROM books WHERE book_id = 12"
                ).fetchone(), ("Older\nTitle", "2025-01-01"),
            )
            indexes = connection.execute("PRAGMA index_list(loans)").fetchall()
            self.assertIn("loans_open_book", {row[1] for row in indexes})

    def test_invalid_legacy_references_roll_back_upgrade(self):
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            self.create_legacy_schema(connection)
            connection.execute(
                "INSERT INTO loans VALUES (41, 12, 20, '2025-01-02', '2025-01-16', NULL)"
            )
        self.assertIn("upgrade was cancelled", self.cli("list-books", status=1))
        with closing(sqlite3.connect(self.database_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(
                connection.execute("SELECT loan_id, book_id, member_id FROM loans").fetchall(),
                [(41, 12, 20)],
            )
            schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'books'"
            ).fetchone()[0]
            self.assertNotIn("AUTOINCREMENT", schema)

    def test_printable_fields_and_email_validation(self):
        for command in (
            ("add-book", "--title", "Two\nLines", "--author", "Author", "--genre", "Genre", "--copies", "1"),
            ("add-member", "--name", "Tab\tSeparated", "--email", "reader@example.com"),
        ):
            self.assertIn("printable text", self.cli(*command, status=2))
        for email in ("reader@-example.com", "reader@example-.com", "reader@exam!ple.com",
                      "reader..name@example.com"):
            with self.subTest(email=email):
                self.assertIn("email address", self.cli(
                    "add-member", "--name", "Reader", "--email", email, status=2,
                ))
        member_id = self.add_member(email="reader+tag@my-example.com")
        self.assertIn("reader+tag@my-example.com", self.cli("get-member", "--member-id", member_id))

    def test_search_supports_turkish_i_and_combining_marks(self):
        self.add_book("İstanbul", author="Işık")
        self.add_book("Orwell")
        self.assertIn("İstanbul", self.cli("search-books", "--title", "istanbul"))
        self.assertIn("İstanbul", self.cli("search-books", "--title", "I\u0307stanbul"))
        self.assertIn("İstanbul", self.cli("search-books", "--author", "ışık"))
        self.assertIn("Orwell", self.cli("search-books", "--title", "ORWELL"))

    def test_stock_date_does_not_move_backward(self):
        book_id = self.add_book()
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.row_factory = sqlite3.Row
            with patch("database.date", wraps=date) as simulated_date:
                simulated_date.today.return_value = date(2025, 6, 12)
                database.update_book(connection, book_id, copies=4)
                simulated_date.today.return_value = date(2025, 6, 10)
                with self.assertRaisesRegex(ValueError, "before the last stock change"):
                    database.update_book(connection, book_id, title="Rejected", copies=5)
            book = database.get_book(connection, book_id)
            self.assertEqual((book["title"], book["total_copies"]), ("1984", 4))
            self.assertEqual(book["last_copies_changed_on"], "2025-06-12")


if __name__ == "__main__":
    unittest.main()

