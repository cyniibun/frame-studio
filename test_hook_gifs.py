"""A hook's subtext becomes Giphy searches, taught by the user's own saved hook→image reference pairs."""
import json
import unittest

import hook_gifs

REFS = [
    {'text': 'How it feels passing the car that was camping the left lane and being right abt their stereotype',
     'footage': 'The Fast and the Furious, Brian laughing while driving', 'origin': '!!ref research',
     'gif_face': 'paul walker', 'gif_moods': ['laughing', 'smug']},
    {'text': 'im definitely a hear me out when girls are rating the hottest guys', 'footage': 'Stock grizzly bear close-up',
     'origin': '!!ref research', 'gif_face': 'grizzly bear', 'gif_moods': ['proud']},
    {'text': 'low confidence guess', 'footage': 'Likely Paranormal Activity', 'origin': '!!ref research',
     'example_note': 'Original source: Likely Paranormal Activity (low confidence).', 'gif_face': 'paranormal activity', 'gif_moods': ['scared']},
    {'text': 'a monitor hook', 'footage': 'Vertical footage of an elderly couple', 'origin': 'daily monitor'},
]


class Examples(unittest.TestCase):
    def test_only_ref_hooks_with_a_known_source_teach_the_model(self):
        examples = hook_gifs.examples(REFS)
        self.assertEqual([e['face'] for e in examples], ['paul walker', 'grizzly bear'], 'tagged, confirmed refs only')
        self.assertEqual(examples[0]['moods'], ['laughing', 'smug'])

    def test_each_face_teaches_once(self):
        refs = REFS + [dict(REFS[1], text='another bear hook')]
        self.assertEqual([e['face'] for e in hook_gifs.examples(refs)], ['paul walker', 'grizzly bear'])

    def test_low_confidence_sources_are_left_out(self):
        refs = [{'text': 'x', 'footage': 'Unidentified dark clip', 'origin': '!!ref research'},
                {'text': 'y', 'footage': 'Unconfirmed: maybe someone', 'origin': '!!ref research'}]
        self.assertEqual(hook_gifs.examples(refs), [])


class Suggest(unittest.TestCase):
    def test_faces_then_moods_become_short_clean_searches(self):
        seen = {}
        def chat(body):
            seen.update(body)
            return {'message': {'content': json.dumps({'subtext': 'smug vindication',
                'faces': [' Paul Walker ', 'stock photo of a man', 'x' * 60],
                'moods': ['Smug', 'laughing', 'smug', 'meme', 'told you so', 'one too many', 'extra']})}}
        result = hook_gifs.suggest('passing the left lane camper and being right', refs=REFS, chat=chat)
        self.assertEqual(result['subtext'], 'smug vindication')
        self.assertEqual(result['faces'], ['paul walker'])
        self.assertEqual(result['queries'], ['paul walker', 'smug', 'laughing', 'extra'], 'moods are 1-2 word tags')
        prompt = json.dumps(seen['messages'])
        self.assertIn('FACE: paul walker', prompt, 'examples show the exact output wanted')
        self.assertIn('passing the left lane camper', prompt)
        self.assertNotIn('paranormal', prompt)
        self.assertEqual(seen['format']['required'], ['subtext', 'faces', 'scenes', 'moods'])

    def test_falls_back_to_keywords_when_the_model_is_off(self):
        def chat(body):raise OSError('connection refused')
        result = hook_gifs.suggest('When shawty choose another dude over you but now u can post yourself to that one KD audio',
                                   refs=REFS, chat=chat)
        self.assertFalse(result['ai'])
        self.assertTrue(result['queries'])
        self.assertTrue(all(len(q.split()) <= 3 for q in result['queries']))
        self.assertNotIn('the', ' '.join(result['queries']).split())

    def test_empty_hook_is_refused(self):
        with self.assertRaises(ValueError):hook_gifs.suggest('  ', refs=REFS, chat=lambda b: {})


if __name__ == '__main__':
    unittest.main()


