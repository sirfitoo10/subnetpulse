"""Heuristic alerts for changes in subnet health."""
from itertools import combinations
from math import sqrt
from statistics import mean, pstdev

from .metrics import compute_metrics, weight_vector


def detect_anomalies(snapshot, history=()):
    """Compare a snapshot with earlier snapshots in chronological order."""
    history = list(history)
    alerts = []

    def alert(kind, message):
        alerts.append({"kind": kind, "message": message})

    if history:
        previous = history[-1]
        current = compute_metrics(snapshot, previous)
        baseline = compute_metrics(previous)
        removed = current["deregistered"]
        if removed >= 2 and removed >= 0.10 * baseline["neurons"]:
            alert("deregistration_spike", f"{removed} neuron identities disappeared.")
        jump = current["stake_top1"] - baseline["stake_top1"]
        if jump >= 0.10:
            alert("concentration_jump", f"Top stake share rose by {jump:.1%} of total stake.")
        totals = [compute_metrics(row)["emission_total"] for row in history]
        if len(totals) >= 3:
            average = mean(totals)
            deviation = pstdev(totals)
            difference = current["emission_total"] - average
            if deviation and abs(difference / deviation) >= 3:
                alert("emission_z_score", f"Total emission is {difference / deviation:+.2f} standard deviations from its recent mean.")

    validators = []
    for row in snapshot["neurons"]:
        if row["validator_permit"]:
            vector = weight_vector(row)
            norm = sqrt(sum(weight * weight for weight in vector.values()))
            if norm:
                validators.append((row["uid"], {uid: weight / norm for uid, weight in vector.items()}))
    for (first, left), (second, right) in combinations(validators, 2):
        similarity = sum(weight * right.get(uid, 0) for uid, weight in left.items())
        if similarity > 0.95:
            alert("weight_copying", f"Validators {first} and {second} have cosine similarity {similarity:.3f}.")
    return alerts


def collect(source, store, netuid, history=None):
    """Fetch and persist a snapshot together with its alerts."""
    snapshot = source.fetch_snapshot(netuid)
    if history is None:
        history = store.load_series(netuid)
    alerts = detect_anomalies(snapshot, history)
    store.save_snapshot(snapshot, alerts=alerts)
    return snapshot, history[-1] if history else None, alerts
