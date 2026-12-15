from mariana.commands import SearchMode, parse_search, search_rows
from mariana.search_rank import SearchDocument, rank_documents


def test_ranked_find_respects_text_before_play_and_recommendation_history():
    documents = [
        SearchDocument(40, "Fi Hagat studio", "Fi Hagat", "Nancy Ajram"),
        SearchDocument(21, "Fi Hagat live", "Fi Hagat", "Nancy Ajram", plays=5),
        SearchDocument(71, "Fi Hagat radio", "Fi Hagat", "Nancy Ajram", recommendations=4),
        SearchDocument(81, "Fi Hagta", artist="Nancy Ajram", plays=100),
        SearchDocument(1, "Fi Hagat cover", "Fi Hagat", "Another Artist", plays=200),
    ]
    assert rank_documents(documents, ("artist:Nancy Ajram", "hagat"), limit=4) == [
        (21, "Fi Hagat live"), (71, "Fi Hagat radio"), (40, "Fi Hagat studio"), (81, "Fi Hagta"),
    ]


def test_find_tolerates_transposition_and_accents_without_renumbering():
    documents = [SearchDocument(39, "Beyoncé - Halo"), SearchDocument(42, "Hail")]
    assert rank_documents(documents, ("beyonce", "haol")) == [(39, "Beyoncé - Halo")]
    assert rank_documents(documents, ("halo",), limit=0) == []


def test_find_keeps_literal_regex_and_result_index_modes():
    rows = [(39, "Remix 2022"), (41, "Remix 2023")]
    assert search_rows(rows, parse_search(["rf", "remix", "2022"])) == [rows[0]]
    assert search_rows(rows, parse_search(["find", "--exact", "reimx"])) == []
    request = parse_search([".f2", "--fuzzy", "reimx"])
    assert request.mode == SearchMode.FUZZY
    assert request.result_index == 2
    assert search_rows(rows, request) == rows
    assert parse_search(["find", "--regex", "2022"]).query == ("2022",)