class Backends(unittest.TestCase):
    def test_atomic_chat_first_then_ollama(self):
        calls = []
        def atomic(body):calls.append('atomic');raise OSError('Atomic Chat closed')
        def ollama(body):
            calls.append('ollama')
            return {'message': {'content': json.dumps({'subtext': 'hype', 'faces': [], 'moods': ['hyped crowd']})}}
        result = hook_gifs.suggest('the drop hits', refs=REFS, chat=hook_gifs.chain(atomic, ollama))
        self.assertEqual(calls, ['atomic', 'ollama'] * 2, 'name step and suggestion each try Atomic first')
        self.assertEqual(result['queries'], ['hyped crowd'])

    def test_atomic_reply_is_read_from_openai_format(self):
        sent = {}
        def post(url, body, headers):
            sent.update(url=url, body=body, headers=headers)
            return {'choices': [{'message': {'content': '```json\n{"subtext": "s", "faces": [], "moods": ["a b"]}\n```'}}]}
        reply = hook_gifs.atomic_chat({'messages': [{'role': 'user', 'content': 'hi'}], 'format': hook_gifs.SCHEMA}, post=post)
        self.assertEqual(json.loads(reply['message']['content'])['moods'], ['a b'])
        self.assertTrue(sent['url'].endswith('/v1/chat/completions'))
        self.assertEqual(sent['headers']['Authorization'], 'Bearer atomic')
        self.assertNotIn('format', sent['body'])


class NamedFaces(unittest.TestCase):
    def test_a_name_in_the_hook_becomes_the_first_face(self):
        def chat(body):
            if body['format']['required'] == ['names']:
                return {'message': {'content': json.dumps({'names': ['Kevin Durant']})}}
            return {'message': {'content': json.dumps({'subtext': 's', 'faces': ['keanu reeves'], 'moods': ['sad']})}}
        result = hook_gifs.suggest('now u can post yourself to that one KD audio', refs=REFS, chat=chat)
        self.assertEqual(result['faces'], ['kevin durant', 'keanu reeves'])
        self.assertEqual(result['queries'][0], 'kevin durant')

    def test_name_step_failing_does_not_stop_suggestions(self):
        def chat(body):
            if body['format']['required'] == ['names']:raise OSError('timeout')
            return {'message': {'content': json.dumps({'subtext': 's', 'faces': ['steve harrington'], 'moods': ['deadpan']})}}
        self.assertEqual(hook_gifs.suggest('he asks for hotspot', refs=REFS, chat=chat)['faces'], ['steve harrington'])

    def test_atomic_is_forced_to_answer_in_the_schema(self):
        sent = {}
        def post(url, body, headers):
            sent.update(body)
            return {'choices': [{'message': {'content': '{"names": []}'}}]}
        hook_gifs.atomic_chat({'messages': [{'role': 'system', 'content': 'x'}], 'format': hook_gifs.NAMES_SCHEMA}, post=post)
        self.assertEqual(sent['response_format']['json_schema']['schema'], hook_gifs.NAMES_SCHEMA)


class Scenes(unittest.TestCase):
    def test_a_scene_hook_can_have_no_face(self):
        def chat(body):
            if body['format']['required'] == ['names']:return {'message': {'content': json.dumps({'names': []})}}
            return {'message': {'content': json.dumps({'subtext': 'strangers bonding', 'faces': [], 'scenes': ['rave hug', 'crowd dancing'], 'moods': ['wholesome']})}}
        result = hook_gifs.suggest('every set needs one tune that makes strangers hug', refs=REFS, chat=chat)
        self.assertEqual(result['faces'], [])
        self.assertEqual(result['scenes'], ['rave hug', 'crowd dancing'])
        self.assertEqual(result['queries'], ['rave hug', 'crowd dancing', 'wholesome'])

    def test_schema_asks_for_scenes(self):
        self.assertIn('scenes', hook_gifs.SCHEMA['required'])


class Learning(unittest.TestCase):
    def test_kept_picks_teach_first(self):
        picks = [{'text': 'the drop hits', 'gif_face': 'kevin durant', 'gif_moods': ['hyped'], 'origin': 'gif pick'}]
        self.assertEqual([e['face'] for e in hook_gifs.examples(picks + REFS)], ['kevin durant', 'paul walker', 'grizzly bear'])

    def test_blocked_faces_are_never_suggested(self):
        def chat(body):
            if body['format']['required'] == ['names']:return {'message': {'content': json.dumps({'names': ['kevin spacey']})}}
            return {'message': {'content': json.dumps({'subtext': 's', 'faces': ['kevin spacey', 'keanu reeves'], 'moods': ['calm']})}}
        result = hook_gifs.suggest('h', refs=REFS, chat=chat, avoid={'kevin spacey'})
        self.assertEqual(result['faces'], ['keanu reeves'])
        self.assertNotIn('kevin spacey', result['queries'])
