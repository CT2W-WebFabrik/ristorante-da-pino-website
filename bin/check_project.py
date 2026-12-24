"""Validate the site offline and run the tests in bin/."""

import argparse
import os
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

sys.dont_write_bytecode = True
BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

import site_check


class Site(unittest.TestCase):
    def test_generated_output_is_valid(self):
        self.assertEqual(site_check.problems(BIN.parent), [])


class Recorder(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = {}

    def startTest(self, test):
        super().startTest(test)
        self.cases[test.id()] = None

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.cases[test.id()] = ("failure", self.failures[-1][1])

    def addError(self, test, err):
        super().addError(test, err)
        self.cases[test.id()] = ("error", self.errors[-1][1])

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err:
            self.cases[test.id()] = ("failure", self._exc_info_to_string(err, test))


def write_junit(path, cases):
    kinds = [outcome[0] for outcome in cases.values() if outcome]
    suite = ElementTree.Element(
        "testsuite",
        name="site",
        tests=str(len(cases)),
        failures=str(kinds.count("failure")),
        errors=str(kinds.count("error")),
    )
    for ident, outcome in cases.items():
        classname, _, name = ident.rpartition(".")
        case = ElementTree.SubElement(suite, "testcase", classname=classname, name=name)
        if outcome:
            ElementTree.SubElement(case, outcome[0]).text = outcome[1]
    ElementTree.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description="Validate the site offline; every mode runs all checks.")
    parser.add_argument("--all", action="store_true", help="run all checks")
    parser.add_argument("--priority", action="store_true", help="accepted for the merge queue")
    parser.add_argument("--repeat", metavar="FILE", help="accepted for the merge queue")
    parser.parse_args()
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(Site), loader.discover(str(BIN))])
    result = unittest.TextTestRunner(resultclass=Recorder).run(suite)
    if junit := os.environ.get("ORQISTA_JUNIT"):
        write_junit(junit, result.cases)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
