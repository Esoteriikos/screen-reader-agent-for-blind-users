from sra.actions import parse, propose
from sra.tree import Node, Tree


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


def test_typed_text_may_contain_separator_words() -> None:
    assert parse("type Meet me in London into Your message") == (
        "fill",
        "your message",
        "Meet me in London",
    )
    assert parse("type To Sam in the Subject field") == ("fill", "subject", "To Sam")


def test_same_name_twice_is_never_picked_silently() -> None:
    nodes = [
        Node("a", "button", "Submit", landmark="form Billing"),
        Node("b", "button", "Submit", landmark="form Reviews"),
    ]
    p = propose(Tree("u", "t", nodes), "click Submit")
    assert p.action is None
    assert [a.ref for a in p.choices] == ["a", "b"]
    assert "form Billing" in p.message and "form Reviews" in p.message


def test_repeated_link_to_one_place_is_one_choice() -> None:
    nodes = [Node(r, "link", "Heatwave", "a", href="s6.html") for r in ("a", "b")]
    p = propose(Tree("u", "t", nodes), "open Heatwave")
    assert p.action is not None and p.action.ref == "a"


def test_enter_in_a_form_field_is_irreversible(tree) -> None:
    pressed = propose(tree, "press enter in Full name").action
    assert pressed is not None and pressed.irreversible
    search = propose(tree, "press enter in Search the site").action
    assert search is not None and not search.irreversible


def test_password_is_not_spoken() -> None:
    node = Node("p", "textbox", "Password", "input", input_type="password")
    p = propose(Tree("u", "t", [node]), "type hunter2 into Password")
    assert p.action is not None and p.action.text == "hunter2"
    assert "hunter2" not in p.message


def test_irreversible_words() -> None:
    assert not Node("x", "link", "Unions reach pay deal", "a").irreversible
    assert not Node("x", "button", "Search", input_type="submit", landmark="search").irreversible
    assert Node("x", "button", "Delete account").irreversible
    assert Node("x", "button", "Pay £20").irreversible
    assert Node("x", "link", "Send", "a").irreversible
    assert not Node("x", "button", "Next").irreversible
    assert not Node("x", "textbox", "Delete").irreversible


def test_radio_is_found_by_its_group() -> None:
    nodes = [
        Node("a", "radio", "Yes", group="Right to work"),
        Node("b", "radio", "Yes", group="Driving licence"),
    ]
    p = propose(Tree("u", "t", nodes), "choose Yes for Driving licence")
    assert p.action is not None and (p.action.kind, p.action.ref) == ("check", "b")
    assert "Driving licence" in p.message


def test_typing_and_choosing_follow_the_kind_of_field(tree) -> None:
    on_drop_down = propose(tree, "type parking fine into Topic").action
    assert on_drop_down is not None
    assert (on_drop_down.kind, on_drop_down.text) == ("select", "Parking fine")
    station = Node("s", "combobox", "From", "input", input_type="text")
    with_suggestions = propose(Tree("u", "t", [station]), "choose York in From").action
    assert with_suggestions is not None
    assert (with_suggestions.kind, with_suggestions.text) == ("fill", "York")
