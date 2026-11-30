from .steamroll_errors import SwallowedErrorLog, SwallowSink, steamroll_errors

__all__ = ["SwallowSink", "SwallowedErrorLog", "main", "steamroll_errors"]


def main() -> None:
    print("Hello from python-steamroll-errors!")
