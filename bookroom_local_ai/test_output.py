import unittest
from gateway import validate_output
class OutputTests(unittest.TestCase):
 def test_valid_benchmark(self): self.assertEqual(validate_output('benchmark',{'status':'ok'}),{'status':'ok'})
 def test_bad_benchmark(self):
  with self.assertRaises(ValueError): validate_output('benchmark',{'status':'ok','command':'run'})
 def test_valid_review(self): validate_output('author_review',{'suggestions':[{'candidate':'A','evidence':'B','decision':'review'}]})
 def test_reject_write(self):
  with self.assertRaises(ValueError): validate_output('author_review',{'suggestions':[{'candidate':'A','evidence':'B','decision':'merge'}]})
 def test_reject_extra(self):
  with self.assertRaises(ValueError): validate_output('series_review',{'suggestions':[],'sql':'UPDATE'})
 def test_reject_many(self):
  with self.assertRaises(ValueError): validate_output('series_review',{'suggestions':[{}]*21})
