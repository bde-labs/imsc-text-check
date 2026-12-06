"""Offline checks for a subset of TTML profiles."""
import re
from typing import Any
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from xml.parsers import expat
from xml.etree import ElementTree as ET

TT = 'http://www.w3.org/ns/ttml'
TTP = TT + '#parameter'
TTS = TT + '#styling'
ITTP = TT + '/profile/imsc1#parameter'
ITTS = TT + '/profile/imsc1#styling'
EBUM = 'urn:ebu:tt:metadata'
EBUS = 'urn:ebu:tt:style'
XML = 'http://www.w3.org/XML/1998/namespace'
IMSC = 'imsc1.3-text'
TEXT = 'http://www.w3.org/ns/ttml/profile/imsc1.3/text'
EBU = 'urn:ebu:tt:distribution:2018-04'
ORDER = ['profile-signal', 'time-expr', 'region-extent', 'region-geometry', 'banned-attr']
LENGTH = re.compile(r'^([+-]?(?:\d+(?:\.\d+)?|\.\d+))(%|px|rw|rh|em|c)$')
CLOCK = re.compile(r'^(\d{2,}):([0-5]\d):([0-5]\d|60)(?:\.(\d+))?$')
FRAME = re.compile(r'^(\d{2,}):([0-5]\d):([0-5]\d|60):(\d{2,})(?:\.(\d+))?$')
OFFSET = re.compile(r'^(\d+(?:\.\d+)?)(h|ms|m|s|f|t)$')
IMAGE = re.compile(r'^https?://www\.w3\.org/ns/ttml/profile/imsc1(?:\.\d+)?/image$')
NUMBER = r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)'

def q(ns: str, name: str) -> str:
    return '{%s}%s' % (ns, name)

def parse(data: bytes) -> tuple[ET.Element, dict[ET.Element, int]]:
    text = data.decode('utf-8')
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate(namespace_separator='}')
    lines = {}
    def clark(name: str) -> str:
        return '{' + name if '}' in name else name
    def start(name: str, attrs: dict[str, str]) -> None:
        element = builder.start(clark(name), {clark(k): v for k, v in attrs.items()})
        lines[element] = parser.CurrentLineNumber
    def forbidden(*args: Any) -> None:
        raise ValueError('DOCTYPE or ENTITY declaration is prohibited')
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda name: builder.end(clark(name))
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = forbidden
    parser.EntityDeclHandler = forbidden
    parser.UnparsedEntityDeclHandler = forbidden
    parser.ExternalEntityRefHandler = forbidden
    parser.Parse(text, True)
    root = builder.close()
    if root.tag != q(TT, 'tt'):
        raise ValueError('root element is not TTML tt')
    return root, lines

def inspect_bytes(data: bytes, filename: str, target: str) -> dict[str, Any]:
    try:
        root, lines = parse(data)
    except (UnicodeDecodeError, expat.ExpatError, ValueError) as exc:
        return {'file': filename, 'status': 'fatal', 'fatal_error': str(exc), 'findings': []}
    try:
        checker = Checker(root, lines, filename, target)
        checker.run()
    except (ValueError, OverflowError, RecursionError) as exc:
        return {'file': filename, 'status': 'fatal', 'fatal_error': str(exc), 'findings': []}
    findings = checker.findings
    findings.sort(key=lambda f: (ORDER.index(f['check_id']), f['line'], f['location'], 0 if f['severity'] == 'error' else 1, f['message']))
    status = 'error' if any(f['severity'] == 'error' for f in findings) else 'warning' if findings else 'ok'
    return {'file': filename, 'status': status, 'fatal_error': None, 'findings': findings}

