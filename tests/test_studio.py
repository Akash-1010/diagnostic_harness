import unittest
from unittest.mock import Mock
from nr_rca.studio import inspect_subject


class StudioTest(unittest.TestCase):
    def test_exact_lookup(self):
        scope = dict(sim=1, cg=0, cc=2, start_frc=11718547, end_frc=14491474)
        subject = "pusch:1:0:2:11790862:7:0"
        gateway = Mock()
        payload = dict(scope=scope, subject_id=subject,
                       statements=[dict(section="primary", family="pusch_event")],
                       citations=[dict(citable=True, verification=dict(state="unavailable"))])
        gateway.invoke.return_value = payload
        self.assertEqual(inspect_subject(gateway, {"scope":scope}, "pusch_event", subject, "req"), payload)
        gateway.invoke.assert_called_once_with("inspect_region_subject",
                                               {"family_id":"pusch_event", "subject_id":subject}, "req")
        gateway.invoke.return_value = dict(payload, scope=dict(scope, cg=1))
        with self.assertRaises(ValueError):
            inspect_subject(gateway, {"scope":scope}, "pusch_event", subject, "req")
