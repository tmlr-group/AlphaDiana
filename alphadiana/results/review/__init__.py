"""Native, source-linked review queues and immutable regression cases."""

__all__ = ["ReviewConflict", "ReviewWorkspace"]


def __getattr__(name):
    if name == "ReviewConflict":
        from alphadiana.results.review.evidence import ReviewConflict

        return ReviewConflict
    if name == "ReviewWorkspace":
        from alphadiana.results.review.workspace import ReviewWorkspace

        return ReviewWorkspace
    raise AttributeError(name)
