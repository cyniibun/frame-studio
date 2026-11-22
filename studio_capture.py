"""Read-only TikTok Studio capture: check the adapter's selectors and save sanitized page snapshots.

Opens Upload and Content in Frame's dedicated profile. It never selects a file, edits, or schedules.
Run: .venv/bin/python -B studio_capture.py
"""
from datetime import datetime
import fcntl
import json
from pathlib import Path
import re
import sys

from schedule_studio import ACCOUNT_BUTTON, POST_COLUMNS, POST_LINK, POSTS, UPLOAD, EASTERN

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / 'fixtures' / 'studio'

# Selectors the adapter uses on pages reachable without uploading. Editor/sound/schedule controls
# only exist after a file is selected, so this capture cannot check them; dry run covers those.
CHECKS = {
    'upload': [
        ('account menu button', lambda page: page.locator(ACCOUNT_BUTTON)),
        ('Select video button', lambda page: page.get_by_role('button', name='Select video', exact=True)),
    ],
    'content': [
        ('account menu button', lambda page: page.locator(ACCOUNT_BUTTON)),
        ('Posts (Created on) sort button', lambda page: page.get_by_role('button', name='Posts (Created on)', exact=True)),
        ('post rows with links', lambda page: page.locator(POST_COLUMNS).filter(has=page.locator(POST_LINK))),
        ('scheduled Alarm icon', lambda page: page.locator(POST_COLUMNS + ' [data-icon="Alarm"]')),
        ('scheduled time badge', lambda page: page.locator(POST_COLUMNS + ' [data-tt="components_PublishStageLabel_FlexCenter"]')),
    ],
}

# Clones the rendered page, dropping what is not shown, scripts, styling, and signed URL parameters.
SNAPSHOT_JS = r'''() => {
  const live = [...document.body.querySelectorAll('*')];
  const body = document.body.cloneNode(true);
  const copies = [...body.querySelectorAll('*')];
  const drop = [];
  live.forEach((element, index) => {
    const hidden = typeof element.checkVisibility === 'function'
      ? !element.checkVisibility({checkVisibilityCSS: true}) : !element.getClientRects().length;
    if (hidden || /^(SCRIPT|NOSCRIPT|STYLE|LINK|META|IFRAME|TEMPLATE|VIDEO|AUDIO|CANVAS)$/.test(element.tagName)) drop.push(copies[index]);
  });
  drop.forEach(element => element.remove());
  for (const element of body.querySelectorAll('*')) {
    for (const {name, value} of [...element.attributes]) {
      if (name === 'style' || name === 'nonce' || name === 'srcset' || name.startsWith('on')) element.removeAttribute(name);
      else if (name === 'src' || name === 'href' || name === 'poster') element.setAttribute(name, value.split(/[?#]/)[0]);
    }
  }
  return '<!doctype html><html><head><meta charset="utf-8"><title>' + document.title.replace(/[<&]/g, '') +
    '</title></head>' + body.outerHTML + '</html>';
}'''


def snapshot(page):
    return page.evaluate(SNAPSHOT_JS)


def run_checks(page, name):
    results = []
    for label, find in CHECKS[name]:
        try:
            locator = find(page)
            count = locator.count()
            visible = count > 0 and locator.first.is_visible()
            results.append({'page': name, 'check': label, 'count': count, 'visible': visible, 'ok': visible})
        except Exception as error:
            results.append({'page': name, 'check': label, 'ok': False, 'error': str(error).splitlines()[0][:200]})
    return results


def step(report, label, action):
    try:
        value = action()
        report['steps'].append({'step': label, 'ok': True})
        return value
    except Exception as error:
        report['steps'].append({'step': label, 'ok': False, 'error': str(error).splitlines()[0][:300]})
        return None


def capture(profile, out):
    from schedule_studio import Studio

    out.mkdir(parents=True, exist_ok=True)
    report = {'captured_at': datetime.now(EASTERN).isoformat(), 'read_only': True, 'steps': [], 'checks': []}
    with Studio(profile) as studio:
        page = studio.page
        step(report, 'open Upload', lambda: page.goto(UPLOAD, wait_until='domcontentloaded'))
        step(report, 'wait for Select video', lambda: page.get_by_role('button', name='Select video', exact=True).wait_for(state='visible', timeout=30000))
        report['upload_url'] = page.url.split('?')[0]
        report['checks'] += run_checks(page, 'upload')
        html = step(report, 'snapshot Upload', lambda: snapshot(page))
        if html:
            (out / 'upload.html').write_text(html)
        step(report, 'verify the configured account menu', lambda: studio._verify_account(page))

        posts = studio.context.new_page()
        page.bring_to_front()
        scheduled = step(report, 'read Posts list (same read as Sync)', lambda: studio._read_posts(posts))
        if scheduled is not None:
            report['scheduled_posts'] = [{'post_id': post['post_id'], 'slot': post['slot']} for post in scheduled]
        report['checks'] += run_checks(posts, 'content')
        html = step(report, 'snapshot Content', lambda: snapshot(posts))
        if html:
            (out / 'content.html').write_text(html)
        posts.close()
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    profile = Path.home() / 'Library' / 'Application Support' / 'Frame' / 'TikTok Studio'  # same as Calendar.profile
    lock_path = ROOT / 'output' / 'assembly' / 'schedule' / '.worker.lock'
    out = FIXTURES / datetime.now(EASTERN).strftime('%Y-%m-%d')
    # The scheduler's lock keeps Frame's worker and this capture from opening the profile together.
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit('Frame’s scheduler is using the Studio browser. Wait for it to finish, then retry.')
        report = capture(profile, out)
    failed = [item for item in report['steps'] + report['checks'] if not item['ok']]
    for item in report['steps'] + report['checks']:
        label = item.get('step') or f"{item['page']}: {item['check']} (count {item.get('count', '?')})"
        print(('PASS ' if item['ok'] else 'FAIL ') + label + ('' if item['ok'] else ' — ' + item.get('error', 'not visible')))
    for post in report.get('scheduled_posts', []):
        print('SCHEDULED', post['post_id'], post['slot'])
    print('Saved', out)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
