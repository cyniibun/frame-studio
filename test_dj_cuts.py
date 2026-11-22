import unittest
import cv2
import numpy as np
import dj_cuts

class CameraTests(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(7)
        self.a=rng.integers(0,256,(180,320,3),dtype=np.uint8)
        self.b=rng.integers(0,256,(180,320,3),dtype=np.uint8)

    def test_same_camera_geometry_and_unrelated_views(self):
        shifted=cv2.warpAffine(self.a,np.float32([[1,0,3],[0,1,2]]),(320,180))
        self.assertTrue(dj_cuts.same_angle(self.a,shifted))
        self.assertFalse(dj_cuts.same_angle(self.a,self.b))
        self.assertFalse(dj_cuts.same_angle(np.zeros_like(self.a),self.a))

    def test_continuous_angle_merges_but_return_to_previous_camera_is_new(self):
        shots=[{'id':i,'start':i*3,'end':(i+1)*3} for i in range(4)]
        result=dj_cuts.boundaries(shots,[self.a,self.a,self.b,self.a],[0,1,2,3])
        self.assertEqual([r['shot_id'] for r in result],[0,2,3])

    def test_brief_blank_flash_does_not_make_tiny_clip(self):
        shots=[{'id':0,'start':0,'end':3},{'id':1,'start':3,'end':3.3},{'id':2,'start':3.3,'end':7}]
        result=dj_cuts.boundaries(shots,[self.a,np.full_like(self.a,255),self.a],[0,1,2])
        self.assertEqual([r['shot_id'] for r in result],[0])

    def test_one_dark_sample_never_discards_a_long_camera_interval(self):
        result=dj_cuts.boundaries([{'id':0,'start':0,'end':120}],[np.zeros_like(self.a)],[0])
        self.assertTrue(result[0]['render'])
        self.assertEqual(result[0]['content_type'],'footage')
