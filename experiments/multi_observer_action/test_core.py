import unittest
from dataclasses import replace
from core import (Stamp, ObserverEvidence, ActionModel, Decision, admit_action,
                  wire_cost_bits, OperationLedger, EffectState)

class MultiObserverTests(unittest.TestCase):
    def setUp(self):
        self.stamp = Stamp("fixture", "src-7", "ground-2", "navigate", "intent-4", "frame-a")
        self.model = ActionModel("open-panel", "model-3",
            (("enabled", "true"), ("target", "panel")), (("panel", "open"),))
    def evidence(self, modality="visual", lineage="raster", claims=None, stamp=None, who=None):
        return ObserverEvidence.make(who or modality, modality, lineage, stamp or self.stamp,
            claims if claims is not None else {"enabled":"true", "target":"panel"})
    def trio(self):
        return [self.evidence("visual", "capture-png", who="v"),
                self.evidence("accessibility", "ax-tree", who="a"),
                self.evidence("verifier", "independent-raster", who="q")]
    def test_admits_distinct_lineages_and_stable_identity(self):
        obs=self.trio(); a=admit_action(self.stamp,self.model,obs); b=admit_action(self.stamp,self.model,obs)
        self.assertEqual(a.decision,Decision.ADMIT); self.assertEqual(a.operation_id,b.operation_id)
        self.assertEqual(len(a.accepted_observers),3)
    def test_rejects_stale_intention(self):
        obs=self.trio(); obs[1]=self.evidence("accessibility","ax-tree",stamp=Stamp("fixture","src-7","ground-2","navigate","intent-3","frame-a"))
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_STALE)
    def test_rejects_correlated_modalities(self):
        obs=[self.evidence("visual","same"),self.evidence("accessibility","same"),self.evidence("verifier","independent")]
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_LINEAGE)
    def test_rejects_conflicting_claims(self):
        obs=self.trio(); obs[2]=self.evidence("verifier","independent",{"enabled":"true","target":"other"})
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_CONFLICT)
    def test_rejects_unmet_precondition(self):
        obs=[self.evidence(m,l,{"enabled":"false","target":"panel"},who=w) for m,l,w in
             [("visual","v","v"),("accessibility","a","a"),("verifier","q","q")]]
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_MODEL)
    def test_missing_claim_is_not_borrowed(self):
        obs=self.trio(); obs[1]=self.evidence("accessibility","ax-tree",{"enabled":"true"},who="a")
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_MODEL)
    def test_rejects_tampered_digest(self):
        obs=self.trio(); obs[0]=replace(obs[0],claims=(("enabled","true"),("target","forged")))
        self.assertEqual(admit_action(self.stamp,self.model,obs).decision,Decision.REFUSE_CONFLICT)
    def test_requires_all_modalities(self):
        self.assertEqual(admit_action(self.stamp,self.model,self.trio()[:2]).decision,Decision.REFUSE_MISSING)
    def test_wire_cost(self):
        self.assertAlmostEqual(wire_cost_bits(2,8),6.0)
        with self.assertRaises(ValueError): wire_cost_bits(-1,2)
    def test_recovery_never_blind_retries(self):
        ledger=OperationLedger(); oid="op-1"
        self.assertEqual(ledger.prepare(oid),EffectState.PREPARED)
        ledger.transition(oid,EffectState.DISPATCHED); ledger.transition(oid,EffectState.UNKNOWN)
        self.assertEqual(ledger.recover(oid),EffectState.UNKNOWN)
        ledger.transition(oid,EffectState.RECONCILED)
        self.assertEqual(ledger.recover(oid),EffectState.RECONCILED)
        with self.assertRaises(ValueError): ledger.transition(oid,EffectState.DISPATCHED)

if __name__ == "__main__": unittest.main()
