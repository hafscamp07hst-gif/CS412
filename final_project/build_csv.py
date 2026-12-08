# File: final_project/build_csv.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/8/2026
# Description: Convert collected BU catalog data into course and meeting CSV files.

"""Run python final_project/build_csv.py from the django folder.

This reads the saved source data. To import the resulting CSV files, run
load_data() from final_project.models in the Django shell.
"""

import csv
import datetime
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'data' / 'source'

HUBS={
 'Aesthetic Exploration':'AE','Creativity/Innovation':'CI','Critical Thinking':'CT',
 'Digital/Multimedia Expression':'DME','Ethical Reasoning':'ER','First-Year Writing Seminar':'FWS',
 'Global Citizenship and Intercultural Literacy':'GCI','Historical Consciousness':'HC',
 'The Individual in Community':'IIC','Oral and/or Signed Communication':'OSC',
 "Philosophical Inquiry and Life's Meanings":'PI','Quantitative Reasoning I':'QR1',
 'Quantitative Reasoning II':'QR2','Research and Information Literacy':'RIL',
 'Scientific Inquiry I':'SCI1','Scientific Inquiry II':'SCI2','Social Inquiry I':'SI1',
 'Social Inquiry II':'SI2','Teamwork/Collaboration':'TWC','Writing-Intensive Course':'WIC',
 'Writing, Research, and Inquiry':'WRI',
}

REQUIRED={'CS111','CS112','CS131','CS132','CS210','CS330','EC101','EC102','EC201','EC202','EC203','EC204','MA123'}

CS_AB={'CS103','CS105','CS111','CS112','CS131','CS132','CS210','CS235','CS237',
       'CS320','CS330','CS332','CS351','CS365','CS410','CS411','CS413','CS440','CS454','CS455','CS460',
       'CS505','CS506','CS512','CS521','CS523','CS528','CS538','CS542','CS544','CS561','CS581','CS582','CS585'}


def minutes(text):
    """Convert text, a time such as '9:30 am', to minutes after midnight."""
    t = datetime.datetime.strptime(text, '%I:%M %p')
    return t.hour * 60 + t.minute


def parse_time(row):
    """Read the day and time values from row, a collected meeting dictionary.

    Return None if the meeting has no fixed time or ends before it starts.
    """
    match = re.fullmatch('([MTWRFSU]+) (\\d{1,2}:\\d{2} [ap]m)-(\\d{1,2}:\\d{2} [ap]m)', row['schedule'])
    if not match:
        return None
    days, start, end = match.groups()
    start, end = (minutes(start), minutes(end))
    if start >= end:
        return None
    return (days, start, end)


def conflict(rows):
    """Return True if any meetings in rows overlap on the same day.

    rows contains (days, start, end) tuples, with times measured in minutes.
    """
    for i, first in enumerate(rows):
        for second in rows[i + 1:]:
            if first[1] < second[2] and second[1] < first[2] and set(first[0]) & set(second[0]):
                return True
    return False


