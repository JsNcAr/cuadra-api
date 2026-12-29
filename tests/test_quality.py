"""Flags and grouping, on invented values."""

from dataclasses import replace
from pathlib import Path

from cuadra.pipeline.quality.conflicts import find
from cuadra.pipeline.quality.conflicts import load_rules as load_conflict_rules
from cuadra.pipeline.quality.flags import Offer, cross_field, load_rules, outliers
from cuadra.pipeline.quality.labels import score
from cuadra.pipeline.quality.matching import group
from cuadra.pipeline.quality.matching import load_rules as load_matching_rules

RULES = load_rules(Path(__file__).resolve().parent.parent / "config/outliers.toml")
MATCHING = load_matching_rules(
    Path(__file__).resolve().parent.parent / "config/matching.toml"
)
CONFLICTS = load_conflict_rules(
    Path(__file__).resolve().parent.parent / "config/conflicts.toml"
)
HOME = Offer(1, "sale", 400_000_000, 80.0, 3, None, 1, 1, 4, True)


def test_values_that_disagree_are_flagged() -> None:
    offers = [
        HOME,
        replace(HOME, listing_id=2, price_cop=40_000_000),
        replace(HOME, listing_id=3, area_m2=20.0),
        replace(
            HOME,
            listing_id=4,
            operation="rent",
            price_cop=1_000_000,
            admin_fee_cop=2_000_000,
        ),
    ]
    assert sorted((f.listing_id, f.rule) for f in cross_field(offers, RULES)) == [
        (2, "price_m2_range"),
        (3, "area_per_bedroom"),
        (4, "admin_fee_over_rent"),
    ]


def test_a_price_far_from_similar_homes_is_flagged() -> None:
    similar = [
        replace(HOME, listing_id=n, price_cop=400_000_000 + n * 1_000_000)
        for n in range(40)
    ]
    odd = replace(HOME, listing_id=99, price_cop=2_000_000_000)
    found = outliers([*similar, odd], RULES)
    assert [f.listing_id for f in found] == [99]
    assert found[0].score is not None and found[0].score > 5
    # Too few to compare with: nothing is said.
    assert outliers([*similar[:10], odd], RULES) == []


def test_a_group_never_chains_homes_that_differ() -> None:
    assert group([(1, 2), (2, 3)]) == [[1, 2]]
    assert group([(3, 2), (1, 2), (1, 3), (8, 9)]) == [[1, 2, 3], [8, 9]]


def test_precision_counts_one_verdict_per_property(tmp_path: Path) -> None:
    path = tmp_path / "matches.csv"
    path.write_text(
        "verdict,property\ny,1\nn:other floor,1\ny,2\n,3\nd,4\n",
        encoding="utf-8",
        newline="",
    )
    assert score(path) == {"judged": 2, "doubtful": 1, "right": 0.5}


def test_conflicts_name_the_field_the_sources_disagree_about() -> None:
    def conflicts(text: str, block: int = 4, parking: int | None = 1) -> list[str]:
        return find(4, 4, block, parking, text, CONFLICTS)

    assert conflicts("Estrato 4, 1 garaje y 2 parqueaderos de visitantes") == []
    assert conflicts("", block=5) == []  # a neighbouring level
    assert conflicts("", block=2) == ["stratum"]
    assert conflicts("ESTRATO: 3, con 2 parqueaderos") == [
        "parking_spaces",
        "stratum",
    ]
    assert conflicts("2 garajes", parking=None) == []
