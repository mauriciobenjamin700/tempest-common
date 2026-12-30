"""Pluggable metric sinks, timers, a Redis latency store and resource probes.

:class:`MetricSink` is the protocol every measurer writes to;
:class:`PrometheusSink` writes to a ``prometheus-client`` registry
(``[prometheus]`` extra, imported when the sink is built),
:class:`FanOutSink` forwards to several sinks, and :class:`RecordingSink`
keeps calls in memory for tests.

* :func:`timed` / :func:`instrument_layer` time a function, a block or a whole
  class; :func:`start_layer_timings` and friends accumulate time per layer.
* :class:`DependencyMetrics` measures calls to external dependencies (an
  ``httpx`` transport, or a block).
* :class:`RedisLatencyStore` aggregates latency per window in Redis across
  worker processes, and :func:`summarize_windows` /
  :func:`estimate_percentile` turn its :class:`LatencyWindow` objects into a
  :class:`LatencySummary`. It takes a client matching
  :class:`LatencyRedisClient` and never imports ``redis``.
* :class:`LoopLagMonitor` measures event loop lag and logs what blocked it.
* :class:`MetricsUtils`, :class:`HostResourceProbe`,
  :class:`ProcessResourceProbe` and :class:`RedisInfoProbe` read the machine,
  one process and a Redis server (``[metrics]`` extra, except the Redis one).

The package imports without any extra. The probe and :class:`MetricsUtils`
names load on first access (PEP 562), because their modules import ``psutil``
when it is installed. Type checkers read those names from the
``TYPE_CHECKING`` block.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tempest_common.lazy import load_lazy_attribute
from tempest_common.metrics.dependency import (
    DEPENDENCY_KEY_FAMILY as DEPENDENCY_KEY_FAMILY,
)
from tempest_common.metrics.dependency import NO_STATUS_CLASS as NO_STATUS_CLASS
from tempest_common.metrics.dependency import DependencyMetrics as DependencyMetrics
from tempest_common.metrics.latency import (
    DEFAULT_LATENCY_BUCKETS_MS as DEFAULT_LATENCY_BUCKETS_MS,
)
from tempest_common.metrics.latency import INF_BUCKET_LABEL as INF_BUCKET_LABEL
from tempest_common.metrics.latency import GaugeReading as GaugeReading
from tempest_common.metrics.latency import GaugeSample as GaugeSample
from tempest_common.metrics.latency import LatencyPoint as LatencyPoint
from tempest_common.metrics.latency import LatencySummary as LatencySummary
from tempest_common.metrics.latency import LatencyWindow as LatencyWindow
from tempest_common.metrics.latency import UnrolledWindow as UnrolledWindow
from tempest_common.metrics.latency import bucket_label as bucket_label
from tempest_common.metrics.latency import (
    canonical_labels_hash as canonical_labels_hash,
)
from tempest_common.metrics.latency import estimate_percentile as estimate_percentile
from tempest_common.metrics.latency import labels_match as labels_match
from tempest_common.metrics.latency import parse_bucket_label as parse_bucket_label
from tempest_common.metrics.latency import summarize_steps as summarize_steps
from tempest_common.metrics.latency import summarize_windows as summarize_windows
from tempest_common.metrics.loop_lag import DEFAULT_LOOP_LAG_KEY as DEFAULT_LOOP_LAG_KEY
from tempest_common.metrics.loop_lag import (
    DEFAULT_LOOP_LAG_LOGGER as DEFAULT_LOOP_LAG_LOGGER,
)
from tempest_common.metrics.loop_lag import LoopLagMonitor as LoopLagMonitor
from tempest_common.metrics.performance import (
    AttachableCollector as AttachableCollector,
)
from tempest_common.metrics.performance import (
    BackgroundCollector as BackgroundCollector,
)
from tempest_common.metrics.performance import PerformanceMetrics as PerformanceMetrics
from tempest_common.metrics.product import (
    DEFAULT_PRODUCT_RETENTION_DAYS as DEFAULT_PRODUCT_RETENTION_DAYS,
)
from tempest_common.metrics.product import (
    MAX_PRODUCT_RETENTION_DAYS as MAX_PRODUCT_RETENTION_DAYS,
)
from tempest_common.metrics.product import DailyCount as DailyCount
from tempest_common.metrics.product import DailySeries as DailySeries
from tempest_common.metrics.product import FunnelStep as FunnelStep
from tempest_common.metrics.product import ProductMetrics as ProductMetrics
from tempest_common.metrics.product import (
    ProductMetricsBatch as ProductMetricsBatch,
)
from tempest_common.metrics.prometheus import EXEMPLAR_MAX_CHARS as EXEMPLAR_MAX_CHARS
from tempest_common.metrics.prometheus import OUTCOME_LABEL as OUTCOME_LABEL
from tempest_common.metrics.prometheus import PrometheusSink as PrometheusSink
from tempest_common.metrics.prometheus import metric_name_for as metric_name_for
from tempest_common.metrics.redis_latency import (
    DEFAULT_GAUGE_HISTORY_MAX_SAMPLES as DEFAULT_GAUGE_HISTORY_MAX_SAMPLES,
)
from tempest_common.metrics.redis_latency import (
    LatencyRedisClient as LatencyRedisClient,
)
from tempest_common.metrics.redis_latency import RedisLatencyStore as RedisLatencyStore
from tempest_common.metrics.sink import SINK_LOGGER_NAME as SINK_LOGGER_NAME
from tempest_common.metrics.sink import FanOutSink as FanOutSink
from tempest_common.metrics.sink import GaugeRecord as GaugeRecord
from tempest_common.metrics.sink import MetricOutcomeEnum as MetricOutcomeEnum
from tempest_common.metrics.sink import MetricRecord as MetricRecord
from tempest_common.metrics.sink import MetricSink as MetricSink
from tempest_common.metrics.sink import RecordingSink as RecordingSink
from tempest_common.metrics.sink import outcome_for_exception as outcome_for_exception
from tempest_common.metrics.sink import report_sink_failure as report_sink_failure
from tempest_common.metrics.timing import DEFAULT_TIMING_LOGGER as DEFAULT_TIMING_LOGGER
from tempest_common.metrics.timing import TimedOperation as TimedOperation
from tempest_common.metrics.timing import clear_layer_timings as clear_layer_timings
from tempest_common.metrics.timing import get_layer_timings as get_layer_timings
from tempest_common.metrics.timing import instrument_layer as instrument_layer
from tempest_common.metrics.timing import layer_timings_ctx as layer_timings_ctx
from tempest_common.metrics.timing import record_layer_timing as record_layer_timing
from tempest_common.metrics.timing import start_layer_timings as start_layer_timings
from tempest_common.metrics.timing import timed as timed

if TYPE_CHECKING:
    from tempest_common.metrics.probes import (
        DEFAULT_HOST_INTERVAL_SECONDS as DEFAULT_HOST_INTERVAL_SECONDS,
    )
    from tempest_common.metrics.probes import (
        DEFAULT_PROCESS_INTERVAL_SECONDS as DEFAULT_PROCESS_INTERVAL_SECONDS,
    )
    from tempest_common.metrics.probes import (
        DEFAULT_REDIS_INFO_FIELDS as DEFAULT_REDIS_INFO_FIELDS,
    )
    from tempest_common.metrics.probes import (
        DEFAULT_REDIS_INFO_INTERVAL_SECONDS as DEFAULT_REDIS_INFO_INTERVAL_SECONDS,
    )
    from tempest_common.metrics.probes import HOST_CPU_KEY as HOST_CPU_KEY
    from tempest_common.metrics.probes import HOST_DISK_KEY as HOST_DISK_KEY
    from tempest_common.metrics.probes import HOST_MEMORY_KEY as HOST_MEMORY_KEY
    from tempest_common.metrics.probes import PROCESS_CPU_KEY as PROCESS_CPU_KEY
    from tempest_common.metrics.probes import PROCESS_RSS_KEY as PROCESS_RSS_KEY
    from tempest_common.metrics.probes import HostResourceProbe as HostResourceProbe
    from tempest_common.metrics.probes import (
        ProcessResourceProbe as ProcessResourceProbe,
    )
    from tempest_common.metrics.probes import RedisInfoClient as RedisInfoClient
    from tempest_common.metrics.probes import RedisInfoFieldEnum as RedisInfoFieldEnum
    from tempest_common.metrics.probes import RedisInfoProbe as RedisInfoProbe
    from tempest_common.metrics.system import CPUMetrics as CPUMetrics
    from tempest_common.metrics.system import CPUMetricsDict as CPUMetricsDict
    from tempest_common.metrics.system import DiskMetrics as DiskMetrics
    from tempest_common.metrics.system import DiskMetricsDict as DiskMetricsDict
    from tempest_common.metrics.system import GPUMetrics as GPUMetrics
    from tempest_common.metrics.system import GPUMetricsDict as GPUMetricsDict
    from tempest_common.metrics.system import MemoryMetrics as MemoryMetrics
    from tempest_common.metrics.system import MemoryMetricsDict as MemoryMetricsDict
    from tempest_common.metrics.system import MetricsUtils as MetricsUtils
    from tempest_common.metrics.system import ProcessMetrics as ProcessMetrics
    from tempest_common.metrics.system import ProcessMetricsDict as ProcessMetricsDict
    from tempest_common.metrics.system import SystemMetrics as SystemMetrics
    from tempest_common.metrics.system import SystemMetricsDict as SystemMetricsDict

_LAZY_ATTRIBUTES: dict[str, str] = {
    "DEFAULT_HOST_INTERVAL_SECONDS": "tempest_common.metrics.probes",
    "DEFAULT_PROCESS_INTERVAL_SECONDS": "tempest_common.metrics.probes",
    "DEFAULT_REDIS_INFO_FIELDS": "tempest_common.metrics.probes",
    "DEFAULT_REDIS_INFO_INTERVAL_SECONDS": "tempest_common.metrics.probes",
    "HOST_CPU_KEY": "tempest_common.metrics.probes",
    "HOST_DISK_KEY": "tempest_common.metrics.probes",
    "HOST_MEMORY_KEY": "tempest_common.metrics.probes",
    "PROCESS_CPU_KEY": "tempest_common.metrics.probes",
    "PROCESS_RSS_KEY": "tempest_common.metrics.probes",
    "HostResourceProbe": "tempest_common.metrics.probes",
    "ProcessResourceProbe": "tempest_common.metrics.probes",
    "RedisInfoClient": "tempest_common.metrics.probes",
    "RedisInfoFieldEnum": "tempest_common.metrics.probes",
    "RedisInfoProbe": "tempest_common.metrics.probes",
    "CPUMetrics": "tempest_common.metrics.system",
    "CPUMetricsDict": "tempest_common.metrics.system",
    "DiskMetrics": "tempest_common.metrics.system",
    "DiskMetricsDict": "tempest_common.metrics.system",
    "GPUMetrics": "tempest_common.metrics.system",
    "GPUMetricsDict": "tempest_common.metrics.system",
    "MemoryMetrics": "tempest_common.metrics.system",
    "MemoryMetricsDict": "tempest_common.metrics.system",
    "MetricsUtils": "tempest_common.metrics.system",
    "ProcessMetrics": "tempest_common.metrics.system",
    "ProcessMetricsDict": "tempest_common.metrics.system",
    "SystemMetrics": "tempest_common.metrics.system",
    "SystemMetricsDict": "tempest_common.metrics.system",
}
"""Exported name -> submodule that defines it, for ``__getattr__``."""

__all__: list[str] = [
    "DEFAULT_GAUGE_HISTORY_MAX_SAMPLES",
    "DEFAULT_HOST_INTERVAL_SECONDS",
    "DEFAULT_LATENCY_BUCKETS_MS",
    "DEFAULT_LOOP_LAG_KEY",
    "DEFAULT_LOOP_LAG_LOGGER",
    "DEFAULT_PROCESS_INTERVAL_SECONDS",
    "DEFAULT_PRODUCT_RETENTION_DAYS",
    "DEFAULT_REDIS_INFO_FIELDS",
    "DEFAULT_REDIS_INFO_INTERVAL_SECONDS",
    "DEFAULT_TIMING_LOGGER",
    "DEPENDENCY_KEY_FAMILY",
    "EXEMPLAR_MAX_CHARS",
    "HOST_CPU_KEY",
    "HOST_DISK_KEY",
    "HOST_MEMORY_KEY",
    "INF_BUCKET_LABEL",
    "MAX_PRODUCT_RETENTION_DAYS",
    "NO_STATUS_CLASS",
    "OUTCOME_LABEL",
    "PROCESS_CPU_KEY",
    "PROCESS_RSS_KEY",
    "SINK_LOGGER_NAME",
    "AttachableCollector",
    "BackgroundCollector",
    "CPUMetrics",
    "CPUMetricsDict",
    "DailyCount",
    "DailySeries",
    "DependencyMetrics",
    "DiskMetrics",
    "DiskMetricsDict",
    "FanOutSink",
    "FunnelStep",
    "GPUMetrics",
    "GPUMetricsDict",
    "GaugeReading",
    "GaugeRecord",
    "GaugeSample",
    "HostResourceProbe",
    "LatencyPoint",
    "LatencyRedisClient",
    "LatencySummary",
    "LatencyWindow",
    "LoopLagMonitor",
    "MemoryMetrics",
    "MemoryMetricsDict",
    "MetricOutcomeEnum",
    "MetricRecord",
    "MetricSink",
    "MetricsUtils",
    "PerformanceMetrics",
    "ProcessMetrics",
    "ProcessMetricsDict",
    "ProcessResourceProbe",
    "ProductMetrics",
    "ProductMetricsBatch",
    "PrometheusSink",
    "RecordingSink",
    "RedisInfoClient",
    "RedisInfoFieldEnum",
    "RedisInfoProbe",
    "RedisLatencyStore",
    "SystemMetrics",
    "SystemMetricsDict",
    "TimedOperation",
    "UnrolledWindow",
    "bucket_label",
    "canonical_labels_hash",
    "clear_layer_timings",
    "estimate_percentile",
    "get_layer_timings",
    "instrument_layer",
    "labels_match",
    "layer_timings_ctx",
    "metric_name_for",
    "outcome_for_exception",
    "parse_bucket_label",
    "record_layer_timing",
    "report_sink_failure",
    "start_layer_timings",
    "summarize_steps",
    "summarize_windows",
    "timed",
]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Import a probe or host metrics name on first access and cache it.

        Args:
            name (str): The attribute being looked up.

        Returns:
            object: The object the defining submodule exports under ``name``,
            or the submodule itself.

        Raises:
            AttributeError: When ``name`` is neither exported nor a submodule.
        """
        return load_lazy_attribute(__name__, name, _LAZY_ATTRIBUTES, globals())


def __dir__() -> list[str]:
    """List the exported names, loaded or not.

    Returns:
        list[str]: :data:`__all__` plus the module's own globals.
    """
    return sorted({*globals(), *__all__})
