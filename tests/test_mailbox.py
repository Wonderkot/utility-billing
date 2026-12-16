from datetime import date
from io import BytesIO
from unittest.mock import Mock, call

import pytest

from billing.mail_item import sender_matches
from billing.mailbox import MailboxError, YandexMailbox, _from_criteria, _MailboxIMAP, encode_folder, imap_date


@pytest.fixture
def imap_mailbox(monkeypatch):
    connection = Mock()
    connection.select.return_value = ("OK", [b"2"])
    monkeypatch.setattr("billing.mailbox._MailboxIMAP", lambda *_: connection)
    with YandexMailbox("imap.example.test", 993, "user", "password", ("INBOX",)) as mailbox:
        yield mailbox, connection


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


@pytest.mark.parametrize("unrelated_from", [b"unrelated@[", b'"","', b'""()@[\t'])
def test_shouldReadOnlyMatchingMessagesWhenSenderSearchFails(imap_mailbox, caplog, unrelated_from):
    mailbox, connection = imap_mailbox
    unrelated = b"From: " + unrelated_from + b"\r\n\r\n"
    sender = b"From: =?utf-8?q?Billing=2C_Team?=\r\n <bill@sub.example.test>\r\n"
    header = sender + b"\r\n"
    message = sender + b"Subject: Invoice\r\n\r\nBill"
    connection.uid.side_effect = [
        ("NO", [b"Sender search unavailable"]),
        ("OK", [b"11 12 13"]),
        ("OK", [(b"1 (UID 11 BODY[HEADER] {%d}" % len(unrelated), unrelated), b")"]),
        ("OK", [
            (b"9 (UID 90 ENVELOPE ({3}", b"Mon"), b' "receipt UID 12" NIL NIL NIL NIL NIL NIL NIL NIL))',
            (b"1 (BODY[HEADER] {%d}" % len(header), header), b" UID 12)",
        ]),
        ("OK", [
            (b"1 (FLAGS (UID 99) UID 12 BODY[] {%d}" % len(message), message), b")",
        ]),
        ("OK", [b'2 (UID 13 BODY[HEADER] "")']),
    ]

    items = mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test", "bill@other.test"))

    assert [(item.sender, item.subject) for item in items] == [("bill@sub.example.test", "Invoice")]
    connection.select.assert_called_once_with("INBOX", readonly=True)
    window = ("SINCE", "16-Dec-2026", "BEFORE", "16-Jan-2027")
    connection.assert_has_calls([
        call.response("SEARCH"),
        call.uid("SEARCH", *window, "OR", "FROM", '"example.test"', "FROM", '"bill@other.test"'),
        call.response("SEARCH"),
        call.uid("SEARCH", *window),
        call.response("FETCH"),
        call.uid("FETCH", b"11", "(BODY.PEEK[HEADER])"),
        call.response("FETCH"),
        call.uid("FETCH", b"12", "(BODY.PEEK[HEADER])"),
        call.response("FETCH"),
        call.uid("FETCH", b"12", "(BODY.PEEK[])"),
        call.response("FETCH"),
        call.uid("FETCH", b"13", "(BODY.PEEK[HEADER])"),
    ])
    assert "Sender search unavailable" in caplog.text


def test_shouldReportServerReasonWhenDateSearchAlsoFails(imap_mailbox):
    mailbox, connection = imap_mailbox
    connection.uid.side_effect = [("NO", [b"Sender search unavailable"]), ("NO", [b"Search backend failed"])]

    with pytest.raises(MailboxError, match="INBOX.*NO.*Search backend failed"):
        mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",))

    assert connection.uid.call_count == 2


@pytest.mark.parametrize("retry", [False, True])
def test_shouldMatchExactSenderWithQuotedLocalPart(imap_mailbox, retry):
    mailbox, connection = imap_mailbox
    header = b'From: Billing <"bill"@example.test>\r\n\r\n'
    message = header + b"Invoice"
    replies = [("OK", [b"12"])]
    if retry:
        replies.insert(0, ("NO", [b"Sender search unavailable"]))
        replies.append(("OK", [(b"1 (UID 12 BODY[HEADER] {%d}" % len(header), header), b")"]))
    replies.append(("OK", [(b"1 (UID 12 BODY[] {%d}" % len(message), message), b")"]))
    connection.uid.side_effect = replies

    items = mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("bill@example.test",))

    assert [item.sender for item in items] == ["bill@example.test"]
    assert connection.uid.call_args == call("FETCH", b"12", "(BODY.PEEK[])")


