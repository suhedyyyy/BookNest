# Emre Demir Mücahitoğlu — Input validation

- **Student ID:** 2409011029
- **GitHub:** [@Demirmucahitoglu](https://github.com/Demirmucahitoglu)
- **Assigned project file:** `validation.py`

## Contribution

Responsible for the input-validation layer used by the BookNest command-line interface. This module validates non-empty text, email addresses, copy counts, positive record IDs, and borrowing dates. It also provides safe text formatting for terminal output. The validation functions are used by `main.py` and `commands.py` so invalid user input is rejected with clear CLI errors rather than uncaught exceptions.
