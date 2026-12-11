"""Validate local Markdown links and inline image sources without network access."""
from pathlib import Path
import re
import os
import html
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
import sys
import argparse
import json
import xml.etree.ElementTree as ET


def without_fences(text: str) -> str:
    """Ignore fenced examples, including fences closed by a longer marker."""
    lines = []
    fence = None
    for line in text.splitlines(keepends=True):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line.rstrip('\r\n'))
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= fence[1] and not marker[2].strip():
                fence = None
            continue
        if marker and (marker[1][0] != '`' or '`' not in marker[2]):
            fence = (marker[1][0], len(marker[1]))
            continue
        lines.append(line)
    return ''.join(lines)


def anchors(text: str) -> set[str]:
    text = without_fences(text)
    found=set(); counts={}
    for heading in re.findall(r'^ {0,3}#{1,6}\s+(.+?)\s*#*$', text, re.M):
        heading = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', heading)
        heading = html.unescape(re.sub(r'<[^>]+>', '', heading))
        slug=re.sub(r'[^\w -]', '', heading.lower()).replace(' ', '-')
        index=counts.get(slug,0);counts[slug]=index+1
        found.add(slug if not index else f'{slug}-{index}')
    found.update(re.findall(r'\bid=[\'"]([^\'"]+)', text))
    return found


def markdown_sources(root: Path):
    ignored = {'.git', 'node_modules', '.venv', '__pycache__'}
    for directory, folders, files in os.walk(root, followlinks=False):
        folders[:] = sorted(name for name in folders if name not in ignored)
        for name in sorted(files):
            if Path(name).suffix.lower() in {'.md','.markdown'}: yield Path(directory) / name


class _HtmlLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]
    def handle_starttag(self,tag,attrs):
        key='href' if tag=='a' else 'src' if tag=='img' else None
        if key is not None:
            self.links.extend(value for name,value in attrs if name==key and value is not None)


def check(root: Path) -> list[str]:
    errors = []
    markdown_anchors: dict[Path, set[str]] = {}
    svg_anchors: dict[Path, set[str]] = {}

    def svg_ids(path: Path) -> set[str]:
        key = path.resolve()
        if key not in svg_anchors:
            svg_anchors[key] = {node.attrib['id'] for node in ET.parse(path).iter() if 'id' in node.attrib}
        return svg_anchors[key]

    for source in markdown_sources(root):
        try: text = source.read_text(encoding='utf-8-sig')
        except (OSError,UnicodeError) as error:
            errors.append(f'{source.relative_to(root)}: unreadable Markdown: {error}'); continue
        text = without_fences(text)
        text = re.sub(r'`+[^`]*`+', '', text)
        links = re.findall(r'!?\[[^\]]*\]\(([^\s)]+)(?:\s+[^)]*)?\)', text)
        definitions = {key.strip().casefold(): value for key,value in re.findall(r'^ {0,3}\[([^\]]+)\]:\s*(\S+)', text, re.M)}
        for label, reference in re.findall(r'!?\[([^\]]+)\]\[([^\]]*)\]', text):
            key=(reference or label).strip().casefold()
            if key not in definitions: errors.append(f'{source.relative_to(root)}: undefined reference {key}')
            else: links.append(definitions[key])
        parser=_HtmlLinks();parser.feed(text);links.extend(parser.links)
        for link in links:
            try:
                parts = urlsplit(link)
            except ValueError as error:
                errors.append(f'{source.relative_to(root)}: invalid link {link}: {error}')
                continue
            if parts.scheme or parts.netloc:
                continue
            target = (root / unquote(parts.path).lstrip("/")) if parts.path.startswith("/") else (source.parent / unquote(parts.path) if parts.path else source)
            if not target.resolve().is_relative_to(root.resolve()):
                errors.append(f'{source.relative_to(root)}: outside repository {link}'); continue
            if target.is_dir():
                target = target / "README.md"
            if not target.is_file():
                errors.append(f'{source.relative_to(root)}: missing {link}')
            elif parts.fragment and target.suffix.lower() in {'.md','.markdown'}:
                try:
                    key = target.resolve()
                    if key not in markdown_anchors:
                        markdown_anchors[key] = anchors(target.read_text(encoding='utf-8-sig'))
                    found = markdown_anchors[key]
                except (OSError,UnicodeError) as error:
                    errors.append(f'{source.relative_to(root)}: unreadable target {link}: {error}'); continue
                if unquote(parts.fragment) not in found: errors.append(f'{source.relative_to(root)}: missing anchor {link}')
            elif parts.fragment and target.suffix.lower() == '.svg':
                try: ids = svg_ids(target)
                except (ET.ParseError,OSError) as error:
                    errors.append(f'{source.relative_to(root)}: invalid SVG target {link}: {error}'); continue
                if unquote(parts.fragment) not in ids: errors.append(f'{source.relative_to(root)}: missing SVG anchor {link}')
    for source in sorted((root / 'assets').glob('*.svg')):
        try:
            svg_ids(source)
        except (ET.ParseError,OSError) as error:
            errors.append(f'{source.relative_to(root)}: invalid SVG: {error}')
    return errors

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    output = parser.add_mutually_exclusive_group()
    output.add_argument('--json', action='store_true', help='emit machine-readable diagnostics')
    output.add_argument('--quiet', action='store_true', help='print diagnostics only on failure')
    args=parser.parse_args(argv)
    if not args.root.is_dir(): parser.error('root must be a directory')
    errors=check(args.root.resolve())
    if args.json:
        print(json.dumps({'ok': not errors, 'errors': errors}))
    elif errors:
        print('\n'.join(errors))
    elif not args.quiet:
        print('Local links and SVG assets are valid.')
    return int(bool(errors))

if __name__ == '__main__':
    sys.exit(main())
