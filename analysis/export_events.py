"""Export the receiver timeline and per-lane controller observations as tidy CSV.

All timestamps are relative and in nanoseconds. In the cross-site experiment
the two machines deliberately have different zeroes. Joining a packet never
requires subtracting one clock from the other.
"""
import argparse
from contextlib import ExitStack
import csv
import gzip
import io
from pathlib import Path
import factor_records as fr

ACK=['check_ns','tx_lo_ns','tx_ns','peer_ns','family','lane','pn','record_bytes','reports','field_bytes',
     'standalone','trigger','deadline_ns','slack_ns','age_ns']
CC=['decision_ns','group','lane','family','inflight_cap_bytes','inflight_bytes','pacing_bytes_s','srtt_ns',
    'min_rtt_ns','queue_ns','fast_loss_ppb','loss_ppb','state','observed_ns']
QUEUE=['begin_ns','end_ns']+[d+'_'+k for d in fr.old.DEVICES for k in ('bytes','packets','drops','qlen','backlog')]
SEND=['decision_ns','family','lane','first_pn','requested','sent','bytes','tracked','write_begin_ns',
      'write_end_ns','batch_kind','error']

def output(name,fields,stack,target):
    path=target/(name+'.csv.gz')
    raw=stack.enter_context(path.open('xb'))
    archive=stack.enter_context(gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=4,mtime=0))
    csvfile=stack.enter_context(io.TextIOWrapper(archive,encoding='ascii',newline=''))
    writer=csv.writer(csvfile,lineterminator='\n')
    writer.writerow(fr.ID+fields)
    return writer

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--series',nargs='+',choices=list(fr.SPEC['series']),default=list(fr.SPEC['series']))
    p.add_argument('--round',type=int)
    p.add_argument('--profile',choices=list(fr.lab.PROFILES))
    p.add_argument('--include-queues',action='store_true')
    opt=p.parse_args()
    opt.out.mkdir(parents=True,exist_ok=True)
    rows=acks=cc=sent=queues=0
    with ExitStack()as stack:
        a=output('ack-writes',ACK,stack,opt.out)
        c=output('lane-controller',CC,stack,opt.out)
        v=output('sender-writes',SEND,stack,opt.out)
        if opt.include_queues:q=output('queue-counters',QUEUE,stack,opt.out)
        for name in opt.series:
            for r,d in fr.audit(name):
                if d is None:continue
                if opt.round and opt.round!=r['block']:continue
                if opt.profile and opt.profile!=r['profile']:continue
                rows+=1
                label=[r[k]for k in fr.ID]
                if r['host']=='client' and r['condition']=='merged':label[fr.ID.index('policy')]='merged'
                a.writerows(label+[x[k]for k in ACK] for x in d['links'])
                c.writerows(label+x[1:]for x in d['caps'])
                writes=[x for x in d['trace']['s']['events'] if x[0]==1]
                v.writerows(label+x[1:]for x in writes)
                if opt.include_queues:
                    q.writerows(label+x for x in d['trace']['q'])
                    queues+=len(d['q'])
                acks+=len(d['links'])
                cc+=len(d['caps'])
                sent+=len(writes)
    print(rows,'transfers,',acks,'ACK writes,',cc,'lane observations,',sent,'sender writes,',queues,'queue observations')

if __name__=='__main__':main()
