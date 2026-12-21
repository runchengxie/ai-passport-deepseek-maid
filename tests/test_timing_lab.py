import socket
import struct
import subprocess
import sys

import pytest

from passport_assistant.replay_lab import LinkStats
from test_standalone_terminal import ROOT, compile_run
from tools.compare_wake_gates import bursts, compare
from tools.replay_report import summarize


def test_gate_warmup_dc_noise_hold_and_extremes(tmp_path):
    compile_run(tmp_path, r"""
#include "local_terminal/lab_gate.h"
#include <cassert>
int main(){
 LabGate g;
 int16_t frame[160];
 std::fill_n(frame,160,500);
 for(int i=0;i<100;++i)assert(g.Pass(frame));
 assert(!g.Pass(frame));
 for(int i=0;i<160;++i)frame[i]=i%2?32767:-32768;
 assert(g.Pass(frame));
 std::fill_n(frame,160,0);
 for(int i=0;i<60;++i)assert(g.Pass(frame));
 assert(!g.Pass(frame));
 for(int i=0;i<160;++i)frame[i]=i%2?32767:-32768;
 for(int i=0;i<200;++i)g.Pass(frame);
 assert(!g.Pass(frame));
}
""")


def test_offline_comparison_uses_device_code(tmp_path):
    binary = tmp_path/'probe'
    subprocess.run(['g++', '-std=c++17', '-I', str(ROOT/'firmware/main'),
                    str(ROOT/'tools/lab_gate_probe.cc'), '-o', str(binary)], check=True)
    rows = list(compare(b'\x00\x10\x00\xf0'*1600, binary))
    assert rows[3]['fixed'] == 0 and rows[3]['adaptive'] == 20
    assert rows[4]['fixed'] == 20 and rows[4]['adaptive'] == 0
    assert rows[8]['adaptive'] == 0
    pulses = list(bursts(binary))
    assert pulses[1]['adaptive'] == 1000 and pulses[-1]['adaptive'] == 610
    with pytest.raises(ValueError):
        list(compare(b'x', binary))


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux TCP_INFO layout')
def test_tcp_stats_missing_and_wrapping_counter():
    class Sock:
        readings = iter([b'', (400, 0xffffffff), (100, 1)])

        def getsockopt(self, level, option, size):
            assert (level, option, size) == (socket.IPPROTO_TCP, socket.TCP_INFO, 104)
            row = next(self.readings)
            if row == b'':
                return row
            data = bytearray(104)
            struct.pack_into('=I', data, 68, row[0])
            struct.pack_into('=I', data, 100, row[1])
            return data

    stats = LinkStats(Sock())
    assert stats.retransmits is stats.max_rtt_us is None
    stats.sample()
    stats.sample()
    assert stats.retransmits == 2 and stats.max_rtt_us == 400


def test_report_separates_arrival_and_dispatch():
    result = summarize([
        '1 PassportTrace rid=1 event=reply_start',
        '2 PassportLab event=receive id=1 frames=64 gap_us=500000 dispatch_us=45',
        '3 PassportLab event=receive id=2 frames=128 gap_us=9 dispatch_us=10',
        '4 PassportTrace rid=1 event=cancel_done',
        '5 PassportLab event=page bytes=8',
    ])
    row = result['rounds'][1]
    assert row['receive_frames'] == 64 and row['receive_gap_us'] == 500000
    assert row['dispatch_us'] == 45 and row['pages_after_cancel'] == 1
    assert not result['complete']


def test_report_correlates_one_boot_and_limits_output():
    import json
    lines = ['1 PassportTrace boot=12 rid=1 event=reply_start']
    host = dict(boot=12, rid=1, frames=192, tcp_retransmits=2, max_srtt_us=300,
                max_credit_us=400, max_yield_us=500, stalls=1, text='ignore')
    match = json.dumps(host)
    other = json.dumps(dict(host, boot=55))
    row = summarize(lines, [other, match])['rounds'][1]
    assert row['host']['tcp_retransmits'] == 2 and 'text' not in row['host']
    for bad in ([other], [match, match], [json.dumps(dict(host, frames=True))]):
        with pytest.raises(ValueError):
            summarize(lines, bad)
