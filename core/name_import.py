"""Read a list of names from pasted text, .txt, .csv, .xlsx or .xls files.

Only names are taken. Phone numbers, emails and addresses in the file are ignored
and the file itself is never stored.
"""
import csv
import io
import re

MAX_BYTES = 2 * 1024 * 1024
HEADER_NAME = re.compile(r'^(full\s+|member\s+)?name\b', re.I)       # "Name", "Name and address"
HEADER_ID = re.compile(r'\bid\b|\bno\.?$|\bserial', re.I)             # "Member ID", "ID", "SL No"


class NameImportError(Exception):
    pass


def clean_name(value):
    text = re.sub(r'\s+', ' ', str(value if value is not None else '')).strip()
    text = re.sub(r'^\d+\s*[.)\-:]\s+', '', text)                    # "1. Dr Rahim" -> "Dr Rahim"
    return text[:160]


def _cell(row, index):
    if index is None or index >= len(row):
        return ''
    value = row[index]
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return clean_name(value) if value is not None else ''


def names_from_rows(rows, detect_header=True):
    """Pick the names out of a table.

    If the table has a header like "Name" or "Name and address", that column is used,
    and when the table also has an ID column (like the society's membership record)
    only rows that carry an ID count, so the address lines under each member are skipped.
    With no header, the first filled cell of every row is the name.
    """
    header_row = name_col = None
    if detect_header:
        for i, row in enumerate(rows[:20]):
            for j, value in enumerate(row):
                if HEADER_NAME.match(str(value or '').strip()):
                    header_row, name_col = i, j
                    break
            if header_row is not None:
                break

    names, seen = [], set()

    def add(name):
        if len(name) >= 2 and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)

    if header_row is None:
        for row in rows:
            for value in row:
                text = _cell([value], 0)
                if text:
                    add(text)
                    break
        return names

    id_col = next((j for j, value in enumerate(rows[header_row])
                   if j != name_col and HEADER_ID.search(str(value or '').strip())), None)
    for row in rows[header_row + 1:]:
        if id_col is not None and not _cell(row, id_col):
            continue                                  # an address / affiliation line
        add(_cell(row, name_col))
    return names


def names_from_text(text):
    return names_from_rows([[line] for line in text.splitlines()], detect_header=False)


def _decode(data):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode('latin-1')


def read_upload(upload):
    """Returns [(label, [names]), ...], one entry per sheet that holds names."""
    filename = (upload.name or '').lower()
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise NameImportError('That file is too big (the limit is 2 MB).')

    if filename.endswith(('.xlsx', '.xlsm')):
        try:
            import openpyxl
        except ImportError:
            raise NameImportError('Reading .xlsx files needs the openpyxl package on the server.')
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            sheets = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)])
                      for ws in book.worksheets]
        except Exception:
            raise NameImportError('That file could not be read as an Excel workbook.')
    elif filename.endswith('.xls'):
        try:
            import xlrd
        except ImportError:
            raise NameImportError('Reading .xls files needs the xlrd package on the server.')
        try:
            book = xlrd.open_workbook(file_contents=data)
            sheets = [(sh.name, [[sh.cell_value(r, c) for c in range(sh.ncols)]
                                 for r in range(sh.nrows)]) for sh in book.sheets()]
        except Exception:
            raise NameImportError('That file could not be read as an Excel workbook.')
    elif filename.endswith(('.csv', '.tsv')):
        text = _decode(data)
        delimiter = '\t' if filename.endswith('.tsv') else ','
        sheets = [('CSV file', list(csv.reader(io.StringIO(text), delimiter=delimiter)))]
    elif filename.endswith('.txt'):
        return _non_empty([('Text file', names_from_text(_decode(data)))])
    else:
        raise NameImportError('Please upload an .xls, .xlsx, .csv or .txt file.')

    return _non_empty([(label, names_from_rows(rows)) for label, rows in sheets])


def _non_empty(blocks):
    blocks = [(label, names) for label, names in blocks if names]
    if not blocks:
        raise NameImportError('No names were found in that file.')
    return blocks
