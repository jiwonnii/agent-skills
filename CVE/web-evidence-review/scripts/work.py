"""One offline SQLite queue action per invocation. JSON in, JSON out."""
import argparse
import json
import sqlite3
import sys
import time
import uuid
from pathlib import Path

DB = Path('outputs/web-evidence-review/review.sqlite3')
SCHEMA = Path(__file__).resolve().parents[1] / 'storage' / 'schema.sql'
LEASE = 600
RUN = {'run': 'R1'}
TASK = {'id': 'orders', 'refs': ['manifest:12'], 'version': 'v1'}
CLAIM = dict(RUN, id='orders', owner='value from next')
EXAMPLES = {
    'start': dict(question='Check screens', scope={'env':'stage','build':'B7'}, tasks=[TASK]),
    'next': RUN, 'renew': CLAIM, 'status': RUN, 'list': {},
    'items': dict(RUN, after=''), 'result': dict(RUN,id='orders'),
    'finish': dict(CLAIM,result={'declared':['manifest:12'],'rendered':[]}),
    'pause': dict(RUN,summary='Saved orders'), 'summary': dict(RUN,summary='Saved orders'),
    'resume': dict(RUN,tasks=[dict(TASK,version='v2')]),
}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',',':'), allow_nan=False)


def require(ok,message):
    if not ok:
        raise ValueError(message)


def register(db, run, tasks, resume=False):
    seen = set()
    for t in tasks:
        key, refs, version = t['id'], t['refs'], str(t['version'])
        require(key and key not in seen and isinstance(refs,list) and refs and version,
                'Each task needs a unique id, nonempty refs and version')
        seen.add(key)
        old = db.execute('SELECT state,input_version FROM tasks WHERE run_id=? AND task_id=?',
                         (run,key)).fetchone()
        if old:
            require(resume and old['state']!='running','Task is already registered or in use')
            if old['state']=='done' and old['input_version']==version:
                continue
            db.execute("""UPDATE tasks SET state='pending',source_refs=?,input_version=?,
                         attempts=0,owner=NULL,lease_until=NULL,result_json=NULL,reason=NULL
                         WHERE run_id=? AND task_id=?""",(encode(refs),version,run,key))
        else:
            db.execute("""INSERT INTO tasks(run_id,task_id,source_refs,input_version)
                         VALUES(?,?,?,?)""",(run,key,encode(refs),version))
    db.execute("""UPDATE runs SET total=(SELECT count(*) FROM tasks WHERE run_id=?)
                  WHERE run_id=?""",(run,run))


def counts(db,run):
    return dict(db.execute('SELECT state,count(*) FROM tasks WHERE run_id=? GROUP BY state',(run,)))


def settle(db,run):
    states=counts(db,run)
    total=db.execute('SELECT total FROM runs WHERE run_id=?',(run,)).fetchone()[0]
    require(total and total==sum(states.values()),'Task count mismatch')
    if not (states.get('pending') or states.get('running')):
        end='done' if states.get('done')==total else 'partial'
        db.execute('UPDATE runs SET state=? WHERE run_id=?',(end,run))
    return states


