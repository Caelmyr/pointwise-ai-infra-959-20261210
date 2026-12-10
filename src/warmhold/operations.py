"""Application entrypoints and their read/write transaction classes."""
from dataclasses import dataclass

from .artifacts import service as builds
from .diagnosis import service as diagnosis
from .fleet import service as fleet
from .scheduler import service as scheduling
from .serving import service as serving
from .telemetry import service as intake
from .vault.contracts import BadInput
from .vault.service import Store
from .windows import service as windows


@dataclass(frozen=True)
class Action:
    function: object
    writes: bool = False


def changes(desk, subject=None, after=0, limit=50):
    return desk.changes(subject, after, limit)


def health(desk):
    return desk.integrity()


ACTION = {
    'add-slot': Action(fleet.register, True),
    'fleet': Action(fleet.census),
    'suggest': Action(fleet.suggest),
    'slot-history': Action(fleet.usage),
    'add-build': Action(builds.store, True),
    'builds': Action(builds.list_builds),
    'build': Action(builds.read_build),
    'probes': Action(builds.probes),
    'open-window': Action(windows.open_window, True),
    'windows': Action(windows.list_windows),
    'record': Action(intake.collect, True),
    'inventory': Action(intake.inventory),
    'observations': Action(intake.browse),
    'at-age': Action(intake.at_age),
    'seal': Action(windows.seal, True),
    'report': Action(windows.summary),
    'compare': Action(windows.compare),
    'diagnose': Action(diagnosis.diagnose),
    'diagnosis': Action(diagnosis.diagnose),
    'compare-diagnosis': Action(diagnosis.compare_diagnosis),
    'triage': Action(diagnosis.triage, True),
    'resolve': Action(diagnosis.triage, True),
    'disposition': Action(serving.disposition),
    'dispositions': Action(serving.dispositions),
    'receipt-disposition': Action(serving.disposition),
    'receipt-dispositions': Action(serving.dispositions),
    'launch': Action(scheduling.launch, True),
    'progress': Action(scheduling.progress, True),
    'job': Action(scheduling.details),
    'handback': Action(scheduling.handback, True),
    'show-handback': Action(scheduling.show_handback),
    'queue': Action(scheduling.queue),
    'dispatch': Action(scheduling.dispatch, True),
    'receive-ready': Action(serving.accept, True),
    'receipt': Action(serving.received),
    'receipts': Action(serving.receipts),
    'mount': Action(serving.mount, True),
    'route': Action(serving.routing),
    'invoke': Action(serving.invoke),
    'changes': Action(changes),
    'health': Action(health),
    'lease-history': Action(fleet.lease_history),
    'fit': Action(fleet.fit_report),
    'compare-builds': Action(builds.compare_builds),
    'cache-fit': Action(builds.manifest_fit),
    'probe-batch': Action(builds.probe_batch),
    'export-observations': Action(intake.export_observations),
    'span-report': Action(intake.span_report),
    'observer-checklist': Action(intake.observer_checklist),
    'review-schedule': Action(windows.review_schedule),
    'signed-report': Action(windows.signed_report),
    'invoke-batch': Action(serving.batch_invoke),
    'models': Action(serving.routes),
    'mount-history': Action(serving.publication_history),
    'build-receipts': Action(serving.receipts_for_build),
    'verify-fleet': Action(fleet.verify_leases),
    'verify-probes': Action(builds.verify_probes),
    'check-snapshot': Action(builds.cache_snapshot_info),
    'compare-records': Action(intake.compare_records),
    'observer-gaps': Action(intake.gap_history),
    'verify-report': Action(windows.verify_report),
    'queue-position': Action(scheduling.pending_position),
    'review-probe': Action(serving.review_probe),
    'compare-receipts': Action(serving.compare_receipts),
}


class Runtime:
    def __init__(self, filename):
        self.store = Store(filename)

    def run(self, operation, /, *args, **kwargs):
        action = ACTION.get(operation)
        if action is None:
            raise BadInput(f'unknown operation {operation}')
        with self.store.transaction(write=action.writes) as desk:
            return action.function(desk, *args, **kwargs)
