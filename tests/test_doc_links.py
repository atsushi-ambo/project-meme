import re
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
INLINE_LINK = re.compile(r'\]\(<?([^\s<>)]+)>?(?:[ \t]+"[^"]*")?\)')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
HEADING = re.compile(r'^ {0,3}#{1,6}[ \t]+(.+)$')


def prose_lines(text):
    fence = ''
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ''
        elif marker:
            fence = marker[1]
        else:
            yield number, line


def heading_ids(text):
    used = set()
    for _, line in prose_lines(text):
        title = HEADING.match(line)
        if not title:
            continue
        title = re.sub(r'\s+#+$', '', title[1].strip()).lower()
        slug = ''.join(c for c in title if c.isalnum() or c in ' -_').replace(' ', '-')
        candidate = slug
        suffix = 1
        while candidate in used:
            candidate = f'{slug}-{suffix}'
            suffix += 1
        used.add(candidate)
    return used


def broken_links(root, documents):
    documents = set(documents)
    anchors = {path: heading_ids(path.read_text(encoding='utf-8')) for path in documents}
    failures = []
    for source in sorted(documents):
        for line_number, line in prose_lines(source.read_text(encoding='utf-8')):
            for raw in INLINE_LINK.findall(line):
                url = urlsplit(raw)
                if url.scheme or url.netloc or url.path.startswith('/'):
                    continue
                target = (source.parent / unquote(url.path)).resolve() if url.path else source
                location = f'{source.relative_to(root)}:{line_number}: {raw}'
                if not target.is_relative_to(root) or not target.exists():
                    failures.append(f'{location} (missing repository target)')
                elif url.fragment and target.suffix == '.md' and unquote(url.fragment) not in anchors.get(target, set()):
                    failures.append(f'{location} (missing heading)')
    return failures


class DocumentationLinksTests(unittest.TestCase):
    def test_repository_markdown_links(self):
        documents = [
            *ROOT.glob('*.md'),
            *ROOT.glob('.github/*.md'),
            *ROOT.glob('docs/**/*.md'),
            *ROOT.glob('experiments/**/*.md'),
        ]
        self.assertEqual(broken_links(ROOT, documents), [])

    def test_rejects_stale_paths_and_missing_headings_outside_code_fences(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / 'source.md'
            target = root / 'target.md'
            source.write_text(
                '[valid](target.md#規則-1)\n'
                '[typo](missing.md#規則)\n'
                '[old](target.md#以前の見出し)\n'
                '```md\n[example](missing.md)\n```\n',
                encoding='utf-8',
            )
            target.write_text(
                '# 規則\n## 規則\n~~~\n# 以前の見出し\n~~~\n',
                encoding='utf-8',
            )
            self.assertEqual(broken_links(root, [source, target]), [
                'source.md:2: missing.md#規則 (missing repository target)',
                'source.md:3: target.md#以前の見出し (missing heading)',
            ])