def prepare_options(record):
    """Build CSV meeting rows from record, one collected course dictionary.

    Return the rows and a note. Keep required lecture/lab meetings together;
    leave unclear section combinations out of the recommended schedules.
    """
    raw = record['meetings']
    short = ''.join(record['code'].split()[1:])
    if not raw:
        return ([], 'No Spring 2027 schedule is published on the source page.')
    if not record['credits'].isdigit() or int(record['credits']) == 0:
        return ([], 'Variable-credit course; catalog only.')
    if 'Part of a Hub sequence' in record['hubs']:
        return ([], 'Hub credit depends on completing a sequence; catalog only.')
    if any((re.search('for master.?s students only', m['notes'], re.I) for m in raw)):
        return ([], 'Published section is restricted to masters students; catalog only.')
    if record['code'].split()[1] not in {'CS', 'EC'} and any((re.search('majors?\\s+only', m['notes'], re.I) for m in raw)):
        return ([], 'Published sections are restricted to another major; catalog only.')
    sections = {}
    notes = {}
    for row in raw:
        parsed = parse_time(row)
        if parsed is None:
            return ([], 'Some meetings have no fixed weekly time; catalog only.')
        section = row['section']
        if section not in sections:
            sections[section] = []
            notes[section] = []
        if parsed not in sections[section]:
            sections[section].append(parsed)
        if row['notes'] not in notes[section]:
            notes[section].append(row['notes'])
    # Include weekly exam periods stated in the section notes.
    for section in sections:
        for note in notes[section]:
            match = re.search('reserve (Monday|Tuesday|Wednesday|Thursday|Friday)s?\\s+(\\d{1,2}:\\d{2})\\s*-\\s*(\\d{1,2}:\\d{2})\\s*([ap]m)', note, re.I)
            if match:
                day, start, end, suffix = match.groups()
                period = ({'Monday': 'M', 'Tuesday': 'T', 'Wednesday': 'W', 'Thursday': 'R', 'Friday': 'F'}[day.title()], minutes(start + ' ' + suffix.lower()), minutes(end + ' ' + suffix.lower()))
                if period not in sections[section]:
                    sections[section].append(period)
    labels = sorted(sections)
    combinations = []
    reason = ''
    # These CAS CS courses require a lecture and one B lab/discussion.
    if record['code'].startswith('CAS ') and short in CS_AB and any((s.startswith('B') for s in labels)):
        lectures = [s for s in labels if re.fullmatch('A\\d+', s)]
        labs = [s for s in labels if re.fullmatch('B\\d+', s)]
        if set(lectures + labs) != set(labels):
            return ([], 'Additional section components need manual review; catalog only.')
        if short == 'CS561':
            labs = [s for s in labs if s == 'B1']
        combinations = [[a, b] for a in lectures for b in labs]
        reason = 'Reviewed A lecture + one B lab/discussion. '
    elif record['code'].startswith('CAS ') and short == 'CS391':
        combinations = [['G1', b] for b in ['G2', 'G3'] if b in sections]
        reason = 'Source explicitly requires G1 plus G2 or G3. '
    elif record['code'].startswith('CAS ') and short == 'CS392':
        combinations = [['M1']] if 'M1' in sections else []
        reason = 'X1 is equivalent to CS112 and is excluded from upper-level elective recommendations. '
    elif record['code'].startswith('CAS ') and short in {'EC101', 'EC102', 'EC201', 'EC202', 'EC203'}:
        for lecture in labels:
            if re.fullmatch('([A-Z])\\1', lecture):
                children = [s for s in labels if re.fullmatch(lecture[0] + '\\d', s)]
                combinations.extend([[lecture, child] for child in children])
        reason = 'Reviewed matching-letter lecture + one discussion. '
    else:
        # Use discussion/lab ranges from the notes when they are explicit.
        used = set()
        for lecture in labels:
            text = ' '.join(notes[lecture]).replace('–', '-').replace('—', '-')
            ranges = re.findall('\\b([A-Z])(\\d+)\\s*-\\s*\\1?(\\d+)\\b', text)
            if not ranges or not re.search('discussion|lab|DIS\\b|LAB\\b', text, re.I):
                continue
            groups = []
            for prefix, first, last in ranges:
                group = [prefix + str(n) for n in range(int(first), int(last) + 1) if prefix + str(n) in sections and prefix + str(n) != lecture]
                if group:
                    groups.append(group)
            if groups:
                parts = [[lecture]]
                for group in groups:
                    parts = [part + [child] for part in parts for child in group]
                combinations.extend(parts)
                used.add(lecture)
                for group in groups:
                    used.update(group)
        if combinations:
            if used != set(labels):
                return ([], 'Some section relationships are not explicit; catalog only.')
            reason = 'Section combinations follow the explicit source ranges. '
        elif len(labels) == 1:
            text = ' '.join(notes[labels[0]])
            if re.search('(must|need to|required to).*?(register|enroll).*?(lab|discussion)', text, re.I):
                return ([], 'Required companion sections are not identified; catalog only.')
            combinations = [labels]
            reason = 'Single published section; all of its meeting rows stay together. '
        else:
            # Equal meeting lengths do not establish science lecture/lab links.
            department = record['code'].split()[1]
            if department in {'BI', 'BB', 'CH', 'PY', 'AS', 'NE'}:
                return ([], 'Science lecture/lab links need explicit review; catalog only.')
            loads = [sum((len(d) * (e - s) for d, s, e in sections[label])) for label in labels]
            note_text = ' '.join((' '.join(notes[label]) for label in labels))
            companion = re.search('(must|need to|required to).*?(register|enroll).*?(lab|discussion)|\\bLEC\\b|\\bDIS\\b|\\bLAB\\b', note_text, re.I)
            if min(loads) >= 100 and max(loads) - min(loads) <= 20 and (not companion):
                combinations = [[label] for label in labels]
                reason = 'Comparable stand-alone section alternatives; all rows of each section stay together. '
            else:
                return ([], 'Lecture/lab/discussion links need manual review; catalog only.')
    # Write one CSV row for each meeting in an accepted section option.
    output = []
    for combination in combinations:
        meetings = [m for label in combination for m in sections[label]]
        if conflict(meetings):
            continue
        for label in combination:
            for days, start, end in sections[label]:
                output.append(['+'.join(combination), label, days, f'{start // 60:02d}:{start % 60:02d}', f'{end // 60:02d}:{end % 60:02d}'])
    if not output:
        return ([], 'No complete non-overlapping fixed-time option could be confirmed; catalog only.')
    return (output, reason + 'Times include explicitly reserved exam periods when listed.')


