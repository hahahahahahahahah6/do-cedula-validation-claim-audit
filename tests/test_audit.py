import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from do_cedula_validation_claim_audit.audit import audit, claims, evidence, prose
from do_cedula_validation_claim_audit.phrases import CEDULAVALIDATION, NOCEDULAVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((CEDULAVALIDATION, 50), (NOCEDULAVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOCEDULAVALIDATION:
            self.assertTrue(any(p in phrase for p in CEDULAVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in CEDULAVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate cedula; verify cedula number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate cedula\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.do.cedula\nstdnum.do.cedula.validate(x)', 'from stdnum.do import cedula as card\ncard.is_valid(x)', 'from stdnum.do.cedula import validate as check\ncheck(x)', 'from custom import is_valid_cedula\nis_valid_cedula(x)', 'obj.check_dominican_republic_cedula(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.do.cedula import validate\nvalidate = other\nvalidate(x)', 'from stdnum.do import cedula\ncedula = other\ncedula.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate cedula.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.do.cedula import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'do_cedula_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-do-cedula-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.do.cedula import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate cedula.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-do-cedula-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('it' + 'in', 'tax' + 'payer', 'em' + 'ployer', 'cam' + 'pus'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'do_cedula_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_cedula(self):
        from stdnum.do import cedula
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format', 'check_dgii'):
            self.assertTrue(callable(getattr(cedula, name)))
        for name in ('split', 'mask', 'info', 'calc_check_digit', 'calc_check_digits',
                     'checksum', 'get_province'):
            self.assertFalse(hasattr(cedula, name), name)
        for value in ('00113918205', '001-1391820-5', '001 1391820 5',
                      ' 00113918205 ', '22400022111', '00000000000',
                      '0094662667', '0710208838', '00000021249',
                      '\uff10\uff10\uff11\uff11\uff13\uff19\uff11\uff18\uff12\uff10\uff15'):
            self.assertTrue(cedula.is_valid(value), value)
        cases = ((InvalidFormat, ('', '0011391820A', '001.1391820.5', '001/1391820/5')),
                 (InvalidLength, ('0011391820', '001139182050')),
                 (InvalidChecksum, ('00113918204', '11111111111')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    cedula.validate(value)
        self.assertEqual(len(cedula.whitelist), 578)
        self.assertEqual(sorted(set(map(len, cedula.whitelist))), [10, 11])
        self.assertEqual(cedula.compact(' 001-139 1820-5 '), '00113918205')
        self.assertEqual(cedula.validate('001-1391820-5'), '00113918205')
        self.assertEqual(cedula.format('22400022111'), '224-0002211-1')
        self.assertEqual(cedula.format('00113918205'), '001-1391820-5')
        self.assertEqual(cedula.format('123'), '123--3')
        with self.assertRaises(IndexError):
            cedula.format('')

if __name__ == '__main__':
    unittest.main()
