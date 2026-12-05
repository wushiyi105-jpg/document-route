import unittest
from app import domain


class DocumentRouteTest(unittest.TestCase):
    def test_page_number_is_preserved(self):
        result = domain.create({"title": "t", "pages": "alpha\n---\nbeta target", "query": "target"})
        self.assertEqual(result["hits"][0]["page"], 2)

    def test_no_hit(self):
        result = domain.create({"title": "t", "pages": "alpha", "query": "zzz"})
        self.assertEqual(result["hits"], [])
