"""Add a client-side measurement gate to one pinned picoquic demo build."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp
from build import edit

PICO="24015d060e913d2bc9d72e5b732ff84af79f91ec"
PTLS="e446233b4100ebcdec60901c05bfb7f4cd369c5d"
CLOCK=r'''
#include <time.h>
static uint64_t ni_begin;
static uint64_t ni_clock(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) exit(91);
    return (uint64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}
'''
GATE=r'''
                if (ni_begin == 0) {
                    picoquic_cnx_t *conn = cb_ctx->cnx_client;
                    int wanted = cb_ctx->nb_alt_paths ? 2 : 1;
                    if (conn->nb_paths != wanted || (wanted == 2 &&
                        (!conn->is_multipath_enabled || !conn->path[1]->first_tuple->challenge_verified))) break;
                    fprintf(stderr, "NI_ARMED %d %d\n", wanted, (int)conn->is_multipath_enabled);
                    fflush(stderr);
                    if (getchar() != 'G') exit(92);
                    ni_begin = ni_clock();
                    ret = picoquic_demo_client_start_streams(conn, cb_ctx->demo_callback_ctx, PICOQUIC_DEMO_STREAM_ID_INITIAL);
                    break;
                }
'''
def instrument(root):
    src=Path(root)/"picoquicfirst/picoquicdemo.c"
    # The demo opens only the primary address family by default. The library
    # already handles a socket per family when local_af is zero.
    edit(src,'param.local_af = loop_cb.server_address.ss_family;',
         'param.local_af = loop_cb.nb_alt_paths ? 0 : loop_cb.server_address.ss_family;')
    edit(src,'#include <stdio.h>','#include <stdio.h>\n'+CLOCK)
    edit(src,'#include <time.h>\nstatic uint64_t ni_begin;', '#include <time.h>\n#include <stdlib.h>\nstatic uint64_t ni_begin;')
    edit(src,'ret = picoquic_demo_client_start_streams(cb_ctx->cnx_client, cb_ctx->demo_callback_ctx, PICOQUIC_DEMO_STREAM_ID_INITIAL);',
         '/* Started after path validation in the receive callback. */')
    check='if (!cb_ctx->is_quicperf && cb_ctx->demo_callback_ctx->nb_open_streams == 0) {'
    edit(src,check,GATE+check+r'''
                    fprintf(stderr, "NI_FINISH %" PRIu64 " %d\n", ni_clock()-ni_begin, cb_ctx->cnx_client->nb_paths);
                    fflush(stderr);
    ''')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    root=a.out.resolve()
    root.mkdir(exist_ok=False,parents=True)
    main_src=sp.check_output(['git','-C',str(a.repo),'archive',PICO])
    sp.run(['tar','xf','-','-C',str(root)],input=main_src,check=True)
    instrument(root)
    sp.run(['cmake','-B','build','-DCMAKE_BUILD_TYPE=Release','-DOPENSSL_USE_STATIC_LIBS=ON',
            '-Dpicoquic_BUILD_TESTS=OFF','-DBUILD_PQBENCH=OFF','-DBUILD_PICO_SIM=OFF',
            '-DPICOQUIC_FETCH_PTLS=ON','-DPICOQUIC_FETCH_PTLS_TAG='+PTLS],cwd=root,check=True)
    sp.run(['cmake','--build','build','--target','picoquicdemo','-j4'],cwd=root,check=True)
    actual=sp.check_output(['git','-C',str(root/'build/_deps/picotls-src'),'rev-parse','HEAD'],text=True).strip()
    assert actual==PTLS
    print(json.dumps(dict(picoquic=PICO,picotls=PTLS,sha256=hashlib.sha256((root/'build/picoquicdemo').read_bytes()).hexdigest())))
if __name__=='__main__':main()
