"""Conversations and files through the MCP service (T-135, ADR-0025)."""

import base64
import contextlib
import json
import re
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from archive.embed import get_embedder
from archive.service import conversations as C
from archive.service.config import Settings
from archive.service.daemon import Engine
from archive.vb5 import Archive

NOW = datetime(2026, 9, 16, 12, 0, tzinfo=UTC)
TRIP = [
    {"speaker": "Ada", "text": "I adopted a cat yesterday, her name is Pamuk."},
    {"speaker": "Can", "text": "Great! I will bring the ladder on Tusday."},
]


def open_engine(tmp_path, **kw):
    eng = Engine(
        Settings(home=tmp_path / "home", embedder="hashing", **kw),
        clock=lambda: NOW,
    )
    assert eng.ready.wait(30)
    assert eng.error is None
    return eng


@pytest.fixture
def eng(tmp_path):
    (tmp_path / "home").mkdir()
    e = open_engine(tmp_path)
    yield e
    with contextlib.suppress(RuntimeError):  # the test may have closed it to look at the file
        e.close()


def save(eng, turns=TRIP, **kw):
    out = eng.call("s", "chat_save", {"turns": turns, **kw})
    assert out.startswith("ok:"), out
    return re.search(r"session (\S+)", out)[1]


def emptied(folder):
    """The received copy goes in a callback, just after the file counts as read."""
    end = time.monotonic() + 10
    while list(folder.iterdir()) and time.monotonic() < end:
        time.sleep(0.02)
    return not list(folder.iterdir())


def db(eng, name="conversations.sqlite3"):
    return eng.settings.home / name


def test_the_service_offers_the_tools_and_none_that_deletes(eng):
    names = [s["function"]["name"] for s in eng.specs()]
    assert len(names) == len(set(names)) and set(names) >= C.CHAT_TOOLS
    assert not any(w in n for n in names for w in ("forget", "delete", "purge", "remove", "edit"))


def test_save_recall_and_read(eng):
    assert eng.call("s", "chat_recall", {"question": "cat?"}) == (
        "no conversations or files are saved"
    )
    sid = save(eng)
    out = eng.call("other", "chat_recall", {"question": "What is the name of Ada's cat?"})
    assert "Pamuk" in out and f"(id={sid}:00000)" in out and "2026-09-15" in out  # yesterday
    assert save(eng, [{"speaker": "Ada", "text": "Bring the paint too."}], session_id=sid) == sid
    listed = eng.call("s", "chat_read", {})
    assert listed == f"{sid} 2026-09-16: 3 messages, Ada, Can"
    assert "paint" in eng.call("s", "chat_read", {"id": sid})
    assert "paint" not in eng.call("s", "chat_read", {"id": sid, "start": 0, "user": "x"})


def test_the_shared_graph_is_another_memory(eng):
    """The live graph, its search and its ids do not see conversations."""
    eng.call("s", "memory_remember", {"label": "Ladder", "text": "in the shed", "kind": "fact"})
    before = eng.registry.store.count_nodes()
    sid = save(eng)
    eng.call("s", "file_add", {"name": "a.txt", "text": "Pamuk eats fish."})
    assert eng.registry.store.count_nodes() == before
    assert "Pamuk" not in eng.call("s", "ltm_search", {"query": "Pamuk cat", "k": 20})
    assert "shed" not in eng.call("s", "chat_recall", {"question": "Where is the ladder?"})
    # a message id can never revise a graph node by accident
    out = eng.call("s", "memory_revise", {"node_id": f"{sid}:00000", "text": "x"})
    assert out.startswith("not found")


def test_a_corrected_message_keeps_every_earlier_text(eng):
    sid = save(eng)
    mid = f"{sid}:00001"
    for text in ("I will bring the ladder on Thusday.", "I will bring the ladder on Thursday."):
        assert eng.call("s", "chat_revise", {"id": mid, "text": text}).startswith("ok:")
    found = eng.call("s", "chat_recall", {"question": "When does Can bring the ladder?"})
    assert "on Thursday." in found and "Tusday" not in found and "Thusday" not in found
    read = eng.call("s", "chat_read", {"id": mid})
    assert read.index("Tusday") < read.index("Thusday")  # oldest first
    assert "on Thursday." in read and "Pamuk" in read  # with its neighbour
    for bad in ("", "  "):
        assert "not deleted" in eng.call("s", "chat_revise", {"id": mid, "text": bad})
    for ref in ("#1", sid, f"{sid}:00009", "nope:00001"):
        assert eng.call("s", "chat_revise", {"id": ref, "text": "x"}).startswith("error: NotFound")


def test_a_failed_correction_changes_nothing(eng, monkeypatch):
    sid = save(eng)
    store = eng.run(lambda: eng.conversations.memory().system.store)
    monkeypatch.setattr(type(store), "add_episode", lambda *a: (_ for _ in ()).throw(OSError("x")))
    assert "error" in eng.call("s", "chat_revise", {"id": f"{sid}:00001", "text": "new"})
    monkeypatch.undo()
    assert "Tusday" in eng.call("s", "chat_read", {"id": sid})


