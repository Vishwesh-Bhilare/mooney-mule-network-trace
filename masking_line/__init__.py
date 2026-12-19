"""The masking line: pseudonymise a bank's transaction data before TRACE ever sees it.

Bank side  : mask (raw CSV -> masked CSV + encrypted vault)      and   unmask (masked report -> real report)
TRACE side : analyse (masked CSV -> masked report)               -- never imports the vault

See docs/masking-line.md.
"""
