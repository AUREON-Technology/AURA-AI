"""AURA looks at its own running code and logs (ADR-093, docs/plans/system-care_plan.md).

``words`` and ``cleaner`` take people out of what is read, ``findings`` groups and ranks it, ``parts`` maps the
code, ``service`` is the console's side and ``runner`` the process that looks. Nothing here imports the kernel,
the tools, a model or the container: ``tests/architecture/test_care_stays_apart.py``.
"""
