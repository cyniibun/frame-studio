import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import clipper


class StageProgressTests(unittest.TestCase):
    def test_export_reports_finished_clips_and_excludes_filtered_scenes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source.mp4';source.touch()
            plan=root/'scenes.json'
            clipper.save(plan,{'source':clipper.signature(source),'duration':6,'scenes':[
                {'start':0,'end':2,'title':'One'},
                {'start':2,'end':4,'title':'Intro','render':False},
                {'start':4,'end':6,'title':'Two'}]})
            messages=[]
            def encode(command):Path(command[-1]).write_bytes(b'video')
            args=SimpleNamespace(manifest=plan,output=root/'clips',limit=0,jobs=2,encoder='libx264',mute=False)
            with patch.object(clipper,'log',side_effect=messages.append),patch.object(clipper,'run',side_effect=encode),patch.object(clipper,'probe',return_value={'streams':[{'codec_type':'video'}],'format':{'duration':2}}):
                clipper.export(args)
            updates=[json.loads(line[9:]) for line in messages if line.startswith('PROGRESS ')]
            self.assertEqual([(p['stage'],p['done'],p['total']) for p in updates],[('exporting',0,2),('exporting',1,2),('exporting',2,2)])
            self.assertEqual(len(list((root/'clips').glob('*.mp4'))),2)