class Checker:
    def __init__(self, root: ET.Element, lines: dict[ET.Element, int], filename: str, target: str) -> None:
        self.root, self.lines, self.filename, self.target = root, lines, filename, target
        self.findings: list[dict[str, Any]] = []
        self.parents = {child: parent for parent in root.iter() for child in parent}
        self.regions = [r for h in root.findall(q(TT, 'head')) for l in h.findall(q(TT, 'layout')) for r in l.findall(q(TT, 'region'))]
        self.styles: dict[str, ET.Element] = {}
        for h in root.findall(q(TT, 'head')):
            for s in h.findall(q(TT, 'styling')):
                for st in s.findall(q(TT, 'style')):
                    sid = st.get(q(XML, 'id'), '').strip()
                    if sid and sid not in self.styles:
                        self.styles[sid] = st
        self.layout = root.find('./%s/%s' % (q(TT, 'head'), q(TT, 'layout')))
        self.rates: dict[str, Any] = {}
        self.boxes: dict[ET.Element, tuple[Fraction, Fraction, Fraction, Fraction]] = {}

    def add(self, element: ET.Element, check: str, severity: str, message: str) -> None:
        ident = element.get(q(XML, 'id'), '').strip() or None
        line = self.lines[element]
        self.findings.append(dict(file=self.filename, location=ident or str(line), line=line, xml_id=ident, check_id=check, severity=severity, message=message))

    def name(self, e: ET.Element) -> str:
        return e.get(q(XML, 'id'), '').strip() or str(self.lines[e])

    def run(self) -> None:
        self.profile(); self.timing(); self.extent(); self.geometry(); self.banned()

    def profile(self) -> None:
        root = self.root
        conforms = [(e, (e.text or '').strip()) for e in root.iter(q(EBUM, 'conformsToStandard'))]
        if self.target == IMSC:
            designators = re.sub(r'\b(?:all|any)\s*\(|[(),]', ' ', root.get(q(TTP, 'contentProfiles'), '')).split()
            sources = [(root, u) for u in designators] + conforms
            sources += [(root, u) for u in root.get(q(TTP, 'profile'), '').split()]
            sources += [(e, e.get('designator', '')) for e in root.iter(q(TTP, 'profile'))]
            for e, uri in sources:
                if IMAGE.fullmatch(uri): self.add(e, 'profile-signal', 'error', 'Image Profile removed in 1.3: ' + uri)
            if TEXT not in designators and not any(v == TEXT for _, v in conforms):
                self.add(root, 'profile-signal', 'warning', 'missing IMSC 1.3 Text Profile designator (' + TEXT + ')')
        else:
            for element in root.iter():
                for attr in ('contentProfiles', 'profile'):
                    if q(TTP, attr) in element.attrib: self.add(element, 'profile-signal', 'error', 'ttp:%s is prohibited by EBU-TT-D%s' % (attr, ' (IMSC 1.3 I.2)' if attr == 'contentProfiles' else ''))
            for e in root.iter(q(TTP, 'profile')): self.add(e, 'profile-signal', 'error', 'ttp:profile is prohibited by EBU-TT-D')
            if not root.get(q(XML, 'lang'), '').strip(): self.add(root, 'profile-signal', 'error', 'xml:lang is required on tt in EBU-TT-D')
            if root.get(q(TTP, 'timeBase')) != 'media': self.add(root, 'profile-signal', 'error', "ttp:timeBase must be 'media' in EBU-TT-D, got %r" % root.get(q(TTP, 'timeBase')))
            values = [v for _, v in conforms]
            if EBU not in values:
                msg = 'conformsToStandard names EBU-TT-D v1.0 rather than v1.0.1' if 'urn:ebu:tt:distribution:2014-01' in values else 'missing ebuttm:conformsToStandard for EBU-TT-D 1.0.1 (' + EBU + ')'
                self.add(root, 'profile-signal', 'warning', msg)

    def time(self, value: str) -> Fraction | None:
        m = CLOCK.fullmatch(value)
        if m:
            h, minute, sec, dec = m.groups()
            if sec == '60' and dec and int(dec): return None
            return Fraction(int(h)*3600 + int(minute)*60 + int(sec)) + (Fraction(int(dec), 10**len(dec)) if dec else 0)
        if self.target != IMSC: return None
        m = FRAME.fullmatch(value)
        if m:
            h, minute, sec, frame, sub = m.groups()
            rate, subrate = self.rates.get('frameRate'), self.rates.get('subFrameRate')
            if rate is None or self.rates.get('effective') is None or subrate is None or int(frame) >= rate or (sub is not None and int(sub) >= subrate): return None
            return Fraction(int(h)*3600 + int(minute)*60 + int(sec)) + (Fraction(int(frame)) + Fraction(int(sub or 0), subrate)) / self.rates['effective']
        m = OFFSET.fullmatch(value)
        if m:
            n, unit = m.groups(); n = Fraction(Decimal(n))
            if unit == 'f': return n / self.rates['effective'] if self.rates.get('effective') else None
            if unit == 't': return n / self.rates['tickRate'] if self.rates.get('tickRate') else None
            return n * {'h': 3600, 'm': 60, 's': 1, 'ms': Fraction(1, 1000)}[unit]
        return None

    def timing(self) -> None:
        for key in ('frameRate', 'frameRateMultiplier', 'subFrameRate', 'tickRate'):
            value = self.root.get(q(TTP, key))
            pattern = r'([1-9]\d*)\s+([1-9]\d*)' if key == 'frameRateMultiplier' else r'[1-9]\d*'
            if value is not None and not re.fullmatch(pattern, value):
                self.add(self.root, 'time-expr', 'error', 'invalid ttp:%s: %s' % (key, value)); self.rates[key] = None
            elif value is None: self.rates[key] = 1 if key == 'subFrameRate' else None
            elif key == 'frameRateMultiplier':
                a, b = value.split(); self.rates[key] = Fraction(int(a), int(b))
            else: self.rates[key] = int(value)
        if self.rates['frameRate'] is not None and (self.rates['frameRateMultiplier'] is not None or q(TTP, 'frameRateMultiplier') not in self.root.attrib):
            self.rates['effective'] = self.rates['frameRate'] * (self.rates['frameRateMultiplier'] or 1)
        for e in self.root.iter():
            values = {}
            for attr in ('begin', 'end', 'dur'):
                if attr not in e.attrib: continue
                value = e.get(attr)
                if self.target != IMSC and attr == 'dur':
                    self.add(e, 'time-expr', 'error', 'dur attribute is not allowed in EBU-TT-D'); continue
                parsed = self.time(value)
                if parsed is None: self.add(e, 'time-expr', 'error', 'invalid %s time expression: %s' % (attr, value))
                else:
                    values[attr] = parsed
                    if attr == 'dur' and parsed <= 0: self.add(e, 'time-expr', 'error', 'dur must be greater than zero')
                    if self.target != IMSC and '.' in value and len(value.rsplit('.', 1)[1]) > 3: self.add(e, 'time-expr', 'warning', '%s has more than three fractional digits' % attr)
            if 'begin' in values and 'end' in values and values['end'] <= values['begin']:
                self.add(e, 'time-expr', 'error', 'end (%s) must be > begin (%s)' % (e.get('end'), e.get('begin')))
            elif 'end' in values and 'begin' not in e.attrib and values['end'] <= 0:
                self.add(e, 'time-expr', 'error', 'end (%s) must be > implicit begin (0)' % e.get('end'))
            if self.target != IMSC and e.tag == q(TT, 'p') and any(a in e.attrib for a in ('begin', 'end', 'dur')):
                for span in e.iter(q(TT, 'span')):
                    if any(a in span.attrib for a in ('begin', 'end', 'dur')): self.add(span, 'time-expr', 'error', 'timing is present on both p and descendant span')
            if self.target == IMSC and e.tag in (q(TT, 'p'), q(TT, 'span')) and (
                self.has_descendant_text(e) if e.tag == q(TT, 'span') else self.has_text(e)
            ):
                ancestors = []; cur = e
                while cur is not None and cur.tag in (q(TT, 'span'), q(TT, 'p'), q(TT, 'div'), q(TT, 'body')):
                    ancestors.append(cur); cur = self.parents.get(cur)
                if not any('begin' in a.attrib for a in ancestors) or not any('end' in a.attrib or 'dur' in a.attrib for a in ancestors): self.add(e, 'time-expr', 'warning', 'text has no inherited begin and end or dur')
        self.intervals: dict[ET.Element, tuple[Fraction, Fraction | None] | None] = {}
        stack: list[tuple[ET.Element, tuple[Fraction, Fraction | None] | None]] = [(self.root, (Fraction(0), None))]
        while stack:
            e, parent_interval = stack.pop()
            if parent_interval is None:
                self.intervals[e] = None
                stack.extend((child, None) for child in reversed(e))
                continue
            start, end = parent_interval
            begin = self.time(e.get('begin', '')) if 'begin' in e.attrib else None
            stop = self.time(e.get('end', '')) if 'end' in e.attrib else None
            dur = self.time(e.get('dur', '')) if 'dur' in e.attrib and self.target == IMSC else None
            s = start + (begin or 0)
            candidates = [x for x in (end, start + stop if stop is not None else None, s + dur if dur is not None else None) if x is not None]
            t = min(candidates) if candidates else None
            interval = None if (t is not None and t <= s) else (s, t)
            self.intervals[e] = interval
            stack.extend((child, interval) for child in reversed(e))

    @staticmethod
    def has_text(e: ET.Element) -> bool:
        return bool((e.text or '').strip() or any(c.tag == q(TT, 'br') or (c.tail or '').strip() for c in e))

    @classmethod
    def has_descendant_text(cls, e: ET.Element) -> bool:
        return any(cls.has_text(node) for node in e.iter())

    def pair(self, value: str) -> list[tuple[Fraction, str]] | None:
        parts = value.split()
        matches = [LENGTH.fullmatch(p) for p in parts]
        if len(matches) != 2 or not all(matches): return None
        return [(Fraction(Decimal(m.group(1))), m.group(2)) for m in matches]

    @staticmethod
    def valid_imsc_units(attr: str, pair: list[tuple[Fraction, str]]) -> bool:
        if attr == 'origin':
            return pair[0][1] in ('%', 'px') and pair[1][1] in ('%', 'px')
        return pair[0][1] in ('%', 'px', 'rw') and pair[1][1] in ('%', 'px', 'rh')

    def extent(self) -> None:
        self.root_extent = None
        for e in self.root.iter():
            for attr in ('extent', 'origin'):
                value = e.get(q(TTS, attr))
                if value is None: continue
                pair = self.pair(value)
                label = "region '%s' " % self.name(e) if e.tag == q(TT, 'region') else ''
                if pair is None or (attr == 'extent' and any(n < 0 or (e is self.root and n == 0) for n, _ in pair)):
                    self.add(e, 'region-extent', 'error', '%stts:%s %r is invalid' % (label, attr, value)); continue
                if self.target != IMSC:
                    if any(unit != '%' for _, unit in pair):
                        self.add(e, 'region-extent', 'error', "%stts:%s '%s' uses disallowed unit for %s" % (label, attr, value, self.target))
                elif e.tag == q(TT, 'region'):
                    if not self.valid_imsc_units(attr, pair):
                        self.add(e, 'region-extent', 'error', "%stts:%s '%s' uses disallowed unit for %s" % (label, attr, value, self.target))
                elif attr == 'extent' and e.tag != q(TT, 'style') and (pair[0][1] == 'rh' or pair[1][1] == 'rw'):
                    self.add(e, 'region-extent', 'error', "%stts:%s '%s' uses disallowed unit for %s" % (label, attr, value, self.target))
                if e is self.root and attr == 'extent' and all(u == 'px' and n > 0 for n, u in pair): self.root_extent = (pair[0][0], pair[1][0])
        for e in self.regions:
            if self.region_value(e, 'extent') is None: self.add(e, 'region-extent', 'error', "region '%s' is missing required tts:extent" % self.name(e))
            if self.target != IMSC and q(TTS, 'origin') not in e.attrib: self.add(e, 'region-extent', 'error', "region '%s' is missing required tts:origin (EBU-TT-D 3.1.3.1)" % self.name(e))
            if self.target == IMSC:
                # Values that reach the region through style association were
                # checked for syntax on their style element; check region units here.
                for attr in ('extent', 'origin'):
                    value = self.region_value(e, attr)
                    if q(TTS, attr) in e.attrib or value is None: continue
                    pair = self.pair(value)
                    if pair is not None and not self.valid_imsc_units(attr, pair): self.add(e, 'region-extent', 'error', "region '%s' tts:%s '%s' from an associated style uses disallowed unit for %s" % (self.name(e), attr, value, self.target))
        if self.target != IMSC and not self.regions: self.add(self.layout if self.layout is not None else self.root, 'region-extent', 'error', 'layout must contain at least one region')
        if self.target == IMSC and self.root_extent is None:
            pattern = r'(?<![A-Za-z0-9_.+-])' + NUMBER + r'px(?![A-Za-z0-9_%])'
            for e in self.root.iter():
                if any(k.startswith(('{'+TTS+'}', '{'+EBUS+'}', '{'+ITTS+'}')) and not (e is self.root and k == q(TTS, 'extent')) and re.search(pattern, v) for k, v in e.attrib.items()):
                    self.add(e, 'region-extent', 'error', 'pixel styling requires a positive px tt extent')

    def geometry(self) -> None:
        for r in self.regions:
            if self.region_value(r, 'position') is not None:
                self.add(r, 'region-geometry', 'warning', 'tts:position is not evaluated (out of scope)'); continue
            origin = self.pair(self.region_value(r, 'origin') or '0% 0%'); extent = self.pair(self.region_value(r, 'extent') or '')
            if not origin or not extent: continue
            if self.target == IMSC and (not self.valid_imsc_units('origin', origin) or not self.valid_imsc_units('extent', extent)):
                continue
            coords = []
            for pair in (origin, extent):
                for axis, (n, unit) in enumerate(pair):
                    if unit == '%': coords.append(n / 100)
                    elif unit in ('rw', 'rh'):
                        if (axis == 0 and unit == 'rw') or (axis == 1 and unit == 'rh'): coords.append(n / 100)
                        else: coords.append(None)
                    elif unit == 'px' and self.root_extent: coords.append(n / self.root_extent[axis])
                    else: coords.append(None)
            if any(c is None for c in coords):
                continue
            x, y, w, h = coords; box = (x, y, x+w, y+h); self.boxes[r] = box
            if x < 0 or y < 0 or x+w > 1 or y+h > 1: self.add(r, 'region-geometry', 'error', "region '%s' extends outside root container 0%%-100%%" % self.name(r))
        if self.target == IMSC: self.presentation()

    def region_value(self, region: ET.Element, attr: str) -> str | None:
        """Return a region's specified tts value, including associated styles for IMSC.

        EBU-TT-D allows tts:origin and tts:extent only as region attributes.
        IMSC follows TTML style association: referenced and nested styles,
        then attributes on the region itself.
        """
        if self.target != IMSC: return region.get(q(TTS, attr))
        return self.resolved_style(region).get(q(TTS, attr))

    def initial_style(self) -> dict[str, str]:
        """Merge initial elements in document order; a later value wins (TTML2 10.1.2).

        A conditional initial applies only when its condition is true. This
        checker does not evaluate conditions, so it ignores any initial with
        a condition other than the literal 'true' and keeps the defaults.
        """
        props: dict[str, str] = {}
        for h in self.root.findall(q(TT, 'head')):
            for s in h.findall(q(TT, 'styling')):
                for initial in s.findall(q(TT, 'initial')):
                    condition = initial.get('condition')
                    if condition is not None and condition.strip() != 'true': continue
                    props.update(self.resolved_style(initial))
        return props

    def resolved_style(self, element: ET.Element, visited: frozenset[str] = frozenset()) -> dict[str, str]:
        props: dict[str, str] = {}
        for ref in element.get('style', '').split():
            if ref in visited or ref not in self.styles:
                continue
            props.update(self.resolved_style(self.styles[ref], visited | {ref}))
        for child in element.findall(q(TT, 'style')):
            props.update(self.resolved_style(child, visited))
        for k, v in element.attrib.items():
            if k.startswith('{' + TTS + '}'):
                props[k] = v
        return props

    def presentation(self) -> None:
        active = {r: [] for r in self.regions}
        by_id = {r.get(q(XML, 'id'), '').strip(): r for r in self.regions}
        for e in self.root.iter():
            if e.tag not in (q(TT, 'p'), q(TT, 'span')) or not self.has_text(e): continue
            cur = e; region = None
            while cur is not None and cur.tag in (q(TT, 'body'), q(TT, 'div'), q(TT, 'p'), q(TT, 'span')):
                if 'region' in cur.attrib: region = by_id.get(cur.get('region')); break
                cur = self.parents.get(cur)
            if region is not None:
                ei, ri = self.intervals[e], self.intervals[region]
                if ei is not None and ri is not None:
                    a, b = ei; c, d = ri
                    end = min(x for x in (b, d) if x is not None) if b is not None or d is not None else None
                    if end is None or max(a, c) < end: active[region].append((max(a, c), end))
        initial = self.initial_style()
        for r in self.regions:
            # Initial overrides replace the built-in defaults; the region's own
            # specified style still wins over them.
            style = {**initial, **self.resolved_style(r)}
            opacity = style.get(q(TTS, 'opacity'), '')
            try: zero = bool(opacity) and Decimal(opacity) == 0
            except InvalidOperation: zero = False
            if style.get(q(TTS, 'display')) == 'none' or style.get(q(TTS, 'visibility')) == 'hidden' or zero: active[r] = []; continue
            color = style.get(q(TTS, 'backgroundColor'), 'transparent').strip()
            alpha = re.fullmatch(r'rgba\([^,]+,[^,]+,[^,]+,\s*(' + NUMBER + r')\s*\)', color, re.I)
            transparent = color.lower() == 'transparent' or bool(re.fullmatch(r'#[0-9a-fA-F]{6}00', color)) or (alpha is not None and Decimal(alpha.group(1)) == 0)
            if style.get(q(TTS, 'showBackground'), 'always') == 'always' and not transparent and self.intervals[r] is not None:
                active[r].append(self.intervals[r])
        boundaries = sorted({v for intervals in active.values() for a, b in intervals for v in (a, b) if v is not None})
        seen = set(); last_set = None
        for i, start in enumerate(boundaries):
            end = boundaries[i+1] if i+1 < len(boundaries) else None
            presented = [r for r, intervals in active.items() if any(a <= start and (b is None or start < b) for a, b in intervals)]
            names = tuple(sorted(self.name(r) for r in presented))
            if len(presented) > 4 and names != last_set: self.add(self.layout if self.layout is not None else self.root, 'region-geometry', 'error', 'more than four regions presented at %s: %s' % (start, ', '.join(names)))
            last_set = names
            for idx, a in enumerate(presented):
                for b in presented[idx+1:]:
                    if a not in self.boxes or b not in self.boxes or (a,b) in seen: continue
                    x = self.boxes[a]; y = self.boxes[b]
                    if max(x[0], y[0]) < min(x[2], y[2]) and max(x[1], y[1]) < min(x[3], y[3]):
                        seen.add((a,b)); self.add(a, 'region-geometry', 'error', "regions '%s' and '%s' overlap during [%s, %s)" % (self.name(a), self.name(b), start, end if end is not None else "+inf"))

    def banned(self) -> None:
        if self.target == IMSC and q(TTP, 'displayAspectRatio') in self.root.attrib and q(ITTP, 'aspectRatio') in self.root.attrib: self.add(self.root, 'banned-attr', 'error', 'ttp:displayAspectRatio and ittp:aspectRatio must not appear together (IMSC 8.1.5)')
        for e in self.root.iter():
            if self.target == IMSC:
                if e.tag == q(TT, 'font') and 'src' in e.attrib: self.add(e, 'banned-attr', 'error', 'font src is prohibited')
                for k, v in e.attrib.items():
                    if k.startswith(('{'+TTS+'}', '{'+EBUS+'}', '{'+ITTS+'}')) and k != q(EBUS, 'linePadding') and re.search(r'(?<![A-Za-z0-9_.+-])' + NUMBER + r'c(?![A-Za-z0-9_%])', v): self.add(e, 'banned-attr', 'error', 'cell length is prohibited in styling')
                shadow = e.get(q(TTS, 'textShadow'), 'none')
                if shadow.strip() != 'none':
                    depth = 0; count = 1
                    for char in shadow:
                        if char == '(': depth += 1
                        elif char == ')': depth -= 1
                        elif char == ',' and depth == 0: count += 1
                    if count > 4: self.add(e, 'banned-attr', 'error', 'tts:textShadow has more than four shadows')
            else:
                value = e.get(q(TTS, 'fontSize'))
                if value is not None:
                    match = re.fullmatch(r'\+?(\d+(?:\.\d+)?|\.\d+)%', value)
                    if not match or Decimal(match.group(1)) <= 0: self.add(e, 'banned-attr', 'error', "EBU-TT-D tts:fontSize must be one positive percentage, got '%s'" % value)
