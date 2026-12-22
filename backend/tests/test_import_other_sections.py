"""L'écran d'import montre aussi les sections lues automatiquement (bonis, fidélité, règles)."""
from contextlib import contextmanager
from services import pdfplumber_parser as pp

TOC = [('Go to Market - Key Incentive', 3), ('General Rules', 6), ('Loyalty Bonus Cash Program – 2646', 10),
       ('Black Friday Aged Inventory Bonus Cash – 2634M2', 12), ('Addendums', 13),
       ('Finance Prime Rate Landscapes', 18), ('Finance Non- Prime Rate Landscapes', 21), ('Lease Landscapes', 24)]


def test_other_sections_are_listed(monkeypatch):
    class Pdf:
        pages = [None] * 26

    @contextmanager
    def fake_open(_):
        yield Pdf()

    monkeypatch.setattr(pp.pdfplumber, 'open', fake_open)
    monkeypatch.setattr(pp, '_parse_toc', lambda _: TOC)
    got = pp.auto_detect_pages(b'')
    assert [s['name'] for s in got['sections']] == [
        'Finance Prime Rate Landscapes', 'Finance Non-Prime Rate Landscapes', 'Lease Landscapes']
    assert [(s['name'][:14], s['pages']) for s in got['other_sections']] == [
        ('Go to Market -', '4-5'), ('General Rules', '7-9'), ('Loyalty Bonus ', '11'),
        ('Black Friday A', '12'), ('Addendums', '14-17')]
