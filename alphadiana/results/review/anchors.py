"""One exact public-source text anchor contract for reviews and discussions."""

from alphadiana.results.review.evidence import ReviewConflict, public_record


def validate_anchor(anchor, record, *, mask=None):
    if anchor is None:
        return
    if (
        not isinstance(anchor, dict)
        or set(anchor) != {"field", "start", "end", "quote"}
        or anchor["field"] not in {"problem", "raw_output"}
    ):
        raise ValueError("invalid source anchor")
    start, end = anchor["start"], anchor["end"]
    value = record.get(anchor["field"], "")
    if public_record({}, record, detail=True, mask=mask).get(anchor["field"]) != value:
        raise ReviewConflict("Masked source text does not support raw-text anchors")
    if (
        not isinstance(value, str)
        or type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(value)
        or value[start:end] != anchor["quote"]
    ):
        raise ReviewConflict("Comment anchor does not match the source text")
