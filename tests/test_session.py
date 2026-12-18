"""Overload warning and camera status texts."""

from coruja.session import LoadMonitor


def test_overload_needs_a_streak_and_has_hysteresis(qtbot):
    values = iter([90, 90, 70, 90, 90, 90, 80, 60, 60, 50, 60])
    monitor = LoadMonitor(sampler=lambda: next(values))
    changes: list[bool] = []
    monitor.overloaded.connect(changes.append)
    for _ in range(6):
        monitor.sample()
    assert changes == [True]  # a dip under HIGH restarts the count
    for _ in range(5):
        monitor.sample()
    assert changes == [True, False]  # back to normal only after 3 samples under LOW
    assert monitor.is_overloaded is False


def test_real_sampler_returns_a_percentage(qtbot):
    monitor = LoadMonitor()
    monitor.sample()
    # CPU times advance in steps of about 10 ms: two readings in a row can give over 100%.
    qtbot.wait(300)
    assert 0 <= monitor._sampler() <= 100
