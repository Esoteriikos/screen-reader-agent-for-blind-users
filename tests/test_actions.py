from sra.actions import parse, propose


def test_parse_click_variants() -> None:
    assert parse("click Send message") == ("click", "send message", "")
    assert parse("Press the Search button.") == ("click", "search", "")
    assert parse("open the Parking link") == ("click", "parking", "")


def test_parse_fill_keeps_casing() -> None:
    assert parse("type Ada Lovelace into Full name") == ("fill", "full name", "Ada Lovelace")
    assert parse("fill in Email address with ada@example.org") == (
        "fill",
        "email address",
        "ada@example.org",
    )


def test_parse_select_and_check() -> None:
    assert parse("choose Parking fine in Topic") == ("select", "topic", "Parking fine")
    assert parse("tick Send me a copy") == ("check", "send me a copy", "")
    assert parse("uncheck the Send me a copy of this message") == (
        "uncheck",
        "send me a copy of this message",
        "",
    )


def test_parse_rejects_non_actions() -> None:
    assert parse("what is the weather") is None
    assert parse("") is None


def test_propose_click_names_role_and_name(tree) -> None:
    p = propose(tree, "click Send message")
    assert p.action is not None
    assert p.action.kind == "click"
    assert p.action.ref == "e22"
    assert "button 'Send message'" in p.message
    assert p.action.irreversible


def test_propose_fill_matches_textbox_only(tree) -> None:
    p = propose(tree, "type Ada into Full name")
    assert p.action is not None and p.action.ref == "e17" and p.action.text == "Ada"


def test_propose_select_resolves_option_case(tree) -> None:
    p = propose(tree, "choose parking fine in topic")
    assert p.action is not None and p.action.kind == "select" and p.action.text == "Parking fine"


def test_propose_select_unknown_option_lists_options(tree) -> None:
    p = propose(tree, "choose Dogs in Topic")
    assert p.action is None
    assert "General enquiry" in p.message


def test_propose_missing_control(tree) -> None:
    p = propose(tree, "click Pay now")
    assert p.action is None
    assert "cannot find" in p.message


def test_propose_fuzzy_partial_name(tree) -> None:
    p = propose(tree, "click bins")
    assert p.action is not None and p.action.ref == "e6"


def test_propose_click_checkbox_becomes_check(tree) -> None:
    p = propose(tree, "click Send me a copy")
    assert p.action is not None and p.action.kind == "check"


def test_search_shortcut(tree) -> None:
    p = propose(tree, "search for bin collection days")
    assert p.action is not None and p.action.ref == "e10"
    assert p.action.text == "bin collection days"


def test_irreversible_words() -> None:
    from sra.tree import Node

    assert Node("x", "button", "Delete account").irreversible
    assert Node("x", "button", "Pay £20").irreversible
    assert Node("x", "link", "Send", "a").irreversible
    assert not Node("x", "button", "Next").irreversible
    assert not Node("x", "textbox", "Delete").irreversible
