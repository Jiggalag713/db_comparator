"""Exception-isolation guards used where a failure must not abort the run."""

import contextlib


class LoggedSuppress(contextlib.suppress):
    """Suppresses the given exceptions and logs them with a traceback.

    Unlike a bare contextlib.suppress, the failure is remembered: callers
    can branch on failed()/error_text() after the with-block (#148)."""

    def __init__(self, logger, message, *exceptions):
        super().__init__(*exceptions)
        self.logger = logger
        self.message = message
        self.error = None

    def __exit__(self, exc_type, exc_value, traceback):
        handled = super().__exit__(exc_type, exc_value, traceback)
        if handled:
            self.error = exc_value
            self.logger.exception(self.message)
        return handled

    def failed(self) -> bool:
        """Reports whether the guarded block raised a suppressed exception"""
        return self.error is not None

    def error_text(self) -> str:
        """Returns the 'Type: message' text of the suppressed error"""
        if self.error is None:
            return ""
        return f"{type(self.error).__name__}: {self.error}"