def build_csv(catalog_file=SOURCE / 'catalog.json', names_file=SOURCE / 'department_names.json', output_dir=ROOT / 'data'):
    """Write courses.csv and offerings.csv from the saved catalog data.

    catalog_file contains course records and their collection date.
    names_file maps college/subject codes to department names.
    output_dir is the folder for the two CSV files; this does not change the DB.
    """
    snapshot = json.loads(Path(catalog_file).read_text())
    records = snapshot['courses']
    checked_date = snapshot['checked_date']
    names = json.loads(Path(names_file).read_text())
    courses = {}
    offerings = set()

    for record in records:
        if 'error' in record:
            raise ValueError('A course page could not be read: ' + record['source'])
        college, subject, number = record['code'].split()
        short = subject + number
        code = college + ' ' + short
        prefix = college + ' ' + subject
        name = names.get(prefix, prefix).split(':')[0].strip()
        label = name[:120] + ' (' + prefix + ')' if name != prefix else prefix
        hubs = record['hubs']
        unknown = set(hubs) - set(HUBS) - {'Part of a Hub sequence'}
        if unknown:
            raise ValueError('Unrecognized Hub names: ' + str(unknown))
        level = int(re.match(r'\d+', number).group())

        # Keep the CS & Economics menu option used by the original planner.
        major = college == 'CAS' and (
            short in REQUIRED or
            (subject in ['CS', 'EC'] and 300 <= level < 600 and record['credits'] == '4') or
            short in ['EC221', 'EC222', 'EC223', 'EC224']
        )
        category = 'major' if major else 'hub' if hubs else 'other'
        rows, note = prepare_options(record)
        if college == 'CAS' and subject == 'CS' and level >= 600:
            rows = []
            note = 'Graduate-level catalog course; not included in undergraduate recommendations.'
        if rows:
            note += ' Checked ' + checked_date + '.'
        credits = int(record['credits']) if record['credits'].isdigit() else 0
        courses[code] = [
            code, record['title'], credits, category,
            ';'.join(HUBS[h] for h in hubs if h in HUBS),
            record['source'], note, label,
        ]
        for row in rows:
            offerings.add(tuple([code, 'Spring 2027'] + row))

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    files = [
        ('courses.csv', ['code', 'title', 'credits', 'category', 'hub_units', 'source_url', 'offering_note', 'department'], [courses[k] for k in sorted(courses)]),
        ('offerings.csv', ['course', 'semester', 'option', 'section', 'days', 'start_time', 'end_time'], sorted(offerings)),
    ]
    for filename, header, rows in files:
        with (output_dir / filename).open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(header)
            writer.writerows(rows)
    print('Saved', len(courses), 'courses and', len(offerings), 'meeting rows.')


if __name__ == '__main__':
    build_csv()
