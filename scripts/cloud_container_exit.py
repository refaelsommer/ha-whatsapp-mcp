"""Validate supplied container-exit observations, not live quiescence authority.

The trusted collector must authenticate Docker observations and bind the expected
container/run/image to the HA component. No socket access or credentials here.
"""
import calendar
from datetime import datetime
import re
from cloud_collection_clock import COLLECTION_WINDOW_NS, MAX_TIMESTAMP_NS, NANOSECONDS_PER_SECOND
from cloud_image_observation import _document
from cloud_artifact_check import COMPONENTS


class ContainerExitError(ValueError):pass


def _timestamp(value):
    if type(value) is not str:raise ValueError()
    match=re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?Z',value)
    if match is None:raise ValueError()
    seconds=calendar.timegm(datetime.strptime(match[1],'%Y-%m-%dT%H:%M:%S').timetuple())
    result=seconds*NANOSECONDS_PER_SECOND+int((match[2] or '').ljust(9,'0'))
    if result<=0:raise ValueError()
    return result


def observe_container_exit(raw,*,component,container_id,container_name,image_id,
                           expected_started_at,observed_at_ns,now_ns):
    """Bind exact run identity and recent observation to a zero-exit snapshot.

    A valid snapshot is still unauthenticated supplied data. It does not prove
    persistent stopped state, remote outcomes, other containers or HA recovery.
    """
    try:
        if (component not in COMPONENTS or type(container_id) is not str
                or re.fullmatch(r'[a-f0-9]{64}',container_id) is None
                or type(container_name) is not str
                or re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',container_name) is None
                or type(image_id) is not str or re.fullmatch(r'sha256:[a-f0-9]{64}',image_id) is None
                or type(observed_at_ns) is not int or type(now_ns) is not int
                or not 0<observed_at_ns<=now_ns<=MAX_TIMESTAMP_NS
                or now_ns-observed_at_ns>COLLECTION_WINDOW_NS):raise ValueError()
        container=_document(raw)
        if (container.get('Id')!=container_id or container.get('Name')!=container_name
                or container.get('Image')!=image_id):raise ValueError()
        state=container['State']
        if (type(state) is not dict or state.get('Status')!='exited'
                or any(type(state.get(key)) is not bool or state[key]
                       for key in ('Running','Paused','Dead','Restarting','OOMKilled'))
                or type(state.get('Pid')) is not int or state['Pid']!=0
                or type(state.get('ExitCode')) is not int or state['ExitCode']!=0
                or state.get('Error')!=''):raise ValueError()
        started,finished=_timestamp(state['StartedAt']),_timestamp(state['FinishedAt'])
        if started!=_timestamp(expected_started_at) or not started<=finished<=observed_at_ns:raise ValueError()
        return dict(result='matches_stopped_container_snapshot',component=component,
            container_id=container_id,image_id=image_id,started_at=state['StartedAt'],
            finished_at=state['FinishedAt'],observed_at_ns=observed_at_ns,
            source_authenticated=False,live_barrier_verified=False,execution_authorized=False)
    except (ValueError,TypeError,KeyError,UnicodeError,RecursionError,OverflowError):
        raise ContainerExitError('Container exit observation unavailable or mismatched') from None
