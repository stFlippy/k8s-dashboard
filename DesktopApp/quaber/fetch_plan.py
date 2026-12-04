"""Immutable scope selection captured before work leaves the GUI thread."""
from dataclasses import dataclass
import copy
import time
from .request_policy import credentials_revision
from .monitoring import MonitoringCancelled

COLLECTIONS = (('deployments', 'deployment'), ('pods', 'pod'), ('replica_sets', 'replicaset'),
               ('stateful_sets', 'statefulset'), ('daemon_sets', 'daemonset'),
               ('replication_controllers', 'replicationcontroller'), ('jobs', 'job'), ('cron_jobs', 'cronjob'))


def required_collections(selected):
    """ReplicaSet UIDs are needed to attach Pods to their Deployment."""
    chosen = set(selected)
    if {'deployment', 'pod'} <= chosen:
        chosen.add('replicaset')
    return chosen


def enabled_collections(api):
    """A missing preference keeps existing installations on the full inventory."""
    store = getattr(api, 'store', None)
    configured = store.preferences().get('matrix_resource_types') if store is not None else None
    if not isinstance(configured, list):
        return COLLECTIONS
    chosen = required_collections(configured)
    return tuple(pair for pair in COLLECTIONS if pair[1] in chosen)


@dataclass(frozen=True)
class ClusterPlan:
    identifier: str
    label: str
    credentials: str


@dataclass(frozen=True)
class FetchPlan:
    clusters: tuple
    namespaces: tuple | None
    epoch: int
    purpose: str = 'matrix'

    @classmethod
    def capture(cls, clusters, view, epoch):
        selected = view.get('selectedClusterIds')
        # Namespace filters are a local projection of a complete cluster
        # snapshot. Switching them neither cancels nor multiplies LISTs.
        ns = [] if view.get('selectedNamespaces') == [] else None
        return cls(tuple(ClusterPlan(c['id'], c['name'], credentials_revision(c)) for c in clusters
                         if c.get('enabled') and (selected is None or c['id'] in selected)),
                   tuple(ns) if ns is not None else None, epoch)


@dataclass(frozen=True)
class ScopeProgress:
    plan: FetchPlan
    cluster: ClusterPlan
    namespace: str
    token: object
    scope: dict


def collect_cluster(api, plan, cluster, previous=None, progress=None):
    from .request_policy import expected_credentials
    trace = getattr(api, 'speed_trace', None)
    started = time.monotonic() if trace is not None and trace.enabled else None
    outcome = 'OK'
    try:
        with expected_credentials({cluster.identifier: cluster.credentials}):
            result = _collect_cluster(api, plan, cluster, previous, progress)
        if result[1]:
            outcome = f'ошибок: {len(result[1])}'
        return result
    except BaseException as exc:
        outcome = type(exc).__name__
        raise
    finally:
        if started is not None:
            trace.duration(cluster.identifier, 'сбор всех объектов кластера', started, outcome)


def _collect_cluster(api, plan, cluster, previous=None, progress=None):
    """Collect complete lists, preserving stale data independently per type."""
    if credentials_revision(api.cluster(cluster.identifier)) != cluster.credentials:
        raise MonitoringCancelled('Cluster credentials changed after planning.')
    from .collection_reader import CollectionReader
    reader = CollectionReader(api)
    collections = enabled_collections(api)
    trace = getattr(api, 'speed_trace', None)
    plan_started = time.monotonic() if trace is not None and trace.enabled else None
    plan_outcome = 'OK'
    try:
        selection = reader.plan(cluster.identifier, plan.namespaces)
    except BaseException as exc:
        plan_outcome = type(exc).__name__
        raise
    finally:
        if plan_started is not None:
            trace.duration(cluster.identifier, 'получение списка namespace', plan_started, plan_outcome)
    names = selection.namespaces
    old = previous or {}
    scopes = {ns: dict(_stale=False, _last_success=old.get(ns, {}).get('_last_success'), _type_errors={},
                      _type_success=dict(old.get(ns, {}).get('_type_success') or {})) for ns in names}
    for namespace, scope in scopes.items():
        active = {field for field, _ in collections}
        for field, _ in COLLECTIONS:
            scope[field] = old.get(namespace, {}).get(field, []) if field in active else []
    failures = []
    from contextlib import ExitStack
    from concurrent.futures import ThreadPoolExecutor
    from .cluster_workers import configured_threads
    from .monitoring import bind_read
    with ExitStack() as workers:
        count = configured_threads(api)
        executor = workers.enter_context(ThreadPoolExecutor(max_workers=count)) if count > 1 else None
        pending = {kind: executor.submit(bind_read(reader.read), cluster.identifier, kind, selection)
                   for _, kind in collections} if executor else {}
        return _merge_collections(api, plan, cluster, reader, selection, names, old, scopes, failures, progress, pending, collections)


def _merge_collections(api, plan, cluster, reader, selection, names, old, scopes, failures, progress, pending, collections):
    trace = getattr(api, 'speed_trace', None)
    fresh_reads = 0
    critical_failure = False
    for field, kind in collections:
        merge_started = time.monotonic() if trace is not None and trace.enabled else None
        try:
            collection = pending[kind].result() if pending else reader.read(cluster.identifier, kind, selection)
        except BaseException as exc:
            if merge_started is not None:
                trace.duration(cluster.identifier, f'ожидание и разбор {kind}', merge_started, type(exc).__name__)
            raise
        for ns in names:
            try:
                if ns in collection.errors:
                    raise collection.errors[ns]
                scopes[ns][field] = collection.groups[ns]
                fresh_reads += 1
                captured = collection.captured.get(ns)
                if isinstance(captured, str): scopes[ns]['_type_success'][kind] = captured
                else: scopes[ns]['_type_success'].pop(kind, None)
            except MonitoringCancelled:
                raise
            except Exception as exc:
                if kind in ('deployment', 'pod', 'replicaset'):
                    critical_failure = True
                scopes[ns][field] = old.get(ns, {}).get(field, [])
                scopes[ns]['_type_errors'][kind] = str(exc)
                scopes[ns]['_last_success'] = old.get(ns, {}).get('_last_success')
                if kind in ('deployment', 'pod', 'replicaset'):
                    scopes[ns]['_stale'] = True
                failures.append(f'{cluster.label}/{ns} · {kind}: {exc}')
        if kind == 'replicaset' and progress is not None:
            from .monitoring import _read_token
            for namespace, scope in scopes.items():
                # Emitted snapshots are detached; optional collection never
                # mutates objects already owned by the GUI.
                detached = copy.deepcopy(scope)
                detached['_loading'] = True
                detached['_ownership_pending'] = True
                progress(ScopeProgress(plan, cluster, namespace, _read_token.get(), detached))
        if merge_started is not None:
            trace.duration(cluster.identifier, f'ожидание и разбор {kind}', merge_started)
    for scope in scopes.values():
        policy=getattr(api,'request_policy',None)
        if policy is not None and policy.is_degraded(cluster.identifier) is True:
            scope['_type_errors']['connection']='Соединение нестабильно: не более 2 запросов/с.'
        dates = scope['_type_success']
        if not scope['_type_errors'] and all(kind in dates for _, kind in collections):
            scope['_last_success'] = min(dates.values())
    return {'name': cluster.label, 'namespaces': scopes,
            '_read_success': not critical_failure and bool(fresh_reads or not names or not collections)}, failures
