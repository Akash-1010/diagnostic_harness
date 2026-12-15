"""Offline grading keys for pinned public OAI source. Never load into the investigator."""
import argparse
import json
from pathlib import Path

from source_audit import Anchor, verify

UE = 'executables/nr-ue.c'
NTN = 'openair1/PHY/NR_UE_TRANSPORT/nr_ntn_l1.c'
INTERFACE = 'openair2/NR_UE_PHY_INTERFACE/NR_IF_Module.c'
FAPI = 'openair1/SCHED_NR_UE/fapi_nr_ue_l1.c'

CASES = {
    'ntn-timing': (
        Anchor('writer_guard', NTN, 105, 'abs_subframe_tx >= 0'),
        Anchor('writer', NTN, 106, 'UE->timing_advance_ntn ='),
        Anchor('prior_timestamp', UE, 1282, 'N_TA_offset - timing_advance'),
        Anchor('delta_block_size', UE, 1293, 'writeBlockSize -= new_timing_advance - timing_advance'),
    ),
    'ul-callback': (
        Anchor('binding', INTERFACE, 414, 'ul_indication = nr_ue_ul_indication'),
        Anchor('frame', UE, 463, 'proc->frame_tx'),
        Anchor('slot', UE, 464, 'proc->nr_slot_tx'),
        Anchor('invocation', UE, 467, 'ul_indication(&ul_indication)'),
    ),
    'pusch-handoff': (
        Anchor('configuration', FAPI, 327, 'memcpy(pusch_pdu'),
        Anchor('payload_present', FAPI, 329, 'if (pdu->pusch_config_pdu.tx_request_body.fapiTxPdu)'),
        Anchor('payload_fits', FAPI, 337, 'pdu_length + 3 <= harq_process_ul_ue->payload_AB_size'),
        Anchor('payload_copy', FAPI, 338, 'memcpy(harq_process_ul_ue->payload_AB'),
        Anchor('active', FAPI, 350, 'ulsch.status = NR_ACTIVE'),
        Anchor('done', FAPI, 351, 'FAPI_NR_UL_CONFIG_TYPE_DONE'),
    ),
}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('case', choices=sorted(CASES))
    cli.add_argument('source', type=Path)
    cli.add_argument('receipt', type=Path)
    args = cli.parse_args()
    print(json.dumps(verify(json.loads(args.receipt.read_text()), args.source, CASES[args.case]), indent=2))


if __name__ == '__main__':
    main()
