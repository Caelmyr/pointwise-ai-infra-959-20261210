"""On-disk tables and read-only audit surfaces."""
from .contracts import StateConflict


VERSION = 1

DDL = (
    '''CREATE TABLE IF NOT EXISTS slots (
        name TEXT PRIMARY KEY, pool TEXT NOT NULL, memory INTEGER NOT NULL,
        epoch INTEGER NOT NULL DEFAULT 0, attempt TEXT UNIQUE)''',
    '''CREATE TABLE IF NOT EXISTS builds (
        name TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS windows (
        name TEXT PRIMARY KEY, horizon INTEGER NOT NULL, threshold TEXT NOT NULL,
        minimum INTEGER NOT NULL, digest TEXT)''',
    '''CREATE TABLE IF NOT EXISTS observations (
        window TEXT NOT NULL REFERENCES windows(name), id TEXT NOT NULL,
        start INTEGER NOT NULL, end INTEGER NOT NULL, outcome TEXT NOT NULL,
        PRIMARY KEY(window,id))''',
    '''CREATE TABLE IF NOT EXISTS jobs (
        name TEXT PRIMARY KEY, build TEXT NOT NULL REFERENCES builds(name),
        phase TEXT NOT NULL, active TEXT)''',
    '''CREATE TABLE IF NOT EXISTS attempts (
        name TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(name),
        slot TEXT NOT NULL REFERENCES slots(name), epoch INTEGER NOT NULL,
        pages INTEGER NOT NULL, parent TEXT, phase TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS queue (
        serial INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL REFERENCES jobs(name),
        prior TEXT NOT NULL REFERENCES attempts(name), next TEXT)''',
    '''CREATE TABLE IF NOT EXISTS moves (
        name TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(name),
        window TEXT NOT NULL REFERENCES windows(name), payload TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS reports (
        name TEXT PRIMARY KEY, attempt TEXT NOT NULL REFERENCES attempts(name),
        phase TEXT NOT NULL, payload TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS receipt_dispositions (
        report TEXT PRIMARY KEY, attempt TEXT NOT NULL REFERENCES attempts(name),
        reason TEXT NOT NULL, payload TEXT NOT NULL, detail TEXT NOT NULL,
        journal_sequence INTEGER)''',
    '''CREATE TABLE IF NOT EXISTS mounts (
        job TEXT PRIMARY KEY REFERENCES jobs(name), report TEXT NOT NULL REFERENCES reports(name),
        attempt TEXT NOT NULL REFERENCES attempts(name), build TEXT NOT NULL REFERENCES builds(name),
        slot TEXT NOT NULL REFERENCES slots(name), epoch INTEGER NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS changes (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL,
        subject TEXT NOT NULL, payload TEXT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS obs_ends ON observations(window,end)',
    'CREATE INDEX IF NOT EXISTS attempts_job ON attempts(job,name)',
    'CREATE INDEX IF NOT EXISTS queue_pending ON queue(next,serial)',
    'CREATE INDEX IF NOT EXISTS changes_subject ON changes(subject,sequence)',
    'CREATE INDEX IF NOT EXISTS receipt_disp_attempt ON receipt_dispositions(attempt)',
)


def create(connection):
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    if version not in (0, VERSION):
        raise StateConflict(f'database layout {version} is unavailable')
    for statement in DDL:
        connection.execute(statement)
    if version == 0:
        connection.execute(f'PRAGMA user_version = {VERSION}')
