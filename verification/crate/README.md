# Station temperature audit

Fictional two-step fixture. The action records, timestamps and rerun files are synthetic. One number in findings.md was deliberately transcribed incorrectly. Do not treat this example as evidence of an actual execution.

From this directory with Python 3.11 or later, the two commands would be

    python clean.py
    python summarize.py

Input data are in data/raw.csv. The first step removes blanks. The second reports group means in degrees Celsius.
