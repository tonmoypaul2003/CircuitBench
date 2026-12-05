"""Public result access and CSV export."""


def latest(*, session=None):
    from . import default_session
    return (session if session is not None else default_session()).latest


def export(path, result=None):
    result = latest() if result is None else result
    if result is None:
        raise ValueError("Run an analysis before exporting results.")
    result.plot.export(path)
