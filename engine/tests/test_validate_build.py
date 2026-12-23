import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from validate_build import quality_status


class BuildQuality(unittest.TestCase):
    def test_findings_take_priority_over_partial_coverage(self):
        self.assertEqual(quality_status(['no_findings', 'partial', 'review']), 'review')

    def test_unknown_or_missing_coverage_never_passes(self):
        self.assertEqual(quality_status([]), 'partial')
        self.assertEqual(quality_status(['no_findings', 'no_coverage']), 'partial')

    def test_all_checked_sections_have_no_findings(self):
        self.assertEqual(quality_status(['no_findings', 'no_findings']), 'no_findings')


if __name__ == '__main__':
    unittest.main()
