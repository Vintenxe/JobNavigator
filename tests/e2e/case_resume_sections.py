"""resume-sections — the résumé editor's section order, on a scratch résumé: a move by keyboard, a
drag, an added section and a hidden one survive a reload, and an old résumé is not changed by
being opened."""
import json

from _suite import case
import _common as C
import h

BODY = {
    'name': 'ZZE Sections (e2e)',
    'is_base': False,   # a base would be scored against whatever other cases save meanwhile
    'json_data': {
        'header': {'name': 'ZZE E2E', 'contact_items': []}, 'summary': 'ZZE summary',
        'experience': [{'company': 'ZZE Company', 'title': 'ZZE Role', 'date': '2020', 'bullets': ['ZZE one', 'ZZE two']}],
        'skills': {'ZZE': 'a, b'}, 'education': [], 'projects': [{'name': 'ZZE Project', 'bullets': []}], 'publications': [],
    },
}
ORDER_JS = "() => [...document.querySelectorAll('[data-section]')].map((e) => e.dataset.section)"


def _doc(rid):
    st, d = h.get(f'/resumes/{rid}')
    return (d or {}).get('json_data') if st == 200 else None


def _saved(pg, rid, ok, tries=24):
    for _ in range(tries):
        d = _doc(rid)
        if d and ok(d):
            return d
        pg.wait_for_timeout(250)
    return _doc(rid)


@case('resume-sections')
def _resume_sections(c):
    st, made = h.post('/resumes', BODY)
    c.check('POST /api/resumes (non-base scratch row)', st in (200, 201) and isinstance(made, dict), st)
    if not (isinstance(made, dict) and made.get('id')):
        return
    rid = C.track('resumes', made['id'])
    layout = lambda d: [r['id'] for r in d.get('section_layout') or []]
    try:
        with h.browser() as b:
            pg = C.seeded_page(b, extra={'jobnavigator_v2_resume_sections': json.dumps([])})
            try:
                C.go(pg, f'/resumes/{rid}', settle=1800)
                c.eq('a résumé without a stored order lists the usual one', pg.evaluate(ORDER_JS),
                     ['summary', 'experience', 'skills', 'education', 'projects', 'publications'])
                c.check('opening it changes nothing', _doc(rid) == BODY['json_data'], _doc(rid))

                up = pg.get_by_role('button', name='Move Skills up')
                up.focus()
                pg.keyboard.press('Enter')
                d = _saved(pg, rid, lambda d: layout(d)[:2] == ['summary', 'skills'])
                c.eq('Enter on ▲ moves Skills above Experience', layout(d)[:3], ['summary', 'skills', 'experience'])
                c.eq('the focus stays on the moved section',
                     pg.evaluate("() => document.activeElement.getAttribute('aria-label')"), 'Move Skills up')

                box = lambda n: pg.get_by_role('button', name=f'Drag {n} to another place').bounding_box()
                a, t = box('Projects'), box('Skills')
                x, y = a['x'] + a['width'] / 2, a['y'] + a['height'] / 2
                pg.mouse.move(x, y)
                pg.mouse.down()
                pg.mouse.move(x, y - 8, steps=4)
                pg.mouse.move(x, t['y'] + 4, steps=20)
                pg.wait_for_timeout(350)
                pg.mouse.up()
                d = _saved(pg, rid, lambda d: layout(d)[1:2] == ['projects'])
                c.eq('dragging puts Projects above Skills', layout(d)[:3], ['summary', 'projects', 'skills'])

                pg.get_by_role('button', name='Hide Projects').click()
                pg.get_by_role('button', name='+ Add section').click()
                pg.keyboard.type('ZZE Certifications')
                pg.keyboard.press('Enter')
                pg.get_by_role('button', name='+ Text').click()
                pg.keyboard.type('ZZE certified')
                d = _saved(pg, rid, lambda d: any(i.get('text') == 'ZZE certified' for s in d.get('custom_sections') or [] for i in s['items']))
                c.eq('the added section is stored', [s['title'] for s in d.get('custom_sections') or []], ['ZZE Certifications'])
                c.check('the hidden section is marked, its content kept',
                        {'id': 'projects', 'hidden': True} in d['section_layout'] and d['projects'] == BODY['json_data']['projects'])

                pg.reload()
                pg.wait_for_timeout(1800)
                order = pg.evaluate(ORDER_JS)
                c.eq('the order survives a reload', order[:3], ['summary', 'projects', 'skills'])
                c.check('… and so does the added section', order[-1].startswith('custom:') and C.body_has(pg, 'ZZE Certifications'), order)
                c.check('… and the hidden one', pg.get_by_role('button', name='Show Projects').count() == 1)
            finally:
                pg.context.close()
    finally:
        st, _ = h.delete(f'/resumes/{rid}')
        C.untrack('resumes', rid)
        c.check('scratch résumé cleaned up', st in (200, 204, 404), st)
