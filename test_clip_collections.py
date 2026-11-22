import json
from pathlib import Path
import tempfile
import unittest
from clip_collections import Store


class CollectionTests(unittest.TestCase):
    def test_membership_is_deduplicated_persistent_and_removable_without_media_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);media=root/'precious.mp4';media.write_bytes(b'untouched')
            store=Store(root);item=store.create('Night drive');key=item['id'];a='a'*64;b='b'*64
            store.edit(key,add=[a,a,b],allowed={a,b})
            self.assertEqual(Store(root).all()[0]['clips'],[a,b])
            store.edit(key,name='After dark',remove=[a])
            self.assertEqual(store.all()[0]['name'],'After dark')
            self.assertEqual(store.all()[0]['clips'],[b])
            self.assertEqual(media.read_bytes(),b'untouched')
            # Disconnected/unindexed clips stay saved until explicitly removed.
            store.edit(key,name='Saved offline',allowed=set())
            self.assertEqual(store.all()[0]['clips'],[b])

    def test_invalid_name_unknown_clips_and_missing_collection_do_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp));item=store.create('Sports')
            for name in ['', 'x'*81, 'sports']:
                with self.assertRaises(ValueError):store.create(name)
            before=(Path(tmp)/'collections.json').read_bytes()
            with self.assertRaises(ValueError):store.edit(item['id'],add=['f'*64],allowed=set())
            with self.assertRaises(ValueError):store.edit('missing',name='Nope')
            self.assertEqual((Path(tmp)/'collections.json').read_bytes(),before)
