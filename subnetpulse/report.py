"""Plain-language summaries shared by the CLI and dashboard."""
from .metrics import compute_metrics


def render_report(snapshot, previous=None, alerts=()):
    metrics = compute_metrics(snapshot, previous)
    entropy = metrics["weight_entropy"]
    weight_text = "unavailable" if entropy is None else f"{entropy:.2f} bits"
    shares = metrics["emission_share"]
    lines = [
        f"{snapshot.get('name') or 'Subnet'} (#{snapshot['netuid']})",
        f"Health score: {metrics['health_score']:.1f}/100",
        f"{metrics['active']} of {metrics['neurons']} neurons are active, including "
        f"{metrics['active_validators']} active validators.",
        f"The largest staker holds {metrics['stake_top1']:.1%}. The top five hold "
        f"{metrics['stake_top5']:.1%}. Stake Nakamoto coefficient: {metrics['nakamoto']}.",
        f"Incentive entropy: {metrics['incentive_entropy']:.2f} bits. "
        f"Mean validator weight entropy: {weight_text}.",
        f"Total emission: {metrics['emission_total']:.4g}. "
        f"Largest neuron emission share: {max(shares.values(), default=0):.1%}.",
    ]
    if previous is not None:
        lines.append(f"Churn: {metrics['churn']:.1%} "
                     f"({metrics['added']} added, {metrics['deregistered']} removed).")
    else:
        lines.append("Churn is unavailable until a second snapshot is collected.")
    lines.append("Alerts")
    lines.extend(f"- {alert['message']}" for alert in alerts)
    if lines[-1] == "Alerts":
        lines.append("No anomalies detected with the available data.")
    return "\n".join(lines)
