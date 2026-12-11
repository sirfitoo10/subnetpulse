"""Health metrics for one metagraph and its optional predecessor."""
from math import log2


def _shares(values):
    total = sum(values)
    return [value / total for value in values] if total else [0.0] * len(values)


def entropy(values):
    """Shannon entropy in bits."""
    return -sum(p * log2(p) for p in _shares(list(values)) if p > 0)


def weight_vector(neuron):
    weights = neuron.get("weights") or {}
    items = weights.items() if isinstance(weights, dict) else weights
    return {str(uid): weight for uid, weight in items if weight > 0}


def membership(snapshot):
    return {(row["uid"], row.get("hotkey")) for row in snapshot["neurons"]}


def compute_metrics(snapshot, previous=None):
    neurons = snapshot["neurons"]
    stakes = sorted((max(0, row["stake"]) for row in neurons), reverse=True)
    shares = _shares(stakes)
    half = sum(stakes) / 2
    accumulated = nakamoto = 0
    for index, stake in enumerate(stakes, 1):
        accumulated += stake
        if accumulated > half:
            nakamoto = index
            break
    incentives = [max(0, row["incentive"]) for row in neurons]
    emissions = [max(0, row["emission"]) for row in neurons]
    vectors = [weight_vector(row) for row in neurons if row["validator_permit"]]
    entropies = [entropy(vector.values()) for vector in vectors if vector]
    active = sum(bool(row["active"]) for row in neurons)
    current = membership(snapshot)
    before = membership(previous) if previous is not None else current
    removed = len(before - current)
    added = len(current - before)
    churn = len(before ^ current) / max(1, len(before | current))
    top1 = max(shares, default=0.0)
    incentive_entropy = entropy(incentives)
    distribution = incentive_entropy / log2(len(neurons)) if len(neurons) > 1 else 0
    stake_diversity = 1 - top1 if accumulated else 0
    health = 100 * (0.4 * active / max(1, len(neurons))
                    + 0.35 * stake_diversity + 0.25 * distribution) * (1 - churn)
    return {
        "neurons": len(neurons), "active": active,
        "active_validators": sum(bool(row["active"] and row["validator_permit"])
                                 for row in neurons),
        "stake_top1": top1, "stake_top5": sum(shares[:5]), "nakamoto": nakamoto,
        "incentive_entropy": incentive_entropy,
        "weight_entropy": sum(entropies) / len(entropies) if entropies else None,
        "emission_total": sum(emissions),
        "emission_share": dict(zip((row["uid"] for row in neurons), _shares(emissions))),
        "added": added, "deregistered": removed, "churn": churn,
        "health_score": round(health, 1),
    }
