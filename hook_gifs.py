"""Turn a hook into Giphy searches by reading its subtext, the way reference posts pair a hook with a face.

The local model (Ollama) is shown the user's own saved hook→image reference pairs (hooks with origin '!!ref research'
and a confirmed source) and asked who "you" are in the joke and which reaction sells it. Only the resulting
search words ever leave the Mac (to Giphy). If the model is off, a plain keyword fallback still gives searches.
"""
import json
import os
import re
import urllib.request

MODEL = 'qwen3.5:latest'
MAX_QUERIES = 5
UNSURE = ('unidentified', 'unconfirmed', "creator's own", 'quote card', 'screenshot', 'graph template', 'no media')
STOP = set('''a about abt after again all also am an and any are as at be because been being but by can cant could did do does dont
for from get gets go goes gonna got gotta had has have he her him his how i im if in into is it its ive just know like lowk lowkey
make me mfs my no not now of on one or our out over shi so some such than that thats the their them then there these they this to
too ts u ur us very was we were what when where which while who will with would yk yo you your youre'''.split())

SCHEMA = {'type': 'object', 'required': ['subtext', 'faces', 'scenes', 'moods'],
          'properties': {'subtext': {'type': 'string'}, 'faces': {'type': 'array', 'items': {'type': 'string'}},
                         'scenes': {'type': 'array', 'items': {'type': 'string'}},
                         'moods': {'type': 'array', 'items': {'type': 'string'}}}}
NAMES_SCHEMA = {'type': 'object', 'required': ['names'], 'properties': {'names': {'type': 'array', 'items': {'type': 'string'}}}}
NAMES_GUIDE = '''List every real person, character, show, film or named audio/clip this TikTok hook mentions, as Giphy search
tags (full common name, lowercase, 1-3 words; expand nicknames like "KD" to "kevin durant"; fix misspellings).
Ignore generic people ("bro", "shawty", "she", "the dj"). If none, return an empty list.'''
JUNK = ('stock', 'photo', 'meme', 'gif', 'footage', 'clip', 'image', 'picture', 'video')

GUIDE = '''You pick reaction GIFs for TikTok meme posts on music-scene and gaming meme accounts.
The hook text is the joke; the GIF is the face of "you" (or "they") in it.
Know the scene slang: an "id" is an unreleased tune, "pulls the id"/"the switch"/"the drop" are hype peaks,
"rewind" means the crowd demanded it again, b2b is two DJs sharing decks, "missile"/"banger" means a great tune,
lowk/ts/shi/hb/mfs are casual filler; khhv/ltb/htn/mtb/ioi are looksmax slang.
1. subtext: who "you" are and the exact feeling that sells the punchline, at most 12 words.
2. faces: 0-2 famous, meme-established reaction faces that embody that feeling, as Giphy tags of 1-3 words
   (a person's or character's name, e.g. "steve harrington", "paul walker", or an animal like "grizzly bear").
   Only when a face truly fits the joke; many hooks are about a scene, not a person: then return [].
   Never pick disgraced or controversial people.
3. scenes: 1-2 Giphy tags of the literal situation, 1-2 words (e.g. "rave hug", "crowd dancing", "dj booth", "car sunset").
4. moods: 1-2 one-word or two-word Giphy mood tags (e.g. "smug", "deadpan", "side eye", "hyped").
Giphy matches tags, so long phrases find nothing. Never describe the media ("stock photo", "meme", "footage").
If the hook names a person, character, clip or audio (e.g. "that one KD audio", "Alex Honnold", "Timothy Chalamet"),
that named one is the first face. Otherwise pick from your own knowledge of famous reaction faces.
The proven pairs show HOW a face matches a hook; they are a starting library, not a limit. Reuse one of their
faces only when this hook is the same kind of joke.'''


def examples(hooks, limit=40):
    """Ref hooks tagged with a Giphy face and moods, from confirmed sources only (no low-confidence or flagged refs)."""
    out = []
    # The user's own kept picks teach first, then the tagged refs.
    hooks = sorted(hooks, key=lambda h: h.get('origin') != 'gif pick')
    for hook in hooks:
        face, note = str(hook.get('gif_face') or '').strip(), str(hook.get('example_note') or '').lower()
        if hook.get('origin') not in ('!!ref research', 'gif pick') or not face or 'low confidence' in note or note.startswith('risk'):continue
        if any(e['face'] == face for e in out):continue
        out.append({'hook': str(hook.get('text', ''))[:300], 'face': face, 'moods': list(hook.get('gif_moods') or [])[:3]})
    return out[:limit]


def _clean(queries, words=3):
    seen, out = set(), []
    for q in queries if isinstance(queries, list) else []:
        q = re.sub(r'\s+', ' ', str(q)).strip().lower()
        if not q or len(q) > 40 or len(q.split()) > words or any(j in q.split() for j in JUNK) or q in seen:continue
        seen.add(q);out.append(q)
    return out


