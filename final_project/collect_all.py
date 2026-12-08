# File: final_project/collect_all.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/8/2026
# Description: Collect BU course information and Spring 2027 section times.

"""Run python final_project/collect_all.py from the django folder.

Install the packages in final_project/requirements_collection.txt first.
Then run build_csv.py to prepare the CSV files. The web views do not run this script.
"""

from pathlib import Path
import datetime
import json
import re
import time
import urllib.error
import urllib.request
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'data' / 'source'
CACHE = SOURCE / 'html'
BASE = 'https://www.bu.edu'
SCHOOLS = ['cas', 'com', 'eng', 'cfa', 'cgs', 'cds', 'met', 'questrom', 'sar', 'sha', 'wheelock', 'khc', 'hub']
COURSE = re.compile(r'/academics/[^/]+/courses/([a-z]+)-([a-z]+)-(\d+[a-z]?)/$')
EXTRA_COURSES = [
    'https://www.bu.edu/academics/cas/courses/cas-bb-621/',
    'https://www.bu.edu/academics/cas/courses/cas-bb-622/',
]


def fetch(url):
    """Return the HTML for url, using a saved copy when one exists."""
    name = url.split('/academics/', 1)[-1].strip('/').replace('/', '_') + '.html'
    path = CACHE / name
    if path.exists():
        return path.read_text()
    CACHE.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'BU-CS412-course-project/1.0'})
            with urllib.request.urlopen(request, timeout=35) as response:
                raw = response.read().decode()
            path.write_text(raw)
            return raw
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(1)


def normalize(url, school):
    """Convert url from a catalog link to its public course-page address.

    school is the college code, such as cas, used in the course-page path.
    """
    if url.startswith('/'):
        url = BASE + url
    match = re.fullmatch(r'https://www.bu.edu/academics/wp-json/wp/v2/pages/([^/]+)/', url)
    if match:
        return BASE + '/academics/' + school + '/courses/' + match.group(1) + '/'
    return url


def links(raw, school):
    """Return course URLs below level 600 found in raw index-page HTML.

    school is the college code used to expand links, such as cas.
    """
    result = set()
    for anchor in BeautifulSoup(raw, 'html.parser').select('a[href]'):
        url = normalize(anchor['href'], school)
        match = COURSE.search(url)
        if match and int(re.match(r'\d+', match.group(3)).group()) < 600:
            result.add(url)
    return result


def read_page(url):
    """Return the course links found on the catalog index page at url."""
    school = url.split('/academics/', 1)[1].split('/')[0]
    return links(fetch(url), school)


def index_pages(url):
    """Return url and the numbered pages linked by that catalog index.

    Both college indexes and department indexes can have several pages.
    """
    school = url.split('/academics/', 1)[1].split('/')[0]
    pages = {url}
    for anchor in BeautifulSoup(fetch(url), 'html.parser').select('a[href]'):
        link = normalize(anchor['href'], school)
        if re.fullmatch(re.escape(url) + r'\d+/', link):
            last = int(link.rstrip('/').split('/')[-1])
            prefix = link.rsplit('/', 2)[0] + '/'
            pages.update(prefix + str(n) + '/' for n in range(2, last + 1))
    return pages


def parse_course(raw, url):
    """Read the course information and Spring 2027 meetings from raw HTML.

    url is the source address saved with the course record.
    """
    soup = BeautifulSoup(raw, 'html.parser')
    content = soup.select_one('#course-content')
    code = next(h.get_text(' ', strip=True) for h in soup.select('h2')
                if re.fullmatch(r'[A-Z]+ [A-Z]+ \d+[A-Z]?', h.get_text(' ', strip=True)))
    units = content.find('dt', string=re.compile('Units:'))
    credits = units.find_next_sibling('dd').get_text(' ', strip=True) if units else ''
    hubs = [li.get_text(' ', strip=True) for li in content.select('.cf-hub-offerings li')]
    meetings = []
    for heading in content.find_all('h4'):
        if 'SPRG 2027' not in heading.get_text():
            continue
        for row in heading.find_next_sibling('table').select('tr'):
            cells = [cell.get_text(' ', strip=True) for cell in row.select('td')]
            if cells:
                if len(cells) != 5:
                    raise ValueError('Unexpected schedule columns: ' + url)
                meetings.append(dict(zip(['section', 'instructor', 'location', 'schedule', 'notes'], cells)))
    return {
        'code': code, 'title': soup.select('h1')[-1].get_text(' ', strip=True),
        'credits': credits, 'hubs': hubs, 'meetings': meetings, 'source': url,
        'description': content.get_text(' ', strip=True).split('FALL 2026 Schedule')[0].split('SPRG 2027 Schedule')[0],
    }


def course(url):
    """Collect one course at url, or return its address and the read error."""
    try:
        return parse_course(fetch(url), url)
    except Exception as error:
        return {'source': url, 'error': str(error)}


def collect_all():
    """Save course records and department names from the BU catalog.

    Follow each college's index pages before reading the individual courses.
    This creates source JSON files; it does not write to the Django database.
    """
    urls = set(EXTRA_COURSES)
    department_pages = {}
    for school in SCHOOLS:
        index = BASE + '/academics/' + school + '/courses/'
        raw = fetch(index)
        soup = BeautifulSoup(raw, 'html.parser')
        pages = index_pages(index)
        for anchor in soup.select('a[href]'):
            url = normalize(anchor['href'], school)
            if re.fullmatch(r'https://www.bu.edu/academics/[^/]+/courses/[a-z][a-z-]+/', url):
                department_pages[url] = anchor.get_text(' ', strip=True)
        for page in sorted(pages):
            urls.update(read_page(page))
        print(school, len(urls), 'course URLs found')

    # Keep the subject names already saved with the planner's source data.
    names_file = SOURCE / 'department_names.json'
    names = json.loads(names_file.read_text()) if names_file.exists() else {}
    for url in sorted(department_pages):
        found = set()
        for page in sorted(index_pages(url)):
            found.update(read_page(page))
        urls.update(found)
        for link in found:
            match = COURSE.search(link)
            key = match.group(1).upper() + ' ' + match.group(2).upper()
            title = department_pages[url]
            if key not in names:
                names[key] = title

    records = []
    errors = []
    for index, url in enumerate(sorted(urls), 1):
        record = course(url)
        records.append(record)
        if 'error' in record:
            errors.append(record)
        if index % 100 == 0:
            print(index, '/', len(urls), 'courses collected')
    if errors:
        raise ValueError('Course pages could not be read: ' + json.dumps(errors))

    # Keep the collection date with the source data used to build the CSV files.
    today = datetime.date.today()
    checked_date = f'{today:%B} {today.day}, {today.year}'
    SOURCE.mkdir(parents=True, exist_ok=True)
    (SOURCE / 'catalog.json').write_text(json.dumps({'checked_date': checked_date, 'courses': records}, indent=2))
    (SOURCE / 'department_names.json').write_text(json.dumps(names, indent=2))
    print('Saved', len(records), 'course records.')


if __name__ == '__main__':
    collect_all()
