from django.test import TestCase
from entities.models import Entity

class EntityModelTest(TestCase):
    def test_str(self):
        e = Entity(name="Information Technology", code="IT")
        self.assertEqual(str(e), "IT — Information Technology")
