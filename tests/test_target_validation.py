import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from workload_manager.state import write
from workload_manager.target_validation import verify_dataset,validate_receipt

class Tests(unittest.TestCase):
    def test_digest_check(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"X.npy").write_bytes(b"x");(p/"y.npy").write_bytes(b"y")
            with patch.dict("workload_manager.target_validation.DS_HASHES",{"X.npy":hashlib.sha256(b"x").hexdigest(),"y.npy":hashlib.sha256(b"y").hexdigest()}):
                self.assertEqual(verify_dataset(p),p)
                (p/"y.npy").write_bytes(b"no")
                with self.assertRaises(RuntimeError):verify_dataset(p)
    def test_real_receipts_required(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);write(p/"summary.json",[dict(outcome="COMPLETED",attempts=1)])
            a=p/"DEEP-B-VALIDATION-A01";a.mkdir()
            self.assertFalse(validate_receipt(p))
            write(a/"work.json",dict(device="cuda:0",steps=10,units=100,metric=.1,injected=True,rollbacks=1))
            (a/"operations.jsonl").write_text("{}\n")
            self.assertTrue(validate_receipt(p,injection=True))
            write(a/"work.json",dict(device="cpu",steps=10,units=100,metric=.1,injected=True,rollbacks=1))
            self.assertFalse(validate_receipt(p,injection=True))
