"""Clients: tokens, rights and the command line (ADR-0026)."""

import json
import os

import pytest

from archive.__main__ import main
from archive.service.agent_tools import AGENT_SPECS
from archive.service.clients import (
    OWNER,
    READ_TOOLS,
    USER_TOOLS,
    WRITE_TOOLS,
    Client,
    ClientRegistry,
    token_hash,
)
from archive.service.daemon import Engine

ALL = {s["function"]["name"] for s in Engine.specs()}


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))

    def run(*args):
        code = main(["client", *args])
        out = capsys.readouterr()
        return code, out.out.strip() or out.err.strip()

    run.path = tmp_path / "clients.json"
    return run


def _add(cli, *args):
    code, out = cli("add", *args)
    assert code == 0, out
    return out.rsplit(" ", 1)[1]


def test_every_tool_needs_exactly_one_right():
    sets = (READ_TOOLS, WRITE_TOOLS, USER_TOOLS)
    assert set().union(*sets) == ALL
    assert sum(map(len, sets)) == len(ALL)
    assert all(OWNER.offers(t) for t in ALL) and OWNER.describe() == ""
    assert not Client("x", read=True, write=True, users=None).offers("a_new_tool")


def test_rights_decide_which_tools_a_client_has():
    def offered(**kw):
        return {t for t in ALL if Client("x", **kw).offers(t)}

    assert offered() == set()
    assert offered(read=True) == READ_TOOLS
    assert offered(write=True) == WRITE_TOOLS
    assert offered(users=frozenset({"ada"})) == offered(users=None) == USER_TOOLS
    assert "memory_remember" in {s["function"]["name"] for s in AGENT_SPECS} & WRITE_TOOLS


@pytest.mark.parametrize(
    ("args", "ok"),
    [
        ({"user": "ada"}, True),
        ('{"user": "ada"}', True),
        ({"user": "Ada"}, False),
        ({"user": "ada "}, False),
        ({"user": "can"}, False),
        ({"user": "axiom"}, False),
        ({"user": ""}, False),
        ({"user": None}, False),
        ({"user": 0}, False),
        ({}, False),
        (None, False),
    ],
)
def test_a_client_names_only_its_users(args, ok):
    c = Client("x", users=frozenset({"ada"}))
    assert (c.refusal("chat_recall", args) is None) is ok
    common = Client("x", users=frozenset({""}))
    assert (common.refusal("chat_recall", args) is None) is (
        args in ({"user": ""}, {"user": None}, {"user": 0}, {}, None)
    )


def test_command_line_makes_changes_and_removes_clients(cli, tmp_path):
    reg = ClientRegistry(cli.path, "main")
    token = _add(cli, "laptop", "--write", "--all-users")
    assert token not in cli.path.read_text() and token_hash(token) in cli.path.read_text()
    if os.name != "nt":
        assert cli.path.stat().st_mode & 0o077 == 0
    c = reg.by_token(token)
    assert (c.name, c.read, c.write, c.users) == ("laptop", True, True, None)
    assert reg.by_token("main") is OWNER
    assert reg.by_token("") is None and reg.by_token(token + "x") is None

    assert cli("set", "laptop", "--user", "ada", "--common")[0] == 0
    c = reg.by_token(token)  # same token, new rights, no restart
    assert (c.read, c.write, c.users) == (True, False, frozenset({"ada", ""}))
    assert "laptop: facts: read; chat and files: user 'ada' and the common memory" in cli("list")[1]

    new = cli("rotate", "laptop")[1].rsplit(" ", 1)[1]
    assert reg.by_token(token) is None and reg.by_token(new).name == "laptop"
    assert cli("remove", "laptop") == (0, "ok: laptop removed")
    assert reg.by_token(new) is None


@pytest.mark.parametrize(
    "args",
    [
        ("add", "owner"),
        ("add", "Laptop"),
        ("add", "a b"),
        ("add", "x", "--no-read"),
        ("add", "x", "--user", "axiom"),
        ("add", "x", "--user", ""),
        ("add", "x", "--all-users", "--common"),
        ("set", "nobody"),
        ("rotate", "nobody"),
        ("remove", "nobody"),
        ("remove", "owner"),
    ],
)
def test_command_line_refuses(cli, args):
    code, out = cli(*args)
    assert code == 1 and out.startswith("error: ") and not cli.path.exists()


def test_add_does_not_replace_a_client(cli):
    token = _add(cli, "x")
    assert cli("add", "x", "--write")[0] == 1
    assert ClientRegistry(cli.path, "main").by_token(token).write is False


def test_a_new_client_can_only_read(cli):
    reg = ClientRegistry(cli.path, "main")
    c = reg.by_token(_add(cli, "new"))
    assert {t for t in ALL if c.offers(t)} == READ_TOOLS
    assert cli("set", "new", "--write", "--all-users")[0] == 0
    assert cli("set", "new")[0] == 0  # `set` starts from the same default
    assert "new: facts: read; chat and files: no user" in cli("list")[1]
    c = reg.by_token(_add(cli, "writer", "--no-read", "--write"))
    assert {t for t in ALL if c.offers(t)} == WRITE_TOOLS


def test_only_axiom_and_the_owner_use_the_user_axiom(cli):
    def may(client):
        return client.refusal("chat_recall", {"user": "axiom"}) is None

    reg = ClientRegistry(cli.path, "main")
    assert may(OWNER)
    everyone = reg.by_token(_add(cli, "everyone", "--all-users"))
    assert not may(everyone) and everyone.refusal("chat_recall", {"user": "ada"}) is None
    assert "every user except 'axiom'" in everyone.describe()
    assert not may(Client("x", users=frozenset({"axiom"})))  # a file edited by hand
    axiom = reg.by_token(_add(cli, "axiom", "--user", "axiom"))
    assert may(axiom) and axiom.refusal("chat_recall", {"user": "ada"}) is not None
    assert may(Client("axiom", users=None)) and not may(Client("axiom"))


@pytest.mark.parametrize("damage", ["text", "users", "read", "name"])
def test_a_damaged_file_lets_only_the_owner_in(cli, damage):
    token = _add(cli, "x", "--user", "ada")
    data = json.loads(cli.path.read_text())
    row = data["clients"]["x"]
    if damage == "users":
        row["users"] = "ada"
    elif damage == "read":
        del row["read"]
    elif damage == "name":
        data["clients"]["owner"] = data["clients"].pop("x")
    cli.path.write_text("{" if damage == "text" else json.dumps(data))
    reg = ClientRegistry(cli.path, "main")
    assert reg.by_token(token) is None and reg.by_token("main") is OWNER
    assert cli("add", "y")[0] == 1  # and nothing overwrites it
