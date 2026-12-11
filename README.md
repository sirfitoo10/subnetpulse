# SubnetPulse

Track Bittensor subnet health from metagraph snapshots. Python 3.10 or later
is required. The package has no runtime dependencies.

```sh
python -m pip install .
subnetpulse report 1
subnetpulse --db live.sqlite3 report 1 --live
subnetpulse --db live.sqlite3 watch 1 --live --interval 60
subnetpulse --db live.sqlite3 top --limit 10
subnetpulse --db live.sqlite3 serve --live --port 3000 --refresh 60
```

Open http://127.0.0.1:3000 for the dashboard. The index lists the Taoswap
catalog and scores from SQLite. Open a subnet to collect its first snapshot.
The detail page refreshes and collects again when its snapshot is at
least the refresh interval old. An index entry awaiting its first snapshot
can also be populated by running `watch` or `report` for that subnet.
The default source generates demo data. Use dedicated database paths for
demo and live data. Use `watch --once` for a single capture.

Live mode reads Taoswap's public HTTPS API with a 10-second socket timeout
and requires no key. Snapshots track the primary mechanism (mechanism 0)
so UIDs identify individual slots. Taoswap does not always provide weight
vectors. When absent, weight entropy is unavailable and weight-copying
checks use only validators with populated vectors. Failed detail refreshes
display an error and retain the last saved snapshot when available.

Health is a 0–100 heuristic combining active share (40%), stake diversity
(35%), and normalized incentive entropy (25%), discounted by churn.
Stake diversity is one minus the top stake share when stake is positive.
The stake Nakamoto coefficient is the fewest neurons whose combined stake
strictly exceeds 50%. Churn measures changed (UID, hotkey) identities as
a share of all identities seen in the current and previous snapshots.

Alerts flag at least two deregistrations affecting at least 10% of the
previous population, a top-staker share gain of at least 10 percentage
points, an absolute emission z-score of at least 3 with at least three prior
samples and nonzero variance, or validator weight cosine similarity above
0.95. The first two comparisons use the prior snapshot. Emission uses up to
20 prior snapshots.

Run the offline suite with `python -m unittest discover -s tests -v`.
