from hdvc.rng import Streams


def test_named_streams_are_reproducible_and_independent():
    a, b = Streams(7), Streams(7)
    assert (a.get("x").random(5) == b.get("x").random(5)).all()
    assert not (a.get("x").random(5) == a.get("y").random(5)).all()
    assert not (Streams(7).get("x").random(5) == Streams(8).get("x").random(5)).all()
