from sra.summarise import RuleSummariser, ScriptedSummariser, tree_as_text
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


def test_scripted_falls_back_to_rules(tree) -> None:
    s = ScriptedSummariser({"Other": "x"})
    assert "Page:" in s.summarise(tree)


def test_tree_as_text_has_refs(tree) -> None:
    text = tree_as_text(tree)
    assert "[e22] button, Send message" in text
