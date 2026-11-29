"""Download the edited photos the old Squarespace site published, straight from
Squarespace's image server, into src/photos/ (resized to 2560 px).

These are the finished Lightroom exports you uploaded, so they match the old
blog exactly. Photos already downloaded are skipped, so it is safe to re-run.

Usage (from the project folder):
    py -m pip install pillow
    py scripts/fetch-squarespace-photos.py            # everything
    py scripts/fetch-squarespace-photos.py --test     # try a single photo first
"""
import io, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, 'scripts', 'squarespace-photos.json')
LONG_EDGE, QUALITY = 2560, 88
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'}


def fetch(url, tries=4):
    for n in range(tries):
        try:
            req = urllib.request.Request(url + '?format=original', headers=HEADERS)
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                raise  # gone; retrying won't help
            if n == tries - 1:
                raise
        except Exception:
            if n == tries - 1:
                raise
        time.sleep(2 ** n)


def save(data, dest):
    im = Image.open(io.BytesIO(data))
    icc = im.info.get('icc_profile')
    im = ImageOps.exif_transpose(im).convert('RGB')
    im.thumbnail((LONG_EDGE, LONG_EDGE), Image.LANCZOS)
    tmp = dest + '.part'
    im.save(tmp, 'JPEG', quality=QUALITY, optimize=True, progressive=True, subsampling=0, icc_profile=icc)
    os.replace(tmp, dest)
    return im.size


def jobs():
    manifest = json.load(open(MANIFEST))
    # Featured images that weren't in the post's gallery: saved as 000-<name>.jpg
    for folder, url in manifest.get('_covers', {}).items():
        stem = os.path.splitext(urllib.parse.unquote_plus(url.rsplit('/', 1)[-1]))[0]
        yield url, os.path.join(ROOT, 'src', 'photos', folder, f'000-{stem}.jpg'), f'{folder}/{stem} (cover)'
    for folder, urls in manifest.items():
        if folder.startswith('_'):
            continue
        seen = set()
        for i, url in enumerate(urls):
            name = urllib.parse.unquote_plus(url.rsplit('/', 1)[-1])
            stem = os.path.splitext(name)[0]
            if stem.lower() in seen:  # header photo repeated in the gallery
                continue
            seen.add(stem.lower())
            yield url, os.path.join(ROOT, 'src', 'photos', folder, f'{i + 1:03d}-{stem}.jpg'), f'{folder}/{name}'


def work(job):
    url, dest, label = job
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        w, h = save(fetch(url), dest)
        return f'ok    {label}  {w}x{h}'
    except Exception as e:
        return f'FAIL  {label}: {e}'


def main():
    all_jobs = list(jobs())
    if '--test' in sys.argv:
        url, dest, label = next(j for j in all_jobs if '(cover)' not in j[2])
        try:
            data = fetch(url)
            print(f'Squarespace is still serving your photos ({len(data) // 1024} KB test download). Run without --test to get them all.')
        except Exception as e:
            print(f'Could not download from Squarespace: {e}')
        return
    todo = [j for j in all_jobs if not os.path.exists(j[1])]
    print(f'Downloading {len(todo)} photos ({len(all_jobs) - len(todo)} already done)...')
    fails = []
    with ThreadPoolExecutor(6) as pool:
        for n, msg in enumerate(pool.map(work, todo), 1):
            print(f'[{n}/{len(todo)}] {msg}')
            if msg.startswith('FAIL'):
                fails.append(msg)
    print(f'\nDone. {len(todo) - len(fails)} downloaded, {len(fails)} failed.')
    if fails:
        open(os.path.join(ROOT, 'scripts', 'photo-download-failures.txt'), 'w').write('\n'.join(fails))
        print('Failures listed in scripts/photo-download-failures.txt - run again to retry them.')
    print('Next: git add src/photos ; git commit -m "Add photos" ; git push')


if __name__ == '__main__':
    main()