def test_a_users_own_forget_also_removes_the_earlier_texts(eng):
    """ADR-0024: the library deletes for good, the history of corrections included."""
    sid = save(eng)
    eng.call("s", "chat_revise", {"id": f"{sid}:00001", "text": "I bring it on Thursday."})
    eng.close()
    with Archive.open(str(db(eng)), config={"embedder": "hashing"}) as mem:
        mem.forget(ids=[f"{sid}:00001"])
    raw = b"".join(p.read_bytes() for p in eng.settings.home.glob("conversations.sqlite3*"))
    assert b"Tusday" not in raw and b"Thursday" not in raw and b"Pamuk" in raw


def test_users_do_not_mix(eng):
    save(eng, user="ada")
    save(eng, [{"speaker": "Eve", "text": "My cat is called Boncuk."}], user="eve")
    out = eng.call("s", "chat_recall", {"question": "What is the cat called?", "user": "eve"})
    assert "Boncuk" in out and "Pamuk" not in out
    out = eng.call("s", "chat_recall", {"question": "cat?", "user": "bob"})
    assert out == "no conversations or files are saved for user 'bob'"
    assert eng.call("s", "chat_read", {}) == "no conversations are saved"


def test_a_session_has_one_day_and_dates_are_checked(eng):
    sid = save(eng, date="2026-09-01")
    one = [{"speaker": "Ada", "text": "later"}]
    out = eng.call("s", "chat_save", {"turns": one, "session_id": sid})
    assert out.startswith("error") and "start a new session" in out
    assert save(eng, one, session_id=sid, date="2026-09-01") == sid
    assert eng.call("s", "chat_save", {"turns": one, "date": "soon"}).startswith("error")
    assert eng.call("s", "chat_save", {"turns": one, "session_id": "s0"}).startswith("error")


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"turns": []},
        {"turns": "hi"},
        {"turns": ["hi"]},
        {"turns": [{"text": "no speaker"}]},
        {"turns": [{"speaker": "A", "text": " "}]},
        {"turns": [{"speaker": "A", "text": "x"}] * 201},
        {"turns": TRIP, "nope": 1},
    ],
)
def test_bad_input_is_an_error_text(eng, args):
    assert eng.call("s", "chat_save", args).startswith("error:")
    assert eng.call("s", "chat_read", {}) == "no conversations are saved"


def test_periods_missing_answers_and_replaced_facts(eng):
    day = "I live in Izmir now."
    save(eng, [{"speaker": "Ada", "text": day}], date="2026-06-01")
    save(eng, [{"speaker": "Ada", "text": "I live in Ankara now."}], date="2026-09-08")
    out = eng.call("s", "chat_recall", {"question": "Where does Ada live?"})
    assert "newer information exists: 2026-09-08" in out  # updates
    out = eng.call("s", "chat_recall", {"question": "Where did Ada live?", "until": "2026-06-30"})
    assert "Izmir" in out
    assert eng.call("s", "chat_recall", {"question": "x", "since": "soon"}).startswith("error")
    filler = [{"speaker": "Can", "text": f"garden soup recipe number {i}"} for i in range(30)]
    save(eng, filler)
    out = eng.call("s", "chat_recall", {"question": "quantum chromodynamics lattice?"})
    assert out.startswith("Note: this memory may not contain the answer")  # no_match


def test_secrets_are_hidden_in_messages_and_in_files(eng):
    key = "ghp_" + "a1B2" * 10
    save(eng, [{"speaker": "Ada", "text": f"the token is {key}"}])
    data = base64.b64encode(f"deploy notes\n\ntoken {key}".encode()).decode()
    assert eng.call("s", "file_add", {"name": "n.txt", "content_base64": data}).startswith("ok:")
    assert eng.conversations.memory().wait_files(20)
    assert "REDACTED" in eng.call("s", "chat_recall", {"question": "deploy notes file n.txt?"})
    eng.close()
    raw = b"".join(p.read_bytes() for p in eng.settings.home.rglob("*") if p.is_file())
    assert key.encode() not in raw


def test_files_are_read_and_the_received_copy_goes(eng):
    sid = save(eng)
    out = eng.call(
        "s",
        "file_add",
        {
            "name": "../../etc/trip?.csv",
            "text": "The ferry leaves at nine from the old harbour.",
            "note": "trip plan",
            "session_id": sid,
        },
    )
    assert out.startswith("ok:") and out.endswith("read"), out
    assert "ferry" in eng.call(
        "s", "chat_recall", {"question": "When does the ferry leave the harbour?"}
    )
    assert "trip plan" in eng.call("s", "file_list", {})
    home = eng.settings.home
    assert emptied(home / "incoming")
    assert not (home / "conversations.sqlite3.files").exists()
    for bad in (
        {"name": "a.txt"},
        {"name": "a.txt", "text": "x", "content_base64": "eA=="},
        {"name": "a.txt", "content_base64": "%%"},
        {"name": "a.txt", "text": " "},
        {"name": "a.txt", "text": "x", "session_id": "s0"},
        {"name": "a.txt", "text": "x", "date": "soon"},
    ):
        assert eng.call("s", "file_add", bad).startswith("error"), bad
    assert emptied(home / "incoming")