def action(db,op,data):
    if op=='list':
        rows=db.execute("""SELECT run_id,question,state FROM runs WHERE state!='done'
                           AND run_id>? ORDER BY run_id LIMIT 20""",(data.get('after',''),))
        return [dict(r) for r in rows]
    if op=='start':
        run=uuid.uuid4().hex
        require(data['tasks'],'No tasks')
        db.execute("""INSERT INTO runs(run_id,question,scope_json,state)
                      VALUES(?,?,?,'running')""",(run,data['question'],encode(data['scope'])))
        register(db,run,data['tasks'])
        return dict(run=run,state='running',total=len(data['tasks']))
    run=data['run']
    row=db.execute('SELECT * FROM runs WHERE run_id=?',(run,)).fetchone()
    require(row,'Unknown run')
    now=int(time.time())
    if op=='status':
        return dict(run=run,state=row['state'],total=row['total'],counts=counts(db,run),
                    scope=json.loads(row['scope_json']),summary=row['summary'])
    if op=='items':
        rows=db.execute("""SELECT task_id,input_version,state,reason FROM tasks
                           WHERE run_id=? AND task_id>? ORDER BY task_id LIMIT 20""",
                        (run,data.get('after','')))
        return [dict(r) for r in rows]
    if op=='result':
        rec=db.execute('SELECT result_json FROM tasks WHERE run_id=? AND task_id=?',
                       (run,data['id'])).fetchone()
        require(rec and rec[0],'No saved result')
        return json.loads(rec[0])
    if op in ('next','resume'):
        db.execute("""UPDATE tasks SET owner=NULL, lease_until=NULL, reason='expired',
                      state=CASE WHEN attempts<2 THEN 'pending' ELSE 'failed' END
                      WHERE run_id=? AND state='running' AND lease_until<=?""",(run,now))
    if op=='resume':
        register(db,run,data.get('tasks',[]),resume=True)
        db.execute("UPDATE runs SET state='running' WHERE run_id=?",(run,))
    elif op in ('pause','summary'):
        require(row['state']=='running','Run is not active')
        db.execute('UPDATE runs SET summary=?,state=? WHERE run_id=?',
                   (data['summary'],'paused' if op=='pause' else 'running',run))
    elif op=='next':
        if row['state']=='running':
            task=db.execute("""SELECT * FROM tasks WHERE run_id=? AND state='pending'
                               ORDER BY task_id LIMIT 1""",(run,)).fetchone()
            if task:
                owner=uuid.uuid4().hex
                db.execute("""UPDATE tasks SET owner=?,lease_until=?,state='running',
                              attempts=attempts+1,reason=NULL WHERE run_id=? AND task_id=?""",
                           (owner,now+LEASE,run,task['task_id']))
                return dict(run=run,id=task['task_id'],owner=owner,state='running',
                            refs=json.loads(task['source_refs']),version=task['input_version'])
    elif op in ('finish','renew'):
        where=" WHERE run_id=? AND task_id=? AND owner=? AND state='running' AND lease_until>?"
        args=(run,data['id'],data['owner'],now)
        task=db.execute('SELECT attempts FROM tasks'+where,args).fetchone()
        require(task,'Invalid or expired owner')
        if op=='renew':
            db.execute('UPDATE tasks SET lease_until=?'+where,(now+LEASE,*args))
            return dict(lease_until=now+LEASE)
        state=data.get('state','done')
        require(state in ('done','retry','blocked','failed'),'Invalid outcome')
        result=reason=None
        if state=='done':
            require(data.get('result') is not None,'Missing result')
            result=encode(data['result'])
        else:
            reason=data['reason']
            require(reason,'Missing reason')
            if state=='retry':
                state='pending' if task[0]<2 else 'failed'
        db.execute("""UPDATE tasks SET state=?,result_json=?,reason=?,owner=NULL,
                      lease_until=NULL"""+where,(state,result,reason,*args))
    settle(db,run)
    result=action(db,'status',data)
    if op=='next' and result['state']=='running':
        return dict(run=run,state='wait')
    if op=='finish':
        return dict(run=run,id=data['id'],saved=state,state=result['state'])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('op',choices=EXAMPLES)
    parser.add_argument('--example',action='store_true')
    args=parser.parse_args()
    if args.example:
        return EXAMPLES[args.op]
    data={} if args.op=='list' and sys.stdin.isatty() else json.loads(
        sys.stdin.buffer.read().decode('utf-8-sig').strip() or '{}')
    if args.op=='start':
        DB.parent.mkdir(parents=True,exist_ok=True)
    else:
        require(DB.is_file(),'No review database in this working directory')
    db=sqlite3.connect(DB,timeout=10)
    db.row_factory=sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        if args.op in ('start','resume'):
            db.executescript(SCHEMA.read_text(encoding='utf-8'))
        with db:
            if args.op not in ('status','list','items','result'):
                db.execute('BEGIN IMMEDIATE')
            return action(db,args.op,data)
    finally:
        db.close()


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=True))
    except (KeyError,ValueError,TypeError,sqlite3.Error,OSError) as exc:
        sys.exit(str(exc))