def _keywords(hook):
    words = [w for w in re.findall(r"[a-z0-9']+", hook.lower()) if w not in STOP and len(w) > 2]
    unique = list(dict.fromkeys(words))
    return _clean([' '.join(unique[i:i + 2]) for i in range(0, min(len(unique), 6), 2)] or [hook[:40]])[:MAX_QUERIES]


def _ollama(body):
    request = urllib.request.Request('http://127.0.0.1:11434/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.load(response)


# Optional: a local OpenAI-compatible chat server (for example Atomic Chat or LM Studio) tried before Ollama.
# Off unless FRAME_ATOMIC_URL and FRAME_ATOMIC_MODEL are set; FRAME_ATOMIC_API_KEY if the server wants a token.
ATOMIC_URL = os.environ.get('FRAME_ATOMIC_URL', '')
ATOMIC_MODEL = os.environ.get('FRAME_ATOMIC_MODEL', '')


def _post(url, body, headers):
    request = urllib.request.Request(url, json.dumps(body).encode(), {'Content-Type': 'application/json', **headers})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def atomic_chat(body, post=_post):
    """Send an Ollama-style chat body to the optional OpenAI-compatible server and return an Ollama-style reply."""
    messages = [dict(m) for m in body['messages']]
    reply = post(ATOMIC_URL.rstrip('/') + '/v1/chat/completions',
                 {'model': ATOMIC_MODEL, 'messages': messages, 'temperature': 0.4, 'max_tokens': 600,
                  'chat_template_kwargs': {'enable_thinking': False},
                  'response_format': {'type': 'json_schema', 'json_schema': {'name': 'answer', 'schema': body.get('format') or SCHEMA}}},
                 {'Authorization': 'Bearer ' + (os.environ.get('FRAME_ATOMIC_API_KEY') or 'atomic')})
    content = (reply.get('choices') or [{}])[0].get('message', {}).get('content') or ''
    match = re.search(r'\{.*\}', content, re.S)
    return {'message': {'content': match.group(0) if match else ''}}


def chain(*backends):
    """Try each model backend in turn; the first that answers wins."""
    def run(body):
        error = OSError('No local model answered.')
        for backend in backends:
            try:
                reply = backend(body)
                if isinstance(json.loads(reply.get('message', {}).get('content') or ''), dict):return reply
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as failure:
                error = failure if isinstance(failure, OSError) else OSError(str(failure))
        raise error
    return run


def suggest(hook, *, refs, chat=None, avoid=()):
    chat = chat or (chain(atomic_chat, _ollama) if ATOMIC_URL and ATOMIC_MODEL else _ollama)
    """{'subtext', 'queries', 'ai'} for a hook. Never raises for a model failure; falls back to keywords."""
    hook = re.sub(r'\s+', ' ', str(hook or '')).strip()[:500]
    if not hook:raise ValueError('Write or choose a hook first.')
    names = []
    try:
        named = json.loads(chat({'model': MODEL, 'stream': False, 'think': False, 'format': NAMES_SCHEMA, 'keep_alive': '5m',
                                 'options': {'temperature': 0, 'num_predict': 120},
                                 'messages': [{'role': 'system', 'content': NAMES_GUIDE}, {'role': 'user', 'content': hook}]})
                           .get('message', {}).get('content') or '{}')
        names = [n for n in _clean(named.get('names')) if n not in avoid][:2]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    pairs = '\n'.join(f'- HOOK: {e["hook"]}\n  FACE: {e["face"]} | MOODS: {", ".join(e["moods"])}' for e in examples(refs))
    body = {'model': MODEL, 'stream': False, 'think': False, 'format': SCHEMA, 'keep_alive': '5m',
            'options': {'temperature': 0.4, 'num_predict': 300},
            'messages': [{'role': 'system', 'content': GUIDE},
                         {'role': 'user', 'content': f'Proven pairs from posts that went viral:\n{pairs}\n\nNew hook: {hook}'}]}
    try:
        reply = json.loads(chat(body).get('message', {}).get('content') or '{}')
        faces, moods = [f for f in dict.fromkeys(names + _clean(reply.get('faces'))) if f not in avoid][:3], _clean(reply.get('moods'), words=2)
        scenes = _clean(reply.get('scenes'), words=2)[:2]
        queries = list(dict.fromkeys(faces + scenes + moods))[:MAX_QUERIES]
        if queries:
            return {'subtext': str(reply.get('subtext', ''))[:120], 'faces': faces, 'scenes': scenes, 'moods': moods,
                    'queries': queries, 'ai': True}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return {'subtext': '', 'faces': names, 'scenes': [], 'moods': [], 'queries': list(dict.fromkeys(names + _keywords(hook)))[:MAX_QUERIES], 'ai': False}
