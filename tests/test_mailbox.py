from datetime import date

from billing.mail_item import sender_matches
from billing.mailbox import _from_criteria, encode_folder, imap_date


def test_shouldEncodeCyrillicFolder():
    assert encode_folder("INBOX") == "INBOX"
    assert encode_folder("Входящие") == "&BBIERQQ+BDQETwRJBDgENQ-"
    assert encode_folder("A&B") == "A&-B"


def test_shouldBuildImapCriteria():
    assert imap_date(date(2026, 10, 1)) == "01-Oct-2026"
    assert _from_criteria(("a", "b", "c")) == ["OR", "FROM", '"a"', "OR", "FROM", '"b"', "FROM", '"c"']
    assert _from_criteria(("a",)) == ["FROM", '"a"']


def test_shouldMatchSenders():
    patterns = ("ric018.ru", "platezhkaric018@mail.ru")
    assert sender_matches("sql@ric018.ru", patterns)
    assert sender_matches("x@mail.ric018.ru", patterns)
    assert sender_matches("platezhkaric018@mail.ru", patterns)
    assert not sender_matches("other@mail.ru", patterns)
    assert not sender_matches("x@notric018.ru", patterns)
