"""Snapshot providers for SubnetPulse."""
import json
from datetime import datetime, timezone
from math import isfinite
from typing import Protocol
from urllib.error import HTTPError
from urllib.request import urlopen


class SourceError(RuntimeError):
    """The snapshot or subnet catalog could not be fetched or decoded."""


class SnapshotSource(Protocol):
    def fetch_snapshot(self, netuid: int) -> dict: ...


def _snapshot(netuid, name, neurons):
    return {
        "netuid": netuid,
        "name": name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "neurons": neurons,
    }


def _number(value):
    number = float(0 if value is None else value)
    if not isfinite(number):
        raise ValueError("expected a finite number")
    return number


def _neuron(row):
    stake = _number(row.get("stake"))
    emission = _number(row.get("emission"))
    trust = _number(row.get("vtrust"))
    weights = row.get("weights") or {}
    items = weights.items() if isinstance(weights, dict) else weights
    permit = row.get("validator_permit")
    if isinstance(permit, str):
        permit = {"true": True, "false": False, "1": True, "0": False}[permit.lower()]
    return {
        "uid": int(row["uid"]), "stake": stake, "emission": emission,
        "incentive": _number(row.get("incentive")),
        "consensus": _number(row.get("consensus")), "validator_trust": trust,
        "active": stake > 0 or emission > 0,
        "last_update": row.get("last_update"),
        "validator_permit": trust > 0 if permit is None else bool(permit),
        "weights": {str(int(uid)): _number(value) for uid, value in items},
        "hotkey": row.get("hotkey"),
    }


class TaoswapSource:
    base_url = "https://api.taoswap.org"

    def __init__(self, timeout: float = 10):
        self.timeout = timeout

    def _get(self, path):
        try:
            with urlopen(self.base_url + path, timeout=self.timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            exc.close()
            raise SourceError(f"Taoswap {path} returned HTTP {exc.code}") from exc
        except (OSError, ValueError) as exc:
            raise SourceError(f"Taoswap {path} failed: {exc}") from exc

    def fetch_snapshot(self, netuid: int) -> dict:
        data = self._get(f"/metagraph/{netuid}/")
        try:
            subnet = data["subnet"]
            if int(subnet["id"]) != netuid:
                raise ValueError("subnet ID does not match")
            rows = data["neurons"]
            if not isinstance(rows, list):
                raise ValueError("expected a neuron list")
            # Analytics identify slots by UID. Keep the primary mechanism.
            neurons = [_neuron(row) for row in rows if int(row.get("mechid", 0)) == 0]
            if len({row["uid"] for row in neurons}) != len(neurons):
                raise ValueError("duplicate neuron UID")
            return _snapshot(netuid, subnet.get("name") or f"Subnet {netuid}", neurons)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise SourceError(f"Invalid Taoswap metagraph for subnet {netuid}: {exc}") from exc

    def list_subnets(self) -> list[dict]:
        data = self._get("/v2/subnets/")
        try:
            rows = data["results"]
            if not isinstance(rows, list):
                raise ValueError("expected a subnet list")
            return [
                {"id": int(row["id"]), "symbol": row.get("symbol") or "",
                 "name": row.get("name") or f"Subnet {row['id']}"}
                for row in rows
            ]
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise SourceError(f"Invalid Taoswap subnet catalog: {exc}") from exc


class MockSource:
    def __init__(self):
        self.tick = 0

    def list_subnets(self):
        return [{"id": uid, "symbol": "", "name": f"Demo subnet {uid}"}
                for uid in (1, 2, 3)]

    def fetch_snapshot(self, netuid: int) -> dict:
        self.tick += 1
        neurons = []
        for uid in range(8):
            validator = uid < 3
            neurons.append({
                "uid": uid, "stake": 10 + (uid * 7 + netuid) % 13,
                "emission": (uid + 1) * (1 + self.tick % 3 / 100),
                "incentive": (uid + 1) / 36, "consensus": 0.8,
                "validator_trust": 0.7 if validator else 0.0,
                "active": True, "last_update": self.tick,
                "validator_permit": validator,
                "weights": {str(uid + 3): 0.8, "7": 0.2} if validator else {},
                "hotkey": f"demo-{netuid}-{uid}",
            })
        return _snapshot(netuid, f"Demo subnet {netuid}", neurons)