def test_a_file_kind_without_a_processor_is_said_to_be_unread(eng):
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 40).decode()
    out = eng.call("s", "file_add", {"name": "cat.png", "content_base64": png, "note": "Pamuk"})
    assert "not read: found only by name, date and note" in out and "ocr: off" in out


def test_files_can_be_switched_off_and_a_wrong_setting_is_named(tmp_path):
    for spec, want in (("off", "switched off"), ("texts", "ARCHIVE_FILES must be off or some of")):
        (tmp_path / spec / "home").mkdir(parents=True)
        e = open_engine(tmp_path / spec, files=spec)
        assert want in e.call("s", "file_add", {"name": "a.txt", "text": "x"})
        assert e.call("s", "memory_remember", {"label": "still works"}).startswith("ok")
        e.close()


def test_a_restart_finishes_reading_a_file(tmp_path, monkeypatch):
    (tmp_path / "home").mkdir()
    e = open_engine(tmp_path)
    monkeypatch.setattr(C, "WAIT_S", 0.0)
    monkeypatch.setattr(C.ConversationMemory, "_process_file", lambda *a, **k: False)
    out = e.call("s", "file_add", {"name": "a.txt", "text": "The ferry leaves at nine."})
    assert "still being read" in out
    e.close()
    monkeypatch.undo()
    incoming = tmp_path / "home" / "incoming"
    assert len(list(incoming.iterdir())) == 1
    (incoming / "half").mkdir()  # an add that never finished
    e = open_engine(tmp_path)
    e.call("s", "file_list", {})
    assert e.conversations.memory().wait_files(20)
    assert e.call("s", "file_list", {}).endswith("read")
    assert emptied(incoming)
    e.close()


def test_the_loaded_model_is_shared_and_nothing_is_made_before_use(tmp_path, monkeypatch):
    import archive.vb3_aio as A

    (tmp_path / "home").mkdir()
    emb = get_embedder("hashing")
    e = Engine(Settings(home=tmp_path / "home", embedder="hashing"), embedder=emb)
    assert e.ready.wait(30) and not db(e).exists()
    monkeypatch.setattr(A, "get_embedder", lambda *a, **k: pytest.fail("loaded a second model"))
    save(e)
    save(e, user="ada")
    assert e.conversations.memory().system.embedder is emb
    assert e.conversations.view("ada").system.embedder is emb
    e.close()


def test_an_embedder_vb5_does_not_know_only_stops_these_tools(tmp_path):
    (tmp_path / "home").mkdir()
    emb = get_embedder("hashing")
    e = Engine(Settings(home=tmp_path / "home", embedder="sif"), embedder=emb)
    assert e.ready.wait(30)
    assert "conversations need one of the embedders" in e.call("s", "chat_read", {})
    assert e.call("s", "memory_remember", {"label": "x"}).startswith("ok")
    e.close()


def test_conversations_survive_a_restart_and_calls_from_many_threads(tmp_path):
    (tmp_path / "home").mkdir()
    e = open_engine(tmp_path)
    outs = []

    def work(i):
        turns = [{"speaker": f"P{i}", "text": f"note{i} about gardens"}]
        outs.append(e.call(f"s{i}", "chat_save", {"turns": turns}))
        outs.append(e.call(f"s{i}", "chat_recall", {"question": f"note{i}?"}))

    ts = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(outs) == 16 and not any(o.startswith("error") for o in outs)
    e.close()
    e = open_engine(tmp_path)
    assert len(e.call("s", "chat_read", {}).splitlines()) == 8
    assert (
        json.loads(
            sqlite3.connect(db(e))
            .execute("SELECT value FROM meta WHERE key='aio_index'")
            .fetchone()[0]
        )["embedder"]
        == "hashing"
    )
    e.close()


def test_pdf_and_word_files_are_read(eng, tmp_path, monkeypatch):
    pytest.importorskip("pypdf")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "unit"))
    import vb42_gen as gen

    pdf, word = tmp_path / "ferry.pdf", tmp_path / "menu.docx"
    gen.make_pdf(pdf, ["The ferry leaves at nine."])
    gen.make_docx(word, ["The soup of the day is lentil."])
    for p in (pdf, word):
        data = base64.b64encode(p.read_bytes()).decode()
        out = eng.call("s", "file_add", {"name": p.name, "content_base64": data})
        assert ": read" in out or "still being read" in out, out
    gen.make_pdf(pdf, [""])  # like a scan: no text layer
    data = base64.b64encode(pdf.read_bytes()).decode()
    eng.call("s", "file_add", {"name": "scan.pdf", "content_base64": data})
    assert eng.conversations.memory().wait_files(20)
    listed = eng.call("s", "file_list", {})
    assert "scan.pdf (2026-09-16, pdf): no text found in it" in listed and "(ocr: off)" in listed
    assert "ferry.pdf (2026-09-16, pdf): read (ocr: off)" in listed and "partly" not in listed
    assert "nine" in eng.call("s", "chat_recall", {"question": "When does the ferry leave?"})
    assert "lentil" in eng.call("s", "chat_recall", {"question": "What is the soup of the day?"})
