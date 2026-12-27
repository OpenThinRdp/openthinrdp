"""What a command of the manager, run over SSH, does not do."""


class Refused(Exception):
    """Why, and the exit code the manager knows it by."""

    def __init__(self, code: int, why: str) -> None:
        super().__init__(why)
        self.code = code
