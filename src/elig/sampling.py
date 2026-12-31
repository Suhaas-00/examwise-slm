"""Synthetic record sampling for training data (build time only; never imported at runtime)."""
from .oracle import resolve_v

NAMED = None
OTHER_UG = ['BA', 'BSc', 'BCom', 'BBA']
OTHER_PG = ['MSc Chemistry', 'MCom']
DELTAS = [0, 0, 0, 1, -1, 1, -1, 2, -2, 5, -5, 10, -10, 0.5, -0.5, 0.1, -0.1]


def programmes(spec):
    g = spec['programme_groups']
    return ([('UG', 'BTech'), ('UG', 'Architecture')] + [('UG', n) for n in OTHER_UG] + [('PG', 'MBA'), ('PG', 'Psychology')]
            + [('PG', n) for n in g['TRIMESTER_PG'] + g['INTERDISC'] + OTHER_PG])


def pct(rng):
    v = rng.randint(0, 100)
    return v if rng.random() < 0.75 else min(100, v + 0.5)


def gen_field(rng, path, meta):
    leaf = path.split('.')[-1]
    if meta['type'] == 'boolean':
        return rng.random() < 0.75
    if meta['type'] == 'list':
        return [pct(rng) for _ in range(rng.choice([2, 3, 4]))]
    if 'batch_year' in leaf:
        return rng.randint(2019, 2025)
    if 'years_since' in leaf:
        return rng.choice([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 7.5, 8, 9])
    if 'percentage' in leaf:
        return pct(rng)
    if 'failed_trimester_number' in leaf:
        return rng.randint(1, 6)
    if 'days_after_return' in leaf:
        return rng.randint(0, 20)
    if 'backlog_count' in leaf:
        return rng.choice([0, 0, 0, 1, 2, 3])
    return rng.randint(0, 5)


def sample_facts(rng, spec, null_p=0.08):
    progs = programmes(spec)
    lvl, name = rng.choice(progs)
    facts = {p: gen_field(rng, p, m) for p, m in spec['fields'].items()}
    facts['student.programme_level'], facts['student.programme_name'] = lvl, name
    for p in facts:
        if rng.random() < null_p:
            facts[p] = None
    return facts


def _num(rng, path, thr):
    v = thr + rng.choice(DELTAS)
    if 'percentage' in path:
        v = min(100, max(0, v))
    elif 'years_since' not in path:
        v = max(0, round(v))
    return int(v) if float(v).is_integer() else round(v, 1)


def snap(rng, spec, cl, facts, p=0.7):
    conds = list(cl.get('trigger', [])) + list(cl.get('checks', []))
    if cl.get('decision_table'):
        for row in cl['decision_table']['rows']:
            conds += list(row.get('when', []))
    for c in conds:
        f, op = c['f'], c['op']
        if op in ('>=', '<=', '<', '>'):
            known, thr = resolve_v(c['v'], facts)
            if known and thr is not None and rng.random() < p:
                facts[f] = _num(rng, f, thr)
        elif op == 'all>=':
            thr = c['v']
            if rng.random() < p:
                facts[f] = [_num(rng, f, thr) if rng.random() < 0.34 else min(100, thr + rng.choice([0, 1, 5, 10])) for _ in range(3)]
        elif op == '==' and rng.random() < p:
            facts[f] = (rng.choice([0, 0, 1, 2]) if isinstance(c['v'], int) and not isinstance(c['v'], bool) else rng.random() < 0.5)


def fit_scope(rng, spec, cl, facts, p_match=0.7):
    named = {n for g in spec['programme_groups'].values() for n in g}
    lv = {n: l for l, n in programmes(spec)}
    if rng.random() < p_match:
        for c in cl.get('scope', []):
            f, op, v = c['f'], c['op'], c['v']
            if op == '==':
                facts[f] = v
            elif op == 'in':
                facts[f] = rng.choice(v)
            elif op == 'not_in':
                facts[f] = rng.choice(sorted(named)) if rng.random() < 0.5 else rng.choice(['BA', 'BSc', 'BCom', 'BBA', 'MSc Chemistry', 'MCom'])
            elif op == '<=':
                facts[f] = rng.randint(v - 5, v)
            elif op == '>=':
                facts[f] = rng.randint(v, v + 3)
        n = facts.get('student.programme_name')
        if n in lv and not any(c['f'] == 'student.programme_level' for c in cl.get('scope', [])) and rng.random() < 0.9:
            facts['student.programme_level'] = lv[n]


def inject_nulls(rng, cl, facts, needed):
    r = rng.random()
    if r < 0.30:
        facts[rng.choice(needed)] = None
    elif r < 0.36 and len(needed) > 1:
        for p in rng.sample(needed, 2):
            facts[p] = None


def sample_for_clause(rng, spec, cl, needed):
    facts = sample_facts(rng, spec)
    fit_scope(rng, spec, cl, facts)
    snap(rng, spec, cl, facts)
    if cl.get('decision_table') and rng.random() < 0.5:
        # Ensure balanced coverage across no-shortage, valid medical, late/invalid medical, <75, fine paid/unpaid
        mode = rng.choice(['no_shortage', 'valid_med', 'late_med', 'low_o', 'fine_ok', 'fine_no'])
        if mode == 'no_shortage':
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([85, 88, 92])
            facts['course_record.course_attendance_percentage_last_working_day'] = rng.choice([75, 80, 90])
        elif mode == 'valid_med':
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([70, 80])
            facts['course_record.course_attendance_percentage_last_working_day'] = rng.choice([65, 70])
            facts['course_record.medical_case.claimed'] = True
            facts['course_record.medical_case.certificate_from_hospital'] = True
            facts['course_record.medical_case.days_after_return_to_college'] = rng.choice([0, 5, 10])
        elif mode == 'late_med':
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([78, 80])
            facts['course_record.course_attendance_percentage_last_working_day'] = 70
            facts['course_record.medical_case.claimed'] = True
            facts['course_record.medical_case.certificate_from_hospital'] = rng.choice([True, False])
            facts['course_record.medical_case.days_after_return_to_college'] = rng.choice([11, 12, 15])
            facts['semester_record.attendance_fine_paid_before_last_working_day'] = rng.choice([True, False])
        elif mode == 'low_o':
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([60, 74])
            facts['course_record.course_attendance_percentage_last_working_day'] = rng.choice([70, 80])
            facts['course_record.medical_case.claimed'] = False
            facts['semester_record.attendance_fine_paid_before_last_working_day'] = rng.choice([True, False])
        elif mode == 'fine_ok':
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([75, 80, 84])
            facts['course_record.course_attendance_percentage_last_working_day'] = rng.choice([70, 80])
            facts['course_record.medical_case.claimed'] = False
            facts['semester_record.attendance_fine_paid_before_last_working_day'] = True
        else:
            facts['semester_record.overall_attendance_percentage_last_working_day'] = rng.choice([75, 80, 84])
            facts['course_record.course_attendance_percentage_last_working_day'] = rng.choice([70, 80])
            facts['course_record.medical_case.claimed'] = False
            facts['semester_record.attendance_fine_paid_before_last_working_day'] = False
    inject_nulls(rng, cl, facts, needed)
    return facts
