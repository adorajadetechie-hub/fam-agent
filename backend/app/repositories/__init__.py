"""Repository layer - the only place that talks to Firestore.

Each repository is an abstract base class with a `Firestore*` production
implementation. Tests use in-memory fakes (see backend/tests/fakes.py)
instead of the real Firestore classes - never the other way around.
"""
