"""Lightweight in-process metrics registry used for /metrics scraping.

This is a thin layer compatible with Prometheus exposition format. We keep it
dependency-free so the platform can ship metrics with or without the
prometheus_client package installed.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class Counter:
    name: str
    help: str
    values: dict[tuple[tuple[str, str], ...], float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def inc(self, value: float = 1.0, **labels: str) -> None:
        key = tuple(sorted(labels.items()))
        with self._lock:
            self.values[key] = self.values.get(key, 0.0) + value


@dataclass
class Histogram:
    name: str
    help: str
    buckets: tuple[float, ...] = (0.1, 0.5, 1, 2, 5, 10, 30, 60)
    samples: list[float] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def observe(self, value: float) -> None:
        with self._lock:
            self.samples.append(value)


class MetricsRegistry:
    def __init__(self) -> None:
        self.counters: dict[str, Counter] = {}
        self.histograms: dict[str, Histogram] = {}

    def counter(self, name: str, help: str) -> Counter:
        return self.counters.setdefault(name, Counter(name=name, help=help))

    def histogram(self, name: str, help: str) -> Histogram:
        return self.histograms.setdefault(name, Histogram(name=name, help=help))

    def render_prometheus(self) -> str:
        lines: list[str] = []
        for counter in self.counters.values():
            lines.append(f"# HELP {counter.name} {counter.help}")
            lines.append(f"# TYPE {counter.name} counter")
            if not counter.values:
                lines.append(f"{counter.name} 0")
            for labels, value in counter.values.items():
                labelstr = ",".join(f'{k}="{v}"' for k, v in labels) if labels else ""
                if labelstr:
                    lines.append(f"{counter.name}{{{labelstr}}} {value}")
                else:
                    lines.append(f"{counter.name} {value}")
        for histogram in self.histograms.values():
            lines.append(f"# HELP {histogram.name} {histogram.help}")
            lines.append(f"# TYPE {histogram.name} histogram")
            samples = list(histogram.samples)
            for bucket in histogram.buckets:
                count = sum(1 for s in samples if s <= bucket)
                lines.append(f"{histogram.name}_bucket{{le=\"{bucket}\"}} {count}")
            lines.append(f"{histogram.name}_bucket{{le=\"+Inf\"}} {len(samples)}")
            lines.append(f"{histogram.name}_count {len(samples)}")
            lines.append(f"{histogram.name}_sum {sum(samples):.4f}")
        return "\n".join(lines) + "\n"


_registry: MetricsRegistry | None = None


def get_metrics_registry() -> MetricsRegistry:
    global _registry
    if _registry is None:
        _registry = MetricsRegistry()
    return _registry


__all__ = ["Counter", "Histogram", "MetricsRegistry", "get_metrics_registry"]