@pytest.mark.parametrize(("data", "reason"), [
    ([None], "не вернул однозначный результат"),
    ([b"", b"15"], "не вернул однозначный результат"),
    ([b"bad-uid"], "вернул некорректный UID"),
])
def test_shouldRejectInvalidSearchResults(imap_mailbox, data, reason):
    mailbox, connection = imap_mailbox
    rejected = ("NO", [b"Sender search unavailable"])
    connection.uid.side_effect = [rejected, ("OK", [b""]), rejected, ("OK", data), ("OK", data)]

    assert mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",)) == []
    for _ in range(2):
        with pytest.raises(MailboxError, match=rf"INBOX.*{reason}"):
            mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",))


@pytest.mark.parametrize(("fetch_response", "reason"), [
    (("NO", [b"Message store unavailable"]), "Message store unavailable"),
    (("OK", [(b"1 (UID 404 BODY[HEADER] {25}", b"From: other@else.test\r\n\r\n"), b")"]),
     "не вернул однозначные данные"),
    (("OK", [(b"1 (UID 12 BODY[HEADER] {2}", b"\r\n"), b""]), "не вернул однозначные данные"),
    (("OK", [b'1 (UID 12 BODY[HEADER] "")', b'1 (UID 12 BODY[HEADER] "")']), "не вернул однозначные данные"),
    (("OK", [b'1 (UID 12 BODY[HEADER] NIL)', b'1 (UID 12 BODY[HEADER] "")']), "не вернул однозначные данные"),
])
def test_shouldFailWhenRequestedHeaderIsUnavailable(imap_mailbox, fetch_response, reason):
    mailbox, connection = imap_mailbox
    connection.uid.side_effect = [("NO", [b"Sender search unavailable"]), ("OK", [b"12"]), fetch_response]

    with pytest.raises(MailboxError, match=rf"FETCH BODY\[HEADER\].*INBOX.*uid=b'12'.*{reason}"):
        mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",))


def test_shouldRejectConflictingFromHeaders(imap_mailbox):
    mailbox, connection = imap_mailbox
    connection.uid.side_effect = [
        ("NO", [b"Sender search unavailable"]),
        ("OK", [b"12"]),
        ("OK", [(b"1 (UID 12 BODY[HEADER] {27}", b"From: bill@example.test\r\n\r\n"), b")"]),
        ("OK", [(b"1 (UID 12 BODY[] {32}", b"From: other@else.test\r\n\r\nReceipt"), b")"]),
    ]

    with pytest.raises(MailboxError, match="разные заголовки From"):
        mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",))


def test_shouldRejectBodyLengthThatContradictsReportedSize(imap_mailbox):
    mailbox, connection = imap_mailbox
    connection.uid.side_effect = [
        ("OK", [b"12"]),
        ("OK", [(b"1 (UID 12 RFC822.SIZE 500 BODY[] {27}", b"From: bill@example.test\r\n\r\n"), b")"]),
    ]

    with pytest.raises(MailboxError, match="FETCH BODY.*не вернул однозначные данные"):
        mailbox.fetch(date(2026, 12, 16), date(2027, 1, 15), ("example.test",))


@pytest.mark.parametrize("search_reply", [b"", b"* SEARCH\r\n"])
def test_shouldNotCountBracketedStatusCodesAsSearchData(monkeypatch, search_reply):
    transcript = iter([
        (b"CAPABILITY", b"* CAPABILITY IMAP4rev1\r\n", b"OK ready"),
        (b'LOGIN user "password"', b"", b"OK logged in"),
        (b"EXAMINE INBOX", b"* 0 EXISTS\r\n", b"OK [READ-ONLY] opened"),
        (b'UID SEARCH SINCE 16-Dec-2026 BEFORE 16-Jan-2027 FROM "example.test"',
         b"* SEARCH 404\r\n", b"NO sender index unavailable"),
        (b"UID SEARCH SINCE 16-Dec-2026 BEFORE 16-Jan-2027", search_reply, b"OK [SEARCH 999] vendor status"),
        (b"LOGOUT", b"* BYE closing connection\r\n", b"OK logged out"),
    ])

    class ScriptedIMAP(_MailboxIMAP):
        def open(self, *_):
            self.file = BytesIO(b"* OK ready\r\n")

        def send(self, data):
            tag, command = data.removesuffix(b"\r\n").split(b" ", 1)
            expected, untagged, status = next(transcript)
            assert command == expected
            self.file = BytesIO(untagged + tag + b" " + status + b"\r\n")

        def shutdown(self):
            self.file.close()

    monkeypatch.setattr("billing.mailbox._MailboxIMAP", ScriptedIMAP)
    with YandexMailbox("imap.example.test", 993, "user", "password", ("INBOX",)) as mailbox:
        args = (date(2026, 12, 16), date(2027, 1, 15), ("example.test",))
        if search_reply:
            assert mailbox.fetch(*args) == []
        else:
            with pytest.raises(MailboxError, match="INBOX.*не вернул однозначный результат"):
                mailbox.fetch(*args)
    assert next(transcript, None) is None
