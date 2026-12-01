# BookNest

BookNest is a terminal-based library management system for COE203 Advanced Programming with Python, Project 3. It manages books, members, loans, and returns. A local SQLite database keeps records between runs.

## Project files

- `main.py`: defines the `argparse` commands and starts the application.
- `commands.py`: implements the command handlers and terminal output.
- `validation.py`: validates command-line values and sanitizes displayed text.
- `database.py`: creates/upgrades the SQLite schema and implements database operations and library rules.
- `test_booknest.py`: automated tests that run the CLI against temporary databases.
- `.gitignore`: excludes local databases, Python cache files, and virtual environments from Git.
- `contributions/`: submission folder for each member’s non-empty contribution record; add the five correctly named member files before submission (see below).

## Requirements and setup

- Python 3 with the standard `sqlite3` module. Tested with Python 3.12.14 and 3.15.0.
- Keep `main.py`, `commands.py`, `validation.py`, and `database.py` in the same folder. Open a terminal in that folder.

BookNest uses only the Python standard library.

```text
python main.py --help
```

The first command that uses the data creates `booknest.db` beside `main.py`. Later commands reopen that same file. SQLite assigns book, member, and loan IDs automatically. The examples below are in order and assume an empty database. If you already have data, use the IDs shown by your own commands.

## Command examples

### Books

```text
python main.py add-book --title "1984" --author "George Orwell" --genre "Dystopian" --copies 3
python main.py add-book --title "The Hobbit" --author "J.R.R. Tolkien" --genre "Fantasy" --copies 2
python main.py add-book --title "Sample title" --author "Sample Author" --genre "Fiction" --copies 0
python main.py list-books
python main.py search-books --title "1984"
python main.py search-books --author "orwell"
python main.py update-book --book-id 1 --copies 4
python main.py delete-book --book-id 3
```

Searches match part of a title or author and ignore case, including Turkish dotted and dotless I. When both filters are supplied, a result must match both. Updates apply to the fields you supply. Use one line of printable text for titles, authors, genres, and member names. The total copy count can be zero and must always cover all open loans for the book.

For more copies of the same edition, use `update-book --copies`. Keep different editions as separate entries even when the title and author match.

If a text value starts with a hyphen, attach it to the option with `=`, as in `--title=-Example` or `--title="-A Book"`. A separate value such as `--title "-Example"` can be interpreted as an option by `argparse` because the shell removes the quotes.

### Members

```text
python main.py add-member --name "John Smith" --email "john@example.com"
python main.py add-member --name "Dana Reed" --email "dana@example.com"
python main.py add-member --name "Sample Member" --email "sample@example.com"
python main.py list-members
python main.py get-member --member-id 1
python main.py update-member --member-id 1 --name "John Doe"
python main.py delete-member --member-id 3
```

Two members can share a name. Use the member ID to select the correct record. Books and members can be deleted only when they have no loan history.

When registering a member or updating their email, BookNest compares addresses without regard to case. Internationalized domain names are compared in their ASCII form. The stored address keeps the capitalization you entered. Existing duplicate addresses stay attached to their original members and loans. You can still edit those members' names or resolve the duplicates by assigning unused addresses.

### Borrowing, returns, and reports

```text
python main.py borrow --book-id 1 --member-id 1
python main.py list-loans
python main.py return-book --loan-id 1
python main.py stats
```

`borrow` prints the assigned loan ID and due date. `list-loans` shows both open and returned loans. `return-book` uses the loan ID and records today's date. A second return for the same loan is rejected.

BookNest uses today's date by default. Use `--date YYYY-MM-DD` to record a loan that began in the past and is still open. This PowerShell example uses a date 15 days ago so the loan appears one day overdue. In any terminal you can supply the date as text in the same format.

```powershell
$borrowDate = (Get-Date).AddDays(-15).ToString('yyyy-MM-dd')
python main.py borrow --book-id 2 --member-id 2 --date $borrowDate
python main.py overdue
python main.py stats
```

`overdue` shows each overdue loan's ID, book title, member name, due date, and late days. `stats` shows the number of book records, total physical copies, available copies, registered members, active loans, and overdue loans.

## Borrowing rules

- A book needs an available copy. A member can have up to three active loans and must return any overdue loans before borrowing again.
- The due date is 14 days after the borrowing date. A loan becomes overdue the day after its due date if it is still open.
- `--date` accepts valid calendar dates through today. Past-dated entries still follow today's availability and membership checks.
- A loan date must be on or after the latest recorded loan or return for the book or the member and the book's latest copy-count change, when those exist. Initial catalog and member entries are treated as opening data. Same-day entries follow entry order. This policy protects the recorded timeline using the history BookNest stores.

## Database design

| Table | Contents |
| --- | --- |
| `books` | `book_id`, title, author, genre, total copies, and the last copy-count change date |
| `members` | `member_id`, name, and email |
| `loans` | `loan_id`, book ID, member ID, borrowing date, due date, and optional return date |

Each loan refers to one book and one member through foreign keys. A book or member can have many loans. A `NULL` return date marks an active loan. Returns set the date and preserve the original record. Available copies equal total physical copies minus the number of active loans for that book.

SQLite uses `AUTOINCREMENT` for book and member IDs so newly issued IDs are never reassigned in the same database. The first data command upgrades older BookNest databases while preserving existing IDs and loan history. The upgrade starts each sequence at the highest ID still stored, so an ID deleted by an older version can still be assigned again.

`main.py` defines the command-line interface and starts the application. `validation.py` contains input validation and safe display helpers. `commands.py` contains the command handlers and record display functions. `database.py` contains the SQLite schema, parameterized queries, and lending rules. Borrowing checks and the loan insert run in one write transaction to protect the last available copy.

## Repository contribution records

The `contributions/` folder contains one non-empty contribution record for each team member. Each filename follows `NAME_STUDENTID_GITHUBUSERNAME.md` and records the member’s assigned project area. Each member must ensure the description matches the work they actually complete and commit; do not leave a contribution file empty or claim work that was not done.

Each member must commit and push their own work from their own GitHub account so the repository history reflects the whole team’s contributions.

## Running tests

With `test_booknest.py` in the project folder, run the standard-library test suite.

```text
python -m unittest -v test_booknest
```

The tests run the CLI in temporary folders with separate databases. They cover CRUD, persistence, borrowing limits, date rules, overdue reporting, repeated returns, foreign key integrity, input validation, and upgrades of older databases.

For a fresh manual trial, close BookNest commands and rename an existing local `booknest.db` to `booknest-test.db`. The next data command creates an empty database. Keep local database files and backups out of the submission so the evaluator starts with a clean database.

