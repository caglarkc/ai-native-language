import json
import struct
import unittest
from pathlib import Path
import experiment as e

class RepresentationChecks(unittest.TestCase):
    def test_fixtures_and_expected_traces(self):
        fixtures=json.loads((Path(__file__).parent/'fixtures.json').read_text())
        training=json.loads((Path(__file__).parent/'training.json').read_text())
        vocab, merges=e.train_bpe([e.canonical(p) for p in training])
        seqs=[e.encode_bpe(e.canonical(f['program']),merges) for f in fixtures]
        self.assertNotIn('İstanbul 🐈', json.dumps(training,ensure_ascii=False))
        for fixture, seq in zip(fixtures,seqs):
            program=fixture['program']; self.assertEqual(e.evaluate(program),fixture['expected_trace'])
            self.assertEqual(e.unpack_atomic(e.pack_atomic(program)),program)
            self.assertEqual(e.unpack_fields(e.pack_fields(program,False),False),program)
            self.assertEqual(e.unpack_bpe(e.pack_bpe(seq,vocab),vocab),e.canonical(program))
    def test_invalid_and_unknown_ids(self):
        for call in (lambda:e.unpack_atomic(struct.pack('>HH',1,999)), lambda:e.unpack_bpe(struct.pack('>IH',1,999),[b'a']), lambda:e.unpack_fields(struct.pack('>IB',1,255),False)):
            with self.assertRaises(ValueError): call()
    def test_truncation_and_mismatch(self):
        p=[['const',70000,'İ 🐈'],['emit',70000,None]]
        for blob,decode in ((e.pack_atomic(p),e.unpack_atomic),(e.pack_fields(p,False),lambda b:e.unpack_fields(b,False))):
            with self.assertRaises(ValueError): decode(blob[:-1])
        with self.assertRaises(ValueError): e.unframe(e.frame(b'payload',b'book-a'),b'book-b')
        with self.assertRaises(ValueError): e.unpack_bpe(b'\x00', [b'a'])
    def test_breakdown_and_schema(self):
        p=[['const',1,7],['const',2,5],['add',3,[1,2]],['emit',3,None]]
        self.assertEqual(e.field_counts(p), {'program_count':1,'opcode':4,'id':4,'length':2,'literal_payload':2,'references':2,'literal_byte_count':2})
        self.assertEqual(e.field_breakdown(p), {'count':4,'opcode':4,'id':16,'length':8,'literal':2,'references':8,'fingerprint':32})
        self.assertEqual(sum(e.field_breakdown(p).values()),len(e.pack_fields(p,False))+32)
        for name in ('bpe','atomic16','conditional'):
            self.assertTrue(e.schema_bytes(name))

    def test_type_and_reference_rejected(self):
        for p in ([['const',1,True]],[['const',1,[]]],[['const',1,'x'],['add',2,[1,1]]],[['emit',99,None]],[['const',1,3],['const',1,4]]):
            with self.assertRaises(ValueError): e.pack_fields(p,False)
            with self.assertRaises(ValueError): e.pack_atomic(p)

    def test_out_of_range_encode_rejected(self):
        with self.assertRaises(ValueError): e.pack_fields([['const',2**32,1]],False)
        with self.assertRaises(ValueError): e.pack_fields([['unknown',1,None]],False)

if __name__ == '__main__': unittest.main()
