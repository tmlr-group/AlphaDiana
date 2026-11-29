"""Strict, source-independent CSV input without lossy dictionary conversion."""

import csv

import pytest

from alphadiana.data_preprocess.csv_records import parse_csv_records


def test_csv_preserves_bom_quotes_multiline_values_and_empty_cells():
    text = '\ufeffid,note,optional\r\n1,"comma, and\r\nnewline",\r\n\r\n'
    assert parse_csv_records(text) == [{"id": "1", "note": "comma, and\r\nnewline", "optional": ""}]


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n",
        "id,,note\n1,2,3\n",
        "id, \n1,2\n",
        "id,note,id\n1,2,3\n",
        "id,note\n1\n",
        "id,note\n1,2,3\n",
        'id,note\n1,"unterminated\n',
        'id,note\n1,"quoted"extra\n',
    ],
)
def test_malformed_csv_is_rejected_without_lossy_rows(source):
    with pytest.raises((ValueError, csv.Error)):
        parse_csv_records(source)
