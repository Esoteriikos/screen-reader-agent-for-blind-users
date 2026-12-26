from sra.summarise import RuleSummariser, tree_as_text
from sra.tree import Node, Tree


def test_rule_summary_names_every_field_and_button(tree) -> None:
    text = RuleSummariser().summarise(tree)
    for n in tree.fields() + tree.by_role("button"):
        assert n.name in text, n.name
    assert "required" in text
    assert "Page: Contact us - Riverside Council" in text


def test_rule_summary_is_shorter_than_tree(tree) -> None:
    text = RuleSummariser().summarise(tree)
    assert len(text.split()) < tree.word_count()


def test_rule_summary_counts_cut_links() -> None:
    nodes = [Node("m", "main", "", "main")] + [
        Node(f"e{i}", "link", f"Story {i}", "a", landmark="main") for i in range(20)
    ]
    text = RuleSummariser(link_budget=5).summarise(Tree("u", "News", nodes))
    assert "Story 4" in text and "Story 5" not in text
    assert "and 15 more" in text


def test_tree_as_text_has_refs(tree) -> None:
    text = tree_as_text(tree)
    assert "[e22] button, Send message" in text


def test_every_link_is_named_or_counted(tree) -> None:
    text = RuleSummariser().summarise(tree)
    for link in tree.by_role("link"):
        assert link.name in text


def test_group_question_is_said_once_and_dialog_first() -> None:
    nodes = [
        Node("d", "dialog", "We use cookies"),
        Node("f", "form", "Application"),
        Node("y", "radio", "Yes", form="f", group="Right to work", states=("not checked",)),
        Node("n", "radio", "No", form="f", group="Right to work", states=("not checked",)),
    ]
    text = RuleSummariser().summarise(Tree("u", "Apply", nodes))
    assert text.count("Right to work") == 1
    assert text.index("We use cookies") < text.index("Application")


def test_long_text_is_counted_and_short_text_is_read(tree) -> None:
    summary = RuleSummariser().summarise(tree)
    assert "Text: Use this form to send a message to the council." in summary
    tree.nodes.append(Node("t", "paragraph", "word " * 40, landmark="main"))
    assert "50 words of text" in RuleSummariser().summarise(tree)
