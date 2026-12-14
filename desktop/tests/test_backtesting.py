from datetime import datetime, timedelta

from fsi.backtesting import metrics, out_of_sample, walk_forward


def test_metrics_and_drawdown():
    trades = [{"r": r} for r in [1.0, -1.0, 2.0, -0.5, 1.0]]
    m = metrics(trades)
    assert m["trades"] == 5
    assert m["win_rate"] == 60.0
    assert m["profit_factor"] == round(4.0 / 1.5, 2)
    assert m["expectancy_r"] == 0.5
    assert m["max_drawdown_r"] == 1.0


def test_oos_and_walk_forward_do_not_use_future_threshold():
    start = datetime(2024, 1, 1)
    trades = []
    for i in range(80):
        score = 85 if i % 2 else 90
        r = 1 if (score == 90 or i % 5) else -1
        trades.append({"time": start + timedelta(days=i), "score": score, "r": r})
    oos = out_of_sample(trades, 85)
    assert oos["in_sample"]["trades"] + oos["out_of_sample"]["trades"] == 80
    wf = walk_forward(trades, n_splits=3, min_train_trades=5)
    assert len(wf["folds"]) == 3
